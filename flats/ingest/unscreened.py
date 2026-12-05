"""What a lot the screen never measures reads, and why (Steph 2026-12-05).

``flats/config/unscreened.yaml`` says, for the lots a gate closes
(:data:`flats.ingest.normalize.GATES`):

* **outside the urban growth boundary** -- RED with ``OUTSIDE-UGB``, period:
  state middle-housing and affordability rules do not reach land outside a
  UGB (ORS 197A.420(4)(a)(B)). The boundary beats city limits: a lot inside
  a Metro city whose point lies outside Metro's boundary is RED too
  (:func:`Unscreened.gate_of`). The cities outside the Metro district keep
  their own boundaries, which the Metro layer does not draw; their lots are
  never called outside on its word (``own_ugb``);
* **a switched-off jurisdiction** -- Lake Oswego RED with its reason; the
  small switched-off cities YELLOW with theirs;
* **a city with no rules file** -- YELLOW, each with the reason it is not
  encoded.

Every other gate keeps its own flag (``flats.ingest.assign.GATE_FLAG``).
Nothing here measures: the answer is the ruling's, so a measured lot it
rules RED has its measurement set aside by the assign stage.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import yaml

PATH = Path(__file__).resolve().parents[1] / "config" / "unscreened.yaml"

OUTSIDE_UGB = "OUTSIDE_UGB"
JURISDICTION_OFF = "JURISDICTION_OFF"
JURISDICTION_NOT_ENCODED = "JURISDICTION_NOT_ENCODED"

_COLOURS = ("red", "yellow")


@dataclass(frozen=True, slots=True)
class Plan:
    """The answer one kind of unscreened lot gets."""

    colour: str
    flag: str
    words: str
    bind: str | None = None
    ruling: str | None = None
    cite: str | None = None

    @property
    def red(self) -> bool:
        return self.colour == "red"

    @property
    def source(self) -> str:
        """The flag's and bind's source: the words, the ruling, the citation."""
        parts = [self.words]
        if self.ruling:
            parts.append(f"ruling {self.ruling}")
        if self.cite:
            parts.append(self.cite)
        return "; ".join(parts)


def _plan(where: str, raw: Mapping[str, Any]) -> Plan:
    unknown = set(raw) - {"colour", "flag", "words", "bind", "ruling", "cite"}
    if unknown:
        raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
    colour = str(raw.get("colour") or "")
    if colour not in _COLOURS:
        raise ValueError(f"{where}: colour must be one of {_COLOURS}, not {colour!r}")
    if not raw.get("flag") or not str(raw.get("words") or "").strip():
        raise ValueError(f"{where}: a flag and its words are required")
    if (colour == "red") != bool(raw.get("bind")):
        raise ValueError(f"{where}: a red answer needs a bind and only a red one carries one")
    return Plan(
        colour=colour,
        flag=str(raw["flag"]),
        words=" ".join(str(raw["words"]).split()),
        bind=raw.get("bind") or None,
        ruling=raw.get("ruling") or None,
        cite=raw.get("cite") or None,
    )


@dataclass(frozen=True)
class Unscreened:
    outside_ugb: Plan
    own_ugb: frozenset[str]
    switched_off: dict[str, Plan]
    not_encoded: dict[str, Plan]

    def ugb_governs(self, juris_city: Any) -> bool:
        """Whether Metro's boundary is this lot's growth boundary: everywhere
        but the cities outside the Metro district (``own_ugb``)."""
        return str(juris_city or "").strip().upper() not in self.own_ugb

    def gate_of(self, lot: Mapping[str, Any]) -> str | None:
        """The lot's gate with the boundary first: a lot known to lie outside
        a boundary that governs it is ``OUTSIDE_UGB`` whatever normalize
        wrote (a lot table written before the boundary beat city limits).
        ``inside_ugb`` missing or null leaves the gate as written."""
        inside = lot.get("inside_ugb")
        if inside is not None and not bool(inside) and self.ugb_governs(lot.get("juris_city")):
            return OUTSIDE_UGB
        return lot.get("gate")

    def plan_for(self, lot: Mapping[str, Any], gate: str) -> Plan | None:
        """The ruling's answer for a lot closed by ``gate``, or None where the
        gate keeps its own flag."""
        if gate == OUTSIDE_UGB:
            return self.outside_ugb
        if gate == JURISDICTION_OFF:
            return self.switched_off.get(str(lot.get("rules_layer") or lot.get("jurisdiction") or ""))
        if gate == JURISDICTION_NOT_ENCODED:
            return self.not_encoded.get(str(lot.get("juris_city") or "").strip().upper())
        return None

    def ruled_red(self, lot: Mapping[str, Any]) -> bool:
        """Whether the lot is RED by ruling, measured or not."""
        gate = self.gate_of(lot)
        plan = self.plan_for(lot, gate) if gate else None
        return plan is not None and plan.red

    def plans(self) -> list[tuple[str, Plan]]:
        return [
            ("outside_ugb", self.outside_ugb),
            *((f"switched_off/{k}", p) for k, p in sorted(self.switched_off.items())),
            *((f"not_encoded/{k}", p) for k, p in sorted(self.not_encoded.items())),
        ]


def parse(raw: Mapping[str, Any]) -> Unscreened:
    unknown = set(raw) - {"outside_ugb", "own_ugb", "switched_off", "not_encoded"}
    if unknown:
        raise ValueError(f"unscreened.yaml: unknown keys {sorted(unknown)}")
    return Unscreened(
        outside_ugb=_plan("outside_ugb", raw["outside_ugb"]),
        own_ugb=frozenset(str(c).strip().upper() for c in raw.get("own_ugb") or ()),
        switched_off={str(k): _plan(f"switched_off/{k}", v) for k, v in (raw.get("switched_off") or {}).items()},
        not_encoded={
            str(k).strip().upper(): _plan(f"not_encoded/{k}", v) for k, v in (raw.get("not_encoded") or {}).items()
        },
    )


@lru_cache(maxsize=1)
def load(path: Path = PATH) -> Unscreened:
    return parse(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


__all__ = ["JURISDICTION_NOT_ENCODED", "JURISDICTION_OFF", "OUTSIDE_UGB", "PATH", "Plan", "Unscreened", "load", "parse"]
