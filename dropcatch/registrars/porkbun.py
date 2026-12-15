"""Porkbun JSON API v3."""

from __future__ import annotations

from .base import CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

API = "https://api.porkbun.com/api/json/v3"


class PorkbunRegistrar(Registrar):
    key = "porkbun"
    label = "Porkbun"
    protocol = "REST · v3"
    rate_note = "domain checks are rate limited (about 1 per 10s)"
    fields = [Field("api_key", "API key", secret=True), Field("secret_key", "Secret API key", secret=True)]

    async def _post(self, path, extra=None):
        body = {"apikey": self.config["api_key"], "secretapikey": self.config["secret_key"], **(extra or {})}
        r = await self.client.post(f"{API}{path}", json=body)
        return r, json_or_text(r)

    async def _check(self, domain):
        _, d = await self._post(f"/domain/checkDomain/{domain}")
        if d.get("status") != "SUCCESS":
            return CheckResult(None, message=d.get("message", "check failed"))
        resp = d.get("response") or {}
        price = float(resp["price"]) if resp.get("price") else None
        return CheckResult(resp.get("avail") == "yes", price, premium=resp.get("premium") == "yes")

    async def _register(self, domain, years, coupon=""):
        chk = await self._check(domain)
        if not chk.available:
            return self.fail(chk.message or "not available", "not_available")
        cost = int(round((chk.price or 0) * 100 * years))
        r, d = await self._post(f"/domain/create/{domain}", {"cost": cost, "agreeToTerms": "yes"})
        if d.get("status") == "SUCCESS":
            return RegisterResult(CAUGHT, "registered", "", r.status_code, chk.price)
        return self.fail(d.get("message", "failed"), d.get("code", ""), r.status_code)
