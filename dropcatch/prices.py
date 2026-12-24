"""Price alerts: watch what a name costs and get mailed when the number moves.

Sources
- registrar:<key>      registration price from any registrar account you set up
                       (GoDaddy, Spaceship, Dynadot, Porkbun, Name.com, ...)
- sedo                 Sedo asking price (Sedo partner API: DomainStatus)
- godaddy_auctions     current bid on GoDaddy Auctions (GoDaddy Auctions API)

The Sedo and GoDaddy Auctions adapters follow those APIs' published shapes but
have not been run against live accounts; check them with "Check now" first.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import timedelta

import httpx

from .db import DB, now_iso
from .engine import RegistrarPool, utcnow
from .notify import Notifier
from .registrars import REGISTRARS

log = logging.getLogger("dropcatch.prices")
MIN_EVERY_MIN = 5
SEDO_CURRENCY = {"0": "EUR", "1": "USD", "2": "GBP"}


@dataclass
class Quote:
    price: float | None      # None = not listed / not for sale
    currency: str = "USD"
    note: str = ""


class PriceError(Exception):
    pass


def _num(s) -> float | None:
    if s is None:
        return None
    m = re.search(r"[\d.,]+", str(s))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


async def sedo_quote(client: httpx.AsyncClient, cfg: dict, domain: str) -> Quote:
    if not (cfg.get("partner_id") and cfg.get("sign_key")):
        raise PriceError("Sedo partner ID and sign key are not set (Settings)")
    r = await client.get("https://api.sedo.com/api/v1/DomainStatus", params={
        "partnerid": cfg["partner_id"], "signkey": cfg["sign_key"], "domainlist": domain,
        "output_method": "xml"})
    if r.status_code != 200:
        raise PriceError(f"Sedo HTTP {r.status_code}")
    root = ET.fromstring(r.text)
    fault = root.find(".//faultstring")
    if fault is not None:
        raise PriceError(f"Sedo: {fault.text}")
    item = root.find(".//item")
    if item is None:
        return Quote(None, note="not on Sedo")
    get = lambda tag: (item.findtext(tag) or "").strip()  # noqa: E731
    if get("forsale") not in ("1", "true"):
        return Quote(None, note="not for sale on Sedo")
    price = _num(get("price"))
    return Quote(price if price else None, SEDO_CURRENCY.get(get("currency"), "USD"),
                 "make offer" if not price else "")


async def godaddy_auction_quote(client: httpx.AsyncClient, cfg: dict, domain: str) -> Quote:
    if not cfg.get("api_key"):
        raise PriceError("GoDaddy Auctions API key is not set (Settings)")
    body = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
        '<GetAuctionDetails xmlns="GdAuctionsBiddingWSAPI_v2">'
        f'<sKey>{html.escape(cfg["api_key"])}</sKey><sDomainName>{html.escape(domain)}</sDomainName>'
        '</GetAuctionDetails></soap:Body></soap:Envelope>')
    r = await client.post("https://auctions.godaddy.com/gdAuctionsWSAPI/gdAuctionsBiddingWS_v2.asmx",
                          content=body, headers={"Content-Type": "text/xml; charset=utf-8",
                                                 "SOAPAction": "GdAuctionsBiddingWSAPI_v2/GetAuctionDetails"})
    if r.status_code != 200:
        raise PriceError(f"GoDaddy Auctions HTTP {r.status_code}")
    inner = html.unescape(r.text)
    if re.search(r'IsValid="False"', inner, re.I):
        msg = re.search(r'Message="([^"]*)"', inner)
        msg = msg.group(1) if msg else ""
        if re.search(r"key|secret|auth|denied|permission|not allowed", msg, re.I):
            raise PriceError(f"GoDaddy Auctions: {msg}")
        return Quote(None, note=msg or "no active auction")
    m = re.search(r'(?:Price|CurrentBidPrice|BidPrice)="([^"]+)"', inner)
    return Quote(_num(m.group(1)) if m else None, "USD", "" if m else "no price in answer")


class PriceService:
    def __init__(self, db: DB, pool: RegistrarPool, notifier: Notifier):
        self.db, self.pool, self.notifier = db, pool, notifier
        self.client = httpx.AsyncClient(timeout=20)

    def sources(self) -> list[dict]:
        out = [{"key": "sedo", "label": "Sedo (asking price)"},
               {"key": "godaddy_auctions", "label": "GoDaddy Auctions (current bid)"}]
        for a in self.db.accounts(enabled_only=True):
            if a["registrar"] in REGISTRARS:
                out.append({"key": f"registrar:{a['registrar']}",
                            "label": f"{REGISTRARS[a['registrar']].label} (registration price)"})
        return out

    async def quote(self, domain: str, source: str) -> Quote:
        if source == "sedo":
            return await sedo_quote(self.client, self.db.setting("sedo"), domain)
        if source == "godaddy_auctions":
            return await godaddy_auction_quote(self.client, self.db.setting("godaddy_auctions"), domain)
        if source.startswith("registrar:"):
            chk = await self.pool.get(source.split(":", 1)[1]).check(domain)
            if chk.available is None and chk.price is None:
                raise PriceError(chk.message or "check failed")
            if not chk.available:
                return Quote(None, chk.currency, "registered (no registration price)")
            return Quote(chk.price, chk.currency, "premium" if chk.premium else "")
        raise PriceError(f"unknown source {source}")

    def add(self, domains: list[str], source: str, every_min: int, threshold_pct: float, direction: str) -> int:
        names = [d for x in domains if "." in (d := x.strip().lower())]
        return self.db.many("INSERT INTO price_watches(domain, source, every_min, threshold_pct, direction, next_check) "
                            "VALUES (?,?,?,?,?,?) ON CONFLICT(domain, source) DO UPDATE SET every_min=excluded.every_min, "
                            "threshold_pct=excluded.threshold_pct, direction=excluded.direction",
                            [(d, source, max(MIN_EVERY_MIN, int(every_min)), float(threshold_pct), direction, now_iso()) for d in names], safe=True)

    async def check(self, pid: int) -> None:
        w = self.db.one("SELECT * FROM price_watches WHERE id=?", (pid,))
        if not w:
            return
        nxt = (utcnow() + timedelta(minutes=max(MIN_EVERY_MIN, w["every_min"]))).isoformat()
        try:
            q = await self.quote(w["domain"], w["source"])
        except Exception as e:  # noqa: BLE001
            with self.db.quick():
                self.db.update("price_watches", pid, status="error", error=str(e)[:300],
                               last_checked=now_iso(), next_check=nxt)
            return

        old = w["price"]
        new = q.price
        fields = dict(last_checked=now_iso(), next_check=nxt, error=q.note, currency=q.currency)
        with self.db.quick():
            if new is None:
                self.db.update("price_watches", pid, status="unlisted", **fields)
                return
            self.db.x("INSERT INTO price_history(watch_id, at, price) VALUES (?,?,?)", (pid, now_iso(), new))
            if old is None or old == new:
                self.db.update("price_watches", pid, status="stable", price=new,
                               prev_price=old if old is not None else w["prev_price"], **fields)
                return

        change = (new - old) / old * 100 if old else 0.0
        dir_ok = {"both": True, "up": change > 0, "down": change < 0}.get(w["direction"], True)
        is_alert = dir_ok and abs(change) >= w["threshold_pct"]
        status = "alert" if is_alert else ("rising" if change > 0 else "falling")
        self.db.update("price_watches", pid, status=status, price=new, prev_price=old, **fields)
        if is_alert:
            self.db.x("INSERT INTO alerts(watch_id, at, domain, source, price, prev_price, change_pct) "
                      "VALUES (?,?,?,?,?,?,?)", (pid, now_iso(), w["domain"], w["source"], new, old, change))
        await self.notifier.send(
            "price_change", f"{'ALERT: ' if is_alert else ''}{w['domain']} {change:+.1f}%",
            f"{w['domain']} on {w['source']}\nprevious: {old:,.2f} {q.currency}\nnow:      {new:,.2f} {q.currency}\n"
            f"change:   {change:+.1f}%")

    async def loop(self) -> None:
        while True:
            try:
                if self.db.setting("price_enabled"):
                    due = self.db.q("SELECT id FROM price_watches WHERE next_check IS NULL OR next_check <= ? "
                                    "ORDER BY next_check LIMIT 10", (now_iso(),))
                    await asyncio.gather(*(self.check(r["id"]) for r in due))
            except Exception:  # noqa: BLE001
                log.exception("price loop failed")
            await asyncio.sleep(10)

    async def aclose(self) -> None:
        await self.client.aclose()
