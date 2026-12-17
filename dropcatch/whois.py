"""WHOIS over port 43: the fallback for TLDs with no RDAP service."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone

from .lifecycle import DomainState, Stage, classify

IANA_WHOIS = "whois.iana.org"

NOT_FOUND = re.compile(
    r"no match|not found|no data found|no entries found|status:\s*free|status:\s*available|"
    r"domain not found|is available for registration|no object found",
    re.I,
)
STATUS = re.compile(r"^\s*(?:domain\s+)?status:\s*([A-Za-z ]+?)(?:\s+https?://\S+)?\s*$", re.I | re.M)
EXPIRY = re.compile(r"(?:registry expiry date|expir\w* date|paid-till|expires(?: on)?):\s*(\S+)", re.I)
CREATED = re.compile(r"(?:creation date|created(?: on)?|registered(?: on)?|registration time):\s*(\S+)", re.I)
REGISTRAR = re.compile(r"^\s*(?:sponsoring )?registrar(?: name)?:\s*(.+?)\s*$", re.I | re.M)
IANA_ID = re.compile(r"registrar iana id:\s*(\d+)", re.I)
NSERVER = re.compile(r"^\s*(?:name server|nserver|nameserver):\s*(\S+)", re.I | re.M)
DNSSEC = re.compile(r"^\s*dnssec:\s*(\S+)", re.I | re.M)
UPDATED = re.compile(r"(?:updated date|last[- ]modified|changed):\s*(\S+)", re.I)


class WhoisError(Exception):
    pass


async def query(server: str, text: str, timeout: float = 10.0) -> str:
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(server, 43), timeout)
    except (OSError, asyncio.TimeoutError) as e:
        raise WhoisError(f"cannot reach {server}:43 ({e})") from e
    try:
        writer.write(text.encode() + b"\r\n")
        await writer.drain()
        data = await asyncio.wait_for(reader.read(-1), timeout)
    except (OSError, asyncio.TimeoutError) as e:
        raise WhoisError(f"{server}: {e}") from e
    finally:
        writer.close()
    return data.decode("utf-8", "replace")


_servers: dict[str, str] = {}


async def server_for(tld: str) -> str:
    if tld in _servers:
        return _servers[tld]
    text = await query(IANA_WHOIS, tld)
    m = re.search(r"^\s*(?:refer|whois):\s*(\S+)", text, re.I | re.M)
    if not m:
        raise WhoisError(f"no WHOIS server known for .{tld}")
    _servers[tld] = m.group(1)
    return _servers[tld]


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.strip().rstrip(".")
    for fmt in (None, "%Y-%m-%d", "%Y.%m.%d", "%d-%b-%Y", "%d.%m.%Y"):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00")) if fmt is None else datetime.strptime(s, fmt)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def parse(domain: str, text: str) -> DomainState:
    if NOT_FOUND.search(text):
        st = DomainState(domain, Stage.AVAILABLE, note="WHOIS: no such domain", source="whois", raw=text)
        return st
    statuses = [s.strip() for s in STATUS.findall(text)]
    exp = EXPIRY.search(text)
    upd = UPDATED.search(text)
    cr = CREATED.search(text)
    st = classify(domain, statuses, _date(exp.group(1) if exp else None), _date(upd.group(1) if upd else None),
                  registered=_date(cr.group(1) if cr else None))
    st.source, st.raw = "whois", text
    st.registered = _date(cr.group(1) if cr else None)
    rg = REGISTRAR.search(text)
    st.registrar = rg.group(1) if rg else ""
    ia = IANA_ID.search(text)
    st.registrar_iana_id = ia.group(1) if ia else ""
    st.nameservers = sorted({n.lower().rstrip(".") for n in NSERVER.findall(text)})
    ds = DNSSEC.search(text)
    if ds:
        st.dnssec = not ds.group(1).lower().startswith("unsigned")
    return st


async def lookup(domain: str) -> DomainState:
    tld = domain.rsplit(".", 1)[-1].lower()
    server = await server_for(tld)
    text = await query(server, domain)
    if "refer:" in text.lower() or len(text.strip()) < 20:
        raise WhoisError(f"unhelpful answer from {server}")
    return parse(domain, text)
