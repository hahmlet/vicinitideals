"""No lot page, list or report answer names a file or folder of our server, and no page or
list shows one of our code names (FOLLOWUPS 581).

On run 170 every lot page with the landslide map ended a line with "layer /root/code/...
/landslide_shallow.tif", and the lot report named our settings and data files throughout.
The rows here are run 170's own, cut to what is said in words: every county in every
colour, and one row at least for each reason, flag and file name the run's stored notes
hold, with the foundation model under one lot of each ground class. Beside them stands every source line production holds under the hazard, building,
church, vacancy and soil notes. A link to a file of our public repository, and a link to a
code page we hold, are meant and are allowed.
"""

from __future__ import annotations

import html
import json
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import ui_flats as ui
from app.models.flats import (
    FlatsFlagInstance,
    FlatsHazardLayer,
    FlatsLot,
    FlatsLotChurch,
    FlatsLotHazard,
    FlatsLotNewHomes,
    FlatsLotOccupancy,
    FlatsLotResult,
    FlatsLotSoil,
    FlatsLotVacant,
    FlatsSoilMapUnit,
)
from app.services.flats_plain import our_codes, shown, without_files
from flats import rulings
from flats.foundation.inputs import GROUND_ORDER, UNREAD
from flats.ingest import new_homes
from flats.ingest.hazards import load_registry
from scripts.flats_new_home_permits import DATA_DIR, SOURCE as PERMITS, newest_copy, read_copy
from tests.api.test_flats_lot_page_words import _visible
from tests.api.test_ui_flats_foundation import _doc, _store
from tests.api.test_ui_flats_lots import DESIGNS, _box, _login, _seed

ROOT = Path(__file__).resolve().parents[2]
ROWS = json.loads((ROOT / "tests/fixtures/flats_lot_rows_run170.json").read_text("utf-8"))

_DOGAMI = "Oregon Department of Geology and Mineral Industries (DOGAMI), "
_SLIDO = _DOGAMI + "Statewide Landslide Information Database for Oregon, Release 4.5 (SLIDO-4.5) (SLIDO-4.5, 2024-04-12)"
_RASTER = "; layer /root/code/vicinitideals/data/flats/hazards/extract_2026-11-18/layers/"
_HELD = "as held (the acquire snapshot's fetch date))"
#: flats.hazard_layers.source as production holds it, every layer, read 2026-12-28.
HAZARD_SOURCES = {
    "landslide_shallow": f"{_SLIDO}{_RASTER}landslide_shallow.tif",
    "landslide_overview": _DOGAMI + "Landslide susceptibility overview map of Oregon (Burns, Mickelson and Madin) "
    f"(Open-File Report O-16-02, 2016), read from SLIDO-4.5{_RASTER}landslide_overview.tif",
    "landslide_deep": f"{_SLIDO}; layer Detailed_Deep_Landslide_Susceptibility",
    "landslide_historic": f"{_SLIDO}; layer Historic_Landslide_Points",
    "landslide_scarps": f"{_SLIDO}; layer Scarps",
    "landslide_inventory": _SLIDO,
    "liquefaction": _DOGAMI + "Coseismic landslide susceptibility, liquefaction susceptibility, and soil amplification "
    "class maps, Clackamas, Columbia, Multnomah, and Washington Counties, Oregon (Appleby, Burns, Hairston-Porter and "
    "Bauer) (Open-File Report O-19-09, 2019); layer Liquefaction_Classes",
    "flood_fema": "Federal Emergency Management Agency (FEMA), National Flood Hazard Layer, Flood Hazard Zones "
    f"(NFHL MapServer layer 28, {_HELD}, as fetched 2026-12-07 (acquire snapshot 2026-12-06)",
    "flood_title3": "Metro, Title 3 water quality and flood management areas (Title_3_Land FeatureServer layer 0, "
    f"{_HELD}, as fetched 2026-10-01 (acquire snapshot 2026-11-10)",
    "flood_west_linn": "City of West Linn, Flood management area (FloodManagement MapServer layer 1, "
    f"{_HELD}, as fetched 2026-10-01 (acquire snapshot 2026-11-10)",
    "flood_pdx_1996": "City of Portland, Composite February 1996 Flood Inundation Area (PCC 24.50.040 E) "
    f"(Portland Maps Public/Hazard MapServer layer 30, {_HELD}, as fetched 2026-12-02 (acquire snapshot 2026-12-06)",
}
_SOIL = (
    "USDA Natural Resources Conservation Service (NRCS) soil survey, SSURGO, state download of 2026-10-01: "
    "OR051 Multnomah County Area, Oregon (09/08/2026 19:50:15)"
)

#: Written apart from app/services/flats_plain.py: what may not be read off any answer.
BANNED = re.compile(
    r"(?<![\w/.:-])/(?:root|app|home|srv|tmp|opt|mnt|var|data|usr|etc)/[^\s\"'<>]*"
    r"|(?<!\w)[A-Za-z]:\\[^\s\"'<>]*"
    r"|\bvicinitideals/(?:data|flats|app)\b[^\s\"'<>]*"
    r"|[\w./-]*[\w-]\.(?:tiff?|parquet|csv|py|ya?ml|geojsonl?|jsonl?|gpkg|gdb|shp|pkl)\b"
)
#: Meant: a published map's own download, off its publisher's site; and a page's script reading an answer.
MEANT = re.compile(r"https://(?![\d.]+[:/])[^\s\"'<>]+|\b\w+\.json\(")
#: Meant: a file of our public repository, opened by its link.
OUR_REPO = re.compile(r"https://github\.com/hahmlet/vicinitideals/blob/main/[^\s\"'<>]+")


@lru_cache(maxsize=1)
def _zones() -> frozenset[str]:
    """Every zone name: the ones the rules read and the ones the rows carry."""
    known = {z.upper() for layer in ui._layers().values() for z in layer.zones}
    # Multnomah County's MR-4 is named in a flag's words; no rule of ours holds it.
    return frozenset({"MR-4"} | known | {str(r[k]).upper() for r in ROWS for k in ("zone", "zone_raw")})


#: The foundation model's ground classes, and what stands where one is not read.
GROUNDS = (*GROUND_ORDER, UNREAD)
#: Capitals joined by hyphens or underscores: how our classes, flags and reasons are named.
#: Each opens on a word, so a permit number ("B70-1096") is not one. A ground class
#: of one word is looked for by name.
CODE = re.compile(
    r"(?<![\w/.-])(?:[A-Z]{2,}[A-Z0-9]*(?:[-_][A-Z0-9]+)+|" + "|".join(GROUNDS) + r")(?![\w-]|\.\d)"
)


@lru_cache(maxsize=1)
def _permits() -> dict[tuple[str, str, str], new_homes.Permit]:
    """One city permit of every stage and kind of building the stored copy holds."""
    return {(p.city, p.stage, p.kind): p for p in read_copy(newest_copy(DATA_DIR))}


def _codes(text: str) -> set[str]:
    """Our code names in ``text``. A zone is not one, nor a run of zones ("RM1-RM3"),
    nor the number a city gave a permit (Oregon City's "BRESI-26-00109")."""
    ours, zones = our_codes() | set(GROUNDS), _zones()
    text = re.sub("|".join(re.escape(p.permit) for p in _permits().values()), " ", text)
    return {c for c in CODE.findall(text) if c in ours or not (c in zones or set(c.split("-")) <= zones)}


def _named(text: str) -> list[str]:
    return sorted(set(BANNED.findall(MEANT.sub(" ", html.unescape(text)))))


def _strings(value: Any, path: str = "") -> list[tuple[str, str]]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in _strings(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v, f"{path}[]")]
    return [(path, value)] if isinstance(value, str) else []


async def _stored_rows(session: AsyncSession) -> None:
    """Run 170's rows, each on a lot of its own, with every map and note under it."""
    run = await _seed(session)
    snapshot = run.snapshot_id
    session.add_all(FlatsHazardLayer(snapshot_id=snapshot, layer=k, source=v) for k, v in HAZARD_SOURCES.items())
    session.add(FlatsSoilMapUnit(mukey="1", areasymbol="OR051", source=_SOIL))
    hazards = {s.key: s.hazard for s in load_registry().measured()}
    built = new_homes.summarise(_permits().values())
    lots = []
    for i, row in enumerate(ROWS):
        lot = FlatsLot(
            tlid=row["tlid"], county=row["county"], jurisdiction=row["jurisdiction"], zone=row["zone"],
            zone_raw=row["zone_raw"], site_address=f"{i} TEST ST", area_sqft=row["area_sqft"] or None,
            geom=_box(7_500_000 + 1_000 * i, 600_000, 80, 100), centroid="SRID=4326;POINT(-122.6 45.5)",
            condo_verdict="land", facts=row["facts"], first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=snapshot,
        )
        session.add(lot)
        lots.append(lot)
    await session.flush()
    for lot, row in zip(lots, ROWS, strict=True):
        session.add(FlatsLotResult(
            lot_id=lot.id, design_key=DESIGNS[0], run_id=run.id, tier=row["tier"], slack_ft=row["slack_ft"] or None,
            binding=row["checks"].get("failing") or [], checks=row["checks"],
        ))
        session.add_all(
            FlatsLotHazard(
                lot_id=lot.id, snapshot_id=snapshot, hazard=hazards[k], layer=k, state="class",
                class_code="High", class_label="High", area_sqft=100, share=0.5,
            )
            for k in HAZARD_SOURCES
        )
        session.add_all([
            FlatsLotOccupancy(lot_id=lot.id, snapshot_id=snapshot, label="vacant",
                              source="Metro RLIS Building Footprint Database, fetched 2026-11-08"),
            FlatsLotVacant(lot_id=lot.id, snapshot_id=snapshot, status="vacant", reason="no_building",
                           source="Metro tax lots of November 2026, land sales to August 2026, city permits, "
                           "OpenStreetMap, 2025 aerial photos"),
            FlatsLotChurch(lot_id=lot.id, snapshot_id=snapshot, how="outline", source="osm:relation/1"),
            FlatsLotNewHomes(
                lot_id=lot.id, snapshot_id=snapshot, stage=built.stage, kind=built.kind, homes=built.homes,
                stage_on=date.fromisoformat(built.on), parts=built.parts, source=PERMITS, as_of=date(2026, 12, 30),
            ),
            FlatsLotSoil(lot_id=lot.id, snapshot_id=snapshot, mukey="1", area_sqft=100, share=1),
        ])
    # The foundation model under one lot of each ground class it knows.
    for row, ground in zip(ROWS, GROUNDS, strict=False):
        doc = _doc(row["tlid"], ground_class=ground)
        doc["lot"]["county"] = row["county"]
        await _store(session, doc)
    # Every flag of the register, open on one lot: its history says each in words.
    session.add_all(
        FlatsFlagInstance(
            county=lots[0].county, tlid=lots[0].tlid, design_key=DESIGNS[0], code=code, key=lots[0].jurisdiction,
            raised_by="x", status="open", opened_run_id=run.id, opened_at=run.finished_at, last_seen_run_id=run.id,
        )
        for code in sorted(our_codes())
    )
    await session.commit()


@pytest.mark.unit
def test_the_rows_are_a_spread():
    assert {(r["county"], r["checks"]["colour"]) for r in ROWS} == {
        (county, colour) for county in ("multnomah", "clackamas", "washington") for colour in ("green", "yellow", "red")
    }
    assert set(HAZARD_SOURCES) == {s.key for s in load_registry().measured()}
    # As stored they do name our files: a sweep of clean rows would prove nothing.
    assert _codes("ground class HAZ-SLIDE, FACT_UNOBSERVED (SOFT)") == {"HAZ-SLIDE", "FACT_UNOBSERVED", "SOFT"}
    assert not _codes("zone MUC-2, the RM1-RM3 zones, CDC 431-6.1, OAR 660-012-0440, TRN-10.40, SLIDO-4.5, O-19-09, permit B70-1096")
    assert _named(json.dumps(ROWS)) and len(_named(" ".join(HAZARD_SOURCES.values()))) == 2


@pytest.mark.asyncio
async def test_no_page_list_or_report_names_a_file_of_ours(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    # Each report reads the whole register again; one reading does for 185 of them.
    monkeypatch.setattr(rulings, "load", lru_cache(rulings.load))
    await _login(client, session)
    await _stored_rows(session)
    faults: dict[str, str] = {}
    layers: set[str] = set()
    for row in ROWS:
        where = f"{row['county']}/{quote(row['tlid'])}"
        page = await client.get(f"/flats/lots/{where}")
        assert page.status_code == 200, where
        for name in _named(page.text):
            faults.setdefault(f"page: {name}", where)
        for code in _codes(_visible(page.text)):
            faults.setdefault(f"page code: {code}", where)
        layers |= set(re.findall(r'data-layer="(\w+)" data-status="(?!not_loaded)', page.text))
        answer = await client.get(f"/api/flats/lot/{where}")
        assert answer.status_code == 200, where
        for path, text in _strings(answer.json()):
            for name in _named(text):
                faults.setdefault(f"report{path}: {name}", where)
    for query in ("", "?colour=green", "?colour=yellow", "?colour=red", "?q=TEST"):
        listed = await client.get(f"/flats/lots{query}")
        assert listed.status_code == 200, query
        for name in [*_named(listed.text), *_codes(_visible(listed.text))]:
            faults.setdefault(f"list: {name}", query)
    for path in ("/api/flats/lookup?q=TEST", "/api/flats/rulings"):
        for at, text in _strings((await client.get(path)).json()):
            for name in _named(text):
                faults.setdefault(f"{path}{at}: {name}", text[:120])
    assert faults == {}, f"{len(faults)} names, first: {list(faults.items())[:12]}"
    assert layers == set(HAZARD_SOURCES)


@pytest.mark.unit
@pytest.mark.parametrize("layer, says", [
    ("landslide_shallow", _SLIDO),
    ("landslide_overview", HAZARD_SOURCES["landslide_overview"].partition("; layer")[0]),
    ("landslide_deep", _SLIDO),
    ("flood_fema", "Federal Emergency Management Agency (FEMA), National Flood Hazard Layer, Flood Hazard Zones, "
                   "as fetched 2026-12-07"),
    ("flood_pdx_1996", "City of Portland, Composite February 1996 Flood Inundation Area (PCC 24.50.040 E), "
                       "as fetched 2026-12-02"),
])
def test_a_map_is_named_by_its_name_and_date(layer, says):
    assert shown(HAZARD_SOURCES[layer]) == says


@pytest.mark.unit
def test_a_ground_class_is_said_in_words():
    assert shown("ground class HAZ-SLIDE: needs its own look") == "the landslide maps flag this ground: needs its own look"
    for ground in GROUNDS:
        for text in (f"ground class {ground}: needs its own look", f"soft or swelling ground ({ground}): screw piles"):
            if ground in ("HAZ-SLIDE", "HAZ-LIQ", "FLOOD") if "own look" in text else ground in ("SOFT", "SWELL"):
                assert not _codes(shown(text)), text


@pytest.mark.unit
@pytest.mark.parametrize("before, after", [
    (HAZARD_SOURCES["landslide_shallow"], _SLIDO),
    (HAZARD_SOURCES["landslide_deep"], HAZARD_SOURCES["landslide_deep"]),
    ("Steph 2026-12-14, rulings.yaml 2026-12-14-steps-inch-not-a-failure",
     "Steph 2026-12-14, ruling 2026-12-14-steps-inch-not-a-failure"),
    ("Steph 2026-10-04 slope ruling (flats/config/slope.yaml)", "Steph 2026-10-04 slope ruling"),
    ("held in Lot Analysis/quadfit/s4_edges.py and config/rules.yaml.", "held in our code and our settings."),
    ("flats/config/foundation.yaml", "https://github.com/hahmlet/vicinitideals/blob/main/flats/config/foundation.yaml"),
    ("or/multnomah/portland/33.110/33.110.230.txt#L33-L34", "or/multnomah/portland/33.110/33.110.230.txt#L33-L34"),
    ("/flats/book/or/multnomah/portland/33.110.txt", "/flats/book/or/multnomah/portland/33.110.txt"),
    ("https://example.org/data/map.json is the city's", "https://example.org/data/map.json is the city's"),
])
def test_what_the_report_says_for_each_kind_of_name(before, after):
    assert without_files(before) == after and without_files(after) == after


@pytest.mark.unit
def test_a_link_the_report_gives_is_a_file_of_the_repository():
    paths = {p for e in rulings.browse(None, None, None, None) for p in e.encoded_in}
    assert paths
    for path in paths:
        link = without_files(path)
        assert not _named(link), path
        assert (link == path if path.endswith((".txt", ".md", ".pdf", ".html")) else OUR_REPO.fullmatch(link)), path
        assert (ROOT / path).exists(), path
