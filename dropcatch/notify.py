"""Email notifications over any SMTP server (Gmail: smtp.gmail.com:587 + an app password)."""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

from .db import DB

log = logging.getLogger("dropcatch.notify")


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


class Notifier:
    def __init__(self, db: DB):
        self.db = db

    def configured(self) -> bool:
        cfg = self.db.setting("smtp")
        return bool(cfg.get("host") and cfg.get("to"))

    async def send(self, event: str, subject: str, body: str, force: bool = False) -> str | None:
        """Send if SMTP is set up and this event type is switched on. Returns an error or None."""
        if not force and not self.db.setting("notify").get(event, True):
            return None
        if not self.configured():
            return "SMTP is not configured"
        try:
            await asyncio.to_thread(_send, self.db.setting("smtp"), subject, body)
            return None
        except Exception as e:  # noqa: BLE001
            log.warning("email failed: %s", e)
            return f"{type(e).__name__}: {e}"
