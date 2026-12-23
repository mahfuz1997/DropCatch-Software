"""Netim REST API 1.0 (https://support.netim.com/en/docs/api-rest-1-0). Orders are operations: Done, Pending or Failed."""

from __future__ import annotations

import asyncio

from .base import CAUGHT, ERROR, TAKEN, TIMEOUT, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text, number

API = "https://rest.netim.com/1.0"


class NetimRegistrar(Registrar):
    key = "netim"
    homes = (API,)
    label = "Netim"
    protocol = "REST · 1.0"
    rate_note = "Request limit not published; Netim has to allow the API on your account"
    min_gap = 1.0
    fields = [
        Field("login", "Reseller ID"),
        Field("secret", "API password", secret=True, help="From the page API – DAS – OTE, not your account password"),
        Field("owner", "Owner contact ID", help="A contact made as an owner"),
        Field("contact_id", "Contact ID (admin/tech/billing)", help="A contact that isn't an owner, or your reseller ID"),
        Field("ns1", "Nameserver 1", required=False, default="ns1.netim.net"),
        Field("ns2", "Nameserver 2", required=False, default="ns2.netim.net"),
    ]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._session, self._door = "", asyncio.Lock()

    async def _sign_in(self):
        await self._login()

    async def _login(self) -> str:
        async with self._door:  # Netim limits how many sessions are open
            if not self._session:
                r = await self.client.post(f"{API}/session/", auth=(self.config["login"], self.config["secret"]),
                                           headers={"Content-Type": "application/json", "Accept-Language": "EN"})
                d = json_or_text(r)
                self._session = str(d.get("access_token") or "")
                if not self._session:
                    raise RuntimeError(f"Netim login failed: {d.get('message') or f'HTTP {r.status_code}'}")
            return self._session

    async def _call(self, method, path, **kw):
        for again in (False, True):
            key = await self._login()
            r = await self.client.request(method, f"{API}/{path}", headers={
                "Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept-Language": "EN"}, **kw)
            if again or r.status_code != 401:
                break
            if self._session == key:
                self._session = ""
        d = json_or_text(r)
        return r, d, str(d.get("message") or d.get("MESSAGE") or d.get("_text") or f"HTTP {r.status_code}")

    async def aclose(self) -> None:
        if self._session:
            try:
                await self.client.delete(f"{API}/session/", headers={"Authorization": f"Bearer {self._session}"})
            except Exception:  # noqa: BLE001 - it ends by itself later
                pass
        await super().aclose()

    async def _look(self, domain):
        r, d, text = await self._call("GET", f"domain/{domain}/check/")
        rows = d.get("_list") or [d]
        x = rows[0] if isinstance(rows[0], dict) else {}
        result, reason = str(x.get("result") or "").upper(), str(x.get("reason") or "").upper()
        if result == "NOT SOLD" or result == "CLOSED":
            text = f"{result} {reason}".strip().lower()
        elif result == "UNKNOWN":
            text = f"the registry's answer is unknown ({reason.lower()})"
        return r, CheckResult({"AVAILABLE": True, "NOT AVAILABLE": False}.get(result), currency="EUR",
                              premium=reason == "PREMIUM", message=reason.lower() if result.endswith("AVAILABLE") else text), result

    async def _check(self, domain):
        return (await self._look(domain))[1]

    async def _register(self, domain, years, coupon=""):
        # Looked up first: a premium name would be ordered at its special price.
        r, chk, result = await self._look(domain)
        if chk.available is None:
            return RegisterResult(TIMEOUT, chk.message, result, r.status_code) if result == "UNKNOWN" else \
                RegisterResult(ERROR, chk.message, result, r.status_code) if result else self.fail(chk.message, "", r.status_code)
        if not chk.available:
            return RegisterResult(TAKEN, "not available", result, r.status_code)
        if chk.premium or chk.message:
            return RegisterResult(ERROR, f"special allocation or price ({chk.message}), not bought", "PREMIUM", 200)
        c = self.config
        r, d, text = await self._call("POST", f"domain/{domain}/", json={
            "idOwner": c["owner"], "idAdmin": c["contact_id"], "idTech": c["contact_id"], "idBilling": c["contact_id"],
            "ns1": c["ns1"], "ns2": c["ns2"], "duration": years})
        if r.status_code >= 400 or not d.get("STATUS"):
            return self.fail(text, str(d.get("code") or ""), r.status_code)
        if (done := self._state(d)) is not None:
            return done

        async def poll():
            return self._state((await self._call("GET", f"operation/{d.get('ID_OPE')}"))[1])
        return await self.follow(domain, poll)

    def _state(self, d) -> RegisterResult | None:
        status = str(d.get("STATUS") or "").lower()
        if status == "done":
            return RegisterResult(CAUGHT, "registered", "Done", 200)
        if status in ("failed", "cancelled"):
            return self.fail(d.get("MESSAGE") or f"Netim: the order was {status}", status, 200)
        return None

    async def _owned(self, domain):
        r, _, _ = await self._call("GET", f"domain/{domain}/info/")
        return True if r.status_code == 200 else None  # the error for "not yours" isn't documented

    async def _ready(self):
        r, d, text = await self._call("GET", "account/")
        if r.status_code != 200:
            return [Note("fail", text)]
        notes = [Note("ok", "The login works"), *self.balance_note(number(d.get("BALANCE_AMOUNT")), "EUR")]
        for name, word in (("owner", "owner"), ("contact_id", "admin/tech/billing")):
            r, _, text = await self._call("GET", f"contact/{self.config[name]}")
            if r.status_code != 200 and self.config[name] != self.config["login"]:
                notes.append(Note("fail", f"The {word} contact ID: {text}"))
        return notes
