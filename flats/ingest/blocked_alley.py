"""Lots whose only way in is a mapped alley no car can get through: RED (FOLLOWUPS 545).

Portland sends a lot on an alley to it for all its vehicle access (33.266.120), and
some alleys the city maps are trees, hedge, lawn or a shed on the ground. Steph,
2026-12-27, asked what colour such a lot is: "Red". A person read each lot of
``flats/config/blocked_alleys.yaml`` where its own drive would leave, so the list is
by lot and not by alley: the next lot on the same alley may meet a stretch cars use.
A lot the photos could not settle is not on it: it keeps its colour, and says so, as a
lot does whose alley is open but only grass (``notes``).

A lot nobody has read is the gap: the 577 GREENs a new plan opened in rel36 held 66 on a
blocked alley. :func:`unread` lists every GREEN on an alley that is in no list here, and
the assign step prints it, so a release sees which to read first. It moves no colour.

The measurements stay on the row; the colour, its reason and one miss are what change.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config" / "blocked_alleys.yaml"
#: The lots whose alley a person read as open.
OPEN = CONFIG.with_name("alleys_open.csv")
ALLEY_BLOCKED = "ALLEY_BLOCKED"
#: The note, and its flag. It never moves a colour.
ALLEY_SURFACE = "ALLEY_SURFACE"
FLAG = "ALLEY-SURFACE"
COLUMNS = ("colour", "triage", "if_signed", "reasons", "if_signed_reasons", "binds", "forms")


def load(path: Path = CONFIG, part: str = "lots") -> dict[str, str]:
    """TLID -> what a person saw in its alley: the blocked ``lots``, or the ``notes``."""
    out: dict[str, str] = {}
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if both := set(doc.get("lots") or {}) & set(doc.get("notes") or {}):
        raise ValueError(f"{path.name}: {sorted(both)} are both blocked and not")
    for tlid, saw in (doc.get(part) or {}).items():
        if not str(saw or "").strip():
            raise ValueError(f"{path.name}: {tlid!r} does not say what was seen in the alley")
        out[str(tlid).rstrip()] = str(saw).strip()
    return out


def seen(opened: Path = OPEN) -> set[str]:
    """Every lot whose alley somebody has read: blocked, noted, open, or held because two
    readers differ (``reader_holds.yaml``)."""
    from flats.ingest import reader_holds

    with opened.open(encoding="utf-8", newline="") as src:
        out = {r["tlid"].rstrip() for r in csv.DictReader(x for x in src if not x.startswith("#"))}
    return out | set(load()) | set(load(part="notes")) | {str(t).rstrip() for t in reader_holds.load()}


def unread(frame: Any, read: set[str]) -> list[str]:
    """The GREEN lots of the assign ``frame`` on a mapped alley that is in no list."""
    if not len(frame) or "observed" not in frame:
        return []
    out = set()
    for tlid, facts in frame.loc[frame["colour"] == "green", ["TLID", "observed"]].itertuples(index=False):
        # A row without its facts is asked about: the alley is not known to be absent.
        told = json.loads(facts) if isinstance(facts, str) and facts else {}
        if told.get("abuts_alley", not told) and (t := str(tlid).rstrip()) not in read:
            out.add(t)
    return sorted(out)


def noted(frame: Any, notes: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with what was seen in the alley on every row of a listed lot
    that is not RED, and those lots."""
    from flats.ingest.window_check import noted as put

    if not len(frame):
        return frame, []
    own = {
        i: (ALLEY_SURFACE, f"the alley this lot takes its cars in from: {notes[t]}")
        for i, t in frame["TLID"].map(lambda t: str(t).rstrip()).items()
        if t in notes and frame.at[i, "colour"] != "red"
    }
    return put(frame, own, FLAG), sorted({str(frame.at[i, "TLID"]).rstrip() for i in own})


def red(frame: Any, lots: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every row of a listed lot RED, and the lots whose
    colour that moved. A row already RED says this as well and keeps its own misses."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    here = frame.index[frame["TLID"].map(lambda t: str(t).rstrip() in lots)] if len(frame) else []
    if not len(here):
        return frame, []
    frame = frame.copy()
    moved: set[str] = set()
    for c in COLUMNS:
        if c in frame:
            frame[c] = frame[c].astype(object)
    for i in here:
        tlid = str(frame.at[i, "TLID"]).rstrip()
        bind = flag_plan.Bind("alley_open", None, None, None, source=f"no car can get through its alley: {lots[tlid]}")
        if frame.at[i, "colour"] != "red":
            moved.add(tlid)
        for c in ("reasons", "if_signed_reasons"):
            said = str(frame.at[i, c] or "")
            frame.at[i, c] = ",".join(dict.fromkeys([*(r for r in said.split(",") if r), ALLEY_BLOCKED]))
        held = frame.at[i, "binds"] if "binds" in frame else None
        binds = json.loads(held) if isinstance(held, str) and held else []
        frame.at[i, "binds"] = json.dumps(binds + json.loads(flag_plan.dumps(cites.cited([bind]))), separators=(",", ":"))
        frame.at[i, "colour"] = flag_plan.Colour.red.value
        frame.at[i, "triage"] = frame.at[i, "if_signed"] = "red"
        if "forms" in frame:
            frame.at[i, "forms"] = None  # neither form of the building works without a way in
    return frame, sorted(moved)
