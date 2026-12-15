"""GoDaddy Domains API adapter. https://developer.godaddy.com/doc/endpoint/domains"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from .base import Registrar, RegisterResult

PROD = "https://api.godaddy.com"
OTE = "https://api.ote-godaddy.com"


class GoDaddyRegistrar(Registrar):
    name = "godaddy"

    def __init__(self, api_key: str, api_secret: str, contact: dict, client_ip: str,
                 ote: bool = False, client: httpx.AsyncClient | None = None, **_):
        super().__init__(client)
        self.base = OTE if ote else PROD
        self.headers = {"Authorization": f"sso-key {api_key}:{api_secret}"}
        self.contact = contact  # GoDaddy contact object (nameFirst, nameLast, email, phone, addressMailing...)
        self.client_ip = client_ip

    async def check(self, domain: str):
        r = await self.client.get(f"{self.base}/v1/domains/available",
                                  params={"domain": domain, "checkType": "FAST"}, headers=self.headers)
        if r.status_code != 200:
            return False, None
        d = r.json()
        price = d.get("price")
        return bool(d.get("available")), (price / 1_000_000 if price else None)

    async def register(self, domain: str, years: int = 1) -> RegisterResult:
        agreements = await self.client.get(
            f"{self.base}/v1/domains/agreements", headers=self.headers,
            params={"tlds": domain.rsplit(".", 1)[-1], "privacy": "false"})
        keys = [a["agreementKey"] for a in agreements.json()] if agreements.status_code == 200 else []
        body = {
            "domain": domain,
            "period": years,
            "privacy": False,
            "renewAuto": True,
            "consent": {
                "agreedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "agreedBy": self.client_ip,
                "agreementKeys": keys,
            },
            **{f"contact{role}": self.contact for role in ("Admin", "Billing", "Registrant", "Tech")},
        }
        r = await self.client.post(f"{self.base}/v1/domains/purchase", json=body, headers=self.headers)
        if r.status_code == 200:
            return RegisterResult(True, "registered")
        try:
            msg = r.json().get("message", r.text)
        except ValueError:
            msg = r.text
        return RegisterResult(False, f"HTTP {r.status_code}: {msg}")
