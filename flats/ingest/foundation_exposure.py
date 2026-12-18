"""How much foundation may show above grade (fg6 leftovers, 2026-12-12).

Gladstone GMC 17.10.060(5) and 17.12.060(5): "no more than 12 inches of the
enclosing material is exposed above grade" at the perimeter, and "Where the
building site has a sloped grade, no more than 12 inches of the enclosing
material shall be exposed on the uphill side of the home"
(``flats/config/foundation_exposure.yaml`` holds the rules, their quotes, the
zones they reach and the reading).

Worked in the screen's foundation pass (:mod:`flats.ingest.foundation_cap`) on
the method the six-step cap stands the drawn building on, off that method's
own wall lines (:class:`flats.foundation.model.LineResult`): the showing at a
line is the ground's fall below the highest ground plus the method's own
offset (the slab top over the highest ground, or B's clear space), as the
model prints it (``showing_max_in``).

* within the limit: nothing (the facts say so);
* over it by a cut under ``cut_bank_max_ft``: a note, the colour unmoved
  (:data:`CUT_FLAG`): the slab set that much into the slope meets it;
* over it by a cut of ``cut_bank_max_ft`` or more: held YELLOW
  (:data:`HELD_FLAG`), never GREEN;
* never RED: excavation is the code's own named method.
"""

from __future__ import annotations

import functools
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config" / "foundation_exposure.yaml"

#: :func:`exposure_facts` states.
WITHIN = "within"
CUT = "cut"
HELD = "held"
STATES = (WITHIN, CUT, HELD)

CUT_REASON = "FOUNDATION_EXPOSED_CUT"
CUT_FLAG = "FOUNDATION-EXPOSED-CUT"
HELD_REASON = "FOUNDATION_EXPOSED_HELD"
HELD_FLAG = "FOUNDATION-EXPOSED-HELD"
REASONS: tuple[str, ...] = (CUT_REASON, HELD_REASON)
RULING = ("fg6 leftovers 2026-12-12 (coordinator lane); a cut under 4 ft read as the regrading of "
          "rulings.yaml 2026-10-04-ignore-short-banks")


@dataclass(frozen=True, slots=True)
class Rule:
    section: str
    place: str
    zones: frozenset[str]
    max_in: float
    quote: str
    basement: str


@dataclass(frozen=True, slots=True)
class Rules:
    rules: tuple[Rule, ...]
    level_within_in: float
    cut_bank_max_in: float


@functools.lru_cache(maxsize=2)
def load(path: Path = CONFIG) -> Rules:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rules = tuple(
        Rule(
            section=str(r["section"]),
            place=str(r["place"]),
            zones=frozenset(str(z) for z in r["zones"]),
            max_in=float(r["max_in"]),
            quote=str(r["quote"]),
            basement=str(r["basement"]),
        )
        for r in doc.get("rules") or ()
    )
    return Rules(
        rules=rules,
        level_within_in=float(doc["level_within_in"]),
        cut_bank_max_in=float(doc["cut_bank_max_ft"]) * 12.0,
    )


def rule_for(layer_id: str | None, zone: str | None, rules: Rules | None = None) -> Rule | None:
    """The exposure rule reaching a lot of ``layer_id`` in ``zone``, or None."""
    rules = load() if rules is None else rules
    if not layer_id or not zone:
        return None
    for rule in rules.rules:
        if layer_id == rule.place and zone in rule.zones:
            return rule
    return None


def exposure_facts(result: Any, rule: Rule, rules: Rules | None = None) -> dict[str, Any]:
    """The limit read on one method's result (:class:`flats.foundation.model.
    MethodResult`): on level ground the most any outside line shows, else the
    most the uphill line shows (the outside line whose ground stands highest,
    the least mean showing); the state and the words."""
    rules = load() if rules is None else rules
    fall = float(result.floor_above_low_in) - float(result.floor_above_high_in)
    outside = [ln for ln in result.lines if getattr(ln, "kind", "") != "party"]
    if fall <= rules.level_within_in or not outside:
        side, shown = "perimeter", float(result.showing_max_in)
        where = "anywhere at the perimeter (level ground)"
    else:
        up = min(outside, key=lambda ln: float(ln.showing_avg_in))
        side, shown = str(up.name), float(up.showing_max_in)
        where = f"on the uphill side (the {up.name} wall)"
    over = shown - rule.max_in
    cite = f"{rule.section}, {rule.quote}"
    if over <= 0:
        state = WITHIN
        words = (f"foundation shows {shown:.1f} in {where} on {result.method}, within the "
                 f"{rule.max_in:g} in limit ({cite})")
    elif over < rules.cut_bank_max_in:
        state = CUT
        words = (f"foundation shows {shown:.1f} in {where} on {result.method}, over the {rule.max_in:g} in limit "
                 f"({cite}); set {over:.1f} in into the slope it meets it, leaving a bank under "
                 f"{rules.cut_bank_max_in / 12:g} ft (regraded, a note)")
    else:
        state = HELD
        words = (f"foundation shows {shown:.1f} in {where} on {result.method}, over the {rule.max_in:g} in limit "
                 f"({cite}); meeting it needs a cut of {over:.1f} in, {rules.cut_bank_max_in / 12:g} ft or more, "
                 "which the screen does not draw: yellow, never green")
    return {
        "state": state,
        "section": rule.section,
        "quote": rule.quote,
        "method": str(result.method),
        "side": side,
        "shown_in": round(shown, 1),
        "max_in": rule.max_in,
        "cut_in": round(max(over, 0.0), 1),
        "fall_in": round(fall, 1),
        "words": words,
    }


def exposure_flag(facts: Mapping[str, Any] | None) -> tuple[str, str, bool] | None:
    """(flag code, reason, holds yellow) for the facts, or None where within."""
    state = (facts or {}).get("state")
    if state == CUT:
        return CUT_FLAG, CUT_REASON, False
    if state == HELD:
        return HELD_FLAG, HELD_REASON, True
    return None


__all__ = [
    "CUT",
    "CUT_FLAG",
    "CUT_REASON",
    "HELD",
    "HELD_FLAG",
    "HELD_REASON",
    "REASONS",
    "RULING",
    "STATES",
    "WITHIN",
    "Rule",
    "Rules",
    "exposure_facts",
    "exposure_flag",
    "load",
    "rule_for",
]
