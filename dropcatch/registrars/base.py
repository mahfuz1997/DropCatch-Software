"""Registrar adapter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx


@dataclass
class RegisterResult:
    ok: bool
    message: str
    price: float | None = None


class Registrar(ABC):
    name: str = "base"

    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(timeout=15.0)

    async def aclose(self) -> None:
        await self.client.aclose()

    @abstractmethod
    async def check(self, domain: str) -> tuple[bool, float | None]:
        """Return (available, price_usd)."""

    @abstractmethod
    async def register(self, domain: str, years: int = 1) -> RegisterResult:
        """Attempt to register. Must never raise for ordinary API failures."""
