"""GoDaddy Domains API: v3 with a personal access token, or the older v1 with an API key and secret.

v3 (GoDaddy's Domain Lifecycle Management API) registers in three steps: a free quote that holds the
price for 10 minutes, the registration with that quote's token, then polling the operation until it is
COMPLETED or FAILED. Prices come in the currency's minor unit (cents for USD).
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from .base import owned_rows, CAUGHT, ERROR, TAKEN, CheckResult, Field, Note, Registrar, RegisterResult, contact_problems, json_or_text, number

PROD = "https://api.godaddy.com"
OTE = "https://api.ote-godaddy.com"
POLL_EVERY = 1.5     # seconds between operation polls (v3)
AGREED_FOR = 7200.0  # seconds an extension's list of agreements is reused (v1): longer than a drop window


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
    msg = e.get("message") or d.get("_text") or ("the token or key was refused (HTTP 401)" if status == 401 else f"HTTP {status}")
    return (f"{msg} ({details})" if details else msg), str(e.get("name") or e.get("code") or "")


class GoDaddyRegistrar(Registrar):
    key = "godaddy"
    homes = (PROD, OTE)
    label = "GoDaddy"
    protocol = "REST · v3 (v1 with an API key)"
    rate_note = "60/min per endpoint"
    needs_contact = True
    min_gap = 1.0
    fields = [
        Field("pat", "Personal access token (v3)", secret=True, required=False, default="",
              help="From developer.godaddy.com, with the domains.domain:read and domains.domain:create scopes"),
        Field("accept_agreements", "Accept GoDaddy's agreements automatically", kind="bool", required=False,
              default=True, help="Before each registration GoDaddy lists the legal agreements for that name. On: "
              "DropCatch accepts exactly those on your behalf, with the time, and logs which. Off: nothing "
              "is bought and the log shows the agreements to read."),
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
        self._agreements: dict[str, tuple[float, list[dict]]] = {}  # v1: extension -> (when, what it asks you to accept)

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
        agreements = [a for a in qd.get("requiredAgreements") or [] if isinstance(a, dict) and a.get("agreementType")]
        if agreements and not self.accepts:
            return self._not_accepted([(a.get("title") or a["agreementType"], a.get("url")) for a in agreements])
        if qd.get("fees"):
            return RegisterResult(ERROR, "premium price at GoDaddy; not bought automatically", "PREMIUM", 200)
        body = {
            "domain": domain, "period": years, "quoteToken": qd["quoteToken"], "profile": profile,
            "consent": {"agreedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "agreementTypes": [a["agreementType"] for a in agreements]},
        }
        r = await self.client.post(f"{self.base}/v3/domains/registrations", json=body,
                                   headers={**self.headers, "Idempotency-Key": self.idem(domain)})
        d = json_or_text(r)
        if r.status_code not in (200, 201, 202):
            return self.fail(*_err(d, r.status_code), r.status_code)
        money = qd.get("price") or {}
        price = money["value"] / 100 if money.get("value") is not None else None
        done = "registered" + (f"; accepted {', '.join(a.get('title') or a['agreementType'] for a in agreements)}"
                               if agreements else "")
        if d.get("operationId"):
            url = f"{self.base}/v3/domains/operations/{d['operationId']}"
        elif d.get("registrationId"):
            url = f"{self.base}/v3/domains/registrations/{d['registrationId']}"
        elif d.get("status") == "COMPLETED":
            return RegisterResult(CAUGHT, done, "", r.status_code, price)
        else:
            return self.fail(f"GoDaddy answered {d.get('status') or 'nothing'} without an order number", "", 504)

        async def poll():
            p = await self.client.get(url, headers=self.headers)
            pd = json_or_text(p)
            status = pd.get("status") if p.status_code == 200 else None
            if status in ("COMPLETED", "PARTIAL_SUCCESS"):  # partial: registered, but an extra such as DNS wasn't set
                return RegisterResult(CAUGHT, done, "", r.status_code, price)
            if status == "FAILED":
                return self.fail(*_err(pd.get("error") or pd, p.status_code), p.status_code)
            return None
        return await self.follow(domain, poll, "registration", every=POLL_EVERY)

    @property
    def accepts(self) -> bool:
        return self.config["accept_agreements"] not in (False, 0, "0", "false")

    @staticmethod
    def _not_accepted(items) -> RegisterResult:
        listed = "; ".join(f"{t}{f' ({u})' if u else ''}" for t, u in items)
        return RegisterResult(ERROR, f"not bought: GoDaddy asks you to accept {listed}. Turn on \"Accept GoDaddy's "
                              f"agreements automatically\" in the account", "AGREEMENTS")

    sets_ns = True

    async def _nameservers(self, domain, hosts):
        if self.v3:
            r = await self.client.put(f"{self.base}/v3/domains/domain-names/{domain}/nameservers", json=hosts,
                                      headers={**self.headers, "Idempotency-Key": str(uuid.uuid4())})
        else:
            r = await self.client.patch(f"{self.base}/v1/domains/{domain}", json={"nameServers": hosts}, headers=self.headers)
        return "" if r.status_code in (200, 202, 204) else _err(json_or_text(r), r.status_code)[0]

    async def _names(self, page):
        if self.v3:
            raise RuntimeError("GoDaddy's new API has no list of your names. Paste them, or use an API key and secret for this account")
        if not page:
            self._marker = ""
        r = await self.client.get(f"{self.base}/v1/domains", headers=self.headers,
                                  params={"limit": 500, "statuses": "ACTIVE", **({"marker": self._marker} if self._marker else {})})
        d = json_or_text(r)
        if r.status_code != 200:
            raise RuntimeError(d.get("message") or f"HTTP {r.status_code}")
        rows = owned_rows(d.get("_list") or [])
        self._marker = rows[-1]["domain"] if rows else ""
        return rows, len(rows) >= 500

    async def _owned(self, domain):
        if self.v3:
            return None
        r = await self.client.get(f"{self.base}/v1/domains/{domain}", headers=self.headers)
        return {200: True, 404: False}.get(r.status_code)

    async def _ready(self):
        on = Note("ok", "Agreements are accepted automatically") if self.accepts else \
            Note("fail", "Agreements aren't accepted automatically, so nothing can be registered")
        if not self.v3:
            r = await self.client.get(f"{self.base}/v1/domains", params={"limit": 1}, headers=self.headers)
            if r.status_code != 200:
                return [Note("fail", json_or_text(r).get("message") or f"HTTP {r.status_code}"), on]
            return [Note("ok", "The API key works"), on, Note("warn", "GoDaddy charges the account's payment method "
                    "or Good As Gold balance: make sure one is set up")]
        if contact_problems(self.contact):  # said already: see whether the token works at least
            chk = await self._check_v3(self.spare_name())
            return [Note("fail", f"GoDaddy: {chk.message}") if chk.available is None else Note("ok", "The token works"), on]
        # A quote is free, reserves nothing and checks the contact the way a real order would.
        name, person = self.spare_name(), v3_contact(self.contact)
        q = await self.client.post(f"{self.base}/v3/domains/registration-quotes", headers=self.headers, json={
            "domain": name, "period": 1, "profile": {"contacts": {k: person for k in
                                                                 ("registrant", "admin", "tech", "billing")},
                                                     "privacy": False, "autoRenew": True}})
        d = json_or_text(q)
        if q.status_code != 200 or not d.get("quoteToken"):
            return [Note("fail", f"GoDaddy refused a free quote: {_err(d, q.status_code)[0]}"), on]
        money = d.get("price") or {}
        price = f" (.com for {money['value'] / 100:.2f} {money.get('currencyCode', '')})" if money.get("value") else ""
        types = ", ".join(str(a.get("title") or a.get("agreementType")) for a in d.get("requiredAgreements") or [])
        return [Note("ok", f"The token works and GoDaddy quoted a test name{price}"), on,
                *([Note("ok", f"It asks for: {types}")] if types else []),
                Note("warn", "The token must also have domains.domain:create, and the account a payment method: "
                     "neither can be tested without buying")]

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

    async def _asks(self, tld: str) -> list[dict] | RegisterResult:
        """The agreements for an extension, or why GoDaddy didn't say."""
        at, known = self._agreements.get(tld, (0.0, []))
        if known and time.monotonic() - at < AGREED_FOR:
            return known
        ag = await self.client.get(f"{self.base}/v1/domains/agreements", headers=self.headers,
                                   params={"tlds": tld, "privacy": "false"})
        listed = json_or_text(ag)
        if ag.status_code != 200 or not listed.get("_list"):
            return self.fail(f"couldn't get GoDaddy's agreements: {listed.get('message') or f'HTTP {ag.status_code}'}",
                             str(listed.get("code") or ""), ag.status_code)
        got = [a for a in listed["_list"] if a.get("agreementKey")]
        self._agreements[tld] = (time.monotonic(), got)
        return got

    async def _prepare(self, domain):
        if not self.v3:
            await self._asks(domain.rsplit(".", 1)[-1])

    async def _register_v1(self, domain, years):
        tld = domain.rsplit(".", 1)[-1]
        agreements = await self._asks(tld)
        if isinstance(agreements, RegisterResult):
            return agreements
        if not self.accepts:
            return self._not_accepted([(a.get("title") or a["agreementKey"], a.get("url")) for a in agreements])
        keys = [a["agreementKey"] for a in agreements]
        contact = godaddy_contact(self.contact)
        body = {
            "domain": domain, "period": years, "privacy": False, "renewAuto": True,
            "consent": {"agreedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "agreedBy": self.config["client_ip"], "agreementKeys": keys},
            **{f"contact{role}": contact for role in ("Admin", "Billing", "Registrant", "Tech")},
        }
        r = await self.client.post(f"{self.base}/v1/domains/purchase", json=body, headers=self.headers)
        d = json_or_text(r)
        if r.status_code == 200 and d.get("orderId"):
            return RegisterResult(CAUGHT, "registered; accepted " + ", ".join(a.get("title") or a["agreementKey"]
                                  for a in agreements), "", 200, (number(d.get("total")) or 0) / 1_000_000 or None)
        if "agree" in str(d).lower() or "consent" in str(d).lower():
            self._agreements.pop(tld, None)  # they changed: read them again
        return self.fail(d.get("message", d.get("_text", "")), d.get("code", ""), r.status_code)
