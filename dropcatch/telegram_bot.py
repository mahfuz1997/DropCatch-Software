"""The buttons under Telegram alerts: Register, Skip and Stop all buying.

Optional. The app asks Telegram for presses, so nothing has to reach this computer from outside. Only presses from the
private chat saved in Settings count, and buying takes a second press: the first answers with the price. Telegram gives
a bot's messages to one program at a time, so one copy of DropCatch, on your PC or your server, can have this on.
"""
from __future__ import annotations

import asyncio
import logging
import time
import zlib

import httpx

from .choice import pick
from .db import DB
from .money import is_real
from .notify import TELEGRAM_API, UPDATES, _hide, chat_of, keyboard

log = logging.getLogger("dropcatch.telegram")

CONFIRM_SECONDS = 300  # an old "Yes" can't buy a name hours later, after the app was off
POLL = 50


class TelegramBot:
    def __init__(self, db: DB, watcher, notifier, stop_buying):
        self.db, self.watcher, self.notifier, self.stop_buying = db, watcher, notifier, stop_buying
        self.error = ""
        self.last_chat: tuple[str, dict] | None = None  # (token, chat) that last wrote to the bot
        self._asked: dict[str, float] = {}
        self._offset: tuple[str, int] = ("", 0)
        self._client: httpx.AsyncClient | None = None
        self._tasks: set[asyncio.Task] = set()

    def on(self) -> bool:
        return self.notifier.buttons_on()

    async def _call(self, method: str, http_timeout: float = 20, **args) -> object:
        token = self.db.setting("telegram")["bot_token"]
        if self._client is None:
            self._client = httpx.AsyncClient()
        r = await self._client.post(f"{TELEGRAM_API}/bot{token}/{method}", json=args, timeout=http_timeout)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or not data.get("ok"):
            raise RuntimeError("another program, or another copy of DropCatch, is using this bot" if r.status_code == 409
                               else f"Telegram said: {data.get('description') or f'HTTP {r.status_code}'}")
        return data.get("result")

    # ---------------------------------------------------------------- one press
    def _watch(self, ref: str) -> dict | None:
        wid, _, crc = ref.partition(":")
        w = self.db.one("SELECT * FROM watches WHERE id=?", (int(wid),)) if wid.isdigit() else None
        return w if w and f"{zlib.crc32(w['domain'].encode()):x}" == crc else None

    async def _price(self, w: dict) -> tuple[str, str]:
        """(where it would be bought, its price in words)."""
        reg = pick(self.db, self.watcher.pool, w["registrar"], w["domain"])
        try:
            chk = await asyncio.wait_for(reg.check(w["domain"]), 10)
            price = f" for ${chk.price:,.2f}" if chk.price is not None else ""
        except Exception:  # noqa: BLE001 - you can still say yes
            price = ""
        return reg.label + ("" if is_real(reg) else " (simulated)"), price

    async def press(self, q: dict) -> str:
        """Act on a pressed button. Returns the short answer Telegram shows."""
        msg, data = q.get("message") or {}, str(q.get("data") or "")
        chat, mine = (msg.get("chat") or {}).get("id"), str(self.db.setting("telegram")["chat_id"]).strip()
        if str(chat) != mine or str((q.get("from") or {}).get("id")) != mine:
            return "This isn't your bot."
        mid = msg.get("message_id")

        async def keys(rows):
            await self._call("editMessageReplyMarkup", chat_id=chat, message_id=mid, reply_markup=keyboard(rows))

        async def say(text):
            await self._call("sendMessage", chat_id=chat, text=text, reply_to_message_id=mid, allow_sending_without_reply=True)

        if data == "x":
            err = await self.stop_buying()
            await say("All buying is stopped. Resume it in the app." + (f"\n\nYour server didn't get this: {err}. It may "
                                                                       "still buy names." if err else ""))
            return "Stopped"
        what, _, ref = data.partition(":")
        w = self._watch(ref)
        if not w:
            await keys([])
            return "This name is no longer in Auto-register."
        if w["status"] in ("secured", "lost"):
            await keys([])
            return "You have it already." if w["status"] == "secured" else "Someone else has it."
        from .jobs import buttons_for
        if what == "r":
            at, price = await self._price(w)
            self._asked[ref] = time.monotonic()
            await keys([[(f"Yes, register{price}", f"y:{ref}"), ("Cancel", f"c:{ref}")]])
            return f"{w['domain']} at {at}{price}. Press Yes to buy it."
        if what == "c":
            self._asked.pop(ref, None)
            await keys(buttons_for(w))
            return "Not bought"
        if what == "s":
            self.db.x("DELETE FROM watches WHERE id=?", (w["id"],))
            await keys([])
            await say(f"{w['domain']} is skipped and removed from Auto-register.")
            return "Skipped"
        if what == "y":
            asked = self._asked.pop(ref, None)
            if asked is None or time.monotonic() - asked > CONFIRM_SECONDS:
                await keys(buttons_for(w))
                return "That was too long ago. Press Register again."
            await keys([])
            res = await self.watcher.register_now(w["id"], manual=True)
            if not res["ok"]:  # when it worked, the usual alert says so
                await say(f"{w['domain']} was not registered: {res['message']}")
                await keys(buttons_for(w))
            return "Registered" if res["ok"] else "Not registered"
        return ""

    async def _press(self, q: dict) -> None:
        try:
            text = await self.press(q)
        except Exception as e:  # noqa: BLE001
            log.warning("button failed: %s", _hide(str(e), self.db.setting("telegram")["bot_token"]))
            text = "That didn't work. Try again, or use the app."
        try:
            await self._call("answerCallbackQuery", callback_query_id=q.get("id"), text=text[:200])
        except Exception:  # noqa: BLE001 - too old to answer: the messages above were sent anyway
            pass

    # ---------------------------------------------------------------- asking Telegram
    async def poll(self) -> int:
        """Wait up to POLL seconds for something to happen, and act on it."""
        token = self.db.setting("telegram")["bot_token"]
        if self._offset[0] != token:
            self._offset = (token, 0)
        got = await self._call("getUpdates", POLL + 15, offset=self._offset[1], timeout=POLL, allowed_updates=UPDATES) or []
        for u in got:
            self._offset = (token, max(self._offset[1], u["update_id"] + 1))
            if chat := chat_of(u):
                self.last_chat = (token, chat)
            if q := u.get("callback_query"):  # not awaited: a slow purchase must not hold up Stop all buying
                t = asyncio.create_task(self._press(q))
                self._tasks.add(t)
                t.add_done_callback(self._tasks.discard)
        return len(got)

    def state(self) -> dict:
        return {"on": self.on(), "error": self.error if self.on() else ""}

    async def loop(self) -> None:
        wait = 5
        while True:
            if not self.on():
                self.error = ""
                await asyncio.sleep(5)
                continue
            try:
                await self.poll()
                self.error, wait = "", 5
            except Exception as e:  # noqa: BLE001 - no network, a wrong token, another reader
                self.error = _hide(str(e) or type(e).__name__, self.db.setting("telegram")["bot_token"])[:200]
                await asyncio.sleep(wait)
                wait = min(120, wait * 2)

    async def aclose(self) -> None:
        if self._client:
            await self._client.aclose()
