"""Dynadot API3 (JSON)."""

from __future__ import annotations

from .base import COUPON_FIELDS, CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

API = "https://api.dynadot.com/api3.json"


class DynadotRegistrar(Registrar):
    key = "dynadot"
    label = "Dynadot"
    protocol = "REST · api3.json"
    rate_note = "depends on account tier; one request at a time on regular accounts"
    fields = [Field("api_key", "API key", secret=True),
              Field("currency", "Currency", required=False, default="USD"), *COUPON_FIELDS]
    supports_coupon = True

    async def _call(self, params):
        r = await self.client.get(API, params={"key": self.config["api_key"], **params})
        return r, json_or_text(r)

    async def _check(self, domain):
        _, d = await self._call({"command": "search", "domain0": domain, "show_price": 1,
                                 "currency": self.config["currency"]})
        # Errors such as a bad key come back under "Response", not "SearchResponse".
        resp = d.get("SearchResponse") or d.get("Response") or {}
        if str(resp.get("ResponseCode")) != "0":
            return CheckResult(None, message=resp.get("Error", "search failed"))
        res = (resp.get("SearchResults") or [{}])[0]
        price = res.get("Price", "")
        num = None
        for tok in str(price).replace(",", "").split():
            try:
                num = float(tok)
                break
            except ValueError:
                continue
        return CheckResult(res.get("Available") == "yes", num, self.config["currency"])

    async def _register(self, domain, years, coupon=""):
        params = {"command": "register", "domain": domain, "duration": years, "currency": self.config["currency"]}
        if coupon:
            params["coupon"] = coupon
        r, d = await self._call(params)
        resp = d.get("RegisterResponse") or d.get("Response") or {}
        if str(resp.get("ResponseCode")) == "0" and resp.get("Status", "success") == "success":
            return RegisterResult(CAUGHT, "registered", "", r.status_code)
        return self.fail(resp.get("Error", d.get("_text", "failed")), str(resp.get("ResponseCode", "")),
                         r.status_code)
