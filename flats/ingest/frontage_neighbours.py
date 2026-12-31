"""The side neighbour that takes away Portland's 90 ft frontage exception (FOLLOWUPS 605).

On Map 120-2 a site over 160 ft deep may take no new homes unless it has 90 ft
of frontage on a street (PCC 33.120.206.C.1,
``or/multnomah/portland/33.120/33.120.206.txt#L10-L11``). C.2.b lets it through
only when *all* of the lots that share a side lot line with it are zoned other
than multi-dwelling, meet their zone's minimum density, or hold three homes
(``#L15-L18``). So one side neighbour that does none of the three settles it:
the site has no exception.

``flats/config/pdx_frontage_neighbours.csv`` names that neighbour for each lot
where the county roll shows one plainly: multi-dwelling land that is vacant, or
that holds one house where the zone asks for three homes or more. Its zone,
mapped area and home count are stored and the minimum is worked out here.
Nothing is stored for a lot whose side neighbours are apartments, a duplex, or
unread: that lot stays held YELLOW, and no lot is ever let through by this file.

Written by ``scripts/flats_frontage_neighbours.py``.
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


@lru_cache(maxsize=1)
def records(path: Path = RECORDS) -> Mapping[str, Neighbour]:
    with path.open(encoding="utf-8", newline="") as fh:
        return {
            r["tlid"]: Neighbour(r["neighbour"], r["zone"], float(r["sqft"]), int(r["homes"]))
            for r in csv.DictReader(fh)
        }


def refused(layer_id: str | None, tlid: Any) -> bool:
    """Whether a side neighbour on the record takes the exception from this lot."""
    if layer_id != SERVES:
        return False
    got = records().get(str(tlid or "").rstrip())
    return got is not None and got.fails
