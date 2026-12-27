"""Ground the open street map draws as shops (FOLLOWUPS 543).

Steph ruled malls and shopping centres RED (rulings.yaml
2026-10-06-institutional-land-red). The institutional pull asks OpenStreetMap for
``shop=mall`` alone, and most of the county's centres, strips and stores are drawn
there only as ``landuse=retail``: a GREEN stood on the car park of Garden Home
Marketplace. A centre OpenStreetMap names is RED by name
(``flats/config/roll_red.yaml``, ``shopping_centre``). Every other lot at least
half on such ground is held YELLOW here, whatever it measured, because a car
park a working shop needs is not an empty lot and the map does not say which is
which. ``flats/config/retail_land.yaml`` says what each lot a person looked at
is; a lot nobody has looked at is held as unread.

    python -m flats.ingest.retail_land --out data/flats/retail_land/<date>

then point ``layer`` of ``flats/config/retail_land.yaml`` at the new directory.
The download is untrusted data: parsed as JSON and matched, never run.

**Where it is read.** By :mod:`flats.ingest.assign`, against the lot table, on
every run, so no scan is needed and a lot that turns GREEN next month is held
until somebody looks. It never lifts a colour.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from flats.ingest.holds import held as hold_rows

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "flats" / "config" / "retail_land.yaml"
LAYER = "retail_land.parquet"
META = "retail_land.json"
COLUMNS = ("source", "name", "wkb")

#: The reason a held lot carries, and its flag (``flats/config/flags.yaml``).
RETAIL_LAND = "RETAIL_LAND"
FLAG = "RETAIL-LAND"
HOLD, CLEAR = "hold", "clear"
#: What a lot nobody has looked at is.
UNREAD = "unread"

SELECTORS = 'nwr["landuse"="retail"]({bbox});'
FIELDS = ("name", "landuse")
LICENCE = "Open Database License 1.0, (c) OpenStreetMap contributors"


@dataclass(frozen=True)
class Kind:
    """What stands on the ground, and what that does to the lot."""

    answer: str
    words: str


@dataclass(frozen=True)
class Rules:
    min_share: float
    layer: str
    kinds: Mapping[str, Kind]
    #: ``(county, tlid)`` -> (kind, what the reader saw there).
    looked: Mapping[tuple[str, str], tuple[str, str]]


@dataclass(frozen=True)
class Reading:
    kind: str
    share: float
    said: str


def load_rules(path: Path = CONFIG) -> Rules:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    share = float(doc["min_share"])
    if not 0 < share <= 1:
        raise ValueError(f"{path.name}: min_share {share} is not a share")
    # The groups Steph has not answered, each switched by its one word.
    asked = doc.get("asked") or {}
    if bad := sorted(k for k, v in asked.items() if v not in (HOLD, CLEAR)):
        raise ValueError(f"{path.name}: asked {bad} need hold or clear")
    kinds = {k: Kind(asked.get(v["answer"], v["answer"]), str(v["words"]).strip()) for k, v in doc["kinds"].items()}
    if bad := sorted(k for k, v in kinds.items() if v.answer not in (HOLD, CLEAR) or not v.words):
        raise ValueError(f"{path.name}: {bad} need an answer (hold or clear) and words")
    if kinds[UNREAD].answer != HOLD:
        raise ValueError(f"{path.name}: a lot nobody has looked at is held")
    looked: dict[tuple[str, str], tuple[str, str]] = {}
    for row in doc.get("looked") or ():
        key = (str(row["county"]), str(row["tlid"]).rstrip())
        if key in looked or row["kind"] not in kinds or row["kind"] == UNREAD:
            raise ValueError(f"{path.name}: {key} is listed twice or as no known kind")
        looked[key] = (row["kind"], str(row.get("saw") or "").strip())
        if kinds[row["kind"]].answer == CLEAR and not looked[key][1]:
            raise ValueError(f"{path.name}: {key} is cleared without saying what was seen")
    return Rules(share, str(doc["layer"]), kinds, looked)


# --- the pull -------------------------------------------------------------------


def rows_of(features: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The layer's rows, of GeoJSON features in the lot table's CRS."""
    import shapely
    from shapely.geometry import shape

    out = []
    for f in features:
        props = f.get("properties") or {}
        if not f.get("geometry") or props.get("landuse") != "retail":
            continue
        geom = shapely.make_valid(shapely.set_precision(shapely.make_valid(shape(f["geometry"])), 0.01))
        if geom.area > 0:  # not a lone point, nor an open line round nothing
            out.append({"source": f"osm:{props.get('osm')}", "name": props.get("name"), "wkb": shapely.to_wkb(geom)})
    return out


def fetch() -> list[dict[str, Any]]:
    import httpx

    from flats.ingest import overpass
    from flats.ingest.cemetery import BBOX_4326, BUSY, BUSY_WAITS_S, OSM_URL, SRID, USER_AGENT

    with httpx.Client(timeout=300, headers={"User-Agent": USER_AGENT}) as client:
        for wait in (*BUSY_WAITS_S, None):
            resp = client.post(OSM_URL, data={"data": overpass.compose(SELECTORS, BBOX_4326)})
            if resp.status_code not in BUSY or wait is None:
                break
            time.sleep(wait)
    resp.raise_for_status()
    answer = resp.json()
    overpass.check(answer)
    return rows_of(overpass.features(answer["elements"], FIELDS, overpass.reprojector(SRID)))


def write(rows: Sequence[Mapping[str, Any]], out: Path, *, fetched_at: str) -> dict[str, Any]:
    """The layer and its provenance. An empty pull is a failed one."""
    import pandas as pd

    from flats.ingest.cemetery import BBOX_4326, OSM_URL, SRID

    if not rows:
        raise SystemExit("no retail land read: the pull failed, nothing written")
    frame = pd.DataFrame(list(rows), columns=list(COLUMNS)).drop_duplicates("source").sort_values("source")
    out.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out / LAYER, index=False, compression="zstd")
    meta = {
        "label": "OpenStreetMap landuse=retail",
        "url": OSM_URL,
        "licence": LICENCE,
        "fetched_at": fetched_at,
        "srid": SRID,
        "bbox_4326": list(BBOX_4326),
        "kept": len(frame),
    }
    (out / META).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


# --- the answer -----------------------------------------------------------------


def load(path: Path | None = None, rules: Rules | None = None) -> list[tuple[Any, str, str | None]]:
    """The committed layer as ``(ground, source, name)``. A missing one stops the
    run: without it a shop's car park reads as an empty lot."""
    import pandas as pd
    import shapely

    path = path or ROOT / (rules or load_rules()).layer
    if not (path / LAYER).is_file():
        raise SystemExit(f"{path / LAYER} is missing: no lot was checked for a shop's ground")
    frame = pd.read_parquet(path / LAYER)
    frame = frame.astype(object).where(frame.notna(), None)
    return [(shapely.from_wkb(bytes(r["wkb"])), str(r["source"]), r["name"]) for r in frame.to_dict("records")]


def read(
    lots: Iterable[Mapping[str, Any]], layer: Sequence[tuple[Any, str, str | None]], rules: Rules
) -> dict[tuple[str, str], Reading]:
    """Every lot of the table (``county``, ``tlid``, ``wkb``) at least
    ``min_share`` on retail ground, and every lot looked at by name."""
    import shapely

    tree = shapely.STRtree([g for g, _, _ in layer])
    rows = [r for r in lots if r.get("wkb") is not None]
    shapes = shapely.make_valid(shapely.from_wkb([bytes(r["wkb"]) for r in rows]))
    near: dict[int, list[int]] = {}
    if rows and layer:
        for lot, ground in zip(*tree.query(shapes, predicate="intersects"), strict=True):
            near.setdefault(int(lot), []).append(int(ground))
    out: dict[tuple[str, str], Reading] = {}
    for i, row in enumerate(rows):
        key = (str(row.get("county")), str(row["tlid"]).rstrip())
        kind, saw = rules.looked.get(key, (UNREAD, ""))
        at = near.get(i, [])
        # Two outlines over the same ground count once.
        share = shapes[i].intersection(shapely.union_all([layer[j][0] for j in at])).area / shapes[i].area if at else 0.0
        if kind == UNREAD and share < rules.min_share:
            continue
        name = next((layer[j][2] for j in at if layer[j][2]), None)
        said = f"{rules.kinds[kind].words}{f': {saw}' if saw else ''}"
        said += f" (OpenStreetMap draws {share:.0%} of the lot as shop ground{f', {name}' if name else ''})"
        out[key] = Reading(kind, share, said)
    return out


def held(frame: Any, readings: Mapping[tuple[str, str], Reading], rules: Rules) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every such lot that is not RED held YELLOW, bar
    the kinds the rules clear, and those lots."""
    holds = {k[1]: r.said for k, r in readings.items() if rules.kinds[r.kind].answer == HOLD}
    return hold_rows(frame, holds, FLAG, RETAIL_LAND)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--out", type=Path, required=True, help="data/flats/retail_land/<date>")
    args = ap.parse_args(argv)
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(json.dumps(write(fetch(), args.out, fetched_at=fetched_at)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
