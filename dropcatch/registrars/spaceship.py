"""Spaceship API v1."""

from __future__ import annotations

from .base import CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

API = "https://spaceship.dev/api/v1"


class SpaceshipRegistrar(Registrar):
    key = "spaceship"
    label = "Spaceship"
    protocol = "REST · v1"
    rate_note = "about 120/min"
    fields = [
        Field("api_key", "API key", secret=True),
        Field("api_secret", "API secret", secret=True),
        Field("contact_id", "Contact ID (registrant/admin/tech/billing)",
              help="Create a contact in Spaceship and paste its ID"),
    ]

    @property
    def headers(self):
        return {"X-API-Key": self.config["api_key"], "X-API-Secret": self.config["api_secret"]}

    async def _check(self, domain):
        r = await self.client.get(f"{API}/domains/{domain}/available", headers=self.headers)
        d = json_or_text(r)
        if r.status_code != 200:
            return CheckResult(None, message=d.get("detail", f"HTTP {r.status_code}"))
        premium = d.get("premiumPricing") or []
        price = premium[0].get("price") if premium else None
        return CheckResult(d.get("result") == "available", float(price) if price else None,
                           premium[0].get("currency", "USD") if premium else "USD", bool(premium))

    async def _register(self, domain, years, coupon=""):
        cid = self.config["contact_id"]
        body = {"autoRenew": False, "years": years,
                "privacyProtection": {"level": "high", "userConsent": True},
                "contacts": {"registrant": cid, "admin": cid, "tech": cid, "billing": cid}}
        r = await self.client.post(f"{API}/domains/{domain}", json=body, headers=self.headers)
        if r.status_code in (200, 202):
            op = r.headers.get("spaceship-async-operationid", "")
            return RegisterResult(CAUGHT, f"accepted{' (operation ' + op + ')' if op else ''}", "", r.status_code)
        d = json_or_text(r)
        return self.fail(d.get("detail", d.get("_text", "")), d.get("code", ""), r.status_code)
