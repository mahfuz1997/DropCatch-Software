"""RDAP client: the modern, JSON replacement for WHOIS."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime

import httpx

from . import whois
from .dnscount import Lines
from .lifecycle import DomainState, Stage, classify
from .ready import OPEN

IANA_BOOTSTRAP = "https://data.iana.org/rdap/dns.json"

# Fallback servers so common TLDs work without the bootstrap file.
FALLBACK_SERVERS = {
    "com": "https://rdap.verisign.com/com/v1/",
    "net": "https://rdap.verisign.com/net/v1/",
    "org": "https://rdap.publicinterestregistry.org/rdap/",
    "info": "https://rdap.identitydigital.services/rdap/",
    "io": "https://rdap.identitydigital.services/rdap/",
    "co": "https://rdap.registry.co/co/",
}


def _vcard_name(entity: dict) -> str:
    card = entity.get("vcardArray") or []
    if len(card) > 1:
        for prop in card[1]:
            if prop and prop[0] == "fn":
                return str(prop[-1])
    return ""


class RdapError(Exception):
    pass


class RateLimited(RdapError):
    """The registry had enough questions for now. wait = the seconds it asked for, if it said so."""

    def __init__(self, wait: str | None = None):
        super().__init__("rate limited by RDAP server")
        self.wait = float(wait) if (wait or "").strip().isdigit() else None


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class RdapClient:
    def __init__(self, client: httpx.AsyncClient | None = None, timeout: float = 10.0):
        ctx = None if client else httpx.create_ssl_context()
        self._client = client or httpx.AsyncClient(
            timeout=timeout, headers={"Accept": "application/rdap+json"}, follow_redirects=True, limits=OPEN, verify=ctx
        )
        self.dns = Lines(ctx) if ctx else None
        self._servers: dict[str, str] = dict(FALLBACK_SERVERS)
        self._bootstrap_loaded_at = 0.0
        self._bootstrap_lock = asyncio.Lock()

    async def aclose(self) -> None:
        if self.dns:
            await self.dns.aclose()
        await self._client.aclose()

    async def _load_bootstrap(self) -> None:
        """Read IANA's list of registry servers once a day. Hundreds of lookups can need it at the same moment:
        the first one reads it and the others wait."""
        async with self._bootstrap_lock:
            await self._read_bootstrap()

    async def _read_bootstrap(self) -> None:
        if time.time() - self._bootstrap_loaded_at < 86400:
            return
        try:
            r = await self._client.get(IANA_BOOTSTRAP)
            r.raise_for_status()
            for tlds, urls in r.json().get("services", []):
                https = [u for u in urls if u.startswith("https")] or urls
                for tld in tlds:
                    self._servers[tld.lower()] = https[0]
        except (httpx.HTTPError, ValueError):
            pass  # keep fallbacks
        self._bootstrap_loaded_at = time.time()

    async def server_for(self, domain: str) -> str:
        tld = domain.rsplit(".", 1)[-1].lower()
        if tld not in self._servers:
            await self._load_bootstrap()
        try:
            base = self._servers[tld]
        except KeyError:
            raise RdapError(f"no RDAP server known for .{tld}") from None
        return base if base.endswith("/") else base + "/"

    async def lookup(self, domain: str) -> DomainState:
        domain = domain.strip().lower().rstrip(".")
        url = f"{await self.server_for(domain)}domain/{domain}"
        try:
            r = await self._client.get(url)
        except httpx.TransportError:  # the registry dropped a reused connection (1-2% under load): ask once more
            await asyncio.sleep(0.2)
            r = await self._client.get(url)
        if r.status_code == 404:
            return DomainState(domain, Stage.AVAILABLE, note="not found in registry", raw={"status": 404})
        if r.status_code == 429:
            raise RateLimited(r.headers.get("retry-after"))
        if r.status_code >= 400:
            raise RdapError(f"RDAP HTTP {r.status_code}")
        try:
            data = r.json()
        except ValueError as e:
            raise RdapError("RDAP answer was not JSON") from e

        events = {e.get("eventAction"): e.get("eventDate") for e in data.get("events", [])}
        st = classify(
            domain,
            statuses=data.get("status", []),
            expires=_parse_dt(events.get("expiration")),
            last_changed=_parse_dt(events.get("last changed")),
            registered=_parse_dt(events.get("registration")),
        )
        st.raw = data
        st.server = url.rsplit("/domain/", 1)[0]
        st.registered = _parse_dt(events.get("registration"))
        st.nameservers = sorted(n.get("ldhName", "").lower() for n in data.get("nameservers", []) if n.get("ldhName"))
        sec = data.get("secureDNS") or {}
        if "delegationSigned" in sec:
            st.dnssec = bool(sec["delegationSigned"])
        for ent in data.get("entities", []):
            if "registrant" in ent.get("roles", []) and not st.registrant_org:
                st.registrant_org = _vcard_name(ent)
        for ent in data.get("entities", []):
            if "registrar" in ent.get("roles", []):
                st.registrar = _vcard_name(ent) or ent.get("handle", "")
                for pid in ent.get("publicIds", []):
                    if "iana" in pid.get("type", "").lower():
                        st.registrar_iana_id = str(pid.get("identifier", ""))
                st.registrar_iana_id = st.registrar_iana_id or (ent.get("handle", "") if str(ent.get("handle", "")).isdigit() else "")
                break
        return st

    async def lookup_any(self, domain: str) -> DomainState:
        """RDAP first, WHOIS on port 43 as a fallback. Raises if both fail:
        a failed lookup is never reported as 'available'."""
        try:
            return await self.lookup(domain)
        except (RdapError, httpx.HTTPError) as rdap_err:
            try:
                return await whois.lookup(domain)
            except whois.WhoisError as whois_err:
                raise RdapError(f"RDAP: {rdap_err}; WHOIS: {whois_err}") from whois_err

    async def is_available(self, domain: str) -> bool:
        return (await self.lookup(domain)).stage is Stage.AVAILABLE
