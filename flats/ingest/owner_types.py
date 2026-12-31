"""The type of owner a lot has: a church, a nonprofit or a public owner (FOLLOWUPS 620).

Steph 2026-12-31: a filter on the Lots page that leaves such lots out, with no
change to any colour. ``flats/config/owner_types.yaml`` holds the rules and
``flats/config/owner_types.csv`` the list they make; ``scripts/flats_owner_types.py``
redraws the list from two public layers and loads it into ``flats.lot_owners``.

TYPE ONLY: a name is read to be sorted and dropped. A lot whose record does not
say what its owner is has no row, and the page keeps it. Nothing that screens
reads this module.
"""

from __future__ import annotations

import csv
import functools
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from flats.geom import owner_record

CONFIG = Path(__file__).resolve().parents[1] / "config" / "owner_types.yaml"
FIELDS = ("county", "tlid", "type")

Key = tuple[str, str]


@dataclass(frozen=True)
class OwnerType:
    """How one type is told: the county's exemption codes, and words of the name."""

    exemptions: frozenset[str]
    words: re.Pattern[str]


@dataclass(frozen=True)
class Rules:
    same_as: Mapping[str, str]
    not_an_organisation: re.Pattern[str]
    types: Mapping[str, OwnerType]
    #: Type -> what the page says of the owner. Its keys are every type there is.
    words: Mapping[str, str]
    retrieved: str
    path: Path


@functools.lru_cache(maxsize=4)
def load_rules(path: Path = CONFIG) -> Rules:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    types = {
        name: OwnerType(frozenset(body["exemptions"]), re.compile("|".join(body["words"])))
        for name, body in doc["types"].items()
    }
    if unsaid := (set(types) | set(doc["same_as"].values())) - set(doc["words"]):
        raise ValueError(f"owner_types: no words for {sorted(unsaid)}")
    return Rules(
        same_as=dict(doc["same_as"]), not_an_organisation=re.compile("|".join(doc["not_an_organisation"])),
        types=types, words=dict(doc["words"]), retrieved=str(doc["retrieved"]), path=path.parent / doc["list"],
    )


def type_of(owner: Any, legal: Any, exemptions: Iterable[str], rules: Rules) -> str | None:
    """The type of owner a record names, or None where it does not say.
    ``exemptions``: the lot's Multnomah County codes. A code alone settles an
    organisation's lot; on a person's or a company's it is a tenant's or a
    past owner's, and is not believed."""
    kind = owner_record.kind_of(owner, owner_record.load_rules(), legal)
    if kind in rules.same_as:
        return rules.same_as[kind]
    name = re.sub(r"\s+", " ", str(owner or "")).strip().upper()
    if kind == owner_record.UNKNOWN or rules.not_an_organisation.search(name):
        return None
    codes = set(exemptions)
    # The name first: a church's lot may carry a charity's code.
    for by_name in (True, False):
        for found, how in rules.types.items():
            if how.words.search(name) if by_name else codes & how.exemptions:
                return found
    return None


def codes(value: Any) -> frozenset[str]:
    """Multnomah's exemption field (``" 13, 29"``) as its codes."""
    return frozenset(part.strip() for part in str(value or "").split(",") if part.strip())


def gather(
    records: Iterable[Mapping[str, Any]], exempt: Mapping[str, frozenset[str]], rules: Rules
) -> dict[Key, str]:
    """``(county, parcel number)`` -> owner type, names dropped. ``records`` are the
    region's layer's; ``exempt`` is Multnomah's codes by parcel number. A parcel with
    several records is listed only where every one of them is some listed type."""
    seen: dict[Key, set[str | None]] = {}
    for r in records:
        county = {"M": "multnomah", "C": "clackamas", "W": "washington"}.get(str(r.get("COUNTY") or "").strip().upper())
        tlid = str(r.get("TLID") or "").rstrip()
        if county is None or not tlid:
            continue
        held = exempt.get(tlid, frozenset()) if county == "multnomah" else frozenset()
        seen.setdefault((county, tlid), set()).add(type_of(r.get("OWNER1"), r.get("LEGAL_DESC"), held, rules))
    return {key: min(t for t in types if t) for key, types in seen.items() if None not in types}


def read_list(path: Path) -> dict[Key, str]:
    """The list, ``(county, parcel number)`` -> type. Parcel numbers hold spaces."""
    with path.open(encoding="utf-8", newline="") as fh:
        return {(r["county"], r["tlid"]): r["type"] for r in csv.DictReader(fh)}
