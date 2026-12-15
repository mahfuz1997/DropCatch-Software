"""Simulated registrar: try every screen without spending money."""

from __future__ import annotations

import asyncio
import random

from .base import CAUGHT, RATE_LIMITED, TAKEN, CheckResult, Field, Registrar, RegisterResult


class DryRunRegistrar(Registrar):
    key = "dryrun"
    label = "Dry run (simulated)"
    protocol = "local simulation"
    rate_note = "no limit"
    fields = [
        Field("win_rate", "Chance a request catches (0-1)", kind="number", required=False, default=0.02),
        Field("price", "Simulated price (USD)", kind="number", required=False, default=9.99),
    ]

    async def _check(self, domain):
        return CheckResult(True, float(self.config["price"]))

    async def _register(self, domain, years, coupon=""):
        await asyncio.sleep(random.uniform(0.05, 0.25))
        roll = random.random()
        if roll < float(self.config["win_rate"]):
            return RegisterResult(CAUGHT, f"[dry-run] registered {domain}", "", 200, float(self.config["price"]))
        if roll > 0.95:
            return RegisterResult(RATE_LIMITED, "[dry-run] rate limited", "RATE_LIMIT", 429)
        return RegisterResult(TAKEN, "[dry-run] not available", "not_available", 200)
