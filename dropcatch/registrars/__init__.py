"""Registrar adapters. Order here is the default order in the dashboard."""

from .alibaba import AlibabaRegistrar
from .base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT, CheckResult, Registrar, RegisterResult
from .dryrun import DryRunRegistrar
from .dynadot import DynadotRegistrar
from .enom import EnomRegistrar
from .epp import EppRegistrar
from .gandi import GandiRegistrar
from .godaddy import GoDaddyRegistrar
from .joker import JokerRegistrar
from .namecheap import NamecheapRegistrar
from .namecom import NameComRegistrar
from .namesilo import NameSiloRegistrar
from .openprovider import OpenProviderRegistrar
from .porkbun import PorkbunRegistrar
from .route53 import Route53Registrar
from .spaceship import SpaceshipRegistrar

REGISTRARS: dict[str, type[Registrar]] = {
    cls.key: cls
    for cls in (
        DynadotRegistrar, SpaceshipRegistrar, GoDaddyRegistrar, NamecheapRegistrar, NameSiloRegistrar,
        NameComRegistrar, EnomRegistrar, GandiRegistrar, OpenProviderRegistrar, JokerRegistrar,
        EppRegistrar, AlibabaRegistrar, Route53Registrar, PorkbunRegistrar, DryRunRegistrar,
    )
}

__all__ = ["REGISTRARS", "Registrar", "RegisterResult", "CheckResult",
           "CAUGHT", "TAKEN", "RATE_LIMITED", "ERROR", "TIMEOUT"]
