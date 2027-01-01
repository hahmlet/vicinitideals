"""Find the lots a middle housing land division made, before a release (FOLLOWUPS 670).

Reads public records only, and the assigned table:

* Portland: the city's land division and final plat cases (the definitive record: a middle
  housing division has its own case kind) and its tax lots;
* Multnomah: the county surveyor's index of plats, with their outlines and filing dates;
* Clackamas: the county's index of surveys and subdivisions, the same;
* Washington: the plat each lot's legal description names. The county's plats carry no date
  there, so a plat is old by the year in its number or by the houses on it.

Every lot of a recorded middle housing plat in Portland is listed, whatever its colour, and every
GREEN of ``assigned`` that stands on a plat of 2022 or since. It prints what
``flats/config/middle_parcels.csv`` does not hold, and with ``--write`` adds it there: an ordinary
plat as ``ordinary``, and one that no record explains as ``unclear``, which
:mod:`flats.ingest.middle_parcels` holds YELLOW until a person has read it. Assign again after that.

    python scripts/flats_middle_parcels.py <assigned lots.parquet> <normalized lots.parquet> [--write]

About 4 minutes and 400 MB. No owner's name is asked for or stored.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections.abc import Iterable
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flats.ingest import middle_parcels as mp  # noqa: E402

CITY = "https://www.portlandmaps.com/arcgis/rest/services/Public"
CASES, SITES, LOTS = f"{CITY}/BDS_Permit/MapServer/22", f"{CITY}/BDS_Layers/MapServer/41", f"{CITY}/Taxlots/MapServer/0"
SAIL = "https://www3.multco.us/gisagspublic/rest/services/Survey/SAIL/MapServer"
CLACKAMAS = "https://services3.arcgis.com/I2eWXOndpF9m8oKC/arcgis/rest/services/Subdivison_Sample_Data/FeatureServer/0"
WASHINGTON = ("https://gispub.co.washington.or.us/server/rest/services/Urban_Services_Plan_Framework/"
              "Urban_Services_Framework/FeatureServer/151")
SINCE = f"{mp.FIRST_YEAR}-01-01"


def day(ms: Any) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat() if ms else ""


def pull(client: Any, url: str, where: str, fields: str, *, outlines: bool = True) -> list[dict[str, Any]]:
    """Every row of a public map layer, by its ids so none is cut off."""
    def ask(**asked: Any) -> dict[str, Any]:
        said = client.post(f"{url}/query", data={"f": "json", "outSR": 2913, **asked})
        said.raise_for_status()
        if "error" in (got := said.json()):
            raise SystemExit(f"{url}: {got['error']}")
        return got

    ids = sorted(ask(where=where, returnIdsOnly="true").get("objectIds") or [])
    out: list[dict[str, Any]] = []
    step = 250 if outlines else 1000
    for i in range(0, len(ids), step):
        out += ask(objectIds=",".join(map(str, ids[i : i + step])), outFields=fields, returnGeometry=str(outlines).lower())["features"]
    if len(out) != len(ids):
        raise SystemExit(f"{url}: {len(out)} rows of {len(ids)}")
    return out


def outline(row: dict[str, Any]) -> Any:
    from shapely.geometry import Polygon

    shape = Polygon()
    for ring in (row.get("geometry") or {}).get("rings") or ():
        if len(ring) > 3:
            shape = shape.symmetric_difference(Polygon(ring).buffer(0))
    return shape


def tlid(state_id: str) -> str:
    """Portland's case key (``1S2E10AC  5300``) as the lot table spells a lot."""
    sheet, _, lot = state_id.strip().rpartition(" ")
    return f"{sheet.strip():<10}-{int(lot):05d}" if sheet and lot.isdigit() else state_id.strip()


def case_no(text: str) -> str:
    """``2025-040752`` of ``2025-040752-000-00-FP``."""
    return "-".join(text.split("-")[:2])


def same_ground(a: Any, b: Any) -> bool:
    return bool(a.area and b.area) and a.intersection(b).area > 0.5 * min(a.area, b.area)


def plats(client: Any) -> list[dict[str, Any]]:
    """The plats of 2022 and since that the two counties' indexes show: number, name, day, outline."""
    out = []
    for layer in (5, 7):
        for r in pull(client, f"{SAIL}/{layer}", f"FD_DATE >= DATE '{SINCE}' OR FD_DATE IS NULL", "SURVEYID,SUBDIVISIO,FD_DATE"):
            a = r["attributes"]
            if mp.recent(a["SURVEYID"] or "", day(a["FD_DATE"])):
                out.append({"plat": a["SURVEYID"], "name": a["SUBDIVISIO"] or "", "filed": day(a["FD_DATE"]), "shape": outline(r)})
    where = f"SurveyType IN ('Partition','Subdivision') AND FileDate >= DATE '{SINCE}'"
    for r in pull(client, CLACKAMAS, where, "DocumentName,SubdivisionName,FileDate"):
        a = r["attributes"]
        out.append({"plat": a["DocumentName"], "name": a["SubdivisionName"] or "", "filed": day(a["FileDate"]), "shape": outline(r)})
    return [p for p in out if p["shape"].area]


def portland(client: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The city's division cases since 2019, and the outline of each middle housing site by case."""
    from shapely.geometry import Point

    kinds = " OR ".join(f"WORK_DESCRIPTION LIKE '{k}'" for k in ("ML%", "FP%", "LDP%", "LDS%", "RP%"))
    cases = []
    for r in pull(client, CASES, f"FOLDERTYPE IN ('FP','LU') AND ({kinds}) AND CREATEDATE >= DATE '2019-01-01'",
                  "APPLICATION,STATEIDKEY,WORK_DESCRIPTION,STATUS,CREATEDATE"):
        a, at = r["attributes"], r.get("geometry") or {}
        cases.append({"case": case_no(a["APPLICATION"]), "lot": tlid(a["STATEIDKEY"] or ""), "at": Point(at["x"], at["y"]) if at.get("x") else None,
                      "said": (a["WORK_DESCRIPTION"] or "", a["STATUS"] or "", day(a["CREATEDATE"]))})
    sites = {}
    for r in pull(client, SITES, "CASE_WORK_DESCRIPTION LIKE '%ML%' OR CASE_WORK_DESCRIPTION LIKE '%iddle%'", "CASE_YEAR,CASE_NUMBER"):
        a = r["attributes"]
        sites[f"20{str(a['CASE_YEAR'])[-2:]}-{a['CASE_NUMBER']}"] = outline(r)
    return cases, sites


def by_outline(client: Any, greens: list[dict[str, Any]], read: str) -> dict[str, mp.Parcel]:
    """Multnomah's and Clackamas' lots, by where they stand."""
    import shapely

    cases, sites = portland(client)
    found_plats = plats(client)
    tree = shapely.STRtree([p["shape"] for p in found_plats])
    out: dict[str, mp.Parcel] = {}

    def put(lot: str, status: str | None, plat: dict[str, Any] | None, case: str, note: str = "") -> None:
        have = out.get(lot)
        if status and lot and not (have and have.status == mp.ONE_HOME):
            p = plat or {"plat": "", "name": "", "filed": ""}
            name = p["plat"] + (f" {p['name'].title()}" if p["name"] and p["name"] != p["plat"] else "")
            out[lot] = mp.Parcel(lot, status, name.replace(",", ""), p["filed"], case, read, note)

    # Every lot of a middle housing plat, whatever its colour: the parent and the new lots.
    signed = "the city has signed the plat that gives each home its own lot, and the county's index does not show it recorded yet"
    part = "a plat that gives each home its own lot took part of it"
    grouped: dict[str, list[dict[str, Any]]] = {}
    for c in cases:
        grouped.setdefault(c["case"], []).append(c)
    for case, rows in grouped.items():
        if not any(c["said"][0].startswith("FP_MH") for c in rows):
            continue
        said, at = [c["said"] for c in rows], next((c["at"] for c in rows if c["at"] is not None), None)
        site = sites.get(case)
        if (ground := site if site is not None and site.area else at) is None:
            continue
        near = [found_plats[i] for i in tree.query(ground, predicate="intersects")]
        opened = min(c["said"][2] for c in rows if c["said"][0].startswith("FP_MH"))
        on = [p for p in near if (not p["filed"] or p["filed"] >= opened) and (site is None or not site.area or same_ground(p["shape"], site))]
        plat = max(on, key=lambda p: p["filed"], default=None)
        status = mp.kind(said, plat["filed"] if plat else None, bars=True)
        parents = {c["lot"] for c in rows}
        if plat and status == mp.ONE_HOME:
            box = {"rings": [[list(xy) for xy in plat["shape"].envelope.exterior.coords]], "spatialReference": {"wkid": 2913}}
            got = client.post(f"{LOTS}/query", data={
                "f": "json", "geometry": json.dumps(box), "geometryType": "esriGeometryPolygon", "inSR": 2913, "outSR": 2913,
                "spatialRel": "esriSpatialRelIntersects", "outFields": "TLID", "returnGeometry": "true"}).json()
            for r in got["features"]:
                lot, shape = r["attributes"]["TLID"].rstrip(), outline(r)
                share = shape.intersection(plat["shape"]).area / shape.area if shape.area else 0
                if (said_now := mp.on_plat(share)) and (said_now == mp.ONE_HOME or lot in parents):
                    put(lot, said_now, plat, case, "" if said_now == mp.ONE_HOME else part)
            # What the roll still shows under the old number may be the ground the plat left out.
            asked = ",".join(f"'{x}'" for x in parents)
            for r in pull(client, LOTS, f"TLID IN ({asked})", "TLID"):
                lot, shape = r["attributes"]["TLID"].rstrip(), outline(r)
                parents.discard(lot)
                if shape.area and (said_now := mp.on_plat(shape.intersection(plat["shape"]).area / shape.area)):
                    put(lot, said_now, plat, case, "" if said_now == mp.ONE_HOME else part)
        for lot in parents:
            put(lot, status, plat, case, signed if status == mp.UNCLEAR else "")

    # Every GREEN on a plat of 2022 or since that no middle housing case names.
    points = shapely.STRtree([c["at"] or shapely.Point() for c in cases])
    for g in greens:
        on = [found_plats[i] for i in tree.query(g["at"], predicate="intersects")]
        if g["tlid"] in out or not on:
            continue
        plat = max(on, key=lambda p: p["filed"])
        here = [cases[i] for i in points.query(plat["shape"].buffer(1), predicate="intersects")]
        status = mp.kind([c["said"] for c in here], plat["filed"] or None, bars=g["place"] in mp.BARS, name=plat["name"])
        put(g["tlid"], status or mp.UNCLEAR, plat, " ".join(sorted({c["case"] for c in here})))
    return out


def by_title(client: Any, greens: list[dict[str, Any]], read: str) -> dict[str, mp.Parcel]:
    """Washington's lots, by the plat each one's legal description names."""
    rows = [r["attributes"] for r in pull(client, WASHINGTON, "1=1", "TLID,LEGAL_DESCRIPTION,YEARBUILT", outlines=False)]
    roll = {str(r["TLID"]).rstrip(): (mp.title(r["LEGAL_DESCRIPTION"]), int(r["YEARBUILT"] or 0)) for r in rows if r["TLID"]}
    old = mp.old_titles(roll.values())
    places = {g["tlid"]: g["place"] for g in greens}
    out = {}
    for lot, (name, _) in roll.items():
        if not name or name in old or (lot not in places and not mp.kind((), SINCE, bars=True, name=name) == mp.ONE_HOME):
            continue
        status = mp.kind((), SINCE, bars=places.get(lot, "or/washington/_unincorporated") in mp.BARS, name=name)
        if "TRACT" not in name:
            out[lot] = mp.Parcel(lot, status or mp.UNCLEAR, name.replace(",", ""), "", "", read, "")
    return out


def green_lots(assigned: Path, normalized: Path) -> list[dict[str, Any]]:
    import pyarrow as pa
    import pyarrow.dataset as ds
    import shapely

    green = set(ds.dataset(assigned).to_table(columns=["TLID"], filter=ds.field("colour") == "green").to_pandas()["TLID"].str.rstrip())
    lots = ds.dataset(normalized)
    ids = lots.to_table(columns=["tlid"]).to_pandas()["tlid"]
    want = pa.array(sorted(set(ids[ids.str.rstrip().isin(green)])))
    rows = lots.to_table(columns=["tlid", "jurisdiction", "wkb"], filter=ds.field("tlid").isin(want)).to_pandas()
    return [{"tlid": t.rstrip(), "place": j, "at": shapely.point_on_surface(shapely.from_wkb(w))} for t, j, w in rows.itertuples(index=False)]


def write(rows: Iterable[mp.Parcel], path: Path) -> None:
    """The list with ``rows`` added or changed, the comment lines at its top kept."""
    top = [x for x in path.read_text(encoding="utf-8").splitlines() if x.startswith("#")] if path.exists() else []
    every = {p.tlid: p for p in (mp.load(path) if path.exists() else ())} | {p.tlid: p for p in rows}
    with path.open("w", encoding="utf-8", newline="") as out:
        out.write("".join(f"{x}\n" for x in top))
        said = csv.writer(out, lineterminator="\n")
        said.writerow(mp.FIELDS)
        said.writerows([getattr(every[t], f) for f in mp.FIELDS] for t in sorted(every))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("assigned", type=Path)
    ap.add_argument("normalized", type=Path)
    ap.add_argument("--write", action="store_true", help="add what is new to the list")
    ap.add_argument("--list", type=Path, default=mp.CONFIG)
    args = ap.parse_args()
    import httpx

    greens, read = green_lots(args.assigned, args.normalized), date.today().isoformat()
    with httpx.Client(timeout=120, headers={"User-Agent": "plat reader"}) as client:
        found = by_outline(client, greens, read)
        found |= by_title(client, [g for g in greens if re.match(r"\d[NS]\d{2}", g["tlid"])], read)
    have = mp.load(args.list) if args.list.exists() else ()
    ask = mp.unread({g["tlid"] for g in greens}, found, have)
    for p in ask:
        print(f"GREEN {p.tlid}  {p.status}  {p.plat}  {p.filed}  {p.case}")
    held = {p.tlid for p in have}
    new = [p for t, p in found.items() if t not in held] + [p for p in ask if p.tlid in held]
    print(f"{len(greens):,} GREEN lots asked; {len(ask):,} to look at; {len(new):,} rows the list does not hold")
    if args.write:
        write(new, args.list)


if __name__ == "__main__":
    main()
