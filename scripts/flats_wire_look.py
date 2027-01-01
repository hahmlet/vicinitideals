"""List the GREENs a power line or pole may stand too close to, for a reader (FOLLOWUPS 637).

The utilities' maps lie up to 30 ft off the real poles, so the screen's own test
(``flats/config/utility_ground.yaml``) passes some buildings that stand under a wire. This asks wider:

* ``main``: a main line within 9.5 ft of the building, as drawn or on a run of recorded poles that goes
  the drawing's way within 30 ft of it (the screen lays a line on poles within 15 ft only);
* ``pole``: a recorded power pole within 10 ft of the building, whether or not a wire is mapped there;
* ``end``: a main line that stops short, carried straight on, would pass within 7.5 ft;
* ``high``: a high-voltage line or its pole within 32 ft: 17 ft is the most a building needs, and the
  map was up to 15 ft off where photos were read;
* ``back``: the building is within 10 ft of a side or rear lot line, and a pole or main line that is not
  a street's is mapped within 45 ft. Back-yard poles stand on the lot line whatever the map says: the
  only test that finds all the wrong ones of release 45;
* ``lot_line``: a mapped line follows a side, rear or alley lot line within 35 ft of it, and that lot
  line is under 9.5 ft from the building: 24 of 33 such buildings were too near the real wires;
* ``same_line``: the building is within 10 ft of a lot line whose wires, on the same straight run,
  were found too near another lot (``wire_holds.csv``);
* ``court``: a recorded power pole inside the drawn parking ground.

It lists lots to READ and decides nothing. House service wires are on no public map. Street lights
(PGE subtype 3) are left out. Reads only; wants about 4 GB.

    python scripts/flats_wire_look.py fetch wires.json
    python scripts/flats_wire_look.py rows --assign <folder the readers read> --out read.csv <reader csv> ...
    python scripts/flats_wire_look.py look wires.json --assign <folder> --lots s4_lots.parquet
        --streets s1_streets.parquet --live <live folder> --read read.csv ... --out look.csv
        --hold flats/config/wire_unread.csv

``rows`` takes the readers' own rows (tlid, reason) that speak of wires or poles and gives each the
middle of the building that was read. ``--read``: lists with the columns tlid, x, y; the lot is listed
again when the building has moved over 1 ft. A row whose ``kind`` is ``court`` answers ``court`` and
nothing else, and only such a row does. ``look.csv`` keeps both, told apart by its column ``read``.
``--hold`` writes the lots not read and not GREEN on the same plan in the live folder: the assign step
holds them YELLOW until someone has looked (``flats/config/reader_holds.yaml``). A lot that IS GREEN in
the live folder is held too where ``lot_line``, ``same_line`` or ``court`` is among its reasons. A lot in the
``wire_holds.csv`` beside that file is left out: a person has held it already.
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PGE = "https://services6.arcgis.com/eqsXlDArbs19VWhn/arcgis/rest/services/Public_Data/FeatureServer/"
PAC = "https://services1.arcgis.com/ePo6UhbBpZFy1wO2/arcgis/rest/services/Transmission_and_Distribution_Public/FeatureServer/"
LAYERS = {
    "pge_pole": PGE + "13", "pge_tr": PGE + "14", "pge_pri": PGE + "17", "pge_ohtr": PGE + "19",
    "pac_pole": PAC + "0", "pac_tr": PAC + "3", "pac_dist": PAC + "4",
}
#: Washington, Multnomah and Clackamas counties, EPSG:2913 feet.
BOX = (7440000, 540000, 7850000, 790000)
MAIN_FT, POLE_FT, RUN_FT, HIGH_FT = 9.5, 10.0, 7.5, 32.0
#: How far from the drawn line a run of poles may stand and still be taken for its own.
OWN_FT, OWN_DEG = 30.0, 20.0
#: A pole this much nearer to the drawing than a run's own takes the line from the run.
NEARER_FT = 4.0
#: A run's two poles stand this evenly off the drawing: one that slants across is two lines' poles.
EVEN_FT = 14.0
#: How far a line is carried on past its drawn end.
PAST_FT = 130.0
#: The longest span on city streets, and how near a third pole makes two poles no neighbours.
SPAN_FT, BETWEEN_FT = 260.0, 12.0
#: Pacific Power's map stands 3.5 ft east of the county's ground in some places (utility_ground.yaml).
PAC_MOVED = ((0.0, 0.0), (3.5, 0.0))
SAME_SPOT_FT = 1.0
#: ``back``: how near the lot line the building stands, how far the pole or wire is mapped, and how far
#: from every street's centre line a pole and a wire stand that are not the street's own.
EDGE_FT, BACK_FT, OFF_STREET_POLE_FT, OFF_STREET_WIRE_FT = 10.0, 45.0, 50.0, 40.0
#: The reasons that hold a lot GREEN today as well, and the groups of ``wire_holds.csv`` that say
#: nothing of a main line on the lot line.
HOLDS_LIVE = ("same_line", "lot_line", "court")
NOT_A_RUN = ("pole_in_cars", "high_voltage", "high_voltage_unsure", "easement", "map_only")
#: What a reader writes of who has looked for wires.
SPEAKS = re.compile(r"wire|power line|overhead|voltage|\bpoles?\b", re.I)


def _call(url: str, **said: str) -> Any:
    why: Any = None
    for _ in range(5):
        try:
            got = json.load(urllib.request.urlopen(urllib.request.Request(url, urllib.parse.urlencode({**said, "f": "json"}).encode()), timeout=170))
            if "error" not in got:
                return got
            why = got["error"]
        except OSError as e:
            why = e
        time.sleep(3)
    raise SystemExit(f"{url}: {why}")


def fetch(out: Path) -> None:
    """Both utilities' published overhead lines and poles; every feature counted for."""
    held = {}
    for key, url in LAYERS.items():
        meta = _call(url)
        where = {"where": "1=1", "geometry": ",".join(map(str, BOX)), "geometryType": "esriGeometryEnvelope", "inSR": "2913", "spatialRel": "esriSpatialRelIntersects"}
        count = _call(url + "/query", returnCountOnly="true", **where)["count"]
        ids = sorted(_call(url + "/query", returnIdsOnly="true", **where).get("objectIds") or [])
        step = 2000 if meta["geometryType"] == "esriGeometryPoint" else 20
        asks = [",".join(map(str, ids[i:i + step])) for i in range(0, len(ids), step)]
        with ThreadPoolExecutor(4) as pool:
            runs = pool.map(lambda ask, u=url: _call(u + "/query", objectIds=ask, outSR="2913", outFields="*")["features"], asks)
            feats = [f for run in runs for f in run]
        if not len(feats) == len(ids) == count:
            raise SystemExit(f"{url}: {count} features, {len(ids)} numbers, {len(feats)} fetched")
        edited = datetime.datetime.fromtimestamp(meta["editingInfo"]["dataLastEditDate"] / 1000, datetime.UTC)
        held[key] = {"edited": f"{edited:%Y-%m-%d %H:%M}", "features": [{"g": f["geometry"], "a": f["attributes"]} for f in feats if f.get("geometry")]}
        print(key, len(feats), "edited", held[key]["edited"], flush=True)
    out.write_text(json.dumps(held), encoding="utf-8")


def _parts(layer: dict[str, Any]) -> list[Any]:
    from shapely.geometry import LineString

    return [
        LineString([v[:2] for v in path])
        for f in layer["features"] if str(f["a"].get("Line_Type") or "").upper() not in ("UG", "UNDERGROUND")
        for path in f["g"]["paths"] if len(path) > 1
    ]


def is_power_pole(key: str, said: dict[str, Any]) -> bool:
    """A pole that stands today and carries power: not a street light, not one proposed or taken down."""
    return not (key == "pge_pole" and said.get("SUBTYPECD") == 3) and str(said.get("CONSTRUCTIONSTATUS") or "") not in ("0", "40", "45")


def _way(line: Any) -> float:
    a, b = line.coords[0], line.coords[-1]
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0


def runs(poles: list[Any], near: Any) -> list[Any]:
    """Straight lines between neighbouring poles: no third pole beside the span. ``near``: only poles
    within a span of these shapes are asked."""
    import shapely
    from shapely.geometry import LineString

    tree = shapely.STRtree(poles)
    asked = sorted(set(tree.query(near, predicate="dwithin", distance=SPAN_FT)[1].tolist()))
    if not asked:
        return []
    out = []
    a, b = tree.query([poles[i] for i in asked], predicate="dwithin", distance=SPAN_FT)
    for i, j in {(min(asked[p], q), max(asked[p], q)) for p, q in zip(a.tolist(), b.tolist())}:
        if poles[i].distance(poles[j]) < 15.0:
            continue
        span = LineString([poles[i], poles[j]])
        between = tree.query(span, predicate="dwithin", distance=BETWEEN_FT)
        if not any(15.0 < span.project(poles[k]) < span.length - 15.0 for k in between):
            out.append(span)
    return out


def _side(piece: Any, at: Any) -> float:
    """Feet from the straight line through ``piece`` to a point, its sign the side."""
    (ax, ay), (bx, by) = piece.coords[0], piece.coords[-1]
    return ((bx - ax) * (at[1] - ay) - (by - ay) * (at[0] - ax)) / math.hypot(bx - ax, by - ay)


def own_runs(spans: list[Any], lines: list[Any], poles: list[Any]) -> list[bool]:
    """Whether each span may carry a drawn line: it goes the line's way beside it, and no pole stands
    along that stretch much nearer to the drawing (then that one carries it)."""
    import shapely
    from shapely.ops import substring

    tree, stand, out = shapely.STRtree(lines), shapely.STRtree(poles), []
    for s in spans:
        mid = s.interpolate(0.5, normalized=True)
        own = False
        for k in tree.query(mid, predicate="dwithin", distance=OWN_FT):
            at = lines[k].project(mid)
            piece = substring(lines[k], max(0.0, at - 15.0), min(lines[k].length, at + 15.0))
            if own or piece.length <= 1.0:
                continue
            off = abs(_way(piece) - _way(s))
            if min(off, 180.0 - off) > OWN_DEG:
                continue
            along = substring(lines[k], max(0.0, at - s.length / 2 - 20.0), min(lines[k].length, at + s.length / 2 + 20.0))
            nearest = min((along.distance(poles[j]) for j in stand.query(along, predicate="dwithin", distance=OWN_FT)), default=OWN_FT)
            ends = [_side(piece, c) for c in s.coords]
            own = min(map(abs, ends)) <= nearest + NEARER_FT and abs(ends[0] - ends[1]) <= EVEN_FT
        out.append(own)
    return out


def past_ends(lines: list[Any]) -> list[Any]:
    """Each drawn line carried straight on past its ends: one that stops at a pole may go on as a wire
    the map leaves out."""
    import shapely
    from shapely.geometry import LineString, Point

    tree, out = shapely.STRtree(lines), []
    for i, line in enumerate(lines):
        for end, back in ((line.coords[-1], line.interpolate(max(0.0, line.length - 30.0))), (line.coords[0], line.interpolate(min(line.length, 30.0)))):
            n = math.dist(end, (back.x, back.y))
            if n > 5.0 and not any(k != i for k in tree.query(Point(end), predicate="dwithin", distance=5.0)):
                out.append(LineString([end, (end[0] + (end[0] - back.x) / n * PAST_FT, end[1] + (end[1] - back.y) / n * PAST_FT)]))
    return out


def look(wires: dict[str, Any], buildings: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Each building's feet to what may be a power line, and why it is to be read (``hits``, empty: not)."""
    import shapely
    from shapely.affinity import translate
    from shapely.geometry import Point

    names = list(buildings)
    shapes = [buildings[t] for t in names]
    main = [*_parts(wires["pge_pri"]), *(translate(x, *m) for x in _parts(wires["pac_dist"]) for m in PAC_MOVED)]
    high: list[Any] = [*_parts(wires["pge_ohtr"]), *(translate(x, *m) for x in _parts(wires["pac_tr"]) for m in PAC_MOVED)]
    poles = []
    for key in ("pge_pole", "pge_tr", "pac_pole"):
        for f in wires[key]["features"]:
            if is_power_pole(key, f["a"]):
                at = Point(f["g"]["x"], f["g"]["y"])
                poles.append(at)
                if key == "pge_tr" or str(f["a"].get("Pole_Type") or "") == "Transmission":
                    high.append(at)
    spans = runs(poles, shapes)
    own = own_runs(spans, main + [x for x in high if x.geom_type == "LineString"], poles)
    kinds = {
        "drawn": main, "on_poles": [s for s, o in zip(spans, own) if o], "pole": poles,
        "run": [s for s, o in zip(spans, own) if not o], "end": past_ends(main), "high": high,
    }
    out = {t: dict.fromkeys(kinds, None) for t in names}
    for kind, geoms in kinds.items():
        if not geoms:
            continue
        tree = shapely.STRtree(geoms)
        for i, j in zip(*(x.tolist() for x in tree.query(shapes, predicate="dwithin", distance=40.0))):
            ft = round(shapes[i].distance(geoms[j]), 1)
            if out[names[i]][kind] is None or ft < out[names[i]][kind]:
                out[names[i]][kind] = ft
    for got in out.values():
        le = lambda kind, ft, got=got: got[kind] is not None and got[kind] <= ft  # noqa: E731
        got["hits"] = [
            hit for hit, yes in (
                ("main", le("drawn", MAIN_FT) or le("on_poles", MAIN_FT)), ("pole", le("pole", POLE_FT)),
                ("end", le("end", RUN_FT)), ("high", le("high", HIGH_FT)),
            ) if yes
        ]
    return out


def power_poles(wires: dict[str, Any]) -> list[Any]:
    from shapely.geometry import Point

    return [Point(f["g"]["x"], f["g"]["y"]) for key in ("pge_pole", "pge_tr", "pac_pole") for f in wires[key]["features"] if is_power_pole(key, f["a"])]


def back_yard(wires: dict[str, Any], buildings: dict[str, Any], edges: dict[str, Any], streets: list[Any]) -> dict[str, float]:
    """Feet to the nearest pole or main line that is not a street's, for each building near a side or rear lot line."""
    import shapely
    from shapely.geometry import LineString, Point

    poles, on_street = power_poles(wires), shapely.STRtree(streets)
    lines = [LineString(two) for key in ("pge_pri", "pac_dist", "pge_ohtr", "pac_tr") for x in _parts(wires[key]) for two in zip(x.coords, x.coords[1:]) if two[0] != two[1]]
    pole_at, line_at = shapely.STRtree(poles), shapely.STRtree(lines)

    def off_street(at: Any, ft: float) -> bool:
        return not len(on_street.query(at, predicate="dwithin", distance=ft))

    out = {}
    for tlid, b in buildings.items():
        if not any(e[4] in "SR" and LineString([e[:2], e[2:4]]).distance(b) <= EDGE_FT for e in edges.get(tlid) or ()):
            continue
        near = [poles[i].distance(b) for i in pole_at.query(b, predicate="dwithin", distance=BACK_FT) if off_street(poles[i], OFF_STREET_POLE_FT)]
        for i in line_at.query(b, predicate="dwithin", distance=BACK_FT):
            at = shapely.shortest_line(b, lines[i]).coords[1]
            if off_street(Point(at), OFF_STREET_WIRE_FT):
                near.append(lines[i].distance(b))
        if near:
            out[tlid] = round(min(near), 1)
    return out


def on_lot_line(wires: dict[str, Any], buildings: dict[str, Any], edges: dict[str, Any], held: dict[str, Any]) -> tuple[dict[str, float], dict[str, float]]:
    """Feet from each building to the nearest lot line a mapped line follows: under 9.5 ft, and up to
    10 ft where the same line was found too near one of ``held`` (lot, and its building or None)."""
    import shapely
    from shapely.geometry import LineString

    from flats.geom.pole_lines import LOT_LINE_FT, lines_followed, straight_runs

    lines = [LineString(two) for key in ("pge_pri", "pac_dist", "pge_ohtr", "pac_tr") for x in _parts(wires[key]) for two in zip(x.coords, x.coords[1:]) if two[0] != two[1]]
    tree, run = shapely.STRtree(lines), straight_runs(lines)

    def followed(tlid: str) -> list[tuple[Any, set[int]]]:
        own = [e for e in edges.get(tlid) or () if e[:2] != e[2:4]]
        if not own:
            return []
        at = tree.query(shapely.union_all([LineString([e[:2], e[2:4]]) for e in own]), predicate="dwithin", distance=LOT_LINE_FT).tolist()
        return [(side, {run[at[i]] for i in on}) for side, on in lines_followed(own, [lines[i] for i in at])]

    bad: set[int] = set()
    for tlid, b in held.items():
        for side, on in followed(tlid):
            bad |= on if b is None or side.distance(b) <= EDGE_FT else set()
    near, same = {}, {}
    for tlid, b in buildings.items():
        sides = [(side.distance(b), on) for side, on in followed(tlid)]
        if (ft := min((ft for ft, _ in sides), default=MAIN_FT)) < MAIN_FT:
            near[tlid] = round(ft, 1)
        if (ft := min((ft for ft, on in sides if on & bad), default=EDGE_FT + 1.0)) <= EDGE_FT:
            same[tlid] = round(ft, 1)
    return near, same


def in_court(wires: dict[str, Any], courts: dict[str, Any]) -> dict[str, float]:
    """How deep the deepest recorded power pole stands inside the drawn parking ground, feet."""
    import shapely

    poles = power_poles(wires)
    tree, out = shapely.STRtree(poles), {}
    for tlid, court in courts.items():
        deep = [court.boundary.distance(poles[i]) for i in tree.query(court, predicate="intersects")]
        if deep:
            out[tlid] = round(max(deep), 1)
    return out


def _court(plan: dict[str, Any]) -> Any:
    import shapely
    from shapely.geometry import Polygon

    rings = plan.get("court") or []
    return shapely.union_all([Polygon(x).buffer(0) for x in (rings if rings and isinstance(rings[0][0], list) else [rings]) if x])


def greens(assign: Path) -> dict[str, tuple[Any, dict[str, Any]]]:
    import pyarrow.parquet as pq
    from shapely.geometry import Polygon

    out: dict[str, tuple[Any, dict[str, Any]]] = {}
    for run in pq.ParquetFile(assign / "lots.parquet").iter_batches(10000, columns=["TLID", "colour", "jurisdiction", "zone", "drawing"], use_threads=False):
        for r in run.to_pylist():
            if str(r["colour"]).lower() == "green":
                plan = json.loads(r.pop("drawing") or "{}")
                out[r["TLID"]] = (Polygon(plan["building"]) if plan.get("building") else None, {**r, "court": _court(plan)})
    return out


def read_lots(paths: list[Path], kind: str = "") -> dict[str, list[tuple[float, float]]]:
    """Where the building stood that a person read, by lot; ``kind``: only the rows of that kind."""
    out: dict[str, list[tuple[float, float]]] = collections.defaultdict(list)
    for path in paths:
        for r in _rows(path):
            if r.get("x") and r.get("y") and ((r.get("kind") or "") == "court") == (kind == "court"):
                out[r["tlid"].rstrip()].append((float(r["x"]), float(r["y"])))
    return out


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(line for line in src if not line.startswith("#")))


def same_spot(building: Any, seen: list[tuple[float, float]]) -> bool:
    return any(math.dist(at, (building.centroid.x, building.centroid.y)) <= SAME_SPOT_FT for at in seen)


def rows(assign: Path, said: list[Path], out: Path) -> int:
    """The readers' rows that speak of wires or poles, each with the middle of the building that was read."""
    at = {t.rstrip(): b for t, (b, _) in greens(assign).items() if b is not None}
    kept = {(r["tlid"].rstrip(), p.name) for p in said for r in _rows(p) if SPEAKS.search(r.get("reason") or "") and r["tlid"].rstrip() in at}
    with out.open("w", encoding="utf-8", newline="") as dst:
        to = csv.writer(dst)
        to.writerow(["tlid", "x", "y", "by"])
        to.writerows([t, round(at[t].centroid.x, 1), round(at[t].centroid.y, 1), by] for t, by in sorted(kept))
    return len(kept)


#: What the lot page says of a lot not read yet, by what was found first.
UNREAD = (
    ("same_line", "Power wires on the same line were found too near a building close by. They have not been checked at this lot on photos yet"),
    ("lot_line", "A power line on the map follows a lot line about {lot_line:.0f} feet from the building, and such wires mostly stand on the lot line. It has not been checked on photos yet"),
    ("court", "A power pole is mapped inside the parking ground. Whether it stands there has not been checked on photos yet"),
    ("high", "A high-voltage power line is mapped about {high:.0f} feet from the building, and the map can be 15 feet off. It has not been checked on photos yet"),
    ("main", "A main power line may hang within 9.5 feet of the building. It has not been checked on photos yet"),
    ("pole", "A power pole is mapped about {pole:.0f} feet from the building. Its wires have not been checked on photos yet"),
    ("end", "A main power line on the map ends near the building and may run on past it. It has not been checked on photos yet"),
    ("back", "A back-yard power line or pole is mapped about {back:.0f} feet from the building, and the map can be 30 feet off. It has not been checked on photos yet"),
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    does = ap.add_subparsers(dest="does", required=True)
    does.add_parser("fetch").add_argument("wires", type=Path)
    said = does.add_parser("rows")
    said.add_argument("said", type=Path, nargs="+")
    asks = does.add_parser("look")
    asks.add_argument("wires", type=Path)
    for one in (said, asks):
        one.add_argument("--assign", type=Path, required=True)
        one.add_argument("--out", type=Path, required=True)
    asks.add_argument("--lots", type=Path, required=True, help="the lot table with each lot's edges (s4_lots.parquet)")
    asks.add_argument("--streets", type=Path, required=True, help="the street centre lines (s1_streets.parquet)")
    asks.add_argument("--read", type=Path, nargs="*", default=[])
    asks.add_argument("--live", type=Path, help="the assign folder that is live: its GREENs are not held")
    asks.add_argument("--hold", type=Path, help="write the new GREENs nobody has read here")
    args = ap.parse_args(argv)
    if args.does == "fetch":
        fetch(args.wires)
        return 0
    if args.does == "rows":
        print(rows(args.assign, args.said, args.out), "rows speak of wires or poles")
        return 0
    if args.hold and not args.live:
        ap.error("--hold needs --live: a lot that is GREEN today is read, not held")
    lots = greens(args.assign)
    blind = sorted(t for t, (b, _) in lots.items() if b is None)
    shown = {t: b for t, (b, _) in lots.items() if b is not None}
    wires = json.loads(args.wires.read_text(encoding="utf-8"))
    got = look(wires, shown)
    live = {t: b for t, (b, _) in greens(args.live).items()} if args.live else {}
    # A lot a person has held already is not "nobody looked".
    by_hand = args.hold.with_name("wire_holds.csv") if args.hold else None
    known = {r["tlid"].rstrip(): r["group"] for r in _rows(by_hand)} if by_hand and by_hand.exists() else {}
    edges, streets = _ground(args.lots, args.streets, set(shown) | set(known))
    wrong = {t: shown.get(t, live.get(t)) for t in edges if known.get(t.rstrip(), NOT_A_RUN[0]) not in NOT_A_RUN}
    near, same = on_lot_line(wires, shown, edges, wrong)
    for kind, found in (("same_line", same), ("lot_line", near), ("back", back_yard(wires, shown, edges, streets)), ("court", in_court(wires, {t: lots[t][1]["court"] for t in shown}))):
        for t in shown:
            got[t][kind] = found.get(t)
            got[t]["hits"] += [kind] if t in found else []
    seen, seen_court = read_lots(args.read), read_lots(args.read, "court")
    feet = ("drawn", "on_poles", "pole", "end", "run", "high", "back", "lot_line", "same_line", "court")
    counts: collections.Counter[str] = collections.Counter()
    held = []
    with args.out.open("w", encoding="utf-8", newline="") as dst:
        to = csv.writer(dst)
        to.writerow(["tlid", "jurisdiction", "zone", "hits", "read", "live", *feet, "x", "y"])
        for t in sorted(got, key=lambda t: min((got[t][k] for k in feet[:-1] if got[t][k] is not None), default=0.0)):
            r, b, name = got[t], shown[t], t.rstrip()
            if not r["hits"]:
                continue
            left = [h for h in r["hits"] if not same_spot(b, (seen_court if h == "court" else seen).get(name, []))]
            is_live = live.get(t) is not None and same_spot(b, [(live[t].centroid.x, live[t].centroid.y)])
            counts[("live " if is_live else "new ") + ("NOT READ: " + "+".join(left) if left else "read")] += 1
            to.writerow([t, lots[t][1]["jurisdiction"], lots[t][1]["zone"], "+".join(r["hits"]), "" if left else "yes", "yes" if is_live else "",
                         *(r[k] if r[k] is not None else "" for k in feet), round(b.centroid.x, 1), round(b.centroid.y, 1)])
            if left and (not is_live or set(left) & set(HOLDS_LIVE)):
                held.append([t, "unread", next(why for hit, why in UNREAD if hit in left).format(**{k: r[k] or 0.0 for k in feet}).replace("about 0 feet from", "on or beside"), f"{datetime.date.today()}"])
    if args.hold:
        held = [r for r in held if r[0].rstrip() not in known]
        with args.hold.open("w", encoding="utf-8", newline="") as dst:
            csv.writer(dst, lineterminator="\n").writerows([["tlid", "group", "why", "read"], *sorted(held)])
    print(len(lots), "GREEN,", len(blind), "with no drawn building", blind[:5], len(held), "held, not read")
    for what, n in sorted(counts.items()):
        print(f"{n:6} {what}")
    return 0


def _ground(lots: Path, streets: Path, want: set[str]) -> tuple[dict[str, Any], list[Any]]:
    """The edges of the lots asked for, and every street's centre line but the alleys'."""
    import pyarrow.parquet as pq
    import shapely

    edges = {}
    for run in pq.ParquetFile(lots).iter_batches(40000, columns=["TLID", "edges_json"], use_threads=False):
        for r in run.to_pylist():
            if r["TLID"] in want or r["TLID"].rstrip() in want:
                edges[r["TLID"]] = json.loads(r["edges_json"]) if isinstance(r["edges_json"], str) else r["edges_json"]
    table = pq.read_table(streets, columns=["wkb", "alley"], use_threads=False).to_pylist()
    return edges, list(shapely.from_wkb([r["wkb"] for r in table if not r["alley"]]))


if __name__ == "__main__":
    raise SystemExit(main())
