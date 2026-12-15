"""Gandi API v5 (personal access token)."""

from __future__ import annotations

from .base import CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

API = "https://api.gandi.net/v5"
SANDBOX = "https://api.sandbox.gandi.net/v5"


class GandiRegistrar(Registrar):
    key = "gandi"
    label = "Gandi"
    protocol = "REST · v5"
    rate_note = "about 1000 requests/minute"
    needs_contact = True
    fields = [
        Field("token", "Personal access token", secret=True),
        Field("sharing_id", "Organization (sharing) ID", required=False, default=""),
        Field("sandbox", "Use sandbox", kind="bool", required=False, default=False),
    ]

    @property
    def base(self):
        return SANDBOX if self.config["sandbox"] else API

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.config['token']}"}

    def _params(self, extra=None):
        p = dict(extra or {})
        if self.config["sharing_id"]:
            p["sharing_id"] = self.config["sharing_id"]
        return p

    async def _check(self, domain):
        r = await self.client.get(f"{self.base}/domain/check", params=self._params({"name": domain}),
                                  headers=self.headers)
        d = json_or_text(r)
        if r.status_code != 200:
            return CheckResult(None, message=d.get("message", f"HTTP {r.status_code}"))
        prod = (d.get("products") or [{}])[0]
        price = None
        for p in prod.get("prices") or []:
            price = p.get("price_after_taxes")
            break
        return CheckResult(prod.get("status") == "available", price, d.get("currency", "EUR"))

    async def _register(self, domain, years, coupon=""):
        owner = {
            "given": self.c("first_name"), "family": self.c("last_name"), "email": self.c("email"),
            "streetaddr": self.c("address1"), "city": self.c("city"), "zip": self.c("postal_code"),
            "country": self.c("country"), "phone": self.c("phone"), "type": "individual",
        }
        if self.c("organization"):
            owner.update(orgname=self.c("organization"), type="company")
        body = {"fqdn": domain, "duration": years, "owner": owner}
        r = await self.client.post(f"{self.base}/domain/domains", json=body,
                                   params=self._params(), headers=self.headers)
        d = json_or_text(r)
        if r.status_code in (200, 201, 202):
            return RegisterResult(CAUGHT, d.get("message", "accepted"), "", r.status_code)
        errs = d.get("errors") or []
        code = errs[0].get("name", "") if errs else d.get("cause", "")
        msg = d.get("message", "") + (" " + errs[0].get("description", "") if errs else "")
        return self.fail(msg, code, r.status_code)
