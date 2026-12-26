"""The themes: every file is there and up to date, nothing slow is in them, and Original stays as it is."""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SRC, BUILT = ROOT / "frontend/public/themes", ROOT / "dropcatch/web/static/themes"
THEMES = json.loads((ROOT / "tools/themes.json").read_text(encoding="utf-8"))


def test_stylesheets_and_list_are_up_to_date():
    done = subprocess.run([sys.executable, ROOT / "tools/gen_themes.py", "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_seventy_four_themes_beside_original_and_nothing_left_of_others():
    ids = {t["id"] for t in THEMES}
    assert len(ids) == len({t["name"] for t in THEMES}) == 74 and "original" not in ids
    for folder in (SRC, BUILT):
        assert {p.stem for p in folder.glob("*.css")} == ids and {p.stem for p in folder.glob("*.webp")} == ids | {"original"}


def test_a_changed_theme_has_a_new_address():
    """The window keeps the themes' files. After an update it went on showing the old ones for hours, until their address had
    this mark of what is in them (vite.config.ts): a theme can't be changed without the console being built again."""
    mark = hashlib.sha256()
    for p in sorted((p for p in BUILT.iterdir() if p.suffix in (".css", ".webp")), key=lambda p: p.name):
        mark.update(p.name.encode())
        mark.update(p.read_bytes() if p.suffix == ".webp" else p.read_bytes().replace(b"\r\n", b"\n"))
    page = (BUILT.parent / "index.html").read_text(encoding="utf-8")
    script = (BUILT.parent / re.search(r'src="/static/(assets/index-[\w-]+\.js)"', page)[1]).read_text(encoding="utf-8")
    assert f".css?v={mark.hexdigest()[:10]}`" in page and "/static/themes/${" in script and f"}}?v={mark.hexdigest()[:10]}`" in script
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "frontend/src").rglob("*.ts*"))
    assert source.count("/static/themes/${") == 1, "ask themeFile() for the address"


@pytest.mark.parametrize("theme", [t["id"] for t in THEMES])
def test_a_theme_is_complete_and_light(theme):
    css = (BUILT / f"{theme}.css").read_text(encoding="utf-8")
    fonts = re.findall(r"url\(([\w.-]+\.woff2)\)", css)
    assert (BUILT / f"{theme}.webp").stat().st_size < 40_000 and all((BUILT / f).exists() for f in fonts)
    assert all(re.search(r"-[\w-]{8}\.woff2$", f) for f in fonts)  # the server lets the window keep these for good
    # what would make long tables slow: a search through every element, a blur behind panels, an endless animation
    assert not re.search(r":has\(|\[class|\[style|backdrop-filter|infinite", css)
    assert not re.search(r":(?:nth|first|last)-child(?:\([^)]*\))?[ >][^,{]*[ >]:(?!is)", css)  # see gen_themes.py
    assert not re.search(r"url\((?!data:|\"data:|'data:|[\w-]+\.woff2)", css), "a theme never asks the internet for anything"
    assert css.count("{") == css.count("}") and len(css) < 24_000


def moves_the_top(css):
    """What would take the logo, the menu and the buttons away from the top of the window, or only do so in a wide one."""
    wide = set(re.findall(r"@media[^{]*", css)) - {f"@media (min-width:1200px){x}" for x in ("", " and (max-width:1279px)", " and (max-width:1699px)")}
    rules = [(one.strip(), body) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) for one in sel.split(",")]
    return sorted(wide) + [f"{sel}{{{body}}}" for sel, body in rules if re.search(r"\.t-(shell|head)$", sel) and
                           re.search(r"(?:^|;)(?:order|bottom|grid-row|grid-column|position:(?!relative)|grid-template-rows)", body)]


@pytest.mark.parametrize("theme", [t["id"] for t in THEMES])
def test_the_top_of_the_window_stays_at_the_top_when_it_is_stretched(theme):
    assert not moves_the_top((BUILT / f"{theme}.css").read_text(encoding="utf-8"))


def test_a_top_that_moves_is_noticed():
    shell = "html body .t-shell"
    assert moves_the_top("@media (min-width:1360px){a{color:red}}") and moves_the_top(f"{shell}>.t-head{{height:76px;order:9}}")
    assert moves_the_top(f"{shell}>.t-head{{grid-column:1;grid-row:1/-1}}") and moves_the_top(f"{shell}{{display:grid;grid-template-rows:auto auto}}")
    assert not moves_the_top(f"@media (min-width:1200px){{{shell}>.t-head{{border:0;position:relative}}{shell}>.t-head>nav{{order:-1}}}}")


def test_the_top_of_the_window_gives_way_in_steps_until_it_fits():
    """shell.tsx adds one figure after the other to data-fit: each needs its rule in index.css, and what a rule hides must be there."""
    shell, css = ((ROOT / "frontend/src" / f).read_text(encoding="utf-8") for f in ("shell.tsx", "index.css"))
    steps = re.search(r'dataset\.fit = "(\d+)"\.slice\(0, n\)', shell)[1]
    assert f"n < {len(steps) + 1};" in shell and set(re.findall(r'data-fit\*="(\d)"', css)) == set(steps)
    assert all(re.search(rf"[\"' ]{k}[\"' ]", shell) for k in re.findall(r'data-fit\*="\d"\] (?:> )?\.(t-[a-z]+)', css))


def light(colour):
    """How bright a colour is, 0 to 1, the way WCAG counts it."""
    h = colour[1:] if len(colour) == 7 else "".join(x * 2 for x in colour[1:])
    r, g, b = ((c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4) for c in (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    return .2126 * r + .7152 * g + .0722 * b


def contrast(one, other):
    low, high = sorted((light(one), light(other)))
    return (high + .05) / (low + .05)


@pytest.mark.parametrize("theme", [t["id"] for t in THEMES])
def test_every_text_can_be_read_on_every_ground(theme):
    """Faint small print, a green that vanished on a green tile, and the "Caught" screen's dark letters on a dark colour."""
    css = (BUILT / f"{theme}.css").read_text(encoding="utf-8")
    v = dict(re.findall(r"--([\w-]+):(#\w+)", re.search(r"html:root\{([^}]*)\}", css)[1]))
    texts, grounds = ("ink", "ink-2", "ink-3", "ok", "warn", "bad", "info", "accent-text"), ("bg", "panel", "raised", "field")
    assert not {(t, g): contrast(v[t], v[g]) for t in texts for g in grounds if contrast(v[t], v[g]) < 4.3}
    assert contrast(v["pop"], v["pop-ink"]) >= 4.5 and contrast(v["bad"], v["bad-ink"]) >= 3


# Colours that are the same in every theme. Each stands on a ground of its own that is the same in every theme too, on the
# big tile's colours, or behind an open sheet. The pages have none.
FIXED = {
    "lib/store.ts": "24 #",  # Original's six sets of colours
    "shell.tsx": "#fff #fff bg-black/45 bg-black/50 text-white text-white",  # the logo, behind sheets, counts in the menu, the tick on a set of colours
    "ui/controls.tsx": "#17122a bg-black/22 bg-black/34 bg-black/45 bg-black/50 bg-white bg-white bg-white/88 text-white",  # buttons on the big tile, the knob of a switch
    "ui/score-sheet.tsx": "#141a02 #b99bff #ff8d9f #ffb35a",  # the grades below A
    "ui/register-window.tsx": "bg-black/50",  # behind the window
    "ui/rail.tsx": "bg-white/70",  # the hours that have passed, on the bar of the day
    "fx/caught.tsx": "#141a02 #ffb35a",  # a practice catch
}
SHADES = "slate gray zinc neutral stone red orange amber yellow lime green emerald teal cyan sky blue indigo violet purple fuchsia pink rose".split()
COLOUR = re.compile(r"#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})\b|\b(?:rgb|hsl|hwb|lab|lch|oklab|oklch)a?\((?!from)[^)]*\)|"
                    r"(?<=[\s\"'`:!])[a-z]+(?:-[a-z]+)*-(?:(?:white|black)(?![\w-])|(?:" + "|".join(SHADES) + r")-\d{2,3})(?:/\d+)?|"
                    r"\b(?:\w*color|fill|stroke|background)[\"']?\s*[:=]\s*\{?\s*[\"'`](?:white|black|" + "|".join(SHADES) + r")(?=[\"'`])", re.I)


def fixed_colours(source):
    return " ".join(sorted(COLOUR.findall(re.sub(r"//.*|/\*[\s\S]*?\*/", "", source))))


def test_new_features_take_their_colours_from_the_theme():
    """A colour of its own fits the look it was made in and is wrong in most others. Every look has the ones in index.css:
    bg-panel, bg-raised, text-ink, text-ink-2, text-ok, bg-bad with --bad-ink, tile-grad, tile-pop, --accent, --g2, …"""
    source = ROOT / "frontend/src"
    found = {p.relative_to(source).as_posix(): c for p in source.rglob("*.ts*") if p.name != "themes.ts" and (c := fixed_colours(p.read_text(encoding="utf-8")))}
    found["lib/store.ts"] = f"{len(found['lib/store.ts'].split())} #"
    assert found == FIXED, "take a colour from index.css, or add it to FIXED if it stands on a ground of its own"


def test_a_colour_of_its_own_is_noticed():
    for x in ('className="bg-white p-4"', 'className="mt-1 hover:text-red-500"', 'className="border-t-black/20"', 'style={{ color: "#1a2b3c" }}', 'fill="black"', '"bg-[#fff]"', 'background: "rgb(1 2 3 / 0.4)"', '`from-sky-400`', '"text-[oklch(0.7_0.1_200)]"'):
        assert fixed_colours(x), x
    for x in ('className="bg-panel text-ink-2 border-line"', '"whitespace-nowrap"', '"Not white, black or blue"', 'href="#main"', "// like #fff", '"text-(--bad-ink)"', '"bg-(--g2)/50"', '`#${id}`', '"color-mix(in oklab, var(--g2) 40%, var(--accent))"'):
        assert not fixed_colours(x), x


@pytest.mark.parametrize("theme", [t["id"] for t in THEMES])
def test_the_big_name_stays_inside_its_tile(theme):
    """A theme may draw the name in other letters or larger, but never without the width that was measured (--w)."""
    css = (BUILT / f"{theme}.css").read_text(encoding="utf-8")
    assert all("100cqw/var(--w,1)" in body for body in re.findall(r"\.fit>\*\{([^}]*)\}", css) if "font-size" in body)


def test_big_names_are_measured_and_the_caught_screen_takes_the_themes_colours():
    names, css, caught = ((ROOT / "frontend/src" / f).read_text(encoding="utf-8") for f in ("ui/domain.tsx", "index.css", "fx/caught.tsx"))
    assert '"--w"' in names and "loadingdone" in names and re.search(r"@utility fit \{[^@]*var\(--w, 1\)", css)
    fixed = re.findall(r'\S+ \? "(#[0-9a-f]{6})" : "(var\(--[\w-]+\))"', caught)  # only practice has colours of its own
    assert fixed == [("#141a02", "var(--pop-ink)"), ("#ffb35a", "var(--pop)")] and len(re.findall(r"#[0-9a-f]{6}", caught)) == 2


@pytest.mark.parametrize("theme", [t["id"] for t in THEMES])
def test_the_clock_costs_nothing_around_it(theme):
    """Its digits move every second. Without a layer of its own everything under and over it was painted again each time."""
    css = (BUILT / f"{theme}.css").read_text(encoding="utf-8")
    assert ".t-clock{will-change:transform;position:relative;z-index:1}" in css
    panels = re.search(r"\.bg-panel:where\(\.shadow-panel\):where\(:not\(\[role=group\]\)\)\{([^}]*)\}", css)
    round_ = [int(x) for x in re.findall(r"\.rounded-2xl[^{}]*\{border-radius:(\d+)px", css)]
    if panels and (line := re.search(r"outline:[^;]*dashed[^;]*;outline-offset:-(\d+)px", panels[1])):
        assert round_ and max(round_) <= int(line[1]), "round dashed lines are slow to draw: paint them, as Linen does"


def test_every_font_is_used_and_its_licence_is_there():
    used = set(re.findall(r"url\(([\w.-]+\.woff2)\)", "".join(p.read_text(encoding="utf-8") for p in SRC.glob("*.css"))))
    names = set(re.findall(r'font-family:"([^"]+)";font-weight', "".join(p.read_text(encoding="utf-8") for p in SRC.glob("*.css"))))
    licence = (BUILT / "FONT-LICENSES.txt").read_text(encoding="utf-8")
    assert used == {p.name for p in SRC.glob("*.woff2")} and all(f"{n}: " in licence for n in names)


def test_corners_of_every_kind_follow_the_theme():
    """A new corner class in the pages needs a line in gen_themes.py, or it would stay round in a square theme."""
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "frontend/src").rglob("*.tsx"))
    css = (SRC / "swiss-poster.css").read_text(encoding="utf-8").replace("\\", "")
    kinds = set(re.findall(r"(?<![\w:-])rounded(?:-(?:full|md|lg|xl|2xl|3xl|\[[\w.]+\]))?(?=[\s\"'`])", source)) - {"rounded-[28%]", "rounded-[2px]"}
    assert not {k for k in kinds if "." + k not in css}
