"""Holding an assign row YELLOW after the scan, with the reason and its flag.

Some answers are read at the assign step, off the lot table or a small layer,
so the colour does not wait for the next scan: graves on part of a lot
(:mod:`flats.ingest.cemetery`), a $0 roll that may be common land
(:func:`flats.geom.roll.unsold_hold`). They all hold a row the same way: a RED
row is left alone, any other goes YELLOW with one more reason and flag, and
nothing else on it changes.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from flats.ingest.lot_map import HOLD_COLUMNS


def hold(row: Mapping[str, Any], flag_code: str, reason: str, source: str) -> dict[str, Any]:
    """An assign ``row`` that is not RED, held YELLOW: ``reason`` and its flag
    (``source``: the flag's own words) are added, nothing else changes."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    parts = {"lot": str(row["TLID"]).rstrip(), "design": row.get("design")}
    flag = flag_plan.make(flag_code, reason, parts, source=source)
    flag_plan.validate([flag])
    flags = json.loads(row.get("flags") or "[]") + json.loads(flag_plan.dumps(cites.cited([flag])))

    def and_reason(said: Any) -> str:
        return ",".join(dict.fromkeys([*(r for r in str(said or "").split(",") if r), reason]))

    def not_green(said: Any) -> Any:
        return "unknown" if said == "green" else said

    return {
        **row,
        "colour": flag_plan.Colour.yellow.value,
        "triage": not_green(row.get("triage")),
        "if_signed": not_green(row.get("if_signed")),
        "reasons": and_reason(row.get("reasons")),
        "if_signed_reasons": and_reason(row.get("if_signed_reasons")),
        "flags": json.dumps(flags, separators=(",", ":")),
    }


def held(frame: Any, holds: Mapping[str, str], flag_code: str, reason: str) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every row of a lot in ``holds`` (TLID -> the
    flag's words) that is not RED held (:func:`hold`), and those lots."""
    at: dict[Any, dict[str, Any]] = {}
    lots: set[str] = set()
    ours = frame["TLID"].map(lambda t: str(t).rstrip() in holds) if len(frame) else []
    for i in frame.index[ours] if len(frame) else ():
        if frame.at[i, "colour"] == "red":
            continue
        tlid = str(frame.at[i, "TLID"]).rstrip()
        at[i] = hold({c: frame.at[i, c] for c in HOLD_COLUMNS}, flag_code, reason, holds[tlid])
        lots.add(tlid)
    if at:
        frame = frame.copy()
        for c in HOLD_COLUMNS[1:]:
            frame[c] = frame[c].astype(object)
            frame.loc[list(at), c] = [r[c] for r in at.values()]
    return frame, sorted(lots)
