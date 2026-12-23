"""Above.com Registrar API (https://www.above.com/manual/api/reg/).

Bearer-token auth, XML answers; success is <results code="100">. Above.com allows
one register request at a time (error 532), so this adapter races with max_in_flight=1.
It has no per-domain availability check: check() reports the TLD price only."""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET

from .base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT, CheckResult, Field, Note, Registrar, RegisterResult, number

API = "https://www.above.com/registrar/api/query.html"
TAKEN_CODES = {"601", "608"}           # already registered / not available
RATE_CODES = {"532", "609"}            # multiple connections not allowed / register limit reached
DOWN_CODES = {"500"}                   # system unavailable


class AboveRegistrar(Registrar):
    key = "above"
    homes = (API,)
    label = "Above.com"
    protocol = "XML · query.html"
    rate_note = "1 register request at a time"
    max_in_flight = 1
    fields = [
        Field("api_key", "API key (from Above.com support)", secret=True),
        Field("contact_id", "Contact ID (optional; account default if empty)", required=False, default=""),
    ]

    _prices: dict[str, float] = {}
    _prices_at: float = 0.0

    async def _call(self, params: dict):
        r = await self.client.get(API, params=params, headers={"Authorization": f"Bearer {self.config['api_key']}"})
        root = ET.fromstring(r.text)
        return r, root, root.get("code", ""), (root.findtext("msg") or "").strip()

    async def _check(self, domain):
        tld = domain.split(".", 1)[1].lower()
        if time.time() - self._prices_at > 3600:
            _, root, code, msg = await self._call({"query": "pricing"})
            if code != "100":
                return CheckResult(None, message=f"{code} {msg}".strip())
            prices = {}
            for r in root.findall("r"):
                try:
                    prices[r.get("tld", "").lower()] = float((r.findtext("register") or "").strip())
                except ValueError:
                    pass
            self._prices, self._prices_at = prices, time.time()
        if tld not in self._prices:
            return CheckResult(None, message=f".{tld} is not sold by Above.com")
        return CheckResult(None, self._prices[tld], message="Above.com has no availability check; price is per TLD")

    async def _register(self, domain, years, coupon=""):
        params = {"query": "register", "domain": domain}
        if self.config["contact_id"]:
            params["contact_id"] = self.config["contact_id"]
        r, _, code, msg = await self._call(params)
        if code == "100":
            return RegisterResult(CAUGHT, "registered", code, r.status_code)
        status = TAKEN if code in TAKEN_CODES else RATE_LIMITED if code in RATE_CODES else \
            TIMEOUT if code in DOWN_CODES else ERROR
        return RegisterResult(status, msg or f"code {code}", code, r.status_code)

    async def _ready(self):
        _, root, code, msg = await self._call({"query": "balance"})
        if code != "100":
            return [Note("fail", f"{code} {msg}".strip())]
        notes = [Note("ok", "The API key works"), *self.balance_note(number("".join(root.itertext()).strip()))]
        if not self.config["contact_id"]:
            notes.append(Note("warn", "No contact ID: Above.com uses the default contact of each TLD, and refuses "
                              "the order (606) if there is none"))
        return notes
