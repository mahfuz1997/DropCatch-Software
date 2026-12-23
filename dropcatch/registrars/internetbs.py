"""Internet.bs API (https://internetbs.net/internet-bs-api.pdf). Paid from the prepaid balance.

Premium names aren't in that document; the API marks them in the answer to /Domain/Check."""

from __future__ import annotations

from .base import (COUPON_FIELDS, CAUGHT, ERROR, TAKEN, CheckResult, Field, Note, Registrar, RegisterResult,
                   json_or_text, number)

LIVE = "https://api.internet.bs"
TEST = "https://testapi.internet.bs"
LOGIN, NOT_YOURS, DISCOUNT = "107002", "100005", "108"


class InternetBsRegistrar(Registrar):
    key = "internetbs"
    homes = (LIVE, TEST)
    label = "Internet.bs"
    protocol = "REST · JSON"
    rate_note = "Request limit not published; the key only works from the IP you gave"
    min_gap = 1.0
    needs_contact = True
    supports_coupon = True
    fields = [
        Field("api_key", "API key", secret=True, help="My Account, Get my API key. Give this computer's IP there"),
        Field("password", "API password", secret=True),
        Field("ns1", "Nameserver 1", required=False, default=""),
        Field("ns2", "Nameserver 2", required=False, default=""),
        Field("test", "Use the test environment", kind="bool", required=False, default=False,
              help="With the API key testapi and the password testpass"),
        *COUPON_FIELDS,
    ]

    async def _call(self, command, **params):
        r = await self.client.post(f"{TEST if self.config['test'] else LIVE}/{command}", data={
            "ApiKey": self.config["api_key"], "Password": self.config["password"], "ResponseFormat": "JSON", **params})
        d = json_or_text(r)
        return r, d, str(d.get("code") or ""), str(d.get("message") or d.get("_text") or f"HTTP {r.status_code}")

    async def _look(self, domain):
        r, d, code, text = await self._call("Domain/Check", Domain=domain)
        free = {"AVAILABLE": True, "UNAVAILABLE": False}.get(str(d.get("status")))
        p = d.get("price") if isinstance(d.get("price"), dict) else {}
        reg = p.get("registration") if isinstance(p.get("registration"), dict) else {}
        return r, CheckResult(free, number(reg.get("1")), p.get("currency") or "USD", p.get("ispremium") == "YES",
                              "" if free is not None else text, number((p.get("renewal") or {}).get("1")) if isinstance(p.get("renewal"), dict) else None), code

    async def _check(self, domain):
        return (await self._look(domain))[1]

    async def _register(self, domain, years, coupon=""):
        r, chk, code = await self._look(domain)  # /Domain/Create doesn't say when a name has a premium price
        if chk.available is None:
            return self._failed(chk.message, code, r.status_code)
        if not chk.available:
            return RegisterResult(TAKEN, "not available", "UNAVAILABLE", r.status_code)
        if chk.premium:
            return RegisterResult(ERROR, "premium name, not bought", "PREMIUM", r.status_code)
        phone = self.c("phone")
        who = {"FirstName": self.c("first_name"), "LastName": self.c("last_name"), "Organization": self.c("organization"),
               "Email": self.c("email"), "PhoneNumber": phone, "Street": self.c("address1"), "Street2": self.c("address2"),
               "City": self.c("city"), "CountryCode": self.c("country").upper(), "PostalCode": self.c("postal_code"),
               "Language": "en"}
        r, d, code, text = await self._call(
            "Domain/Create", Domain=domain, Period=f"{years}Y", AutoRenew="NO",
            **{f"{role}_{k}": v for role in ("Registrant", "Admin", "Technical", "Billing") for k, v in who.items() if v},
            **({"Ns_list": ",".join(ns)} if (ns := [n for n in (self.config["ns1"], self.config["ns2"]) if n]) else {}),
            **({"discountCode": coupon} if coupon else {}))
        rows = d.get("product")
        row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
        status = str(row.get("status") or d.get("status") or "")
        price = number(row.get("price") or d.get("price"))
        if status == "SUCCESS":
            return RegisterResult(CAUGHT, "registered", "", r.status_code, price)
        if status == "PENDING":
            async def poll():
                return RegisterResult(CAUGHT, "registered", "", 200, price) if await self._owned(domain) else None
            return await self.follow(domain, poll)
        return self._failed(str(row.get("message") or text), str(row.get("code") or code), r.status_code)

    def _failed(self, text, code, http) -> RegisterResult:
        if code == LOGIN or code == NOT_YOURS:
            return RegisterResult(ERROR, text, code, http)
        return self.fail(f"coupon: {text}" if code.startswith(DISCOUNT) else text, code, http)

    async def _owned(self, domain):
        _, d, code, _ = await self._call("Domain/Info", Domain=domain)
        if code == NOT_YOURS:
            return False
        # A transfer or an unfinished order is listed too, as PENDING ...
        return True if d.get("status") == "SUCCESS" and str(d.get("domainstatus")).upper() in (
            "REGISTERED", "REGISTRED", "REGISTRAR LOCKED") else None

    async def _ready(self):
        _, d, _, text = await self._call("Account/Balance/Get")
        if d.get("status") != "SUCCESS":
            return [Note("fail", text)]
        funds = [(number(b.get("amount")) or 0, b.get("currency") or "") for b in d.get("balance") or [] if isinstance(b, dict)]
        return [Note("ok", "The key, password and IP work"), *self.balance_note(*(max(funds) if funds else (0, "USD")))]
