"""Porkbun API v3 adapter. https://porkbun.com/api/json/v3/documentation"""

from __future__ import annotations

import httpx

from .base import Registrar, RegisterResult

API = "https://api.porkbun.com/api/json/v3"


class PorkbunRegistrar(Registrar):
    name = "porkbun"

    def __init__(self, api_key: str, secret_key: str, client: httpx.AsyncClient | None = None, **_):
        super().__init__(client)
        self.auth = {"apikey": api_key, "secretapikey": secret_key}

    async def _post(self, path: str, extra: dict | None = None) -> dict:
        r = await self.client.post(f"{API}{path}", json={**self.auth, **(extra or {})})
        try:
            return r.json()
        except ValueError:
            return {"status": "ERROR", "message": f"HTTP {r.status_code}"}

    async def check(self, domain: str):
        data = await self._post(f"/domain/checkDomain/{domain}")
        resp = data.get("response") or {}
        avail = data.get("status") == "SUCCESS" and resp.get("avail") == "yes"
        price = float(resp["price"]) if resp.get("price") else None
        return avail, price

    async def register(self, domain: str, years: int = 1) -> RegisterResult:
        avail, price = await self.check(domain)
        if not avail:
            return RegisterResult(False, "not available")
        # Porkbun requires the exact price in pennies as a confirmation.
        cost = int(round((price or 0) * 100 * years))
        data = await self._post(
            f"/domain/create/{domain}", {"cost": cost, "agreeToTerms": "yes"}
        )
        ok = data.get("status") == "SUCCESS"
        return RegisterResult(ok, data.get("message", "registered" if ok else "failed"), price)
