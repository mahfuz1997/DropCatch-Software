"""GoDaddy Domains API v1."""

from __future__ import annotations

from datetime import datetime, timezone

from .base import CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

PROD = "https://api.godaddy.com"
OTE = "https://api.ote-godaddy.com"


def godaddy_contact(c) -> dict:
    return {
        "nameFirst": c.get("first_name", ""), "nameLast": c.get("last_name", ""),
        "organization": c.get("organization", ""), "email": c.get("email", ""), "phone": c.get("phone", ""),
        "addressMailing": {
            "address1": c.get("address1", ""), "address2": c.get("address2", ""), "city": c.get("city", ""),
            "state": c.get("state", ""), "postalCode": c.get("postal_code", ""), "country": c.get("country", ""),
        },
    }


class GoDaddyRegistrar(Registrar):
    key = "godaddy"
    label = "GoDaddy"
    protocol = "REST · v1"
    rate_note = "60/min per endpoint"
    needs_contact = True
    fields = [
        Field("api_key", "API key", secret=True),
        Field("api_secret", "API secret", secret=True),
        Field("client_ip", "Your public IP (for consent)"),
        Field("ote", "Use OTE test environment", kind="bool", required=False, default=False),
    ]

    @property
    def base(self):
        return OTE if self.config["ote"] else PROD

    @property
    def headers(self):
        return {"Authorization": f"sso-key {self.config['api_key']}:{self.config['api_secret']}"}

    async def _check(self, domain):
        r = await self.client.get(f"{self.base}/v1/domains/available",
                                  params={"domain": domain, "checkType": "FAST"}, headers=self.headers)
        d = json_or_text(r)
        if r.status_code != 200:
            return CheckResult(None, message=d.get("message", f"HTTP {r.status_code}"))
        price = d.get("price")
        return CheckResult(bool(d.get("available")), price / 1_000_000 if price else None,
                           d.get("currency", "USD"))

    async def _register(self, domain, years, coupon=""):
        tld = domain.rsplit(".", 1)[-1]
        ag = await self.client.get(f"{self.base}/v1/domains/agreements", headers=self.headers,
                                   params={"tlds": tld, "privacy": "false"})
        keys = [a["agreementKey"] for a in ag.json()] if ag.status_code == 200 else []
        contact = godaddy_contact(self.contact)
        body = {
            "domain": domain, "period": years, "privacy": False, "renewAuto": True,
            "consent": {"agreedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "agreedBy": self.config["client_ip"], "agreementKeys": keys},
            **{f"contact{role}": contact for role in ("Admin", "Billing", "Registrant", "Tech")},
        }
        r = await self.client.post(f"{self.base}/v1/domains/purchase", json=body, headers=self.headers)
        d = json_or_text(r)
        if r.status_code == 200:
            return RegisterResult(CAUGHT, "registered", "", 200)
        return self.fail(d.get("message", d.get("_text", "")), d.get("code", ""), r.status_code)
