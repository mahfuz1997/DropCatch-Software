"""Enom reseller API (interface.asp, XML responses)."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .base import CAUGHT, TAKEN, CheckResult, Field, Registrar, RegisterResult

PROD = "https://reseller.enom.com/interface.asp"
TEST = "https://resellertest.enom.com/interface.asp"


class EnomRegistrar(Registrar):
    key = "enom"
    label = "Enom"
    protocol = "XML · interface.asp"
    rate_note = "set by your reseller agreement"
    fields = [
        Field("uid", "Reseller login ID"),
        Field("api_token", "API token / password", secret=True),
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
        r, root = await self._call("Purchase", {"sld": sld, "tld": tld, "NumYears": years,
                                                "IgnoreNSFail": "Yes"})
        code = self._t(root, "RRPCode")
        if code == "200":
            return RegisterResult(CAUGHT, self._t(root, "RRPText") or "registered", code, r.status_code)
        if code in ("211", "540", "541"):
            return RegisterResult(TAKEN, self._errors(root) or "not available", code, r.status_code)
        return self.fail(self._errors(root) or "failed", code, r.status_code)
