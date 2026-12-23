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


# The list of all your names, with a search box: for one site of your own. Everything it needs is inside the page.
CATALOGUE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="{about}"><style>
:root{{color-scheme:light dark;--bg:#fbfaf8;--card:#fff;--ink:#17151f;--soft:#625e70;--line:#e6e3dd;--go:#17151f;--on:#fff}}
@media(prefers-color-scheme:dark){{:root{{--bg:#111016;--card:#1a1921;--ink:#f4f2f8;--soft:#a7a3b5;--line:#2c2a36;--go:#f4f2f8;--on:#17151f}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:1rem/1.5 system-ui,sans-serif}}
main{{max-width:64rem;margin:0 auto;padding:clamp(1.5rem,5vw,4rem) 1.25rem}}
h1{{margin:0;font-size:clamp(1.9rem,5vw,3.25rem);line-height:1.1;letter-spacing:-.035em;text-wrap:balance}}header p{{margin:.75rem 0 0;color:var(--soft);max-width:60ch}}
.tools{{display:flex;flex-wrap:wrap;gap:.75rem;margin:2rem 0 1rem}}input,select{{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:.75rem;padding:.7rem .9rem}}
input{{flex:1 1 16rem;min-width:0}}#count{{color:var(--soft);margin:0 0 .5rem}}ul{{list-style:none;margin:0;padding:0;border-top:1px solid var(--line)}}
li{{display:grid;grid-template-columns:minmax(0,1fr) auto auto;align-items:center;gap:1rem;padding:.85rem 0;border-bottom:1px solid var(--line)}}
.n{{font-size:1.15rem;font-weight:600;letter-spacing:-.01em;overflow-wrap:anywhere}}.p{{font-variant-numeric:tabular-nums;color:var(--soft)}}
a{{background:var(--go);color:var(--on);text-decoration:none;font-weight:600;border-radius:999px;padding:.5rem 1rem;white-space:nowrap}}
@media(max-width:34rem){{li{{grid-template-columns:minmax(0,1fr) auto}}.p{{grid-row:2}}a{{grid-row:1/3;grid-column:2}}}}
</style></head><body><main><header><h1>{title}</h1><p>{about}</p></header>
<div class="tools"><input id="q" type="search" placeholder="Search" aria-label="Search names"><select id="s" aria-label="Order"><option value="n">Name</option><option value="l">Shortest first</option><option value="a">Lowest price</option><option value="d">Highest price</option></select></div>
<p id="count" aria-live="polite"></p><ul id="list">{rows}</ul></main><script>
const list=document.getElementById("list"),all=[...list.children],q=document.getElementById("q"),s=document.getElementById("s"),c=document.getElementById("count");
const num=e=>+e.dataset.p||0,len=e=>e.dataset.n.split(".")[0].length,by={{n:(a,b)=>a.dataset.n<b.dataset.n?-1:1,l:(a,b)=>len(a)-len(b),a:(a,b)=>(num(a)||1e12)-(num(b)||1e12),d:(a,b)=>num(b)-num(a)}};
function show(){{const t=q.value.trim().toLowerCase(),got=all.filter(e=>e.dataset.n.includes(t)).sort(by[s.value]);list.replaceChildren(...got);c.textContent=got.length+(got.length===1?" name":" names")}}
q.oninput=s.onchange=show;show();
</script></body></html>
"""


def catalogue(rows: list[dict], email: str, title: str = "", about: str = "") -> str:
    e = html.escape
    items = "".join(f'<li data-n="{e(r["domain"])}" data-p="{r["asking"] or ""}"><span class="n">{e(r["domain"])}</span><span class="p">{e(money(r["asking"]) or "Make an offer")}</span>'
                    f'<a href="{e(mailto(email, r["domain"]))}">{"Buy" if r["asking"] else "Offer"}</a></li>' for r in rows)
    return CATALOGUE.format(title=e(title or "Domain names for sale"), about=e(about or "Choose a name and write to us. Payment goes through an escrow service, so your money is safe until the name is yours."), rows=items)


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


README = """Three kinds of pages. Use the ones you want.

catalogue/     One page that lists all your names with their prices and a search box. Good for a site of your own.

all-names/     One site for every name. Upload this folder to any web host (static hosting is enough) and point your
               names at it. The page shows the name it was opened under, with your asking price.

one-by-one/    A ready page for each name, for hosts that keep a folder per domain.

Putting a folder online for free: Cloudflare Pages, Netlify and GitHub Pages all take a folder of files as it is. In
Cloudflare Pages choose "Upload assets", in Netlify "Deploy manually", and drop the folder in. Then add your own domain
name in their settings; they show which DNS record to set.

Made by DropCatch from your Portfolio. Make them again after you change a price.
"""


def site(db: DB, email: str, title: str = "", about: str = "", priced: bool = False) -> tuple[bytes, int]:
    email = check_email(email)
    rows = db.q("SELECT domain, asking FROM portfolio WHERE status='owned'" + (" AND asking > 0" if priced else "") + " ORDER BY domain")
    if not rows:
        raise ValueError("your portfolio has no names to sell")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", README)
        z.writestr("catalogue/index.html", catalogue(rows, email, str(title)[:120].strip(), str(about)[:400].strip()))
        z.writestr("all-names/index.html", PAGE.format(
            title="This domain name is for sale", name="This name", price="Make an offer", mail="#", button="Make an offer",
            script=SCRIPT % json.dumps(email).replace("<", "\\u003c")))
        for r in rows:
            z.writestr(f"all-names/names/{r['domain']}.json", json.dumps({"price": money(r["asking"])}))
            z.writestr(f"one-by-one/{r['domain']}/index.html", page(r["domain"], r["asking"], email))
    return buf.getvalue(), len(rows)


# -------------------------------------------------------------------- prices for many names at once
RULES = {"suggested": "Suggested price", "low": "Quick sale: the low end", "high": "Patient: the high end", "times": "What you paid, times a number"}


def price_plan(rows: list[dict], rule: str = "suggested", factor: float = 1.0, floor_pct: float = 60, only_empty: bool = True) -> dict:
    """What each name would get. rows: Portfolio rows with "suggest" (advice.py). Nothing is saved here."""
    if rule not in RULES:
        raise ValueError("unknown rule")
    if not 0 < factor <= 1000:
        raise ValueError("the multiplier must be more than 0")
    if not 0 <= floor_pct <= 100:
        raise ValueError("the lowest price is 0 to 100% of the asking price")
    from .advice import nice
    out, skipped = [], {"priced": 0, "unknown": 0}
    for r in rows:
        if r["status"] != "owned":
            continue
        if only_empty and r["asking"]:
            skipped["priced"] += 1
            continue
        s = r.get("suggest")
        base = (r.get("paid") or None) if rule == "times" else s and s[{"suggested": "price"}.get(rule, rule)]
        if not base:
            skipped["unknown"] += 1
            continue
        ask, why = nice(base * factor), []
        least = (r.get("paid") or 0) * 1.2
        if ask < least:
            ask, why = nice(least * 1.05), ["raised above what you paid"]
        if rule != "times" and s:
            why.insert(0, f"sells for about ${s['low']:,} to ${s['high']:,}" + (", few sales to go on" if s.get("strength") == 1 else ""))
        floor = max(nice(ask * floor_pct / 100), round(r.get("paid") or 0)) if floor_pct else None
        out.append({"id": r["id"], "domain": r["domain"], "score": r["score"], "old": r["asking"], "old_floor": r["floor"], "asking": ask,
                    "floor": min(floor, ask) if floor else None, "paid": r.get("paid"), "why": ". ".join(w[0].upper() + w[1:] for w in why), "weak": bool(s and s.get("strength") == 1)})
    return {"rows": out, "skipped": skipped, "rules": RULES}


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
