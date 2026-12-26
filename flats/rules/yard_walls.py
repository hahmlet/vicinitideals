"""What a place lets a low retaining wall do in a required yard (FOLLOWUPS 528).

The building set lower into a slope needs a low wall on its uphill side
(:mod:`flats.foundation.lowered`). ``flats/config/yard_walls.yaml`` holds, per
place, the tallest wall its stored code allows in a street yard and in any
other, how it measures that wall, and the words it is read from. A place not
listed, or listed ``unread``, answers :attr:`YardWall.read` False: a plan that
needs the wall there is held YELLOW, never GREEN.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PATH = Path(__file__).resolve().parents[1] / "config" / "yard_walls.yaml"
#: Where a place's ``cite`` paths live.
DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"

FACE, FOOTING, HIGH_SIDE = "face", "footing", "high_side"
MEASURES = (FACE, FOOTING, HIGH_SIDE)
STREET, OTHER = "street", "other"
_KEYS = {"street_in", "other_in", "measured", "street_first_ft", "street_bar_ft", "exempt_below_street", "say",
         "cite", "quote", "status", "why"}


@dataclass(frozen=True, slots=True)
class YardWall:
    """One place's rule for a retaining wall in a required yard."""

    place: str
    read: bool
    #: The tallest wall allowed, inches; None no limit, 0 none at all.
    street_in: float | None = None
    other_in: float | None = None
    measured: str = FACE
    street_first_ft: float = 0.0
    street_bar_ft: float = 0.0
    exempt_below_street: bool = False
    say: str | None = None
    cite: tuple[str, ...] = ()
    quote: tuple[str, ...] = ()
    #: Why it is not read.
    why: str | None = None

    def height_in(self, held_in: float, below_in: float) -> float:
        """A wall holding ``held_in`` of ground, its footing ``below_in``
        under the lower side, as this place measures it."""
        return {FACE: held_in, FOOTING: held_in + below_in, HIGH_SIDE: 0.0}[self.measured]

    def limit_in(self, yard: str) -> float | None:
        return self.street_in if yard == STREET else self.other_in

    def allows(self, yard: str, held_in: float, below_in: float) -> bool:
        limit = self.limit_in(yard)
        return limit is None or (limit > 0 and self.height_in(held_in, below_in) <= limit + 1e-6)


def _place(name: str, raw: Mapping[str, Any]) -> YardWall:
    unknown = set(raw) - _KEYS
    if unknown:
        raise ValueError(f"yard_walls {name}: unknown {sorted(unknown)}")
    if raw.get("status", "read") == "unread":
        if not raw.get("why"):
            raise ValueError(f"yard_walls {name}: unread without a why")
        return YardWall(name, False, why=str(raw["why"]))
    if not raw.get("cite") or not raw.get("quote") or "street_in" not in raw or "other_in" not in raw:
        raise ValueError(f"yard_walls {name}: a read place needs street_in, other_in, cite and quote")
    if raw.get("measured") not in MEASURES:
        raise ValueError(f"yard_walls {name}: measured must be one of {', '.join(MEASURES)}")
    num = lambda k: None if raw[k] is None else float(raw[k])  # noqa: E731
    return YardWall(
        name, True, num("street_in"), num("other_in"), raw["measured"],
        street_first_ft=float(raw.get("street_first_ft") or 0.0),
        street_bar_ft=float(raw.get("street_bar_ft") or 0.0),
        exempt_below_street=bool(raw.get("exempt_below_street")),
        say=raw.get("say"), cite=tuple(raw["cite"]), quote=tuple(raw["quote"]),
    )


@lru_cache(maxsize=4)
def load(path: Path = PATH) -> dict[str, YardWall]:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {name: _place(name, raw) for name, raw in doc["places"].items()}


def rule_for(place: str | None) -> YardWall:
    """``place``'s rule (a layer id, ``or/<county>/<city>``); unread where the
    table does not hold it."""
    got = load().get(place or "")
    return got if got is not None else YardWall(place or "?", False, why="the place's rule on walls is not read")


__all__ = ["DOCS", "FACE", "FOOTING", "HIGH_SIDE", "OTHER", "PATH", "STREET", "YardWall", "load", "rule_for"]
