"""A lot that was itself made by a middle housing land division holds one home (FOLLOWUPS 670).

ORS 92.031 lets an owner split a fourplex or a cottage cluster so that each home stands on its
own lot, with "exactly one dwelling unit on each resulting lot" (``or/92/92.031.txt#L27``).
Portland says so again in its zoning code ("More than one dwelling unit is prohibited on a lot
that has been created through a middle housing land division", 33.253.040.A). Such a lot looks
like any other on the tax map, and a big one can measure GREEN for a fourplex it may not have.

``flats/config/middle_parcels.csv`` holds every lot found, each with a ``status``:

* ``one_home``: the plat of a middle housing land division is on record at the county, and the
  place's code allows one home a lot. The lot is **RED** (``ONE_HOME_PARCEL``);
* ``unclear``: the city signed the final plat and the county's index does not show it yet, or a
  plat recorded since 2022 that no record says the kind of. **YELLOW** (``MIDDLE_PARCEL_UNREAD``);
* ``ordinary``: made by an ordinary partition or subdivision, which limits nothing. No change.

A division that is only approved changes nothing: until its plat is recorded the land is one
lot. ``scripts/flats_middle_parcels.py`` finds the lots before a release. Asked at the assign
step, so a new row needs no scan.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG = Path(__file__).resolve().parents[1] / "config" / "middle_parcels.csv"
FIELDS = ("tlid", "status", "plat", "filed", "case", "read", "note")
ONE_HOME, UNCLEAR, ORDINARY = STATUSES = ("one_home", "unclear", "ordinary")
RED_REASON = "ONE_HOME_PARCEL"
CHECK = "one_home_parcel"
UNREAD, UNREAD_FLAG = "MIDDLE_PARCEL_UNREAD", "MIDDLE-PARCEL-UNREAD"

#: Applications under ORS 92.031 were taken from June 30, 2022: no older plat can be one.
FIRST_YEAR = 2022
#: Multnomah's index leaves old plats undated; book 1323 is the first of 2022.
FIRST_BOOK = 1323
#: Houses older than the law, each on its own lot of a named plat, that prove the plat is old.
OLD_HOUSES = 3
#: Places whose stored code says one home a lot, and where (the rest have the state's words alone).
BARS = {
    "or/multnomah/portland": "or/multnomah/portland/amended/ord192241.txt#L2949-L2950",
    "or/washington/_unincorporated": "or/washington/_unincorporated/cdc.302.r-5.txt#L275-L277",
    "or/washington/beaverton": "or/washington/beaverton/bdc.40.45.land-division.txt#L583-L584",
    "or/washington/hillsboro": "or/washington/hillsboro/cdc.12.01.general.txt#L984-L985",
    "or/washington/forest-grove": "or/washington/forest-grove/fgdc.art3.txt#L309-L310",
    "or/clackamas/gladstone": "or/clackamas/gladstone/amended/ord1545.txt#L1123-L1172",
    "or/clackamas/wilsonville": "or/clackamas/wilsonville/4.planning.txt#L878-L895",
}
#: Portland's case kinds: the final plat of a middle housing division, and every other division.
_FINAL = ("FP_MHP", "FP_MHS")
_OTHER = ("LDP", "LDS", "RP", "FP")
_DEAD = re.compile(r"withdr|den(y|ied)|void|cancel|expire", re.I)
_NAMED = re.compile(r"\bMIDDLE\s+HOUSING\b|\bMHLD\b")


@dataclass(frozen=True)
class Parcel:
    tlid: str
    status: str
    plat: str = ""
    filed: str = ""
    case: str = ""
    read: str = ""
    note: str = ""


def load(path: Path = CONFIG) -> tuple[Parcel, ...]:
    with path.open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(line for line in src if not line.startswith("#")))
    out: dict[str, Parcel] = {}
    for r in rows:
        p = Parcel(**{f: (r[f] or "").strip() for f in FIELDS})
        if p.status not in STATUSES or not p.tlid or p.tlid in out:
            raise ValueError(f"{path.name}: {p.tlid!r} stands twice, or has the status {p.status!r}")
        if not (p.plat or p.case):
            raise ValueError(f"{path.name}: {p.tlid!r} names no plat and no case")
        out[p.tlid] = p
    return tuple(out.values())


def _where(p: Parcel) -> str:
    plat = f"plat {p.plat}" + (f", recorded {p.filed}" if p.filed else "") if p.plat else ""
    return "; ".join(x for x in (plat, f"city case {p.case}" if p.case else "") if x)


def run(frame: Any, parcels: Iterable[Parcel]) -> tuple[Any, list[str], list[str]]:
    """The assign ``frame`` with every ``one_home`` lot RED and every ``unclear`` lot that is
    not RED held YELLOW, and the lots of each. A row already RED is left as it was."""
    from flats.ingest import holds
    from flats.score import flags as flag_plan

    parcels = tuple(parcels)
    red = {
        p.tlid: flag_plan.Bind(CHECK, None, None, None, source=(
            f"this lot was made by a middle housing land division ({_where(p)}), and the code allows one home on such a lot"))
        for p in parcels if p.status == ONE_HOME
    }
    hold = {
        p.tlid: f"This lot may hold one home only: {p.note or 'a plat recorded since 2022 made it, and no record says of which kind'} ({_where(p)})"
        for p in parcels if p.status == UNCLEAR
    }
    frame, turned = holds.red(frame, red, RED_REASON, moves_only=True)
    frame, held = holds.held(frame, hold, UNREAD_FLAG, UNREAD)
    return frame, turned, held


def recent(survey_id: str, filed: str | None) -> bool:
    """Whether a plat of the county's index may be of 2022 or since: by its date, else by the
    year in a partition's number (``PN2026-002``) or the book of a subdivision (``PL1338-029``).
    One that says none of these may be."""
    if filed:
        return int(filed[:4]) >= FIRST_YEAR
    if m := re.match(r"P[NP](\d{4})", survey_id or ""):
        return int(m[1]) >= FIRST_YEAR
    if m := re.match(r"PL(\d+)", survey_id or ""):
        return int(m[1]) >= FIRST_BOOK
    return True


def kind(cases: Iterable[tuple[str, str, str]], filed: str | None, *, bars: bool, name: str = "") -> str | None:
    """What a lot is, by the city's cases on it (``(work, status, day opened)``, the work as in
    ``FP_MHP - Middle Housing Partition``), the day the county filed its newest plat (``None``:
    the county's index shows none) and that plat's ``name``.

    A middle housing division on record is ``one_home`` where the place's own code bars a second
    home (``bars``), else ``unclear``. On record: the city says so, the county filed a plat after
    the final plat was asked for, or the plat is named for it. A signed plat the county does not
    show is ``unclear``, and so is a plat no case explains. ``None``: nothing was found."""
    live = [(w.split(" ")[0], s, day) for w, s, day in cases if not _DEAD.search(s or "")]
    final = [(s, day) for w, s, day in live if w in _FINAL]
    recorded = any(s == "Plat Recorded" or (filed and day and filed >= day) for s, day in final)
    if recorded or (filed and _NAMED.search(name.upper())):
        return ONE_HOME if bars else UNCLEAR
    if any(s == "City Approved" for s, _ in final):
        return UNCLEAR
    if not filed:
        return None
    return ORDINARY if any(w in _OTHER for w, _, _ in live) else UNCLEAR


def on_plat(share: float) -> str | None:
    """What a tax lot is by the share of it that stands on a one-home plat. A tax lot cut by a
    division keeps its old number for the ground left outside, which the plat does not limit."""
    return ONE_HOME if share > 0.8 else UNCLEAR if share > 0.2 else None


_TITLE = re.compile(r",\s*(?:LOTS?|BLOCK|PARCELS?|TRACT|PTS?|ACRES|UNIT)\b.*$", re.I | re.S)


def title(legal: str | None) -> str:
    """The plat a Washington County legal description names; empty for land by acres alone."""
    name = _TITLE.sub("", legal or "").strip()
    return "" if re.match(r"ACRES?\b", name, re.I) else name


def old_titles(roll: Iterable[tuple[str, int]]) -> set[str]:
    """Washington's plats proven older than the law, off the whole roll's ``(title, year built)``,
    one pair a lot: a partition by the year in its name, a named plat by :data:`OLD_HOUSES` lots
    or more with a house of before 2022, twice as many as have a newer one."""
    old: dict[str, int] = {}
    new: dict[str, int] = {}
    names = set()
    for name, built in roll:
        names.add(name)
        if built >= FIRST_YEAR:
            new[name] = new.get(name, 0) + 1
        elif built > 1800:
            old[name] = old.get(name, 0) + 1
    out = set()
    for name in names - {""}:
        if m := re.match(r"(\d{4})-\d+\s+PARTITION PLAT", name):
            if int(m[1]) < FIRST_YEAR:
                out.add(name)
        elif old.get(name, 0) >= OLD_HOUSES and old[name] > 2 * new.get(name, 0):
            out.add(name)
    return out


def unread(green: Collection[str], found: Mapping[str, Parcel], parcels: Iterable[Parcel]) -> list[Parcel]:
    """The GREEN lots a pull found something on that the list does not hold, or holds as less than found."""
    have = {p.tlid: p.status for p in parcels}
    return sorted(
        (p for t, p in found.items() if t in green and (t not in have or (p.status == ONE_HOME != have[t]))),
        key=lambda p: p.tlid,
    )
