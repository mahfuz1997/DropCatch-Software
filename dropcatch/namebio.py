"""NameBio's free downloads: daily keyword and extension sales statistics.

NameBio publishes both as CSV files anyone may download without a key, in exchange for attribution (the
app names NameBio.com next to the figures). They are fetched once a day into your own database and are
never shipped with the app. https://api.namebio.com/docs/
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone

from .db import DB, now_iso
from .shelf import download

log = logging.getLogger("dropcatch.namebio")

BASE = "https://api.namebio.com/"
FILES = (("keywords", BASE + "retailstats-download"), ("extensions", BASE + "tldstats-download"))
DROP_ORDER_URL = BASE + "verisign-download"
RETRY_AFTER = timedelta(hours=1)  # after a failed update


class NameBioService:
    def __init__(self, db: DB, scores):
        self.db = db
        self.scores = scores
        self.running = False
        self.hold = lambda: False  # set by the app: a race is on or near, so the daily update waits a little

    def state(self) -> dict:
        return {**(self.db.setting("namebio_state") or {}), "running": self.running,
                "enabled": bool((self.db.setting("namebio") or {}).get("enabled", True))}

    def enable(self, on: bool) -> None:
        self.db.set_setting("namebio", {"enabled": bool(on)})

    def due(self, now: datetime | None = None) -> bool:
        st = self.state()
        if not st["enabled"] or self.running:
            return False
        now = now or datetime.now(timezone.utc)
        if st.get("updated_on") == now.date().isoformat():
            return False
        tried = st.get("tried")
        return not tried or now - datetime.fromisoformat(tried.replace("Z", "+00:00")) >= RETRY_AFTER

    async def update(self) -> dict:
        """Download both statistics files and replace the stored sales statistics."""
        if self.running:
            return {"ok": False, "message": "already running"}
        self.running = True
        now = datetime.now(timezone.utc)
        state = {**(self.db.setting("namebio_state") or {}), "tried": now.isoformat()}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                for kind, url in FILES:
                    path = os.path.join(tmp, kind + ".csv")
                    await download(url, path)
                    with open(path, encoding="utf-8-sig", errors="replace") as f:
                        text = f.read()
                    head = text.partition("\n")[0].lower()
                    if not head.startswith("keyword," if kind == "keywords" else "extension,"):
                        raise ValueError(f"NameBio's {kind} file is not in the expected format")
                    state[kind] = (await asyncio.to_thread(self.scores.import_sales, text))["rows"]
            state.update(ok=True, message="", updated=now_iso(), updated_on=now.date().isoformat())
        except Exception as e:  # noqa: BLE001 - shown in the app; tried again later
            log.warning("NameBio update failed: %s", e)
            state.update(ok=False, message=f"{type(e).__name__}: {e}"[:200])
        finally:
            self.running = False
        self.db.set_setting("namebio_state", state)
        return {"ok": state["ok"], "message": state["message"]}

    async def loop(self) -> None:
        while True:
            try:
                if self.due() and not self.hold():
                    await self.update()
            except Exception:  # noqa: BLE001
                log.exception("NameBio loop failed")
            await asyncio.sleep(60)
