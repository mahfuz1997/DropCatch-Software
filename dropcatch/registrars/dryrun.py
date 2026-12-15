"""Simulated registrar for testing schedules without spending money."""

from __future__ import annotations

import random

from .base import Registrar, RegisterResult


class DryRunRegistrar(Registrar):
    name = "dryrun"

    def __init__(self, win_rate: float = 1.0, price: float = 9.99, **_):
        super().__init__()
        self.win_rate = win_rate
        self.price = price

    async def check(self, domain: str):
        return True, self.price

    async def register(self, domain: str, years: int = 1) -> RegisterResult:
        if random.random() < self.win_rate:
            return RegisterResult(True, f"[dry-run] would have registered {domain}", self.price)
        return RegisterResult(False, "[dry-run] simulated loss")
