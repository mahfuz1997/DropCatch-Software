"""NameSilo API (JSON responses).

Automated use has to go through /apibatch: NameSilo stops repeated calls on the plain /api address and may
suspend the account. For .com and .net it also has a drop-catching command, registerDomainDrop, open for
a while around the daily drop and paid from account funds only."""

from __future__ import annotations

from datetime import datetime, time, timezone

from .base import (owned_rows, COUPON_FIELDS, CAUGHT, RATE_LIMITED, TAKEN, TIMEOUT, CheckResult, Field, Note, Registrar,
                   RegisterResult, json_or_text, number)

API = "https://www.namesilo.com/apibatch"
OK_CODES = {"300", "301", "302"}
# The live API says 11:45 to 13:15 UTC (its documentation says until 15:45). Outside it the command
# answers 210 and the normal one is used.
DROP_FROM, DROP_TO = time(11, 45), time(13, 15)


def in_drop_window(now: datetime | None = None) -> bool:
    return DROP_FROM <= (now or datetime.now(timezone.utc)).time() < DROP_TO


class NameSiloRegistrar(Registrar):
    key = "namesilo"
    homes = (API,)
    label = "NameSilo"
    protocol = "REST · apibatch"
    rate_note = "1 request/second, one at a time"
    max_in_flight = 1
    min_gap = 1.0
    fields = [
        Field("api_key", "API key", secret=True),
        Field("drop_api", "Use NameSilo's drop-catching command for .com and .net around the daily drop",
              kind="bool", required=False, default=True,
              help="Free, 11:45 to 13:15 UTC. Paid from account funds only; coupons don't apply to it."),
        *COUPON_FIELDS,
    ]
    supports_coupon = True

    async def _call(self, op, params):
        r = await self.client.get(f"{API}/{op}", params={"version": 1, "type": "json",
                                                         "key": self.config["api_key"], **params})
        d = json_or_text(r)
        reply = d.get("reply")
        return r, reply if isinstance(reply, dict) else {"detail": d.get("_text") or f"HTTP {r.status_code}"}

    async def _check(self, domain):
        _, reply = await self._call("checkRegisterAvailability", {"domains": domain})
        if str(reply.get("code")) not in OK_CODES:
            return CheckResult(None, message=reply.get("detail", "check failed"))
        entry = reply.get("available")
        if isinstance(entry, dict):
            entry = entry.get("domain")
        if isinstance(entry, list):
            entry = entry[0] if entry else None
        if isinstance(entry, dict):
            return CheckResult(True, number(entry.get("price")), premium=str(entry.get("premium")) in ("1", "True"),
                               renewal=number(entry.get("renew")))
        return CheckResult(bool(entry))

    async def _register(self, domain, years, coupon=""):
        base = {"domain": domain, "years": years, "auto_renew": 0}
        if self.config["drop_api"] and not coupon and domain.endswith((".com", ".net")) and in_drop_window():
            r, reply = await self._call("registerDomainDrop", base)
            if not (str(reply.get("code")) == "210" and "only be used between" in str(reply.get("detail"))):
                return self._result(r, reply)
        r, reply = await self._call("registerDomain", {**base, **({"coupon": coupon} if coupon else {})})
        return self._result(r, reply)

    def _result(self, r, reply) -> RegisterResult:
        code, detail = str(reply.get("code", "")), str(reply.get("detail") or "failed")
        if code in OK_CODES:
            return RegisterResult(CAUGHT, reply.get("message") or detail, code, r.status_code,
                                  number(reply.get("order_amount")))
        if code == "400":  # "Existing API request is still processing"
            return RegisterResult(RATE_LIMITED, detail, code, r.status_code)
        if code == "262":  # already active within NameSilo
            return RegisterResult(TAKEN, detail, code, r.status_code)
        if code in ("115", "201"):  # registry not responding / internal error
            return RegisterResult(TIMEOUT, detail, code, r.status_code)
        return self.fail(detail, code, r.status_code)

    sets_ns = True

    async def _nameservers(self, domain, hosts):
        _, reply = await self._call("changeNameServers", {"domain": domain, **{f"ns{i}": h for i, h in enumerate(hosts[:13], 1)}})
        return "" if str(reply.get("code")) in OK_CODES else str(reply.get("detail") or "refused")

    async def _names(self, page):
        _, reply = await self._call("listDomains", {"page": page + 1, "pageSize": 1000})
        if str(reply.get("code")) not in OK_CODES:
            raise RuntimeError(reply.get("detail") or "NameSilo sent no list")
        got = reply.get("domains") or []
        got = got.get("domain") or [] if isinstance(got, dict) else got
        got = [x.get("domain", x) if isinstance(x, dict) and isinstance(x.get("domain"), dict) else x for x in (got if isinstance(got, list) else [got])]
        return owned_rows(got), len(got) >= 1000

    async def _owned(self, domain):
        _, reply = await self._call("getDomainInfo", {"domain": domain})
        return {"300": True, "200": False}.get(str(reply.get("code")))

    async def _ready(self):
        _, reply = await self._call("getAccountBalance", {})
        if str(reply.get("code")) not in OK_CODES:
            return [Note("fail", f"{reply.get('code', '')} {reply.get('detail', 'no answer')}".strip())]
        notes = [Note("ok", "The API key works"), *self.balance_note(number(reply.get("balance")))]
        if self.config["drop_api"]:
            notes.append(Note("ok", "Drop-catching command is on for .com and .net, 11:45 to 13:15 UTC "
                              "(it can only spend account funds, not a card)"))
        return notes
