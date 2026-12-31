"""Is a lot labelled ``vacant`` really vacant, and do nearby land sales back its price?

FOLLOWUPS 550. A LABEL, never a colour. Steph 2026-12-27
(``2026-12-27-vacant-means-no-economic-value``, flats/config/rulings.yaml):
vacant means nothing on the lot is worth paying for. Bare ground, a parking
lot, a storage yard and a derelict shed are vacant; a useful building, homes
being built, and a playground or park in use are not.

:mod:`flats.ingest.occupancy` says ``vacant`` where the footprint map draws no
building and the roll values none. That map misses what was built, split off
or paved since it was drawn. :func:`judge` reads later evidence (the newest
tax roll, permits, demolitions, a photo someone read) and answers one of three:

* ``vacant`` -- the later evidence agrees;
* ``not_vacant`` -- something useful stands there or is being built;
* ``vacant_unconfirmed`` -- it cannot be told from what is held.

:func:`nearby` prices a lot from land sales near it (bare lots, and houses
bought to be torn down). It stands BESIDE the county's value. On 197 vacant
lots sold in 2025 neither figure clearly beat the other (both typically off by
about 40 percent), but where the two agree the county's value is much closer.
The one place it can take the place of the county's figure is a parking lot, where
many county values run far too low, and only where it is the higher (FOLLOWUPS 620).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

STATUSES = ("vacant", "vacant_unconfirmed", "not_vacant")

STATUS_SHORT = {
    "vacant": "Vacant",
    "vacant_unconfirmed": "Vacant, not confirmed",
    "not_vacant": "Not vacant after all",
}

STATUS_WORDS = {
    "vacant": "Vacant: nothing on it worth paying for (bare ground, a parking lot, a storage yard or a derelict shed)",
    "vacant_unconfirmed": "Vacant, not confirmed: the building map shows nothing here, but that could not be confirmed",
    "not_vacant": "Not vacant: the building map shows nothing here, but newer records or a photo show something useful",
}

REASON_WORDS = {
    "photo": "read off an aerial photo",
    "records_agree": "the newest tax roll, permits and building map all show nothing useful on it",
    "roll_building": "the newest tax roll shows a building",
    "permit": "a permit for new homes was issued here",
    "permit_other": "a permit for a new building was issued here",
    "playground": "a playground covers part of it",
    "building_over_line": "part of a building stands over the lot line",
    "old_building_on_roll": "the tax roll still describes an old building it values at nothing; it may be gone",
    "split_since": "the lot was split off after the building map was drawn, so a new house may stand here",
    "sale_like_a_house": "it last sold for the price of a house, so one may stand here",
    "cannot_tell": "the aerial photo does not settle it",
    "not_checked": "not checked against newer records yet",
}

#: A roll building value at or under this is paving, fences or a shed
#: (flats.ingest.occupancy.VACANT_BLDGVAL).
MINOR_VALUE = 20_000.0
#: A new-home permit older than this and still no building on the roll is not
#: evidence of a building. YYYYMM.
PERMIT_SINCE = 202301
#: A footprint piece this big that occupancy left to the neighbour (under a
#: fifth of the building) is still a building over the line, not map drift.
OVERLAP_SQFT = 600.0
#: A sale this big, this recent and this far above the county's value looks like a finished house.
HOUSE_PRICE = 400_000.0
HOUSE_SALE_SINCE = 202401
#: Roll property classes for land that serves another property beside it
#: (Multnomah 211, Washington 221): nearly always its car park.
ACCESSORY_CODES = {"multnomah": "211", "washington": "221"}
#: Multnomah "improved commercial" with no building on the roll: the improvement is paving.
PAVED_CODES = {"multnomah": "201"}
PARKING_SHARE = 0.4

#: A photo reading -> (status, parking).
PHOTO_READINGS = {
    "bare": ("vacant", False),
    "parking": ("vacant", True),
    "yard": ("vacant", True),
    "in_use": ("not_vacant", False),
    "built": ("not_vacant", False),
    "being_built": ("not_vacant", False),
    "cannot_tell": ("vacant_unconfirmed", False),
}


@dataclass(frozen=True)
class Judgement:
    status: str
    reason: str
    #: A paved lot or yard: the county's value is not to be trusted here.
    parking: bool = False
    #: Serves the building beside it (a church's or shop's car park).
    next_door: bool = False


def _num(value: Any) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return 0.0
    return out if math.isfinite(out) else 0.0


def judge(county: str, evidence: Mapping[str, Any] | None, photo: Mapping[str, Any] | None = None) -> Judgement:
    """The answer for one lot occupancy calls vacant. ``evidence`` is a row of
    ``data/flats/vacant/evidence_*.csv.gz``; ``photo`` a row of
    ``photo_reads.csv``, which wins over the records."""
    e = evidence or {}
    code = str(e.get("prop_code") or "").split(".")[0]
    minor = _num(e.get("roll_building"))
    accessory = bool(code) and code == ACCESSORY_CODES.get(county)
    parking = (
        accessory
        or (bool(code) and code == PAVED_CODES.get(county))
        or _num(e.get("parking_share")) >= PARKING_SHARE
        or (0 < minor <= MINOR_VALUE and code.startswith("2"))
    )
    next_door = accessory or (_num(e.get("parking_share")) >= PARKING_SHARE and _num(e.get("parking_beyond")) >= 0.2)
    if photo:
        status, paved = PHOTO_READINGS[str(photo["reading"])]
        reason = "cannot_tell" if status == "vacant_unconfirmed" else "photo"
        return Judgement(status, reason, paved, paved and str(photo.get("next_door") or "") == "1")
    if evidence is None:
        return Judgement("vacant_unconfirmed", "not_checked")

    permit, gone = _num(e.get("permit")), _num(e.get("demolished"))
    if permit >= PERMIT_SINCE and permit >= gone:
        return Judgement("not_vacant", "permit")
    year, size = _num(e.get("year_built")), _num(e.get("building_sqft"))
    year = year if 1800 <= year <= 2100 else 0.0
    if gone < max(year * 100, 201801):  # no demolition since the building went up
        if minor > MINOR_VALUE or (minor > 0 and size > 0) or (size > 0 and (year == 0 or year >= 2020)):
            return Judgement("not_vacant", "roll_building")
        if size > 0 or year > 0:
            return Judgement("vacant_unconfirmed", "old_building_on_roll", parking, next_door)
    if _num(e.get("playground_share")) >= 0.2:
        return Judgement("not_vacant", "playground")
    if _num(e.get("overlap_sqft")) >= OVERLAP_SQFT and gone == 0:
        return Judgement("vacant_unconfirmed", "building_over_line", parking, next_door)
    if str(e.get("split") or "") == "1":
        return Judgement("vacant_unconfirmed", "split_since", parking, next_door)
    price = _num(e.get("sale_price"))
    if (
        code.startswith("1")
        and _num(e.get("sale_ym")) >= HOUSE_SALE_SINCE
        and price > HOUSE_PRICE
        and price >= 2 * _num(e.get("roll_total"))
    ):
        return Judgement("vacant_unconfirmed", "sale_like_a_house", parking, next_door)
    return Judgement("vacant", "records_agree", parking, next_door)


# --- the price from nearby land sales ---------------------------------------------

#: Tuned on the vacant lots sold 2022-2024, tested on those sold in 2025.
NEAREST = 8
SIZE_POWER = 0.5
MONTHS_BACK = 72
MIN_SALES = 5
MAX_MILES = 3.0
#: Eight sales in ten fell between these multiples of the figure (2022-2024
#: vacant sales); on the 2025 ones, 81 percent did. Wide, and honestly so.
RANGE_LOW, RANGE_HIGH = 0.4, 3.5
#: The two figures agree when neither is more than about 1.35 times the other.
AGREE_LOG = 0.3
FEET_PER_MILE = 5280.0

_MULTI = re.compile(r"^(?:RM|RH|A-|R-?24|R-?25|MDR|HDR|MUR|RMA|RMB|R-?1$|R-?2$)")
_COMMERCIAL = re.compile(r"^(?:C|SC|M|TC|NC|GC)")


def zone_class(zone: Any) -> int:
    """0 houses, 1 apartments, 2 commercial or mixed: a coarse likeness for picking sales."""
    text = str(zone or "").upper()
    if _MULTI.match(text):
        return 1
    return 2 if _COMMERCIAL.match(text) else 0


@dataclass(frozen=True)
class Sale:
    x: float
    y: float
    area_sqft: float
    price: float
    ym: int
    zone_class: int
    #: ``county|tlid`` of the lot that sold; a lot never prices itself.
    lot: str = ""


@dataclass(frozen=True)
class Nearby:
    amount: float
    low: float
    high: float
    count: int
    miles: float
    #: The newest sale used, ``YYYY-MM``.
    as_of: str


def _months(ym: int) -> int:
    return ym // 100 * 12 + ym % 100


def nearby(
    x: float, y: float, area_sqft: float, zone: Any, sales: Sequence[Sale], *, as_of_ym: int, lot: str = ""
) -> Nearby | None:
    """The price land sales near this lot point to, or ``None`` when too few
    are near enough. ``sales`` are one county's; coordinates are EPSG:2913 feet."""
    if not area_sqft or area_sqft <= 0:
        return None
    mine, cls = math.log(area_sqft), zone_class(zone)
    now = _months(as_of_ym)
    ranked = []
    for s in sales:
        if s.lot and s.lot == lot or not 0 <= now - _months(s.ym) <= MONTHS_BACK:
            continue
        miles = math.hypot(s.x - x, s.y - y) / FEET_PER_MILE
        size = math.log(s.area_sqft)
        ranked.append((miles + abs(size - mine) + (0.5 if s.zone_class != cls else 0.0), miles, size, s))
    ranked.sort(key=lambda r: r[0])
    used = ranked[:NEAREST]
    if len(used) < MIN_SALES:
        return None
    distances = sorted(r[1] for r in used)
    middle = (distances[(len(used) - 1) // 2] + distances[len(used) // 2]) / 2
    if middle > MAX_MILES:
        return None
    priced = sorted((math.log(s.price) + SIZE_POWER * (mine - size), 1 / (0.3 + far)) for far, _m, size, s in used)
    half, run = sum(w for _v, w in priced) / 2, 0.0
    amount = math.exp(priced[-1][0])
    for value, weight in priced:
        run += weight
        if run >= half:
            amount = math.exp(value)
            break
    newest = max(r[3].ym for r in used)
    return Nearby(
        amount, amount * RANGE_LOW, amount * RANGE_HIGH, len(used), middle, f"{newest // 100}-{newest % 100:02d}"
    )


def agrees(county_value: Any, figure: Any) -> bool | None:
    """Do the county's value and the nearby-sales figure agree? ``None`` when either is missing."""
    a, b = _num(county_value), _num(figure)
    return None if a <= 0 or b <= 0 else abs(math.log(a / b)) <= AGREE_LOG
