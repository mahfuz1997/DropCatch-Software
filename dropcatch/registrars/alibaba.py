"""Alibaba Cloud Domain API (RPC style, signature v1 HMAC-SHA1)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from .base import COUPON_FIELDS, CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

ENDPOINT = "https://domain.aliyuncs.com/"
VERSION = "2018-01-29"


def _enc(s: str) -> str:
    return quote(str(s), safe="~")


def sign_params(params: dict, secret: str, method: str = "GET") -> dict:
    items = sorted(params.items())
    canonical = "&".join(f"{_enc(k)}={_enc(v)}" for k, v in items)
    to_sign = f"{method}&{_enc('/')}&{_enc(canonical)}"
    sig = hmac.new(f"{secret}&".encode(), to_sign.encode(), hashlib.sha1).digest()
    return {**params, "Signature": base64.b64encode(sig).decode()}


class AlibabaRegistrar(Registrar):
    key = "alibaba"
    label = "Alibaba Cloud"
    protocol = "RPC · signed"
    rate_note = "per-API QPS limits set by Alibaba Cloud"
    fields = [
        Field("access_key_id", "AccessKey ID"),
        Field("access_key_secret", "AccessKey secret", secret=True),
        Field("registrant_profile_id", "Registrant profile ID", help="From the Domains console, verified"),
        *COUPON_FIELDS,
    ]
    supports_coupon = True

    async def _call(self, action, extra):
        p = {
            "Format": "JSON", "Version": VERSION, "AccessKeyId": self.config["access_key_id"],
            "SignatureMethod": "HMAC-SHA1", "SignatureVersion": "1.0",
            "SignatureNonce": uuid.uuid4().hex,
            "Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "Action": action, **extra,
        }
        r = await self.client.get(ENDPOINT, params=sign_params(p, self.config["access_key_secret"]))
        return r, json_or_text(r)

    async def _check(self, domain):
        r, d = await self._call("CheckDomain", {"DomainName": domain})
        if r.status_code != 200:
            return CheckResult(None, message=d.get("Message", f"HTTP {r.status_code}"))
        price = d.get("Price")
        return CheckResult(str(d.get("Avail")) == "1", float(price) if price else None,
                           premium=bool(d.get("Premium")))

    async def _register(self, domain, years, coupon=""):
        params = {"DomainName": domain, "SubscriptionDuration": years,
                  "RegistrantProfileId": self.config["registrant_profile_id"], "EnableDomainProxy": "false"}
        if coupon:
            params.update(UseCoupon="true", CouponNo=coupon)
        r, d = await self._call("SaveSingleTaskForCreatingOrderActivate", params)
        if r.status_code == 200 and d.get("TaskNo"):
            return RegisterResult(CAUGHT, f"order task {d['TaskNo']}", "", 200)
        return self.fail(d.get("Message", ""), d.get("Code", ""), r.status_code)
