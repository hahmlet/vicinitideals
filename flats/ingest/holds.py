"""Holding an assign row YELLOW after the scan, with the reason and its flag.

Some answers are read at the assign step, off the lot table or a small layer,
so the colour does not wait for the next scan: graves on part of a lot
(:mod:`flats.ingest.cemetery`), a $0 roll that may be common land
(:func:`flats.geom.roll.unsold_hold`). They all hold a row the same way: a RED
row is left alone, any other goes YELLOW with one more reason and flag, and
nothing else on it changes.

One hold goes the other way (:func:`unsettled`): a lot RED only on a rule whose
exception was answered from a list found faulty goes back to YELLOW.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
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


def red(frame: Any, lots: Mapping[str, str], check: str, reason: str, *, moves_only: bool = False) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every row of a lot in ``lots`` (TLID -> why) RED on one more
    miss, ``check``, and the lots whose colour that moved. A row already RED says this as well
    and keeps its own misses; with ``moves_only`` it is left alone."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    here = frame.index[frame["TLID"].map(lambda t: str(t).rstrip() in lots)] if len(frame) and lots else []
    if moves_only:
        here = [i for i in here if frame.at[i, "colour"] != "red"]
    if not len(here):
        return frame, []
    frame = frame.copy()
    moved: set[str] = set()
    for c in ("colour", "triage", "if_signed", "reasons", "if_signed_reasons", "binds", "forms"):
        if c in frame:
            frame[c] = frame[c].astype(object)
    for i in here:
        tlid = str(frame.at[i, "TLID"]).rstrip()
        bind = flag_plan.Bind(check, None, None, None, source=lots[tlid])
        if frame.at[i, "colour"] != "red":
            moved.add(tlid)
        for c in ("reasons", "if_signed_reasons"):
            said = str(frame.at[i, c] or "")
            frame.at[i, c] = ",".join(dict.fromkeys([*(r for r in said.split(",") if r), reason]))
        held = frame.at[i, "binds"] if "binds" in frame else None
        binds = json.loads(held) if isinstance(held, str) and held else []
        frame.at[i, "binds"] = json.dumps(binds + json.loads(flag_plan.dumps(cites.cited([bind]))), separators=(",", ":"))
        frame.at[i, "colour"] = flag_plan.Colour.red.value
        frame.at[i, "triage"] = frame.at[i, "if_signed"] = "red"
        if "forms" in frame:
            frame.at[i, "forms"] = None  # neither form of the building works without a way in
    return frame, sorted(moved)


#: Portland's 90 ft of street for a deep site (PCC 33.120.206.C,
#: ``or/multnomah/portland/33.120/33.120.206.txt#L10-L18``), asked at the scan with
#: its exception answered from ``pdx_frontage_neighbours.csv``. The city has not settled
#: what counts as the site, so no lot stands RED on it (FOLLOWUPS 605); a lot last
#: scanned with the old list, which answered no, may still come in RED.
FRONTAGE_CHECK = "min_frontage_ft"
FRONTAGE_REASON, FRONTAGE_FLAG = "FRONTAGE_90_UNSETTLED", "ACCESS-FRONTAGE-90-UNSETTLED"
FRONTAGE_WORDS = (
    "The city's 90 ft street-width rule may stop four homes here: the city has not settled what counts as the site. Portland "
    "asks 90 ft of street of a site over 160 ft deep in this area, unless every lot beside it is built up enough or zoned for houses"
)
#: Misses of the one plan drawn, not of the lot: with the 90 ft missed no plan could
#: pass, so none was looked for that clears them.
OF_THE_PLAN = frozenset({"fire_access_ft", "front_setback_max_ft", "foundation_steps_cap"})
#: The columns :func:`unsettled` writes besides :data:`HOLD_COLUMNS`.
_BINDS = ("binds", "forms", "failing", "unchecked", "head", "dominant")


def _checks(binds: Any) -> list[str]:
    return [b["check"] for b in binds or ()]


def _csv(text: Any) -> list[str]:
    return [x for x in str(text).split(",") if x] if isinstance(text, str) else []


def unsettled(frame: Any, lots: Collection[str], fact: str) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every row of ``lots`` that is RED on
    :data:`FRONTAGE_CHECK`, its ``fact`` answered no by the list, put back to
    YELLOW, and those lots. A row that misses anything else but the drawn plan's
    own spot (:data:`OF_THE_PLAN`) stays RED, a row that is not RED is untouched,
    and none can come out GREEN: each carries the flag."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    if not len(frame) or not {"binds", "observed"} <= set(frame.columns):
        return frame, []
    at: dict[Any, dict[str, Any]] = {}
    for i in frame.index[(frame["colour"] == "red") & frame["TLID"].map(lambda t: str(t).rstrip() in lots)]:
        text, told = frame.at[i, "binds"], frame.at[i, "observed"]
        missed = set(_checks(json.loads(text))) if isinstance(text, str) and text else set()
        facts = json.loads(told) if isinstance(told, str) and told else {}
        if FRONTAGE_CHECK not in missed or missed - OF_THE_PLAN - {FRONTAGE_CHECK} or facts.get(fact) is not False:
            continue
        was = {c: frame.at[i, c] for c in (*HOLD_COLUMNS, *_BINDS) if c in frame} | {"design": frame.at[i, "design"]}
        words = FRONTAGE_WORDS
        if missed - {FRONTAGE_CHECK}:
            words += ". The plan shown also misses other rules where it is drawn, and no better spot was looked for"
        failing = [c for c in _csv(was.get("failing")) if c != FRONTAGE_CHECK]
        row = {
            **was, "colour": flag_plan.Colour.yellow.value, "binds": None, "failing": ",".join(failing),
            **{c: "unknown" if was[c] == "red" else was[c] for c in ("triage", "if_signed")},
            "unchecked": ",".join(dict.fromkeys([*_csv(was.get("unchecked")), FRONTAGE_CHECK])),
            "head": (failing or [None])[0] if was.get("head") == FRONTAGE_CHECK else was.get("head"),
            "dominant": None if was.get("dominant") == FRONTAGE_CHECK else was.get("dominant"),
        }
        flag = flag_plan.make(FRONTAGE_FLAG, FRONTAGE_REASON, {"lot": flag_plan.LOT}, source=words)
        of_form = json.loads(flag_plan.dumps(cites.cited([flag])))
        if isinstance(was.get("forms"), str) and was["forms"]:
            forms = json.loads(was["forms"])
            for name, form in forms.items():
                if not isinstance(form, dict) or FRONTAGE_CHECK not in _checks(form.get("binds")):
                    continue
                left = [b for b in form["binds"] if b["check"] != FRONTAGE_CHECK]
                if name == forms.get("kept"):
                    left = []
                form["binds"] = left
                if not left:
                    form["colour"] = flag_plan.Colour.yellow.value
                    form["flags"] = [*(form.get("flags") or ()), *of_form]
            row["forms"] = json.dumps(forms, separators=(",", ":"))
        at[i] = hold(row, FRONTAGE_FLAG, FRONTAGE_REASON, words)
    if at:
        frame = frame.copy()
        for c in (*HOLD_COLUMNS[1:], *(c for c in _BINDS if c in frame)):
            frame[c] = frame[c].astype(object)
            for i, r in at.items():
                frame.at[i, c] = r[c]
    return frame, sorted({str(r["TLID"]).rstrip() for r in at.values()})
