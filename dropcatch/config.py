"""Configuration loading (TOML). Secrets may be given as "env:VAR_NAME"."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CatchSettings:
    lead_minutes: int = 10          # start polling this long before the estimated drop
    window_minutes: int = 180       # keep trying this long after the estimated drop
    poll_interval: float = 1.5      # seconds between availability checks per domain
    refresh_hours: float = 6.0      # how often to re-read RDAP for every watched domain
    strategy: str = "sequential"    # "sequential" or "parallel" (parallel may double-buy)
    blind_register: bool = False    # skip availability checks and just fire create requests


@dataclass
class Config:
    database: str = "dropcatch.db"
    catch: CatchSettings = field(default_factory=CatchSettings)
    registrars: dict[str, dict] = field(default_factory=lambda: {"dryrun": {}})


def _resolve(value):
    if isinstance(value, str) and value.startswith("env:"):
        var = value[4:]
        if var not in os.environ:
            raise KeyError(f"environment variable {var} is not set")
        return os.environ[var]
    if isinstance(value, dict):
        return {k: _resolve(v) for k, v in value.items()}
    return value


def load(path: str | Path | None) -> Config:
    if not path or not Path(path).exists():
        return Config()
    raw = tomllib.loads(Path(path).read_text())
    cfg = Config()
    cfg.database = raw.get("database", cfg.database)
    cfg.catch = CatchSettings(**raw.get("catch", {}))
    regs = raw.get("registrars")
    if regs:
        cfg.registrars = {
            name: _resolve(opts) for name, opts in regs.items() if opts.pop("enabled", True)
        }
    return cfg
