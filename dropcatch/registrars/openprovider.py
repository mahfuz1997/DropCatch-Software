"""OpenProvider REST API v1beta."""

from __future__ import annotations

import time

from .base import COUPON_FIELDS, CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

API = "https://api.openprovider.eu/v1beta"


class OpenProviderRegistrar(Registrar):
    key = "openprovider"
    label = "OpenProvider"
    protocol = "REST · v1beta"
    rate_note = "about 100/min"
    fields = [
        Field("username", "Username"),
        Field("password", "Password", secret=True),
        Field("handle", "Customer handle (owner/admin/tech/billing)", help="e.g. AB123456-US"),
        *COUPON_FIELDS,
    ]
    supports_coupon = True

    _token: str = ""
    _token_at: float = 0.0

    async def _auth(self):
        if self._token and time.time() - self._token_at < 3600 * 12:
            return {"Authorization": f"Bearer {self._token}"}
        r = await self.client.post(f"{API}/auth/login",
                                   json={"username": self.config["username"], "password": self.config["password"]})
        d = json_or_text(r)
        self._token = (d.get("data") or {}).get("token", "")
        if not self._token:
            raise RuntimeError(d.get("desc", "OpenProvider login failed"))
        self._token_at = time.time()
        return {"Authorization": f"Bearer {self._token}"}

    async def _check(self, domain):
        sld, tld = self.split(domain)
        r = await self.client.post(f"{API}/domains/check", headers=await self._auth(),
                                   json={"domains": [{"name": sld, "extension": tld}], "with_price": True})
        d = json_or_text(r)
        res = ((d.get("data") or {}).get("results") or [{}])[0]
        if d.get("code") not in (0, None) and not res:
            return CheckResult(None, message=d.get("desc", "check failed"))
        price = (((res.get("price") or {}).get("reseller") or {}).get("price"))
        return CheckResult(res.get("status") == "free", price, premium=bool(res.get("is_premium")))

    async def _register(self, domain, years, coupon=""):
        sld, tld = self.split(domain)
        h = self.config["handle"]
        body = {"domain": {"name": sld, "extension": tld}, "period": years, "autorenew": "off",
                "owner_handle": h, "admin_handle": h, "tech_handle": h, "billing_handle": h}
        if coupon:
            body["promo_code"] = coupon
        r = await self.client.post(f"{API}/domains", json=body, headers=await self._auth())
        d = json_or_text(r)
        if d.get("code") == 0:
            return RegisterResult(CAUGHT, (d.get("data") or {}).get("status", "registered"), "0", r.status_code)
        return self.fail(d.get("desc", d.get("_text", "")), str(d.get("code", "")), r.status_code)
