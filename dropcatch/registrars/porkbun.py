"""Porkbun JSON API v3."""

from __future__ import annotations

import time

from .base import (owned_rows, CAUGHT, ERROR, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text, number)

API = "https://api.porkbun.com/api/json/v3"
PRICE_FOR = 7200.0  # seconds a price is reused before asking again: longer than a drop window


class PorkbunRegistrar(Registrar):
    key = "porkbun"
    homes = (API,)
    label = "Porkbun"
    protocol = "REST · v3"
    rate_note = "1 registration attempt/second; needs prepaid credit"
    max_in_flight = 1
    min_gap = 1.0
    check_gap = 10.0
    fields = [Field("api_key", "API key", secret=True), Field("secret_key", "Secret API key", secret=True)]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._costs: dict[str, tuple[float, int]] = {}  # tld -> (when, cents a create call must quote)

    async def _post(self, path, extra=None, headers=None):
        body = {"apikey": self.config["api_key"], "secretapikey": self.config["secret_key"], **(extra or {})}
        r = await self.client.post(f"{API}{path}", json=body, headers=headers)
        return r, json_or_text(r)

    async def _check(self, domain):
        _, d = await self._post(f"/domain/checkDomain/{domain}")
        if d.get("status") != "SUCCESS":
            return CheckResult(None, message=d.get("message") or d.get("_text") or "check failed")
        resp = d.get("response") or {}
        price, premium = number(resp.get("price")), resp.get("premium") == "yes"
        if price and not premium:
            # `cost` must equal the price of the registry's minimum term, in cents.
            years = int(number(resp.get("minDuration")) or 1)
            self._costs[self.split(domain)[1]] = (time.monotonic(), round(price * 100) * years)
        return CheckResult(resp.get("avail") == "yes", price, premium=premium,
                           message="already in your account" if resp.get("inYourAccount") else "",
                           renewal=number(((resp.get("additional") or {}).get("renewal") or {}).get("price")))

    async def _prepare(self, domain):
        if time.monotonic() - self._costs.get(self.split(domain)[1], (-1e9, 0))[0] > PRICE_FOR / 4:
            await self._check(domain)

    async def _register(self, domain, years, coupon=""):
        # Checks are far more limited than registrations, so the TLD's price is asked once and reused.
        tld = self.split(domain)[1]
        at, cost = self._costs.get(tld, (0.0, 0))
        if not cost or time.monotonic() - at > PRICE_FOR:
            chk = await self._check(domain)
            if not chk.available:
                return self.fail(chk.message or "not available", "not_available" if chk.available is False else "")
            if chk.premium:
                return RegisterResult(ERROR, "premium name: Porkbun doesn't sell these through its API", "PREMIUM")
            cost = self._costs.get(tld, (0.0, 0))[1]
        r, d = await self._post(f"/domain/create/{domain}", {"cost": cost, "agreeToTerms": "yes"},
                                {"Idempotency-Key": self.idem(domain)})
        if d.get("status") == "SUCCESS":
            return RegisterResult(CAUGHT, "registered", "", r.status_code, (number(d.get("cost")) or cost) / 100)
        msg, code = d.get("message") or d.get("_text") or f"HTTP {r.status_code}", str(d.get("code") or "")
        if any(w in f"{msg} {code}".lower() for w in ("cost", "price")):
            self._costs.pop(tld, None)  # the price changed: ask again next time
        return self.fail(msg, code, r.status_code)

    sets_ns = True

    async def _nameservers(self, domain, hosts):
        r, d = await self._post(f"/domain/updateNs/{domain}", {"ns": hosts})
        return "" if d.get("status") == "SUCCESS" else d.get("message") or d.get("_text") or f"HTTP {r.status_code}"

    async def _names(self, page):
        _, d = await self._post("/domain/listAll", {"start": str(page * 1000)})
        if d.get("status") != "SUCCESS":
            raise RuntimeError(d.get("message") or d.get("_text") or "Porkbun sent no list")
        got = d.get("domains") or []
        return owned_rows(got), len(got) >= 1000

    async def _owned(self, domain):
        chk = await self._check(domain)
        return None if chk.available is None else chk.message == "already in your account"

    async def _ready(self):
        # A rehearsal: every check a real order gets, and no order.
        r, d = await self._post(f"/domain/create/{self.spare_name()}",
                                {"cost": 0, "agreeToTerms": "yes", "dryRun": True})
        if "wouldSucceed" not in d:
            return [Note("fail", f"{d.get('message') or d.get('_text') or f'HTTP {r.status_code}'} {d.get('code') or ''}".strip())]
        notes = [Note("ok", "The keys work"), *self.balance_note((number(d.get("balance")) or 0) / 100)]
        if not d.get("sufficientFunds", True):
            notes.append(Note("fail", "Not enough prepaid credit for a .com. A saved card isn't charged: "
                              "add credit at porkbun.com/account/credit"))
        if d.get("withinMonthlySpendLimit") is False:
            notes.append(Note("fail", "The monthly API spending limit is used up. Raise it at porkbun.com/account/api"))
        elif d.get("monthlySpendLimit") is not None:
            left = (number(d["monthlySpendLimit"]) - (number(d.get("monthlySpendSoFar")) or 0)) / 100
            notes.append(Note("ok" if left >= 50 else "warn", f"${left:,.2f} left of this month's API spending limit"))
        else:
            notes.append(Note("warn", "Porkbun caps API spending at $100 a month until you change it at "
                              "porkbun.com/account/api"))
        notes.append(Note("ok", "Rehearsed an order: it would go through") if d["wouldSucceed"] else
                     Note("fail", f"Rehearsed an order: it would be refused. {d.get('message') or ''}".strip()))
        return notes
