"""The newest county lot map against the outlines the screen measured.

A county scan is measured on one copy of the lot map and stands for weeks.
Meanwhile lots are divided, merged and trimmed, and a GREEN lot that has lost
its back yard to a new lot is a false GREEN (FOLLOWUPS 332: ten of twelve in
one blind read of the greens). A release therefore compares every measured
lot with the newest map held, whether or not anything was scanned again:

* ``gone``       -- no lot has the number any more and its ground is not one
  lot under a new number;
* ``cut``        -- the lot is there and a piece of the ground measured is no
  longer in it, :data:`LOST_FT` or more across at its widest place;
* ``moved``      -- the same outline drawn elsewhere, up to :data:`SLID_FT`;
* ``renumbered`` -- a new number on the same ground;
* ``grew``       -- it took ground in that much and lost none.

``gone`` and ``cut`` hold a GREEN lot until it is measured again
(:func:`hold`, called by :mod:`flats.ingest.assign`); the others are
written down and hold nothing. Every other colour keeps its answer.

The county also redraws lines without anyone moving a fence, and that must
not hold a lot. Measured on the 455,839 lots of the 2026-10-01 scan against
the 2026-11-14 map: 99.6% are identical and 1,617 differ. Of those redrawn in
place 73 lost a sliver 0.05 to 0.4 ft wide; the losses then start at 0.6 ft
and run to whole back yards. The other kind of redraw slides a neighbourhood
(1N3E32CA in Gresham by 10 to 15 ft, 22E28AB in Oregon City by 1 to 4, 1S115BB
by 4 to 10): there each lot is its old self somewhere else, to 0.6 ft, so the
outline is first laid on the new one corner to corner and the loss read from
that. A cut lot is smaller wherever
it is laid, so a cut cannot hide in a slide. The width of the piece lost, not
its area, is what tells a sliver from a cut.

    python -m flats.ingest.lot_map --s4 data/quadfit_X/s4_lots.parquet \\
        --map data/flats/sources/2026-11-14/rlis_taxlots.geojson \\
        --out data/flats/lot_map/2026-11-14
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

READING = "lot_map.parquet"
META = "lot_map.json"
#: The reason a held lot carries, and its flag (``flats/config/flags.yaml``).
LOT_OUTLINE_CHANGED = "LOT_OUTLINE_CHANGED"
FLAG = "LOT-OUTLINE-CHANGED"
HELD = ("gone", "cut")
#: What :func:`hold` reads and writes on an assign row.
HOLD_COLUMNS = ("TLID", "colour", "triage", "if_signed", "reasons", "if_signed_reasons", "flags")
COLUMNS = ("county", "TLID", "kind", "lost_sqft", "lost_ft", "gained_sqft", "gained_ft", "now", "said")

#: The piece lost must hold a circle this wide to be a cut: above every
#: redraw in place measured, and under the foot a real strip takes.
LOST_FT = 0.75
#: How far a redraw slides a lot at most: the farthest measured is 14.9 ft.
SLID_FT = 15.0


def outlines(path: Path) -> Any:
    """The new map's outlines: frame of county, TLID, geom. A number the map
    lists twice keeps every outline, joined."""
    import pandas as pd
    import shapely
    from shapely.geometry import shape

    from flats.ingest.delta import COUNTY_NAMES, iter_features

    seen: dict[tuple[str, str], Any] = {}
    for feature in iter_features(path):
        props, geom = feature.get("properties") or {}, feature.get("geometry")
        if not geom or not props.get("TLID"):
            continue
        key = (COUNTY_NAMES.get(str(props.get("COUNTY")), str(props.get("COUNTY"))), str(props["TLID"]).rstrip())
        got = shapely.make_valid(shape(geom))
        seen[key] = shapely.union(seen[key], got) if key in seen else got
    return pd.DataFrame([(*k, g) for k, g in seen.items()], columns=["county", "TLID", "geom"])


def _less(a: Any, b: Any) -> Any:
    """The ground of ``a`` outside ``b``: areas only, no shared lines."""
    import shapely

    return shapely.buffer(shapely.difference(a, b), 0)


def _laid(a: Any, b: Any, lost_ft: float) -> tuple[Any, Any, float]:
    """What ``a`` loses and gains against ``b``, and how far it was slid to
    read that: where it lies if it loses nothing there, else laid corner on
    corner where that loses nothing (:data:`SLID_FT`), else where it lies."""
    import numpy as np
    import shapely

    lost, gained = _less(a, b), _less(b, a)
    if not _holds(lost, lost_ft):
        return lost, gained, 0.0
    old, new = a.bounds, b.bounds
    for x, y in ((0, 1), (0, 3), (2, 1), (2, 3)):
        by = np.array([new[x] - old[x], new[y] - old[y]])
        far = float(np.hypot(*by))
        if far <= SLID_FT:
            there = shapely.transform(a, lambda p, by=by: p + by)
            less = _less(there, b)
            if not _holds(less, lost_ft):
                return less, _less(b, there), far
    return lost, gained, 0.0


def _holds(pieces: Any, across: float) -> Any:
    """Which pieces hold a circle ``across`` feet wide."""
    import shapely

    return ~shapely.is_empty(shapely.buffer(pieces, -across / 2))


def _widest(pieces: Any) -> list[float]:
    """The widest circle each piece holds, in feet, to a tenth."""
    import shapely

    return [
        0.0 if g.is_empty else round(2 * shapely.maximum_inscribed_circle(g, tolerance=0.05).length, 1)
        for g in pieces
    ]


def compare(lots: Any, new: Any, *, lost_ft: float = LOST_FT) -> Any:
    """One row for every lot of ``lots`` (county, TLID, geom) the new map
    (:func:`outlines`) shows otherwise than by a redraw."""
    import numpy as np
    import pandas as pd
    import shapely

    there = {k: i for i, k in enumerate(zip(new["county"], new["TLID"]))}
    now = np.array(list(new["geom"]), dtype=object)
    old = shapely.make_valid(np.array(list(lots["geom"]), dtype=object))
    keys = list(zip(lots["county"], lots["TLID"].astype(str).str.rstrip()))
    at = np.array([there.get(k, -1) for k in keys])
    names = new["TLID"].tolist()
    rows: list[dict[str, Any]] = []

    def record(i: int, kind: str, lost: Any, gained: Any, heir: str | None) -> None:
        a, b = _widest([lost, gained])
        area = round(float(shapely.area(lost)))
        if kind == "gone":
            said = "the lot's number is no longer on the map, and its ground is not one lot under a new number"
        elif kind == "cut":
            said = f"{area:,} sq ft of the ground measured is no longer in the lot, a piece {a:g} ft across at its widest"
        elif kind == "moved":
            said = "the same outline, drawn elsewhere"
        elif kind == "renumbered":
            said = f"the same ground is now {heir}"
        else:
            said = f"the lot took in {round(float(shapely.area(gained))):,} sq ft and lost none"
        rows.append({
            "county": keys[i][0], "TLID": keys[i][1], "kind": kind,
            "lost_sqft": area, "lost_ft": a,
            "gained_sqft": round(float(shapely.area(gained))), "gained_ft": b,
            "now": heir, "said": said,
        })

    here = np.flatnonzero(at >= 0)
    if len(here):
        a, b = old[here], now[at[here]]
        moved = ~shapely.equals_exact(shapely.normalize(a), shapely.normalize(b), 0.01)
        here, a, b = here[moved], a[moved], b[moved]
        for i, one, other in zip(here.tolist(), a, b):
            lost, gained, slid = _laid(one, other, lost_ft)
            kind = (
                "cut" if _holds(lost, lost_ft)
                else "grew" if _holds(gained, lost_ft)
                else "moved" if slid
                else None
            )
            if kind:
                record(i, kind, lost, gained, None)
    missing = np.flatnonzero(at < 0)
    if len(missing):
        tree = shapely.STRtree(now)
        for i in missing:
            near = [j for j in tree.query(old[i], predicate="intersects") if new["county"].iat[j] == keys[i][0]]
            shares = shapely.area(shapely.intersection(old[i], now[near])) if near else []
            best = near[int(np.argmax(shares))] if near else None
            lost, gained = old[i], shapely.Polygon()
            if best is not None:
                lost, gained, _slid = _laid(old[i], now[best], lost_ft)
            same = best is not None and not _holds(lost, lost_ft) and not _holds(gained, lost_ft)
            record(int(i), "renumbered" if same else "gone", lost, gained, names[best] if same else None)
    return pd.DataFrame(rows, columns=list(COLUMNS))


def read(path: Path) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    """The reading as ``(county, TLID)`` -> row, and what it was read from."""
    import pandas as pd

    frame = pd.read_parquet(path / READING)
    frame = frame.astype(object).where(frame.notna(), None)
    return (
        {(str(r["county"]), str(r["TLID"])): r for r in frame.to_dict("records")},
        json.loads((path / META).read_text(encoding="utf-8")),
    )


def hold(row: dict[str, Any], reading: dict[str, Any], map_date: str) -> dict[str, Any]:
    """A GREEN ``row`` (an assign row) held on ``reading``: YELLOW, nothing
    else on it changed. Its answer was true of an outline that has gone."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    flag = flag_plan.make(
        FLAG,
        LOT_OUTLINE_CHANGED,
        {"lot": str(row["TLID"]).rstrip()},
        source=f"county lot map of {map_date}: {reading['said']}",
    )
    flag_plan.validate([flag])
    flags = json.loads(row.get("flags") or "[]") + json.loads(flag_plan.dumps(cites.cited([flag])))

    def and_reason(said: Any) -> str:
        return ",".join([*(r for r in str(said or "").split(",") if r), LOT_OUTLINE_CHANGED])

    return {
        **row,
        "colour": flag_plan.Colour.yellow.value,
        "triage": "unknown" if row.get("triage") == "green" else row.get("triage"),
        "if_signed": "unknown",
        "reasons": and_reason(row.get("reasons")),
        "if_signed_reasons": and_reason(row.get("if_signed_reasons")),
        "flags": json.dumps(flags, separators=(",", ":")),
    }


def run(s4: Path, map_: Path, out: Path, *, log: Any = print) -> dict[str, Any]:
    import pandas as pd
    import shapely

    from flats.ingest.delta import COUNTY_NAMES

    started = time.monotonic()
    lots = pd.read_parquet(s4, columns=["TLID", "COUNTY", "wkb"])
    lots = pd.DataFrame({
        "county": [COUNTY_NAMES.get(str(c), str(c)) for c in lots["COUNTY"]],
        "TLID": lots["TLID"],
        "geom": shapely.from_wkb(lots["wkb"].to_numpy()),
    })
    new = outlines(map_)
    log(f"lot map: {len(new):,} lots on {map_}, {len(lots):,} measured")
    got = compare(lots, new)
    out.mkdir(parents=True, exist_ok=True)
    got.to_parquet(out / READING, index=False)
    meta = {
        "map": str(map_),
        "map_date": map_.parent.name,
        "s4": str(s4),
        "lots": int(len(lots)),
        "lost_ft": LOST_FT,
        "by_kind": {f"{c}:{k}": int(n) for (c, k), n in sorted(Counter(zip(got["county"], got["kind"])).items())},
        "seconds": round(time.monotonic() - started, 1),
    }
    (out / META).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log("lot map: " + (", ".join(f"{k} {n:,}" for k, n in meta["by_kind"].items()) or "nothing changed"))
    return meta


def held(frame: Any, readings: Mapping[tuple[str, str], dict[str, Any]],
         county_of: Mapping[str, str], map_date: str) -> tuple[Any, dict[str, str]]:
    """The assign ``frame`` with every GREEN row the reading holds held
    (:func:`hold`), and the held lots with their kind. A lot whose county is
    not told apart is held on any county's lot of its number."""
    lots: dict[str, str] = {}
    anywhere = {t: r for (_, t), r in readings.items() if r["kind"] in HELD}
    at: dict[Any, dict[str, Any]] = {}
    for i in frame.index[frame["colour"] == "green"]:
        tlid = str(frame.at[i, "TLID"]).rstrip()
        got = readings.get((county_of[tlid], tlid)) if tlid in county_of else anywhere.get(tlid)
        if got is not None and got["kind"] in HELD:
            at[i] = hold({c: frame.at[i, c] for c in HOLD_COLUMNS}, got, map_date)
            lots[tlid] = got["kind"]
    if at:
        frame = frame.copy()
        for c in HOLD_COLUMNS[1:]:
            frame[c] = frame[c].astype(object)
            frame.loc[list(at), c] = [r[c] for r in at.values()]
    return frame, lots


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--s4", type=Path, required=True, help="the s4_lots.parquet whose outlines were measured")
    ap.add_argument("--map", type=Path, required=True, help="the newest snapshot's rlis_taxlots.geojson")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    run(args.s4, args.map, args.out, log=lambda m: print(m, flush=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
