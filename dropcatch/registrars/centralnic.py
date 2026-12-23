"""CentralNic Reseller, formerly RRPproxy (https://kb.centralnicreseller.com/api/). Plain-text answers over HTTPS."""

from __future__ import annotations

import re

from .base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT, CheckResult, Field, Note, Registrar, RegisterResult, number

LIVE = "https://api.rrpproxy.net/api/call"
TEST = "https://api-ote.rrpproxy.net/api/call"


def parse(text: str) -> tuple[str, str, dict[str, list[str]]]:
    """(code, description, {property: [values]})"""
    code = desc = ""
    props: dict[str, list[str]] = {}
    for line in text.splitlines():
        k, eq, v = line.partition("=")
        k, v = k.strip().lower(), v.strip()
        if not eq:
            continue
        if m := re.fullmatch(r"property\[(.+?)\]\[\d+\]", k):
            props.setdefault(m[1].replace(" ", "_"), []).append(v)
        elif k == "code":
            code = v
        elif k == "description":
            desc = v
    return code, desc, props


class CentralNicRegistrar(Registrar):
    key = "centralnic"
    homes = (LIVE, TEST)
    label = "CentralNic Reseller"
    protocol = "HTTPS · RRPproxy"
    rate_note = "Request limit not published; an account that asks too often is locked for some minutes"
    min_gap = 1.0
    fields = [
        Field("login", "Account name"),
        Field("password", "API password", secret=True),
        Field("contact_id", "Contact handle (owner/admin/tech/billing)", help="e.g. P-ABC123"),
        Field("ns1", "Nameserver 1"),
        Field("ns2", "Nameserver 2"),
        Field("ote", "Use the test environment", kind="bool", required=False, default=False),
    ]

    async def _call(self, command, **params):
        ote = bool(self.config["ote"])
        r = await self.client.post(TEST if ote else LIVE, data={
            "s_login": self.config["login"], "s_pw": self.config["password"], **({"s_opmode": "OTE"} if ote else {}),
            "command": command, **params})
        code, desc, props = parse(r.text)
        return code or ("" if r.status_code == 200 else str(r.status_code)), desc or f"HTTP {r.status_code}", props

    async def _check(self, domain):
        code, desc, _ = await self._call("CheckDomain", domain=domain)
        return CheckResult({"210": True, "211": False}.get(code), message=desc)

    async def _register(self, domain, years, coupon=""):
        h = self.config["contact_id"]
        # Without x-fee-amount a premium name is refused, so a surprise price is never paid.
        code, desc, props = await self._call("AddDomain", domain=domain, period=years, ownercontact0=h, admincontact0=h,
                                             techcontact0=h, billingcontact0=h, nameserver0=self.config["ns1"],
                                             nameserver1=self.config["ns2"])
        if code == "200":
            if self._active(props):
                return RegisterResult(CAUGHT, "registered", code, 200)

            async def poll():
                c, _, p = await self._call("StatusDomain", domain=domain)
                return RegisterResult(CAUGHT, "registered", c, 200) if c == "200" and self._active(p) else None
            return await self.follow(domain, poll)
        if code in ("211", "540", "554"):
            return RegisterResult(TAKEN, desc, code, 200)
        if code in ("422", "521", "429"):
            return RegisterResult(RATE_LIMITED, desc, code, 200)
        if code[:1] == "4" and code not in ("401", "403"):
            return RegisterResult(TIMEOUT, desc, code, 200)
        if code in ("530", "531", "535", "546"):
            return RegisterResult(ERROR, desc, code, 200)
        return self.fail(desc, code, int(code) if code in ("401", "403", "502", "503") and desc.startswith("HTTP") else 200)

    @staticmethod
    def _active(props) -> bool:
        return any(s.split()[0].upper() in ("ACTIVE", "OK") for s in props.get("status", []) if s)

    async def _owned(self, domain):
        code, _, _ = await self._call("StatusDomain", domain=domain)
        return {"200": True, "545": False}.get(code)

    async def _ready(self):
        code, desc, props = await self._call("StatusAccount")
        if code != "200":
            return [Note("fail", desc)]
        get = lambda k: (props.get(k) or [None])[0]  # noqa: E731
        notes = [Note("ok", "The login works")]
        # AMOUNT and CREDIT together are what you can spend; which sign AMOUNT has isn't documented, so both are shown.
        a, c = number(get("amount")), number(get("credit"))
        notes.append(Note("warn", f"Account amount {a or 0:,.2f}, credit {c or 0:,.2f} {get('currency') or ''}: make sure that "
                          "covers an order") if a is not None or c is not None else self.balance_note(None)[0])
        code, desc, _ = await self._call("StatusContact", contact=self.config["contact_id"])
        notes.append(Note("ok", "The contact handle exists") if code == "200" else Note("fail", f"Contact handle: {desc}"))
        return notes
