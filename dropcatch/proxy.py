"""One proxy of your own for the registrars that don't work over your normal connection, or that only accept a fixed
address. You set it up once and switch it on for each account.

Registrar requests stay encrypted from here to the registrar: the proxy passes them on and can't read the keys. If the
proxy fails, the request fails. It never goes out over the normal connection behind your back.
"""
from __future__ import annotations

import asyncio
from urllib.parse import quote, unquote, urlsplit

import httpx

from .db import DB

WHERE = "https://www.cloudflare.com/cdn-cgi/trace"  # answers with the address a request came from
FLAG = "use_proxy"


def clean(text: str) -> str:
    """The proxy as a URL. Also takes "host:port" and "host:port:user:password", as proxy sellers write it."""
    t = str(text or "").strip().rstrip("/")
    if not t:
        return ""
    if "://" not in t:
        p = t.split(":")
        t = f"http://{quote(p[2], safe='')}:{quote(':'.join(p[3:]), safe='')}@{p[0]}:{p[1]}" if len(p) >= 4 and p[1].isdigit() else f"http://{t}"
    try:
        u = urlsplit(t)
        host, port = u.hostname, u.port
    except ValueError:
        host = port = None
        u = urlsplit("")
    if host and u.scheme not in ("http", "https"):
        raise ValueError(f"{u.scheme} proxies don't work here: enter an HTTP or HTTPS proxy")
    if not host or not port:
        raise ValueError("enter the proxy as http://user:password@203.0.113.10:3128")
    login = ""
    if u.username:
        login = f"{quote(unquote(u.username), safe='')}:{quote(unquote(u.password or ''), safe='')}@"
    return f"{u.scheme}://{login}{f'[{host}]' if ':' in host else host}:{port}"


def place(url: str | None) -> str:
    """host:port, without the login: safe to show and to log."""
    if not url:
        return ""
    u = urlsplit(url)
    return f"{u.hostname}:{u.port}"


def saved(db: DB) -> str:
    return (db.setting("proxy") or {}).get("proxy_url") or ""


def route(db: DB, config: dict) -> str | None:
    """The proxy this account's requests take, or None for the normal connection."""
    if not config.get(FLAG):
        return None
    if not (url := saved(db)):
        raise ValueError("this account uses your proxy, but no proxy is set up. Enter it under Registrar accounts")
    return url


def why(e: Exception, label: str, url: str | None) -> str:
    """What went wrong on the way, in words."""
    if url:
        if isinstance(e, httpx.ProxyError):
            return "Your proxy refused the user name or password" if "407" in str(e) else f"Your proxy couldn't reach {label}: {e}"
        if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
            return f"Your proxy at {place(url)} doesn't answer"
        return f"{label} didn't answer in time through your proxy"
    if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
        return f"Couldn't connect to {label}"
    return f"{label} didn't answer in time"


async def address(url: str | None) -> str:
    """The address registrars see."""
    async with httpx.AsyncClient(timeout=10, proxy=url) as c:
        r = await c.get(WHERE)
    return next((x[3:].strip() for x in r.text.splitlines() if x.startswith("ip=")), "")


async def test(db: DB, url: str) -> dict:
    """Does it work, what address does it give you, and is it any use for each account? Nothing is asked with your keys."""
    from .registrars import REGISTRARS
    from .speed import HOSTS, measure
    try:
        ip = await address(url)
    except httpx.HTTPError as e:
        return {"ok": False, "message": why(e, "the internet", url), "ip": "", "rows": []}
    keys = [a["registrar"] for a in db.accounts(enabled_only=True) if a["registrar"] in HOSTS]

    async def one(k: str) -> dict:
        here, there = await asyncio.gather(*(measure(HOSTS[k], proxy=p, hangs_up=REGISTRARS[k].hangs_up) for p in (None, url)))
        return {"registrar": k, "label": REGISTRARS[k].label, "here": here["ms"], "proxy": there["ms"]}
    return {"ok": True, "message": "", "ip": ip, "rows": await asyncio.gather(*(one(k) for k in keys))}
