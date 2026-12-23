"""Vercel Domains Registrar API (https://vercel.com/docs/domains/registrar-api)."""

from __future__ import annotations

from .base import owned_rows, CAUGHT, ERROR, TAKEN, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text, number

API = "https://api.vercel.com/v1/registrar"


class VercelRegistrar(Registrar):
    key = "vercel"
    homes = (API,)
    label = "Vercel"
    protocol = "REST · v1"
    rate_note = "Request limit for orders not published"
    min_gap = 1.0
    needs_contact = True
    fields = [
        Field("token", "Access token", secret=True),
        Field("team_id", "Team ID", required=False, default="", help="Starts with team_. Empty: your own account"),
    ]

    async def _call(self, method, path, open_=False, **kw):
        team = self.config["team_id"]
        r = await self.client.request(method, f"{API}/{path}", params={"teamId": team} if team and not open_ else None,
                                      headers={} if open_ else {"Authorization": f"Bearer {self.config['token']}"}, **kw)
        return r, json_or_text(r)

    async def _look(self, domain):
        r, d = await self._call("POST", "domains/search", open_=True, json={"domains": [domain]})
        x = next((x for x in d.get("results") or [] if x.get("domain") == domain), None)
        if x is None or not isinstance(x.get("available"), bool):
            return CheckResult(None, message=str((x or d).get("message") or d.get("_text") or f"HTTP {r.status_code}")), r
        return CheckResult(x["available"], number(x.get("price")), premium=bool(x.get("premium")), renewal=number(x.get("renewalPrice"))), r

    async def _check(self, domain):
        return (await self._look(domain))[0]

    async def _register(self, domain, years, coupon=""):
        chk, r = await self._look(domain)  # the order has to name the price
        if chk.available is None:
            return self.fail(chk.message, "", r.status_code)
        if not chk.available:
            return RegisterResult(TAKEN, "not available", "domain_not_available", 200)
        if chk.premium or not chk.price:
            return RegisterResult(ERROR, "premium name or no price, not bought", "PREMIUM", 200)
        who = {"firstName": "first_name", "lastName": "last_name", "email": "email", "phone": "phone", "address1": "address1",
               "address2": "address2", "city": "city", "state": "state", "zip": "postal_code", "companyName": "organization"}
        contact = {k: self.c(v) for k, v in who.items() if self.c(v)}
        contact.setdefault("state", self.c("city"))  # required, also where a country has no states
        r, d = await self._call("POST", f"domains/{domain}/buy", json={
            "autoRenew": False, "years": years, "expectedPrice": round(chk.price * years, 2),
            "contactInformation": {**contact, "country": self.c("country").upper()}})
        if r.status_code != 200 or not d.get("orderId"):
            code = str(d.get("code") or "")
            return self.fail(d.get("message") or code or d.get("_text") or f"HTTP {r.status_code}", code, r.status_code)

        async def poll():
            _, o = await self._call("GET", f"orders/{d['orderId']}")
            mine = next((x for x in o.get("domains") or [] if x.get("domainName") == domain), {})
            if "completed" in (o.get("status"), mine.get("status")):
                return RegisterResult(CAUGHT, "registered", "", 200)
            if "failed" in (o.get("status"), mine.get("status")):
                e = next((e for e in (mine.get("error"), o.get("error")) if isinstance(e, dict)), {})
                return self.fail(f"Vercel couldn't complete the order: {e.get('code') or 'no reason given'}",
                                 e.get("code") or "FAILED", 200)
            return None
        return await self.follow(domain, poll)

    async def _names(self, page):
        if not page:
            self._until = None
        team = self.config["team_id"]
        r = await self.client.get("https://api.vercel.com/v5/domains", headers={"Authorization": f"Bearer {self.config['token']}"},
                                  params={"limit": 100, **({"teamId": team} if team else {}), **({"until": self._until} if self._until else {})})
        d = json_or_text(r)
        if r.status_code != 200:
            raise RuntimeError(str((d.get("error") or {}).get("message") or d.get("_text") or f"HTTP {r.status_code}"))
        self._until = (d.get("pagination") or {}).get("next")
        # names you only connected to Vercel have no expiry date there: they are registered elsewhere
        return owned_rows([x for x in d.get("domains") or [] if x.get("expiresAt")]), bool(self._until)

    async def _owned(self, domain):
        team = self.config["team_id"]
        r = await self.client.get(f"https://api.vercel.com/v5/domains/{domain}", params={"teamId": team} if team else None,
                                  headers={"Authorization": f"Bearer {self.config['token']}"})
        if r.status_code == 404:
            return False
        # A name you only connected to Vercel is listed too: boughtAt is set for one bought there.
        d = json_or_text(r).get("domain")
        return bool(d.get("boughtAt")) if r.status_code == 200 and isinstance(d, dict) else None

    async def _ready(self):
        r, d = await self._call("GET", "orders/dropcatch-check")
        if r.status_code in (401, 403):
            return [Note("fail", f"The access token was refused: {d.get('code') or r.status_code}. Check the token and team ID")]
        chk = await self._check(self.spare_name())
        return [Note("ok", "The access token works") if r.status_code in (400, 404) else
                Note("fail", f"Vercel answered HTTP {r.status_code}, so the token isn't confirmed"),
                Note("ok", f"A .com costs {chk.price:.2f} USD") if chk.price else
                Note("warn", f"The price check failed: {chk.message}"),
                Note("warn", "Vercel charges the payment method on your account: make sure there is one"),
                Note("warn", "Use the email address of your Vercel account in the Settings contact, or confirm the email it "
                     "sends within 15 days: otherwise the name is suspended")]
