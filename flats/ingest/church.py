"""Church land: which lots a place of worship stands on (FOLLOWUPS 293).

Steph DECIDED 2026-12-18: big lots whose current use is "larger" go on hold
(:mod:`flats.ingest.sleep`), but church land never does -- churches divest
land, and the big church lots are the ones worth a look (she kept churches
screened on 2026-10-06, FOLLOWUPS 47). So church land is tagged first, from
public map data, and the tag is one Steph can filter on.

A TAG, never a colour. Churches are not institutional land: nothing here
makes a lot RED or takes it out of the scan, and a church's school stays a
school (``flats/config/institutional.yaml``: RED by that reading, whatever
this one says). What reads the tag: the on-hold rule (a church lot is never
on hold), the Lots page's filter and the lot page.

**The map.** The snapshot's ``osm_worship`` (OpenStreetMap through Overpass,
``flats/config/pipeline.yaml``): every ``amenity=place_of_worship``, every
building tagged as a religious building, every ``landuse=religious`` -- as
polygons where they are drawn, points where they are not.

**The reading.** A lot is church land when

* ``share``: the union of the worship outlines covers at least ``min_share``
  of the lot's area -- the institutional layer's own rule and number
  (``flats/config/institutional.yaml``), read from there so the two never
  drift apart; or
* ``point``: a place of worship mapped as a point stands on the lot (the lot
  that holds it; on the line between two lots, both); or
* ``outline``: a worship outline's own point (``representative_point``, which
  is always inside it) stands on the lot. A church is usually drawn as its
  building, and a church building on a two-acre lot covers a fifth of it: by
  the share rule alone the very lots Steph asked about would go untagged.
  Tagging them errs toward scanning, never toward a colour.

**What it cannot see.** A congregation nobody mapped, or one meeting in a
building tagged as something else, is not tagged: such a big built lot can
go on hold. The cost is a lot left unscanned until the quarterly sweep, never
a colour.

    uv run python -m flats.ingest.church \\
        --lots data/flats/normalized/2026-10-01/lots.parquet \\
        --sources data/flats/sources/2026-10-01 --out data/flats/church/2026-10-01
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

OSM_KEY = "osm_worship"
CHURCH = "church.parquet"
#: The same rows beside it: the live api container has no parquet reader.
CHURCH_CSV = "church.csv"
META = "church.json"
COLUMNS = ("county", "TLID", "how", "share", "source", "name", "religion")
#: How a lot was tagged, strongest first (a lot tagged two ways keeps the first).
HOW = ("share", "point", "outline")
#: Buildings OpenStreetMap tags as religious (the ``building`` key's documented values).
RELIGIOUS_BUILDINGS = frozenset({
    "religious", "church", "chapel", "cathedral", "mosque", "synagogue", "temple", "shrine", "monastery",
    "kingdom_hall",
})


def is_worship(props: Mapping[str, Any]) -> bool:
    """The element marks a place of worship."""
    return (
        props.get("amenity") == "place_of_worship"
        or props.get("building") in RELIGIOUS_BUILDINGS
        or props.get("landuse") == "religious"
    )


def min_share() -> float:
    """The institutional layer's share, read from its file (the same rule, one number)."""
    from flats.geom.institutional import load_rules

    return load_rules().min_share


def read_worship(features: Iterable[Mapping[str, Any]]) -> tuple[list[Any], list[tuple[str, str | None, str | None]],
                                                                list[Any], list[tuple[str, str | None, str | None]]]:
    """The worship outlines and points (working CRS), each with ``(source, name, religion)``."""
    import shapely
    from shapely.geometry import shape

    outlines: list[Any] = []
    outline_labels: list[tuple[str, str | None, str | None]] = []
    points: list[Any] = []
    point_labels: list[tuple[str, str | None, str | None]] = []
    for f in features:
        props = f.get("properties") or {}
        if not f.get("geometry") or not is_worship(props):
            continue
        g = shape(f["geometry"])
        label = (f"osm:{props.get('osm')}", props.get("name"), props.get("religion"))
        if g.geom_type in ("Point", "MultiPoint"):
            for p in getattr(g, "geoms", [g]):
                points.append(p)
                point_labels.append(label)
            continue
        if g.geom_type not in ("Polygon", "MultiPolygon"):
            continue  # a line holds no church
        if not g.is_valid:
            g = shapely.make_valid(g)
        if g.is_empty or g.area <= 0:
            continue
        outlines.append(g)
        outline_labels.append(label)
    return outlines, outline_labels, points, point_labels


def classify(lots: Sequence[Any], features: Iterable[Mapping[str, Any]], *, share: float | None = None) -> list[dict[str, Any] | None]:
    """For each lot geometry (working CRS): ``{how, share, source, name, religion}``, or None."""
    import numpy as np
    import shapely
    from shapely import STRtree

    from flats.geom.institutional import Category, Land, Rules
    from flats.geom.institutional import classify as share_of

    floor = min_share() if share is None else share
    outlines, outline_labels, points, point_labels = read_worship(features)
    n = len(lots)
    got: list[dict[str, Any] | None] = [None] * n
    rules = Rules(min_share=floor, line_half_width_ft=0.0, orca_owners=frozenset(),
                  categories=(Category(key="church", words="church land"),))
    land = Land(rules)
    for g, (source, name, religion) in zip(outlines, outline_labels):
        land.add("church", g, source, name)
    religion_of = {source: religion for source, _n, religion in [*outline_labels, *point_labels]}
    for i, r in enumerate(share_of(lots, land)):
        if r is not None:
            got[i] = {"how": "share", "share": round(r.share, 4), "source": r.source, "name": r.name,
                      "religion": religion_of.get(r.source)}
    marks = [*points, *(g.representative_point() for g in outlines)]
    labels = [*(("point", *lb) for lb in point_labels), *(("outline", *lb) for lb in outline_labels)]
    valid = [i for i, g in enumerate(lots) if g is not None and not shapely.is_empty(g)]
    if marks and valid:
        geoms = np.asarray([lots[i] for i in valid], dtype=object)
        tree = STRtree(shapely.make_valid(geoms))
        mi, li = tree.query(np.asarray(marks, dtype=object), predicate="intersects")
        for m, k in sorted(zip(mi.tolist(), li.tolist())):
            at = valid[k]
            how, source, name, religion = labels[m]
            held = got[at]
            if held is None or HOW.index(how) < HOW.index(held["how"]):
                got[at] = {"how": how, "share": None, "source": source, "name": name, "religion": religion}
    return got


def measure(lots: Any, features: Iterable[Mapping[str, Any]], *, share: float | None = None) -> Any:
    """The church rows for ``lots`` (columns county, tlid, wkb)."""
    import pandas as pd
    import shapely

    geoms = [shapely.from_wkb(w) if w is not None else None for w in lots["wkb"]]
    got = classify(geoms, features, share=share)
    tlids = lots["tlid"].astype(str).str.rstrip().to_numpy()
    counties = lots["county"].astype(str).to_numpy()
    rows = [{"county": counties[i], "TLID": tlids[i], **r} for i, r in enumerate(got) if r is not None]
    return pd.DataFrame(rows, columns=list(COLUMNS))


def read(path: Path | None) -> Any:
    """The church frame, or None when no path is given."""
    import pandas as pd

    if path is None:
        return None
    file = path / CHURCH if path.is_dir() else path
    if not file.is_file():
        raise FileNotFoundError(f"no church reading at {file}")
    beside = file.with_suffix(".csv")
    if beside.is_file():
        frame = pd.read_csv(beside, dtype={c: str for c in COLUMNS if c != "share"}, keep_default_na=False, na_values=[""])
    else:
        frame = pd.read_parquet(file)
    lacking = set(COLUMNS) - set(frame.columns)
    if lacking:
        raise SystemExit(f"{file} lacks {sorted(lacking)}")
    frame["TLID"] = frame["TLID"].astype(str).str.rstrip()
    return frame


def keys(path: Path | None) -> set[tuple[str, str]] | None:
    """``(county, TLID)`` of every church lot; None when there is no reading (not "no churches")."""
    frame = read(path)
    if frame is None:
        return None
    return set(zip(frame["county"].astype(str), frame["TLID"]))


def _worship_file(sources: Path) -> Path | None:
    mp = sources / "manifest.json"
    manifest = json.loads(mp.read_text(encoding="utf-8")) if mp.is_file() else {}
    entry = (manifest.get("datasets") or {}).get(OSM_KEY) or {}
    if entry and entry.get("status") not in ("acquired", "present"):
        return None
    path = sources / str(entry.get("file") or f"{OSM_KEY}.geojson")
    return path if path.is_file() else None


def run(lots_path: Path, sources: Path, out: Path, *, log: Callable[[str], None] = print) -> dict[str, Any]:
    import pandas as pd

    from flats.ingest.delta import iter_features
    from flats.ingest.transit import read_lots

    started = time.monotonic()
    worship = _worship_file(sources)
    if worship is None:
        raise SystemExit(f"{sources} lacks {OSM_KEY}: run acquire --keys {OSM_KEY}")
    lots = read_lots(lots_path)
    if "county" not in lots.columns:
        lots["county"] = pd.read_parquet(lots_path, columns=["county"])["county"].to_numpy()
    lots = lots.rename(columns={"TLID": "tlid"})
    share = min_share()
    frame = measure(lots, iter_features(worship), share=share)
    out.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out / CHURCH, index=False)
    frame.to_csv(out / CHURCH_CSV, index=False)
    manifest = sources / "manifest.json"
    datasets = (json.loads(manifest.read_text(encoding="utf-8")).get("datasets") or {}) if manifest.is_file() else {}
    meta = {
        "lots": int(len(lots)),
        "church": int(len(frame)),
        "by_how": {k: int(v) for k, v in sorted(Counter(frame["how"]).items())},
        "by_county": {k: int(v) for k, v in sorted(Counter(frame["county"]).items())},
        "min_share": share,
        "lots_file": str(lots_path),
        "sources": str(sources),
        "sha256": (datasets.get(OSM_KEY) or {}).get("sha256"),
        "seconds": round(time.monotonic() - started, 1),
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (out / META).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log(f"church land: {len(frame):,} of {len(lots):,} lots ({', '.join(f'{k} {v:,}' for k, v in meta['by_how'].items())})")
    return meta


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--lots", type=Path, required=True, help="the normalize stage's lots.parquet")
    ap.add_argument("--sources", type=Path, required=True, help="an acquire snapshot holding osm_worship")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    run(args.lots, args.sources, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["CHURCH", "CHURCH_CSV", "COLUMNS", "OSM_KEY", "classify", "is_worship", "keys", "measure", "read", "run"]
