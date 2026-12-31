"""Private drives and lanes beside a lot that are no street for its windows (FOLLOWUPS 649).

A line of a lot along a private drive of Metro's street file (``street_kind`` ``drive``,
``drive_on_lot``, ``drive_off_lot``) was a street for the windows whatever the drive was,
though a lane only OpenStreetMap shows has long been put to its place's own words
(``lanes`` in ``window_rules.yaml``: FOLLOWUPS 610, 627). Two of those words are read here
of Metro's drives, and the first of the map's lanes too:

* **The ground.** Portland's private street "will be in a tract". ``tract`` of
  :mod:`flats.ingest.side_lanes` only means that no building stands where the lane runs, so
  the county's legal description of every tax lot under the way is read (:func:`says`): a
  numbered lot of a plat, or a condominium's common ground, is no tract. The whole way has
  to lie on such ground, with nothing within :data:`NEAR_FT` of it that may be the tract.
* **Whom it serves.** A drive to one home is no street (Steph,
  ``2026-12-30-drive-to-one-home-is-no-street``). Metro draws a drive short of the homes
  on it, so the lots are not counted along it: every lot within :data:`BESIDE_FT` of the
  drive and of those it joins has to be that one (:func:`one_home`), and it stands on that
  lot's own land.

``flats/config/drive_off.jsonl`` holds what was read off, one row a lot and way::

    {"tlid", "line": [x1, y1, x2, y2] | "osm": "...", "is": "lot" | "common" | "one_home"}

A drive with a name, one part of which lies on no tax lot or on ground no plat numbers, one
on a thin empty strip of its own, and one nobody could read are not in it: they stay streets.
Nothing but the windows, and what counts a lane of the map (:meth:`flats.ingest.window_check.
Rules.ways`), reads it. Rebuilt when the lot table or the county's lots change::

    python -m flats.ingest.drive_off --s4 ... --s1 ... --streets ... --osm ... --out ...
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from flats.ingest import side_lanes

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "flats" / "config" / "drive_off.jsonl"

PLAT_LOT, COMMON, ONE_HOME = "lot", "common", "one_home"
#: What :func:`says` calls ground that is, or may be, a tract, and ground it cannot read.
TRACT, UNREAD = "tract", "unread"
#: How near a way a tract still may be what it was meant to be drawn on, ft. The nearest
#: empty unplatted lot beside a drive read as lot ground is 10.4 ft off (1N2E33BD  -08300).
NEAR_FT = 10.0
#: Every lot this near a drive may be served by it, ft; and a scrap of land is no lot, sq ft.
BESIDE_FT, SCRAP_SQFT = 25.0, 800.0
#: An empty tax lot narrower than this along the way was cut for the way: whether it is a
#: tract or a lot of record is not in the county's words, ft.
STRIP_FT = 40.0
#: A way on no tax lot is on a public street this near its middle, ft.
MOUTH_FT = 45.0
#: How far a drive line's drive may be from it, ft.
REACH_FT = 75.0

LEGAL_URL = "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0/query"
_ROAD = re.compile(r"STR|ROW|ROADS|RAIL")
_TRACT = re.compile(r"\bTRACTS?\b|\bPRIVATE\b|\bROADS?\b|\bCOMMON AREA")
_LOT = re.compile(r"\b(?:LOTS?|PARCELS?)\s+(?:OF\s+LOTS?\s+)?\d")
#: A house lot that owns a share of its plat's tract is still a lot.
_SHARE = re.compile(r"\bLOT \d.*\bINT(?:EREST)?\b.*\bTRACT")


@dataclass
class Under:
    """What lies under and beside one way."""

    #: Tax lots it runs over -> ft of it.
    over: dict[str, float] = field(default_factory=dict)
    #: Tax lots within :data:`NEAR_FT` of it that it does not run over.
    near: list[str] = field(default_factory=list)
    #: Tax lots within :data:`BESIDE_FT` of it and of the drives it joins -> (building value, sq ft).
    beside: dict[str, tuple[float, float]] = field(default_factory=dict)
    #: Ft of it on no tax lot, its mouth on a public street left out.
    off_ft: float = 0.0


def says(descriptions: Sequence[str | None]) -> str:
    """What the county's legal description makes of a tax lot: :data:`PLAT_LOT`, a numbered lot
    of a plat, or part of one; :data:`COMMON`, a condominium's common ground; :data:`TRACT`
    where it names a tract at all; else :data:`UNREAD`."""

    def one(text: str) -> str:
        if _TRACT.search(text):
            return TRACT
        if "COMMON ELEMENTS" in text:
            return COMMON
        if re.search(r"\bCOMMON\b|\bCONDO", text):
            return UNREAD
        return PLAT_LOT if _LOT.search(text) else UNREAD

    got = {one(" ".join(str(d or "").upper().split())) for d in descriptions}
    return got.pop() if len(got) == 1 else UNREAD


def ground(u: Under, own: str, legal: Mapping[str, Sequence[str | None]]) -> str | None:
    """:data:`PLAT_LOT` or :data:`COMMON` where all of a way beside lot ``own`` lies on such
    ground, or None: a tract, or nobody can say."""
    under = [t for t in u.over if not _ROAD.search(t)]
    if u.off_ft > 0 or not under:
        return None
    kinds = {t: says(legal.get(t, (None,))) for t in (*under, *u.near)}
    common = {t[:-3] for t in under if kinds[t] == COMMON and t.endswith("00")}

    def unit(t: str) -> bool:  # numbered in its condominium's own run: 1S2E10DA -90000, -90043
        return t[:-3] in common

    for t in under:
        built, area = u.beside.get(t, (0.0, 0.0))
        if t == own or unit(t):
            continue
        if kinds[t] not in (PLAT_LOT, COMMON) or (kinds[t] == PLAT_LOT and not built and area < STRIP_FT * u.over[t]):
            return None
    for t in u.near:
        built = u.beside.get(t, (0.0, 0.0))[0]
        if t == own or unit(t) or _ROAD.search(t):
            continue
        share = built and any(_SHARE.search(str(d or "").upper()) for d in legal.get(t, ()))
        if (kinds[t] == TRACT and not share) or (kinds[t] == UNREAD and not built):
            return None
    return COMMON if common else PLAT_LOT


def one_home(u: Under, own: str) -> bool:
    """Whether a drive beside lot ``own`` can only be one lot's, and stands on that lot's land."""
    lots = {t for t, (_, area) in u.beside.items() if t != own and area > SCRAP_SQFT and not _ROAD.search(t)}
    under = {t for t in u.over if not _ROAD.search(t)}
    if u.off_ft > 0 or len(lots) > 1 or not under:
        return False
    return under == lots or (under == {own} and not lots)


@dataclass(frozen=True)
class Off:
    """What the file lets one lot off."""

    osm: Mapping[str, str]
    lines: tuple[tuple[tuple[float, ...], str], ...]


@lru_cache(maxsize=2)
def load(path: Path = PATH) -> Mapping[str, Off]:
    rows: dict[str, tuple[dict[str, str], list[tuple[tuple[float, ...], str]]]] = {}
    with path.open(encoding="utf-8") as fh:
        for text in fh:
            got = json.loads(text)
            if got["is"] not in (PLAT_LOT, COMMON, ONE_HOME) or ("osm" in got) == ("line" in got):
                raise ValueError(f"{path}: {text.strip()}: no way this can read")
            osm, lines = rows.setdefault(got["tlid"].rstrip(), ({}, []))
            if "osm" in got:
                osm[str(got["osm"])] = got["is"]
            else:
                lines.append((tuple(map(float, got["line"])), got["is"]))
    return {t: Off(osm, tuple(lines)) for t, (osm, lines) in rows.items()}


def lines_off(tlid: str, edges: Sequence[Sequence[Any]], kinds: Sequence[str | None], allowed: Collection[str]) -> list[int]:
    """Which of a lot's lines along a drive of Metro's are no street's, for a reason of ``allowed``."""
    held = load().get(tlid.rstrip())
    if held is None:
        return []
    ft = side_lanes.SAME_FT

    def same(e: Sequence[Any], line: tuple[float, ...]) -> bool:
        a, b = line[:2], line[2:4]
        return (math.dist(e[:2], a) <= ft and math.dist(e[2:4], b) <= ft) or (math.dist(e[:2], b) <= ft and math.dist(e[2:4], a) <= ft)

    return [
        k for k, (e, kind) in enumerate(zip(edges, kinds, strict=True))
        if e[4] == "F" and kind in side_lanes.DRIVES and any(why in allowed and same(e, line) for line, why in held.lines)
    ]


# --- building the file -------------------------------------------------------------------------


def unders(ways: Mapping[str, tuple[Any, Any]], lots: Iterable[tuple[Sequence[str], Sequence[float], Sequence[float], Any]], public: Any) -> dict[str, Under]:
    """``ways``: name -> (the way, the way with those it joins). ``lots``: batches of tax lots,
    names, building values, areas and outlines. ``public``: the other streets' middles."""
    import shapely

    names = list(ways)
    line, whole = [ways[n][0] for n in names], [ways[n][1] for n in names]
    tree, roads = shapely.STRtree(whole), shapely.STRtree(public)
    out = {n: Under() for n in names}
    held: dict[str, list[Any]] = {n: [] for n in names}
    for tlids, built, area, polys in lots:
        for p, w in zip(*tree.query(polys, predicate="dwithin", distance=BESIDE_FT), strict=True):
            n, t = names[w], str(tlids[p]).rstrip()
            u = out[n]
            u.beside[t] = (float(built[p] or 0), float(area[p] or 0))
            if line[w].distance(polys[p]) > NEAR_FT:
                continue
            ft = line[w].intersection(polys[p]).length
            if ft > 1.0:
                u.over[t] = u.over.get(t, 0.0) + ft
            else:
                u.near.append(t)
            if ft > 0:
                held[n].append(shapely.buffer(polys[p], 0.5))
    for n, way in zip(names, line, strict=True):
        rest = way.difference(shapely.union_all(held[n])) if held[n] else way
        at = roads.query(rest, predicate="dwithin", distance=MOUTH_FT) if not rest.is_empty else ()
        if len(at):
            rest = rest.difference(shapely.union_all([shapely.buffer(public[k], MOUTH_FT) for k in at]))
        out[n].off_ft = 0.0 if rest.length < 0.05 else rest.length
    return out


def read_legal(tlids: Sequence[str]) -> dict[str, list[str | None]]:
    """The county's legal description of each tax lot, off the city's public map. No other field is asked for."""
    import httpx

    got: dict[str, list[str | None]] = {}
    want = [t for t in tlids if "'" not in t and not _ROAD.search(t)]
    with httpx.Client(timeout=120, headers={"User-Agent": "plat reader"}) as client:
        for i in range(0, len(want), 200):
            where = "TLID IN (" + ",".join(f"'{t}'" for t in want[i:i + 200]) + ")"
            r = client.post(LEGAL_URL, data={"where": where, "outFields": "TLID,LEGAL_DESC", "returnGeometry": "false", "f": "json"})
            r.raise_for_status()
            for f in r.json()["features"]:
                got.setdefault(str(f["attributes"]["TLID"]).rstrip(), []).append(f["attributes"]["LEGAL_DESC"])
    return got


def main(argv: Sequence[str] | None = None) -> int:
    import numpy as np
    import pyarrow.parquet as pq
    import shapely
    from shapely.geometry import LineString, Point

    from flats.ingest import window_check as wc

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    ap.add_argument("--s4", type=Path, required=True, help="the lot table the scans stand on")
    ap.add_argument("--s1", type=Path, required=True, help="every tax lot: s1_lots.parquet")
    ap.add_argument("--streets", type=Path, required=True, help="Metro's streets: s1_streets.parquet")
    ap.add_argument("--osm", type=Path, required=True, help="OpenStreetMap's roads, one GeoJSON feature a line, EPSG:2913")
    ap.add_argument("--legal", type=Path, help="the county's descriptions, kept from an earlier run (read and written)")
    ap.add_argument("--out", type=Path, default=PATH)
    args = ap.parse_args(argv)
    lanes = {side_lanes.jurisdiction(layer): (layer, lane) for layer, lane in wc.load_rules().lanes.items() if lane.from_lots}
    st = pq.read_table(args.streets, columns=["name", "type", "wkb"]).to_pandas()
    geoms, private = shapely.from_wkb(st["wkb"].to_numpy()), st["type"].isin([1700, 1800]).to_numpy()
    drives, public, names = geoms[private], geoms[~private], list(st["name"][private].fillna("").astype(str).str.strip())
    del st, geoms
    tree = shapely.STRtree(drives)
    asks: list[tuple[str, str, str, dict[str, Any]]] = []  # lot, place, way, the row but for what it is
    for batch in pq.ParquetFile(args.s4).iter_batches(5000, columns=["TLID", "jurisdiction", "edges_json", "street_kind_json"]):
        for tlid, place, raw, kinds in zip(*(batch[c].to_pylist() for c in range(4)), strict=True):
            if place not in lanes or not kinds:
                continue
            for e, kind in zip(json.loads(raw or "[]"), json.loads(kinds) or (), strict=False):
                if e[4] != "F" or kind not in side_lanes.DRIVES:
                    continue
                mid = Point((e[0] + e[2]) / 2, (e[1] + e[3]) / 2)
                near = tree.query(mid, predicate="dwithin", distance=REACH_FT)
                if len(near):
                    k = int(min(near, key=lambda i: mid.distance(drives[i])))
                    if not names[k]:
                        asks.append((str(tlid).rstrip(), place, f"m{k}", {"line": [round(float(v), 1) for v in e[:4]]}))
    tracts = {place for place, (_, lane) in lanes.items() if lane.ground == side_lanes.TRACT}
    in_tracts = {}
    for batch in pq.ParquetFile(args.s4).iter_batches(20000, columns=["TLID", "jurisdiction"]):
        in_tracts.update((str(t).rstrip(), j) for t, j in zip(*(batch[c].to_pylist() for c in range(2)), strict=True) if j in tracts)
    for tlid, rows in side_lanes.load().items():
        for x in rows:
            if tlid in in_tracts and x["on"] == side_lanes.TRACT and not side_lanes.is_road(x) and not x["osm"].startswith(side_lanes.STRIP):
                asks.append((tlid, in_tracts[tlid], "o" + x["osm"], {"osm": x["osm"]}))
    del in_tracts
    ways: dict[str, tuple[Any, Any]] = {}
    for w in {a[2] for a in asks if a[2][0] == "m"}:
        joined, todo = {int(w[1:])}, [int(w[1:])]
        while todo:
            for k in map(int, tree.query(drives[todo.pop()], predicate="dwithin", distance=1.0)):
                if k not in joined and len(joined) < 60:
                    joined.add(k)
                    todo.append(k)
        ways[w] = (drives[int(w[1:])], shapely.union_all([drives[k] for k in joined]))
    wanted = {a[2] for a in asks if a[2][0] == "o"}
    for way in side_lanes.read_map(args.osm)[0]:
        if "o" + way["osm"] in wanted:
            line = LineString(way["points"])
            ways["o" + way["osm"]] = (line, line)

    def lots() -> Iterable[tuple[Any, Any, Any, Any]]:
        for b in pq.ParquetFile(args.s1).iter_batches(8000, columns=["TLID", "BLDGVAL", "area_sqft", "wkb"]):
            yield b[0].to_pylist(), b[1].to_pylist(), b[2].to_pylist(), shapely.from_wkb(np.array(b[3].to_pylist(), dtype=object))

    under = unders(ways, lots(), public)
    legal = json.loads(args.legal.read_text(encoding="utf-8")) if args.legal and args.legal.exists() else {}
    asked = {t for _, place, w, _ in asks if place in tracts and w in under for t in (*under[w].over, *under[w].near)}
    if need := sorted(asked - set(legal)):
        legal |= {t: [None] for t in need} | read_legal(need)
        if args.legal:
            args.legal.write_text(json.dumps(legal), encoding="utf-8")
    out = {}
    for tlid, place, w, row in asks:
        if w not in under:
            continue
        why = ground(under[w], tlid, legal) if place in tracts else None
        if why is None and w[0] == "m" and one_home(under[w], tlid):
            why = ONE_HOME
        if why:
            out[(tlid, json.dumps(row))] = {"tlid": tlid, **row, "is": why}
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(json.dumps(out[k], separators=(",", ":")) + "\n" for k in sorted(out))
    print(f"{len(asks)} drives and lanes beside a lot, {len(out)} of {len({t for t, _ in out})} lots no street for the windows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
