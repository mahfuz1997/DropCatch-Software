"""EPP (RFC 5730/5731) over TLS, for registrars that give you direct EPP access
such as Real Time Registrar. One persistent, logged-in session per adapter."""

from __future__ import annotations

import asyncio
import re
import secrets
import ssl
import string
import struct
from xml.sax.saxutils import escape

from .base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT, CheckResult, Field, Note, Registrar, RegisterResult

EPP_NS = 'xmlns="urn:ietf:params:xml:ns:epp-1.0"'
DOM_NS = 'xmlns:domain="urn:ietf:params:xml:ns:domain-1.0"'


def frame(xml: str) -> bytes:
    data = xml.encode()
    return struct.pack(">I", len(data) + 4) + data


def result_code(xml: str) -> tuple[str, str]:
    m = re.search(r'<result code="(\d+)">\s*<msg[^>]*>(.*?)</msg>', xml, re.S)
    return (m.group(1), m.group(2).strip()) if m else ("", xml[:200])


class EppRegistrar(Registrar):
    key = "epp"
    takes_proxy = False  # its own connection, not HTTP
    label = "Real Time Registrar (EPP)"
    protocol = "EPP · :700 · session"
    rate_note = "set by the server; commands on one session run in order"
    fields = [
        Field("host", "EPP host"),
        Field("port", "EPP port", kind="number", required=False, default=700),
        Field("client_id", "Client ID (clID)"),
        Field("password", "Password", secret=True),
        Field("registrant", "Registrant contact ID"),
        Field("admin", "Admin contact ID", required=False, default=""),
        Field("tech", "Tech contact ID", required=False, default=""),
    ]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._tr = 0
        self._closed = False  # the account was deleted or switched off: a race that still holds it must not connect again

    async def _send(self, xml: str) -> str:
        reader, writer = self._reader, self._writer  # the account may be saved again, with a new connection, before the answer is here
        assert writer and reader
        writer.write(frame(xml))
        await writer.drain()
        return await self._read(reader)

    @staticmethod
    async def _read(reader: asyncio.StreamReader) -> str:
        (length,) = struct.unpack(">I", await reader.readexactly(4))
        return (await reader.readexactly(length - 4)).decode("utf-8", "replace")

    def _drop(self) -> None:
        """Forget the connection: after an error or timeout a late answer would be read as the next one's."""
        if self._writer:
            self._writer.close()
        self._reader = self._writer = None

    def _trid(self) -> str:
        self._tr += 1
        return f"<clTRID>dc-{self._tr}-{secrets.token_hex(3)}</clTRID>"

    async def _connect(self):
        if self._writer and not self._writer.is_closing():
            return
        if self._closed:
            raise RuntimeError("this account was closed")
        ctx = ssl.create_default_context()
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.config["host"], int(self.config["port"]), ssl=ctx), 15)
        if self._closed:  # in the meantime
            self._drop()
            raise RuntimeError("this account was closed")
        await asyncio.wait_for(self._read(self._reader), 15)  # greeting
        login = (f'<?xml version="1.0" encoding="UTF-8"?><epp {EPP_NS}><command><login>'
                 f'<clID>{escape(self.config["client_id"])}</clID><pw>{escape(self.config["password"])}</pw>'
                 f'<options><version>1.0</version><lang>en</lang></options><svcs>'
                 f'<objURI>urn:ietf:params:xml:ns:domain-1.0</objURI>'
                 f'<objURI>urn:ietf:params:xml:ns:contact-1.0</objURI></svcs>'
                 f'</login>{self._trid()}</command></epp>')
        code, msg = result_code(await asyncio.wait_for(self._send(login), 15))
        if code != "1000":
            self._drop()
            raise RuntimeError(f"EPP login failed: {code} {msg}")

    async def _warm(self, n):
        async with self._lock:
            await self._connect()

    async def _cmd(self, body: str) -> str:
        async with self._lock:
            xml = (f'<?xml version="1.0" encoding="UTF-8"?><epp {EPP_NS}><command>{body}'
                   f'{self._trid()}</command></epp>')
            for attempt in (1, 2):
                reused = self._writer is not None and not self._writer.is_closing()
                try:
                    await self._connect()
                    return await asyncio.wait_for(self._send(xml), 15)
                except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError) as e:
                    self._drop()
                    # Servers close idle sessions. On an old connection that's no answer at all: log in again.
                    if attempt == 2 or not reused or self._closed or isinstance(e, asyncio.TimeoutError):
                        raise

    async def _check(self, domain):
        xml = await self._cmd(f'<check><domain:check {DOM_NS}><domain:name>{escape(domain)}</domain:name>'
                              f'</domain:check></check>')
        m = re.search(r'<domain:name avail="(\w+)"', xml)
        if not m:
            return CheckResult(None, message=result_code(xml)[1])
        return CheckResult(m.group(1) in ("1", "true"))

    async def _register(self, domain, years, coupon=""):
        c = self.config
        contacts = "".join(f'<domain:contact type="{t}">{escape(c[t] or c["registrant"])}</domain:contact>'
                           for t in ("admin", "tech"))
        pw = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12)) + "!a1"
        xml = await self._cmd(
            f'<create><domain:create {DOM_NS}><domain:name>{escape(domain)}</domain:name>'
            f'<domain:period unit="y">{years}</domain:period>'
            f'<domain:registrant>{escape(c["registrant"])}</domain:registrant>{contacts}'
            f'<domain:authInfo><domain:pw>{pw}</domain:pw></domain:authInfo>'
            f'</domain:create></create>')
        code, msg = result_code(xml)
        if code == "1000":
            return RegisterResult(CAUGHT, msg or "created", code, 200)
        if code == "1001":  # accepted, action pending
            async def poll():
                return RegisterResult(CAUGHT, "registered", code, 200) if await self._owned(domain) else None
            return await self.follow(domain, poll, every=5.0)
        if code == "2302":
            return RegisterResult(TAKEN, msg or "object exists", code, 200)
        if code in ("2502", "2306"):
            return RegisterResult(RATE_LIMITED, msg, code, 200)
        if code in ("2400", "2500"):  # command failed at the server's side
            self._drop()
            return RegisterResult(TIMEOUT, msg, code, 200)
        if code in ("2104", "2200", "2201"):  # billing, authentication, authorization
            return RegisterResult(ERROR, msg, code, 200)
        return self.fail(msg, code, 200)

    async def _info(self, kind: str, ident: str) -> tuple[str, str, str]:
        ns = f'xmlns:{kind}="urn:ietf:params:xml:ns:{kind}-1.0"'
        tag = "name" if kind == "domain" else "id"
        xml = await self._cmd(f"<info><{kind}:info {ns}><{kind}:{tag}>{escape(ident)}</{kind}:{tag}>"
                              f"</{kind}:info></info>")
        return (*result_code(xml), xml)

    async def _owned(self, domain):
        code, _, xml = await self._info("domain", domain)
        if code != "1000" or "pendingCreate" in xml:
            return False
        m = re.search(r"<(?:\w+:)?clID>([^<]+)<", xml)
        return m.group(1).strip().lower() == str(self.config["client_id"]).lower() if m else None

    async def _ready(self):
        notes = []
        for role in ("registrant", "admin", "tech"):
            if self.config[role]:
                code, msg, _ = await self._info("contact", self.config[role])
                notes.append(Note("ok", f"The {role} contact exists") if code == "1000" else
                             Note("fail", f"The {role} contact: {code} {msg}"))
        return [Note("ok", "Logged in to the EPP server"), *notes,
                Note("warn", "EPP has no standard balance command: check it with the registrar")]

    async def aclose(self):
        self._closed = True
        if self._writer:
            self._writer.close()
        await super().aclose()
