"""Registrar adapters. Order here is the default order in the dashboard."""

from .above import AboveRegistrar
from .alibaba import AlibabaRegistrar
from .centralnic import CentralNicRegistrar
from .cloudflare import CloudflareRegistrar
from .connectreseller import ConnectResellerRegistrar
from .base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT, CheckResult, Registrar, RegisterResult
from .dryrun import DryRunRegistrar
from .dynadot import DynadotRegistrar
from .enom import EnomRegistrar
from .epp import EppRegistrar
from .gandi import GandiRegistrar
from .gname import GnameRegistrar
from .godaddy import GoDaddyRegistrar
from .internetbs import InternetBsRegistrar
from .inwx import InwxRegistrar
from .joker import JokerRegistrar
from .namebright import NameBrightRegistrar
from .namecheap import NamecheapRegistrar
from .namecom import NameComRegistrar
from .namesilo import NameSiloRegistrar
from .netim import NetimRegistrar
from .openprovider import OpenProviderRegistrar
from .opensrs import OpenSrsRegistrar
from .porkbun import PorkbunRegistrar
from .realtimeregister import RealtimeRegisterRegistrar
from .route53 import Route53Registrar
from .spaceship import SpaceshipRegistrar
from .vercel import VercelRegistrar

REGISTRARS: dict[str, type[Registrar]] = {
    cls.key: cls
    for cls in (
        DynadotRegistrar, SpaceshipRegistrar, GoDaddyRegistrar, NamecheapRegistrar, NameSiloRegistrar,
        NameComRegistrar, GnameRegistrar, EnomRegistrar, GandiRegistrar, OpenProviderRegistrar,
        ConnectResellerRegistrar, JokerRegistrar, EppRegistrar, AboveRegistrar, AlibabaRegistrar,
        Route53Registrar, PorkbunRegistrar, NameBrightRegistrar, CloudflareRegistrar, OpenSrsRegistrar,
        CentralNicRegistrar, RealtimeRegisterRegistrar, InwxRegistrar, NetimRegistrar, VercelRegistrar,
        InternetBsRegistrar, DryRunRegistrar,
    )
}

__all__ = ["REGISTRARS", "Registrar", "RegisterResult", "CheckResult",
           "CAUGHT", "TAKEN", "RATE_LIMITED", "ERROR", "TIMEOUT"]
