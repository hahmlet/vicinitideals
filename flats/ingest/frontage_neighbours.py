"""Portland's 90 ft of street for a deep site, answered lot by lot (FOLLOWUPS 605).

On Map 120-2 a site over 160 ft deep may take no new homes unless it has 90 ft
of frontage on a street (PCC 33.120.206.C.1,
``or/multnomah/portland/33.120/33.120.206.txt#L10-L11``). C.2.b lets it through
only when *all* of the lots that share a side lot line with it are zoned other
than multi-dwelling, meet their zone's minimum density, or hold three homes
(``#L15-L18``).

``flats/config/pdx_frontage_neighbours.csv`` holds each lot that rule was open on,
read one by one on 2026-12-30 (homes counted from the county's and the city's
building units, never addresses; every side neighbour asked):

* ``met``: every side neighbour passes, or the lot has the 90 ft on one street by
  itself. The rule asks nothing more of it, and the other checks set its colour;
* ``open``: a side neighbour fails, taking the whole lot as the site, or nobody can
  tell. The city has not settled what counts as the site, so the lot is YELLOW and
  says so (:func:`flats.ingest.holds.unsettled`), never RED on this rule
  (rulings.yaml ``2026-12-30-portland-90-ft-frontage-yellow-coordinator-call``).

A lot not on the list is not answered: it is held YELLOW on the open fact.
``scripts/flats_frontage_neighbours.py`` finds the plainest failing neighbour alone and
does not write this file.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

FACT = "pdx_site_frontage_neighbour_exception"
SERVES = "or/multnomah/portland"
RECORDS = Path(__file__).resolve().parents[1] / "config" / "pdx_frontage_neighbours.csv"

#: Table 120-4's minimum density, square feet of site for each home
#: (``or/multnomah/portland/33.120/33.120.206.txt#L37-L41``).
SQFT_PER_HOME = {"RM1": 2500, "RM2": 1450, "RM3": 1000, "RM4": 1000, "RX": 500, "RMP": 1875}

#: One house is short of the minimum by two homes at least before it is read as
#: short: a tree kept may take one home off a minimum of up to seven
#: (Table 120-7, ``or/multnomah/portland/33.120/33.120.213.txt#L24-L28``).
LEAST = 3


@dataclass(frozen=True)
class Neighbour:
    tlid: str
    zone: str
    sqft: float
    homes: int

    @property
    def minimum(self) -> int:
        """The homes its zone asks of it, rounded as 33.930.020 says: two
        decimals kept, .50 and over up
        (``or/multnomah/portland/33.930/33.930.020.txt#L9-L12``)."""
        share = math.floor(self.sqft / SQFT_PER_HOME[self.zone] * 100) / 100
        return math.floor(share + 0.5)

    @property
    def fails(self) -> bool:
        """It meets none of C.2.b's three tests, with room to spare."""
        if self.zone not in SQFT_PER_HOME or self.homes not in (0, 1):
            return False
        return self.minimum >= (1 if self.homes == 0 else LEAST)


MET, OPEN = ANSWERS = ("met", "open")


@dataclass(frozen=True)
class Lot:
    answer: str
    why: str


@lru_cache(maxsize=1)
def records(path: Path = RECORDS) -> Mapping[str, Lot]:
    out: dict[str, Lot] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["answer"] not in ANSWERS or not r["why"] or r["tlid"] in out:
                raise ValueError(f"{path.name}: {r['tlid']} stands twice, says no reason, or has the answer {r['answer']!r}")
            out[r["tlid"]] = Lot(r["answer"], r["why"])
    return out


def still_open() -> frozenset[str]:
    """The lots the rule may still stop."""
    return frozenset(t for t, lot in records().items() if lot.answer == OPEN)


def met(layer_id: str | None, tlid: Any) -> bool:
    """Whether this lot was read and the 90 ft rule asks nothing more of it."""
    if layer_id != SERVES:
        return False
    got = records().get(str(tlid or "").rstrip())
    return got is not None and got.answer == MET
