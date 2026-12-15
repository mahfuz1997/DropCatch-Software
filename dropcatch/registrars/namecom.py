"""Name.com Core API v4."""

from __future__ import annotations

from .base import CAUGHT, CheckResult, Field, Registrar, RegisterResult, json_or_text

PROD = "https://api.name.com/v4"
TEST = "https://api.dev.name.com/v4"


class NameComRegistrar(Registrar):
    key = "namecom"
    label = "Name.com"
    protocol = "REST · v4"
    rate_note = "20/second, 3000/hour"
    fields = [
        Field("username", "Username"),
        Field("api_token", "API token", secret=True),
        Field("test", "Use test environment", kind="bool", required=False, default=False),
    ]

    @property
    def base(self):
        return TEST if self.config["test"] else PROD

    @property
    def auth(self):
        return (self.config["username"], self.config["api_token"])

    async def _check(self, domain):
        r = await self.client.post(f"{self.base}/domains:checkAvailability",
                                   json={"domainNames": [domain]}, auth=self.auth)
        d = json_or_text(r)
        if r.status_code != 200:
            return CheckResult(None, message=d.get("message", f"HTTP {r.status_code}"))
        res = (d.get("results") or [{}])[0]
        return CheckResult(bool(res.get("purchasable")), res.get("purchasePrice"), premium=bool(res.get("premium")))

    async def _register(self, domain, years, coupon=""):
        body = {"domain": {"domainName": domain}, "years": years}
        r = await self.client.post(f"{self.base}/domains", json=body, auth=self.auth)
        d = json_or_text(r)
        if r.status_code == 200:
            return RegisterResult(CAUGHT, "registered", "", 200, d.get("totalPaid"))
        return self.fail(d.get("message", "") + " " + d.get("details", ""), "", r.status_code)
