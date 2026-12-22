"""The word lists behind the meaning and industry parameters (data/fit_lists.json)."""

from __future__ import annotations

import json

from ..text import DATA

_RAW = json.loads((DATA / "fit_lists.json").read_text(encoding="utf-8"))
MEANING = {
    k: ({n: frozenset(w.split()) for n, w in v.items()} if k != "points" else v) for k, v in _RAW["meaning"].items()
}
SECTORS = {
    k: (frozenset(v["strong"].split()), frozenset(v["weak"].split()), v["points"]) for k, v in _RAW["sectors"].items()
}
SHAPES = {k: (frozenset(v["words"].split()), v["points"]) for k, v in _RAW["shapes"].items()}
