"""Past car work in the city's or the state's records: a note, never a colour (FOLLOWUPS 638).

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
#: A row that starts so was seen, not found in the records: a yard at work, whose colour Steph is asked (621).
YARD = "yard: "
YARD_WORDS = "A building or machine yard works here. Test the soil before buying"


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
    return f"{YARD_WORDS}: {saw.removeprefix(YARD)}" if saw.startswith(YARD) else f"{WORDS}: {saw}"


def run(frame: Any, lots: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with the note on every row of ``lots`` that is not RED, and those lots."""
    from flats.ingest.window_check import noted

    if not len(frame):
        return frame, []
    tlids = frame["TLID"].astype(str).str.rstrip()
    at = frame.index[(frame["colour"] != "red") & tlids.isin(set(lots))]
    notes = {i: (REASON, _words(lots[tlids[i]])) for i in at}
    return noted(frame, notes, FLAG), sorted({tlids[i] for i in at})
