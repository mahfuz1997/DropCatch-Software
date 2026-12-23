"""Alibaba Cloud Domain API (RPC style, signature v1 HMAC-SHA1)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from .base import (COUPON_FIELDS, CAUGHT, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text,
                   number)

CHINA = "https://domain.aliyuncs.com/"
INTERNATIONAL = "https://domain-intl.aliyuncs.com/"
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
    homes = (CHINA, INTERNATIONAL)
    label = "Alibaba Cloud"
    protocol = "RPC · signed"
    rate_note = "per-API QPS limits set by Alibaba Cloud"
    fields = [
        Field("access_key_id", "AccessKey ID"),
        Field("access_key_secret", "AccessKey secret", secret=True),
        Field("registrant_profile_id", "Registrant profile ID", help="From the Domains console, verified"),
        Field("international", "International account (alibabacloud.com)", kind="bool", required=False, default=True,
              help="Off only for accounts made on the Chinese site, aliyun.com"),
        *COUPON_FIELDS,
    ]
    supports_coupon = True

    def home(self):
        return self.homes[int(bool(self.config["international"]))]

    async def _call(self, action, extra):
        p = {
            "Format": "JSON", "Version": VERSION, "AccessKeyId": self.config["access_key_id"],
            "SignatureMethod": "HMAC-SHA1", "SignatureVersion": "1.0",
            "SignatureNonce": uuid.uuid4().hex,
            "Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "Action": action, **extra,
        }
        r = await self.client.get(INTERNATIONAL if self.config["international"] else CHINA,
                                  params=sign_params(p, self.config["access_key_secret"]))
        return r, json_or_text(r)

    async def _check(self, domain):
        r, d = await self._call("CheckDomain", {"DomainName": domain})
        if r.status_code != 200:
            return CheckResult(None, message=d.get("Message", f"HTTP {r.status_code}"))
        avail = str(d.get("Avail"))
        if avail not in ("0", "1", "3", "4"):
            return CheckResult(None, message=str(d.get("Reason") or f"check answered {avail}"))
        # Premium is the text "true" or "false".
        return CheckResult(avail == "1", number(d.get("Price")), premium=str(d.get("Premium")).lower() == "true")

    async def _register(self, domain, years, coupon=""):
        params = {"DomainName": domain, "SubscriptionDuration": years,
                  "RegistrantProfileId": self.config["registrant_profile_id"], "EnableDomainProxy": "false"}
        if coupon:
            params.update(UseCoupon="true", CouponNo=coupon)
        r, d = await self._call("SaveSingleTaskForCreatingOrderActivate", params)
        task = d.get("TaskNo")
        if r.status_code != 200 or not task:
            return self.fail(d.get("Message") or d.get("_text") or "failed", d.get("Code", ""), r.status_code)

        async def poll():  # the answer is only a task number: 0 waiting, 1 running, 2 done, 3 failed
            _, p = await self._call("QueryTaskDetailList", {"TaskNo": task, "PageNum": 1, "PageSize": 10, "Lang": "en"})
            items = (p.get("Data") or {}).get("TaskDetail") or []
            one = next((x for x in items if str(x.get("DomainName", domain)).lower() == domain), None)
            status = str((one or {}).get("TaskStatusCode", ""))
            if status == "2":
                return RegisterResult(CAUGHT, "registered", "", 200)
            if status == "3":
                return self.fail(str(one.get("ErrorMsg") or one.get("FailReason") or "task failed"), "TASK_FAILED", 200)
            return None
        return await self.follow(domain, poll)

    async def _ready(self):
        r, d = await self._call("QueryRegistrantProfiles", {
            "PageNum": 1, "PageSize": 5, "RegistrantProfileId": self.config["registrant_profile_id"]})
        if r.status_code != 200:
            return [Note("fail", f"{d.get('Message') or d.get('_text') or f'HTTP {r.status_code}'}. Check the keys, "
                         "and the international setting")]
        found = (d.get("RegistrantProfiles") or {}).get("RegistrantProfile") or []
        one = next((p for p in found if str(p.get("RegistrantProfileId")) == str(self.config["registrant_profile_id"])),
                   None)
        if not one:
            return [Note("ok", "The keys work"), Note("fail", "That registrant profile ID isn't in the account")]
        verified = str(one.get("EmailVerificationStatus", "1")) == "1"
        return [Note("ok", "The keys work"),
                Note("ok", "The registrant profile exists") if verified else
                Note("fail", "The registrant profile's email isn't verified"),
                Note("warn", "Alibaba Cloud pays from the account's default method: check it can")]
