"""Lots whose only way in is a mapped alley no car can get through: RED (FOLLOWUPS 545).

Portland sends a lot on an alley to it for all its vehicle access (33.266.120), and
some alleys the city maps are trees, hedge, lawn or a shed on the ground. Steph,
2026-12-27, asked what colour such a lot is: "Red". A person read each lot of
``flats/config/blocked_alleys.yaml`` where its own drive would leave, so the list is
by lot and not by alley: the next lot on the same alley may meet a stretch cars use.
A lot the photos could not settle is not on it and keeps its colour.

The measurements stay on the row; the colour, its reason and one miss are what change.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config" / "blocked_alleys.yaml"
ALLEY_BLOCKED = "ALLEY_BLOCKED"
COLUMNS = ("colour", "triage", "if_signed", "reasons", "if_signed_reasons", "binds", "forms")


def load(path: Path = CONFIG) -> dict[str, str]:
    """TLID -> what a person saw in its alley."""
    out: dict[str, str] = {}
    for tlid, saw in (yaml.safe_load(path.read_text(encoding="utf-8")).get("lots") or {}).items():
        if not str(saw or "").strip():
            raise ValueError(f"{path.name}: {tlid!r} does not say what was seen in the alley")
        out[str(tlid).rstrip()] = str(saw).strip()
    return out


def red(frame: Any, lots: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every row of a listed lot RED, and the lots whose
    colour that moved. A row already RED says this as well and keeps its own misses."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    here = frame.index[frame["TLID"].map(lambda t: str(t).rstrip() in lots)] if len(frame) else []
    if not len(here):
        return frame, []
    frame = frame.copy()
    moved: set[str] = set()
    for c in COLUMNS:
        if c in frame:
            frame[c] = frame[c].astype(object)
    for i in here:
        tlid = str(frame.at[i, "TLID"]).rstrip()
        bind = flag_plan.Bind("alley_open", None, None, None, source=f"no car can get through its alley: {lots[tlid]}")
        if frame.at[i, "colour"] != "red":
            moved.add(tlid)
        for c in ("reasons", "if_signed_reasons"):
            said = str(frame.at[i, c] or "")
            frame.at[i, c] = ",".join(dict.fromkeys([*(r for r in said.split(",") if r), ALLEY_BLOCKED]))
        held = frame.at[i, "binds"] if "binds" in frame else None
        binds = json.loads(held) if isinstance(held, str) and held else []
        frame.at[i, "binds"] = json.dumps(binds + json.loads(flag_plan.dumps(cites.cited([bind]))), separators=(",", ":"))
        frame.at[i, "colour"] = flag_plan.Colour.red.value
        frame.at[i, "triage"] = frame.at[i, "if_signed"] = "red"
        if "forms" in frame:
            frame.at[i, "forms"] = None  # neither form of the building works without a way in
    return frame, sorted(moved)
