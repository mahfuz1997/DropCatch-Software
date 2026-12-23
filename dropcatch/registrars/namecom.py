"""Name.com Core API v1 (replaces the deprecated v4)."""

from __future__ import annotations

from .base import (owned_rows, COUPON_FIELDS, CAUGHT, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text, number)

PROD = "https://api.name.com/core/v1"
TEST = "https://api.dev.name.com/core/v1"


class NameComRegistrar(Registrar):
    key = "namecom"
    homes = (PROD, TEST)
    label = "Name.com"
    protocol = "REST · Core v1"
    rate_note = "Name.com's API terms forbid drop catching: use it for ordinary registrations only"
    min_gap = 1.2
    fields = [
        Field("username", "Username", help="For the test environment, your username with -test at the end"),
        Field("api_token", "API token", secret=True),
        Field("test", "Use test environment", kind="bool", required=False, default=False),
        *COUPON_FIELDS,
    ]
    supports_coupon = True

    @property
    def base(self):
        return TEST if self.config["test"] else PROD

    async def _send(self, method, path, **kw):
        r = await self.client.request(method, f"{self.base}{path}",
                                      auth=(self.config["username"], self.config["api_token"]), **kw)
        return r, json_or_text(r)

    @staticmethod
    def _err(r, d) -> str:
        parts = [d.get("message") or d.get("_text"), d.get("details")]
        return " ".join(str(p) for p in parts if p) or f"HTTP {r.status_code}"

    async def _check(self, domain):
        r, d = await self._send("POST", "/domains:checkAvailability", json={"domainNames": [domain]})
        if r.status_code != 200:
            return CheckResult(None, message=self._err(r, d))
        res = (d.get("results") or [{}])[0]
        normal = res.get("purchaseType") in (None, "", "registration")
        return CheckResult(bool(res.get("purchasable")) and normal, res.get("purchasePrice"),
                           premium=bool(res.get("premium")), renewal=number(res.get("renewalPrice")),
                           message="" if normal else f"only for sale as {res['purchaseType']}")

    async def _register(self, domain, years, coupon=""):
        # Without purchasePrice Name.com refuses premium names, so a surprise price is never paid.
        body = {"domain": {"domainName": domain}, "years": years}
        if coupon:
            body["promoCode"] = coupon
        r, d = await self._send("POST", "/domains", json=body, headers={"X-Idempotency-Key": self.idem(domain)})
        if r.status_code in (200, 201) and (d.get("order") or d.get("totalPaid") is not None):
            return RegisterResult(CAUGHT, "registered", "", r.status_code, d.get("totalPaid"))
        return self.fail(self._err(r, d), "", r.status_code)

    async def _names(self, page):
        r, d = await self._send("GET", "/domains", params={"perPage": 1000, "page": page + 1})
        if r.status_code != 200:
            raise RuntimeError(self._err(r, d))
        return owned_rows(d.get("domains") or []), bool(d.get("nextPage"))

    async def _owned(self, domain):
        r, _ = await self._send("GET", f"/domains/{domain}")
        return {200: True, 404: False}.get(r.status_code)

    sets_ns = True

    async def _nameservers(self, domain, hosts):
        r, d = await self._send("POST", f"/domains/{domain}:setNameservers", json={"nameservers": hosts})
        return "" if r.status_code == 200 else str(d.get("message") or d.get("_text") or f"HTTP {r.status_code}")

    async def _ready(self):
        ban = Note("warn", "Name.com's API terms prohibit drop-catching tools. Racing here risks the account; "
                   "keep it for ordinary registrations")
        r, d = await self._send("GET", "/accountinfo/balance")
        if r.status_code != 200 or "balance" not in d:
            return [Note("fail", self._err(r, d)), ban]
        return [Note("ok", "The username and token work"), *self.balance_note(number(d.get("balance"))), ban]
