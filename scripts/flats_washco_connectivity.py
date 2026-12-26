"""Washington County's Local Street Connectivity Lands, from the county's own layer (FOLLOWUPS 508).

The adopted community plan maps shade these lands, and labels, dots and
boundary lines cover part of the shading. The county also publishes the lands
as a map layer. This writes the lots file the screen reads
(``washington-local-street-connectivity-lots.geojson``) from that layer, each
lot checked against its share on the adopted sheets
(``flats_sheet_shading.py``). Where the two part ways the adopted map wins;
a lot neither settles is left unanswered.

    python scripts/flats_washco_connectivity.py --lots lots.parquet --lands lands.json \
        --sheets sheets.json --file <the geojson, rewritten in place>

``lots.parquet`` holds ``tlid``, ``zone`` and ``wkb`` (EPSG:2913), the lots of
the zones the rule reaches. ``lands.json`` is the layer's query with
``outSR=2269``: its feet are the lots' feet, and asking for 2913 puts a 2 ft
datum step into them (FOLLOWUPS 398). ``sheets.json`` is
``{tlid: {sheet: share 6 ft in}}``. The layer itself is not committed: the
county's terms let a user copy it for internal use.
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
from typing import Any

INSIDE, OUTSIDE = 0.9, 0.1
#: A sheet's pixel is 4.63 ft (North Bethany's Map 19, 2.31 ft): a gap between
#: the sheet and the layer up to this is the pixel's, not a disagreement.
PIXEL_GAP = 0.15
INSET_FT = 6.0
#: Shaded ground on a lot off the lands is carried from this size up, so a plan
#: standing on it is seen: the screen's own noise line (flats.geom.drawn.EDGE_MIN_SQFT).
EDGE_SQFT = 100.0
#: A cut lot carries its own part between these shares, else half the lot.
CARRY = (0.14, 0.86)

PLANS = {
    "ALOHA": "Aloha - Reedville - Cooper Mountain", "BETHANY": "Bethany", "BULL": "Bull Mountain",
    "CEDAR": "Cedar Hills - Cedar Mill", "METZGER": "Metzger - Progress",
    "RALEIGH": "Raleigh Hills - Garden Home", "SUNSET": "Sunset West",
}
NORTH_BETHANY = "North Bethany"
LAYER, MAP, BOTH = "county layer", "adopted map", "county layer and adopted map"
#: Bull Mountain's page 10 prints "Incorporated Area" over these two.
TINTED = ("2S105DA00400", "2S109DD11600")


def judge(raw: float, core: float, sheets: list[float], *, north_bethany: bool = False) -> tuple[str, str]:
    """``(answer, read_from)`` for a lot: ``raw`` and ``core`` are the layer's share
    of the whole lot and of the lot 6 ft in; ``sheets`` each adopted sheet's, 6 ft in."""
    low, high = (min(sheets), max(sheets)) if sheets else (None, None)
    most = max(raw, core)
    if most >= INSIDE:
        if high is None:
            return "inside", LAYER
        return ("inside", BOTH) if high >= INSIDE - PIXEL_GAP else ("unanswered", BOTH)
    if low is not None and low >= INSIDE and (north_bethany or low - most > PIXEL_GAP):
        return "inside", MAP
    if most <= OUTSIDE and (high is None or high <= max(OUTSIDE, core + PIXEL_GAP)):
        return "outside", LAYER if high is None else BOTH
    return "unanswered", LAYER if high is None else BOTH


def read_lands(path: Path) -> list[tuple[str, Any]]:
    """``(plan, polygon)`` for each of the layer's lands, its holes cut out."""
    from shapely.geometry import Polygon

    data = json.loads(path.read_text(encoding="utf-8"))
    if data["spatialReference"]["wkid"] != 2269:
        raise SystemExit("query the layer with outSR=2269: 2913 adds a datum step")
    out = []
    for f in data["features"]:
        land = None
        for ring in sorted((Polygon(r).buffer(0) for r in f["geometry"]["rings"]), key=lambda p: -p.area):
            land = ring if land is None else land.symmetric_difference(ring)
        out.append((PLANS[str(f["attributes"]["PLAN_"]).upper()], land))
    return out


def polygons(geom: Any) -> Any:
    """``geom``'s polygons alone, to a hundredth of a foot."""
    import shapely

    kept = shapely.union_all([p for p in shapely.get_parts(shapely.make_valid(geom)) if p.area > 0])
    near = shapely.set_precision(kept, 0.01)
    return kept if near.is_empty else near


def half(lot: Any) -> Any:
    """The half of ``lot`` west of a north-south line."""
    from shapely.geometry import box

    x0, y0, x1, y1 = lot.bounds
    low, high = x0, x1
    for _ in range(40):
        mid = (low + high) / 2
        low, high = (mid, high) if lot.intersection(box(x0, y0, mid, y1)).area < lot.area / 2 else (low, mid)
    return lot.intersection(box(x0, y0, low, y1))


def main() -> None:
    import pyarrow.parquet as pq
    import shapely
    from shapely.geometry import mapping, shape

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("lots", "lands", "sheets", "file"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    a = ap.parse_args()

    data = json.loads(a.file.read_text(encoding="utf-8"))
    old = {f["properties"]["taxlot"]: f for f in data["features"]}
    quote = {f["properties"]["plan"]: f["properties"]["quote"] for f in data["features"]}
    lands = read_lands(a.lands)
    tree = shapely.STRtree([g for _, g in lands])
    sheets = json.loads(a.sheets.read_text(encoding="utf-8"))
    lots = {
        r["tlid"]: (r["zone"], shapely.make_valid(shapely.from_wkb(r["wkb"])))
        for r in pq.read_table(a.lots, columns=["tlid", "zone", "wkb"]).to_pylist()
    }
    made, answers = [], collections.Counter()
    for tlid, f in old.items():
        if tlid in lots:
            continue
        p = f["properties"]
        if p["answer"] == "inside":
            lots[tlid] = (p["zone"], shape(f["geometry"]).buffer(0))
        elif p["answer"] == "unanswered":  # only its part is held: nothing to measure again
            made.append({**f, "properties": {**p, "read_from": p.get("read_from", MAP)}})
    for tlid, (zone, lot) in lots.items():
        core = lot.buffer(-INSET_FT)
        core = lot if core.is_empty else core
        near = [lands[k] for k in tree.query(lot, predicate="intersects")]
        seen = list(sheets.get(tlid, {}).values())
        if not near and max(seen, default=0) <= OUTSIDE:
            continue
        ground = shapely.union_all([g for _, g in near])
        part = polygons(lot.intersection(ground))
        raw, inner = lot.intersection(ground).area / lot.area, core.intersection(ground).area / core.area
        nb = zone.endswith(" NB")
        answer, read_from = judge(raw, inner, seen, north_bethany=nb)
        if tlid in TINTED:
            answer = "unanswered"
        if answer == "outside" and part.area < EDGE_SQFT:
            continue
        plan = NORTH_BETHANY if nb else old[tlid]["properties"]["plan"] if tlid in old else (
            max(near, key=lambda n: lot.intersection(n[1]).area)[0] if near else PLANS["ALOHA"])
        if answer == "inside":
            carried, why = lot, "on the Local Street Connectivity Lands"
            if read_from == MAP:
                why += ", as the adopted map draws them; the county's layer stops short of the lot"
        elif answer == "outside":
            carried, why = part, "off the Local Street Connectivity Lands but for this edge of it"
        else:
            carried, why = part, "the Local Street Connectivity Lands cut the lot"
            if tlid in TINTED:
                why = "the Local Street Connectivity Lands run under the 'Incorporated Area' tint the map prints here"
            if tlid in TINTED or not CARRY[0] < part.area / lot.area < CARRY[1]:
                carried, why = half(lot), why + "; half the lot is carried so it stays unanswered"
        p = {
            "taxlot": tlid, "zone": zone, "plan": plan, "answer": "edge" if answer == "outside" else answer,
            "drawn_share_of_lot": 1 if answer == "inside" else round(carried.area / lot.area, 3),
            "layer_share": round(raw, 3), "layer_share_6ft_in": round(inner, 3),
            "sheet_share": [round(min(seen), 3), round(max(seen), 3)] if seen else None,
            "read_from": read_from, "why": why, "quote": quote[plan],
        }
        made.append({"type": "Feature", "properties": p, "geometry": mapping(polygons(carried).normalize())})
    made.sort(key=lambda f: (f["properties"]["plan"], f["properties"]["taxlot"]))
    for f in made:
        p = f["properties"]
        answers[f"{p['plan']}|{p['zone']}|{p['answer']}"] += 1
    data["source"]["counts"] = dict(sorted(answers.items()))
    data["features"] = made
    head = json.dumps({k: v for k, v in data.items() if k != "features"}, indent=1, ensure_ascii=False)
    lines = ",\n".join(json.dumps(f, separators=(",", ":"), ensure_ascii=False) for f in made)
    a.file.write_text(f'{head[:-2]},\n "features": [\n{lines}\n ]\n}}\n', encoding="utf-8", newline="\n")
    print(len(made), dict(collections.Counter(f["properties"]["answer"] for f in made)))


if __name__ == "__main__":
    main()
