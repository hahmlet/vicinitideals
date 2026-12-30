"""New homes the city's permits show on a lot: built, going up, or applied for.

FOLLOWUPS 635. A NOTE and a filter, never a colour: a building on the lot does
not take it off GREEN (``2026-10-14-existing-buildings-stay-green``), and homes
built or going up are not "vacant"
(``2026-12-27-vacant-means-no-economic-value``). The county roll, the building
map and the photos are all older than the newest permits, so a lot shown as empty
and cheap can hold a finished apartment house.

:func:`portland` and :func:`oregon_city` turn one row of a city's public permit
map into a :class:`Permit`. No applicant, builder or owner is kept. :func:`settle`
picks the lot a permit belongs to; :func:`summarise` makes one row per lot; and
:func:`note` says it in words. ``scripts/flats_new_home_permits.py`` fetches the
dated copies in ``data/flats/new_homes`` and loads them onto a county copy.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

BUILT, GOING_UP, APPLIED = "built", "going_up", "applied"
#: Furthest along first: a lot's own stage is its furthest-along permit's.
STAGES = (BUILT, GOING_UP, APPLIED)
STAGE_SHORT = {
    BUILT: "New homes built",
    GOING_UP: "New homes going up",
    APPLIED: "New homes applied for",
}
#: ``homes``: a new main building with homes. ``backyard``: a second small home
#: beside or inside a house. ``other``: a new main building with none.
KINDS = ("homes", "backyard", "other")
_SHORT_OF_KIND = {
    "homes": "New homes",
    "backyard": "New backyard home",
    "other": "New building",
}
_SHORT_STAGE = {BUILT: "built", GOING_UP: "going up", APPLIED: "applied for"}

SINCE = date(2019, 1, 1)
#: A finished permit asked for before this is an old building's paperwork closed
#: late (2012-144528 closed in 2023, on the county roll since 2014).
ASKED_SINCE = date(2016, 1, 1)
#: Our clearest aerial photos are from summer 2024; anything that moved after
#: this is likely newer than what the page shows.
PHOTOS_FROM = date(2024, 7, 1)

#: The Lots page filter: what each choice keeps, in words.
FILTERS = {
    "without": "Leave out built, going up and applied for",
    "not_started": "Leave out built and going up",
    "only": "Only lots with new homes",
}

#: What somebody who read a match can say. ``not_new``: no new home or building at all.
READ_RIGHT, READ_WRONG_LOT, READ_NOT_NEW = "right", "wrong_lot", "not_new"
READ_VERDICTS = (READ_RIGHT, READ_WRONG_LOT, READ_NOT_NEW)


@dataclass(frozen=True)
class Permit:
    city: str
    permit: str
    kind: str
    stage: str
    homes: int | None
    applied: str
    issued: str
    finished: str
    #: The lot number the permit carries, as our own TLIDs are written; "" where it carries none.
    map_lot: str
    address: str
    x: float | None
    y: float | None
    #: The point stands on the building itself, not in the middle of the lot.
    on_building: bool
    #: The city's own words for the kind of building and where the permit stands.
    type: str
    status: str
    #: Where the city first filed it, when a later revision moved it (a lot
    #: divided since, or an address given out); "" otherwise.
    was_lot: str = ""
    was_address: str = ""

    @property
    def on(self) -> str:
        """The day of the permit's own stage: finished, issued or applied for."""
        return {BUILT: self.finished, GOING_UP: self.issued, APPLIED: self.applied}[self.stage] or self.applied


COLUMNS = tuple(Permit.__dataclass_fields__)


def as_row(p: Permit) -> dict[str, Any]:
    row = asdict(p)
    row["on_building"] = "1" if p.on_building else ""
    return {k: "" if v is None else v for k, v in row.items()}


def from_row(row: Mapping[str, str]) -> Permit:
    data: dict[str, Any] = {k: row.get(k, "") for k in COLUMNS}
    data["homes"] = int(row["homes"]) if row["homes"] else None
    data["x"], data["y"] = (float(row[k]) if row[k] else None for k in ("x", "y"))
    data["on_building"] = row["on_building"] == "1"
    return Permit(**data)


def _day(ms: Any) -> str:
    """ArcGIS milliseconds as ``YYYY-MM-DD``; negative ones (before 1970) too."""
    if ms in (None, ""):
        return ""
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=float(ms))).date().isoformat()


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


# --- where a permit is ------------------------------------------------------------

_STREET_TYPES = {
    "AV": "AVE", "AVENUE": "AVE", "STREET": "ST", "DRIVE": "DR", "ROAD": "RD", "COURT": "CT", "PLACE": "PL",
    "BOULEVARD": "BLVD", "LANE": "LN", "TERR": "TER", "TERRACE": "TER", "PKY": "PKWY", "PARKWAY": "PKWY",
    "CIRCLE": "CIR", "HW": "HWY", "HIGHWAY": "HWY",
}


def address_key(text: Any) -> str:
    """One street address as both sides write it: ``4391 NE PRESCOTT ST``. "" for
    one with no house number, or that names the lot beside it (``4391 WI/ ...``)."""
    words = _text(text).upper().replace(",", " ").split()
    if len(words) < 2 or not words[0].isdigit() or "WI/" in words or "W/" in words:
        return ""
    words = [w for w in words if not w.startswith("#")]
    words[0] = str(int(words[0]))
    words[-1] = _STREET_TYPES.get(words[-1], words[-1])
    return " ".join(words)


def map_lot(state_id: Any) -> str:
    """Portland's ``1N2E19BC  16401`` as our own ``1N2E19BC  -16401``."""
    parts = _text(state_id).replace("-", " ").split()
    if len(parts) != 2 or not parts[1].isdigit():
        return ""
    return f"{parts[0]}  -{parts[1].zfill(5)}"


# --- reading a city's row ---------------------------------------------------------

PORTLAND, OREGON_CITY = "Portland", "Oregon City"

_PDX_STAGE = {
    "Final": BUILT,
    "Issued": GOING_UP,
    "Under Inspection": GOING_UP,
    "Application": APPLIED,
    "Under Review": APPLIED,
    "Approved to Issue": APPLIED,
    "Admin Hold": APPLIED,
    "Fees Due": APPLIED,
}
_PDX_HOMES = {
    "Single Family Dwelling", "Townhouse (3 or more units)", "Townhouse (2 Units)", "Rowhouse (2 units)",
    "Duplex/Two Family Dwelling", "Apartments/Condos (3 or more units)",
}
#: A new building of these is a shed, a garage or a pump house, not a use of the lot.
_PDX_SMALL = {
    "Accessory Structure", "Garage/Carport", "Utility", "Storage", "Decks, Fences, Retaining Walls", "Floating Home",
}
_BACKYARD = "Accessory Dwelling Unit"
_TEST = re.compile(r"^(?:\d[\d.]* )?TEST(?:ING)?\b|\bTEST PROJECT\b|\bPROJECTDOX\b.*\bTEST\b", re.I)
#: An old permit's last inspections; new only when it names a permit asked for lately.
_LAST_LOOKS = re.compile(r"\bFINALS? ONLY\b|\bWAIVER AND FINALS\b", re.I)
_LATE_NUMBER = re.compile(r"\b(?:1[6-9]|2\d)-\d{5,6}\b")
#: Not a new home, whatever its type says: a patio cover, solar panels, a guest room.
_NOT_NEW = re.compile(
    r"^\W*(?:SINGLE PDF)?\W*(?:SOLAR\b|PLACE \(\d+\) NEW FOOTINGS|NEW DETACHED ACCESSORY BUILDING)", re.I)
#: A backyard home filed as a house.
_IS_BACKYARD = re.compile(r"^\W*(?:SINGLE PDF)?\W*(?:NEW )?(?:DETACHED |ATTACHED )?(?:ACCESSORY DWELLING|ADU\b)", re.I)
#: A structure that is no use of the land by itself, named before any "with ...".
_NO_BUILDING = re.compile(
    r"\b(?:PAVILION|CANOPY|GAZEBO|SHELTER|COVERED|TENT|TRAILER|TEMPORARY|TEMP|RACKING|PUMP STATION|"
    r"CONCRETE PADS?|FUEL TANK|TRASH ENCLOSURE)\b", re.I)
_UNITS = re.compile(r"\b(\d{1,3})[- ]*UNITS?\b", re.I)


def _pdx_homes(kind: str, units: float, text: str) -> int | None:
    """How many homes one permit is for. A permit for one unit of a row or cluster
    often carries the whole row's count, so a townhouse or house permit is one home,
    or two with a second unit inside; only an apartment house carries its own count."""
    if kind == "Duplex/Two Family Dwelling":
        return 2
    if kind.startswith("Apartments"):
        said = _UNITS.search(text)
        return int(units) or (int(said.group(1)) if said else None)
    return 2 if units == 2 else 1


def _pdx_address(row: Mapping[str, Any]) -> str:
    return " ".join(_text(row.get(k)) for k in ("HOUSE", "DIRECTION", "PROPSTREET", "STREETTYPE")).strip()


def revised(permits: Iterable[Permit], rows: Iterable[Mapping[str, Any]]) -> list[Permit]:
    """Each Portland permit where its newest revision says it is. The city keeps the
    first filing as it was, so a home on a lot divided since still reads as the old
    lot there (2023-006174: 8429 NE Eugene St, built at 8491)."""
    newest: dict[str, tuple[str, str, str]] = {}
    for row in rows:
        number = _text(row["APPLICATION"])
        address, lot = _pdx_address(row), map_lot(row.get("STATEIDKEY"))
        if "-000-00-" not in number and lot and address_key(address):
            key = "-".join(number.split("-")[:2])
            newest[key] = max(newest.get(key, ("", "", "")), (_day(row.get("CREATEDATE")), address, lot))
    out = []
    for p in permits:
        _, address, lot = newest.get(p.permit, ("", "", ""))
        if lot and (address, lot) != (p.address, p.map_lot):
            p = replace(p, address=address, map_lot=lot, was_address=p.address, was_lot=p.map_lot)
        out.append(p)
    return out


def portland(row: Mapping[str, Any]) -> Permit | None:
    """One row of the city's permit map (``BDS_Permit`` layer 22, attributes plus
    ``x``/``y``), or None when it is no new main building or backyard home, was
    dropped, or is a revision to another permit."""
    number, kind, text = _text(row["APPLICATION"]), _text(row["TYPE"]), _text(row.get("DESCRIPTION"))
    stage = _PDX_STAGE.get(_text(row["STATUS"]))
    # A revision (REV) or a late drawing (DFS) repeats its first permit.
    if stage is None or "-000-00-" not in number or _TEST.search(text) or _NOT_NEW.search(text):
        return None
    if _LAST_LOOKS.search(text) and kind != _BACKYARD and not _LATE_NUMBER.search(text):
        return None
    work, units = _text(row["WORK_DESCRIPTION"]), float(row.get("NUMNEWUNITS") or 0)
    homes: int | None
    if kind == _BACKYARD and (work == "New Construction" or units > 0):
        said, homes = "backyard", 1
    elif work not in ("New Construction", "Move"):
        return None
    elif kind in _PDX_HOMES:
        said, homes = "homes", _pdx_homes(kind, units, text)
        if homes is None:
            if not text:
                return None
            said = "other"
    elif kind in _PDX_SMALL:
        return None
    else:
        said, homes = ("homes", int(units)) if units > 0 else ("other", None)
    if said == "homes" and _IS_BACKYARD.search(text):
        said, homes = "backyard", 1
    if said == "other" and _NO_BUILDING.search(re.split(r"\bWITH\b|\bW/|;", text, maxsplit=1, flags=re.I)[0]):
        return None
    if stage == BUILT and _day(row.get("CREATEDATE")) < ASKED_SINCE.isoformat():
        return None
    return Permit(
        PORTLAND, "-".join(number.split("-")[:2]), said, stage, homes,
        _day(row.get("CREATEDATE")), _day(row.get("ISSUED")), _day(row.get("FINALED")) if stage == BUILT else "",
        map_lot(row.get("STATEIDKEY")), _pdx_address(row), row.get("x"), row.get("y"),
        _text(row.get("GIS_LOCATION_TYPE")) == "Building Footprint", kind, _text(row["STATUS"]),
    )


_OC_STAGE = {
    "Complete": BUILT,
    "Issued": GOING_UP,
    "In Review": APPLIED,
    "Submitted": APPLIED,
    "Submitted - Online": APPLIED,
    "Approved": APPLIED,
}
_OC_KIND = {"New Single Family": "homes", "Manufactured Home": "homes", "ADU": "backyard", "New": "other"}


def oregon_city(row: Mapping[str, Any]) -> Permit | None:
    """One row of Oregon City's permit map (``ENERGOV_OCMap_Data_PUBLIC`` layers
    120 and 121; ``x``/``y`` a point inside the lot it is drawn on)."""
    stage, said = _OC_STAGE.get(_text(row["PermitStatus"])), _OC_KIND.get(_text(row["WorkClass"]))
    if stage is None or said is None:
        return None
    homes: int | None = None if said == "other" else 1
    units = _UNITS.search(_text(row.get("Description"))) if said == "other" else None
    if units:
        said, homes = "homes", int(units.group(1))
    return Permit(
        OREGON_CITY, _text(row["PermitNumber"]), said, stage, homes,
        _day(row.get("ApplicationDate")), _day(row.get("ISSUEDATE")),
        _day(row.get("FinaledDate")) if stage == BUILT else "",
        "", _text(row.get("MainAddress")), row.get("x"), row.get("y"), False,
        _text(row["WorkClass"]), _text(row["PermitStatus"]),
    )


# --- which lot it belongs to ------------------------------------------------------

@dataclass(frozen=True)
class Lot:
    id: int
    county: str
    tlid: str


def _section(tlid: str) -> str:
    return tlid.split()[0][:6] if " " in tlid else tlid[:6]


def settle(permit: Permit, by_number: Lot | None, by_address: Sequence[Lot], at_point: Lot | None) -> tuple[Lot, str] | None:
    """The lot a permit belongs to, and what says so: ``both`` (address and number
    or place agree), ``address``, ``number`` or ``place``.

    After a division the permit often keeps the old lot's number, which one of the
    new lots keeps too, so where another lot nearby has the permit's exact address,
    the address wins. A point drawn on the building itself beats the number; one in
    the middle of the lot says no more than the number does, and is used only when
    the number is gone from the county copy."""
    seen = {lot.id: lot for lot in by_address}
    for other in (by_number, at_point):
        if other is not None and other.id in seen:
            return other, "both"
    near = by_number or at_point
    if len(seen) == 1:
        (only,) = seen.values()
        if near is None or _section(only.tlid) == _section(near.tlid):
            return only, "address"
    if at_point is not None and (by_number is None or permit.on_building):
        return at_point, "both" if by_number is not None and by_number.id == at_point.id else "place"
    return (by_number, "number") if by_number is not None else None


# --- one row a lot ----------------------------------------------------------------

@dataclass(frozen=True)
class Summary:
    stage: str
    kind: str
    homes: int | None
    on: str
    #: One entry per kind and stage: what the note says, furthest along first.
    parts: list[dict[str, Any]]


def summarise(permits: Iterable[Permit]) -> Summary:
    """Every permit on one lot as one row: its furthest-along stage, its main kind,
    and one part per kind and stage."""
    groups: dict[tuple[str, str], list[Permit]] = defaultdict(list)
    every = {p.permit: p for p in permits}.values()
    # An apartment house asked for twice and built once (2020-135982).
    done = {(p.address, p.homes) for p in every if p.stage != APPLIED and (p.homes or 0) > 2}
    for p in every:
        if p.stage == APPLIED and (p.address, p.homes) in done:
            continue
        groups[(p.stage, p.kind)].append(p)
    if not groups:
        raise ValueError("no permit to summarise")
    order = sorted(groups, key=lambda g: (STAGES.index(g[0]), KINDS.index(g[1])))
    parts = []
    for stage, kind in order:
        of = sorted(groups[(stage, kind)], key=lambda p: (p.on, p.permit))
        counts = [p.homes for p in of]
        parts.append({
            "stage": stage,
            "kind": kind,
            "homes": sum(n for n in counts if n) if kind != "other" and all(counts) else None,
            "buildings": len(of),
            "on": of[-1].on,
            "first_on": of[0].on,
            "approved": stage == APPLIED and all(p.status == "Approved to Issue" for p in of),
            "city": of[-1].city,
            "permits": [p.permit for p in of],
            "address": of[-1].address,
        })
    first = parts[0]
    return Summary(first["stage"], min((p["kind"] for p in parts), key=KINDS.index), first["homes"], first["on"], parts)


# --- in words ---------------------------------------------------------------------

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")


def month_words(day: str) -> str:
    return f"{_MONTHS[int(day[5:7]) - 1]} {day[:4]}" if len(day) >= 7 else "an unknown month"


def _things(part: Mapping[str, Any]) -> tuple[str, bool]:
    """What a part is for, and whether it is more than one."""
    n = part["homes"]
    if part["kind"] == "other":
        many = part["buildings"] > 1
        return (f"{part['buildings']} new buildings (not homes)" if many else "a new building (not homes)"), many
    if part["kind"] == "backyard":
        return (f"{n} new backyard homes", True) if n and n > 1 else ("a new backyard home", False)
    return (f"{n} new homes", True) if n and n > 1 else ("one new home", False) if n == 1 else ("new homes", True)


def _sentence(part: Mapping[str, Any]) -> str:
    what, many = _things(part)
    city, when = part["city"], month_words(part["on"])
    if part["stage"] == BUILT:
        spread = many and part["first_on"][:7] != part["on"][:7]
        return f"{city}'s records show {what} finished here{', the last' if spread else ''} in {when}."
    if part["stage"] == GOING_UP:
        return f"{city} gave the building permit for {what} here in {when}, and does not show {'them' if many else 'it'} finished yet."
    state = "has approved it but not handed it over" if part["approved"] else "has not approved it yet"
    return f"Somebody applied in {when} to build {what} here; {city} {state}."


def note(stage: str, kind: str, parts: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """What the lot page says: a short tag, the sentences, and whether what the page
    shows of the lot (price, photo, building map) is likely older."""
    older = any(p["stage"] != APPLIED and p["on"] >= PHOTOS_FROM.isoformat() for p in parts)
    return {
        "stage": stage,
        "short": f"{_SHORT_OF_KIND[parts[0]['kind']]} {_SHORT_STAGE[stage]}",
        "sentences": [_sentence(p) for p in parts],
        "older": "The price, the photos and the building map on this page may be older than that." if older else "",
        "permits": [n for p in parts for n in p["permits"]],
    }


def takes_the_land(stage: str) -> bool:
    """Built or going up: the lot is not vacant. Applied for changes nothing on it."""
    return stage in (BUILT, GOING_UP)
