"""GREEN lots whose hose no longer reaches on the commit's own truck roads
(FOLLOWUPS 587).

A lot is only read again when a release puts it on its list, so a change to the
truck roads (a lane measured, a lane held because nobody has measured it) leaves
the GREENs of earlier runs standing on the old roads. This asks each published
plan's hose of the new ones, without screening anything:

    python scripts/flats_lane_greens.py <assigned lots.parquet> <s4_lots.parquet>
        <s1_streets.parquet> <fire_roads.parquet> <curbs snapshot dir> [--colour green]
        [--out lots.csv]

``fire_roads.parquet`` is the one :func:`flats.ingest.quadfit.build_fire_roads`
writes. Every lot it lists is to be screened again, or held, before the release:
its colour rests on a road nobody has shown to carry a fire truck. The plan drawn
is the only one asked, so a lot listed may still be GREEN on another plan. It
reads files and writes one; run it on LXC 137.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
from datetime import date
from pathlib import Path


def reaches(ft: float | None, limit: float) -> bool:
    return ft is not None and ft <= limit


def main(argv: list[str] | None = None) -> list[dict[str, object]]:
    import pyarrow.parquet as pq
    from shapely.geometry import Polygon

    from flats.encode.load import load_trusted
    from flats.fit import fire, fire_roads, turning_circle
    from flats.geom import curbs
    from flats.ingest import quadfit as q
    from flats.score.screen import FIRE_HOSE_ALLOWANCE_FT

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lots", type=Path)
    ap.add_argument("s4", type=Path)
    ap.add_argument("streets", type=Path)
    ap.add_argument("roads", type=Path)
    ap.add_argument("curbs", type=Path)
    ap.add_argument("--colour", default="green")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    limit = 150.0 + FIRE_HOSE_ALLOWANCE_FT

    cols = ["TLID", "jurisdiction", "zone", "layer_id", "drawing", "fire_route_ft", "reasons"]
    rows = pq.read_table(a.lots, columns=cols, filters=[("colour", "=", a.colour)]).to_pylist()
    s4 = pq.read_table(a.s4, filters=[("TLID", "in", [r["TLID"] for r in rows])])
    at = {t: i for i, t in enumerate(s4["TLID"].to_pylist())}
    layers = getattr(load_trusted(strict=False, on=date.today()).rules, "layers", None)
    edges = curbs.load(a.curbs)
    net = fire_roads.Network(
        fire_roads.load_all(a.roads), fire_roads.rules(), edges, circles=turning_circle.load(a.streets, edges)
    )
    asked: collections.Counter[str] = collections.Counter()
    out: list[dict[str, object]] = []
    for r in rows:
        ring = json.loads(r["drawing"] or "{}").get("building")
        if not ring or r["TLID"] not in at:
            asked["no drawing" if not ring else "not in s4"] += 1
            continue
        if not reaches(r["fire_route_ft"], limit):
            asked["another reading holds it"] += 1  # a wide main road, or a question already raised
            continue
        row = s4.slice(at[r["TLID"]], 1).to_pylist()[0]
        row["lot_wkb"] = row["wkb"]
        lot = q.lot_from_row(row, layers)
        streets = q._hose_lines(lot)
        roads = net.at(r["layer_id"])
        circles = turning_circle.OnLot.of(net.circles, streets, q._public_street_lines(lot), lot.lot_geom)
        ground = fire.HoseGround(lot.lot_geom, streets)

        def feet(walks: fire_roads.Walks) -> float | None:
            start = circles.round(
                fire.point_offset(roads.tree, roads.geoms, edges, walks), roads.tree, roads.geoms, walks
            )
            return fire.route_ft(Polygon(ring), lot.lot_geom, streets, start, ground)

        now = feet(roads.walks)
        asked["asked"] += 1
        if reaches(now, limit):
            continue
        why = "long dead end" if reaches(feet(roads.freed), limit) else (
            "narrow, or not measured" if roads.row is not None and reaches(feet(roads.row), limit) else "other"
        )
        out.append({
            "tlid": r["TLID"], "place": r["jurisdiction"], "zone": r["zone"], "was_ft": r["fire_route_ft"],
            "now_ft": None if now is None else round(now, 1), "why": why, "reasons": r["reasons"],
        })
    print(dict(asked), f"-- {len(out)} {a.colour} lots the hose no longer reaches", flush=True)
    print(dict(collections.Counter((o["place"], o["why"]) for o in out)))
    if a.out:
        with a.out.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, ["tlid", "place", "zone", "was_ft", "now_ft", "why", "reasons"])
            w.writeheader()
            w.writerows(out)
    return out


if __name__ == "__main__":
    main()
