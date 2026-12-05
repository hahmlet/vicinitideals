"""Through lots whose code leaves both ends a front, and sends the driveway
to the lowest-class street (lane through-drive-5, 2026-11-30).

Oregon City (17.54.030(A), 17.zoning.txt#L15609-L15611), West Linn (CDC 2,
Lot line, rear, 02/02.030.txt#L880,L891), Wilsonville (4.169(.01),
4/4.169.txt#L2) and Portland (33.910, 33.910/33.910.030.txt#L543-L546) give a
through lot two front lot lines; Clackamas ZDO 202 does unless one end
precludes access (zdo.202.definitions.txt#L291,L309). Each also sends a lot
with more than one frontage to the lowest-class street: OCMC 16.12.035.H
(16.12/16.12.035.txt#L34-L35), CDC 48.025(B)(5) (48/48.025.txt#L33-L35),
PWS 201.2.23(f) (pws.201.2.23.txt#L22-L23), ZDO 845.02(C)(3)
(845/845.02.txt#L34), TRN-10.40 D.6 (trn-10.40.txt#L78). Until 2026-11-30 no
through lot there was checked for which street its driveway used. The
screen now reads it off the drawn plan: a drive off the busier end, or an
end no map classes, holds the lot YELLOW (THROUGH_ACCESS_BACK_STREET); ends
of one class hold nothing.
"""

from __future__ import annotations

import json

import pytest
import shapely
from shapely.geometry import LineString

from flats.encode.load import load_trusted
from flats.geom.corner import (
    BOTH_ENDS,
    drawn_drive_end,
    quieter_end_lines,
    through_drive_held,
    through_ends,
)
from flats.geom.street_class import CLASS_MAPS, build, through_ranks
from flats.ingest.quadfit import lot_from_row, screen_lot, with_local_street
from flats.provenance.store import ProvenanceStore
from flats.score import relief, slack
from flats.score.screen import THROUGH_ACCESS_BACK_STREET
from flats.tests.test_quadfit_bridge import X0, Y0, pod, row
from flats.tests.test_through_shortest import RECTANGLE, lot

pytestmark = pytest.mark.unit

BOTH = "both"
CLACKAMAS = "or/clackamas/_unincorporated"


def drawing_at(edges, end_edge: int, *, fits: bool = True, court: bool = True) -> dict:
    """A drawing whose building stands against street line ``end_edge`` and
    whose court stands behind it, toward the other end."""
    e = edges.edges[end_edge]
    other = edges.edges[2 - end_edge]
    mx, my = (e.x1 + e.x2) / 2, (e.y1 + e.y2) / 2
    ox, oy = (other.x1 + other.x2) / 2, (other.y1 + other.y2) / 2

    def square(t: float, half: float = 10.0) -> list[list[float]]:
        cx, cy = mx + (ox - mx) * t, my + (oy - my) * t
        return [[cx - half, cy - half], [cx + half, cy - half], [cx + half, cy + half], [cx - half, cy + half], [cx - half, cy - half]]

    return {"fits": fits, "building": square(0.2), "lane": None, "court": square(0.45) if court else None}


# --- which end the drawing takes ---------------------------------------------------


def test_the_drawn_drive_takes_the_end_the_building_stands_at() -> None:
    edges = lot(RECTANGLE, [3, None, 1, None])
    ends = through_ends(edges)
    assert ends is not None
    for at in (0, 2):
        got = drawn_drive_end(edges, ends, drawing_at(edges, at))
        assert got is not None and at in ends[got]
    # Nothing drawn, a plan that did not fit, or no court: the drawing says nothing.
    assert drawn_drive_end(edges, ends, None) is None
    assert drawn_drive_end(edges, ends, drawing_at(edges, 0, fits=False)) is None
    assert drawn_drive_end(edges, ends, drawing_at(edges, 0, court=False)) is None
    # A plan turned to face a side lot line, its court beside the building
    # along the street's direction, says nothing either.
    turned = drawing_at(edges, 0)
    e = edges.edges[0]
    ux, uy = (e.x2 - e.x1) / e.length_ft, (e.y2 - e.y1) / e.length_ft
    turned["court"] = [[x + 25 * ux - 3 * uy, y + 25 * uy + 3 * ux] for x, y in turned["building"]]
    assert drawn_drive_end(edges, ends, turned) is None


def test_a_drive_off_the_busier_end_is_held_and_off_the_quieter_end_is_not() -> None:
    for ranks in ([3, None, 1, None], [1, None, 3, None]):
        edges = lot(RECTANGLE, ranks)
        for at in (0, 2):
            held = through_drive_held(edges, BOTH, True, drawing_at(edges, at))
            assert held is (ranks[at] == 3), (ranks, at)
        # A drawing that does not say which end is held.
        assert through_drive_held(edges, BOTH, True, None)
        assert through_drive_held(edges, "both_unless_no_access", True, drawing_at(edges, 0)) is (
            ranks[0] == 3
        )


def test_equal_classes_hold_nothing_and_an_unclassed_end_holds_every_plan() -> None:
    same = lot(RECTANGLE, [2, None, 2, None])
    for drawing in (None, drawing_at(same, 0), drawing_at(same, 2)):
        assert not through_drive_held(same, BOTH, True, drawing)
    for ranks in ([None, None, 1, None], [1, None, None, None], [None] * 4):
        edges = lot(RECTANGLE, ranks)
        for at in (0, 2):
            assert through_drive_held(edges, BOTH, True, drawing_at(edges, at)), ranks


def test_only_both_fronts_codes_with_the_lowest_class_rule_are_read() -> None:
    edges = lot(RECTANGLE, [3, None, 1, None])
    busy = drawing_at(edges, 0)
    assert BOTH_ENDS == {"both", "both_unless_no_access"}
    assert not through_drive_held(edges, BOTH, False, busy)
    # `owner` and `shortest` are through_back_access's; `manager` is left
    # out. The unread rule is read since lane through-drive-8
    # (test_through_drive_unread.py).
    for rule in ("owner", "shortest", "manager"):
        assert not through_drive_held(edges, rule, True, busy), rule
    corner = lot([(0, 0, "F"), (100, 0, "F"), (100, 100, "S"), (0, 100, "S")], [3, 1, None, None])
    assert not through_drive_held(corner, BOTH, True, None)


def test_the_quieter_end_is_named_only_where_both_classes_are_read_and_differ() -> None:
    edges = lot(RECTANGLE, [3, None, 1, None])
    e = edges.edges[2]
    assert quieter_end_lines(edges, BOTH, True) == ((e.x1, e.y1, e.x2, e.y2),)
    for ranks in ([2, None, 2, None], [None, None, 1, None]):
        assert quieter_end_lines(lot(RECTANGLE, ranks), BOTH, True) == (), ranks
    assert quieter_end_lines(edges, BOTH, False) == ()
    assert quieter_end_lines(edges, "owner", True) == ()


# --- the codes -----------------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


PLACES = {
    "or/clackamas/oregon-city": ("both", "or/clackamas/oregon-city/16.12/16.12.035.txt#L34-L35",
                                 "access shall be provided from and limited to the road with the lowest classification"),
    "or/clackamas/west-linn": ("both", "or/clackamas/west-linn/48/48.025.txt#L33-L35",
                               "access shall be provided first from the street with the lowest classification"),
    "or/clackamas/wilsonville": ("both", "or/clackamas/wilsonville/pws.201.2.23.txt#L22-L23",
                                 "shall be placed first on a lower classification street"),
    "or/multnomah/portland": ("both", "or/multnomah/portland/trn-10.40.txt#L78",
                              "driveway access is allowed only from the street with the lowest traffic classification"),
    CLACKAMAS: ("both_unless_no_access", "or/clackamas/_unincorporated/845/845.02.txt#L34-L35",
                "shall access only the street with the lowest functional classification"),
}


@pytest.mark.parametrize("layer_id", sorted(PLACES))
def test_each_place_reads_both_fronts_and_the_lowest_class(corpus, layer_id) -> None:
    rule, quote, words = PLACES[layer_id]
    layer = corpus.layers[layer_id]
    assert layer.defaults["front_lot_line_through"].value == rule
    assert layer.defaults["corner_access_street"].value == "lowest_class"
    text = " ".join(ProvenanceStore().quote(quote).split())
    assert words in text


@pytest.mark.parametrize(
    "layer_id, zone, quote, opening",
    [
        ("or/clackamas/oregon-city", "R-5", "or/clackamas/oregon-city/17.zoning.txt#L5350-L5352",
         "2. Development that includes a corner lot"),
        ("or/clackamas/wilsonville", "R", "or/clackamas/wilsonville/4/4.113.txt#L418",
         "ii. A townhouse project that includes a corner lot"),
    ],
)
def test_only_a_corner_townhouse_plat_goes_to_the_side_street(corpus, layer_id, zone, quote, opening) -> None:
    # The side-street variant governs a development "that includes a corner
    # lot"; a through lot is no corner lot, so on four unit lots it still
    # takes the lowest-class street.
    def access(conditions):
        return corpus.resolve(layer_id, zone, conditions).get("corner_access_street")

    assert access(()) == "lowest_class"
    assert access(("unit_lots",)) == "lowest_class"
    assert access(("unit_lots", "corner_lot")) == "side"
    assert " ".join(ProvenanceStore().quote(quote).split()).startswith(opening)


# --- the county's map, for a through lot's ends alone -----------------------------


def test_the_county_map_ranks_a_through_lots_ends_and_nothing_else(monkeypatch, tmp_path) -> None:
    import flats.ingest.quadfit as bridge

    spec = CLASS_MAPS["street_row_clackamas"]
    assert spec.through_access and not spec.access and spec.dataset == "street_class_clackamas"
    main, elm = LineString([(-200, 0), (400, 0)]), LineString([(-200, 240), (400, 240)])
    county = build(
        [CLACKAMAS], [main, elm], ["", ""], ["SE MAIN ST", "SE ELM ST"], [main, elm],
        ["SE MAIN ST", "SE ELM ST"], [1500, 1450], [0, 2], access=False, through_access=True,
    )
    through = [
        [100.0, 20.0, 200.0, 20.0, "F"], [200.0, 20.0, 200.0, 220.0, "S"],
        [200.0, 220.0, 100.0, 220.0, "F"], [100.0, 220.0, 100.0, 20.0, "S"],
    ]
    assert through_ranks(through, CLACKAMAS, [county]) == [0, None, 2, None]
    # Not a map for corner lots, or for any other place.
    assert through_ranks(through, "or/clackamas/milwaukie", [county]) == [None] * 4
    monkeypatch.setattr(bridge, "load_class_maps", lambda sources: (county,))
    monkeypatch.setattr(bridge.dedication, "applies", lambda layer_id: False)
    lot_row = {
        "TLID": "through", "jurisdiction": "clackamas_unincorporated", "tier": "A",
        "edges_json": json.dumps(through), "front_bearings_json": "[0.0]",
    }
    with_local_street([lot_row], tmp_path)
    assert json.loads(lot_row["through_ranks_json"]) == [0, None, 2, None]
    assert "street_ranks_json" not in lot_row
    edges = bridge.lot_edges(lot_row)
    assert [e.through_rank for e in edges.edges] == [0, None, 2, None]
    assert all(e.street_rank is None for e in edges.edges)
    # A corner lot is not read by it.
    corner_row = {
        "TLID": "corner", "jurisdiction": "clackamas_unincorporated", "tier": "A",
        "edges_json": json.dumps([[100.0, 20.0, 200.0, 20.0, "F"], [380.0, 100.0, 380.0, 200.0, "F"],
                                  [100.0, 20.0, 100.0, 120.0, "S"]]),
        "front_bearings_json": "[90.0, 0.0]",
    }
    with_local_street([corner_row], tmp_path)
    assert "through_ranks_json" not in corner_row


# --- the screen ----------------------------------------------------------------------


#: 160 ft along each street, 260 ft deep: room for a pod where the
#: 100 x 200 ft lot is red in the county's districts.
WIDE = [(0, 0, "F"), (160, 0, "S"), (160, 260, "F"), (0, 260, "S")]


def screened(corpus, policies, jurisdiction, zone, ranks, *, through=False, ring=RECTANGLE):
    raw = [[X0 + a, Y0 + b, X0 + c, Y0 + d, k] for (a, b, k), (c, d, _) in zip(ring, ring[1:] + ring[:1])]
    poly = shapely.Polygon([(X0 + a, Y0 + b) for a, b, _ in ring])
    key = "through_ranks_json" if through else "street_ranks_json"
    r = row(
        jurisdiction=jurisdiction, zone=zone, edges_json=json.dumps(raw), lot_wkb=shapely.to_wkb(poly),
        area_sqft=poly.area, **{key: json.dumps(ranks)},
    )
    if jurisdiction in ("gladstone", "sandy"):
        # 2026-12-01 (rel16 round 3): dedicate-sandy-glad (5f324345e) dedicates
        # Gladstone's and Sandy's street lines to their TSP width by class and
        # takes the widest on a line whose class is unread, which a fixture row
        # (no road widths) always is. The street is read as a quiet local street
        # already at full width, so nothing is dedicated; this test is not about it.
        from flats.tests.test_dedication import quiet_local_roads

        r["road_widths_json"] = quiet_local_roads(raw)
    here = lot_from_row(r, corpus.layers)
    (s,) = screen_lot(
        here, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0,
    )
    return here, s


@pytest.mark.parametrize(
    "jurisdiction, zone, through, ring",
    [
        ("portland", "R2.5", False, RECTANGLE),
        ("west_linn", "R-4.5", False, RECTANGLE),
        # The county's ranks ride on through_ranks_json alone.
        ("clackamas_unincorporated", "R7", True, WIDE),
    ],
)
def test_the_screen_reads_the_drive_off_the_drawn_plan(corpus, policies, jurisdiction, zone, through, ring) -> None:
    for ranks in ([3, None, 1, None], [1, None, 3, None]):
        here, s = screened(corpus, policies, jurisdiction, zone, ranks, through=through, ring=ring)
        assert s.signed.colour.value != "red", (jurisdiction, ranks)
        ends = through_ends(here.edges)
        assert ends is not None
        at = drawn_drive_end(here.edges, ends, s.drawing)
        quiet = at is not None and min(ranks[i] for i in ends[at]) == 1
        # Held exactly where the plan as drawn does not take the quieter end.
        assert (THROUGH_ACCESS_BACK_STREET in s.signed.reasons) is (not quiet), (jurisdiction, ranks, at)
    _, same = screened(corpus, policies, jurisdiction, zone, [1, None, 1, None], through=through, ring=ring)
    assert THROUGH_ACCESS_BACK_STREET not in same.signed.reasons
    _, unread = screened(corpus, policies, jurisdiction, zone, [None] * 4, through=through, ring=ring)
    assert unread.signed.colour.value != "green"
    if unread.signed.colour.value != "red":
        assert THROUGH_ACCESS_BACK_STREET in unread.signed.reasons
