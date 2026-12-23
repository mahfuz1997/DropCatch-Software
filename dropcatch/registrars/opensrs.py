"""OpenSRS (Tucows) XML API (https://domains.opensrs.guide/docs)."""

from __future__ import annotations

import hashlib
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from .base import owned_rows, CAUGHT, ERROR, TAKEN, CheckResult, Field, Note, Registrar, RegisterResult, number

LIVE = "https://rr-n1-tor.opensrs.net:55443"
TEST = "https://horizon.opensrs.net:55443"


def encode(v) -> str:
    if isinstance(v, dict):
        return "<dt_assoc>" + "".join(f'<item key="{escape(str(k))}">{encode(x)}</item>' for k, x in v.items()) + "</dt_assoc>"
    if isinstance(v, list):
        return "<dt_array>" + "".join(f'<item key="{i}">{encode(x)}</item>' for i, x in enumerate(v)) + "</dt_array>"
    return escape(str(v))


def decode(item):
    kids = list(item)
    if not kids:
        return (item.text or "").strip()
    if kids[0].tag == "dt_assoc":
        return {i.get("key"): decode(i) for i in kids[0]}
    if kids[0].tag == "dt_array":
        return [decode(i) for i in kids[0]]
    return (item.text or "").strip()


def envelope(action: str, attributes: dict) -> str:
    body = encode({"protocol": "XCP", "action": action, "object": "DOMAIN", "attributes": attributes})
    return ("<?xml version='1.0' encoding='UTF-8' standalone='no' ?>\n<!DOCTYPE OPS_envelope SYSTEM 'ops.dtd'>\n"
            f"<OPS_envelope><header><version>0.9</version></header><body><data_block>{body}</data_block></body></OPS_envelope>")


def signature(xml: str, key: str) -> str:
    return hashlib.md5((hashlib.md5((xml + key).encode()).hexdigest() + key).encode()).hexdigest()


class OpenSrsRegistrar(Registrar):
    key = "opensrs"
    homes = (LIVE, TEST)
    label = "OpenSRS"
    protocol = "XML · signed"
    rate_note = "Request limit not published; IP allow list required"
    min_gap = 1.0
    needs_contact = True
    fields = [
        Field("username", "Reseller username"),
        Field("api_key", "API key", secret=True, help="Account settings, API settings. Add this computer's IP there too"),
        Field("reg_username", "Registrant username", help="3 to 20 letters and digits. New or one you used before; your names "
              "are filed under it"),
        Field("reg_password", "Registrant password", secret=True, help="10 to 20 characters"),
        Field("test", "Use the test environment", kind="bool", required=False, default=False),
    ]

    async def _call(self, action, **attributes):
        xml = envelope(action, attributes)
        r = await self.client.post(TEST if self.config["test"] else LIVE, content=xml.encode(), headers={
            "Content-Type": "text/xml", "X-Username": self.config["username"],
            "X-Signature": signature(xml, self.config["api_key"])})
        try:
            top = ElementTree.fromstring(r.content).find("./body/data_block/dt_assoc")
        except ElementTree.ParseError:
            top = None
        d = {i.get("key"): decode(i) for i in top} if top is not None else \
            {"response_text": r.text[:200] or f"HTTP {r.status_code}"}
        if not isinstance(d.get("attributes"), dict):
            d["attributes"] = {}
        return r, d, str(d.get("response_code") or ""), str(d.get("response_text") or f"HTTP {r.status_code}")

    async def _look(self, domain):
        r, d, code, text = await self._call("LOOKUP", domain=domain, no_cache=1)
        premium = "premium" in str(d["attributes"].get("reason") or "").lower()
        return r, CheckResult({"210": True, "211": False}.get(code), premium=premium, message=text), code

    async def _check(self, domain):
        chk = (await self._look(domain))[1]
        if chk.available:
            _, d, _, _ = await self._call("GET_PRICE", domain=domain, reg_type="new", period=1)
            chk.price = number(d["attributes"].get("price"))
        return chk

    async def _register(self, domain, years, coupon=""):
        # Looked up first: OpenSRS parks an order it can't fill in a queue instead of dropping it.
        r, chk, code = await self._look(domain)
        if chk.available is None:
            return self.fail(chk.message, code, r.status_code)
        if not chk.available:
            return RegisterResult(TAKEN, chk.message, code, r.status_code)
        if chk.premium:
            return RegisterResult(ERROR, "premium name, not bought", "PREMIUM", 200)
        who = {k: self.c(v) for k, v in {
            "first_name": "first_name", "last_name": "last_name", "org_name": "organization", "email": "email", "phone": "phone",
            "address1": "address1", "address2": "address2", "city": "city", "state": "state", "postal_code": "postal_code",
        }.items() if self.c(v)}
        who["country"] = self.c("country").upper()
        who.setdefault("org_name", f"{self.c('first_name')} {self.c('last_name')}".strip())
        r, d, code, text = await self._call(
            "SW_REGISTER", domain=domain, reg_type="new", period=years, handle="process", auto_renew=0, f_whois_privacy=1,
            custom_nameservers=0, custom_tech_contact=0, reg_username=self.config["reg_username"],
            reg_password=self.config["reg_password"], contact_set={"owner": who, "admin": who, "billing": who})
        a = d["attributes"]
        if code == "200" and str(d.get("is_success")) == "1" and not a.get("forced_pending"):
            return RegisterResult(CAUGHT, text or "registered", "200", r.status_code)
        if code == "250":  # sent to a registry that answers later
            async def poll():
                return RegisterResult(CAUGHT, "registered", "200", 200) if await self._owned(domain) else None
            return await self.follow(domain, poll)
        why = a.get("error") or a.get("registration_text") or text
        if a.get("forced_pending"):
            why = f"{why}. OpenSRS kept the order as pending: cancel it there"
        return RegisterResult(TAKEN, why, code, r.status_code) if code == "485" else self.fail(why, code, r.status_code)

    async def _names(self, page):
        _, d, code, text = await self._call("GET_DOMAINS_BY_EXPIREDATE", exp_from="2000-01-01", exp_to="2100-01-01", limit="1000", page=str(page + 1))
        if code != "200":
            raise RuntimeError(text)
        a = d["attributes"]
        got = a.get("exp_domains") or []
        return owned_rows(got if isinstance(got, list) else list(got.values())), str(a.get("remainder")) == "1"

    async def _owned(self, domain):
        _, d, _, _ = await self._call("BELONGS_TO_RSP", domain=domain)
        return {"1": True, "0": False}.get(str(d["attributes"].get("belongs_to_rsp")))

    async def _ready(self):
        _, d, code, text = await self._call("GET_BALANCE")
        if code != "200":
            return [Note("fail", f"{text}. Check the username and key, and that this computer's IP is on the list")]
        total, held = number(d["attributes"].get("balance")), number(d["attributes"].get("hold_balance")) or 0
        return [Note("ok", "The key and IP work"), *self.balance_note(None if total is None else total - held)]
