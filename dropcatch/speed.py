"""How far away each registrar's API is from here: the round trip on an open connection, without logging in or buying.

Run on this PC and on your server, it shows which copy should race a registrar's names. It is the network's part only:
how long the registrar takes to handle an order shows in Results, from your real requests.
"""
from __future__ import annotations

import asyncio
import logging
import statistics
import time
from datetime import timedelta

import httpx

from . import ready
from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .proxy import route
from .registrars import REGISTRARS

log = logging.getLogger("dropcatch.speed")

HOSTS = {
    "above": "https://www.above.com/", "alibaba": "https://domain-intl.aliyuncs.com/",
    "centralnic": "https://api.rrpproxy.net/", "cloudflare": "https://api.cloudflare.com/",
    "connectreseller": "https://api.connectreseller.com/", "dynadot": "https://api.dynadot.com/",
    "enom": "https://reseller.enom.com/", "gandi": "https://api.gandi.net/", "gname": "https://api.gname.com/",
    "godaddy": "https://api.godaddy.com/", "joker": "https://dmapi.joker.com/", "namecheap": "https://api.namecheap.com/",
    "internetbs": "https://api.internet.bs/", "inwx": "https://api.domrobot.com/", "namebright": "https://api.namebright.com/", "netim": "https://rest.netim.com/",
    "opensrs": "https://rr-n1-tor.opensrs.net:55443/", "realtimeregister": "https://api.yoursrs.com/", "vercel": "https://api.vercel.com/",
    "namecom": "https://api.name.com/", "namesilo": "https://www.namesilo.com/",
    "openprovider": "https://api.openprovider.eu/", "porkbun": "https://api.porkbun.com/",
    "route53": "https://route53domains.us-east-1.amazonaws.com/", "spaceship": "https://spaceship.dev/",
}
ROUNDS = 7
CLEAR = 15  # ms: a smaller difference changes with every measurement


async def measure(url: str, client: httpx.AsyncClient | None = None, proxy: str | None = None, hangs_up: bool = False) -> dict:
    """{"ms": round trip on an open connection, "open": time to open one}. Any answer counts, a refusal too."""
    c = client or (ready.client(proxy, 10) if hangs_up else None) or httpx.AsyncClient(timeout=10, follow_redirects=False, proxy=proxy)
    took = []
    try:
        for i in range(ROUNDS + 1):
            t = time.perf_counter()
            await c.head(url)
            took.append((time.perf_counter() - t) * 1000)
            if ahead := ready.ahead(c):
                await ahead.settled()  # as in a race: the next connection is open by then
            await asyncio.sleep(0.15 if i else 0)
        return {"ms": round(statistics.median(took[1:])), "open": round(took[0])}
    except httpx.HTTPError as e:
        return {"ms": None, "error": f"no answer ({type(e).__name__})"}
    finally:
        if client is None:
            await c.aclose()


class Speed:
    def __init__(self, db: DB, busy=lambda: False):
        self.db, self.busy = db, busy
        self.running = False

    def state(self) -> dict:
        return self.db.setting("speed_state") or {}

    async def run(self) -> dict:
        """One registrar after another, so they don't slow each other down."""
        if self.running:
            return self.state()
        self.running = True
        try:
            rows = {}
            for a in self.db.accounts(enabled_only=True):
                if url := HOSTS.get(a["registrar"]):
                    try:
                        rows[a["registrar"]] = await measure(url, proxy=route(self.db, a["config"]), hangs_up=REGISTRARS[a["registrar"]].hangs_up)
                    except ValueError as e:
                        rows[a["registrar"]] = {"ms": None, "error": str(e)}
            self.db.set_setting("speed_state", {"at": now_iso(), "rows": rows})
        finally:
            self.running = False
        return self.state()

    def compare(self, server: dict | None) -> dict:
        """This copy beside the server's own measurement, and who is closer."""
        here = self.state()
        mine, theirs = here.get("rows") or {}, (server or {}).get("rows") or {}
        rows = []
        for k in [*mine, *(k for k in theirs if k not in mine)]:
            a, b = (mine.get(k) or {}).get("ms"), (theirs.get(k) or {}).get("ms")
            best = None if a is None or b is None else "same" if abs(a - b) < CLEAR else "here" if a < b else "server"
            rows.append({"registrar": k, "here": a, "server": b, "best": best, "error": (mine.get(k) or {}).get("error"),
                         "server_error": (theirs.get(k) or {}).get("error")})
        won = [r["best"] for r in rows if r["best"] in ("here", "server")]
        text = ""
        if won:
            s = won.count("server")
            text = ("Your server is closer to every registrar here: let it do the racing." if s == len(won) else
                    "This PC is closer to every registrar here: race from it." if not s else
                    "It depends on the registrar: race each name from the copy that is closer to it.")
        return {"at": here.get("at"), "server_at": (server or {}).get("at"), "running": self.running, "rows": rows, "text": text}

    async def loop(self) -> None:
        await asyncio.sleep(90)
        while True:
            try:
                at = parse_dt(self.state().get("at"))
                if (not at or utcnow() - at > timedelta(days=1)) and not self.busy():
                    await self.run()
            except Exception:  # noqa: BLE001
                log.exception("speed test failed")
            await asyncio.sleep(1800)
