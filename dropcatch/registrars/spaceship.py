"""Spaceship API v1. Registration is asynchronous: the 202 answer names an operation to look at."""

from __future__ import annotations

from .base import owned_rows, CAUGHT, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text, number

API = "https://spaceship.dev/api/v1"


class SpaceshipRegistrar(Registrar):
    key = "spaceship"
    homes = (API,)
    label = "Spaceship"
    protocol = "REST · v1"
    rate_note = "30 registrations per 30 seconds"
    min_gap = 1.0
    fields = [
        Field("api_key", "API key", secret=True, help="Needs these permissions: domains:billing, domains:read, "
              "contacts:read and asyncoperations:read"),
        Field("api_secret", "API secret", secret=True),
        Field("contact_id", "Contact ID (registrant/admin/tech/billing)",
              help="Create a contact in Spaceship and paste its ID"),
    ]

    @property
    def headers(self):
        return {"X-API-Key": self.config["api_key"], "X-API-Secret": self.config["api_secret"]}

    @staticmethod
    def _err(r, d) -> tuple[str, str]:
        extra = "; ".join(str(x.get("details") or x.get("field") or "") for x in d.get("data") or []
                          if isinstance(x, dict))
        msg = d.get("detail") or d.get("_text") or f"HTTP {r.status_code}"
        return f"{msg} ({extra})" if extra else msg, r.headers.get("spaceship-error-code") or str(d.get("code") or "")

    async def _check(self, domain):
        r = await self.client.get(f"{API}/domains/{domain}/available", headers=self.headers)
        d = json_or_text(r)
        if r.status_code != 200:
            return CheckResult(None, message=self._err(r, d)[0])
        premium = d.get("premiumPricing") or []
        price = number(premium[0].get("price")) if premium else None
        return CheckResult(d.get("result") == "available", price,
                           premium[0].get("currency", "USD") if premium else "USD", bool(premium))

    async def _register(self, domain, years, coupon=""):
        cid = self.config["contact_id"]
        body = {"autoRenew": False, "years": years,
                "privacyProtection": {"level": "high", "userConsent": True},
                "contacts": {"registrant": cid, "admin": cid, "tech": cid, "billing": cid}}
        r = await self.client.post(f"{API}/domains/{domain}", json=body, headers=self.headers)
        op = r.headers.get("spaceship-async-operationid", "")
        if r.status_code not in (200, 202):
            return self.fail(*self._err(r, json_or_text(r)), r.status_code)
        if not op:
            async def owned():
                return RegisterResult(CAUGHT, "registered", "", 200) if await self._owned(domain) else None
            return await self.follow(domain, owned, "registration", every=5.0)

        async def poll():
            p = await self.client.get(f"{API}/async-operations/{op}", headers=self.headers)
            d = json_or_text(p)
            if p.status_code == 403:  # the key can't read operations: say so instead of guessing
                return RegisterResult("timeout", f"Spaceship accepted the order (operation {op}), but the key "
                                      "lacks asyncoperations:read, so its result can't be seen. Check the account",
                                      "NO_SCOPE", 202)
            status = d.get("status")
            if status == "success":
                return RegisterResult(CAUGHT, "registered", "", 200)
            if status == "failed":
                det = d.get("details")
                text = det if isinstance(det, str) else " ".join(
                    str(v) for v in det.values() if v) if isinstance(det, dict) else ""
                return self.fail(text or "Spaceship couldn't complete the registration", "FAILED", 200)
            return None
        return await self.follow(domain, poll, "registration", every=3.0)  # 60 looks per 5 minutes allowed

    sets_ns, lists_sale = True, "Spaceship SellerHub"

    async def _nameservers(self, domain, hosts):
        r = await self.client.put(f"{API}/domains/{domain}/nameservers", json={"provider": "custom", "hosts": hosts}, headers=self.headers)
        return "" if r.status_code in (200, 202, 204) else self._err(r, json_or_text(r))[0] + (" (the key needs domains:write)" if r.status_code == 403 else "")

    async def _list_sale(self, domain, price, floor):
        body = {"name": domain, "displayName": domain, "binPriceEnabled": True, "binPrice": {"amount": f"{price:.2f}", "currency": "USD"},
                "minPriceEnabled": bool(floor), **({"minPrice": {"amount": f"{floor:.2f}", "currency": "USD"}} if floor else {})}
        r = await self.client.post(f"{API}/sellerhub/domains", json=body, headers=self.headers)
        return "" if r.status_code in (200, 201, 202) else self._err(r, json_or_text(r))[0] + (" (the key needs sellerhub:write)" if r.status_code == 403 else "")

    async def _names(self, page):
        r = await self.client.get(f"{API}/domains", params={"take": 100, "skip": page * 100}, headers=self.headers)
        d = json_or_text(r)
        if r.status_code != 200:
            raise RuntimeError(self._err(r, d)[0])
        return owned_rows(d.get("items") or []), (page + 1) * 100 < int(d.get("total") or 0)

    async def _owned(self, domain):
        r = await self.client.get(f"{API}/domains/{domain}", headers=self.headers)
        if r.status_code == 200:
            return json_or_text(r).get("name") == domain
        return False if r.status_code == 404 else None

    async def _ready(self):
        r = await self.client.get(f"{API}/domains", params={"take": 1, "skip": 0}, headers=self.headers)
        if r.status_code != 200 or "items" not in json_or_text(r):
            return [Note("fail", f"{self._err(r, json_or_text(r))[0]}. The key needs domains:read")]
        notes = [Note("ok", "The API key works")]
        r = await self.client.get(f"{API}/contacts/{self.config['contact_id']}", headers=self.headers)
        notes.append(Note("ok", "The contact ID exists") if r.status_code == 200 else
                     Note("fail", f"Contact ID: {self._err(r, json_or_text(r))[0]}"))
        r = await self.client.get(f"{API}/async-operations/dropcatch-check", headers=self.headers)
        if r.status_code in (401, 403):
            notes.append(Note("fail", "The key needs asyncoperations:read, or a finished order can't be confirmed"))
        notes.append(Note("warn", "Spaceship has no way to read the balance or the domains:billing permission: "
                          "check both on its website"))
        return notes
