"""GNAME API (https://apidoc.gname.club). Form POSTs signed with gntoken:
MD5(sorted urlencoded params + APPKEY), uppercase. Base URL as used by the
lego ACME client's GNAME provider: https://api.gname.com"""

from __future__ import annotations

import hashlib
import time
from urllib.parse import urlencode

from .base import CAUGHT, TAKEN, CheckResult, Field, Registrar, RegisterResult, json_or_text

API = "https://api.gname.com"


def sign(params: dict, app_key: str) -> str:
    query = urlencode(sorted((k, str(v).strip()) for k, v in params.items()))
    return hashlib.md5((query + app_key).encode()).hexdigest().upper()


class GnameRegistrar(Registrar):
    key = "gname"
    label = "GNAME"
    protocol = "Signed form · MD5"
    rate_note = "not published"
    fields = [
        Field("app_id", "APPID"),
        Field("app_key", "APPKEY", secret=True),
        Field("template_id", "Contact template ID (mbid, optional)", required=False, default=""),
        Field("dns", "Nameservers, comma separated (optional)", required=False, default=""),
    ]

    async def _post(self, path, params):
        p = {"appid": self.config["app_id"], "gntime": int(time.time()), **params}
        p["gntoken"] = sign(p, self.config["app_key"])
        r = await self.client.post(f"{API}{path}", data=p)
        return r, json_or_text(r)

    async def _check(self, domain):
        _, d = await self._post("/api/domain/check", {"domain": domain})
        code, data = d.get("code"), d.get("data") or {}
        if code == 1:
            price = data.get("price")
            return CheckResult(True, float(price) if price else None, premium=str(data.get("premium", "0")) != "0")
        if code == -1 and "regist" in str(d.get("msg", "")).lower():
            return CheckResult(False, message=d.get("msg", ""))
        return CheckResult(None, message=f"{code}: {d.get('msg', d.get('_text', ''))}")

    async def _register(self, domain, years, coupon=""):
        params = {"ym": domain}
        if self.config["template_id"]:
            params["mbid"] = self.config["template_id"]
        if self.config["dns"]:
            params["dns"] = self.config["dns"]
        r, d = await self._post("/api/domain/reg", params)
        code, msg = d.get("code"), str(d.get("msg", d.get("_text", "")))
        if code == 1:
            price = d.get("data")
            return RegisterResult(CAUGHT, msg or "submitted", "1", r.status_code,
                                  float(price) if isinstance(price, (int, float)) else None)
        if code == -3:  # premium: never buy a premium name without an explicit price
            return RegisterResult(TAKEN, f"premium name, not bought: {msg}", "-3", r.status_code)
        return self.fail(msg, str(code), r.status_code)
