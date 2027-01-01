"""A GREEN's parking on ground steeper than its place lets a finished parking
area be (FOLLOWUPS 667).

Washington County caps "the finished grade of a parking lot" at 5 percent, West
Linn its parking spaces at under 5, and Clackamas County advises 5
(``flats/config/parking_grade.yaml``). The slope bands hold the building and its
parking together to 5 percent, so parking steeper than that beside a flat
building passed unsaid: 183 of the 2,337 lots GREEN in those places on run 178,
the steepest 11.9 percent.

The limit is on the finished ground. Grading the parking to it is ordinary work
on all 183: 3.8 ft at the most, under the 4 ft Steph has regraded
(rulings.yaml ``2026-10-04-ignore-short-banks``). So:

* over the limit, and under 4 ft of cut or fill reaches it: the note
  PARKING-GRADE with the numbers. **The colour does not move.**
* 4 ft or more, or ground no lidar reads: YELLOW, MEASURE-PARKING-GRADE.

It runs last, on the plan the row shows. It can only lower a colour."""

from __future__ import annotations

import dataclasses
import functools
from pathlib import Path
from typing import Any

import yaml

from flats.fit.kept_plan import polygon
from flats.fit.slope import load_rules
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_PARKING_GRADE, PARKING_GRADE_NOTED, Screening, Triage

CONFIG = Path(__file__).resolve().parents[1] / "config" / "parking_grade.yaml"
NOTE, FLAG = "PARKING-GRADE", "MEASURE-PARKING-GRADE"


@functools.lru_cache(maxsize=1)
def limits() -> dict[str, dict[str, Any]]:
    """Each place that prints a limit on a parking area's slope."""
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["places"]


def checked(s: Any, lot: Any, terrain: Any) -> Any:
    """``s``, a finished answer, noted or held where it is GREEN and its parking
    is steeper than the place lets it be (module docstring)."""
    from flats.ingest import quadfit as q

    rule = limits().get(lot.layer_id)
    if rule is None or terrain is None or not q._shown_green(s):
        return s
    limit, deep = float(rule["max_pct"]), load_rules().min_bank_ft
    court = polygon((s.drawing or {}).get("court"))
    got = None if court is None else terrain.regrade(court, limit)
    if got is None:
        return _with(s, FLAG, CLOSER_LOOK_PARKING_GRADE, f"the slope of the ground under the parking could not be read, against the {limit:g} percent allowed ({rule['quote']})")
    if got.pct <= limit:
        return s
    said = (
        f"the ground under the parking falls {got.pct:.1f} percent, against the {limit:g} percent a finished parking "
        f"area may here ({rule['quote']}); grading it takes up to {got.depth_ft:.1f} ft of cut or fill"
    )
    if got.depth_ft < deep:
        return _with(s, NOTE, PARKING_GRADE_NOTED, said)
    return _with(s, FLAG, CLOSER_LOOK_PARKING_GRADE, f"{said}, {deep:g} ft or more")


def _with(s: Any, code: str, reason: str, source: str) -> Any:
    flag = flag_plan.Flag(code, flag_plan.LOT, reason, source=source)

    def change(x: Screening) -> Screening:
        if any(f.code == code for f in x.flags):
            return x
        x = dataclasses.replace(x, flags=(*x.flags, flag))
        if code == NOTE:
            return x
        return dataclasses.replace(
            x, triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if reason in x.reasons else (*x.reasons, reason),
        )

    return dataclasses.replace(s, screening=change(s.screening), signed=change(s.signed))


__all__ = ["FLAG", "NOTE", "checked", "limits"]
