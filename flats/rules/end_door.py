"""One front door on the street end of the building, and where that is enough
(FOLLOWUPS 179).

Steph 2026-12-27 (rulings.yaml ``2026-12-27-street-end-front-door``): "Side
door entrance is approved." The building may stand end-on to the street with
the end home's front door on the 25 ft end wall. That one door meets the
place's street-door rule only where the place's own text asks for one entrance
on the building, not one a home, and asks for nothing the end wall is known to
miss (a list of design features among it: :mod:`flats.rules.street_features`); ``flats/config/end_door.yaml`` says where, from the stored text. Anywhere
else, and wherever the building is townhouses on their own lots -- each home
its own building, with its own entrance -- the plan is held YELLOW as before,
with the reason.

:func:`read` answers for one zone's standards. The glass a place asks of that
wall is the window check's (FOLLOWUPS 187), never read here. Nothing here looks
at a drawing: that the end wall faces the street, that its door is near enough
to the building's longest street wall on a corner lot, and that it has room for
its steps, is measured on the plan (:mod:`flats.ingest.end_door`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from flats.rules import street_features

PATH = Path(__file__).parents[1] / "config" / "end_door.yaml"
RULING = "2026-12-27-street-end-front-door"

HOME, BUILDING = "home", "building"
_PLACE_KEYS = {"layer", "section", "entrance", "says", "zones", "wall", "within_ft", "features", "later"}

TOWNHOUSES = "as townhouses each home needs its own front door to the street, and one end door serves one home"
NAMED = "the place names which street the front door must face, and which one that is has not been read"


@dataclass(frozen=True, slots=True)
class Later:
    """What an adopted change makes of a place's rule from a day on: the
    door measured from the building's longest street wall, ``within_ft``."""

    effective: date
    within_ft: float
    quote: str
    says: str


@dataclass(frozen=True, slots=True)
class Place:
    """One place's entrance rule, read as met by one door on the street end."""

    layer: str
    section: str
    entrance: str
    says: str
    zones: frozenset[str]
    wall: str
    #: How near the building's longest street wall the door must stand, where
    #: ``wall`` is the building's: measured on the plan of a corner lot, whose
    #: 80 ft side faces a street too (:func:`flats.ingest.end_door.wall_of`).
    within_ft: float | None = None
    #: The list of design features the place wants on that wall too, met by ours
    #: (``flats/config/street_features.yaml``).
    features: street_features.List | None = None
    #: A stricter reading an adopted change brings in on a day of its own.
    later: Later | None = None

    def within(self, on: date) -> float | None:
        """:attr:`within_ft` as the law of the day ``on`` has it."""
        return self.later.within_ft if self.later is not None and on >= self.later.effective else self.within_ft

    @property
    def document(self) -> str:
        return self.entrance.split("#", 1)[0]


@dataclass(frozen=True, slots=True)
class Held:
    """An entrance text one end door does not meet, or is not shown to."""

    document: str
    quote: str
    says: str
    why: str


@dataclass(frozen=True, slots=True)
class Table:
    places: tuple[Place, ...]
    held: tuple[Held, ...]
    unread: str


@dataclass(frozen=True, slots=True)
class Answer:
    """Whether one street-end door meets the zone's rule: the place whose text
    it meets, or why it does not (exactly one is held)."""

    place: Place | None = None
    why: str | None = None

    @property
    def passes(self) -> bool:
        return self.place is not None


def _place(raw: Mapping[str, Any]) -> Place:
    unknown = set(raw) - _PLACE_KEYS
    if unknown:
        raise ValueError(f"end_door {raw.get('section')}: unknown {sorted(unknown)}")
    for key in ("layer", "section", "entrance", "says", "wall"):
        if not raw.get(key):
            raise ValueError(f"end_door {raw.get('section')}: {key} is missing")
    if raw["wall"] not in (HOME, BUILDING):
        raise ValueError(f"end_door {raw['section']}: wall is {HOME} or {BUILDING}")
    if (raw["wall"] == BUILDING) is not (raw.get("within_ft") is not None):
        raise ValueError(f"end_door {raw['section']}: within_ft goes with wall {BUILDING}")
    features = None
    if raw.get("features") is not None:
        features = next((x for x in street_features.load().lists if (x.layer, x.section) == (raw["layer"], raw["features"])), None)
        if features is None or not features.met or not frozenset(map(str, raw.get("zones") or ())) == features.zones:
            raise ValueError(f"end_door {raw['section']}: our building does not meet {raw['features']} there")
    return Place(
        layer=str(raw["layer"]), section=str(raw["section"]), entrance=str(raw["entrance"]), says=str(raw["says"]),
        zones=frozenset(str(z) for z in raw.get("zones") or ()), wall=str(raw["wall"]),
        within_ft=None if raw.get("within_ft") is None else float(raw["within_ft"]),
        features=features,
        later=None if raw.get("later") is None else Later(**raw["later"]),
    )


@lru_cache(maxsize=4)
def load(path: Path = PATH) -> Table:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return Table(
        tuple(_place(raw) for raw in doc["places"]),
        tuple(Held(**{k: str(raw[k]) for k in ("document", "quote", "says", "why")}) for raw in doc["held"]),
        str(doc["unread"]),
    )


def _quote(rules: Any) -> str:
    value = (getattr(rules, "values", None) or {}).get("entrance_faces_street")
    return str(getattr(getattr(value, "prov", None), "quote", None) or "")


def read(rules: Any, design: Any, *, building: bool = False) -> Answer:
    """Whether one front door on the street end meets the entrance rule of
    ``rules`` for ``design``. Only a zone that makes the main entrance face a
    street is asked; a place the table does not hold never passes. With
    ``building``, asked of the one apartment building where ``rules`` and
    ``design`` are the townhouses' of a lot that could be either."""
    from flats.designs.model import Plat
    from flats.score.paper import townhouse_only

    divided = design.plat is Plat.unit_lots or "unit_lots" in tuple(rules.conditions or ())
    if townhouse_only(rules) or (divided and not building):
        return Answer(why=TOWNHOUSES)
    faces, quote, table = rules.get("entrance_faces_street"), _quote(rules), load()
    document = quote.split("#", 1)[0]
    if faces in ("required", "required_transit"):
        for place in table.places:
            if place.layer == rules.jurisdiction and place.document == document and (
                not place.zones or rules.zone in place.zones
            ):
                return Answer(place=place)
    for one in table.held:
        if quote.startswith(one.document):
            return Answer(why=f"{one.why} ({one.quote})")
    if faces == "required_named":
        return Answer(why=NAMED)
    return Answer(why=table.unread)


def words(place: Place) -> str:
    """Whose text one door on the street end meets, for the flag."""
    said = f"{place.section} takes one front door on the building -- {place.entrance}"
    if (own := place.features) is None:
        return said
    return f"{said}; {own.section} wants {own.wants} design features there, and it has {street_features.words(own)}"


__all__ = ["Answer", "Held", "Later", "PATH", "Place", "RULING", "Table", "load", "read", "words"]
