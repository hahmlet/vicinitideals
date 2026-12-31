"""What a reader saw on a lot that stays its colour: a note in the reader's own words (FOLLOWUPS 637, 651).

The other half of :mod:`flats.ingest.reader_holds`: ``flats/config/reader_notes.csv`` names lots a
person read and passed, with something to know before buying. Asked at the assign step, so a new
row needs no scan. A lot of a kind with a module of its own (car work, a shifted map) goes there.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from pathlib import Path
from typing import Any

CONFIG = Path(__file__).resolve().parents[1] / "config" / "reader_notes.csv"
REASON, FLAG = "READER_NOTE", "READER-NOTE"


def load(path: Path = CONFIG) -> dict[str, str]:
    """TLID -> the note, its item in brackets."""
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as src:
        for r in csv.DictReader(line for line in src if not line.startswith("#")):
            tlid, note = r["tlid"].rstrip(), r["note"].strip()
            if not tlid or tlid in out or not note or not r["item"].isdigit():
                raise ValueError(f"{path.name}: {tlid!r} stands twice, or has no note or no item")
            out[tlid] = f"a person read this lot's plan: {note} (FOLLOWUPS {r['item']})"
    return out


def run(frame: Any, lots: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with the note on every row of ``lots`` that is not RED, and those lots."""
    from flats.ingest.window_check import noted

    if not len(frame):
        return frame, []
    tlids = frame["TLID"].astype(str).str.rstrip()
    at = frame.index[(frame["colour"] != "red") & tlids.isin(set(lots))]
    return noted(frame, {i: (REASON, lots[tlids[i]]) for i in at}, FLAG), sorted({tlids[i] for i in at})
