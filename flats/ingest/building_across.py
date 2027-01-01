"""A building that stands today over the line to the lot next door (FOLLOWUPS 632, 669).

An apartment complex or a house may lie over two tax lots, and a garage over the line between
two owners. The one lot cannot be cleared or sold alone, so a GREEN there is wrong (rulings.yaml
``2026-12-30-building-across-the-lot-line-yellow-coordinator-call``), unless the building is
**one home on both lots of one owner**: a buyer gets the two together and clearing the home clears both.
Such a lot keeps its colour, says so, and its price per home counts both lots
(:mod:`flats.ingest.lot_prices`).

``flats/config/building_across.csv`` holds every pair found, one row a GREEN lot and
neighbour, each with a ``status``:

* ``look``: found by ``scripts/flats_building_across.py`` and read by nobody. The lot is
  **held YELLOW until a person has read it** (``BUILDING_ACROSS_UNREAD``);
* ``one_home``: read; the note above, no colour (``ONE_HOME_TWO_LOTS``);
* ``held``: read, and the lot is held by name in ``reader_holds.yaml`` or its list ``across_holds.csv``;
* ``clear``: read, and nothing but a shed or an eave is over the line, or the outline is wrong.

Asked at the assign step, so a new pair needs no scan.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG = Path(__file__).resolve().parents[1] / "config" / "building_across.csv"
FIELDS = ("tlid", "neighbour", "depth_ft", "status", "seen", "note")
LOOK, ONE_HOME, HELD, CLEAR = STATUSES = ("look", "one_home", "held", "clear")
TWO_OWNERS = "two owners"
UNREAD, UNREAD_FLAG = "BUILDING_ACROSS_UNREAD", "BUILDING-ACROSS-UNREAD"
TWO_LOTS, TWO_LOTS_FLAG = "ONE_HOME_TWO_LOTS", "ONE-HOME-TWO-LOTS"


@dataclass(frozen=True)
class Pair:
    """A lot, the lot next door, and how far the building reaches into the one it reaches least."""

    tlid: str
    neighbour: str
    depth_ft: float
    status: str
    seen: str = ""
    note: str = ""


def load(path: Path = CONFIG) -> tuple[Pair, ...]:
    with path.open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(line for line in src if not line.startswith("#")))
    out: dict[tuple[str, str], Pair] = {}
    for r in rows:
        pair = Pair(r["tlid"].rstrip(), r["neighbour"].rstrip(), float(r["depth_ft"]), r["status"], r["seen"], r["note"] or "")
        key = pair.tlid, pair.neighbour
        if pair.status not in STATUSES or not all(key) or key[0] == key[1] or key in out:
            raise ValueError(f"{path.name}: {key} is no pair of two lots, stands twice, or has the status {pair.status!r}")
        out[key] = pair
    return tuple(out.values())


def one_home(pairs: Iterable[Pair]) -> dict[str, tuple[str, ...]]:
    """Each lot under one home that also stands next door, and those next-door lots."""
    out: dict[str, tuple[str, ...]] = {}
    for p in pairs:
        if p.status == ONE_HOME:
            out[p.tlid] = (*out.get(p.tlid, ()), p.neighbour)
    return out


def run(frame: Any, pairs: Iterable[Pair]) -> tuple[Any, list[str], list[str]]:
    """The assign ``frame`` with every GREEN lot of an unread pair held YELLOW and the note
    on every GREEN lot under one home on two; those held, and those noted."""
    from flats.ingest.holds import held
    from flats.ingest.window_check import noted

    pairs = tuple(pairs)
    if not len(frame):
        return frame, [], []
    green = set(frame.loc[frame["colour"] == "green", "TLID"].astype(str).str.rstrip())
    unread: dict[str, str] = {}
    for p in pairs:
        if p.status == LOOK and p.tlid in green:
            unread[p.tlid] = (
                f"The building map draws a building across the line to the lot next door ({p.neighbour}), {p.depth_ft:g} ft "
                f"or more into each, and the two lots appear to have {TWO_OWNERS if p.note == TWO_OWNERS else 'one owner'}. "
                "Nobody has looked at it yet"
            )
    frame, lots = held(frame, unread, UNREAD_FLAG, UNREAD)
    both: Mapping[str, tuple[str, ...]] = one_home(pairs)
    notes = {}
    for i in frame.index[frame["colour"] == "green"]:
        if beside := both.get(str(frame.at[i, "TLID"]).rstrip()):
            notes[i] = (TWO_LOTS, (
                f"One home stands on this lot and the lot next door ({', '.join(beside)}), with one owner. You would buy "
                "both lots and clear the home from both, so the price per home counts both lots"
            ))
    return noted(frame, notes, TWO_LOTS_FLAG), lots, sorted({str(frame.at[i, "TLID"]).rstrip() for i in notes})
