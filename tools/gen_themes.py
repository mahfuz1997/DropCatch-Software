"""Writes the app's themes from tools/themes.json: one stylesheet for each theme, and the list the picker shows.

    python tools/gen_themes.py            write frontend/public/themes/*.css and frontend/src/lib/themes.ts
    python tools/gen_themes.py --check    only say whether they are up to date

A theme's stylesheet and fonts are loaded only while that theme is chosen, so "Original" pays nothing for the others.
Rules the browser can match quickly: classes only, and never "any element inside the first list" (:nth-child() before an
unnamed element makes it check the whole page again for every row that scrolls into view). No attribute searches ([class*=...]), no :has(), no blur
behind panels (backdrop-filter) and no animation of their own: a table has thousands of cells.

A theme in themes.json:
  v      colour tokens, `tint` the colour of its thin lines    font, headFont, head, fit, size   letters and their scale
  round  corners                                               back      the window's background
  busy   the background has a strong pattern: what is written straight on it gets a plain ground
  panel, pop, hero, heroPanel, buttons   the tiles             grid      where Today's tiles stand, twelve columns
  form   first word: where the menu is (T top, L left, R right, B bottom, S under a centred logo, C beside the logo,
         Z full-width strip, F folder tabs), then the shapes, see `forms`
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


def for_white(colour, least):
    """The colour, darkened until white letters on it can be read."""
    c = colour
    while 1.05 / (light(c) + .05) < least:
        c = "#" + "".join(f"{int(int(c[i:i + 2], 16) * .94):02x}" for i in (1, 3, 5))
    return c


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
    v, dark = t["v"], t["dark"]
    a, b, c = (for_white(v[k], 3.6) for k in ("accent", "g2", "g3"))
    tokens = {**v, "hover": f"rgb({t['tint']}/.07)", "line": f"rgb({t['tint']}/{.12 if dark else .14})", "line-strong": f"rgb({t['tint']}/.26)",
              "grad": f"linear-gradient(135deg,{a},{b} 60%,{c})", "accent-ink": "#ffffff" if 1.05 / (light(v["accent"]) + .05) >= 4.5 else "#0b0b0b"}
    s = "html:root{" + ";".join(f"--{k}:{x}" for k, x in tokens.items()) + ";font-synthesis-weight:none}"
    if t.get("font"):
        s += f'body,.font-sans,[data-sonner-toast]{{font-family:"{t["font"]}",{FALLBACK}!important}}'
    head = "h1,h2,h3,.fit,.t-hero>:first-child .text-lg,.text-xl,.text-2xl,.text-3xl,.text-4xl,.text-5xl"
    if t.get("headFont"):
        s += f'{head}{{font-family:"{t["headFont"]}",{FALLBACK};{loud(t.get("head", ""))}}}'
    fit = t.get("fit", 1)
    if fit != 1:
        s += f".fit>*{{font-size:calc(min(var(--max,5.5rem),100cqw/(var(--n)*.555))*{fit})!important}}"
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
        s += f".glow{{{loud(t['back'])}}}"
    if t.get("busy"):
        s += ".t-login{background:var(--panel);box-shadow:0 0 0 32px var(--panel)}.t-said,.t-sub>span,.t-acts>:is(.bg-hover,.text-ink-2,.border){background-color:var(--panel)}.t-said{padding:8px 18px 10px;border-radius:" + capped(t.get("round", "14px"), 18) + "}.t-sub{gap:0}.t-sub>span:first-child{border-radius:12px 0 0 12px}.t-sub>span:last-child{border-radius:0 12px 12px 0}.t-sub>span a{color:var(--ink-2)}"
    if t.get("font") in MONO:
        s += ".t-label{letter-spacing:-.06em;font-size:.8rem}"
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
    s += f".t-hero{{{loud(t['heroPanel'])}}}.t-hero{{{loud(t['hero'])}}}.t-dot i{{background:currentColor}}"
    if t.get("buttons"):
        s += f".t-hero button.h-12{{{loud(t['buttons'])}}}"
    # a tile whose names are shown keeps its ring, also where the corners are cut off
    s += ".t-fig.tile-on{outline:3px solid currentColor!important;outline-offset:-6px}.t-clock .digit{min-width:.52em;text-align:center}"
    return s + t["extra"]


def forms(t, no):
    """Where the menu stands and what Today's tiles look like. Only in a window with room for it."""
    nav, *o = t["form"].split()
    o, g = set(o), t["grid"].split("/")
    assert all(len(r) == 12 for r in g), t["id"]
    size = {k: box(g, k) for k in "hcpqrstfd"}
    u = 108 if o & {"fo", "arch"} else 90
    gap = 0 if "seam" in o else 22 if o & {"tilt", "stackp", "stag"} else 10 if no % 3 == 0 else 16
    H, C, N, L, W = ("html body " + k for k in (".t-hero", ".t-clock", ".t-figs>.t-fig", ".t-today .t-list", ".t-shell"))
    HD, NAV, LOGO, TOOLS = W + ">.t-head", W + ">.t-head .t-nav", W + ">.t-head .t-logo", W + ">.t-head>.t-tools"
    ALL = f"{H},{C},{N},{L}"
    areas = " ".join(f'"{" ".join(r)}"' for r in ["n" * 12, *g])
    # Today: the first row is for things that need you; without any it takes no room
    s = (f"html body .t-today{{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));grid-template-areas:{areas};grid-template-rows:auto repeat({len(g)},{u}px);gap:{gap}px;align-content:start;padding-top:{max(0, 14 - gap)}px}}"
         f"html body .t-today>.tiles,html body .t-figs{{display:contents}}html body .t-todo{{grid-area:n;{'margin-bottom:14px;' if gap == 0 else ''}{'margin-top:14px' if nav in 'LRB' else ''}}}")
    for sel, k in ((H, "h"), (C, "c"), (L + ":nth-child(1)", "f"), (L + ":nth-child(2)", "d"), *((f"{N}:nth-child({i})", k) for i, k in enumerate("pqrst", 1))):
        s += f"{sel}{{grid-area:{k};min-height:0;min-width:0}}"
    s += (f"{N}{{animation:tile-in .32s cubic-bezier(.16,1,.3,1) .06s backwards;padding:10px 20px;display:flex;flex-direction:column;justify-content:center}}{N}>*{{width:100%;flex-shrink:0}}"
          f"{L}{{overflow:hidden auto;scrollbar-width:none}}{H}{{padding:26px 30px}}{C}{{padding:22px 26px}}")
    tall = ",".join(f"{N}:nth-child({i}) .t-label" for i, k in enumerate("pqrst", 1) if size[k][1] > 1)
    if tall:
        s += f"{tall}{{white-space:normal;line-height:1.25}}"
    low = ",".join(f"{N}:nth-child({i})" for i, k in enumerate("pqrst", 1) if size[k][1] == 1)
    if low:
        s += f"{low}{{padding-top:5px;padding-bottom:5px}}" + ",".join(x + " .t-num" for x in low.split(",")) + "{font-size:1.95rem!important}"
    if size["c"][1] <= 2:
        s += f"{C}{{flex-direction:row;align-items:center;gap:44px;padding:8px 34px}}{C}>*{{flex:1;min-width:0}}"
    # the menu
    if nav != "Z":
        s += f"{LOGO}{{background:var(--panel);padding:4px 16px 4px 5px;border-radius:14px}}{TOOLS}>:is(button,span):not(.tile-grad){{background:var(--panel);color:var(--ink)}}"
    if nav == "B":
        s += f"{HD}{{order:9;height:76px}}{W}>main{{order:1}}{W}>.t-report{{order:2;margin-top:12px}}{W}>.t-sub{{order:8;padding-top:6px}}html.frameless body .t-shell{{padding-top:64px}}html.frameless body .t-shell>.t-head{{padding-right:40px}}"
    if nav == "S":
        s += (f"{HD}{{display:flex;flex-direction:column;height:auto;gap:10px;padding-top:14px;padding-bottom:12px;position:relative}}{TOOLS}{{position:absolute;right:40px;top:16px}}html.frameless body .t-shell>.t-head{{padding-right:40px}}html.frameless body .t-shell>.t-head>.t-tools{{right:176px}}"
              f"{LOGO} span{{font-size:1.6rem}}")
    if nav == "C":
        s += f"{HD}{{grid-template-columns:auto auto minmax(0,1fr);gap:18px}}"
    if nav == "Z":
        s += (f"{HD}{{height:62px;background:var(--panel);border-bottom:2px solid var(--line-strong);margin-bottom:10px}}{NAV}{{background:transparent!important;border:0!important;box-shadow:none!important;outline:0!important;clip-path:none!important;padding:0}}"
              f"{NAV}>a{{height:60px;padding:0 20px;border-radius:0}}{NAV}>a>span:first-child:not(:only-child){{border-radius:0!important}}html.frameless body .t-shell>.t-head{{height:80px}}html.frameless body .t-shell>.t-head .t-nav>a{{height:78px}}")
    if nav == "F":
        s += (f"{HD}{{align-items:end;height:80px;grid-template-columns:auto minmax(0,1fr) auto;border-bottom:3px solid var(--ink);margin-bottom:8px;padding-bottom:0}}{HD}>div{{padding-bottom:18px}}{NAV}{{background:transparent!important;border:0!important;box-shadow:none!important;outline:0!important;clip-path:none!important;padding:0;gap:5px;border-radius:0}}"
              f"{NAV}>a{{height:46px;padding:0 20px;background:var(--panel);border-radius:14px 14px 0 0}}{NAV}>a>span:first-child:not(:only-child){{border-radius:14px 14px 0 0!important}}")
    rail = ""
    if nav in "LR":
        side, other = ("left", "right") if nav == "L" else ("right", "left")
        rail = (f"{W}{{display:grid;grid-template-columns:{'196px minmax(0,1fr)' if nav == 'L' else 'minmax(0,1fr) 196px'};grid-template-rows:auto auto minmax(0,1fr)}}{W}>*{{grid-column:{2 if nav == 'L' else 1};min-width:0}}{W}>.t-sub{{grid-row:1;padding-top:12px}}{W}>.t-report{{grid-row:2;margin-top:12px}}{W}>main{{grid-row:3}}"
                f"{HD}{{grid-column:{1 if nav == 'L' else 2};grid-row:1/-1;display:flex;flex-direction:column;align-items:stretch;height:100%;padding:22px 12px;gap:22px;overflow:hidden auto;scrollbar-width:none}}{HD}>nav{{align-items:stretch}}{NAV}{{flex-direction:column;border-radius:{capped(t.get('round', '22px'), 22)};gap:4px}}"
                f"{NAV}>a{{height:46px;border-radius:16px;justify-content:space-between}}{TOOLS}{{margin-top:auto;justify-content:center;gap:4px}}{TOOLS}>span{{padding:0 9px}}{W}>main>.page{{padding-{side}:8px;padding-{other}:28px}}"
                # the window's own buttons and a free strip to move it by stand above the page
                f"html.frameless body .t-shell{{grid-template-rows:minmax(64px,auto) auto minmax(0,1fr)}}html.frameless body .t-shell>.t-sub{{align-items:center}}html.frameless body .t-shell>.t-head{{padding:{'22px 12px' if nav == 'L' else '76px 12px 22px'}}}")
    # the big name
    top, mid, bot = H + ">:first-child", H + ">.my-auto", H + ">:last-child"
    if o & {"hc", "arch"}:
        s += f"{top}{{flex-direction:column;justify-content:center;gap:4px}}{mid}{{text-align:center}}{bot}{{justify-content:center}}"
    if "hr" in o:
        s += f"{top}{{flex-direction:row-reverse}}{mid}{{text-align:right}}{bot}{{justify-content:flex-end}}"
    if "hb" in o:
        s += f"{mid}{{margin:auto 0 0;padding:0 0 10px}}"
    if "hg" in o:
        s += f"{H} .fit{{--max:11rem!important}}"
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
    # the numbers
    if "fr" in o:
        s += f"{N}{{flex-direction:column-reverse}}"
    if "fi" in o:
        s += f"{N}{{flex-direction:row;align-items:center;gap:10px}}{N}>:first-child{{width:auto;flex-shrink:1;white-space:normal;line-height:1.2}}{N}>:last-child{{flex:1;width:auto;min-width:58px;text-align:right}}"
    if "fp" in o:
        s += f"{N}{{border-radius:999px;padding:8px 34px}}"
    if "fn" in o:
        s += f"{N}{{background:transparent!important;color:var(--ink)!important;border:0!important;border-top:3px solid var(--ink)!important;border-radius:0;box-shadow:none!important;outline:0;padding:8px 4px}}{N} *{{color:inherit!important}}"
    if "fo" in o:
        s += f"{N}{{border-radius:50%;aspect-ratio:1;height:min(100%,190px);width:auto;justify-self:center;align-self:center;padding:6px;text-align:center;flex:none}}{N}>:first-child{{white-space:normal;font-size:11px;line-height:1.15;order:2;padding:0 8px;overflow:visible}}{N} .t-num{{font-size:1.9rem!important}}"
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
              f"{N}::before{{height:12px;background:var(--accent)}}")
    if "perf" in o:  # a ticket's punched edges
        edge = "transparent 98%,#000"
        # not the clock: every tick would have to be punched again. For the same reason no clock is tilted
        s += f"{H},{N},{L}{{mask:radial-gradient(circle 7px at 0 10px,{edge}) 0 0/51% 20px repeat-y,radial-gradient(circle 7px at 100% 10px,{edge}) 100% 0/51% 20px repeat-y}}"
    # Today's two lists
    row = L + " .t-row"
    if min(size["d"][0], size["f"][0]) < 5:
        s += f"{row}{{gap:10px}}"
    slim = "".join(f"{L}:nth-child({i}) .t-est{{display:none}}{L}:nth-child({i}) .t-score{{width:3rem}}" for i, k in enumerate("fd", 1) if size[k][0] < 5)
    s += f"{L} .t-est{{width:5.75rem}}"
    s += ["", f"{row}:nth-child(odd){{background:var(--hover)}}{row}{{border:0;padding:0 10px}}", f"{row}{{border:1px solid var(--line-strong);border-radius:{capped(t.get('round', '12px'), 12)};margin-bottom:6px;padding:0 12px;background:var(--raised)}}",
          f"{row}{{border-top:2px dotted var(--line-strong)}}", f"{row}{{border:0;height:40px}}"][no % 5]
    # where a narrow list has no room for both, the name stays whole and its price is a click away
    return f"@media (min-width:1200px){{{s}}}" + (f"@media (min-width:1200px) and (max-width:1699px){{{slim}}}" if slim else "") + (f"@media (min-width:1360px){{{rail}}}" if rail else "")


def sheet(t, no):
    used = [x for x in dict.fromkeys((t.get("font"), t.get("headFont"))) if x]
    return "".join(faces(x) for x in used) + skin(t) + forms(t, no) + t.get("wide", "") + "\n"


def write():
    themes = json.loads((ROOT / "tools/themes.json").read_text(encoding="utf-8"))
    files = {OUT / f"{t['id']}.css": sheet(t, no) for no, t in enumerate(themes)}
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
