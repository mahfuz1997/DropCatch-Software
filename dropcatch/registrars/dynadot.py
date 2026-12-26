"""Dynadot: API3 (JSON) with the API key, or the signed RESTful v2 when the secret key is filled in too."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json

import httpx

from .base import (owned_rows, COUPON_FIELDS, CAUGHT, CheckResult, Field, Note, Registrar, RegisterResult, dig, json_or_text,
                   number)

HOST = "https://api.dynadot.com"
API = f"{HOST}/api3.json"


def v2_signature(api_key: str, secret: str, path: str, body: str, request_id: str = "") -> str:
    msg = "\n".join([api_key, path, request_id, body])
    return base64.b64encode(hmac.new(secret.encode(), msg.encode(), hashlib.sha256).digest()).decode()


class DynadotRegistrar(Registrar):
    key = "dynadot"
    homes = (API,)
    label = "Dynadot"
    protocol = "REST · api3.json or v2"
    rate_note = "regular accounts: 1 request at a time, 60/min; bulk: 5 at a time, 600/min"
    hangs_up = True
    max_in_flight = 1
    min_gap = 1.0
    fields = [Field("api_key", "API key", secret=True),
              Field("api_secret", "Secret key (optional, uses the newer v2 API)", secret=True, required=False,
                    default="", help="Next to the API key at Dynadot. Without it the older API3 is used, "
                    "which Dynadot plans to retire."),
              Field("currency", "Currency", required=False, default="USD"),
              Field("threads", "Requests allowed at once", kind="number", required=False, default=1,
                    help="1 on a regular account, 5 on Bulk, 35 on Super Bulk"),
              *COUPON_FIELDS]
    supports_coupon = True

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        threads = max(1, int(float(self.config["threads"] or 1)))
        if threads > 1:
            self.max_in_flight, self.min_gap = threads, 0.01 if threads >= 35 else 0.1

    def lanes(self, config):
        return int(float(config.get("threads") or 1))

    async def _call(self, params):
        r = await self.client.get(API, params={"key": self.config["api_key"], **params})
        d = json_or_text(r)
        # Errors such as a bad key come back under "Response", not "SearchResponse".
        resp = next((v for k, v in d.items() if k.endswith("Response") and isinstance(v, dict)), {})
        return r, resp or {"Error": d.get("_text") or f"HTTP {r.status_code}"}

    async def _v2(self, method, path, body=None):
        text = json.dumps(body, separators=(",", ":")) if body is not None else ""
        key = self.config["api_key"]
        r = await self.client.request(method, HOST + path, content=text or None, headers={
            "Authorization": f"Bearer {key}", "Accept": "application/json", "Content-Type": "application/json",
            "X-Signature": v2_signature(key, self.config["api_secret"], path, text)})
        d = json_or_text(r)
        # Its own code decides: an HTTP 200 without one is not a success.
        code = int(number(d.get("code")) or (r.status_code if r.status_code >= 400 else 0))
        err = d.get("error") if isinstance(d.get("error"), dict) else {}
        return code, d, err.get("description") or d.get("message") or d.get("_text") or f"HTTP {r.status_code}"

    @staticmethod
    def _ok(resp) -> bool:
        return str(resp.get("ResponseCode")) == "0" and str(resp.get("Status") or "success").lower() == "success"

    @staticmethod
    def _why(resp) -> str:
        status = str(resp.get("Status") or "")
        return ": ".join(x for x in (status if status.lower() not in ("success", "error") else "",
                                     str(resp.get("Error") or "")) if x) or status or "failed"

    async def _check(self, domain):
        _, resp = await self._call({"command": "search", "domain0": domain, "show_price": 1,
                                    "currency": self.config["currency"]})
        if str(resp.get("ResponseCode")) != "0":
            return CheckResult(None, message=self._why(resp))
        res = (resp.get("SearchResults") or [{}])[0]
        if res.get("Available") not in ("yes", "no"):
            return CheckResult(None, message=self._why(res))
        return CheckResult(res["Available"] == "yes", number(res.get("Price")), self.config["currency"])

    async def _register(self, domain, years, coupon=""):
        if self.config["api_secret"]:
            body = {"domain": {"duration": years, "privacy": "off"}, "currency": self.config["currency"]}
            if coupon:
                body["coupon_code"] = coupon
            code, d, why = await self._v2("POST", f"/restful/v2/domains/{domain}/register", body)
            if 200 <= code < 300:
                return RegisterResult(CAUGHT, "registered", "", code)
            return self.fail(why, str(code), code)
        params = {"command": "register", "domain": domain, "duration": years, "currency": self.config["currency"]}
        if coupon:
            params["coupon"] = coupon
        r, resp = await self._call(params)
        if self._ok(resp):
            return RegisterResult(CAUGHT, "registered", "", r.status_code)
        return self.fail(self._why(resp), str(resp.get("ResponseCode", "")), r.status_code)

    # ---- backorders: v2 with the secret key, else the older API
    async def _order(self, method: str, command: str, domain: str) -> tuple[bool, str]:
        try:
            if self.config["api_secret"]:
                code, _, why = await self._v2(method, f"/restful/v2/aftermarket/backorders/requests/{domain}",
                                              {} if method == "POST" else None)
                return 200 <= code < 300, "" if 200 <= code < 300 else why
            _, resp = await self._call({"command": command, "domain": domain})
            return self._ok(resp), "" if self._ok(resp) else self._why(resp)
        except httpx.HTTPError as e:
            return False, f"Dynadot didn't answer ({type(e).__name__}): look at your backorders there before trying again"

    async def backorder(self, domain: str) -> tuple[bool, str]:
        return await self._order("POST", "add_backorder_request", domain)

    async def cancel_backorder(self, domain: str) -> tuple[bool, str]:
        return await self._order("DELETE", "delete_backorder_request", domain)

    async def backorders(self) -> list[dict]:
        if not self.config["api_secret"]:
            raise ValueError("reading your Dynadot backorders needs the secret key: add it to your Dynadot account")
        try:
            code, d, why = await self._v2("GET", "/restful/v2/aftermarket/backorders/requests")
        except httpx.HTTPError as e:
            raise ValueError(f"Dynadot didn't answer ({type(e).__name__}): try again in a moment") from e
        if not 200 <= code < 300:
            raise ValueError(f"Dynadot: {why}")
        from ..backorders import dynadot_orders
        return dynadot_orders(d)

    sets_ns, lists_sale = True, "Dynadot marketplace"

    async def _nameservers(self, domain, hosts):
        _, resp = await self._call({"command": "set_ns", "domain": domain, **{f"ns{i}": h for i, h in enumerate(hosts[:13])}})
        return "" if self._ok(resp) else self._why(resp)

    async def _list_sale(self, domain, price, floor):
        _, resp = await self._call({"command": "set_for_sale", "domains": domain, "for_sale_type": "marketplace", "listing_type": "buy_now",
                                    "price": f"{price:.2f}"})
        return "" if self._ok(resp) else self._why(resp)

    async def _names(self, page):
        _, resp = await self._call({"command": "list_domain", "count_per_page": 250, "page_index": page})
        if not self._ok(resp):
            raise RuntimeError(self._why(resp))
        got = resp.get("MainDomains") or []
        return owned_rows(got), len(got) >= 250

    async def _owned(self, domain):
        _, resp = await self._call({"command": "domain_info", "domain": domain})
        return True if self._ok(resp) else None

    async def _ready(self):
        if self.config["api_secret"]:
            code, d, why = await self._v2("GET", "/restful/v2/accounts/info")
            if not 200 <= code < 300:
                return [Note("fail", f"v2 API: {why}. Check both keys, and that this computer's IP is allowed")]
            return [Note("ok", "Both keys work (v2 API)"), *self.balance_note(dig(d, "balance", "amount"))]
        _, resp = await self._call({"command": "account_info"})
        if not self._ok(resp):
            return [Note("fail", f"{self._why(resp)}. Check the key, and that this computer's IP is on "
                         f"Dynadot's allow list")]
        return [Note("ok", "The API key works"), *self.balance_note(dig(resp, "balance", "amount"))]
