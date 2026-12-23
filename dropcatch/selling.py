"""Help with selling: "for sale" pages for your names, and filling in the upload file of a marketplace.

Marketplaces change the columns of their bulk-upload files, so no format is built in: you give the template you
downloaded from them, and its own columns are filled in.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import zipfile
from urllib.parse import quote
from xml.etree import ElementTree

from .db import DB

EMAIL = re.compile(r"[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+")
MAX_TEMPLATE = 10_000_000

# Where a name can point to show a "for sale" page. Both want the name listed with them first.
NAMESERVERS = {
    "afternic": {"label": "Afternic", "hosts": ["ns1.afternic.com", "ns2.afternic.com"], "page": "https://www.afternic.com/sales-landers"},
    "sedo": {"label": "Sedo", "hosts": ["ns1.sedoparking.com", "ns2.sedoparking.com"], "page": "https://sedo.com/uk/parking-domains/"},
}

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="{title}"><style>
:root{{color-scheme:light dark;--bg:#fff;--ink:#14121f;--soft:#5d5970;--line:#e5e3ee}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0e0c16;--ink:#f5f3ff;--soft:#a9a5bd;--line:#2a2638}}}}
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-content:center;gap:1.25rem;padding:2rem;text-align:center;background:var(--bg);color:var(--ink);font:1.0625rem/1.5 system-ui,sans-serif}}
h1{{margin:0;font-size:clamp(2rem,8vw,5rem);line-height:1.1;letter-spacing:-.04em;overflow-wrap:anywhere}}p{{margin:0;color:var(--soft)}}
.price{{font-size:1.75rem;font-weight:650;color:var(--ink)}}a{{justify-self:center;padding:.85rem 1.75rem;border-radius:999px;background:var(--ink);color:var(--bg);font-weight:600;text-decoration:none}}
</style></head><body><p>This domain name is for sale</p><h1 id="name">{name}</h1><p class="price" id="price">{price}</p>
<a id="mail" href="{mail}">{button}</a>{script}</body></html>
"""
# One page for all names: it reads which address it was opened under, and asks for that name's price alone.
SCRIPT = """<script>
const host=(new URLSearchParams(location.search).get("name")||location.hostname).toLowerCase().replace(/^www\\./,"");
const el=id=>document.getElementById(id),email=%s;
document.title=host+" is for sale";el("name").textContent=host;
const mail=()=>{el("mail").href="mailto:"+email+"?subject="+encodeURIComponent("Offer for "+host)};mail();
if(/^[a-z0-9.-]+$/.test(host))fetch("names/"+host+".json").then(r=>r.ok?r.json():null).then(d=>{if(d&&d.price){el("price").textContent=d.price;el("mail").textContent="Buy this name"}}).catch(()=>{});
</script>"""


def money(v) -> str:
    return f"${v:,.2f}".removesuffix(".00") if v else ""


def mailto(email: str, name: str) -> str:
    return f"mailto:{quote(email, safe='@+._-')}?subject={quote('Offer for ' + name)}"


def page(name: str, asking: float | None, email: str) -> str:
    e = html.escape
    return PAGE.format(title=e(f"{name} is for sale"), name=e(name), price=e(money(asking) or "Make an offer"),
                       mail=e(mailto(email, name)), button="Buy this name" if asking else "Make an offer", script="")


def check_email(email: str) -> str:
    email = str(email or "").strip()
    if not EMAIL.fullmatch(email):
        raise ValueError("enter the email address buyers should write to")
    return email


README = """Two ways to use these pages. You need one of them.

all-names/     One site for every name. Upload this folder to any web host (static hosting is enough) and point your
               names at it. The page shows the name it was opened under, with your asking price.

one-by-one/    A ready page for each name, for hosts that keep a folder per domain.

Made by DropCatch from your Portfolio. Make them again after you change a price.
"""


def site(db: DB, email: str) -> tuple[bytes, int]:
    email = check_email(email)
    rows = db.q("SELECT domain, asking FROM portfolio WHERE status='owned' ORDER BY domain")
    if not rows:
        raise ValueError("your portfolio has no names to sell")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", README)
        z.writestr("all-names/index.html", PAGE.format(
            title="This domain name is for sale", name="This name", price="Make an offer", mail="#", button="Make an offer",
            script=SCRIPT % json.dumps(email).replace("<", "\\u003c")))
        for r in rows:
            z.writestr(f"all-names/names/{r['domain']}.json", json.dumps({"price": money(r["asking"])}))
            z.writestr(f"one-by-one/{r['domain']}/index.html", page(r["domain"], r["asking"], email))
    return buf.getvalue(), len(rows)


# -------------------------------------------------------------------- a marketplace's own template
def _norm(h) -> str:
    return re.sub(r"[^a-z]", "", str(h or "").lower())


def _column(h) -> str | None:
    """What a column of a marketplace's file wants, from its heading. None: not ours to fill in."""
    n = _norm(h)
    if n in ("domain", "domains", "domainname", "domainnames", "name"):
        return "domain"
    if not n or n.startswith(("show", "hide", "lease", "max", "allow", "enable")) or "period" in n or "lander" in n:
        return None
    if n == "currency" or n.endswith("currency"):
        return "currency"
    if n in ("forsale", "issale", "listforsale"):
        return "for_sale"
    if "floor" in n:
        return "floor"
    if n.startswith("min") or "minimum" in n:
        return "floor"
    if "buynow" in n or n in ("bin", "price", "binprice", "askingprice", "fixedprice", "saleprice", "listprice", "priceusd"):
        return "asking"
    return None


def _xlsx(raw: bytes) -> list[list[list[str]]]:
    """Every sheet of an Excel file as rows of text."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(i.file_size for i in z.infolist()) > 20 * MAX_TEMPLATE:
            raise ValueError("this file is too large to be a template")
        text = lambda el: "".join(t.text or "" for t in el.iter(ns + "t"))  # noqa: E731
        shared = [text(si) for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml"))] \
            if "xl/sharedStrings.xml" in z.namelist() else []
        sheets = []
        for name in sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)):
            rows = []
            for row in ElementTree.fromstring(z.read(name)).iter(ns + "row"):
                cells: dict[int, str] = {}
                for i, c in enumerate(row.iter(ns + "c")):
                    col = 0
                    for ch in re.match(r"[A-Z]*", c.get("r") or "").group():
                        col = col * 26 + ord(ch) - 64
                    v = c.find(ns + "v")
                    val = text(c) if c.get("t") == "inlineStr" else (v.text or "" if v is not None else "")
                    if c.get("t") == "s" and val.isdigit() and int(val) < len(shared):
                        val = shared[int(val)]
                    cells[(col or i + 1) - 1] = val.strip()
                if cells and max(cells) < 200:
                    rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
            sheets.append(rows)
    return sheets


def _csv(raw: bytes) -> tuple[list[list[list[str]]], str]:
    text = raw.decode("utf-8-sig", "replace")
    line = next((x for x in text.splitlines() if x.strip()), "")
    sep = max(",;\t", key=line.count)
    return [[r for r in csv.reader(io.StringIO(text), delimiter=sep)]], sep


def fill(db: DB, raw: bytes, ids: list[int] | None = None) -> dict:
    """Your names with an asking price, in the columns of a marketplace's template."""
    if len(raw) > MAX_TEMPLATE:
        raise ValueError("this file is too large to be a template")
    try:
        sheets, sep = (_xlsx(raw), ",") if raw[:2] == b"PK" else _csv(raw)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise ValueError("this file could not be read: use the template as you downloaded it, in Excel or CSV form") from e
    head = next((r for rows in sheets for r in rows[:30]
                 if "domain" in (kinds := [_column(h) for h in r]) and ("asking" in kinds or "floor" in kinds)), None)
    if not head:
        raise ValueError("no row with a domain column and a price column was found in this file")
    kinds = [_column(h) for h in head]
    if kinds.count("domain") > 1:  # keep the first
        first = kinds.index("domain")
        kinds = [k if k != "domain" or i == first else None for i, k in enumerate(kinds)]
    rows = db.q("SELECT id, domain, asking, floor FROM portfolio WHERE status='owned' AND asking > 0 ORDER BY domain")
    if ids:
        rows = [r for r in rows if r["id"] in set(ids)]
    if not rows:
        raise ValueError("give your names an asking price first")
    num = lambda v: "" if not v else f"{v:.2f}".removesuffix(".00")  # noqa: E731
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=sep, lineterminator="\r\n")
    w.writerow(head)
    for r in rows:
        val = {"domain": r["domain"], "asking": num(r["asking"]), "floor": num(r["floor"]), "currency": "USD", "for_sale": "Yes"}
        w.writerow([val.get(k, "") if k else "" for k in kinds])
    return {"csv": buf.getvalue(), "names": len(rows), "filled": [h for h, k in zip(head, kinds) if k],
            "blank": [h for h, k in zip(head, kinds) if h.strip() and not k]}
