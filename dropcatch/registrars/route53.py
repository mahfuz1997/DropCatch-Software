"""Amazon Route 53 Domains (JSON 1.1 over SigV4, us-east-1 only)."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone

from .base import CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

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
    label = "Amazon Route 53"
    protocol = "JSON 1.1 · SigV4"
    rate_note = "1 request/second; one operation in flight per name"
    needs_contact = True
    max_in_flight = 1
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
            "AddressLine1": self.c("address1"), "City": self.c("city"), "State": self.c("state"),
            "CountryCode": self.c("country"), "ZipCode": self.c("postal_code"),
            "PhoneNumber": self.c("phone"), "Email": self.c("email"),
        }
        if self.c("organization"):
            c["OrganizationName"] = self.c("organization")
        return c

    async def _check(self, domain):
        r, d = await self._call("CheckDomainAvailability", {"DomainName": domain})
        if r.status_code != 200:
            return CheckResult(None, message=d.get("message", d.get("Message", f"HTTP {r.status_code}")))
        return CheckResult(d.get("Availability") == "AVAILABLE")

    async def _register(self, domain, years, coupon=""):
        c = self._contact()
        r, d = await self._call("RegisterDomain", {
            "DomainName": domain, "DurationInYears": years, "AutoRenew": False,
            "AdminContact": c, "RegistrantContact": c, "TechContact": c,
        })
        if r.status_code == 200 and d.get("OperationId"):
            return RegisterResult(CAUGHT, f"accepted (operation {d['OperationId']})", "", 200)
        code = d.get("__type", "").split("#")[-1]
        return self.fail(d.get("message", d.get("Message", "")), code, r.status_code)
