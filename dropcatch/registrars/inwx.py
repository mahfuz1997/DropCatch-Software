"""INWX DomRobot JSON-RPC API. Calls as in INWX's own Python client and Terraform provider."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import struct
import time

from .base import owned_rows, CAUGHT, ERROR, TAKEN, TIMEOUT, CheckResult, Field, Note, Registrar, RegisterResult, dig, json_or_text, number

LIVE = "https://api.domrobot.com/jsonrpc/"
TEST = "https://api.ote.domrobot.com/jsonrpc/"


def totp(secret: str, at: float | None = None) -> str:
    s = secret.replace(" ", "").upper()
    h = hmac.new(base64.b32decode(s + "=" * (-len(s) % 8)), struct.pack(">Q", int(time.time() if at is None else at) // 30),
                 hashlib.sha1).digest()
    o = h[19] & 15
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


class InwxRegistrar(Registrar):
    key = "inwx"
    homes = (LIVE, TEST)
    label = "INWX"
    protocol = "JSON-RPC · DomRobot"
    rate_note = "Request limit not published"
    min_gap = 1.0
    fields = [
        Field("username", "Username"),
        Field("password", "Password", secret=True),
        Field("tfa", "Two-factor secret", secret=True, required=False, default="",
              help="Only if two-factor login is on: the text behind the QR code"),
        Field("contact_id", "Contact ID (owner/admin/tech/billing)", kind="number"),
        Field("ns1", "Nameserver 1", required=False, default="ns.inwx.de"),
        Field("ns2", "Nameserver 2", required=False, default="ns2.inwx.de"),
        Field("ote", "Use the test environment", kind="bool", required=False, default=False),
    ]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._in, self._door = False, asyncio.Lock()

    async def _post(self, method, params):
        r = await self.client.post(TEST if self.config["ote"] else LIVE, json={"method": method, "params": params})
        d = json_or_text(r)
        text = f"{d.get('msg') or d.get('_text') or f'HTTP {r.status_code}'} {d.get('reason') or ''}".strip()
        return int(d.get("code") or r.status_code), text, d.get("resData") if isinstance(d.get("resData"), dict) else {}

    async def _sign_in(self):
        await self._login()

    async def _login(self):
        async with self._door:
            if self._in:
                return
            code, text, data = await self._post("account.login", {
                "user": self.config["username"], "pass": self.config["password"], "lang": "en"})
            if code == 1000 and str(data.get("tfa") or "0") != "0":
                if not self.config["tfa"]:
                    raise RuntimeError("INWX asks for a two-factor code: add the two-factor secret to this account")
                code, text, _ = await self._post("account.unlock", {"tan": totp(self.config["tfa"])})
            if code != 1000:
                raise RuntimeError(f"INWX login failed: {text}")
            self._in = True

    async def _call(self, method, **params):
        for again in (False, True):  # the session is a cookie, and it runs out
            await self._login()
            code, text, data = await self._post(method, params)
            if again or code not in (2002, 2200):
                break
            self._in = False
        return code, text, data

    async def _look(self, domain):
        code, text, data = await self._call("domain.check", domain=domain)
        x = (data.get("domain") or [{}])[0]
        if code != 1000 or x.get("avail") is None:
            return CheckResult(None, message=text), code
        # -1: the registry didn't answer
        n = int(x["avail"])
        return CheckResult({1: True, 0: False}.get(n), number(x.get("price")), x.get("currency") or "EUR",
                           bool(x.get("premium")), str(x.get("status") or "")), code

    async def _check(self, domain):
        return (await self._look(domain))[0]

    async def _register(self, domain, years, coupon=""):
        chk, code = await self._look(domain)
        if chk.available is None:
            return self._failed(chk.message or "the check failed", code)
        if not chk.available:
            return RegisterResult(TAKEN, "not available", "2302", 200)
        if chk.premium:
            return RegisterResult(ERROR, "premium name, not bought", "PREMIUM", 200)
        c = int(float(self.config["contact_id"]))
        code, text, _ = await self._call(
            "domain.create", domain=domain, period=f"{years}Y", registrant=c, admin=c, tech=c, billing=c,
            ns=[n for n in (self.config["ns1"], self.config["ns2"]) if n], renewalMode="AUTOEXPIRE", transferLock=True)
        if code == 1000:
            return RegisterResult(CAUGHT, text or "registered", "1000", 200)
        if code == 1001:
            async def poll():
                return RegisterResult(CAUGHT, "registered", "1000", 200) if await self._owned(domain) else None
            return await self.follow(domain, poll)
        return self._failed(text, code)

    def _failed(self, text, code) -> RegisterResult:
        if code == 2302:
            return RegisterResult(TAKEN, text, "2302", 200)
        if code == 1000 or code == 2400:  # the registry didn't answer, or "command failed": worth trying again
            return self.fail(text, str(code), 200) if code == 2400 else RegisterResult(TIMEOUT, text, "NO_ANSWER", 200)
        if code == 2104:
            return RegisterResult(ERROR, text, "2104", 200)
        return self.fail(text, str(code), code if code < 600 else 200)

    async def _names(self, page):
        code, text, data = await self._call("domain.list", page=page + 1, pagelimit=250)
        if code != 1000:
            raise RuntimeError(text)
        got = [{**x, **{k: v.get("scalar") for k, v in x.items() if isinstance(v, dict)}} for x in data.get("domain") or [] if isinstance(x, dict)]
        return owned_rows(got), (page + 1) * 250 < int(data.get("count") or 0)

    async def _owned(self, domain):
        code, _, data = await self._call("domain.info", domain=domain)
        if code == 2303:
            return False
        if code != 1000:
            return None
        status = str(data.get("status") or "OK").upper()  # a requested name is listed before it's registered
        return True if status in ("OK", "ACTIVE") else None

    async def _ready(self):
        code, text, data = await self._call("accounting.accountBalance")
        notes = [Note("ok", "The login works")]
        notes += self.balance_note(dig(data, "available", "total"), "EUR") if code == 1000 else \
            [Note("warn", f"The balance couldn't be read: {text}")]
        code, text, _ = await self._call("contact.info", id=int(float(self.config["contact_id"])))
        notes.append(Note("ok", "The contact ID exists") if code == 1000 else Note("fail", f"Contact ID: {text}"))
        return notes
