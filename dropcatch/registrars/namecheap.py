"""Namecheap XML API."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .base import (owned_rows, COUPON_FIELDS, CAUGHT, RATE_LIMITED, CheckResult, Field, Note, Registrar, RegisterResult,
                   number)

PROD = "https://api.namecheap.com/xml.response"
SANDBOX = "https://api.sandbox.namecheap.com/xml.response"
NS = {"nc": "http://api.namecheap.com/xml.response"}
RATE_CODES = {"500000", "3050900"}  # "Too many requests"; "Unknown response from provider"


class NamecheapRegistrar(Registrar):
    key = "namecheap"
    homes = (PROD, SANDBOX)
    label = "Namecheap"
    protocol = "XML · api"
    rate_note = "50/min, 700/hour"
    needs_contact = True
    min_gap = 1.2
    fields = [
        Field("api_user", "API user"),
        Field("api_key", "API key", secret=True),
        Field("client_ip", "Whitelisted client IP",
              help="This computer's public IPv4 address, added under Namecheap's API access settings"),
        Field("sandbox", "Use sandbox", kind="bool", required=False, default=False),
        *COUPON_FIELDS,
    ]
    supports_coupon = True

    async def _call(self, command, params):
        """(response, parsed XML or None). A 405 is how Namecheap says "too many requests"."""
        c = self.config
        base = {"ApiUser": c["api_user"], "ApiKey": c["api_key"], "UserName": c["api_user"],
                "ClientIp": c["client_ip"], "Command": command}
        r = await self.client.get(SANDBOX if c["sandbox"] else PROD, params={**base, **params})
        try:
            return r, ET.fromstring(r.text)
        except ET.ParseError:
            return r, None

    @staticmethod
    def _errors(r, root):
        if root is None:
            return ("too many requests (HTTP 405)", "405") if r.status_code == 405 else (f"HTTP {r.status_code}", "")
        errs = root.findall(".//nc:Errors/nc:Error", NS)
        return "; ".join(e.text or "" for e in errs), (errs[0].get("Number", "") if errs else "")

    async def _check(self, domain):
        r, root = await self._call("namecheap.domains.check", {"DomainList": domain})
        node = root.find(".//nc:DomainCheckResult", NS) if root is not None else None
        if node is None:
            return CheckResult(None, message=self._errors(r, root)[0] or "check failed")
        price = node.get("PremiumRegistrationPrice")
        premium = node.get("IsPremiumName") == "true"
        return CheckResult(node.get("Available") == "true",
                           float(price) if premium and price else None, premium=premium,
                           renewal=number(node.get("PremiumRenewalPrice")) if premium else None)

    async def _register(self, domain, years, coupon=""):
        p = {"DomainName": domain, "Years": years}
        if coupon:
            p["PromotionCode"] = coupon
        mapping = {"FirstName": "first_name", "LastName": "last_name", "OrganizationName": "organization",
                   "Address1": "address1", "Address2": "address2", "City": "city", "StateProvince": "state",
                   "PostalCode": "postal_code", "Country": "country", "Phone": "phone",
                   "EmailAddress": "email"}
        for role in ("Registrant", "Tech", "Admin", "AuxBilling"):
            for nc_key, our in mapping.items():
                # StateProvince is required even where there are no states.
                value = self.c(our) or ("NA" if nc_key == "StateProvince" else "")
                if value:
                    p[f"{role}{nc_key}"] = value.upper() if nc_key == "Country" else value
        r, root = await self._call("namecheap.domains.create", p)
        node = root.find(".//nc:DomainCreateResult", NS) if root is not None else None
        if node is not None and node.get("Registered") == "true":
            return RegisterResult(CAUGHT, "registered", "", r.status_code, number(node.get("ChargedAmount")))
        msg, code = self._errors(r, root)
        if code in RATE_CODES or r.status_code == 405:
            return RegisterResult(RATE_LIMITED, msg or "rate limited", code, r.status_code)
        return self.fail(msg or "registration failed", code, r.status_code)

    async def _names(self, page):
        r, root = await self._call("namecheap.domains.getList", {"PageSize": 100, "Page": page + 1})
        if root is None or root.get("Status") != "OK":
            raise RuntimeError(self._errors(r, root)[0] or "Namecheap sent no list")
        got = [{"name": n.get("Name"), "expires": n.get("Expires"), "created": n.get("Created")} for n in root.findall(".//nc:DomainGetListResult/nc:Domain", NS)
               if n.get("IsExpired") != "true"]
        total = root.findtext(".//nc:Paging/nc:TotalItems", "0", NS)
        return owned_rows(got), (page + 1) * 100 < int(total or 0)

    async def _owned(self, domain):
        r, root = await self._call("namecheap.domains.getInfo", {"DomainName": domain})
        node = root.find(".//nc:DomainGetInfoResult", NS) if root is not None else None
        return None if node is None else node.get("IsOwner") == "true"

    sets_ns = True

    async def _nameservers(self, domain, hosts):
        sld, tld = self.split(domain)
        r, root = await self._call("namecheap.domains.dns.setCustom", {"SLD": sld, "TLD": tld, "Nameservers": ",".join(hosts)})
        node = root.find(".//nc:DomainDNSSetCustomResult", NS) if root is not None else None
        done = node is not None and str(node.get("Updated") or node.get("Update")).lower() == "true"
        return "" if done else self._errors(r, root)[0] or "refused"

    async def _ready(self):
        r, root = await self._call("namecheap.users.getBalances", {})
        node = root.find(".//nc:UserGetBalancesResult", NS) if root is not None else None
        if node is None:
            msg, code = self._errors(r, root)
            return [Note("fail", f"{msg or 'no answer'}{f' ({code})' if code else ''}. The IP above must be this "
                         f"computer's current public address and on Namecheap's list")]
        return [Note("ok", "The API key and IP work"),
                *self.balance_note(number(node.get("AvailableBalance")), node.get("Currency") or "USD")]
