"""Through lots whose front the code does not name, in places that send the
driveway to the lowest-class street (lane through-drive-8, 2026-11-30).

Lane through-drive-5 read the drawn driveway off a through lot only where the
code makes both ends a front (``both``, ``both_unless_no_access``). An unread
through-lot rule keeps the worse of its readings (``THROUGH_WORST``), and none
of them names the street the drive takes either, so the same check reads it:
Canby (CMC 16.10.070(B)(9)(c)), Estacada (EMC 16.116.010(D)(3)), Sandy (SDC
17.100.220(D), 17.98.80(B)), Washington County (CDC 430-84.3 B(4)(c)),
Beaverton (BDC 60.05.60.2 S13.b.1), Cornelius (CMC 18.20.060(B)(1)), Hillsboro
(CDC 12.50.715 C.2.c.i), Sherwood (SZCDC 16.14.030 A.5.a) and Fairview's
districts other than TCC (FMC 19.162.020). A drive off the busier end, or an
end no map ranks, holds the lot YELLOW (THROUGH_ACCESS_BACK_STREET).

The ends are ranked by each place's own map where it has one (Beaverton,
Washington County, Fairview), Estacada's traced TSP, and otherwise the
county's: Clackamas County's road inventory for Canby and Sandy, Washington
County's TSP map for Hillsboro and Sherwood. Cornelius reads none (the
county map is there for the spacing check's busy roads alone,
2026-11-10-cornelius-county-street-map), so its through lots are held.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from shapely.geometry import LineString, mapping, shape

from flats.encode.load import load_trusted
from flats.geom.corner import (
    BOTH_ENDS,
    DRIVE_READ,
    drawn_drive_end,
    quieter_end_lines,
    through_drive_held,
    through_ends,
)
from flats.geom.street_class import CLASS_MAPS, STREET_CLASS, build, load_class_maps, through_ranks
from flats.provenance.store import ProvenanceStore
from flats.score import relief, slack
from flats.score.screen import THROUGH_ACCESS_BACK_STREET
from flats.tests.test_through_both_access import WIDE, drawing_at, screened
from flats.tests.test_through_shortest import RECTANGLE, lot

pytestmark = pytest.mark.unit


# --- the rule ------------------------------------------------------------------------


def test_an_unread_through_rule_reads_the_drawn_drive_as_both_fronts_do() -> None:
    assert DRIVE_READ == BOTH_ENDS | {None}
    edges = lot(RECTANGLE, [3, None, 1, None])
    busy, quiet = drawing_at(edges, 0), drawing_at(edges, 2)
    assert through_drive_held(edges, None, True, busy)
    assert not through_drive_held(edges, None, True, quiet)
    assert through_drive_held(edges, None, True, None)
    # One class at both ends holds nothing; an end unranked holds the lot.
    assert not through_drive_held(lot(RECTANGLE, [2, None, 2, None]), None, True, busy)
    assert through_drive_held(lot(RECTANGLE, [None, None, 1, None]), None, True, quiet)
    # Only where the code sends the driveway to the lowest-class street.
    assert not through_drive_held(edges, None, False, busy)
    e = edges.edges[2]
    assert quieter_end_lines(edges, None, True) == ((e.x1, e.y1, e.x2, e.y2),)


# --- the codes -----------------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


#: layer -> (a zone, the driveway rule's quote, words in it).
PLACES = {
    "or/clackamas/canby": ("R-1.5", "or/clackamas/canby/cmc.16.10.070.txt#L219",
                           "Double frontage lots and corner lots may be limited to access from a single street, "
                           "usually the lower classification street"),
    "or/clackamas/estacada": ("R-2", "or/clackamas/estacada/16.116/16.116.010.txt#L21",
                              "shall connect with the road of the lesser classification"),
    "or/clackamas/sandy": ("R-2", "or/clackamas/sandy/17.100/17.100.220.txt#L18",
                           "Lots shall not take access from major arterials, minor arterials, or collector "
                           "streets if access to a local street exists"),
    "or/washington/_unincorporated": ("R-9", "or/washington/_unincorporated/cdc.430-84.middle-housing.txt#L229-L230",
                                      "lots or parcels with more than one street frontage must comply"),
    "or/washington/beaverton": ("RMA", "or/washington/beaverton/60.05/60.05.60.txt#L414-L415",
                                "lots shall access the street with the lowest functional classification"),
    "or/washington/cornelius": ("R-7", "or/washington/cornelius/18.20/18.20.060.txt#L28-L29",
                                "Direct lot access to arterials or collector streets shall not be permitted"),
    "or/washington/hillsboro": ("MR-1", "or/washington/hillsboro/12.50/12.50.715.txt#L17",
                                "must access the street with the lowest functional classification"),
    "or/washington/sherwood": ("MDRH", "or/washington/sherwood/ord.2022-004.16.14.030.txt#L14",
                               "must access the street with the lowest classification"),
    "or/multnomah/fairview": ("R-6", "or/multnomah/fairview/19.162/19.162.020.txt#L89",
                              "access shall be provided first from the street with the lowest classification"),
}

#: The through-lot front each place's code names; None where it names none.
THROUGH_FRONT: dict[str, str | None] = {
    **{layer: None for layer in PLACES},
    # BDC Chapter 90 (bdc.90.definitions.txt#L1424, #L2618-L2619) and CDC
    # 12.01.500 (12.01/12.01.500.txt#L349-L350, #L356): each street a front.
    "or/washington/beaverton": "both",
    "or/washington/hillsboro": "both",
}


@pytest.mark.parametrize("layer_id", sorted(PLACES))
def test_each_place_sends_the_drive_to_the_lowest_class(corpus, layer_id) -> None:
    zone, quote, words = PLACES[layer_id]
    got = corpus.resolve(layer_id, zone, ())
    assert got.get("corner_access_street") == "lowest_class"
    assert got.get("front_lot_line_through") == THROUGH_FRONT[layer_id]
    assert got.get("front_lot_line_through") in DRIVE_READ
    assert words in " ".join(ProvenanceStore().quote(quote).split())


# --- the maps ------------------------------------------------------------------------


THROUGH_MAPS = {
    "street_through_clackamas_cities": ("street_class_clackamas", ("or/clackamas/canby", "or/clackamas/sandy")),
    "street_through_washington": ("street_class_washington", ("or/washington/hillsboro", "or/washington/sherwood")),
}


@pytest.mark.parametrize("key", sorted(THROUGH_MAPS))
def test_a_county_map_ranks_a_through_lots_ends_in_the_cities_named(key) -> None:
    dataset, places = THROUGH_MAPS[key]
    spec = CLASS_MAPS[key]
    assert spec.through_access and not spec.access and spec.dataset == dataset
    assert spec.serves == places and spec.unlisted == 0
    main, elm = LineString([(-200, 0), (400, 0)]), LineString([(-200, 240), (400, 240)])
    low, high = sorted(spec.rank, key=spec.rank.get)[0], sorted(spec.rank, key=spec.rank.get)[2]
    county = build(
        places, [main, elm], ["", ""], ["SE MAIN ST", "SE ELM ST"], [main, elm],
        ["SE MAIN ST", "SE ELM ST"], [1500, 1450], [spec.rank[low], spec.rank[high]],
        access=False, through_access=True,
    )
    through = [
        [100.0, 20.0, 200.0, 20.0, "F"], [200.0, 20.0, 200.0, 220.0, "S"],
        [200.0, 220.0, 100.0, 220.0, "F"], [100.0, 220.0, 100.0, 20.0, "S"],
    ]
    for place in places:
        assert through_ranks(through, place, [county]) == [spec.rank[low], None, spec.rank[high], None]
    # Not Cornelius (its ruling keeps the county map to the spacing check),
    # and not the county's own land, which reads its access map.
    for place in ("or/washington/cornelius", "or/washington/_unincorporated", "or/clackamas/_unincorporated"):
        assert through_ranks(through, place, [county]) == [None] * 4


def test_no_map_ranks_a_cornelius_through_lot() -> None:
    cornelius = "or/washington/cornelius"
    for key, spec in CLASS_MAPS.items():
        assert not any(cornelius == s or cornelius.startswith(f"{s}/") for s in spec.serves), key


def _write(tmp: Path, name: str, features: list[dict]) -> None:
    (tmp / f"{name}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")


def test_the_loader_reads_a_registry_map_for_the_places_the_spec_names(tmp_path) -> None:
    oak = LineString([(0, 0), (600, 0)])
    _write(tmp_path, "street_class_washington", [
        {"type": "Feature", "geometry": mapping(oak), "properties": {"FClass2": "4"}},
    ])
    _write(tmp_path, "rlis_streets", [
        {"type": "Feature", "geometry": mapping(oak), "properties": {"STREETNAME": "OAK", "TYPE": 1400}},
    ])
    keys = ("street_class_washington", "street_through_washington")
    maps = {m.key: m for m in load_class_maps(tmp_path, specs={k: CLASS_MAPS[k] for k in keys})}
    county, through = maps["street_class_washington"], maps["street_through_washington"]
    assert county.covers("or/washington/_unincorporated") and not county.covers("or/washington/hillsboro")
    assert through.covers("or/washington/hillsboro") and through.covers("or/washington/sherwood")
    assert not through.covers("or/washington/_unincorporated") and not through.covers("or/washington/cornelius")
    assert through.through_access and not through.access


def test_estacadas_traced_tsp_ranks_the_minor_collector_below_the_major(tmp_path) -> None:
    from flats.rules.loader import AREAS_ROOT

    key = "street_through_estacada"
    spec = CLASS_MAPS[key]
    assert spec.through_access and not spec.access and spec.serves == ("or/clackamas/estacada",)
    feats = json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))["features"]
    # The traced lines are Metro's own centrelines (test_estacada_tsp.py).
    _write(tmp_path, "rlis_streets", [
        {"type": "Feature", "geometry": f["geometry"], "properties": {**f["properties"], "TYPE": 1500}}
        for f in feats
    ])
    (cmap,) = load_class_maps(tmp_path, specs={key: spec})

    def beside(cls: str) -> list[object]:
        g = next(shape(f["geometry"]) for f in feats
                 if f["properties"]["tsp_class"] == cls and shape(f["geometry"]).length > 300)
        side = g.parallel_offset(25.0, "left")
        a, b = side.interpolate(0.4, normalized=True), side.interpolate(0.6, normalized=True)
        return [a.x, a.y, b.x, b.y, STREET_CLASS]

    got = through_ranks(
        [beside("Minor Collector"), beside("Major Collector"), beside("Undrawn")], "or/clackamas/estacada", [cmap]
    )
    assert got[0] == 1 and got[1] == 2
    assert got[0] < got[1]
    assert got[2] is None


# --- the screen ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "jurisdiction, zone, ring",
    [
        ("canby", "R-1.5", RECTANGLE),
        ("sandy", "R-2", RECTANGLE),
        ("cornelius", "A-2", RECTANGLE),
        ("beaverton", "RMA", WIDE),
        ("fairview", "R-6", WIDE),
    ],
)
def test_the_screen_reads_the_drive_where_the_front_is_unread(corpus, policies, jurisdiction, zone, ring) -> None:
    for ranks in ([3, None, 1, None], [1, None, 3, None]):
        here, s = screened(corpus, policies, jurisdiction, zone, ranks, through=True, ring=ring)
        assert s.signed.colour.value != "red", (jurisdiction, ranks)
        ends = through_ends(here.edges)
        assert ends is not None
        at = drawn_drive_end(here.edges, ends, s.drawing)
        quiet = at is not None and min(ranks[i] for i in ends[at]) == 1
        assert (THROUGH_ACCESS_BACK_STREET in s.signed.reasons) is (not quiet), (jurisdiction, ranks, at)
    _, same = screened(corpus, policies, jurisdiction, zone, [1, None, 1, None], through=True, ring=ring)
    assert THROUGH_ACCESS_BACK_STREET not in same.signed.reasons
    # No map ranks the ends (Cornelius's every through lot): held, never GREEN.
    _, unread = screened(corpus, policies, jurisdiction, zone, [None] * 4, through=True, ring=ring)
    assert unread.signed.colour.value != "green"
    if unread.signed.colour.value != "red":
        assert THROUGH_ACCESS_BACK_STREET in unread.signed.reasons
