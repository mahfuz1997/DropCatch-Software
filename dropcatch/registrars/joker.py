"""Joker.com DMAPI (HTTP, session based)."""

from __future__ import annotations

import time

from .base import CAUGHT, CheckResult, Field, Registrar, RegisterResult

API = "https://dmapi.joker.com/request"
OTE = "https://dmapi.ote.joker.com/request"


def parse_dmapi(text: str) -> tuple[dict, str]:
    """DMAPI answers are 'Key: value' header lines, a blank line, then a body."""
    head, _, body = text.replace("\r\n", "\n").partition("\n\n")
    headers = {}
    for line in head.splitlines():
        k, _, v = line.partition(":")
        if k:
            headers[k.strip().lower()] = v.strip()
    return headers, body


class JokerRegistrar(Registrar):
    key = "joker"
    label = "Joker.com"
    protocol = "DMAPI · session"
    rate_note = "requests on one session are processed in order"
    fields = [
        Field("api_key", "API key", secret=True),
        Field("contact_handle", "Contact handle (owner/admin/tech/billing)"),
        Field("nameservers", "Nameservers (colon separated)", required=False,
              default="a.ns.joker.com:b.ns.joker.com:c.ns.joker.com"),
        Field("ote", "Use OTE test environment", kind="bool", required=False, default=False),
    ]

    _sid: str = ""
    _sid_at: float = 0.0

    @property
    def base(self):
        return OTE if self.config["ote"] else API

    async def _session(self):
        if self._sid and time.time() - self._sid_at < 3000:
            return self._sid
        r = await self.client.get(f"{self.base}/login", params={"api-key": self.config["api_key"]})
        h, body = parse_dmapi(r.text)
        if h.get("status-code") != "0" or not h.get("auth-sid"):
            raise RuntimeError(f"{h.get('status-text', 'Joker login failed')}: {body.strip()[:200]}".rstrip(": "))
        self._sid, self._sid_at = h["auth-sid"], time.time()
        return self._sid

    async def _check(self, domain):
        r = await self.client.get(f"{self.base}/domain-check",
                                  params={"auth-sid": await self._session(), "domain": domain})
        h, body = parse_dmapi(r.text)
        if h.get("status-code") != "0":
            return CheckResult(None, message=f"{h.get('status-text', 'check failed')}: {body.strip()[:200]}".rstrip(": "))
        status = parse_dmapi(body + "\n\n")[0].get("domain-status", "")
        return CheckResult(status.startswith("free"))

    async def _register(self, domain, years, coupon=""):
        ch = self.config["contact_handle"]
        params = {"auth-sid": await self._session(), "domain": domain, "period": 12 * years,
                  "status": "production", "owner-c": ch, "admin-c": ch, "tech-c": ch, "billing-c": ch,
                  "ns-list": self.config["nameservers"]}
        r = await self.client.get(f"{self.base}/domain-register", params=params)
        h, body = parse_dmapi(r.text)
        if h.get("status-code") == "0":
            return RegisterResult(CAUGHT, f"accepted (proc-id {h.get('proc-id', '?')})", "0", r.status_code)
        msg = f"{h.get('status-text', '')}: {body.strip()[:200]}".strip(": ")
        return self.fail(msg or r.text[:200], h.get("status-code", ""), r.status_code)
