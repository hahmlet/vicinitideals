"""The lots a scan skips until something can move them (FOLLOWUPS 293).

Steph DECIDED 2026-12-18, after the rel20 measurements (red lots missing the
fit by more than 10 ft took 42% of a full run's time, big built-up lots 12%):

* **Sleeping reds.** A lot is asleep when, in the last finished assign, every
  row of it is RED with the fit deciding (``dominant == "fit_ft"``) and the
  fit missing by more than :data:`SLEEP_MISS_FT` (``fit_slack_ft < -10``).
  The building is fixed (Steph 2026-12-13), so such a miss moves only when a
  rule of its place or zone moves. A sleeping lot is skipped by full scans
  and by change scans of the screen's main path; a change that reaches its
  place or zone wakes it (:data:`WAKE_KINDS`, :mod:`flats.ingest.reach`'s own
  reasons), and the sweep wakes every lot.
* **On hold.** A lot of an acre or more (:data:`HOLD_SQFT`, the lot table's
  area) whose occupancy label is ``larger`` (:mod:`flats.ingest.occupancy`:
  apartments, commercial, a church, a school...) and which is not church land
  (:mod:`flats.ingest.church`) waits for a multi-building plan. It is skipped
  by every scan but the sweep, keeps its colour, and the lot page and the
  Lots page mark it "on hold". Vacant, teardown, house and unclear big lots
  are scanned as before. Without the church reading nothing goes on hold:
  Steph's order was "build the tag, then turn on grey".
* **The sweep** (``--sweep``, every :data:`SWEEP_DAYS` days) screens every
  lot, asleep or on hold, and is the net for a red frozen wrong.

**It never creates a GREEN.** A skipped lot keeps its last answer (the splice
carries the base run's rows). A sleeping lot is RED. A lot on hold that is
GREEN on any row or verdict is still screened in every scan -- reach's green
guard: a GREEN nobody re-checks could outlive the rule that made it. So
skipping can only leave a RED or YELLOW standing until the sweep.

Nothing here screens a lot or changes an answer; it only says which lots a
scan list leaves out, and why.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

#: A RED fit miss deeper than this sleeps (Steph 2026-12-18: "a fit miss over 10 ft").
SLEEP_MISS_FT = 10.0
#: The deciding check a sleeping lot must have.
SLEEP_DOMINANT = "fit_ft"
#: One acre: a lot this big with a ``larger`` current use is on hold.
HOLD_SQFT = 43_560.0
#: The occupancy label that puts a big lot on hold.
HOLD_LABEL = "larger"
#: The full sweep of every lot, asleep or on hold: every three months.
SWEEP_DAYS = 91
#: reach's reason families that wake a sleeping lot: a change to its place or
#: zone, a hand-declared reach, or the lot's own row or input.
WAKE_KINDS = frozenset({"place", "zone", "declared", "row", "input"})
#: The answer columns: a GREEN on any of them keeps a lot in every scan.
VERDICTS = ("colour", "triage", "if_signed")
SLEEPING = "sleeping"
ON_HOLD = "on_hold"
#: The list the bridge leaves out (``python -m flats.ingest.quadfit --asleep``).
ASLEEP_FILE = "asleep.txt"
#: Why each lot is out: ``TLID,why``.
ASLEEP_CSV = "asleep.csv"

#: What the lot page and the Lots page say of a lot on hold.
HOLD_WORDS = "On hold: wants a multi-building plan"
HOLD_WHY = (
    "An acre or more with a large building or several on it today (apartments, offices, a school...). "
    "Scans skip it until a plan with more than one building exists; it keeps the colour it has, and the "
    "quarterly sweep of every lot still screens it."
)


def _num(value: Any) -> float | None:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return None if n != n else n


def sleeps(colour: Any, dominant: Any, fit_slack_ft: Any) -> bool:
    """One row: RED, the fit deciding, and the fit missing by more than :data:`SLEEP_MISS_FT`."""
    if str(colour or "").strip().lower() != "red" or str(dominant or "") != SLEEP_DOMINANT:
        return False
    slack = _num(fit_slack_ft)
    return slack is not None and slack < -SLEEP_MISS_FT


def on_hold(area_sqft: Any, label: Any, church: bool) -> bool:
    """One lot: an acre or more, a ``larger`` current use, not church land."""
    area = _num(area_sqft)
    return area is not None and area >= HOLD_SQFT and label == HOLD_LABEL and not church


def _tlids(frame: Any) -> Any:
    return frame["TLID"].astype(str).str.rstrip()


def greens(frame: Any) -> set[str]:
    """TLIDs with a GREEN on any row and any answer column."""
    cols = [c for c in VERDICTS if c in frame.columns]
    if not cols:
        return set()
    green = (frame[cols].astype(str).apply(lambda c: c.str.strip().str.lower()) == "green").any(axis=1)
    return set(_tlids(frame)[green.to_numpy()])


def sleeping(frame: Any) -> set[str]:
    """TLIDs asleep in an assign frame: every row sleeps, and none is GREEN anywhere."""
    if not {"TLID", "colour", "dominant", "fit_slack_ft"} <= set(frame.columns):
        return set()
    ok = [sleeps(c, d, s) for c, d, s in zip(frame["colour"], frame["dominant"], frame["fit_slack_ft"])]
    import pandas as pd

    every = pd.Series(ok, index=_tlids(frame).to_numpy()).groupby(level=0).all()
    return set(every[every].index) - greens(frame)


def holding(lots: Any, labels: Mapping[tuple[str, str], str], church: set[tuple[str, str]]) -> set[str]:
    """TLIDs on hold. ``lots`` holds ``county``, ``tlid`` and ``area_sqft``; a TLID
    shared by two counties is on hold only when every lot under it is."""
    import pandas as pd

    if not len(lots):
        return set()
    county = lots["county"].astype(str).to_numpy()
    tlid = lots["tlid"].astype(str).str.rstrip().to_numpy()
    ok = [on_hold(a, labels.get((c, t)), (c, t) in church) for c, t, a in zip(county, tlid, lots["area_sqft"])]
    every = pd.Series(ok, index=tlid).groupby(level=0).all()
    return set(every[every].index)


@dataclass
class Asleep:
    """The lots one scan list may leave out, read off the last finished assign."""

    sleeping: frozenset[str] = frozenset()
    on_hold: frozenset[str] = frozenset()
    #: Lots GREEN anywhere: never left out.
    green: frozenset[str] = frozenset()
    church: int | None = None
    notes: dict[str, Any] = field(default_factory=dict)

    def skipped(self, reasons: Mapping[str, Sequence[str]] | None = None, *, sweep: bool = False) -> tuple[dict[str, str], dict[str, Any]]:
        """``({TLID: why}, counts)``: the lots this scan leaves out.

        ``reasons`` is reach's per-lot reasons (``place:...``, ``zone:...``);
        a sleeping lot one of :data:`WAKE_KINDS` reaches wakes. A lot on hold
        wakes only for the sweep; one GREEN anywhere is never left out."""
        reasons = reasons or {}
        woke = {t for t in self.sleeping if any(r.split(":", 1)[0] in WAKE_KINDS for r in reasons.get(t, ()))}
        out: dict[str, str] = {}
        if not sweep:
            out.update({t: SLEEPING for t in self.sleeping - woke - self.green})
            out.update({t: ON_HOLD for t in self.on_hold - self.green})
        counts = {
            "sweep": sweep,
            "sleeping": len(self.sleeping),
            "woke": len(self.sleeping) if sweep else len(woke),
            "slept": sum(1 for w in out.values() if w == SLEEPING),
            "on_hold": len(self.on_hold),
            "on_hold_skipped": sum(1 for w in out.values() if w == ON_HOLD),
            "on_hold_green_screened": len(self.on_hold & self.green),
            "church_lots": self.church,
            "left_out": len(out),
            **self.notes,
        }
        return out, counts


def _path(given: Path | None, meta: Mapping[str, Any], key: str) -> Path | None:
    if given is not None:
        return given
    value = meta.get(key)
    return Path(value) if value else None


def read(
    assign: Path,
    *,
    occupancy: Path | None = None,
    church: Path | None = None,
    normalized: Path | None = None,
    log: Callable[[str], None] = print,
) -> Asleep:
    """The sleeping and on-hold lots of a finished assign folder.

    ``occupancy``, ``church`` and ``normalized`` default to the files the
    assign's ``meta.json`` names. Without the occupancy build, the church
    reading or the lot table, nothing is on hold (and ``notes`` says why)."""
    import pandas as pd
    import pyarrow.parquet as pq

    assign = Path(assign)
    meta_file = assign / "meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
    have = set(pq.read_schema(assign / "lots.parquet").names)
    want = ["TLID", "colour", "triage", "if_signed", "dominant", "fit_slack_ft"]
    frame = pd.read_parquet(assign / "lots.parquet", columns=[c for c in want if c in have])
    frame = frame[frame["TLID"].notna()]
    asleep = sleeping(frame)
    green = greens(frame)
    notes: dict[str, Any] = {}
    occupancy = _path(occupancy, meta, "occupancy")
    church = _path(church, meta, "church")
    normalized = _path(normalized, meta, "normalized")
    held: set[str] = set()
    church_count = None
    lacking = [name for name, p in (("occupancy", occupancy), ("church", church), ("normalized", normalized)) if p is None]
    if lacking:
        notes["on_hold_off"] = f"no {', '.join(lacking)} reading: nothing is on hold"
    else:
        from flats.ingest import church as church_land
        from flats.ingest.occupancy import read_labels

        assert occupancy is not None and church is not None and normalized is not None
        lot_file = normalized / "lots.parquet" if normalized.is_dir() else normalized
        lots = pd.read_parquet(lot_file, columns=["county", "tlid", "area_sqft"])
        tagged = church_land.keys(church) or set()
        church_count = len(tagged)
        held = holding(lots, read_labels(occupancy), tagged)
        notes["on_hold_from"] = {"occupancy": str(occupancy), "church": str(church), "normalized": str(lot_file)}
    log(f"asleep: {len(asleep):,} sleeping reds, {len(held):,} lots on hold"
        + (f" ({notes['on_hold_off']})" if "on_hold_off" in notes else ""))
    return Asleep(frozenset(asleep), frozenset(held), frozenset(green), church_count, notes)


def write(out: Path, skipped: Mapping[str, str]) -> None:
    """``asleep.txt`` (one TLID a line: what the bridge leaves out) and ``asleep.csv`` (why)."""
    out.mkdir(parents=True, exist_ok=True)
    order = sorted(skipped)
    (out / ASLEEP_FILE).write_text("".join(f"{t}\n" for t in order), encoding="utf-8")
    (out / ASLEEP_CSV).write_text("TLID,why\n" + "".join(f"{t},{skipped[t]}\n" for t in order), encoding="utf-8")


def read_list(path: Path | None) -> set[str]:
    """The TLIDs of an ``asleep.txt`` (or the folder holding one); empty for None."""
    if path is None:
        return set()
    p = Path(path)
    if p.is_dir():
        p = p / ASLEEP_FILE
    return {t.strip() for t in p.read_text(encoding="utf-8").splitlines() if t.strip()}


__all__ = [
    "ASLEEP_CSV",
    "ASLEEP_FILE",
    "Asleep",
    "HOLD_LABEL",
    "HOLD_SQFT",
    "HOLD_WORDS",
    "ON_HOLD",
    "SLEEPING",
    "SLEEP_MISS_FT",
    "SWEEP_DAYS",
    "WAKE_KINDS",
    "greens",
    "holding",
    "on_hold",
    "read",
    "read_list",
    "sleeping",
    "sleeps",
    "write",
]
