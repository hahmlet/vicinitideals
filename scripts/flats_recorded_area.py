"""List the lots drawn over 10% larger than the area their county records.

The assign step asks of such a lot whether its plan needs the unproven ground
(:mod:`flats.ingest.recorded_area`, FOLLOWUPS 542). Two public tax lot layers
carry both numbers. Metro's holds Clackamas and Washington, recorded to 0.01
acre; PortlandMaps' holds Multnomah to the square foot. A lot recorded at zero
(most of Clackamas County) cannot be compared and is not written. Run it
whenever a new lot map is taken in::

    python -I scripts/flats_recorded_area.py --out flats/config/recorded_area.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import urllib.parse
import urllib.request

METRO = "https://services2.arcgis.com/McQ0OlIABe29rJJy/arcgis/rest/services/Taxlots_(Public)/FeatureServer/3"
PORTLANDMAPS = "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0"
SQFT = 43560
#: As flats.ingest.recorded_area.OVER. The building alone covers over 1,500 sq ft.
OVER = 1.10
SMALLEST_SQFT = 1500
PAGE = 2000


def _get(layer: str, **params: object) -> dict:
    data = urllib.parse.urlencode({"f": "json", "returnGeometry": "false", **params}).encode()
    request = urllib.request.Request(f"{layer}/query", data, headers={"User-Agent": "taxlot-list-client"})
    with urllib.request.urlopen(request, timeout=120) as r:
        page = json.load(r)
    if "error" in page:
        raise RuntimeError(f"{layer}: {page['error']}")
    return page


def _lots(layer: str, order: str, where: str, recorded: str, per: int) -> list[tuple[str, int, int]]:
    """(TLID, recorded sq ft, drawn sq ft) of the lots of ``where`` drawn over
    their record, the field ``recorded`` in units of ``per`` sq ft."""
    where = f"{where} AND {recorded} > 0 AND AREA >= {SMALLEST_SQFT} AND AREA > {OVER * per} * {recorded}"
    count = _get(layer, where=where, returnCountOnly="true")["count"]
    rows: list[dict] = []
    while len(rows) < count:
        page = _get(
            layer, where=where, outFields=f"TLID,AREA,{recorded}", orderByFields=order,
            resultOffset=len(rows), resultRecordCount=PAGE,
        ).get("features") or []
        if not page:
            raise RuntimeError(f"{layer}: read {len(rows)} of {count} lots")
        # PortlandMaps names a field by its whole table.
        rows += [{k.rsplit(".", 1)[-1]: v for k, v in f["attributes"].items()} for f in page]
    return [(r["TLID"].rstrip(), round(r[recorded] * per), round(r["AREA"])) for r in rows]


def read() -> list[tuple[str, int, int]]:
    """Every lot listed once, in TLID order. A lot with several tax accounts
    keeps the largest area recorded."""
    rows = _lots(METRO, "FID", "COUNTY IN ('C', 'W')", "A_T_ACRES", SQFT)
    rows += _lots(PORTLANDMAPS, "OBJECTID", "COUNTY = 'M'", "A_T_SQFT", 1)
    kept: dict[str, tuple[str, int, int]] = {}
    for row in rows:
        if row[0] not in kept or row[1] > kept[row[0]][1]:
            kept[row[0]] = row
    return [kept[t] for t in sorted(kept)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    rows = read()
    with open(ap.parse_args().out, "w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(("tlid", "recorded_sqft", "drawn_sqft"))
        out.writerows(rows)
    print(f"{len(rows):,} lots")


if __name__ == "__main__":
    main()
