"""Amazon Route 53 Domains (JSON 1.1 over SigV4, us-east-1 only)."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone

from .base import owned_rows, CAUGHT, ERROR, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text

HOST = "route53domains.us-east-1.amazonaws.com"
REGION, SERVICE = "us-east-1", "route53domains"


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def sigv4_headers(access_key: str, secret_key: str, target: str, body: bytes,
                  now: datetime | None = None, session_token: str = "") -> dict:
    now = now or datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date = now.strftime("%Y%m%d")
    headers = {
        "content-type": "application/x-amz-json-1.1",
        "host": HOST,
        "x-amz-date": amz_date,
        "x-amz-target": target,
    }
    if session_token:
        headers["x-amz-security-token"] = session_token
    signed = ";".join(sorted(headers))
    canonical = "\n".join([
        "POST", "/", "",
        "".join(f"{k}:{headers[k]}\n" for k in sorted(headers)),
        signed, hashlib.sha256(body).hexdigest(),
    ])
    scope = f"{date}/{REGION}/{SERVICE}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = _sign(_sign(_sign(_sign(f"AWS4{secret_key}".encode(), date), REGION), SERVICE), "aws4_request")
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    headers["authorization"] = (f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
                                f"SignedHeaders={signed}, Signature={sig}")
    return headers


class Route53Registrar(Registrar):
    key = "route53"
    homes = (f"https://{HOST}",)
    label = "Amazon Route 53"
    protocol = "JSON 1.1 · SigV4"
    rate_note = "1 request/second; one operation in flight per name"
    needs_contact = True
    max_in_flight = 1
    min_gap = 1.0
    fields = [
        Field("access_key_id", "Access key ID"),
        Field("secret_access_key", "Secret access key", secret=True),
        Field("session_token", "Session token (optional)", secret=True, required=False, default=""),
    ]

    async def _call(self, action, payload):
        body = json.dumps(payload).encode()
        h = sigv4_headers(self.config["access_key_id"], self.config["secret_access_key"],
                          f"Route53Domains_v20140515.{action}", body,
                          session_token=self.config["session_token"])
        r = await self.client.post(f"https://{HOST}/", content=body, headers=h)
        return r, json_or_text(r)

    def _contact(self):
        c = {
            "FirstName": self.c("first_name"), "LastName": self.c("last_name"),
            "ContactType": "COMPANY" if self.c("organization") else "PERSON",
            "AddressLine1": self.c("address1"), "City": self.c("city"),
            "CountryCode": self.c("country").upper(), "ZipCode": self.c("postal_code"),
            "PhoneNumber": self.c("phone"), "Email": self.c("email"),
        }
        # Route 53 refuses empty values, so optional ones are left out.
        for key, ours in (("OrganizationName", "organization"), ("AddressLine2", "address2"), ("State", "state")):
            if self.c(ours):
                c[key] = self.c(ours)
        return c

    async def _check(self, domain):
        r, d = await self._call("CheckDomainAvailability", {"DomainName": domain})
        if r.status_code != 200:
            return CheckResult(None, message=d.get("message", d.get("Message", f"HTTP {r.status_code}")))
        a = str(d.get("Availability") or "")
        if a in ("AVAILABLE", "UNAVAILABLE", "RESERVED", "UNAVAILABLE_PREMIUM", "UNAVAILABLE_RESTRICTED"):
            return CheckResult(a == "AVAILABLE", premium=a == "UNAVAILABLE_PREMIUM", message=a.replace("_", " ").lower())
        return CheckResult(None, message=f"Route 53 answered {a or 'nothing'}")

    async def _register(self, domain, years, coupon=""):
        c = self._contact()
        r, d = await self._call("RegisterDomain", {
            "DomainName": domain, "DurationInYears": years, "AutoRenew": False,
            "AdminContact": c, "RegistrantContact": c, "TechContact": c,
        })
        op = d.get("OperationId")
        if r.status_code == 200 and op:
            async def poll():
                _, p = await self._call("GetOperationDetail", {"OperationId": op})
                if p.get("Status") == "SUCCESSFUL":
                    return RegisterResult(CAUGHT, "registered", "", 200)
                if p.get("Status") in ("FAILED", "ERROR"):
                    return self.fail(p.get("Message") or "the registration failed", p["Status"], 200)
                return None
            return await self.follow(domain, poll, "registration", every=5.0)
        code = str(d.get("__type") or "").split("#")[-1]
        if code == "DomainLimitExceeded":
            return RegisterResult(ERROR, d.get("message") or "your AWS account can't hold more names", code, r.status_code)
        return self.fail(d.get("message") or d.get("Message") or d.get("_text") or "", code, r.status_code)

    async def _names(self, page):
        if not page:
            self._marker = ""
        r, d = await self._call("ListDomains", {"MaxItems": 100, **({"Marker": self._marker} if self._marker else {})})
        if r.status_code != 200:
            raise RuntimeError(d.get("message") or d.get("Message") or f"HTTP {r.status_code}")
        self._marker = d.get("NextPageMarker") or ""
        return owned_rows(d.get("Domains") or []), bool(self._marker)

    async def _owned(self, domain):
        r, d = await self._call("GetDomainDetail", {"DomainName": domain})
        return True if r.status_code == 200 else None

    async def _ready(self):
        r, d = await self._call("ListDomains", {"MaxItems": 1})
        if r.status_code != 200 or "Domains" not in d:
            return [Note("fail", str(d.get("message") or d.get("Message") or d.get("_text") or f"HTTP {r.status_code}"))]
        return [Note("ok", "The access key works"),
                Note("warn", "AWS bills your account's payment method. The key also needs the "
                     "route53domains:RegisterDomain and GetOperationDetail permissions; new accounts can hold 20 names")]
