"""The pull of cemeteries, and the answer assign gives on one (FOLLOWUPS 347).

:mod:`flats.geom.cemetery` says what the reading is. This module pulls its
sources into one committed layer (``data/flats/cemeteries/<date>``):

* OpenStreetMap through Overpass: ``landuse=cemetery``,
  ``amenity=grave_yard`` and ``cemetery=*`` (a section, a grave). A
  crematorium or a funeral home is a building, not a burial ground;
* Metro's outdoor recreation layer, the Cemetery class, whoever owns it, off
  the snapshot's ``rlis_orca.geojson``;
* the region's tax lots that name a cemetery, with the TLID and the words
  only: no owner is stored;
* the United States Geological Survey's cemetery points.

    python -m flats.ingest.cemetery --orca data/flats/sources/<date>/rlis_orca.geojson \\
        --orca-release <Metro's release, e.g. 2026_08> --out data/flats/cemeteries/<date>

then point ``layer`` of ``flats/config/cemetery.yaml`` at the new directory.
The downloads are untrusted data: parsed as JSON and matched, never run.

**Where it is read.** By :mod:`flats.ingest.assign`, against the lot table,
on every run -- the way the tax roll is, and for the same reason: the colour
must not wait for the next institutional reading or the next full scan. A
:data:`~flats.geom.cemetery.RED` lot is answered like any other institutional
land. A :data:`~flats.geom.cemetery.HOLD` lot keeps its measured answer and is
held YELLOW (:func:`held`).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flats.geom import cemetery as cem
from flats.ingest.lot_map import HOLD_COLUMNS

ROOT = Path(__file__).resolve().parents[2]
LAYER = "cemeteries.parquet"
META = "cemeteries.json"
COLUMNS = ("kind", "source", "name", "county", "tlid", "words", "wkb")
OUTLINE, POINT, RECORD = "outline", "point", "record"

#: The reason a held lot carries, and its flag (``flats/config/flags.yaml``).
CEMETERY_ON_LOT = "CEMETERY_ON_LOT"
FLAG = "CEMETERY-ON-LOT"

#: The feet the lot table is drawn in.
SRID = 2913
BBOX_4326 = (-123.49, 44.88, -121.65, 45.86)
USER_AGENT = "land-screen/1.0"
OSM_URL = "https://overpass-api.de/api/interpreter"
OSM_SELECTORS = """
nwr["landuse"="cemetery"]({bbox});
nwr["amenity"="grave_yard"]({bbox});
nwr["cemetery"]({bbox});
"""
OSM_FIELDS = ("name", "landuse", "amenity", "cemetery")
ORCA_CLASS = "Cemetery"
LOTS_URL = "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0"
LOTS_FIELDS = ("LEGAL_DESC", "PRPCD_DESC", "OWNER1", "OWNER2", "OWNER3")
#: Wider than :func:`flats.geom.cemetery.said_by_record`, which decides.
LOTS_WORDS = ("CEMET", "CEMAT", "CMTRY", "MAUSOL", "BURIAL", "BURYING", "GRAVE", "CREMAT", "COLUMBAR", "MEMORIAL")
#: Overpass sheds load at busy hours; these answers are asked again.
BUSY = frozenset({429, 502, 503, 504})
BUSY_WAITS_S = (15, 30, 60, 90)
USGS_URL = "https://carto.nationalmap.gov/arcgis/rest/services/structures/MapServer/37"

SOURCES: dict[str, dict[str, str]] = {
    "osm": {
        "label": "OpenStreetMap cemeteries and graveyards",
        "url": OSM_URL,
        "licence": "Open Database License 1.0, (c) OpenStreetMap contributors",
    },
    "orca": {
        "label": "Metro RLIS Outdoor Recreation and Conservation Areas, class Cemetery",
        "url": "https://drcmetro.maps.arcgis.com/sharing/rest/content/items/3949bc39e980444384312a8c4d7bdb08/data",
        "licence": "Metro RLIS open data; no licence stated on the layer",
    },
    "records": {
        "label": "Regional tax lots naming a cemetery (tax lot number and the matched words only)",
        "url": LOTS_URL,
        "licence": "public record; no licence stated on the layer",
    },
    "usgs": {
        "label": "United States Geological Survey, The National Map structures, Cemetery",
        "url": USGS_URL,
        "licence": "United States public domain",
    },
}


# --- the pull -------------------------------------------------------------------


def rows_of(
    osm: Iterable[Mapping[str, Any]],
    orca: Iterable[Mapping[str, Any]],
    records: Iterable[Mapping[str, Any]],
    usgs: Iterable[tuple[str, str | None, Any]],
) -> list[dict[str, Any]]:
    """The layer's rows: ``osm`` and ``orca`` are GeoJSON features in the
    working CRS, ``records`` tax lot attributes, ``usgs`` ``(id, name, point)``."""
    import shapely
    from shapely.geometry import shape

    from flats.ingest.delta import COUNTY_NAMES

    blank: dict[str, Any] = dict.fromkeys(COLUMNS)
    out: list[dict[str, Any]] = []

    def ground(geom: Any, source: str, name: str | None) -> None:
        kind = POINT if geom.geom_type == "Point" else OUTLINE
        if kind == OUTLINE:
            geom = shapely.make_valid(shapely.set_precision(shapely.make_valid(geom), 0.01))
            if geom.area <= 0:
                return  # an open line round nothing
        out.append({**blank, "kind": kind, "source": source, "name": name, "wkb": shapely.to_wkb(geom)})

    for f in osm:
        props = f.get("properties") or {}
        if f.get("geometry") and (
            props.get("landuse") == "cemetery" or props.get("amenity") == "grave_yard" or props.get("cemetery")
        ):
            ground(shape(f["geometry"]), f"osm:{props.get('osm')}", props.get("name"))
    for f in orca:
        props = f.get("properties") or {}
        if f.get("geometry") and props.get("UNITTYPE") == ORCA_CLASS:
            ground(shape(f["geometry"]), f"orca:{ORCA_CLASS}", props.get("SITENAME"))
    for a in records:
        said = cem.said_by_record(a.get("LEGAL_DESC"), a.get("PRPCD_DESC"), [a.get(f"OWNER{n}") for n in (1, 2, 3)])
        tlid = str(a.get("TLID") or "").rstrip()
        if said and tlid:
            county = COUNTY_NAMES.get(str(a.get("COUNTY")), str(a.get("COUNTY")))
            out.append({**blank, "kind": RECORD, "source": said[0], "county": county, "tlid": tlid, "words": said[1]})
    for ident, name, point in usgs:
        ground(point, f"usgs:{ident}", name)
    return out


def fetch(orca: Path, log: Callable[[str], None] = print) -> list[dict[str, Any]]:
    import httpx
    from shapely.geometry import Point

    from flats.ingest import overpass
    from flats.ingest.delta import iter_features

    to_feet = overpass.reprojector(SRID)
    with httpx.Client(timeout=300, headers={"User-Agent": USER_AGENT}) as client:

        def ask(method: str, url: str, **kw: Any) -> dict[str, Any]:
            for wait in (*BUSY_WAITS_S, None):
                resp = client.request(method, url, **kw)
                if resp.status_code not in BUSY or wait is None:
                    break
                log(f"{url}: {resp.status_code}, asking again in {wait} s")
                time.sleep(wait)
            resp.raise_for_status()
            doc = resp.json()
            if not isinstance(doc, dict) or "error" in doc:
                raise SystemExit(f"{url}: {str(doc)[:300]}")
            return doc

        def pages(url: str, **params: Any) -> list[dict[str, Any]]:
            got: list[dict[str, Any]] = []
            while True:
                doc = ask("POST", f"{url}/query", data={"f": "json", "resultOffset": len(got), **params})
                got += doc.get("features") or []
                if not doc.get("exceededTransferLimit") or not doc.get("features"):
                    return got

        doc = ask("POST", OSM_URL, data={"data": overpass.compose(OSM_SELECTORS, BBOX_4326)})
        overpass.check(doc)
        osm = list(overpass.features(doc["elements"], OSM_FIELDS, to_feet))
        where = " OR ".join(f"UPPER({f}) LIKE '%{w}%'" for f in LOTS_FIELDS for w in LOTS_WORDS)
        records = pages(
            LOTS_URL, where=where, outFields=",".join(("TLID", "COUNTY", *LOTS_FIELDS)),
            returnGeometry="false", orderByFields="OBJECTID",
        )
        points = pages(
            USGS_URL, where="1=1", geometry=",".join(map(str, BBOX_4326)), geometryType="esriGeometryEnvelope",
            inSR=4326, outSR=4326, spatialRel="esriSpatialRelIntersects", outFields="permanent_identifier,name",
        )
    log(f"pulled: {len(osm)} OpenStreetMap, {len(records)} tax lots, {len(points)} USGS points")
    return rows_of(
        osm,
        iter_features(orca),
        [f["attributes"] for f in records],
        [
            (
                str(p["attributes"].get("permanent_identifier")),
                p["attributes"].get("name"),
                to_feet(Point(p["geometry"]["x"], p["geometry"]["y"])),
            )
            for p in points
        ],
    )


def write(rows: Sequence[Mapping[str, Any]], out: Path, *, orca_release: str, fetched_at: str) -> dict[str, Any]:
    """The layer and its provenance. Every source must have given something:
    a source that came back empty is a failed pull, not a county without one."""
    import pandas as pd

    frame = pd.DataFrame(list(rows), columns=list(COLUMNS)).drop_duplicates()
    kept = {
        "osm": int(frame["source"].str.startswith("osm:").sum()),
        "orca": int(frame["source"].str.startswith("orca:").sum()),
        "records": int((frame["kind"] == RECORD).sum()),
        "usgs": int(frame["source"].str.startswith("usgs:").sum()),
    }
    if empty := sorted(k for k, n in kept.items() if not n):
        raise SystemExit(f"no cemetery read from {empty}: the pull failed, nothing written")
    out.mkdir(parents=True, exist_ok=True)
    frame.sort_values(["kind", "source", "county", "tlid"], na_position="first").to_parquet(
        out / LAYER, index=False, compression="zstd"
    )
    sources = {k: {**v, "fetched_at": fetched_at, "kept": kept[k]} for k, v in SOURCES.items()}
    sources["orca"]["release"] = orca_release
    meta = {"srid": SRID, "bbox_4326": list(BBOX_4326), "sources": sources}
    (out / META).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


# --- the answer -----------------------------------------------------------------


def load(path: Path | None = None, rules: cem.Rules | None = None) -> cem.Layer:
    """The committed layer. A missing one stops the run: without it a graveyard
    reads as an empty lot."""
    import pandas as pd
    import shapely

    path = path or ROOT / (rules or cem.load_rules()).layer
    if not (path / LAYER).is_file():
        raise SystemExit(f"{path / LAYER} is missing: no lot was checked for a cemetery")
    frame = pd.read_parquet(path / LAYER)
    frame = frame.astype(object).where(frame.notna(), None)
    layer = cem.Layer()
    for r in frame.to_dict("records"):
        if r["kind"] == RECORD:
            layer.records[(str(r["county"]), str(r["tlid"]))] = (str(r["source"]), str(r["words"]))
        else:
            to = layer.points if r["kind"] == POINT else layer.outlines
            to.append((shapely.from_wkb(bytes(r["wkb"])), str(r["source"]), r["name"]))
    return layer


def read_lots(
    lots: Iterable[Mapping[str, Any]], layer: cem.Layer | None = None, rules: cem.Rules | None = None
) -> dict[tuple[str, str], cem.Reading]:
    """:func:`flats.geom.cemetery.read` over the lot table's rows
    (``county``, ``tlid``, ``wkb``)."""
    import shapely

    rules = rules or cem.load_rules()
    layer = layer or load(rules=rules)
    rows = list(lots)
    shapes = shapely.from_wkb([bytes(w) if (w := r.get("wkb")) is not None else None for r in rows])
    return cem.read([((str(r.get("county")), str(r["tlid"])), g) for r, g in zip(rows, shapes, strict=True)], layer, rules)


def split(
    readings: Mapping[tuple[str, str], cem.Reading],
    counties_of: Mapping[str, Sequence[str]],
    taken: Iterable[tuple[str, str]] = (),
) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, cem.Reading]]:
    """The RED readings as institutional readings, and the held lots by TLID.

    A row names its lot by TLID alone, so a number two counties share is RED
    only where every lot of it is ruled out (``taken``: by another reading);
    otherwise it is held."""
    red = {k for k, r in readings.items() if r.answer == cem.RED}
    out = red | set(taken)
    whole = {k for k in red if all((c, k[1]) in out for c in counties_of.get(k[1], (k[0],)))}
    ruled = {
        k: {"category": cem.CATEGORY, "share": readings[k].share, "source": readings[k].source, "name": readings[k].name}
        for k in whole
    }
    return ruled, {k[1]: r for k, r in readings.items() if k not in whole}


def hold(row: Mapping[str, Any], reading: cem.Reading, said_source: Callable[[str], str] = str) -> dict[str, Any]:
    """An assign ``row`` that is not RED, held YELLOW on ``reading``: the
    reason and flag are added, and nothing else on it changes."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    name = f" ({reading.name})" if reading.name else ""
    flag = flag_plan.make(
        FLAG,
        CEMETERY_ON_LOT,
        {"lot": str(row["TLID"]).rstrip()},
        source=f"{reading.said}{name}, per {said_source(reading.source)}",
    )
    flag_plan.validate([flag])
    flags = json.loads(row.get("flags") or "[]") + json.loads(flag_plan.dumps(cites.cited([flag])))

    def and_reason(said: Any) -> str:
        return ",".join([*(r for r in str(said or "").split(",") if r), CEMETERY_ON_LOT])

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


def held(
    frame: Any, holds: Mapping[str, cem.Reading], said_source: Callable[[str], str] = str
) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every row of a held lot that is not RED held
    (:func:`hold`), and those lots."""
    at: dict[Any, dict[str, Any]] = {}
    lots: set[str] = set()
    ours = frame["TLID"].map(lambda t: str(t).rstrip() in holds) if len(frame) else []
    for i in frame.index[ours] if len(frame) else ():
        if frame.at[i, "colour"] == "red":
            continue
        tlid = str(frame.at[i, "TLID"]).rstrip()
        at[i] = hold({c: frame.at[i, c] for c in HOLD_COLUMNS}, holds[tlid], said_source)
        lots.add(tlid)
    if at:
        frame = frame.copy()
        for c in HOLD_COLUMNS[1:]:
            frame[c] = frame[c].astype(object)
            frame.loc[list(at), c] = [r[c] for r in at.values()]
    return frame, sorted(lots)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--orca", type=Path, required=True, help="the snapshot's rlis_orca.geojson")
    ap.add_argument("--orca-release", required=True, help="Metro's release of it, e.g. 2026_08")
    ap.add_argument("--out", type=Path, required=True, help="data/flats/cemeteries/<date>")
    args = ap.parse_args(argv)
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta = write(fetch(args.orca), args.out, orca_release=args.orca_release, fetched_at=fetched_at)
    print(json.dumps({k: v["kept"] for k, v in meta["sources"].items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
