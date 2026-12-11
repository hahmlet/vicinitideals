"""Gaps a code asks between a new driveway and a neighbour's driveway.

Steph 2026-12-10 (rulings.yaml ``2026-12-10-neighbour-driveway-gap-flag``):
where a code requires a gap between the pod's new driveway and a driveway on
a neighbouring property, the neighbours' driveways are not mapped, so the gap
is not checked as a fail and never holds a lot YELLOW on its own -- the lot
keeps its colour and carries NEIGHBOUR-DRIVEWAY-GAP, a note to check the
neighbour's driveway on site.

The places and their printed figures are in
``flats/config/neighbour_driveways.yaml`` (one entry per jurisdiction, an
optional ``zones`` list where the code reaches only some zones).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "neighbour_driveways.yaml"


@dataclass(frozen=True)
class NeighbourGap:
    """One place's printed gap to a neighbouring driveway."""

    jurisdiction: str
    figure: str
    figure_ft: float
    streets: str
    measured: str
    cite: str
    quote: str
    quote_also: str = ""
    zones: tuple[str, ...] = ()
    note: str = ""

    @property
    def source(self) -> str:
        """The flag's source: the code's words, its figure and the lines."""
        refs = "; ".join(q for q in (self.quote, self.quote_also) if q)
        return f"{self.cite} ({refs}); not checked: the neighbours' driveways are not mapped"


def _parse(jurisdiction: str, raw: Mapping[str, Any]) -> NeighbourGap:
    for key in ("figure", "figure_ft", "streets", "measured", "cite", "quote"):
        if raw.get(key) in (None, ""):
            raise ValueError(f"neighbour_driveways.yaml {jurisdiction}: {key} is required")
    return NeighbourGap(
        jurisdiction=jurisdiction,
        figure=str(raw["figure"]),
        figure_ft=float(raw["figure_ft"]),
        streets=str(raw["streets"]),
        measured=str(raw["measured"]),
        cite=str(raw["cite"]),
        quote=str(raw["quote"]),
        quote_also=str(raw.get("quote_also") or ""),
        zones=tuple(str(z) for z in raw.get("zones") or ()),
        note=" ".join(str(raw.get("note") or "").split()),
    )


@lru_cache(maxsize=1)
def load(path: Path = CONFIG_PATH) -> dict[str, NeighbourGap]:
    """Every listed place's gap, by jurisdiction layer id."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {j: _parse(j, v) for j, v in (raw.get("jurisdictions") or {}).items()}


def gap_for(jurisdiction: str | None, zone: str | None) -> NeighbourGap | None:
    """The gap the code asks in this place and zone, or None."""
    gap = load().get(jurisdiction or "")
    if gap is None or (gap.zones and (zone or "") not in gap.zones):
        return None
    return gap
