"""Namecheap XML API."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .base import COUPON_FIELDS, CAUGHT, CheckResult, Field, Registrar, RegisterResult

PROD = "https://api.namecheap.com/xml.response"
SANDBOX = "https://api.sandbox.namecheap.com/xml.response"
NS = {"nc": "http://api.namecheap.com/xml.response"}


class NamecheapRegistrar(Registrar):
    key = "namecheap"
    label = "Namecheap"
    protocol = "XML · api"
    rate_note = "50/min, 700/hour"
    needs_contact = True
    fields = [
        Field("api_user", "API user"),
        Field("api_key", "API key", secret=True),
        Field("client_ip", "Whitelisted client IP"),
        Field("sandbox", "Use sandbox", kind="bool", required=False, default=False),
        *COUPON_FIELDS,
    ]
    supports_coupon = True

    async def _call(self, command, params):
        c = self.config
        base = {"ApiUser": c["api_user"], "ApiKey": c["api_key"], "UserName": c["api_user"],
                "ClientIp": c["client_ip"], "Command": command}
        r = await self.client.get(SANDBOX if c["sandbox"] else PROD, params={**base, **params})
        return r, ET.fromstring(r.text)

    @staticmethod
    def _errors(root):
        errs = root.findall(".//nc:Errors/nc:Error", NS)
        return "; ".join(e.text or "" for e in errs), (errs[0].get("Number", "") if errs else "")

    async def _check(self, domain):
        _, root = await self._call("namecheap.domains.check", {"DomainList": domain})
        node = root.find(".//nc:DomainCheckResult", NS)
        if node is None:
            return CheckResult(None, message=self._errors(root)[0])
        price = node.get("PremiumRegistrationPrice")
        premium = node.get("IsPremiumName") == "true"
        return CheckResult(node.get("Available") == "true",
                           float(price) if premium and price else None, premium=premium)

    async def _register(self, domain, years, coupon=""):
        p = {"DomainName": domain, "Years": years}
        if coupon:
            p["PromotionCode"] = coupon
        mapping = {"FirstName": "first_name", "LastName": "last_name", "OrganizationName": "organization",
                   "Address1": "address1", "City": "city", "StateProvince": "state",
                   "PostalCode": "postal_code", "Country": "country", "Phone": "phone",
                   "EmailAddress": "email"}
        for role in ("Registrant", "Tech", "Admin", "AuxBilling"):
            for nc_key, our in mapping.items():
                p[f"{role}{nc_key}"] = self.c(our)
        r, root = await self._call("namecheap.domains.create", p)
        node = root.find(".//nc:DomainCreateResult", NS)
        if node is not None and node.get("Registered") == "true":
            charged = node.get("ChargedAmount")
            return RegisterResult(CAUGHT, "registered", "", r.status_code, float(charged) if charged else None)
        msg, code = self._errors(root)
        # 3050900 is Namecheap's "unknown error / too many requests" bucket.
        if code == "3050900":
            return RegisterResult("rate_limited", msg or "rate limited", code, r.status_code)
        return self.fail(msg or "registration failed", code, r.status_code)
