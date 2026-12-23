"""Alerts by email (any SMTP server; Gmail: smtp.gmail.com:587 + an app password) and Telegram (your own bot).

Every alert goes to each channel that is set up. Telegram: create a bot with @BotFather, paste its token, send the
bot any message, then press "Find my chat ID" in Settings (or paste the chat ID of a group or channel it is in)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from datetime import datetime

from .db import DB, now_iso

log = logging.getLogger("dropcatch.notify")

# these come through quiet hours: money moved, or something needs you before it is too late
URGENT = ("caught", "available", "precheck")
TELEGRAM_API = "https://api.telegram.org"
UPDATES = ["message", "channel_post", "my_chat_member", "callback_query"]
TELEGRAM_MAX = 4096  # longest message Telegram accepts
_TOKEN = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")


def token_problem(token: str) -> str | None:
    """A friendly message for a token pasted wrong (spaces, half of it, the bot's name instead)."""
    if not token:
        return "paste the bot token from @BotFather first, then save"
    if not _TOKEN.match(token.strip()):
        return "that doesn't look like a bot token: it is a number, a colon and a long code, e.g. 123456789:AAH..."
    return None


def _send(cfg: dict, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = f"[DropCatch] {subject}"
    msg["From"] = cfg.get("from") or cfg.get("username")
    msg["To"] = cfg["to"]
    msg.set_content(body)
    port = int(cfg.get("port") or 587)
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(cfg["host"], port, context=ctx, timeout=20) as s:
            if cfg.get("username"):
                s.login(cfg["username"], cfg["password"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(cfg["host"], port, timeout=20) as s:
            if cfg.get("starttls", True):
                s.starttls(context=ctx)
            if cfg.get("username"):
                s.login(cfg["username"], cfg["password"])
            s.send_message(msg)


def telegram_text(subject: str, body: str) -> str:
    """Plain text (no markup to break on domain names), cut to Telegram's limit."""
    text = f"DropCatch: {subject}\n\n{body}".strip()
    tail = "\n… (cut, see the app)"
    return text if len(text) <= TELEGRAM_MAX else text[:TELEGRAM_MAX - len(tail)].rstrip() + tail


def _hide(err: str, token: str) -> str:
    return err.replace(token, "<token>") if token else err


def keyboard(rows: list) -> dict:
    """[[(label, data), ...], ...] as Telegram's inline keyboard."""
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]}


async def telegram_send(token: str, chat_id: str, subject: str, body: str, client: httpx.AsyncClient | None = None,
                        buttons: list | None = None) -> None:
    """Send one message; raises with Telegram's own explanation (bad token, bot not started, ...)."""
    own = client is None
    c = client or httpx.AsyncClient(timeout=20)
    try:
        r = await c.post(f"{TELEGRAM_API}/bot{token}/sendMessage",
                         json={"chat_id": chat_id, "text": telegram_text(subject, body), "disable_web_page_preview": True,
                               **({"reply_markup": keyboard(buttons)} if buttons else {})})
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or not data.get("ok"):
            raise RuntimeError(f"Telegram said: {data.get('description') or f'HTTP {r.status_code}'}")
    finally:
        if own:
            await c.aclose()


def chat_of(u: dict) -> dict | None:
    """The chat a message to the bot came from."""
    m = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
    chat = m.get("chat") or {}
    if "id" not in chat:
        return None
    name = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) \
        or chat.get("username") or ""
    return {"chat_id": str(chat["id"]), "name": name}


async def telegram_find_chat(token: str, client: httpx.AsyncClient | None = None) -> dict:
    """The chat that last messaged the bot (send it any message first): {"chat_id", "name"}."""
    own = client is None
    c = client or httpx.AsyncClient(timeout=20)
    try:
        # named here because Telegram remembers the last list a bot asked for
        r = await c.get(f"{TELEGRAM_API}/bot{token}/getUpdates", params={"allowed_updates": json.dumps(UPDATES)})
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or not data.get("ok"):
            raise RuntimeError(f"Telegram said: {data.get('description') or f'HTTP {r.status_code}'}")
        for u in reversed(data.get("result") or []):
            if chat := chat_of(u):
                return chat
        raise RuntimeError("no messages yet: open your bot in Telegram, press Start or send it any message, then try again")
    finally:
        if own:
            await c.aclose()


class Notifier:
    def __init__(self, db: DB):
        self.db = db

    def email_ready(self) -> bool:
        cfg = self.db.setting("smtp")
        return bool(cfg.get("host") and cfg.get("to"))

    def telegram_ready(self) -> bool:
        cfg = self.db.setting("telegram")
        return bool(cfg.get("enabled", True) and cfg.get("bot_token") and cfg.get("chat_id"))

    def buttons_on(self) -> bool:
        """Buttons go to a private chat only: in a group anyone could press them."""
        cfg = self.db.setting("telegram")
        return self.telegram_ready() and bool(cfg.get("buttons")) and str(cfg["chat_id"]).strip().isdigit()

    def configured(self) -> bool:
        return self.email_ready() or self.telegram_ready()

    async def _email(self, subject: str, body: str) -> str | None:
        try:
            await asyncio.to_thread(_send, self.db.setting("smtp"), subject, body)
            return None
        except Exception as e:  # noqa: BLE001
            log.warning("email failed: %s", e)
            return f"email: {type(e).__name__}: {e}"

    async def _telegram(self, subject: str, body: str, buttons: list | None = None) -> str | None:
        cfg = self.db.setting("telegram")
        try:
            await telegram_send(cfg["bot_token"], str(cfg["chat_id"]), subject, body,
                                buttons=buttons if buttons and self.buttons_on() else None)
            return None
        except Exception as e:  # noqa: BLE001 - never let a failed alert stop a catch
            err = _hide(f"{type(e).__name__}: {e}", cfg.get("bot_token", ""))
            log.warning("telegram failed: %s", err)
            return f"telegram: {err}"

    # ---------------------------------------------------------------- quiet hours
    def quiet(self, hour: int | None = None) -> bool:
        cfg = self.db.setting("quiet")
        if not cfg["enabled"]:
            return False
        h, a, b = datetime.now().hour if hour is None else hour, int(cfg["from"]), int(cfg["to"])  # this PC's own time
        return a <= h < b if a < b else h >= a or h < b

    def held(self) -> int:
        return self.db.one("SELECT COUNT(*) n FROM held_alerts")["n"]

    async def flush(self) -> int:
        """The night's alerts as one message, once the quiet hours are over."""
        rows = self.db.q("SELECT * FROM held_alerts ORDER BY id")
        if not rows or self.quiet():
            return 0
        self.db.x("DELETE FROM held_alerts WHERE id <= ?", (rows[-1]["id"],))
        if len(rows) == 1:
            await self.send(rows[0]["event"], rows[0]["subject"], rows[0]["body"], force=True)
        else:
            await self.send("held", f"{len(rows)} alerts from the quiet hours", "\n\n".join(f"{r['subject']}\n{r['body'][:900]}" for r in rows), force=True)
        return len(rows)

    async def loop(self) -> None:
        while True:
            await asyncio.sleep(60)
            try:
                await self.flush()
            except Exception:  # noqa: BLE001
                log.exception("held alerts could not be sent")

    async def send(self, event: str, subject: str, body: str, force: bool = False,
                   channels: tuple[str, ...] = ("email", "telegram"), buttons: list | None = None) -> str | None:
        """Send to every channel that is set up, if this event type is switched on. Returns the errors or None."""
        if not force and not self.db.setting("notify").get(event, True):
            return None
        if not force and event not in URGENT and "needs attention" not in subject and self.configured() and self.quiet():
            self.db.x("INSERT INTO held_alerts(at, event, subject, body) VALUES (?,?,?,?)", (now_iso(), event, subject, body))
            return None
        jobs = []
        if "email" in channels and self.email_ready():
            jobs.append(self._email(subject, body))
        if "telegram" in channels and self.telegram_ready():
            jobs.append(self._telegram(subject, body, buttons))
        if not jobs:
            return {("email",): "SMTP is not configured",
                    ("telegram",): "Telegram is not set up: add the bot token and chat ID"}.get(
                tuple(channels), "no alert channel is set up")
        errs = [e for e in await asyncio.gather(*jobs) if e]
        return "; ".join(errs) or None
