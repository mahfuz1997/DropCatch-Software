"""Namecheap XML API adapter. https://www.namecheap.com/support/api/"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from .base import Registrar, RegisterResult

PROD = "https://api.namecheap.com/xml.response"
SANDBOX = "https://api.sandbox.namecheap.com/xml.response"
NS = {"nc": "http://api.namecheap.com/xml.response"}


class NamecheapRegistrar(Registrar):
    name = "namecheap"

    def __init__(self, api_user: str, api_key: str, client_ip: str, contact: dict,
                 sandbox: bool = False, client: httpx.AsyncClient | None = None, **_):
        super().__init__(client)
        self.url = SANDBOX if sandbox else PROD
        self.base = {"ApiUser": api_user, "ApiKey": api_key, "UserName": api_user, "ClientIp": client_ip}
        self.contact = contact  # keys: FirstName, LastName, Address1, City, StateProvince,
                                # PostalCode, Country, Phone, EmailAddress

    async def _call(self, command: str, params: dict) -> ET.Element:
        r = await self.client.get(self.url, params={**self.base, "Command": command, **params})
        return ET.fromstring(r.text)

    @staticmethod
    def _errors(root: ET.Element) -> str:
        return "; ".join(e.text or "" for e in root.findall(".//nc:Errors/nc:Error", NS))

    async def check(self, domain: str):
        root = await self._call("namecheap.domains.check", {"DomainList": domain})
        node = root.find(".//nc:DomainCheckResult", NS)
        return (node is not None and node.get("Available") == "true"), None

    async def register(self, domain: str, years: int = 1) -> RegisterResult:
        params = {"DomainName": domain, "Years": years}
        for role in ("Registrant", "Tech", "Admin", "AuxBilling"):
            for k, v in self.contact.items():
                params[f"{role}{k}"] = v
        root = await self._call("namecheap.domains.create", params)
        node = root.find(".//nc:DomainCreateResult", NS)
        if node is not None and node.get("Registered") == "true":
            charged = node.get("ChargedAmount")
            return RegisterResult(True, "registered", float(charged) if charged else None)
        return RegisterResult(False, self._errors(root) or "registration failed")
