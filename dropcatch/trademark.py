"""Is the name someone's trademark? Asks the EU trademark register (EUIPO's free Trademark Search API).

It needs a free client ID and secret from dev.euipo.europa.eu. The US register has no free search by word, so a clear
answer here is not a clear answer everywhere. Answers are looked up ahead of the drop and kept for a month: the
moment a name falls free, only the stored answer is read.

A made-up word (Zorvexa) that is registered exactly is a conflict: that is what a complaint takes a domain away for.
Ordinary words (River, Solar Panel) are nearly all registered by somebody for something, so those are only noted.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import timedelta

import httpx

from .clock import utcnow
from .db import DB, now_iso

log = logging.getLogger("dropcatch.trademark")

TOKEN_URL = "https://euipo.europa.eu/cas-server-webapp/oidc/accessToken"
API = "https://api.euipo.europa.eu/trademark-search/trademarks"
DEAD = ("WITHDRAWN", "REFUSED", "CANCELLED", "SURRENDERED", "EXPIRED", "REMOVED_FROM_REGISTER")
FIELD = "wordMarkSpecification.verbalElement"
KEEP_DAYS = 30


def squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def spellings(name: str, words: list[str]) -> list[str]:
    """How a mark for this name may be written: bluefox, blue fox, blue-fox, each in the usual cases."""
    forms = {name, name.replace("-", ""), name.replace("-", " ")}
    if len(words) > 1 and squash("".join(words)) == squash(name):
        forms |= {" ".join(words), "-".join(words)}
    return sorted({v for f in forms if f.strip() for v in (f.lower(), f.upper(), f.title(), f.capitalize())})


def query(name: str, words: list[str]) -> str:
    ors = " or ".join(f'{FIELD}=="{v}"' for v in spellings(name, words))
    return f"({ors}) and status=out=({','.join(DEAD)})"


class Trademarks:
    def __init__(self, db: DB, scores, client: httpx.AsyncClient | None = None):
        self.db, self.scores, self._client = db, scores, client
        self._token: tuple[str, float] = ("", 0.0)
        self.error = ""
        self._quiet = 0.0  # after a failure, buying doesn't wait for the register again until this moment

    def config(self) -> dict:
        return self.db.setting("trademarks")

    def ready(self) -> bool:
        c = self.config()
        return bool(c.get("client_id") and c.get("client_secret"))

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=15)
        return self._client

    async def aclose(self) -> None:
        if self._client:
            await self._client.aclose()

    async def _auth(self) -> str:
        if self._token[1] > time.monotonic():
            return self._token[0]
        c = self.config()
        r = await self.client.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": c["client_id"],
                                                    "client_secret": c["client_secret"], "scope": "uid"})
        d = r.json() if "json" in r.headers.get("content-type", "") else {}
        if r.status_code != 200 or not d.get("access_token"):
            raise RuntimeError(f"EUIPO refused the client ID and secret (HTTP {r.status_code})")
        self._token = (d["access_token"], time.monotonic() + max(30, int(d.get("expires_in") or 300) - 60))
        return self._token[0]

    async def search(self, q: str) -> list[dict]:
        for again in (True, False):
            r = await self.client.get(API, params={"query": q, "page": 0, "size": 25}, headers={
                "Authorization": f"Bearer {await self._auth()}", "X-IBM-Client-Id": self.config()["client_id"],
                "Accept": "application/json"})
            if r.status_code == 401 and again:
                self._token = ("", 0.0)
                continue
            break
        if r.status_code != 200:
            raise RuntimeError({401: "EUIPO refused the client ID", 403: "this EUIPO app isn't subscribed to Trademark "
                                "Search", 429: "EUIPO's request limit is reached"}.get(r.status_code,
                                                                                      f"EUIPO answered HTTP {r.status_code}"))
        rows = r.json().get("trademarks")
        if not isinstance(rows, list):
            raise RuntimeError("EUIPO's answer could not be read")
        return rows

    def reset(self) -> None:
        self._token, self.error, self._quiet = ("", 0.0), "", 0.0

    # ---------------------------------------------------------------- one name
    async def look(self, domain: str) -> dict:
        name = domain.partition(".")[0]
        s = self.scores.score(domain)
        words = list(s.words or []) if s else []
        try:
            rows = await self.search(query(name, words))
        except Exception as e:  # noqa: BLE001 - no answer says nothing about the name
            self.error = str(e)[:200] or type(e).__name__
            raise
        self.error = ""
        marks = []
        for r in rows:
            text = (r.get("wordMarkSpecification") or {}).get("verbalElement") or ""
            if squash(text) == squash(name) and r.get("status") not in DEAD:
                marks.append({"mark": text[:80], "number": str(r.get("applicationNumber") or ""), "status": r.get("status"),
                              "classes": r.get("niceClasses") or [],
                              "owner": ((r.get("applicants") or [{}])[0] or {}).get("name") or ""})
        coined = not words or (s is not None and s.type == "Brandable")
        level = "clear" if not marks else "conflict" if coined else "common"
        self.db.x("INSERT INTO trademarks(domain, checked_at, level, marks) VALUES (?,?,?,?) ON CONFLICT(domain) DO UPDATE "
                  "SET checked_at=excluded.checked_at, level=excluded.level, marks=excluded.marks",
                  (domain, now_iso(), level, json.dumps(marks[:10])))
        return self.known(domain)

    def known(self, domain: str) -> dict | None:
        r = self.db.one("SELECT * FROM trademarks WHERE domain=? AND checked_at > ?",
                        (domain, (utcnow() - timedelta(days=KEEP_DAYS)).isoformat()))
        if r:
            r["marks"] = json.loads(r["marks"] or "[]")
        return r

    async def why_not(self, domain: str, wait: float = 4.0) -> str | None:
        """Why auto-register must leave this name, or None. Asks the register only when there is no stored answer, and
        for `wait` seconds at most: with no answer the name is bought, as it would be without this check."""
        if not self.ready() or not self.config().get("block", True):
            return None
        r = self.known(domain)
        if r is None:
            if time.monotonic() < self._quiet:
                return None
            try:
                r = await asyncio.wait_for(self.look(domain), wait)
            except Exception:  # noqa: BLE001
                self._quiet = time.monotonic() + 600
                return None
        if r and r["level"] == "conflict":
            m = r["marks"][0]
            return f"{m['mark']} is a registered EU trademark{' of ' + m['owner'] if m['owner'] else ''}: not auto-registered"
        return None

    # ---------------------------------------------------------------- ahead of the drop
    def due(self, limit: int = 20) -> list[str]:
        return [r["domain"] for r in self.db.q(
            "SELECT w.domain FROM watches w LEFT JOIN trademarks t ON t.domain=w.domain AND t.checked_at > ? "
            "WHERE w.mode='auto' AND w.status NOT IN ('secured','lost','needs_attention') AND t.domain IS NULL "
            "ORDER BY w.estimated_drop IS NULL, w.estimated_drop LIMIT ?",
            ((utcnow() - timedelta(days=KEEP_DAYS)).isoformat(), limit))]

    async def loop(self) -> None:
        while True:
            pause = 60
            try:
                if self.ready() and self.config().get("block", True):
                    for d in self.due():
                        await self.look(d)
                        await asyncio.sleep(1)
            except Exception as e:  # noqa: BLE001 - shown under Settings
                log.warning("trademark check: %s", e)
                pause = 900
            await asyncio.sleep(pause)
