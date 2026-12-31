"""Short street lines of a lot that lie on the lot next door (FOLLOWUPS 650).

A wall faced by less than 5 ft of street line owed no windows. No code says so: Portland's
street lot line is "a lot line, or segment of a lot line, that abuts a street"
(33.910.030). So the least length (``facing_min_ft`` in ``window_rules.yaml``) is what the
tax map's own error is, and the ground beside each short piece is asked instead:

* the right-of-way, a tract, a railroad, or ground on no tax lot along it: a street line at
  any length. So is ground nobody could read;
* another owner's lot along it (:func:`lies_on`): no street line, whatever the lot table
  called it. The street only touches its end, at the corner where the two lots and the
  street meet.

``flats/config/short_lines.jsonl`` holds the second kind, one row a line::

    {"tlid", "line": [x1, y1, x2, y2], "on": ["1S205BD06500"]}

A line along a private drive is never asked: such a street lies on somebody's lot, so
the lot next door says nothing of it (21E02DC04600; :mod:`flats.ingest.drive_off` asks those).

:data:`READ` holds the ones the lines of the tax map cannot tell and somebody read. Nothing
but the window check reads either of the two. Rebuilt when the lot table or the county's lots change::

    python -m flats.ingest.short_lines --s4 ... --s1 ... --out ...
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from flats.ingest import side_lanes
from flats.ingest.drive_off import _ROAD, SCRAP_SQFT

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "flats" / "config" / "short_lines.jsonl"

#: Street lines shorter than this are asked, ft: the corner cuts and jogs. A longer one the
#: lot table read off the street's own middle.
SHORT_FT = 20.0
#: How far two tax lots' outlines of one line lie apart, ft.
SAME_LINE_FT = 0.3
#: The share of the line the lot next door has to lie along.
ALONG = 0.9
#: It has to be ground, not a hair of it between the line and the street: this far out from the
#: line, or this part of a line too short for that, it still takes :data:`TAPER` of the
#: line's length. It runs off to a point where the street cuts across it, so at a quarter of
#: the length out a corner cut at 45 degrees leaves three quarters (1S205BD06600), and the
#: tip of a lot along a street's curve nothing (1N2E35BD  -07700). The second kind is left
#: to :data:`READ`.
OUT_FT, OUT_PART, TAPER = 3.0, 0.25, 0.65

Line = tuple[float, float, float, float]
#: Lines read by hand: lot -> (the line, what was read).
READ: Mapping[str, tuple[tuple[Line, str], ...]] = {
    # Multnomah County's tax map 1N2E35BD (3/13/2025), read 2026-12-30.
    "1N2E35BD  -07700": (((7681941.2, 685162.8, 7681940.7, 685147.9), (
        "The printed west line of the plat next door (Espedal) is 223.78 ft: 50.00 ft of NE Oregon St, "
        "then 173.78 ft of its lot 1 (tax lot 7600). The 50.00 ft end at this lot's own corner, 25 + 25 ft "
        "across Oregon St, and there the street's curve begins: this whole line is lot 1's.")),),
}


def _same(e: Sequence[Any], line: Sequence[float], ft: float) -> bool:
    a, b = line[:2], line[2:4]
    return (math.dist(e[:2], a) <= ft and math.dist(e[2:4], b) <= ft) or (math.dist(e[:2], b) <= ft and math.dist(e[2:4], a) <= ft)


@lru_cache(maxsize=2)
def load(path: Path = PATH) -> Mapping[str, tuple[Line, ...]]:
    """Lot -> its short lines that are no street's, the ones read by hand among them."""
    got: dict[str, list[Line]] = {t: [line for line, _ in rows] for t, rows in READ.items()}
    with path.open(encoding="utf-8") as fh:
        for text in fh:
            row = json.loads(text)
            if len(row["line"]) != 4 or not row["on"]:
                raise ValueError(f"{path}: {text.strip()}: no line this can read")
            got.setdefault(row["tlid"].rstrip(), []).append(tuple(map(float, row["line"])))
    return {t: tuple(lines) for t, lines in got.items()}


def off(tlid: str, edges: Sequence[Sequence[Any]], kinds: Sequence[str | None]) -> list[int]:
    """Which of a lot's lines lie on the lot next door and are no street's."""
    held = load().get(tlid.rstrip(), ())
    if not held:
        return []
    return [k for k in short(edges, kinds) if any(_same(edges[k], line, 0.5) for line in held)]


def short(edges: Sequence[Sequence[Any]], kinds: Sequence[str | None]) -> list[int]:
    """The lines of a lot that are asked: the short ones on a public street."""
    return [
        k for k, (e, kind) in enumerate(zip(edges, kinds, strict=True))
        if e[4] == "F" and kind == "street" and 0 < math.dist(e[:2], e[2:4]) < SHORT_FT
    ]


def lies_on(line: Line, out: tuple[float, float], lots: Mapping[str, Any]) -> list[str]:
    """Which of ``lots`` (number -> outline), the private lots beside it, a line lies on, or
    nothing where they do not take the whole of it, or are but a hair of ground beside it,
    the way ``out`` points."""
    import shapely
    from shapely.geometry import LineString

    at = LineString([line[:2], line[2:4]])
    ft = min(OUT_FT, OUT_PART * at.length)
    away = shapely.transform(at, lambda p: p + [out[0] * ft, out[1] * ft])
    near = {t: g for t, g in lots.items() if at.intersection(g.buffer(SAME_LINE_FT)).length > SAME_LINE_FT * 2}
    if not near:
        return []
    whole = shapely.union_all(list(near.values()))
    if at.intersection(whole.buffer(SAME_LINE_FT)).length < ALONG * at.length or away.intersection(whole).length < TAPER * at.length:
        return []
    return sorted(near)


# --- building the file -------------------------------------------------------------------------


def outward(edges: Sequence[Sequence[Any]], k: int) -> tuple[float, float]:
    turn = 1.0 if sum(e[0] * e[3] - e[2] * e[1] for e in edges) > 0 else -1.0
    x1, y1, x2, y2 = edges[k][:4]
    ft = math.hypot(x2 - x1, y2 - y1)
    return turn * (y2 - y1) / ft, -turn * (x2 - x1) / ft


def rows(asks: Iterable[tuple[str, Sequence[Sequence[Any]], Sequence[str | None]]], lots: Iterable[tuple[Sequence[str], Sequence[float], Sequence[float], Any]]) -> list[dict[str, Any]]:
    """The file's rows. ``asks``: lot, its lines and their kinds. ``lots``: batches of tax lots, names,
    building values, areas and outlines. Only a lot with a building on it is the lot next
    door for sure: an empty one may be a tract or the street's own land."""
    import shapely
    from shapely.geometry import LineString

    seen: set[tuple[str, tuple[float, ...]]] = set()
    want: list[tuple[str, Line, tuple[float, float]]] = []
    for tlid, edges, kinds in asks:
        for k in short(edges, kinds):
            line = tuple(round(float(v), 1) for v in edges[k][:4])
            if (tlid, line) not in seen:
                seen.add((tlid, line))
                want.append((tlid, tuple(map(float, edges[k][:4])), outward(edges, k)))  # type: ignore[arg-type]
    if not want:
        return []
    tree = shapely.STRtree([LineString([w[1][:2], w[1][2:4]]) for w in want])
    beside: list[dict[str, Any]] = [{} for _ in want]
    for tlids, built, area, polys in lots:
        for p, i in zip(*tree.query(polys, predicate="dwithin", distance=SAME_LINE_FT), strict=True):
            t = str(tlids[p]).rstrip()
            if t == want[i][0] or _ROAD.search(t) or not (built[p] or 0) > 0 or not (area[p] or 0) > SCRAP_SQFT:
                continue
            beside[i][t] = polys[p] if t not in beside[i] else shapely.union(beside[i][t], polys[p])
    out = []
    for (tlid, line, away), near in zip(want, beside, strict=True):
        if on := lies_on(line, away, near):
            out.append({"tlid": tlid, "line": [round(v, 1) for v in line], "on": on})
    return sorted(out, key=lambda r: (r["tlid"], r["line"]))


def main(argv: Sequence[str] | None = None) -> int:
    import numpy as np
    import pyarrow.parquet as pq
    import shapely

    from flats.ingest import missed_streets, strip_lines
    from flats.ingest import window_check as wc

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    ap.add_argument("--s4", type=Path, required=True, help="the lot table the scans stand on")
    ap.add_argument("--s1", type=Path, required=True, help="every tax lot: s1_lots.parquet")
    ap.add_argument("--out", type=Path, default=PATH)
    args = ap.parse_args(argv)
    places = {side_lanes.jurisdiction(layer) for layer in wc.load_rules().lanes}

    def asks() -> Iterable[tuple[str, Any, Any]]:
        for batch in pq.ParquetFile(args.s4).iter_batches(5000, columns=["TLID", "jurisdiction", "edges_json", "street_kind_json"]):
            for tlid, place, raw, kinds in zip(*(batch[c].to_pylist() for c in range(4)), strict=True):
                if place in places and '"street"' in (kinds or ""):
                    yield str(tlid).rstrip(), json.loads(raw), json.loads(kinds)
        # The lines quadfit misses, laid over the table's when a lot is judged.
        for path in (strip_lines.PATH, missed_streets.PATH):
            with path.open(encoding="utf-8") as fh:
                for text in fh:
                    row = json.loads(text)
                    got = row.get("columns") or {}
                    if got.get("edges_json") and '"street"' in (got.get("street_kind_json") or ""):
                        yield str(row["tlid"]).rstrip(), json.loads(got["edges_json"]), json.loads(got["street_kind_json"])

    def lots() -> Iterable[tuple[Any, Any, Any, Any]]:
        for b in pq.ParquetFile(args.s1).iter_batches(8000, columns=["TLID", "BLDGVAL", "area_sqft", "wkb"]):
            yield b[0].to_pylist(), b[1].to_pylist(), b[2].to_pylist(), shapely.from_wkb(np.array(b[3].to_pylist(), dtype=object))

    got = rows(asks(), lots())
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(json.dumps(r, separators=(",", ":")) + "\n" for r in got)
    print(f"{len(got)} short lines of {len({r['tlid'] for r in got})} lots lie on the lot next door")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
