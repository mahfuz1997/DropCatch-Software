"""Enom reseller API (interface.asp, XML responses)."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .base import (owned_rows, CAUGHT, RATE_LIMITED, TAKEN, TIMEOUT, CheckResult, Field, Note, Registrar, RegisterResult,
                   number)

PROD = "https://reseller.enom.com/interface.asp"
TEST = "https://resellertest.enom.com/interface.asp"


class EnomRegistrar(Registrar):
    key = "enom"
    homes = (PROD, TEST)
    label = "Enom"
    protocol = "XML · interface.asp"
    rate_note = "set by your reseller agreement"
    fields = [
        Field("uid", "Reseller login ID"),
        Field("api_token", "API token / password", secret=True),
        Field("end_user_ip", "Your public IP (optional)", required=False, default="",
              help="Only needed when your Enom account pays by card instead of from its balance"),
        Field("test", "Use test environment", kind="bool", required=False, default=False),
    ]

    async def _call(self, command, params):
        sld_tld = {"uid": self.config["uid"], "pw": self.config["api_token"],
                   "command": command, "responsetype": "xml", **params}
        r = await self.client.get(TEST if self.config["test"] else PROD, params=sld_tld)
        return r, ET.fromstring(r.text)

    @staticmethod
    def _t(root, tag):
        n = root.find(f".//{tag}")
        return (n.text or "").strip() if n is not None and n.text else ""

    def _errors(self, root):
        return "; ".join((e.text or "") for e in root.findall(".//errors/*")) or self._t(root, "RRPText")

    async def _check(self, domain):
        sld, tld = self.split(domain)
        _, root = await self._call("check", {"sld": sld, "tld": tld})
        code = self._t(root, "RRPCode")
        if code not in ("210", "211"):
            return CheckResult(None, message=self._errors(root) or f"RRPCode {code}")
        return CheckResult(code == "210")

    async def _register(self, domain, years, coupon=""):
        sld, tld = self.split(domain)
        # Purchase refuses an order that names no nameservers and doesn't ask for Enom's own.
        params = {"sld": sld, "tld": tld, "NumYears": years, "UseDNS": "default", "IgnoreNSFail": "Yes",
                  "RenewName": 0}
        if self.config["end_user_ip"]:
            params["EndUserIP"] = self.config["end_user_ip"]
        r, root = await self._call("Purchase", params)
        code = self._t(root, "RRPCode")
        if code == "1300" or (code == "200" and self._t(root, "IsRealTimeTLD").lower() == "false"):
            async def poll():  # not a real-time TLD: wait until the name shows up in the account
                return RegisterResult(CAUGHT, "registered", code, r.status_code) if await self._owned(domain) else None
            return await self.follow(domain, poll, every=5.0)
        if code == "200":
            return RegisterResult(CAUGHT, self._t(root, "RRPText") or "registered", code, r.status_code,
                                  number(self._t(root, "TotalCharged")))
        if code == "521":  # too many sessions open
            return RegisterResult(RATE_LIMITED, self._errors(root), code, r.status_code)
        if code in ("420", "421", "520"):
            return RegisterResult(TIMEOUT, self._errors(root) or "registry trouble", code, r.status_code)
        if code in ("211", "540", "541"):
            return RegisterResult(TAKEN, self._errors(root) or "not available", code, r.status_code)
        return self.fail(self._errors(root) or "failed", code, r.status_code)

    async def _names(self, page):
        _, root = await self._call("GetDomains", {"Tab": "IOwn", "Display": 100, "Start": page * 100 + 1})
        got = [{"domain": f"{d.findtext('sld')}.{d.findtext('tld')}", "expires": d.findtext("expiration-date")} for d in root.findall(".//domain-list/domain")]
        if not got and (why := self._errors(root)):
            raise RuntimeError(why)
        return owned_rows(got), len(got) >= 100

    async def _owned(self, domain):
        sld, tld = self.split(domain)
        _, root = await self._call("GetDomainInfo", {"sld": sld, "tld": tld})
        return self._t(root, "registrationstatus").lower() == "registered"

    async def _ready(self):
        _, root = await self._call("GetBalance", {})
        if self._t(root, "ErrCount") not in ("", "0") or root.find(".//errors/*") is not None:
            return [Note("fail", f"{self._errors(root) or 'login refused'}. Enom also needs this computer's IP on "
                         "its list")]
        return [Note("ok", "The login works"),
                *self.balance_note(number(self._t(root, "AvailableBalance") or self._t(root, "Balance")))]
