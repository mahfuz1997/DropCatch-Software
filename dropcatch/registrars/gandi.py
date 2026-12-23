"""Gandi API v5 (personal access token)."""

from __future__ import annotations

import re

from .base import owned_rows, CAUGHT, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text

API = "https://api.gandi.net/v5"
SANDBOX = "https://api.sandbox.gandi.net/v5"


class GandiRegistrar(Registrar):
    key = "gandi"
    homes = (API, SANDBOX)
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

    def _owner(self) -> dict:
        country, state = self.c("country").upper(), self.c("state").upper()
        owner = {
            "given": self.c("first_name"), "family": self.c("last_name"), "email": self.c("email"),
            "streetaddr": ", ".join(x for x in (self.c("address1"), self.c("address2")) if x), "city": self.c("city"), "zip": self.c("postal_code"),
            "country": country, "phone": self.c("phone"), "type": "individual",
        }
        if self.c("organization"):
            owner.update(orgname=self.c("organization"), type="company")
        # Gandi wants the full ISO code (US-CA); a bare CA is refused as too short.
        if re.fullmatch(r"[A-Z]{2}-[A-Z0-9]{1,3}", state):
            owner["state"] = state
        elif re.fullmatch(r"[A-Z0-9]{1,3}", state):
            owner["state"] = f"{country}-{state}"
        return owner

    async def _register(self, domain, years, coupon=""):
        body = {"fqdn": domain, "duration": years, "owner": self._owner()}
        r = await self.client.post(f"{self.base}/domain/domains", json=body,
                                   params=self._params(), headers=self.headers)
        if r.status_code == 202:  # accepted, not registered: the name appears in the account once it is
            async def poll():
                return RegisterResult(CAUGHT, "registered", "", 200) if await self._owned(domain) else None
            return await self.follow(domain, poll, "registration")
        d = json_or_text(r)
        if r.status_code == 201:
            return RegisterResult(CAUGHT, d.get("message", "registered"), "", r.status_code)
        return self.fail(*self._err(r, d), r.status_code)

    @staticmethod
    def _err(r, d) -> tuple[str, str]:
        errs = [e for e in d.get("errors") or [] if isinstance(e, dict)]
        text = "; ".join(f"{e.get('name') or ''} {e.get('description') or ''}".strip() for e in errs)
        msg = " ".join(x for x in (d.get("message") or d.get("_text") or "", text) if x) or f"HTTP {r.status_code}"
        return msg, str((errs[0].get("name") if errs else "") or d.get("cause") or "")

    async def _names(self, page):
        r = await self.client.get(f"{self.base}/domain/domains", params={**(self._params() or {}), "page": page + 1, "per_page": 100}, headers=self.headers)
        d = json_or_text(r)
        if r.status_code != 200:
            raise RuntimeError(d.get("message") or d.get("_text") or f"HTTP {r.status_code}")
        got = d.get("_list") or []
        return owned_rows(got), len(got) >= 100

    async def _owned(self, domain):
        r = await self.client.get(f"{self.base}/domain/domains/{domain}", params=self._params(), headers=self.headers)
        if r.status_code == 200:
            return json_or_text(r).get("fqdn") == domain
        return False if r.status_code == 404 else None

    async def _ready(self):
        # Gandi validates the whole order with this header and doesn't place it.
        r = await self.client.post(f"{self.base}/domain/domains", params=self._params(),
                                   json={"fqdn": self.spare_name(), "duration": 1, "owner": self._owner()},
                                   headers={**self.headers, "Dry-Run": "1"})
        d = json_or_text(r)
        if r.status_code == 200 and d.get("status") == "success":
            return [Note("ok", "Rehearsed an order: Gandi would accept it"),
                    Note("warn", "Gandi doesn't show the prepaid balance here: make sure the account can pay")]
        return [Note("fail", f"Rehearsed an order: {self._err(r, d)[0]}")]
