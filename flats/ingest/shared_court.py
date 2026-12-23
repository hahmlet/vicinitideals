"""The land divisions that could hold a shared court, and the lots beside none.

A shared court lies in a tract, a land division makes the tract, and the
concept has existed only since the date ``flats/config/shared_court.yaml``
gives (:mod:`flats.geom.shared_court`). This step pulls the county surveyor's
map of recorded plats (the free SAIL layers: subdivisions and partitions) and
keeps the ground of every one recorded since, as ``plats.parquet``.

That map misses about one plat in a hundred, and a missing plat would read as
"no land division", the opening answer. So the city's tax lots are read beside
it: a tax lot whose legal description names a partition plat of those years, or
a tract of a subdivision no older plat under it is named for, is kept too, as
ground a newer plat may have made (``source`` ``roll``).

The downloads are untrusted data: parsed as JSON and matched, never run. Re-pull
yearly with the tax roll -- a plat recorded after the pull is not in it, and a
lot beside a court built since would read as older than it is.

    uv run python -m flats.ingest.shared_court --out data/flats/shared_court/2026-12-22

The bridge reads the committed file (:func:`with_ruled_out`).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flats.geom import shared_court as sc
from flats.geom.roll import tract_number

ROOT = Path(__file__).resolve().parents[2]
SURVEYS_URL = "https://www3.multco.us/gisagspublic/rest/services/Survey/SAIL/MapServer"
#: SAIL's layers of recorded plats. A condominium plat divides no land.
SURVEY_LAYERS = {"subdivision": 5, "partition": 7}
#: Plats of vacated streets, which make no lot or tract.
VACATION = "Vacation"
LOTS_URL = "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0"
LOTS_WHERE = ("LEGAL_DESC LIKE '%PARTITION PLAT 20%'", "LEGAL_DESC LIKE '%TRACT%'")
#: The feet the stage files are drawn in.
SRID = 2913
PLATS = "plats.parquet"
META = "plats.json"

_PARTITION_ID = re.compile(r"^PN(\d{4})-")
_BOOK_ID = re.compile(r"^PL(\d{4})-")
#: The oldest plats, kept in the county's record books: before 1900.
_RECORD_BOOK = re.compile(r"^RECBK")
_NAMED_PARTITION = re.compile(r"PARTITION PLAT (\d{4})-\d+")
_NAMED_TRACT = re.compile(r"\bTRACTS? [A-Z]\b")
#: Letters of a subdivision's name that must agree for a tract to be its own:
#: the roll abbreviates the tail ("ARDELL AC").
NAME_LETTERS = 8


def since(survey_id: str | None, place: sc.Place) -> bool:
    """Whether a recorded plat's number puts it at or after the place's date.
    A number that says neither is taken as since: held, never opened."""
    text = str(survey_id or "")
    if got := _PARTITION_ID.match(text):
        return int(got.group(1)) >= place.first_partition_year
    if got := _BOOK_ID.match(text):
        return int(got.group(1)) > place.last_book_before
    return not _RECORD_BOOK.match(text)


def _name(text: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper().replace(" AND ", "&"))[:NAME_LETTERS]


def roll_says_since(legal: str | None, old_names: Iterable[str | None], place: sc.Place) -> bool:
    """Whether a tax lot's legal description leaves room for a newer plat the
    survey map does not show: it names a partition of those years, or a
    tract of a subdivision none of the older plats under it is named for."""
    text = str(legal or "").upper()
    if got := _NAMED_PARTITION.search(text):
        return int(got.group(1)) >= place.first_partition_year
    if not _NAMED_TRACT.search(text):
        return False
    own = _name(text.split(",")[0])
    return own not in {_name(n) for n in old_names if n}


def _polygon(rings: Sequence[Sequence[Sequence[float]]] | None) -> Any:
    from shapely.geometry import Polygon

    shape = Polygon()
    for ring in rings or []:
        if len(ring) > 3:
            shape = shape.symmetric_difference(Polygon(ring).buffer(0))
    return shape


def classify(
    surveys: Sequence[tuple[str, Mapping[str, Any], Any]],
    lots: Sequence[tuple[Mapping[str, Any], Any]],
    place: sc.Place,
) -> list[dict[str, Any]]:
    """The ground a land division since the date made, or may have:
    ``plat``, ``source`` (``survey`` or ``roll``) and ``geom``.

    ``surveys`` is ``(kind, attributes, polygon)`` per recorded plat and
    ``lots`` ``(attributes, polygon)`` per tax lot."""
    import shapely

    made = [(a, g, since(a.get("SURVEYID"), place)) for _, a, g in surveys if a.get("SURVEYTYPE") != VACATION]
    out = [
        {"plat": str(a.get("SURVEYID") or ""), "source": "survey", "geom": g}
        for a, g, new in made
        if new and not g.is_empty
    ]
    tree = shapely.STRtree([g for _, g, _ in made])
    for attrs, shape in lots:
        if shape.is_empty:
            continue
        at = shape.representative_point()
        under = [made[int(i)] for i in tree.query(at, predicate="intersects")]
        if any(new for _, _, new in under):
            continue
        if roll_says_since(attrs.get("LEGAL_DESC"), [a.get("SUBDIVISIO") for a, _, _ in under], place):
            out.append({"plat": str(attrs.get("LEGAL_DESC"))[:60], "source": "roll", "geom": shape})
    return out


def fetch(log: Callable[[str], None] = print) -> tuple[list[Any], list[Any]]:
    """The two raw pulls :func:`classify` reads, one request at a time."""
    import httpx

    with httpx.Client(timeout=120, headers={"User-Agent": "plat reader"}) as client:

        def ask(url: str, **params: Any) -> dict[str, Any]:
            resp = client.post(f"{url}/query", data={"f": "json", "outSR": SRID, "geometryPrecision": 2, **params})
            resp.raise_for_status()
            got = resp.json()
            if not isinstance(got, dict) or "error" in got:
                raise SystemExit(f"{url}: {got}")
            return got

        def pull(url: str, where: str, fields: str) -> list[Any]:
            ids = sorted(ask(url, where=where, returnIdsOnly="true").get("objectIds") or [])
            got: list[Any] = []
            for i in range(0, len(ids), 250):
                body = ask(
                    url, objectIds=",".join(map(str, ids[i : i + 250])), outFields=fields, returnGeometry="true"
                )
                got += [
                    (f.get("attributes") or {}, _polygon((f.get("geometry") or {}).get("rings")))
                    for f in body.get("features") or []
                ]
            if len(got) != len(ids):
                raise SystemExit(f"{url}: {len(ids)} records, {len(got)} read")
            log(f"  {url} {where}: {len(got):,}")
            return got

        surveys = [
            (kind, a, g)
            for kind, layer in SURVEY_LAYERS.items()
            for a, g in pull(f"{SURVEYS_URL}/{layer}", "1=1", "SURVEYID,SURVEYTYPE,SUBDIVISIO")
        ]
        lots = [x for where in LOTS_WHERE for x in pull(LOTS_URL, where, "STATE_ID,LEGAL_DESC")]
    return surveys, lots


def run(out: Path, place: sc.Place, log: Callable[[str], None] = print) -> Path:
    import pandas as pd
    import shapely

    surveys, lots = fetch(log)
    kept = classify(surveys, lots, place)
    frame = pd.DataFrame(
        {
            "plat": [k["plat"] for k in kept],
            "source": [k["source"] for k in kept],
            "wkb": [shapely.to_wkb(k["geom"]) for k in kept],
        }
    ).drop_duplicates()
    out.mkdir(parents=True, exist_ok=True)
    frame.sort_values(["source", "plat"]).to_parquet(out / PLATS, index=False, compression="zstd")
    meta = {
        "surveys": SURVEYS_URL,
        "lots": LOTS_URL,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "plats_read": len(surveys),
        "lots_read": len(lots),
        "kept": {str(k): int(v) for k, v in frame["source"].value_counts().items()},
        "first_partition_year": place.first_partition_year,
        "last_book_before": place.last_book_before,
    }
    (out / META).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    log(json.dumps(meta["kept"]))
    return out / PLATS


# --- the bridge -----------------------------------------------------------------


def ruled_out(
    row: Mapping[str, Any], new: tuple[Any, Sequence[Any]], fabric: tuple[Any, Sequence[Any], Sequence[str]]
) -> str | None:
    """:data:`flats.geom.shared_court.NO_NEW_PLAT`, ``PUBLIC_FRONT`` or None
    for one row with a private street line. ``new`` is the tree and polygons
    of :data:`PLATS`; ``fabric`` those of the tax lots, with their TLIDs."""
    import shapely

    edges = json.loads(row.get("edges_json") or "[]")
    kinds = json.loads(row.get("street_kind_json") or "null")
    if not isinstance(kinds, list) or len(kinds) != len(edges):
        return None
    private = sc.private_lines(edges, kinds)
    if not private:
        return None
    if not any(sc.new_plat_beside(line, *new) for line in private):
        return sc.NO_NEW_PLAT
    if not row.get("lot_wkb"):
        return None
    lot = shapely.from_wkb(bytes(row["lot_wkb"]))
    tree, parcels, tlids = fabric

    def reach(line: Sequence[Any]) -> float:
        return sc.tract_reach(line, lot, tree, parcels, lambda i: tract_number(tlids[i]))

    bearings = json.loads(row.get("front_bearings_json") or "[]")
    return sc.PUBLIC_FRONT if sc.public_front(edges, kinds, bearings, reach) else None


def with_ruled_out(
    rows: list[dict[str, Any]], fabric: Path, layer_of: Callable[[Mapping[str, Any]], str | None]
) -> dict[str, int]:
    """Record, in place, why a private way beside a row's lot is not a shared
    court on its front (:data:`flats.geom.shared_court.ROW_KEY`), on every row
    of a place the config names, and count each answer. A place whose plat
    file is missing answers nothing, so its lots stay held."""
    import pandas as pd
    import shapely

    counts = dict.fromkeys(sorted(sc.RULED_OUT), 0)
    lots: tuple[Any, Sequence[Any], Sequence[str]] | None = None
    for layer_id, place in sc.load().items():
        path = ROOT / place.plats
        reached = [r for r in rows if layer_of(r) == layer_id and "drive" in str(r.get("street_kind_json") or "")]
        if not reached or not path.is_file():
            continue
        plats = shapely.from_wkb(pd.read_parquet(path, columns=["wkb"])["wkb"].to_numpy())
        if lots is None:
            frame = pd.read_parquet(fabric, columns=["TLID", "wkb"])
            frame = frame[[tract_number(t) for t in frame["TLID"]]]
            parcels = shapely.from_wkb(frame["wkb"].to_numpy())
            lots = (shapely.STRtree(parcels), parcels, [str(t) for t in frame["TLID"]])
        new = (shapely.STRtree(plats), plats)
        for row in reached:
            why = ruled_out(row, new, lots)
            if why is not None:
                row[sc.ROW_KEY] = why
                counts[why] += 1
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True, help="data/flats/shared_court/<date>")
    ap.add_argument("--layer", default=next(iter(sc.load())))
    args = ap.parse_args(argv)
    run(args.out, sc.load()[args.layer])
    return 0


if __name__ == "__main__":
    sys.exit(main())
