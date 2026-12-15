from .base import Registrar, RegisterResult
from .dryrun import DryRunRegistrar
from .godaddy import GoDaddyRegistrar
from .namecheap import NamecheapRegistrar
from .porkbun import PorkbunRegistrar

REGISTRARS: dict[str, type[Registrar]] = {
    "dryrun": DryRunRegistrar,
    "porkbun": PorkbunRegistrar,
    "namecheap": NamecheapRegistrar,
    "godaddy": GoDaddyRegistrar,
}

__all__ = ["REGISTRARS", "Registrar", "RegisterResult"]
