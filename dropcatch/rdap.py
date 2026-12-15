"""RDAP client: the modern, JSON replacement for WHOIS."""

from __future__ import annotations

import time
from datetime import datetime

import httpx

from .lifecycle import DomainState, Stage, classify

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


class RdapError(Exception):
    pass


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class RdapClient:
    def __init__(self, client: httpx.AsyncClient | None = None, timeout: float = 10.0):
        self._client = client or httpx.AsyncClient(
            timeout=timeout, headers={"Accept": "application/rdap+json"}, follow_redirects=True
        )
        self._servers: dict[str, str] = dict(FALLBACK_SERVERS)
        self._bootstrap_loaded_at = 0.0

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _load_bootstrap(self) -> None:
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
        r = await self._client.get(url)
        if r.status_code == 404:
            return DomainState(domain, Stage.AVAILABLE, note="not found in registry")
        if r.status_code == 429:
            raise RdapError("rate limited by RDAP server")
        r.raise_for_status()
        data = r.json()

        events = {e.get("eventAction"): e.get("eventDate") for e in data.get("events", [])}
        return classify(
            domain,
            statuses=data.get("status", []),
            expires=_parse_dt(events.get("expiration")),
            last_changed=_parse_dt(events.get("last changed")),
        )

    async def is_available(self, domain: str) -> bool:
        return (await self.lookup(domain)).stage is Stage.AVAILABLE
