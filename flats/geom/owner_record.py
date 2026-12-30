"""Who owns the lot, by the region's public tax lot layer (FOLLOWUPS 397).

Our lot table's roll is a copy, and a map outline of a school or a park never
asks who owns the land. The region's layer carries the assessor's owner of
record. ``flats/config/owner_records.csv`` holds what it says of the lots
where that matters -- the owner's KIND, never a name -- and this module asks
it four questions (``flats/config/owner_records.yaml`` holds the rules):

* :func:`lift`: does the record take a RED away that the roll or an outline
  put on the lot? The lot then goes to the scan, and where the two still
  disagree it is held YELLOW. Never straight to a colour;
* :func:`campus`: is the lot a school's or hospital's own campus? It is RED;
* :func:`not_private`: does the record say an association, a public body, or
  a school, hospital, utility or railroad owns a lot nothing else made RED?
  It is held YELLOW, built on or not; a public body's building in use is RED
  by name before that (``roll_red.yaml`` ``public_use``). Let off: an
  institution's ordinary lot it pays tax on (:func:`ordinary`). A housing
  authority's lot is held too, built or bare (Steph 2026-11-18);
* :func:`case_site`: does the lot lie inside its school's or hospital's own
  land use site, by the city's case map (``case_site_lots.csv``, FOLLOWUPS
  609)? It is held YELLOW, an ordinary taxed lot too: the site may not take
  four homes without a review.

A lot the list lacks is answered as before. The rules are coordinator calls,
rulings.yaml 2026-12-23-owner-of-record-before-red and
2026-12-24-institution-owner-of-record, and for public buildings Steph's,
2026-12-24-public-building-in-use-red.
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
#: The institutions Steph ruled RED by use (2026-10-06): their owner's name
#: alone holds a lot. ``hold.institutions`` says how each is read.
INSTITUTIONS = ("public_school", "public_utility", "school", "hospital", "utility", "railroad")
#: The kinds the list holds. An unknown owner, or any other institution's (a
#: church, a charity, a club), changes no answer and is not listed.
LISTED = (PRIVATE, HOUSING, ASSOCIATION, PUBLIC, *INSTITUTIONS)
FIELDS = ("county", "tlid", "kind", "value", "address", "area_sqft", "class")
#: The case-site list's columns, and the kinds of site it may hold.
CASE_FIELDS = ("county", "tlid", "site", "case", "lots", "share")
CASE_KINDS = ("school", "hospital", "church_school", "church")

#: What :func:`lift` answers: scan the lot, or scan it and hold it YELLOW.
SCREEN = "screen"
OUTLINE = "outline"

#: The holds' reasons and flags.
OUTLINE_OWNER_DISAGREE = "OUTLINE_OWNER_DISAGREE"
OUTLINE_FLAG = "LOT-OUTLINE-OWNER-DISAGREE"
OWNER_NOT_PRIVATE = "OWNER_NOT_PRIVATE"
NOT_PRIVATE_FLAG = "LOT-OWNER-NOT-PRIVATE"
INSTITUTION_OWNS_LOT = "INSTITUTION_OWNS_LOT"
INSTITUTION_FLAG = "LOT-OWNER-INSTITUTION"
LOT_IN_INSTITUTION_SITE = "LOT_IN_INSTITUTION_SITE"
SITE_FLAG = "LOT-IN-INSTITUTION-SITE"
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
class Institution:
    """How one kind of institution's lot is read: the owner's plain words,
    whether an ordinary lot it pays tax on is let off, and whether its
    untaxed land in a campus zone is RED."""

    words: str
    ordinary: bool
    campus: bool


@dataclass(frozen=True)
class CaseSites:
    """The lots inside their owner's own land use site: the zones where such
    a site needs a conditional use, the names that are a church's, per kind of
    site held the owner's plain words, and ``(county, parcel number)`` ->
    ``(kind, the case's label)``."""

    zones: re.Pattern[str]
    church: re.Pattern[str]
    held: Mapping[str, str]
    retrieved: str
    lots: Mapping[Key, tuple[str, str]] = field(default_factory=dict, compare=False)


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
    unmeasured: frozenset[str]
    institutions: Mapping[str, Institution]
    untaxed_shown: frozenset[str]
    campus_zones: Mapping[str, frozenset[str]]
    retrieved: str
    case_sites: CaseSites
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
def read_sites(path: Path) -> Mapping[Key, tuple[str, str]]:
    """``(county, parcel number)`` -> ``(kind of site, case label)``."""
    with path.open(encoding="utf-8", newline="") as fh:
        return {(r["county"], r["tlid"].rstrip()): (r["site"], r["case"]) for r in csv.DictReader(fh)}


def _case_sites(body: Mapping[str, Any], folder: Path) -> CaseSites:
    if unknown := set(body["held"]) - set(CASE_KINDS):
        raise ValueError(f"case_sites: {sorted(unknown)} is no kind of site")
    return CaseSites(
        zones=re.compile(body["zones"]), church=re.compile(body["church_names"]), held=dict(body["held"]),
        retrieved=str(body["retrieved"]), lots=read_sites(folder / body["list"]),
    )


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
        unmeasured=frozenset(holds["unmeasured"]),
        institutions={kind: Institution(**body) for kind, body in holds["institutions"].items()},
        untaxed_shown=frozenset(holds["untaxed_shown"]),
        campus_zones=roll.load_rules().tier("public_owner").campus_zones,
        retrieved=str(doc["retrieved"]),
        case_sites=_case_sites(holds["case_sites"], path.parent),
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


def in_campus_zone(row: Mapping[str, Any], rules: Rules) -> bool:
    """The lot stands in a zone its city drew for a campus."""
    return str(row.get("zone") or "").strip() in rules.campus_zones.get(str(row.get("jurisdiction") or ""), frozenset())


def ordinary(row: Mapping[str, Any], rules: Rules) -> bool:
    """An institution's lot the roll shows is an ordinary one: the county
    taxes it, it is a home or bare land, and it is in no campus zone. Where
    the county's roll never shows an untaxed lot, nothing is shown."""
    return (
        str(row.get("county") or "") in rules.untaxed_shown
        and roll.taxed(row)
        and bool(rules.outline_classes.match(roll.property_code(row)))
        and not in_campus_zone(row, rules)
    )


def _record(row: Mapping[str, Any], rules: Rules) -> Record | None:
    return rules.records.get((str(row.get("county") or ""), str(row.get("tlid") or "").rstrip()))


def campus(row: Mapping[str, Any], rules: Rules) -> dict[str, Any] | None:
    """The reading that makes a school's or hospital's own campus RED, or
    None: it owns the lot, the county does not tax it, and it stands in a
    campus zone. The columns are the map reading's (``institutional``)."""
    record = _record(row, rules)
    if not rules.hold or record is None or (who := rules.institutions.get(record.kind)) is None or not who.campus:
        return None
    untaxed = str(row.get("county") or "") in rules.untaxed_shown and roll.untaxed(row)
    if not untaxed or not in_campus_zone(row, rules):
        return None
    return {
        "category": "hospital" if record.kind == "hospital" else "school",
        "share": 1.0,
        "source": f"the region's tax lot layer, {rules.retrieved}: {who.words} owns the lot, "
        f"the county does not tax it, and it is zoned {str(row.get('zone')).strip()}, a campus zone",
        "name": None,
    }


def unmeasured(record: Record, row: Mapping[str, Any], rules: Rules) -> bool:
    """A public body's untaxed lot on a roll that measures public buildings,
    and measures none here: a footprint there may be a water tank's
    (FOLLOWUPS 506)."""
    return (
        record.kind == PUBLIC
        and str(row.get("county") or "") in rules.unmeasured
        and roll.untaxed(row)
        and not (roll._number(row.get("BLDGSQFT")) or 0) > 0
    )


def not_private(row: Mapping[str, Any], rules: Rules) -> tuple[str, str] | None:
    """``(kind, why)`` where the record says the lot is not a private owner's
    to sell: an association's, an institution's that is not :func:`ordinary`,
    a public body's, or a housing authority's. ``row`` is the lot
    table's, with the footprint map's area where that was read
    (:data:`flats.geom.roll.FOOTPRINT_FIELD`)."""
    record = _record(row, rules)
    if not rules.hold or record is None:
        return None
    said = f"the region's tax lot layer, {rules.retrieved}"
    if record.kind == ASSOCIATION:
        return ASSOCIATION, f"{said}: a homeowners' or condominium association owns the lot"
    if (who := rules.institutions.get(record.kind)) is not None:
        if who.ordinary and ordinary(row, rules):
            return None
        return record.kind, f"{said}: {who.words} owns the lot, and nothing shows it is an ordinary home or bare lot the owner pays tax on"
    if record.kind == HOUSING:
        return HOUSING, f"{said}: a housing authority owns the lot"
    if record.kind != PUBLIC:
        return None
    if unmeasured(record, row, rules):
        return record.kind, f"{said}: a public body owns the lot, and the roll values an improvement but measures no building on it: it may be a tank or a yard"
    code = roll.property_code(row)
    if not roll.vacant_class(code) and (rules.built.match(code) or roll.improved(row)):
        return record.kind, f"{said}: a public body owns the lot, a building stands on it, and nothing read shows whether that building is in use"
    return record.kind, f"{said}: a public body owns the lot, and the roll shows no building on it"


def case_site(row: Mapping[str, Any], rules: Rules) -> str | None:
    """Why the lot is held where it lies inside its owner's own land use site
    in a zone where that owner needs a conditional use, or None."""
    sites = rules.case_sites
    found = sites.lots.get((str(row.get("county") or ""), str(row.get("tlid") or "").rstrip()))
    if not rules.hold or found is None or found[0] not in sites.held or not sites.zones.match(str(row.get("zone") or "").strip()):
        return None
    kind, case = found
    return (
        f"{sites.held[kind]} owns the lot, and the city's case map, {sites.retrieved}, draws it inside the owner's own site ({case}): "
        "four homes there need a review, unless the lot can be taken out of the site, and nobody has read whether it can"
    )
