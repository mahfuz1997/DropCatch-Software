"""ConnectReseller ESHOP API (https://www.connectreseller.com/api/). Key in the query string;
IP whitelisting applies on the ConnectReseller side."""

from __future__ import annotations

from .base import CAUGHT, TAKEN, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text

API = "https://api.connectreseller.com/ConnectReseller/ESHOP"


def _price(data) -> float | None:
    if not isinstance(data, dict):
        return None
    for k, v in data.items():
        if "regist" in k.lower():
            try:
                return float(str(v).replace(",", ""))
            except ValueError:
                return None
    return None


class ConnectResellerRegistrar(Registrar):
    key = "connectreseller"
    homes = (API,)
    label = "ConnectReseller"
    protocol = "REST · ESHOP"
    rate_note = "not published; IP whitelist required"
    fields = [
        Field("api_key", "API key", secret=True),
        Field("customer_id", "Customer (client) ID to register under", kind="number"),
        Field("ns1", "Nameserver 1"),
        Field("ns2", "Nameserver 2"),
        Field("whois_privacy", "Add WHOIS privacy", kind="bool", required=False, default=False),
    ]

    async def _get(self, path, params):
        r = await self.client.get(f"{API}/{path}", params={"APIKey": self.config["api_key"], **params})
        d = json_or_text(r)
        msg = d.get("responseMsg") if isinstance(d.get("responseMsg"), dict) else {}
        code = msg.get("statusCode", d.get("statusCode"))
        text = msg.get("message") or d.get("responseText") or d.get("statusText") or d.get("_text", "")
        return r, d, code, str(text)

    async def _check(self, domain):
        _, d, code, text = await self._get("checkdomainavailable", {"websiteName": domain})
        data = d.get("responseData") if isinstance(d.get("responseData"), dict) else {}
        if code == 200:
            return CheckResult(bool(data.get("available", True)), _price(data),
                               premium=str(data.get("domainType", "")).lower() == "premium")
        if code == 400:
            return CheckResult(False, message=text)
        return CheckResult(None, message=f"{code} {text}".strip())

    async def _register(self, domain, years, coupon=""):
        c = self.config
        r, d, code, text = await self._get("domainorder", {
            "ProductType": 1, "Websitename": domain, "Duration": years,
            "IsWhoisProtection": str(bool(c["whois_privacy"])).lower(),
            "ns1": c["ns1"], "ns2": c["ns2"], "Id": int(float(c["customer_id"])), "isEnablePremium": 0})
        if code == 200:
            return RegisterResult(CAUGHT, text or "registered", "200", r.status_code)
        if code == 400 and "not available" in text.lower():
            return RegisterResult(TAKEN, text, "400", r.status_code)
        return self.fail(text or "order failed", str(code or ""), r.status_code)

    async def _owned(self, domain):
        _, _, code, _ = await self._get("ViewDomain", {"websiteName": domain})
        return {200: True, 404: False}.get(code)

    async def _ready(self):
        _, d, code, text = await self._get("checkdomainavailable", {"websiteName": self.spare_name()})
        if code not in (200, 400):
            return [Note("fail", f"{code or ''} {text}. Check the key, and that this computer's IP is whitelisted".strip())]
        return [Note("ok", "The API key and IP work"),
                Note("warn", "ConnectReseller doesn't show the customer's balance here: make sure it can pay")]
