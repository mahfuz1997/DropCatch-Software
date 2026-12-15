"""NameSilo API (JSON responses)."""

from __future__ import annotations

from .base import COUPON_FIELDS, CAUGHT, RATE_LIMITED, CheckResult, Field, Registrar, RegisterResult, json_or_text

API = "https://www.namesilo.com/api"
OK_CODES = {"300", "301", "302"}


class NameSiloRegistrar(Registrar):
    key = "namesilo"
    label = "NameSilo"
    protocol = "REST · api"
    rate_note = "about 1 request/second"
    fields = [Field("api_key", "API key", secret=True), *COUPON_FIELDS]
    supports_coupon = True

    async def _call(self, op, params):
        r = await self.client.get(f"{API}/{op}", params={"version": 1, "type": "json",
                                                         "key": self.config["api_key"], **params})
        return r, json_or_text(r).get("reply", {})

    async def _check(self, domain):
        _, reply = await self._call("checkRegisterAvailability", {"domains": domain})
        if str(reply.get("code")) not in OK_CODES:
            return CheckResult(None, message=reply.get("detail", "check failed"))
        avail = reply.get("available") or {}
        entry = avail.get("domain") if isinstance(avail, dict) else None
        if isinstance(entry, list):
            entry = entry[0] if entry else None
        if isinstance(entry, dict):
            return CheckResult(True, float(entry.get("price", 0)) or None, premium=entry.get("premium") == 1)
        return CheckResult(bool(entry))

    async def _register(self, domain, years, coupon=""):
        params = {"domain": domain, "years": years}
        if coupon:
            params["coupon"] = coupon
        r, reply = await self._call("registerDomain", params)
        code = str(reply.get("code", ""))
        if code in OK_CODES:
            return RegisterResult(CAUGHT, reply.get("detail", "registered"), code, r.status_code)
        if code == "116":  # "too many requests"
            return RegisterResult(RATE_LIMITED, reply.get("detail", "rate limited"), code, r.status_code)
        return self.fail(reply.get("detail", "failed"), code, r.status_code)
