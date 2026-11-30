"""Hold the habitat maps that say a flagged lot is outside a habitat chapter.

quadfit flags ``gladstone_hca`` and ``washington_habitat`` on a touch of any
polygon of Metro's Title 13 layer, ``NO HCA`` ones included
(Lot Analysis/quadfit/config/overlays.yaml: neither entry has a
``keep_where``). Each chapter reaches less than that, and this script holds the
map each one's reach is measured on, so the bridge can release a lot that
stands clear (:func:`flats.ingest.quadfit.gladstone_hca_released`,
:func:`flats.ingest.quadfit.washington_habitat_released`).

``gladstone``: GMC 17.25.020(A) applies the chapter to "all parcels containing
a Habitat Conservation Area (HCA)" and to "any area that is less than 100 feet
outside the boundary of an HCA", HCAs being "categorized as High, Moderate, or
Low" (flats/provenance/docs/or/clackamas/gladstone/17.25.hcad.txt#L37). Written:
Metro's HIGH, MODERATE and LOW polygons (the stand-in for the HCA Map, as in
quadfit's ``gladstone_hca_core``) clipped to 200 ft round the city, and that
ground (``role: coverage``). The city is the union of Gladstone's zoning.

``washington``: CDC 422-2 applies Sections 422-2 to 422-12 to "properties within
the regional UGB that contain Significant Habitat", whose general location the
SNR Maps identify (flats/provenance/docs/or/washington/_unincorporated/
cdc.422.significant-natural-resources.txt#L31-L33, #L52-L54). Written: the
county's adopted SNR map (Ordinances 901 and 902, 2024: Riparian and Upland
Wildlife Habitat), and as coverage the named community plan areas the SNR Maps
sit in, inside the Metro UGB, less Sherwood's, whose plan names mapped
Significant Natural Areas (422-13.2) on a map not held
(flats/provenance/docs/or/washington/_unincorporated/community-plan.sherwood.txt#L766-L768).

Both files are rounded to 0.1 ft and in EPSG:2913. Downloads only, no lot file,
so it runs anywhere::

    python -I scripts/flats_habitat_held_areas.py gladstone --out <file>
    python -I scripts/flats_habitat_held_areas.py washington --out <file>
"""

from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request
from datetime import date

T13 = (
    "https://services2.arcgis.com/McQ0OlIABe29rJJy/arcgis/rest/services/"
    "Title_13_Habitat_Conservation_Areas/FeatureServer/0"
)
GLADSTONE_ZONING = "https://maps.orcity.org/arcgis/rest/services/GLADSTONE/Gladstone_LandUseAndPlanning/MapServer/7"
WASH_SNR = "https://gispub.co.washington.or.us/server/rest/services/LUT_PDS/SNR_2024_Adopted_UGB/MapServer/27"
WASH_UGB = "https://gispub.co.washington.or.us/server/rest/services/LUT_PDS/Rural_SNR_Property_Lookup_2026/MapServer/41"
WASH_PLANS = "https://gispub.co.washington.or.us/server/rest/services/LUT_PDS/SNR_Project_Data/MapServer/47"

KEEP = ("HIGH", "MODERATE", "LOW")
GLADSTONE_CLIP_FT = 200.0
PAGE = 1000


def _get(url: str, **params) -> dict:
    q = urllib.parse.urlencode({"f": "geojson", "outSR": 2913, **params})
    req = urllib.request.Request(
        f"{url}/query?{q}", headers={"User-Agent": "flats-habitat-areas"}
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def _features(url: str, order: str | None, **params) -> list[dict]:
    """Every feature the query matches, paged by ``order`` (None: one request,
    for a server that cannot page). Refuses a short or failed read."""
    count = json.loads(
        urllib.request.urlopen(
            urllib.request.Request(
                f"{url}/query?"
                + urllib.parse.urlencode(
                    {"f": "json", "returnCountOnly": "true", **params}
                ),
                headers={"User-Agent": "flats-habitat-areas"},
            ),
            timeout=120,
        ).read()
    )["count"]
    out: list[dict] = []
    while True:
        paging = (
            {
                "orderByFields": order,
                "resultOffset": len(out),
                "resultRecordCount": PAGE,
            }
            if order
            else {}
        )
        page = _get(url, **paging, **params)
        if "error" in page:
            raise RuntimeError(f"{url}: {page['error']}")
        feats = page.get("features") or []
        out.extend(feats)
        if (
            not order
            or not feats
            or (len(feats) < PAGE and not page.get("exceededTransferLimit"))
        ):
            break
    if len(out) != count:
        raise RuntimeError(f"{url}: read {len(out)} of {count} features")
    return out


def _round(geom):
    import shapely

    return shapely.set_precision(geom, 0.1)


def _write(path: str, name: str, source: dict, feats: list[dict]) -> None:
    out = {
        "type": "FeatureCollection",
        "name": name,
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": source,
        "features": feats,
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))


def gladstone(out: str) -> dict:
    import shapely
    from shapely.geometry import mapping, shape

    zoning = _features(
        GLADSTONE_ZONING, None, where="CITY = 'Gladstone'", outFields="ZONE"
    )
    city = shapely.union_all([shape(f["geometry"]).buffer(0) for f in zoning])
    cover = _round(city.buffer(GLADSTONE_CLIP_FT))
    x0, y0, x1, y1 = cover.bounds
    t13 = _features(
        T13,
        "FID",
        where="1=1",
        outFields="HCA_VALUE",
        geometry=f"{x0},{y0},{x1},{y1}",
        geometryType="esriGeometryEnvelope",
        inSR=2913,
        spatialRel="esriSpatialRelIntersects",
    )
    feats, counts = [], {}
    for f in t13:
        value = (f.get("properties") or {}).get("HCA_VALUE")
        if value not in KEEP:
            continue
        g = _round(shape(f["geometry"]).buffer(0).intersection(cover))
        if g.is_empty:
            continue
        counts[value] = counts.get(value, 0) + 1
        feats.append(
            {
                "type": "Feature",
                "properties": {"HCA_VALUE": value, "role": "hca"},
                "geometry": mapping(g),
            }
        )
    feats.append(
        {
            "type": "Feature",
            "properties": {"role": "coverage"},
            "geometry": mapping(cover),
        }
    )
    source = {
        "layer": f"Metro Title 13 Habitat Conservation Areas ({T13}), HCA_VALUE HIGH, MODERATE, LOW",
        "retrieved": date.today().isoformat(),
        "clipped_to": f"{GLADSTONE_CLIP_FT:g} ft round Gladstone ({len(zoning)} zoning polygons, {GLADSTONE_ZONING})",
        "polygons": counts,
        "script": "scripts/flats_habitat_held_areas.py gladstone",
    }
    _write(out, "gladstone_hca_near_city", source, feats)
    return counts


def washington(out: str) -> dict:
    import shapely
    from shapely.geometry import mapping, shape

    snr = _features(
        WASH_SNR,
        "OBJECTID",
        where="1=1",
        outFields="Adopted_SNR_Habitat_Type,Post2005UGB,PlanDoc",
    )
    ugb = _features(
        WASH_UGB, "OBJECTID", where="UGB_Name = 'Metro'", outFields="UGB_Name,YEAR"
    )
    plans = _features(
        WASH_PLANS,
        "OBJECTID",
        # Sherwood's community plan alone names mapped Significant Natural
        # Areas (422-13.2), on a map not held: its ground is not answered.
        where="NAME IS NOT NULL AND NAME <> 'None' AND NAME <> 'Sherwood'",
        outFields="NAME",
    )
    region = shapely.union_all([shape(f["geometry"]).buffer(0) for f in ugb])
    planned = shapely.union_all([shape(f["geometry"]).buffer(0) for f in plans])
    cover = _round(region.intersection(planned))
    feats, counts = [], {}
    for f in snr:
        props = f.get("properties") or {}
        kind = props.get("Adopted_SNR_Habitat_Type")
        g = _round(shape(f["geometry"]).buffer(0))
        if g.is_empty:
            counts["empty at 0.1 ft"] = counts.get("empty at 0.1 ft", 0) + 1
            continue
        counts[kind] = counts.get(kind, 0) + 1
        feats.append(
            {
                "type": "Feature",
                "properties": {
                    "habitat": kind,
                    "post_2005_ugb": props.get("Post2005UGB"),
                    "role": "snr",
                },
                "geometry": mapping(g),
            }
        )
    feats.append(
        {
            "type": "Feature",
            "properties": {"role": "coverage"},
            "geometry": mapping(cover),
        }
    )
    source = {
        "layer": f"Washington County SNR_2024_Adopted_UGB ({WASH_SNR}), every polygon "
        f"(PlanDoc {sorted({(f.get('properties') or {}).get('PlanDoc') for f in snr})})",
        "retrieved": date.today().isoformat(),
        "coverage": f"named community plans ({WASH_PLANS}: {sorted(f['properties']['NAME'] for f in plans)}) "
        f"inside the Metro UGB ({WASH_UGB}, YEAR {sorted({f['properties'].get('YEAR') for f in ugb})})",
        "polygons": counts,
        "script": "scripts/flats_habitat_held_areas.py washington",
    }
    _write(out, "washington_snr_2024_adopted_ugb", source, feats)
    return counts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("which", choices=("gladstone", "washington"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print((gladstone if a.which == "gladstone" else washington)(a.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
