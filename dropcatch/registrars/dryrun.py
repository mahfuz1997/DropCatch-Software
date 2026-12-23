"""Simulated registrar: try every screen without spending money."""

from __future__ import annotations

import asyncio
import random
import time

from .base import CAUGHT, RATE_LIMITED, TAKEN, CheckResult, Field, Note, Registrar, RegisterResult


class DryRunRegistrar(Registrar):
    key = "dryrun"
    takes_proxy = False
    label = "Dry run (simulated)"
    protocol = "local simulation"
    rate_note = "no limit"
    fields = [
        Field("win_rate", "Chance a request catches (0-1)", kind="number", required=False, default=0.02),
        Field("price", "Simulated price (USD)", kind="number", required=False, default=9.99),
    ]

    async def _check(self, domain):
        return CheckResult(True, float(self.config["price"]))

    # Like a real registry, a name can be registered once; later requests (even ones already in
    # flight) are told it's taken. Forgotten after 10 minutes so you can run the same test again.
    registered: dict[str, float] = {}
    MEMORY_S = 600

    async def _register(self, domain, years, coupon=""):
        await asyncio.sleep(random.uniform(0.05, 0.25))
        now = time.monotonic()
        if now - DryRunRegistrar.registered.get(domain, -1e9) < self.MEMORY_S:
            return RegisterResult(TAKEN, "[dry-run] already registered", "not_available", 200)
        roll = random.random()
        if roll < float(self.config["win_rate"]):
            DryRunRegistrar.registered[domain] = now
            return RegisterResult(CAUGHT, f"[dry-run] registered {domain}", "", 200, float(self.config["price"]))
        if roll > 0.95:
            return RegisterResult(RATE_LIMITED, "[dry-run] rate limited", "RATE_LIMIT", 429)
        return RegisterResult(TAKEN, "[dry-run] not available", "not_available", 200)

    async def _ready(self):
        return [Note("ok", "Simulator: nothing is ever bought")]
