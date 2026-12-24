"""Who owns the lot, by the region's public tax lot layer (FOLLOWUPS 397).

Our lot table's roll is a copy, and a map outline of a school or a park never
asks who owns the land. The region's layer carries the assessor's owner of
record. ``flats/config/owner_records.csv`` holds what it says of the lots
where that matters -- the owner's KIND, never a name -- and this module asks
it two questions (``flats/config/owner_records.yaml`` holds the rules):

* :func:`lift`: does the record take a RED away that the roll or an outline
  put on the lot? The lot then goes to the scan, and where the two still
  disagree it is held YELLOW. Never straight to a colour;
* :func:`not_private`: does the record say an association or a public body
  owns a lot nothing else made RED? It is held YELLOW.

A lot the list lacks is answered as before. The rules are a coordinator call,
rulings.yaml 2026-12-23-owner-of-record-before-red.
"""

from __future__ import annotations

import csv
import functools
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import yaml

from flats.geom import roll

CONFIG = Path(__file__).resolve().parents[1] / "config" / "owner_records.yaml"
PRIVATE = "private"
UNKNOWN = "unknown"
HOUSING = "housing_authority"
ASSOCIATION = "association"
PUBLIC = "public"
#: The kinds the list holds. An unknown owner, or an institution's (a church,
#: a college, a utility), changes no answer and is not listed.
LISTED = (PRIVATE, HOUSING, ASSOCIATION, PUBLIC)
FIELDS = ("county", "tlid", "kind", "value", "address", "area_sqft", "class")

#: What :func:`lift` answers: scan the lot, or scan it and hold it YELLOW.
SCREEN = "screen"
OUTLINE = "outline"

#: The holds' reasons and flags.
OUTLINE_OWNER_DISAGREE = "OUTLINE_OWNER_DISAGREE"
OUTLINE_FLAG = "LOT-OUTLINE-OWNER-DISAGREE"
OWNER_NOT_PRIVATE = "OWNER_NOT_PRIVATE"
NOT_PRIVATE_FLAG = "LOT-OWNER-NOT-PRIVATE"
HOUSING_AUTHORITY_LAND = "HOUSING_AUTHORITY_LAND"
HOUSING_FLAG = "OWNER-HOUSING-AUTHORITY"

Key = tuple[str, str]


@dataclass(frozen=True)
class Record:
    """One lot's record: the owner's kind, the value, whether it has a street
    address, its area and our roll's property class."""

    kind: str
    value: float = 0.0
    address: bool = False
    area: float = 0.0
    code: str = ""


@dataclass(frozen=True)
class Rules:
    kinds: tuple[tuple[str, tuple[re.Pattern[str], ...], tuple[re.Pattern[str], ...]], ...]
    retired: re.Pattern[str]
    value_per_sqft: float
    screened: frozenset[str]
    condo_lots: re.Pattern[str]
    outlines: frozenset[str]
    outline_classes: re.Pattern[str]
    housing: frozenset[str]
    hold: bool
    built: re.Pattern[str]
    retrieved: str
    records: Mapping[Key, Record] = field(default_factory=dict, compare=False)


@functools.lru_cache(maxsize=4)
def read_list(path: Path) -> Mapping[Key, Record]:
    """``(county, parcel number)`` -> :class:`Record`. Parcel numbers hold
    spaces: a row is read whole, never split on them."""
    with path.open(encoding="utf-8", newline="") as fh:
        return {
            (r["county"], r["tlid"].rstrip()): Record(
                r["kind"], float(r["value"] or 0), r["address"] == "yes", float(r["area_sqft"] or 0), r["class"]
            )
            for r in csv.DictReader(fh)
        }


@functools.lru_cache(maxsize=4)
def load_rules(path: Path = CONFIG) -> Rules:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    lifts, holds, never = doc["lift"], doc["hold"], doc.get("not_kinds") or {}
    return Rules(
        kinds=tuple(
            (kind, tuple(re.compile(p) for p in patterns), tuple(re.compile(p) for p in never.get(kind, ())))
            for kind, patterns in doc["kinds"].items()
        ),
        retired=re.compile(doc["retired"]),
        value_per_sqft=float(lifts["value_per_sqft"]),
        screened=frozenset(lifts["screened"]),
        condo_lots=re.compile(lifts["condo_lots"]),
        outlines=frozenset(lifts["outlines"]),
        outline_classes=re.compile(lifts["outline_classes"]),
        housing=frozenset(lifts["housing_authority"]),
        hold=bool(holds["enabled"]),
        built=re.compile(holds["built"]),
        retrieved=str(doc["retrieved"]),
        records=read_list(path.parent / doc["list"]),
    )


def kind_of(owner: Any, rules: Rules, legal: Any = "") -> str:
    """The kind of owner a name is. ``legal`` is the parcel's description: a
    parcel the county has retired has an ``unknown`` one."""
    if rules.retired.search(str(legal or "").upper()):
        return UNKNOWN
    name = re.sub(r"\s+", " ", str(owner or "")).strip().upper()
    for kind, patterns, never in rules.kinds:
        if any(p.search(name) for p in patterns) and not any(p.search(name) for p in never):
            return kind
    return PRIVATE


def worth(record: Record, rules: Rules) -> bool:
    """The record shows the land is worth something: a value at a street
    address, or one no token value reaches."""
    if record.value <= 0:
        return False
    return record.address or (record.area > 0 and record.value / record.area >= rules.value_per_sqft)


def lift(category: Any, county: Any, tlid: Any, rules: Rules) -> str | None:
    """What the record makes of the RED ``category`` (a map category, or a
    roll tier's ``roll_...``) puts on the lot: None, the RED stands;
    :data:`SCREEN`, scan it; :data:`OUTLINE` or :data:`HOUSING`, scan it and
    hold it YELLOW."""
    tlid = str(tlid).rstrip()
    record = rules.records.get((str(county), tlid))
    if record is None or roll.tract_number(tlid):
        return None
    if record.kind == HOUSING:
        return HOUSING if category in rules.housing else None
    if record.kind != PRIVATE or not worth(record, rules):
        return None
    if category in rules.outlines:
        return OUTLINE if rules.outline_classes.match(record.code) else None
    if category not in rules.screened:
        return None
    if category == "roll_condo_common" and rules.condo_lots.match(re.sub(r"\s+", "", tlid)[-5:]):
        return None
    return SCREEN


def not_private(row: Mapping[str, Any], rules: Rules) -> tuple[str, str] | None:
    """``(kind, why)`` where the record says the lot is not a private owner's
    to sell: an association's, or a public body's or housing authority's bare
    land. ``row`` is the lot table's, with the footprint map's area where that
    was read (:data:`flats.geom.roll.FOOTPRINT_FIELD`)."""
    record = rules.records.get((str(row.get("county") or ""), str(row.get("tlid") or "").rstrip()))
    if not rules.hold or record is None:
        return None
    said = f"the region's tax lot layer, {rules.retrieved}"
    if record.kind == ASSOCIATION:
        return ASSOCIATION, f"{said}: a homeowners' or condominium association owns the lot"
    if record.kind not in (PUBLIC, HOUSING):
        return None
    code = roll.property_code(row)
    if not roll.vacant_class(code) and (rules.built.match(code) or roll.improved(row)):
        return None
    who = "a housing authority" if record.kind == HOUSING else "a public body"
    return record.kind, f"{said}: {who} owns the lot, and the roll shows no building on it"
