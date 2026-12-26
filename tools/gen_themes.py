"""Writes the app's themes from tools/themes.json: one stylesheet for each theme, and the list the picker shows.

    python tools/gen_themes.py            write frontend/public/themes/*.css and frontend/src/lib/themes.ts
    python tools/gen_themes.py --check    only say whether they are up to date

A theme's stylesheet and fonts are loaded only while that theme is chosen, so "Original" pays nothing for the others.
Rules the browser can match quickly: classes only, and never "any element inside the first list" (:nth-child() before an
unnamed element makes it check the whole page again for every row that scrolls into view). No attribute searches ([class*=...]), no :has(), no blur
behind panels (backdrop-filter) and no animation of their own: a table has thousands of cells.

A theme in themes.json:
  v      colour tokens, `tint` the colour of its thin lines    font, headFont, head, fit, size   letters and their scale
  rows   smaller letters in tables, where they are wider than Original's: the columns are as wide in every theme
  round  corners                                               back      the window's background
  busy   the background has a strong pattern: what is written straight on it gets a plain ground
  foot   how high the strip is that is painted along the bottom of the big tile: its buttons stand above it
  panel, pop, hero, heroPanel, buttons   the tiles             grid      where Today's tiles stand, twelve columns
  gap    the space between them, 16 if it says nothing         lines     Today's two lists: 0 a thin line between the names as in Original,
         1 every second name tinted, 2 a tile for each, 3 dotted lines, 4 no lines and less high
  A theme's look never depends on its place in the list: one can be added or taken out and all others stay as they are.
  form   first word: how the top of the window is laid out (T menu in the middle, L menu first and the logo in the middle,
         R menu at the right, B one bar with everything in it, S menu under a centred logo, C beside the logo, Z full-width
         strip, F folder tabs), then the shapes, see `forms`. It stays at the top, whole, in every window size: nothing may
         move there, or run out of the window, when the window is stretched
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
OUT, LIST = ROOT / "frontend/public/themes", ROOT / "frontend/src/lib/themes.ts"
FALLBACK = '"Geist Variable",system-ui,sans-serif'
MONO = {"IBM Plex Mono", "VT323", "Courier Prime", "Share Tech Mono", "Special Elite"}
PANEL = ".bg-panel:where(.shadow-panel):where(:not([role=group]))"  # tiles, panels and the menu; not the window's buttons
SIZES = {".text-lg": 1.125, ".text-xl": 1.25, ".text-2xl": 1.5, ".text-3xl": 1.875, ".text-4xl": 2.25, ".text-5xl": 3}


def box(grid, k):
    """How many columns and rows a tile of the arrangement has. It must be a rectangle."""
    ys = [y for y, r in enumerate(grid) if k in r]
    xs = [x for r in grid for x, c in enumerate(r) if c == k]
    w, h = max(xs) - min(xs) + 1, ys[-1] - ys[0] + 1
    assert len(xs) == w * h and all(c == k for y in range(ys[0], ys[-1] + 1) for c in grid[y][min(xs):max(xs) + 1]), (grid, k)
    return w, h


def light(colour):
    return sum(f * (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4)
               for f, x in zip((.2126, .7152, .0722), (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)), strict=True))


def apart(a, b):
    """The contrast of two colours: 1 for the same, 21 for black and white."""
    return (max(light(a), light(b)) + .05) / (min(light(a), light(b)) + .05)


def for_white(colour, least):
    """The colour, darkened until white letters on it can be read."""
    c = colour
    while apart("#ffffff", c) < least:
        c = "#" + "".join(f"{int(int(c[i:i + 2], 16) * .94):02x}" for i in (1, 3, 5))
    return c


def blend(a, b, part):
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - part) + int(b[i:i + 2], 16) * part):02x}" for i in (1, 3, 5))


def for_text(colour, ink, grounds, least=4.5):
    """The colour, moved towards the letters' own until words in it can be read on every one of these grounds."""
    return next((c for c in (blend(colour, ink, k / 20) for k in range(20)) if min(apart(c, g) for g in grounds) >= least), ink)


def loud(decl):
    """A theme's own declarations, so they win over the app's classes."""
    parts = re.split(r";(?![^(]*\))", decl.replace('";', '"\0'))  # a picture written into the sheet has semicolons too
    return ";".join(f"{p}!important" for p in (p.replace("\0", ";").strip("; ") for p in parts) if p)


def capped(round_, most):
    """The theme's corners for a big surface: no more than `most` pixels."""
    return re.sub(r"(\d+)px", lambda m: f"{min(int(m[1]), most)}px", round_)


def faces(name):
    found = sorted(OUT.glob(f"{name.lower().replace(' ', '-')}-[0-9]*.woff2"))
    assert found, name
    return "".join(f'@font-face{{font-family:"{name}";font-weight:{re.search(r"-([0-9]{3})-", f.name)[1]};font-display:swap;src:url({f.name}) format("woff2")}}' for f in found)


def skin(t):
    """Colours, letters, corners and surfaces: the same on every page and in every window size."""
    v, dark = dict(t["v"]), t["dark"]
    for k in ("ink-3", "ok", "warn", "bad", "info"):  # small and coloured words, on every surface and on their own faint tint
        v[k] = for_text(v[k], v["ink"], [v[w] for w in ("bg", "panel", "raised", "field", "sunk")] + [blend(v["raised"], v[k], .1)] * (k != "ink-3"))
    a, b, c = (for_white(v[k], 3.6) for k in ("accent", "g2", "g3"))
    tokens = {**v, "hover": f"rgb({t['tint']}/.07)", "line": f"rgb({t['tint']}/{.12 if dark else .14})", "line-strong": f"rgb({t['tint']}/.26)",
              "grad": f"linear-gradient(135deg,{a},{b} 60%,{c})", "accent-text": for_text(v["accent"], v["ink"], [v[w] for w in ("bg", "panel", "raised", "field")]),
              "accent-ink": "#ffffff" if apart("#ffffff", v["accent"]) >= 4.5 else "#0b0b0b", "bad-ink": "#ffffff" if apart("#ffffff", v["bad"]) >= 3 else "#0b0b0b",
              "names": "10.5rem" if t.get("rows") else "9.25rem"}  # the column of names in the score sheet
    # small dots: in a colour that stands out on the theme's grounds, and on the chosen tab, which has the colour of the letters
    if min(apart(v[k], g) for k in ("accent", "g2") for g in [v["bg"], v["panel"], *re.findall("#[0-9a-f]{6}", "" if t.get("busy") else t.get("back", ""))]) < 1.8:
        tokens["dot"] = "var(--accent-text)"
    if apart(v["g2"], v["ink"]) < 1.8:
        tokens["dot-on"] = "currentColor"
    s = "html:root{" + ";".join(f"--{k}:{x}" for k, x in tokens.items()) + ";font-synthesis-weight:none}"
    if "dot" in tokens:  # the line below the open page too
        s += ".t-sub .h-0\\.75{background:var(--dot)}"
    # warnings stand on the page itself, which may have a pattern; .io and .org lie two hours apart on a narrow bar
    s += ".t-note{background-color:color-mix(in srgb,var(--warn) 8%,var(--panel))}.t-clock [data-run='15']{translate:-78% 0}.t-clock [data-run='17']{translate:-22% 0}"
    if t.get("font"):
        s += f'body,.font-sans,[data-sonner-toast]{{font-family:"{t["font"]}",{FALLBACK}!important}}'
    head = "h1,h2,h3,.fit,.t-hero>:first-child .text-lg,.text-xl,.text-2xl,.text-3xl,.text-4xl,.text-5xl"
    if t.get("headFont"):
        s += f'{head}{{font-family:"{t["headFont"]}",{FALLBACK};{loud(t.get("head", ""))}}}'
    fit = t.get("fit", 1)
    if fit != 1:
        s += f".fit>*{{font-size:min(min(var(--max,5.5rem),100cqw/(var(--n)*.555))*{fit},100cqw/var(--w,1))!important}}"
        much = max(.6, min(1.15, fit))
        s += f".t-title{{font-size:{2.5 * much:.3f}rem!important}}" + "".join(f"h1{k},h2{k},h3{k}{{font-size:{n * much:.3f}rem!important}}" for k, n in SIZES.items())
    if t.get("size"):
        s += f"body{{font-size:{t['size']}}}"
    if "round" in t:
        r = t["round"]
        s += (f".rounded-full{{border-radius:{r}}}.rounded-xl,.rounded-2xl,.rounded-\\[0\\.875rem\\]{{border-radius:{capped(r, 14)}}}"
              f".rounded-\\[1\\.25rem\\],.rounded-\\[1\\.5rem\\],.rounded-\\[1\\.75rem\\],.rounded-\\[2\\.25rem\\]{{border-radius:{capped(r, 44) if 'big' not in t else t['big']}}}"
              f".rounded,.rounded-md,.rounded-lg,.rounded-\\[0\\.625rem\\],.rounded-\\[6px\\],.rounded-\\[5px\\]{{border-radius:{capped(r, 6)}}}.t-nav{{border-radius:{capped(r, 30)}}}.rounded-l-full{{border-radius:{capped(r, 22)}}}")
    if t.get("back"):
        s += f".glow{{{loud(t['back'])}}}.t-acts>:is(.bg-hover,.text-ink-2,.border),.page>p,.t-line{{background-color:var(--panel)}}.page>p,.t-line{{padding:8px 16px;border-radius:12px}}.page>p{{align-self:flex-start}}.t-sub a{{color:var(--ink-2)}}"
    if t.get("busy"):
        s += ".t-login{background:var(--panel);box-shadow:0 0 0 32px var(--panel)}.t-said,.t-sub>span{background-color:var(--panel)}.t-said{padding:8px 18px 10px;border-radius:" + capped(t.get("round", "14px"), 18) + "}.t-sub{gap:0}.t-sub>span:first-child{border-radius:12px 0 0 12px}.t-sub>span:last-child{border-radius:0 12px 12px 0}"
    if t.get("rows"):
        s += f".group\\/row,.t-label{{font-size:{t['rows']}em}}"
    if t.get("font") in MONO:
        s += ".t-label{letter-spacing:-.06em;font-size:.8rem}.group\\/row{letter-spacing:-.045em}.t-clock .text-2xs{letter-spacing:-.06em}[role=combobox]{letter-spacing:-.045em}"
    if t.get("font") in MONO | {"Sora"}:  # wide letters: a button at the end of a table's row keeps clear of the edge
        s += ".group\\/row button.px-3\\.5{padding-left:.5rem;padding-right:.5rem}"
    if t["panel"]:
        s += f"{PANEL}{{{loud(t['panel'])}}}"
        if " " in capped(t.get("round", ""), 44):  # uneven corners cut a scrolling table out by hand; even ones are free
            s += ".bg-panel.h-0{border-radius:22px!important}"
        if re.search("outline:|clip-path:", t["panel"]) or "border-top:" in t["panel"] + t["panel"].replace("bottom", "top") and re.search("[1-9]", t.get("round", "9")):
            # panels with a long table (all of them are h-0 and grow) would be stitched or cut out anew at every scroll step
            s += ".bg-panel.h-0{outline:0!important;clip-path:none!important;border:1px solid var(--line-strong)!important}"
    if t["pop"]:
        s += f".tile-pop{{{loud(t['pop'])}}}"
    if t.get("popAll"):
        s += f".tile-pop *{{color:{re.findall(r'(?<![-a-z])color:([^;]+)', t['pop'])[-1]}!important}}"
    s += f".t-hero{{{loud(t['heroPanel'])}}}.t-hero{{{loud(t['hero'])}}}.t-hero h1 .opacity-60{{opacity:.74}}"
    if t.get("buttons"):
        s += f".t-hero button.h-12{{{loud(t['buttons'])}}}"
    if t.get("foot"):
        s += f"html body .t-hero.t-hero{{padding-bottom:{26 + t['foot']}px}}"
    # the clock's digits move every second: with a layer of its own nothing around it is painted again. It is painted last,
    # or a tilted tile above it would need a layer too, and lose its smooth edge and sharp letters
    s += ".t-clock{will-change:transform;position:relative;z-index:1}"
    # the buttons at the top right stand on the window's own background, which may have a pattern: each has a plain ground
    s += (".t-tools>:is(button,a,.t-time):not(.t-wordy){background:var(--panel);color:var(--ink)}.t-tools>span>.t-wordy{background:var(--panel)}.t-tools>a{box-shadow:inset 0 0 0 2px var(--accent-text)}"
          ".t-tools>:is(button,a):not(.t-wordy):hover,.t-tools>span>.t-wordy:hover{background:var(--raised)}")
    if 1.05 / (light(v["g2"]) + .05) < 3:  # the small counts in the menu are white on this colour
        s += ".bg-\\(--g2\\).text-white{color:#0b0b0b}"
    # figures, grades and accounts that are off: Original dims them on black, on a colour that much would hide them
    s += ".num.opacity-65,.num>.opacity-70{opacity:.9}.opacity-55{opacity:.78}"
    # a tile whose names are shown keeps its ring, also where the corners are cut off
    s += ".t-fig.tile-on{outline:3px solid currentColor!important;outline-offset:-6px}.t-clock .digit{min-width:.52em;text-align:center}"
    return s + t["extra"]


def forms(t):
    """What the top of the window and Today's tiles look like. Only in a window with room for it."""
    nav, *o = t["form"].split()
    o, g = set(o), t["grid"].split("/")
    assert all(len(r) == 12 for r in g), t["id"]
    size = {k: box(g, k) for k in "hcpqrstfd"}
    u = 108 if o & {"fo", "arch"} else 90
    gap = 0 if "seam" in o else 22 if o & {"tilt", "stackp", "stag"} else t.get("gap", 16)
    H, C, N, L, W = ("html body " + k for k in (".t-hero", ".t-clock", ".t-figs>.t-fig", ".t-today .t-list", ".t-shell"))
    HD, NAV, LOGO, TOOLS = W + ">.t-head", W + ">.t-head .t-nav", W + ">.t-head .t-logo", W + ">.t-head>.t-tools"
    ALL = f"{H},{C},{N},{L}"
    areas = " ".join(f'"{" ".join(r)}"' for r in ["n" * 12, *g])
    # Today: the first row is for things that need you; without any it takes no room
    # a list across the whole bottom is as long as its names; all others show the names that fit
    rows = f"auto repeat({len(g) - 1},{u}px) minmax({u}px,auto)" if g[-1] in ("f" * 12, "d" * 12) else f"auto repeat({len(g)},{u}px)"
    s = (f"html body .t-today{{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));grid-template-areas:{areas};grid-template-rows:{rows};gap:{gap}px;align-content:start;padding-top:{max(0, 14 - gap)}px}}"
         f"html body .t-today>.tiles,html body .t-figs{{display:contents}}html body .t-todo{{grid-area:n;{'margin-bottom:14px' if gap == 0 else ''}}}")
    for sel, k in ((H, "h"), (C, "c"), (L + ":nth-child(1)", "f"), (L + ":nth-child(2)", "d"), *((f"{N}:nth-child({i})", k) for i, k in enumerate("pqrst", 1))):
        s += f"{sel}{{grid-area:{k};min-height:0;min-width:0}}"
    s += (f"{N}{{animation:tile-in .32s cubic-bezier(.16,1,.3,1) .06s backwards;padding:10px 20px;display:flex;flex-direction:column;justify-content:center}}{N}>*{{width:100%;flex-shrink:0}}"
          f"{L}{{display:flex;flex-flow:column wrap;align-content:flex-start;column-gap:99px;overflow:hidden;container-type:inline-size}}{L}>*{{flex:none;width:100%}}{H}{{padding:26px 30px}}{C}{{padding:22px 26px}}")
    s += f"{N} .t-label{{line-height:1.2;padding:0}}"
    low = ",".join(f"{N}:nth-child({i})" for i, k in enumerate("pqrst", 1) if size[k][1] == 1)
    if low:
        s += f"{low}{{padding-top:5px;padding-bottom:5px}}" + ",".join(x + " .t-num" for x in low.split(",")) + "{font-size:min(1.95rem,var(--most))!important}"
    if size["c"][1] <= 2:
        s += f"{C}{{flex-direction:row;align-items:center;gap:44px;padding:8px 34px}}{C}>*{{flex:1;min-width:0}}"
    # the top of the window. The desktop window's own buttons are 40px high and 20px from its edge: all of it is in line with them
    own = f"{NAV}{{background:transparent!important;border:0!important;box-shadow:none!important;outline:0!important;clip-path:none!important;padding:0"
    tight = ""  # up to 1279px the app keeps 24px from the window's edge instead of 40, and the logo has no word beside it
    if nav not in "ZB":
        tight += f"{LOGO}{{padding:4px 5px}}"
        s += f"{HD}[data-fit*='4'] .t-logo{{padding:4px 5px!important}}"
        s += f"{LOGO}{{background:var(--panel);padding:4px 16px 4px 5px;border-radius:14px}}"
    if nav == "L":
        s += f"{HD}{{grid-template-columns:auto minmax(0,1fr) auto}}{HD}>nav{{order:-1}}{HD}>div:first-child{{justify-content:center}}"
    if nav == "R":
        s += f"{HD}{{grid-template-columns:auto minmax(0,1fr) auto}}{HD}>nav{{align-items:flex-end}}"
    if nav == "B":
        r = capped(t.get("round", "30px"), 30)
        tight += f"{HD}{{margin:10px 14px}}"
        s += (f"{HD}{{height:60px;margin:10px 30px;padding:0 10px;background:var(--panel);border:1px solid var(--line-strong);border-radius:{r};{loud(t['panel'])}}}html.frameless body .t-shell>.t-head{{padding-right:144px}}"
              f"{own}}}{NAV}>a{{border-radius:{capped(r, 20)}}}")
    if nav == "S":
        s += (f"{HD}{{display:flex;flex-direction:column;height:auto;gap:8px;padding-top:18px;padding-bottom:10px;position:relative}}{TOOLS}{{position:absolute;right:40px;top:20px}}html.frameless body .t-shell>.t-head{{padding-right:40px}}html.frameless body .t-shell>.t-head>.t-tools{{right:176px}}"
              f"{LOGO} span{{font-size:1.6rem}}")
        tight += f"{TOOLS}{{right:24px}}html.frameless body .t-shell>.t-head>.t-tools{{right:160px}}"
    if nav == "C":
        s += f"{HD}{{grid-template-columns:auto auto minmax(0,1fr);gap:18px}}"
    if nav == "Z":
        s += (f"{HD}{{height:62px;background:var(--panel);box-shadow:0 2px 0 var(--line-strong);margin-bottom:12px}}{own}}}"
              f"{NAV}>a{{height:62px;padding:0 20px;border-radius:0}}{NAV}>a>span:first-child:not(:only-child){{border-radius:0!important}}html.frameless body .t-shell>.t-head{{height:80px}}html.frameless body .t-shell>.t-head .t-nav>a{{height:80px}}")
    if nav == "F":
        s += (f"{HD}{{height:80px;padding-top:3px;grid-template-columns:auto minmax(0,1fr) auto;border-bottom:3px solid var(--ink);margin-bottom:8px}}{HD}>nav{{align-self:end}}{own};gap:5px;border-radius:0}}"
              f"{NAV}>a{{height:46px;padding:0 20px;background:var(--panel);border-radius:14px 14px 0 0}}{NAV}>a>span:first-child:not(:only-child){{border-radius:14px 14px 0 0!important}}")
    # the big name
    top, mid, bot = H + ">:first-child", H + ">.my-auto", H + ">:last-child"
    if o & {"hc", "arch"}:
        s += f"{top}{{flex-direction:column;justify-content:center;gap:4px}}{mid}{{text-align:center}}{bot}{{justify-content:center}}"
    if "hr" in o:
        s += f"{top}{{flex-direction:row-reverse}}{mid}{{text-align:right}}{bot}{{justify-content:flex-end}}"
    if "hb" in o:
        s += f"{mid}{{margin:auto 0 0;padding:0 0 10px}}"
    # never higher than its tile allows: less the edges, the line above the name, the buttons below it and some air
    high, most = u * size["h"][1] + gap * (size["h"][1] - 1) - 170 - t.get("foot", 0) - (24 if o & {"hc", "arch"} else 0), 176 if "hg" in o else 100
    room = round(high / 1.15 / t.get("fit", 1))
    if "hg" in o or room < most:
        s += f"{H} .fit{{--max:{min(room, most)}px!important}}"
    if "hs" in o:
        s += f"{H}{{display:grid;grid-template:auto minmax(0,1fr)/minmax(0,1fr) auto;column-gap:30px}}{top}{{grid-column:1/-1}}{mid}{{grid-area:2/1;align-self:center}}{bot}{{grid-area:2/2;flex-direction:column;align-self:end;align-items:stretch}}"
    if "hf" in o:
        s += f"{H}{{background:transparent!important;color:var(--ink)!important;border-color:transparent!important;box-shadow:none!important;outline:0!important}}{H} button.h-12{{background:var(--panel)!important;color:var(--ink)!important}}{H} button.h-12:first-child{{background:var(--ink)!important;color:var(--bg)!important}}"
    # the clock
    if "cr" in o:
        across = min(u * size["c"][1] + gap * (size["c"][1] - 1), 460)
        s += f"{C}{{border-radius:50%!important;clip-path:none!important;width:min(100%,{across}px);height:auto;aspect-ratio:1;justify-self:center;align-self:center;justify-content:center;gap:6px;padding:0 13%;text-align:center;border-width:3px;border-color:var(--ink-3)}}"
    time = C + " [role=timer]"
    if "cf" in o:
        s += f"{time}{{font-size:min(3.5rem,15.5cqw)!important;letter-spacing:0;padding-top:8px}}{time} .digit{{background:linear-gradient(var(--ink) 0 48.5%,var(--panel) 48.5% 51.5%,var(--ink) 51.5%);color:var(--bg);border-radius:.12em;padding:.06em .1em;margin:0 .03em}}"
    if "cl" in o:
        s += f"{time}{{color:transparent;-webkit-text-stroke:1.6px var(--ink);font-size:min(4.6rem,20cqw)!important}}"
    if o & {"cc", "arch"}:
        s += f"{C}{{text-align:center}}"
    if t.get("font") in MONO:  # ".io" and ".org" stand close together on the day line
        s += f"{C} .text-2xs.font-medium{{font-size:10px;letter-spacing:-.1em}}"
    # the numbers
    if "fr" in o:
        s += f"{N}{{flex-direction:column-reverse}}"
    if "fi" in o:
        s += f"{N}{{flex-direction:row;align-items:center;gap:8px}}{N}>:first-child{{width:auto;flex-shrink:1;font-size:.8rem}}{N}>:last-child{{flex:1;width:auto;min-width:46%;text-align:right}}"
    if "fp" in o:
        s += f"{N}{{border-radius:999px;padding:8px 34px}}"
    if "fn" in o:
        s += f"{N}{{background:transparent!important;color:var(--ink)!important;border:0!important;border-top:3px solid var(--ink)!important;border-radius:0;box-shadow:none!important;outline:0;padding:8px 4px}}{N} *{{color:inherit!important}}"
    if "fo" in o:
        s += f"{N}{{border-radius:50%;aspect-ratio:1;height:min(100%,190px);width:auto;justify-self:center;align-self:center;padding:6px;text-align:center;flex:none}}{N}>:first-child{{white-space:normal;font-size:11px;line-height:1.15;order:2;padding:0 8px;overflow:visible}}{N} .t-num{{font-size:min(1.9rem,var(--most))!important}}"
    # the shape of the tiles
    if "seam" in o:
        rest = f"{N}:nth-child(n+2),{L}" + ("" if "cr" in o else f",{C}")
        s += f"{H},{N},{rest}{{border-radius:0;box-shadow:none!important;margin:0 -1px -1px 0;outline:0!important}}{rest}{{border:1.5px solid var(--ink)!important}}"
    if "tilt" in o:
        s += f"{H}{{rotate:-.9deg}}{N}:nth-child(odd){{rotate:-2.4deg}}{N}:nth-child(even){{rotate:2deg}}{L}:nth-child(1){{rotate:.8deg}}{L}:nth-child(2){{rotate:-.6deg}}"
    if "stag" in o:
        s += f"{N}:nth-child(odd){{position:relative;top:-9px}}{N}:nth-child(even){{position:relative;top:11px}}{H}{{margin:-8px -8px -2px;z-index:2}}{C}{{margin:6px 6px 0}}"
    if "stackp" in o:
        s += f"{ALL}{{box-shadow:5px 5px 0 -1px var(--raised),5px 5px 0 0 var(--ink-3),10px 10px 0 -1px var(--raised),10px 10px 0 0 var(--ink-3)!important}}"
    if "slant" in o:
        s += f"{H},{N}{{border-radius:0;clip-path:polygon(26px 0,100% 0,calc(100% - 26px) 100%,0 100%)}}{H}{{padding:26px 44px}}{N}{{padding:8px 36px}}"
    if "cut" in o:
        s += f"{ALL}{{border-radius:0;clip-path:polygon(24px 0,100% 0,100% calc(100% - 24px),calc(100% - 24px) 100%,0 100%,0 24px)}}"
    if "hex" in o:
        s += f"{ALL}{{border-radius:0;clip-path:polygon(24px 0,calc(100% - 24px) 0,100% 50%,calc(100% - 24px) 100%,24px 100%,0 50%)!important}}{H},{C},{L}{{padding-left:46px;padding-right:46px}}{N}{{padding:8px 34px}}"
    if "arch" in o:
        s += f"{H},{C}{{border-radius:50% 50% 8px 8px/110px 110px 8px 8px;padding-top:34px}}{N}{{border-radius:50% 50% 6px 6px/52px 52px 6px 6px;text-align:center;padding-top:22px}}"
    if "tab" in o:
        s += f"{H},{C},{L}{{border-radius:0;clip-path:polygon(0 8px,8px 0,34% 0,calc(34% + 18px) 18px,100% 18px,100% 100%,0 100%);padding-top:38px}}"
    if "win" in o:
        s += (f'{ALL}{{position:relative;padding-top:40px}}{N}{{padding-top:20px}}{ALL.replace(",", "::before,")}::before{{content:"";position:absolute;inset:0 0 auto;height:22px;width:auto;background:linear-gradient(var(--panel),var(--panel)) right 5px top 5px/12px 12px no-repeat,linear-gradient(var(--panel),var(--panel)) right 22px top 5px/12px 12px no-repeat,var(--accent)}}'
              f"{N}::before{{height:12px;background:var(--accent)}}" + (f"{low}{{padding-top:17px}}" if low else ""))
    if "perf" in o:  # a ticket's punched edges
        edge = "transparent 98%,#000"
        # not the clock: every tick would have to be punched again. For the same reason no clock is tilted
        s += f"{H},{N},{L}{{mask:radial-gradient(circle 7px at 0 10px,{edge}) 0 0/51% 20px repeat-y,radial-gradient(circle 7px at 100% 10px,{edge}) 100% 0/51% 20px repeat-y}}"
    # Today's two lists
    row = L + " .t-row"
    s += ["", f"{row}:nth-child(odd){{background:var(--hover)}}{row}{{border:0;padding:0 10px}}", f"{row}{{border:1px solid var(--line-strong);border-radius:{capped(t.get('round', '12px'), 12)};margin-bottom:6px;padding:0 12px;background:var(--raised)}}",
          f"{row}{{border-top:2px dotted var(--line-strong)}}", f"{row}{{border:0;height:40px}}"][t["lines"]]
    flat = [f"{L}:nth-child({i})" for i, k in enumerate("fd", 1) if size[k][1] == 2 and g[-1] != k * 12]
    if flat:  # a low list: lower rows, so it shows three names instead of two
        s += ",".join(flat) + "{padding-top:" + ("34" if "win" in o else "36" if "tab" in o else "14") + "px;padding-bottom:4px}" + ",".join(f"{x}>:first-child" for x in flat) + "{margin-bottom:4px}" + ",".join(f"{x} .t-row" for x in flat) + "{height:" + ("35" if t["lines"] == 2 else "39") + "px" + (";margin-bottom:4px" if t["lines"] == 2 else "") + "}"
    small = ",".join(f"{L}:nth-child({i})" for i, k in enumerate("fd", 1) if size[k][0] < 4)
    if small:
        s += f"{small}{{padding-left:18px;padding-right:18px}}"
    more = 60 if t.get("font") in MONO else 0  # typewriter letters are wide
    # as wide as its tile, whatever the window's size: the name stays whole, what has no room beside it is one click away
    s += (f"{L} .t-est{{width:5.75rem}}@container (max-width:{more + 640}px){{{L} .t-kind{{display:none}}}}@container (max-width:520px){{{row}{{gap:10px}}{L} .t-score{{width:3rem}}}}"
          f"@container (max-width:{more + 450}px){{{L} .t-est{{display:none}}}}"
          f"@container (max-width:345px){{{row}{{gap:6px;padding:0 6px}}{L} .t-score{{width:1.95rem}}{L} .t-score .opacity-70{{display:none}}{L} .domain-name{{font-size:{'.86' if t.get('font') in MONO else '1'}rem}}}}"
          f"@container (max-width:290px){{{L} .domain-name{{font-size:{'.78' if t.get('font') in MONO else '.9'}rem}}{row}>button{{padding:0 9px}}}}")
    return f"@media (min-width:1200px){{{s}}}" + (f"@media (min-width:1200px) and (max-width:1279px){{{tight}}}" if tight else "")


def sheet(t):
    used = [x for x in dict.fromkeys((t.get("font"), t.get("headFont"))) if x]
    return "".join(faces(x) for x in used) + skin(t) + forms(t) + "\n"


def write():
    themes = json.loads((ROOT / "tools/themes.json").read_text(encoding="utf-8"))
    files = {OUT / f"{t['id']}.css": sheet(t) for t in themes}
    rows = ",\n".join(f'  ["{t["id"]}", "{t["name"]}", {str(t["dark"]).lower()}]' for t in themes)
    files[LIST] = f"// Written by tools/gen_themes.py from tools/themes.json.\n/** Every theme beside Original: its file, its name, and whether it is dark. */\nexport const THEMES: [id: string, name: string, dark: boolean][] = [\n{rows},\n];\n"
    return files


if __name__ == "__main__":
    files = write()
    stale = [p for p, text in files.items() if not p.exists() or p.read_text(encoding="utf-8") != text] + [p for p in OUT.glob("*.css") if p not in files]
    if "--check" in sys.argv:
        sys.exit("Run python tools/gen_themes.py: " + ", ".join(p.name for p in stale) if stale else 0)
    for p in stale:
        p.write_text(files[p], encoding="utf-8", newline="\n") if p in files else p.unlink()
    print(len(files) - 1, "themes,", len(stale), "files written,", sum(len(x) for x in files.values()) // 1024, "KB")
