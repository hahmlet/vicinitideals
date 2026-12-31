"""The county's map of the block looks shifted, so the house next door seems to stand over the
line: a note, no colour (FOLLOWUPS 632).

``flats/config/map_shift.csv`` holds every lot read for it. The groups that ``hold`` in
``flats/config/reader_holds.yaml`` (its ``lists``) are held YELLOW by
:mod:`flats.ingest.reader_holds`; a lot of a group that does not, or no longer does, keeps its
colour and says to get a survey (rulings.yaml ``2026-12-31-map-of-the-block-shifted-coordinator-call``).
Asked at the assign step, so a change needs no scan.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from flats.ingest import reader_holds

CONFIG = Path(__file__).resolve().parents[1] / "config" / "map_shift.csv"
REASON, FLAG = "MAP_SHIFT", "MAP-SHIFT"


def load(path: Path = CONFIG, holds: Path = reader_holds.CONFIG) -> dict[str, str]:
    """TLID -> the note's words, for every lot of the file whose group holds nothing."""
    groups = yaml.safe_load(holds.read_text(encoding="utf-8"))["lists"][path.name]["groups"]
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as src:
        for r in csv.DictReader(line for line in src if not line.startswith("#")):
            if groups[r["group"]]["hold"]:
                continue
            by = f" by about {float(r['feet']):g} feet" if r["feet"].strip() else ""
            out[r["tlid"].rstrip()] = (
                f"The county's map of this block looks shifted{by}, so the house next door seems to stand"
                " over the line. Get a survey before buying"
            )
    return out


def run(frame: Any, lots: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with the note on every row of ``lots`` that is not RED, and those lots."""
    from flats.ingest.window_check import noted

    if not len(frame):
        return frame, []
    tlids = frame["TLID"].astype(str).str.rstrip()
    at = frame.index[(frame["colour"] != "red") & tlids.isin(set(lots))]
    return noted(frame, {i: (REASON, lots[tlids[i]]) for i in at}, FLAG), sorted({tlids[i] for i in at})
