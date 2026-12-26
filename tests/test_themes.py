"""The themes: every file is there and up to date, nothing slow is in them, and Original stays as it is."""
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


def test_seventy_six_themes_beside_original():
    assert len({t["id"] for t in THEMES}) == len({t["name"] for t in THEMES}) == 76 and "original" not in {t["id"] for t in THEMES}
    assert (BUILT / "original.webp").exists()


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
