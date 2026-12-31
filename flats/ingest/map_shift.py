"""The county's map of the block looks shifted: a note to get a survey, and a hold on what nobody
has looked at (FOLLOWUPS 632, 662).

``flats/config/map_shift.csv`` holds every lot read for it. The groups that ``hold`` in
``flats/config/reader_holds.yaml`` (its ``lists``) are held YELLOW by
:mod:`flats.ingest.reader_holds`; a lot of a group that does not, or no longer does, keeps its
colour and says to get a survey (rulings.yaml ``2026-12-31-map-of-the-block-shifted-coordinator-call``).

``flats/config/map_shift_blocks.csv`` is the evidence: one row a lot measured by
:mod:`flats.ingest.block_shift` in a map area where a block is shifted, with how far the true
line lies from the county's, how many houses say so, and a ``status``:

* ``look``: the block reads as shifted and nobody has looked. A GREEN is **held YELLOW until its
  plan has been checked on the true ground** (``MAP_SHIFT_UNREAD``);
* ``read``: looked at on photos; its verdict is its row of ``map_shift.csv``;
* ``outlines``: looked at; the fences follow the county's line and only the building outlines are
  off. No note;
* ``clear``: measured, and no shift is proven. No note.

A GREEN with no row, in a map area where a block is shifted, is new there and is held as well
until ``scripts/flats_map_shift.py`` has measured it. Asked at the assign step, so a change
needs no scan.
"""

from __future__ import annotations

import csv
import math
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from flats.ingest import reader_holds

CONFIG = Path(__file__).resolve().parents[1] / "config" / "map_shift.csv"
BLOCKS = CONFIG.with_name("map_shift_blocks.csv")
REASON, FLAG = "MAP_SHIFT", "MAP-SHIFT"
UNREAD, UNREAD_FLAG = "MAP_SHIFT_UNREAD", "MAP-SHIFT-UNREAD"
FIELDS = ("tlid", "houses", "east_ft", "north_ft", "spread_ft", "over_before_pct", "over_after_pct", "still_over_ft", "status", "seen", "note")
LOOK, READ, OUTLINES, CLEAR = STATUSES = ("look", "read", "outlines", "clear")
#: What is seen on the map, by group of ``map_shift.csv``; a lot of any other group says the last.
_SEEN = {"shifted": "so the house next door seems to stand over the line"}
_LINES = "so the lot lines drawn here may not be the real ones"


@dataclass(frozen=True)
class Block:
    """One measured lot: the true line lies ``east_ft``/``north_ft`` from the county's."""

    tlid: str
    houses: int
    east_ft: float
    north_ft: float
    spread_ft: float
    over_before_pct: int
    over_after_pct: int
    still_over_ft: float | None
    status: str
    seen: str = ""
    note: str = ""

    @property
    def feet(self) -> float:
        return math.hypot(self.east_ft, self.north_ft)


def area(tlid: str) -> str:
    """The county's map sheet of a lot: its TLID without the lot number."""
    return re.sub(r"\s*-?\d{5}[A-Z0-9]*$", "", tlid.rstrip())


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as src:
        return list(csv.DictReader(line for line in src if not line.startswith("#")))


def load(path: Path = CONFIG, holds: Path = reader_holds.CONFIG) -> dict[str, str]:
    """TLID -> the note's words, for every lot of the file whose group holds nothing."""
    groups = yaml.safe_load(holds.read_text(encoding="utf-8"))["lists"][path.name]["groups"]
    out: dict[str, str] = {}
    for r in _rows(path):
        if groups[r["group"]]["hold"]:
            continue
        by = f" by about {float(r['feet']):g} feet" if r["feet"].strip() else ""
        out[r["tlid"].rstrip()] = (
            f"The county's map of this block looks shifted{by}, {_SEEN.get(r['group'], _LINES)}. Get a survey before buying"
        )
    return out


def load_blocks(path: Path = BLOCKS) -> tuple[Block, ...]:
    out: dict[str, Block] = {}
    for r in _rows(path):
        b = Block(
            r["tlid"].rstrip(), int(r["houses"] or 0), *(float(r[c] or 0) for c in ("east_ft", "north_ft", "spread_ft")),
            *(int(r[c] or 0) for c in ("over_before_pct", "over_after_pct")),
            float(r["still_over_ft"]) if r["still_over_ft"] else None, r["status"], r["seen"], r["note"] or "",
        )
        if b.status not in STATUSES or not b.tlid or b.tlid in out:
            raise ValueError(f"{path.name}: {b.tlid!r} stands twice, or has the status {b.status!r}")
        out[b.tlid] = b
    return tuple(out.values())


def shifted_areas(blocks: Iterable[Block]) -> set[str]:
    """The map sheets where a block is shifted, or reads so and nobody has looked."""
    return {area(b.tlid) for b in blocks if b.status in (LOOK, READ)}


def run(frame: Any, lots: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with the note on every row of ``lots`` that is not RED, and those lots."""
    from flats.ingest.window_check import noted

    if not len(frame):
        return frame, []
    tlids = frame["TLID"].astype(str).str.rstrip()
    at = frame.index[(frame["colour"] != "red") & tlids.isin(set(lots))]
    return noted(frame, {i: (REASON, lots[tlids[i]]) for i in at}, FLAG), sorted({tlids[i] for i in at})


def hold_unread(frame: Any, blocks: Iterable[Block], read: Collection[str] = ()) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every GREEN held YELLOW whose block reads as shifted and nobody has
    looked, or that is new in a map area where one is; and those lots. ``read``: the lots of ``map_shift.csv``."""
    from flats.ingest.holds import held

    if not len(frame):
        return frame, []
    rows = {b.tlid: b for b in blocks}
    areas = shifted_areas(rows.values())
    words: dict[str, str] = {}
    for t in {str(t).rstrip() for t in frame.loc[frame["colour"] == "green", "TLID"]} - set(read):
        b = rows.get(t)
        if b is None and area(t) in areas:
            words[t] = "The county's map is shifted in a block near this lot, and nobody has measured this lot's own block yet"
        elif b is not None and b.status == LOOK:
            words[t] = (
                f"The county's map of this block looks shifted by about {b.feet:.0f} feet. Nobody has yet checked on photos "
                "that the plan drawn here stands on this lot's own ground"
            )
    return held(frame, words, UNREAD_FLAG, UNREAD)
