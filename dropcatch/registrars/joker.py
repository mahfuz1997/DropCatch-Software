"""Joker.com DMAPI (HTTP, session based)."""

from __future__ import annotations

import time

from .base import owned_rows, CAUGHT, CheckResult, Field, Note, Registrar, RegisterResult, number

API = "https://dmapi.joker.com/request"
OTE = "https://dmapi.ote.joker.com/request"
OK = ("0", "1000")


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
    homes = (API, OTE)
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

    async def _sign_in(self):
        await self._session()

    async def _session(self):
        if self._sid and time.time() - self._sid_at < 3000:
            return self._sid
        r = await self.client.get(f"{self.base}/login", params={"api-key": self.config["api_key"]})
        h, body = parse_dmapi(r.text)
        if h.get("status-code") not in OK or not h.get("auth-sid"):
            raise RuntimeError(f"{h.get('status-text', 'Joker login failed')}: {body.strip()[:200]}".rstrip(": "))
        self._sid, self._sid_at = h["auth-sid"], time.time()
        return self._sid

    async def _send(self, request, params):
        """One request, logging in again if the session has run out."""
        for attempt in (1, 2):
            r = await self.client.get(f"{self.base}/{request}", params={"auth-sid": await self._session(), **params})
            h, body = parse_dmapi(r.text)
            text = f"{h.get('status-text', '')} {body[:200]}".lower()
            if attempt == 1 and h.get("status-code") not in OK and ("session" in text or "auth-sid" in text):
                self._sid = ""
                continue
            return r, h, body

    async def _check(self, domain):
        _, h, body = await self._send("domain-check", {"domain": domain})
        if h.get("status-code") not in OK:
            return CheckResult(None, message=f"{h.get('status-text', 'check failed')}: {body.strip()[:200]}".rstrip(": "))
        status = parse_dmapi(body + "\n\n")[0].get("domain-status", "")
        return CheckResult(status.startswith("free"))

    async def _register(self, domain, years, coupon=""):
        ch = self.config["contact_handle"]
        # No max-price: Joker refuses premium names unless one is given.
        params = {"domain": domain, "period": 12 * years,
                  "status": "production", "owner-c": ch, "admin-c": ch, "tech-c": ch, "billing-c": ch,
                  "ns-list": self.config["nameservers"]}
        r, h, body = await self._send("domain-register", params)
        proc = h.get("proc-id", "")
        if h.get("status-code") in OK:
            async def poll():
                """The order is only queued: its line in the result list says ack, nack or ?."""
                _, ph, pb = await self._send("result-list", {"procid": proc} if proc else {})
                for line in pb.splitlines() if ph.get("status-code") in OK else []:
                    words = line.split()
                    if (proc and proc not in words) or domain not in [w.lower() for w in words]:
                        continue
                    if "ack" in words:
                        return RegisterResult(CAUGHT, f"registered (proc-id {proc})", "0", r.status_code)
                    if "nack" in words:
                        _, _, why = await self._send("result-retrieve", {"proc-id": proc})
                        return self.fail(why.strip()[:300] or "Joker refused the order", "nack", r.status_code)
                return None
            return await self.follow(domain, poll)
        msg = f"{h.get('status-text', '')}: {body.strip()[:200]}".strip(": ")
        return self.fail(msg or r.text[:200], h.get("status-code", ""), r.status_code)

    async def _names(self, page):
        _, h, body = await self._send("query-domain-list", {"pattern": "*"})
        if h.get("status-code") not in OK:
            raise RuntimeError(h.get("status-text") or "Joker sent no list")
        parts = [line.split() for line in body.splitlines() if line.strip()]
        return owned_rows([{"domain": p[0], "expires": p[1] if len(p) > 1 else None} for p in parts]), False

    async def _owned(self, domain):
        _, h, body = await self._send("query-domain-list", {"pattern": domain})
        return domain in body.lower() if h.get("status-code") in OK else None

    async def _ready(self):
        _, h, body = await self._send("query-account-balance", {})
        if h.get("status-code") not in OK:
            return [Note("fail", f"{h.get('status-text', 'no answer')}: {body.strip()[:200]}")]
        # One line: available, pending, total, currency.
        last = (body.split() or [""])[-1]
        return [Note("ok", "The API key works"),
                *self.balance_note(number(body), last if last.isalpha() and len(last) == 3 else "USD")]
