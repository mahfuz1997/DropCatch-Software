"""Two DropCatch copies working together: the one on your PC runs the one on your server.

On the server you create a link key (Settings). On the PC you enter the server's address and that key. The key opens
only the routes under /api/link: see what the server does, give it names to catch, stop it. It can't read or change
registrar accounts, settings or the login. The PC keeps nothing running for names it hands over: the server does the
work, and what it buys is added to the PC's portfolio and spending.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
from urllib.parse import quote, urlsplit

import httpx

from .avoid import Avoid
from .rivals import Use
from .db import DB, now_iso
from .money import Spending

log = logging.getLogger("dropcatch.link")

EVERY = 30
WATCH_FIELDS = ("domain", "score", "status", "mode", "registrar", "estimated_drop", "next_check", "note", "every_min")


# -------------------------------------------------------------------- on the server
def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()  # the key is 256 random bits: no slow hash needed


def new_key(db: DB) -> str:
    key = "dclink_" + secrets.token_urlsafe(32)
    db.set_setting("link_key", {"hash": _hash(key), "at": now_iso()})
    return key


def key_ok(db: DB, header: str | None, setting: str = "link_key") -> bool:
    saved = (db.setting(setting) or {}).get("hash")
    kind, _, key = (header or "").partition(" ")
    return bool(saved and kind.lower() == "bearer" and key and hmac.compare_digest(_hash(key.strip()), saved))


def server_state(svc, version: str) -> dict:
    """What the PC shows about this server. Nothing secret."""
    db = svc.db
    accounts = [{"registrar": a["registrar"]} for a in db.accounts(enabled_only=True)]
    races = db.q("SELECT id, domains, status, started_at, ended_at FROM races ORDER BY id DESC LIMIT 5")
    return {
        "version": version, "accounts": accounts, "clock": svc.clock.status(),
        "spending": {**svc.spending.config(), **{k: v for k, v in svc.spending.totals().items() if k != "orders"}},
        "switches": {k: db.setting(k) for k in ("watch_enabled", "schedule_enabled")},
        "watches": db.q(f"SELECT {', '.join(WATCH_FIELDS)} FROM watches ORDER BY estimated_drop IS NULL, estimated_drop, "
                        "domain LIMIT 2000"),
        "schedules": db.q("SELECT id, domain, start_at, end_at, status, registrar, last_response FROM schedules "
                          "WHERE status NOT IN ('missed') ORDER BY start_at DESC LIMIT 200"),
        "races": races, "speed": svc.speed.state(),
        "purchases": db.q("SELECT id, domain, at, registrar, cost, estimated FROM purchases ORDER BY id DESC LIMIT 200"),
    }


# -------------------------------------------------------------------- on the PC
def check_url(url: str) -> str:
    """The server's address, https only: the key travels with every request."""
    url = str(url or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    p = urlsplit(url)
    url = url.rstrip("/")
    local = p.hostname in ("127.0.0.1", "localhost", "::1")
    if not p.hostname or p.username or p.query or p.fragment or p.scheme not in ("https", "http"):
        raise ValueError("enter your server's address, such as https://drops.example.com")
    if p.scheme == "http" and not local:
        raise ValueError("the address must start with https://, or the link key could be read on the way")
    return url


class Server:
    """The server this copy is linked to, if any."""

    def __init__(self, db: DB, scheduler=None, scores=None, client: httpx.AsyncClient | None = None):
        self.db, self.scheduler, self.scores, self._client = db, scheduler, scores, client
        self.last: dict | None = None
        self.at: str | None = None
        self.error = ""

    def config(self) -> dict:
        return self.db.setting("server")

    def linked(self) -> bool:
        c = self.config()
        return bool(c.get("url") and c.get("link_key"))

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=20, follow_redirects=False)  # the key goes to this address only
        return self._client

    async def aclose(self) -> None:
        if self._client:
            await self._client.aclose()

    async def call(self, method: str, path: str, body: dict | None = None, cfg: dict | None = None) -> dict:
        c = cfg or self.config()
        try:
            r = await self.client.request(method, f"{c['url']}/api/link/{path}", json=body,
                                          headers={"Authorization": f"Bearer {c['link_key']}"})
        except httpx.HTTPError as e:
            raise ConnectionError(f"your server didn't answer ({type(e).__name__})") from e
        try:
            d = r.json()
        except ValueError:
            d = None
        if r.status_code == 401:
            raise PermissionError("your server refused the link key: create a new one there and enter it here")
        if r.status_code >= 400 and isinstance(d, dict) and d.get("detail"):
            raise ValueError(f"your server says: {d['detail']}")
        if r.status_code != 200 or not isinstance(d, dict):
            raise ConnectionError("that address isn't a DropCatch server with version 0.10 or newer")
        return d

    async def save(self, url: str, key: str) -> None:
        """Link to a server. Kept only if it answers."""
        cfg = {"url": check_url(url), "link_key": str(key or "").strip()}
        if not cfg["link_key"]:
            raise ValueError("enter the link key made on your server")
        state = await self.call("GET", "state", cfg=cfg)
        if "watches" not in state:
            raise ConnectionError("that address isn't a DropCatch server with version 0.10 or newer")
        self.db.set_setting("server", cfg)
        self._take(state)

    def unlink(self) -> None:
        self.db.set_setting("server", {"url": "", "link_key": ""})
        self.last, self.at, self.error = None, None, ""

    def _take(self, state: dict) -> None:
        self.last, self.at, self.error = state, now_iso(), ""
        spending = Spending.of(self.db)
        for p in reversed(state.get("purchases") or []):  # what the server bought counts here too
            if not self.db.one("SELECT 1 FROM purchases WHERE domain=? AND registrar=? AND at=?",
                               (p["domain"], p["registrar"], p["at"])):
                spending.record(p["domain"], p["registrar"], None if p["estimated"] else p["cost"], "server", p["at"])

    async def refresh(self) -> None:
        if not self.linked():
            return
        try:
            self._take(await self.call("GET", "state"))
        except (ConnectionError, PermissionError, ValueError) as e:
            self.error = str(e)

    def state(self) -> dict:
        c = self.config()
        return {"linked": self.linked(), "url": c.get("url") or "", "at": self.at, "error": self.error, "server": self.last}

    async def send(self, names: list[str], opts: dict) -> dict:
        """Hand names over: the server watches them, and this copy stops, so a name is never bought twice.

        A name watched here keeps its own settings, and this copy's minimum score, unless `opts` says otherwise."""
        groups: dict[tuple, list[str]] = {}
        held = Avoid(self.db).flags(names)  # the server has its own list, so names you never want bought go there as alerts
        for d in names:
            w = self.db.one("SELECT mode, max_price, min_score, auto_window FROM watches WHERE domain=?", (d,)) or {}
            o = {**w, **opts}
            low = o.get("min_score")
            if self.scores:
                low = self.scores.threshold(float(low) if low not in (None, "") else None) or 0
            mode = "notify" if d in held else o.get("mode") or "auto"
            groups.setdefault((mode, o.get("max_price"), low, bool(o.get("auto_window", True))), []).append(d)
        res: dict = {"added": 0, "names": []}
        try:
            use = Use(self.db)
            for (mode, price, low, window), part in groups.items():
                r = await self.call("POST", "watches", {"domains": part, "taken": {d: t for d in part if (t := use.taken(d)) is not None}, "mode": mode, "max_price": price, "min_score": low,
                                                        "auto_window": window})
                res = {"added": res["added"] + r.get("added", 0), "names": res["names"] + (r.get("names") or [])}
        finally:  # whatever the server took is no longer watched here, even if a later part failed
            self._let_go(res["names"])
        await self.refresh()
        return {**res, "held": sorted(held)}

    def _let_go(self, names: list[str]) -> None:
        self.db.many("DELETE FROM watches WHERE domain=? AND status != 'secured'", [(d,) for d in names], safe=True)
        for r in self.db.among("SELECT id FROM schedules WHERE status NOT IN ('caught','missed') AND domain IN", names):
            self.scheduler.delete(r["id"])  # stops one that is running, too

    async def drop(self, domain: str) -> None:
        await self.call("DELETE", f"watches/{quote(domain, safe='.-')}")
        await self.refresh()

    async def stop_buying(self, stopped: bool) -> str:
        """Pass the stop button on. Returns what went wrong, or ""."""
        if not self.linked():
            return ""
        try:
            await self.call("POST", "stop", {"stopped": stopped})
            await self.refresh()
            return ""
        except (ConnectionError, PermissionError, ValueError) as e:
            return str(e)

    async def loop(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception:  # noqa: BLE001
                log.exception("server link failed")
            await asyncio.sleep(EVERY)
