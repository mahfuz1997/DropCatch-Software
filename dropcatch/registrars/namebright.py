"""NameBright API (https://api.namebright.com/documentation). NameBright is DropCatch.com's sister registrar.

An order is paid from the funded balance, with the account's default contacts and nameservers."""

from __future__ import annotations

import time

from .base import CAUGHT, TIMEOUT, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text, number

API = "https://api.namebright.com"


class NameBrightRegistrar(Registrar):
    key = "namebright"
    homes = (API,)
    label = "NameBright"
    protocol = "REST · OAuth"
    rate_note = "Request limit not published; IP allow list required"
    min_gap = 1.0
    fields = [
        Field("client_id", "API client ID", help="Made on NameBright under API management, e.g. nb:account:app"),
        Field("client_secret", "API client secret", secret=True),
    ]

    _token = ""
    _until = 0.0

    async def _sign_in(self):
        await self._auth()

    async def _auth(self) -> dict:
        if not self._token or time.monotonic() > self._until:
            r = await self.client.post(f"{API}/auth/token", data={
                "grant_type": "client_credentials", "client_id": self.config["client_id"],
                "client_secret": self.config["client_secret"]})
            d = json_or_text(r)
            self._token = str(d.get("access_token") or "")
            if not self._token:
                raise RuntimeError("NameBright: this computer's IP isn't on the API client's allow list" if r.status_code == 403
                                   else f"NameBright login failed: {self._text(r, d)}")
            self._until = time.monotonic() + max(60.0, (number(d.get("expires_in")) or 1800) - 120)
        return {"Authorization": f"Bearer {self._token}"}

    @staticmethod
    def _text(r, d) -> str:
        return str(d.get("detail") or d.get("title") or d.get("message") or d.get("_text") or f"HTTP {r.status_code}")

    async def _call(self, method, path, **kw):
        r = await self.client.request(method, f"{API}/{path}", headers=await self._auth(), **kw)
        if r.status_code == 401:  # the session ended early
            self._token = ""
            r = await self.client.request(method, f"{API}/{path}", headers=await self._auth(), **kw)
        return r, json_or_text(r)

    async def _check(self, domain):
        r, d = await self._call("GET", f"purchase/availability/{domain}")
        if r.status_code != 200 or not d.get("status"):
            return CheckResult(None, message=self._text(r, d))
        promo = d.get("promotion") if isinstance(d.get("promotion"), dict) else {}
        return CheckResult(d["status"] == "AvailableForRegistration",
                           number(promo.get("promotionPrice")) or number(d.get("unitPrice")))

    async def _register(self, domain, years, coupon=""):
        r, d = await self._call("POST", "purchase/register", json={"domainName": domain, "years": years})
        if r.status_code == 409:
            return RegisterResult(TIMEOUT, "an earlier request for this name is still being processed", "PENDING", 409)
        if r.status_code not in (200, 201, 202):
            return self.fail(self._text(r, d), "", r.status_code)

        async def poll():  # paid; ordering again would pay twice, so wait until the name shows up in the account
            return RegisterResult(CAUGHT, "registered", "", 200, number(d.get("totalPrice"))) \
                if await self._owned(domain) else None
        return await self.follow(domain, poll)

    async def _owned(self, domain):
        r, d = await self._call("GET", f"domains/{domain}")
        if r.status_code == 200:
            return str(d.get("domainName") or "").lower() == domain
        return False if r.status_code == 404 else None

    async def _ready(self):
        r, d = await self._call("GET", "account")
        if r.status_code != 200 or "wallet" not in d:
            return [Note("fail", self._text(r, d))]
        fund = ((d.get("wallet") or {}).get("fundedAccount") or {})
        amount = next((number(v) for v in (fund.get("fundedBalance"), fund.get("balance"), d.get("accountBalance"))
                       if v is not None), None)
        return [Note("ok", "The API client and IP work"), *self.balance_note(amount),
                Note("warn", "NameBright doesn't show this here: the API client needs the Register Domains permission")]
