"""Cloudflare Registrar API (https://developers.cloudflare.com/registrar/registrar-api/).

Each order is a workflow: 201 when it finished within ten seconds, else 202 and a status page to look at."""

from __future__ import annotations

from .base import owned_rows, CAUGHT, ERROR, TAKEN, CheckResult, Field, Note, Registrar, RegisterResult, json_or_text, number

API = "https://api.cloudflare.com/client/v4"


class CloudflareRegistrar(Registrar):
    key = "cloudflare"
    homes = (API,)
    label = "Cloudflare"
    protocol = "REST · v4"
    rate_note = "1,200 requests per 5 minutes; an attempt takes two"
    min_gap = 0.6
    fields = [
        Field("account_id", "Account ID"),
        Field("token", "API token", secret=True, help="With the permission Registrar Domains Admin"),
    ]

    async def _call(self, method, path, **kw):
        r = await self.client.request(method, f"{API}/accounts/{self.config['account_id']}/registrar/{path}",
                                      headers={"Authorization": f"Bearer {self.config['token']}"}, **kw)
        d = json_or_text(r)
        err = next((e for e in d.get("errors") or [] if isinstance(e, dict)), {})
        text = err.get("message") or d.get("_text") or f"HTTP {r.status_code}"
        res = d.get("result")
        return r, res if isinstance(res, dict) else {}, str(text), str(err.get("code") or "")

    async def _look(self, domain) -> tuple[CheckResult, str, int]:
        r, res, text, code = await self._call("POST", "domain-check", json={"domains": [domain]})
        x = next((x for x in res.get("domains") or [] if x.get("name") == domain), None)
        if x is None:
            return CheckResult(None, message=text), code, r.status_code
        p, reason = x.get("pricing") or {}, x.get("reason") or ""
        sold = "extension" not in reason
        return CheckResult(bool(x.get("registrable")) if sold else None, number(p.get("registration_cost")),
                           p.get("currency", "USD"), x.get("tier") == "premium",
                           reason if sold else f"Cloudflare doesn't sell this extension through its API ({reason})",
                           number(p.get("renewal_cost"))), reason, r.status_code

    async def _check(self, domain):
        return (await self._look(domain))[0]

    def _state(self, res) -> RegisterResult | None:
        if res.get("state") == "succeeded":
            return RegisterResult(CAUGHT, "registered", "", 200)
        if res.get("state") == "failed":
            e = res.get("error") or {}
            return self.fail(e.get("message") or "Cloudflare couldn't complete the registration", e.get("code") or "FAILED", 200)
        return None

    async def _register(self, domain, years, coupon=""):
        chk, reason, http = await self._look(domain)  # asks the registry itself; an order for a taken name opens a workflow
        if chk.available is None:
            return RegisterResult(ERROR, chk.message, reason, http) if "extension" in reason or http == 403 else \
                self.fail(chk.message, reason, http)
        if not chk.available:
            return RegisterResult(TAKEN, "not available", reason, 200)
        if chk.premium:
            return RegisterResult(ERROR, "premium name, not bought: Cloudflare's API doesn't sell these", "PREMIUM", 200)
        body = {"domain_name": domain, "auto_renew": False, "years": years}  # left out, .ai would be two years
        r, res, text, code = await self._call("POST", "registrations", json=body)
        if r.status_code not in (200, 201, 202):
            return self.fail(text, code, r.status_code)
        if (done := self._state(res)) is not None:
            return done

        async def poll():
            return self._state((await self._call("GET", f"registrations/{domain}/registration-status"))[1])
        return await self.follow(domain, poll, "registration")

    async def _names(self, page):
        if not page:
            self._cursor = ""
        r = await self.client.get(f"{API}/accounts/{self.config['account_id']}/registrar/registrations", headers={"Authorization": f"Bearer {self.config['token']}"},
                                  params={"per_page": 50, **({"cursor": self._cursor} if self._cursor else {})})
        d = json_or_text(r)
        if r.status_code != 200 or not isinstance(d.get("result"), list):
            raise RuntimeError(str(next((e.get("message") for e in d.get("errors") or [] if isinstance(e, dict)), None) or d.get("_text") or f"HTTP {r.status_code}"))
        self._cursor = (d.get("result_info") or {}).get("cursor") or ""
        return owned_rows(d["result"]), bool(self._cursor)

    async def _owned(self, domain):
        r, res, _, _ = await self._call("GET", f"registrations/{domain}")
        if r.status_code == 200:
            return res.get("domain_name") == domain
        return False if r.status_code == 404 else None

    async def _ready(self):
        r, _, text, _ = await self._call("GET", "registrations")
        if r.status_code != 200 or not json_or_text(r).get("success"):
            return [Note("fail", f"{text}. Check the account ID, and that the token has Registrar Domains Admin")]
        chk = await self._check(self.spare_name())
        return [Note("ok", "The token and account ID work"),
                Note("ok", f"A .com costs {chk.price:.2f} {chk.currency}") if chk.price else
                Note("warn", f"The price check failed: {chk.message}"),
                Note("warn", "Cloudflare doesn't show these here, so check them on its website: a default payment method, a "
                     "default registrant contact, the accepted registration agreement, and how many names your account may hold")]
