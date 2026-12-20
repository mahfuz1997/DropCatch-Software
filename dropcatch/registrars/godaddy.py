"""GoDaddy Domains API: v3 with a personal access token, or the older v1 with an API key and secret.

v3 (GoDaddy's Domain Lifecycle Management API) registers in three steps: a free quote that holds the
price for 10 minutes, the registration with that quote's token, then polling the operation until it is
COMPLETED or FAILED. Prices come in the currency's minor unit (cents for USD).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from .base import CAUGHT, ERROR, TAKEN, TIMEOUT, CheckResult, Field, Registrar, RegisterResult, json_or_text

PROD = "https://api.godaddy.com"
OTE = "https://api.ote-godaddy.com"
POLL_EVERY = 1.5     # seconds between operation polls (v3)
POLL_FOR = 90.0      # give up polling after this long; the order may still finish at GoDaddy


def godaddy_contact(c) -> dict:
    """The v1 contact shape."""
    return {
        "nameFirst": c.get("first_name", ""), "nameLast": c.get("last_name", ""),
        "organization": c.get("organization", ""), "email": c.get("email", ""), "phone": c.get("phone", ""),
        "addressMailing": {
            "address1": c.get("address1", ""), "address2": c.get("address2", ""), "city": c.get("city", ""),
            "state": c.get("state", ""), "postalCode": c.get("postal_code", ""), "country": c.get("country", ""),
        },
    }


def v3_phone(phone: str) -> dict:
    """'+1.5555550100' -> {"countryCode": "1", "nationalNumber": "5555550100"} (the format Settings asks for)."""
    p = (phone or "").strip()
    if "." not in p:
        raise ValueError(f"phone {p!r} must look like +1.5555550100 (country code, a dot, then the number)")
    cc, _, num = p.lstrip("+").partition(".")
    cc, num = "".join(ch for ch in cc if ch.isdigit()), "".join(ch for ch in num if ch.isdigit())
    if not cc or not num:
        raise ValueError(f"phone {p!r} must look like +1.5555550100")
    return {"countryCode": cc, "nationalNumber": num}


def v3_contact(c) -> dict:
    address = {"line1": c.get("address1", ""), "city": c.get("city", ""),
               "countryCode": (c.get("country") or "").upper()}
    for key, name in (("address2", "line2"), ("postal_code", "postalCode"), ("state", "state")):
        if c.get(key):
            address[name] = c[key]
    out = {"firstName": c.get("first_name", ""), "lastName": c.get("last_name", ""),
           "email": c.get("email", ""), "phone": v3_phone(c.get("phone", "")), "address": address}
    if c.get("organization"):
        out["organization"] = c["organization"]
    return out


def _err(d: dict, status: int) -> tuple[str, str]:
    """(message, code) from a v3 error body."""
    e = d.get("error") if isinstance(d.get("error"), dict) else d
    details = "; ".join(x.get("description", "") for x in e.get("details") or [] if isinstance(x, dict))
    msg = e.get("message") or d.get("_text") or f"HTTP {status}"
    return (f"{msg} ({details})" if details else msg), str(e.get("name") or e.get("code") or "")


class GoDaddyRegistrar(Registrar):
    key = "godaddy"
    label = "GoDaddy"
    protocol = "REST · v3 (v1 with an API key)"
    rate_note = "60/min per endpoint"
    needs_contact = True
    fields = [
        Field("pat", "Personal access token (v3)", secret=True, required=False, default="",
              help="From developer.godaddy.com, with the domains.domain:read and domains.domain:create scopes"),
        Field("api_key", "API key (older v1, optional)", secret=True, required=False, default="",
              help="Only if you have no token"),
        Field("api_secret", "API secret (v1)", secret=True, required=False, default=""),
        Field("client_ip", "Your public IP (v1 consent)", required=False, default=""),
        Field("ote", "Use OTE test environment", kind="bool", required=False, default=False),
    ]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        if not self.config["pat"] and not (self.config["api_key"] and self.config["api_secret"]):
            raise ValueError("GoDaddy: enter a personal access token (v3), or an API key and secret (v1)")
        if not self.config["pat"] and not self.config["client_ip"]:
            raise ValueError("GoDaddy: the v1 API needs your public IP for its consent record")

    @property
    def v3(self) -> bool:
        return bool(self.config["pat"])

    @property
    def base(self):
        return OTE if self.config["ote"] else PROD

    @property
    def headers(self):
        if self.v3:
            return {"Authorization": f"Bearer {self.config['pat']}"}
        return {"Authorization": f"sso-key {self.config['api_key']}:{self.config['api_secret']}"}

    async def _check(self, domain):
        return await (self._check_v3(domain) if self.v3 else self._check_v1(domain))

    async def _register(self, domain, years, coupon=""):
        return await (self._register_v3(domain, years) if self.v3 else self._register_v1(domain, years))

    # ---------------------------------------------------------------- v3
    async def _check_v3(self, domain):
        r = await self.client.get(f"{self.base}/v3/domains/check-availability",
                                  params={"domain": domain, "optimizeFor": "ACCURACY"}, headers=self.headers)
        d = json_or_text(r)
        if r.status_code != 200 or d.get("error"):
            return CheckResult(None, message=_err(d, r.status_code)[0])
        price, currency = None, "USD"
        prices = d.get("prices") or []
        if prices:
            p = next((x for x in prices if x.get("period") == 1), prices[0])
            money = p.get("firstTermPrice") or p.get("price") or {}
            if money.get("value") is not None:
                price, currency = money["value"] / 100, money.get("currencyCode", "USD")
        return CheckResult(bool(d.get("available")), price, currency,
                           premium=d.get("inventory") in ("PREMIUM", "REGISTRY_PREMIUM"))

    async def _register_v3(self, domain, years):
        c = self.contact
        try:
            person = v3_contact(c)
        except ValueError as e:
            return RegisterResult(ERROR, f"Settings contact: {e}", "CONTACT")
        profile = {"contacts": {role: person for role in ("registrant", "admin", "tech", "billing")},
                   "privacy": False, "autoRenew": True}
        q = await self.client.post(f"{self.base}/v3/domains/registration-quotes", headers=self.headers,
                                   json={"domain": domain, "period": years, "profile": profile})
        qd = json_or_text(q)
        if q.status_code != 200:
            return self.fail(*_err(qd, q.status_code), q.status_code)
        if not qd.get("available") or not qd.get("quoteToken"):
            return RegisterResult(TAKEN, "not available (GoDaddy quote)", "UNAVAILABLE", 200)
        if qd.get("fees"):
            return RegisterResult(ERROR, "premium price at GoDaddy; not bought automatically", "PREMIUM", 200)
        body = {
            "domain": domain, "period": years, "quoteToken": qd["quoteToken"], "profile": profile,
            "consent": {"agreedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "agreementTypes": [a["agreementType"] for a in qd.get("requiredAgreements") or []]},
        }
        r = await self.client.post(f"{self.base}/v3/domains/registrations", json=body,
                                   headers={**self.headers, "Idempotency-Key": str(uuid.uuid4())})
        d = json_or_text(r)
        if r.status_code not in (200, 201, 202):
            return self.fail(*_err(d, r.status_code), r.status_code)
        status, op = d.get("status") or "", d.get("operationId")
        waited, polls = 0.0, 0
        # The spec asks clients to poll at least once, even when the answer already looks final.
        while op and (status not in ("COMPLETED", "FAILED") or polls == 0):
            if waited >= POLL_FOR or polls >= 200:
                return RegisterResult(TIMEOUT, f"still {status or 'processing'} at GoDaddy after "
                                      f"{POLL_FOR:.0f}s; check the account (operation {op})", "PENDING", 202)
            await asyncio.sleep(POLL_EVERY)
            waited += POLL_EVERY
            polls += 1
            p = await self.client.get(f"{self.base}/v3/domains/operations/{op}", headers=self.headers)
            if p.status_code == 200:
                pd = json_or_text(p)
                status = pd.get("status") or status
                if status == "FAILED":
                    return self.fail(*_err(pd.get("error") or {}, p.status_code), p.status_code)
        if status == "COMPLETED":
            return RegisterResult(CAUGHT, "registered", "", r.status_code)
        if status == "FAILED":
            return self.fail(*_err(d.get("error") or d, r.status_code), r.status_code)
        return RegisterResult(TIMEOUT, f"GoDaddy accepted the order ({status or 'no status'}); check the account",
                              "PENDING", r.status_code)

    # ---------------------------------------------------------------- v1
    async def _check_v1(self, domain):
        r = await self.client.get(f"{self.base}/v1/domains/available",
                                  params={"domain": domain, "checkType": "FAST"}, headers=self.headers)
        d = json_or_text(r)
        if r.status_code != 200:
            return CheckResult(None, message=d.get("message", f"HTTP {r.status_code}"))
        price = d.get("price")
        return CheckResult(bool(d.get("available")), price / 1_000_000 if price else None,
                           d.get("currency", "USD"))

    async def _register_v1(self, domain, years):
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
