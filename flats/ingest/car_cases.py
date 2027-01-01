"""Past car work, junk or a machine yard in the records or the photos: a note, never a colour (FOLLOWUPS 621, 638).

The city's complaint cases or a register name car repair, sales or parts on a lot where no
yard is seen today, and say too little to call the ground car ground (those lots are held,
``old_cars`` in ``flats/config/retail_land.yaml``). The lot keeps its colour and says to test
the soil (rulings.yaml ``2026-12-30-old-car-ground-yellow-coordinator-call``).

``flats/config/car_cases.csv`` lists them, read one by one on 2026-12-30. Asked at the assign
step, so a new row needs no scan.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from pathlib import Path
from typing import Any

CONFIG = Path(__file__).resolve().parents[1] / "config" / "car_cases.csv"
REASON, FLAG = "PAST_CAR_WORK", "PAST-CAR-WORK"
WORDS = "City or state records mention car work here in the past. Test the soil before buying"
#: How a row starts, and what the note says then instead of :data:`WORDS`. A construction or machine
#: yard, past or present, stays GREEN with the note (Steph 2026-12-31, FOLLOWUPS 621).
YARD = "yard: "
KINDS = {
    YARD: "A building or machine yard works here. Test the soil before buying",
    "past yard: ": "City records mention a building or machine business here. Test the soil before buying",
    "junk: ": "City records mention junk, scrap or stored vehicles here. Test the soil before buying",
    "paint booth: ": "The city has an old spray paint booth on record here. Test the soil for solvents before buying",
}


def load(path: Path = CONFIG) -> dict[str, str]:
    """TLID -> what the records say."""
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as src:
        for r in csv.DictReader(src):
            tlid = r["tlid"].rstrip()
            if tlid in out or not r["saw"].strip():
                raise ValueError(f"{path.name}: {tlid!r} stands twice or says nothing seen")
            out[tlid] = r["saw"].strip()
    return out


def _words(saw: str) -> str:
    for start, words in KINDS.items():
        if saw.startswith(start):
            return f"{words}: {saw.removeprefix(start)}"
    return f"{WORDS}: {saw}"


def run(frame: Any, lots: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with the note on every row of ``lots`` that is not RED, and those lots."""
    from flats.ingest.window_check import noted

    if not len(frame):
        return frame, []
    tlids = frame["TLID"].astype(str).str.rstrip()
    at = frame.index[(frame["colour"] != "red") & tlids.isin(set(lots))]
    notes = {i: (REASON, _words(lots[tlids[i]])) for i in at}
    return noted(frame, notes, FLAG), sorted({tlids[i] for i in at})
