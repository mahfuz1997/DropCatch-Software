"""OpenProvider REST API v1beta."""

from __future__ import annotations

import time

from .base import (owned_rows, COUPON_FIELDS, CAUGHT, CheckResult, Field, Note, Registrar, RegisterResult, dig, json_or_text)

API = "https://api.openprovider.eu/v1beta"


class OpenProviderRegistrar(Registrar):
    key = "openprovider"
    homes = (API,)
    label = "OpenProvider"
    protocol = "REST · v1beta"
    rate_note = "about 100/min"
    fields = [
        Field("username", "Username"),
        Field("password", "Password", secret=True),
        Field("handle", "Customer handle (owner/admin/tech/billing)", help="e.g. AB123456-US"),
        Field("ns_group", "Nameserver group", required=False, default="dns-openprovider",
              help="An order without nameservers is refused. This is OpenProvider's own set"),
        *COUPON_FIELDS,
    ]
    supports_coupon = True

    _token: str = ""
    _token_at: float = 0.0

    async def _sign_in(self):
        await self._auth()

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

    async def _send(self, method, path, **kw):
        """One call, logging in again if the session has run out."""
        for attempt in (1, 2):
            r = await self.client.request(method, f"{API}{path}", headers=await self._auth(), **kw)
            d = json_or_text(r)
            if attempt == 1 and (r.status_code == 401 or d.get("code") == 196):
                self._token = ""
                continue
            return r, d

    async def _check(self, domain):
        sld, tld = self.split(domain)
        _, d = await self._send("POST", "/domains/check",
                                json={"domains": [{"name": sld, "extension": tld}], "with_price": True})
        res = ((d.get("data") or {}).get("results") or [{}])[0]
        if d.get("code") not in (0, None) or not res.get("status"):
            return CheckResult(None, message=d.get("desc") or "check failed")
        price = (((res.get("price") or {}).get("reseller") or {}).get("price"))
        return CheckResult(res.get("status") == "free", price, premium=bool(res.get("is_premium")))

    async def _register(self, domain, years, coupon=""):
        sld, tld = self.split(domain)
        h = self.config["handle"]
        body = {"domain": {"name": sld, "extension": tld}, "period": years, "autorenew": "off",
                "owner_handle": h, "admin_handle": h, "tech_handle": h, "billing_handle": h,
                "ns_group": self.config["ns_group"]}
        if coupon:
            body["promo_code"] = coupon
        r, d = await self._send("POST", "/domains", json=body)
        if d.get("code") != 0:
            return self.fail(d.get("desc") or d.get("_text") or "failed", str(d.get("code", "")), r.status_code)
        data = d.get("data") or {}
        if data.get("status", "ACT") == "ACT":
            return RegisterResult(CAUGHT, "registered", "0", r.status_code)

        async def poll():  # REQ = requested: wait until it's active or refused
            _, p = await self._send("GET", f"/domains/{data.get('id')}")
            status = (p.get("data") or {}).get("status")
            if status == "ACT":
                return RegisterResult(CAUGHT, "registered", "0", 200)
            if status in ("FAI", "DEL"):
                return self.fail("OpenProvider couldn't complete the registration", status, 200)
            return None
        return await self.follow(domain, poll)

    async def _names(self, page):
        _, d = await self._send("GET", "/domains", params={"limit": 500, "offset": page * 500, "status": "ACT"})
        if d.get("code") != 0:
            raise RuntimeError(d.get("desc") or "OpenProvider sent no list")
        data = d.get("data") or {}
        got = [{**x, "domain": f"{(x.get('domain') or {}).get('name')}.{(x.get('domain') or {}).get('extension')}"} for x in data.get("results") or []]
        return owned_rows(got), (page + 1) * 500 < int(data.get("total") or 0)

    async def _owned(self, domain):
        _, d = await self._send("GET", "/domains", params={"full_name": domain, "limit": 1})
        if d.get("code") != 0:
            return None
        return any(x.get("status") == "ACT" for x in (d.get("data") or {}).get("results") or [])

    async def _ready(self):
        _, d = await self._send("GET", "/resellers")
        if d.get("code") != 0:
            return [Note("fail", d.get("desc") or "no answer")]
        notes = [Note("ok", "The login works"), *self.balance_note(dig(d, "balance"), "account currency")]
        _, d = await self._send("GET", f"/customers/{self.config['handle']}")
        notes.append(Note("ok", "The customer handle exists") if d.get("code") == 0 else
                     Note("fail", f"Customer handle: {d.get('desc') or 'not found'}"))
        return notes
