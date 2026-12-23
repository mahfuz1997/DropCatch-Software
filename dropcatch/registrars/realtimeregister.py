"""Realtime Register API v2 (https://dm.realtimeregister.com/docs/api)."""

from __future__ import annotations

from .base import owned_rows, CAUGHT, TAKEN, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text, number

LIVE = "https://api.yoursrs.com/v2"
TEST = "https://api.yoursrs-ote.com/v2"


class RealtimeRegisterRegistrar(Registrar):
    key = "realtimeregister"
    homes = (LIVE, TEST)
    label = "Realtime Register"
    protocol = "REST · v2"
    rate_note = "Request limit not published"
    min_gap = 1.0
    fields = [
        Field("api_key", "API key", secret=True),
        Field("customer", "Customer handle"),
        Field("contact_id", "Contact handle (registrant/admin/tech/billing)"),
        Field("ns1", "Nameserver 1", required=False, default=""),
        Field("ns2", "Nameserver 2", required=False, default=""),
        Field("ote", "Use the test environment", kind="bool", required=False, default=False),
    ]

    async def _call(self, method, path, **kw):
        r = await self.client.request(method, f"{TEST if self.config['ote'] else LIVE}/{path}",
                                      headers={"Authorization": f"ApiKey {self.config['api_key']}"}, **kw)
        d = json_or_text(r)
        kind = str(d.get("type") or "")
        return r, d, str(d.get("message") or kind or d.get("_text") or
                         ("the API key was refused" if r.status_code == 401 else f"HTTP {r.status_code}")), kind

    async def _check(self, domain):
        r, d, text, _ = await self._call("GET", f"domains/{domain}/check")
        if r.status_code != 200 or not isinstance(d.get("available"), bool):
            return CheckResult(None, message=text)
        cents = number(d.get("price"))
        return CheckResult(d["available"], cents / 100 if cents else None, d.get("currency") or "USD",
                           bool(d.get("premium")), d.get("reason") or "")

    async def _register(self, domain, years, coupon=""):
        c = self.config
        # A premium name needs its price acknowledged in "billables"; without that it's refused.
        r, d, text, kind = await self._call("POST", f"domains/{domain}", json={
            "customer": c["customer"], "registrant": c["contact_id"], "period": 12 * years, "autoRenew": False,
            "contacts": [{"role": x, "handle": c["contact_id"]} for x in ("ADMIN", "TECH", "BILLING")],
            **({"ns": ns} if (ns := [n for n in (c["ns1"], c["ns2"]) if n]) else {})})
        if r.status_code == 201 and d.get("domainName") == domain:
            return RegisterResult(CAUGHT, "registered", "", r.status_code)
        if r.status_code != 202:
            return RegisterResult(TAKEN, text, kind, r.status_code) if kind == "ObjectExists" else \
                self.fail(text, kind, r.status_code)
        process = r.headers.get("x-process-id", "")

        async def poll():
            if process:
                _, p, _, _ = await self._call("GET", f"processes/{process}")
                if p.get("status") in ("FAILED", "INVALID", "CANCELLED"):
                    return self.fail(p.get("statusDetail") or "Realtime Register couldn't complete the registration",
                                     p["status"], 200)
                if p.get("status") != "COMPLETED":
                    return None
            return RegisterResult(CAUGHT, "registered", "", 200) if process or await self._owned(domain) else None
        return await self.follow(domain, poll, "registration")

    async def _names(self, page):
        r, d, text, _ = await self._call("GET", "domains", params={"limit": 250, "offset": page * 250})
        if r.status_code != 200:
            raise RuntimeError(text)
        return owned_rows(d.get("entities") or []), (page + 1) * 250 < int((d.get("pagination") or {}).get("total") or 0)

    async def _owned(self, domain):
        r, d, _, kind = await self._call("GET", f"domains/{domain}")
        if r.status_code == 200:
            return d.get("domainName") == domain
        return False if r.status_code == 404 or kind == "ObjectDoesNotExist" else None

    async def _ready(self):
        who = self.config["customer"]
        r, _, text, _ = await self._call("GET", f"domains/{self.spare_name()}/check")
        if r.status_code in (401, 403):
            return [Note("fail", text)]
        r, d, text, _ = await self._call("GET", f"customers/{who}/credit")
        if r.status_code != 200 or not isinstance(d.get("accounts"), list):
            return [Note("fail", "The customer handle wasn't found" if r.status_code == 404 else text)]
        notes = [Note("ok", "The API key works")]
        # Money reserved for running orders can't be spent again.
        funds = [((number(a.get("balance")) or 0) - (number(a.get("reservation")) or 0), a.get("currency") or "")
                 for a in d.get("accounts") or []]
        notes += self.balance_note(max(funds)[0] / 100, max(funds)[1]) if funds else self.balance_note(None)
        r, _, text, _ = await self._call("GET", f"customers/{who}/contacts/{self.config['contact_id']}")
        notes.append(Note("ok", "The contact handle exists") if r.status_code == 200 else Note("fail", f"Contact handle: {text}"))
        return notes
