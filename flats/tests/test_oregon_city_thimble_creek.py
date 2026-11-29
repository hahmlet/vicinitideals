"""Oregon City's Thimble Creek Concept Plan area (FOLLOWUPS 222).

The city's boundary layer (held since the 2026-10-22 ingest) is a drawn
area, ``oregon_city_thimble_creek``, asked of MUC-2 lots, and its southern
edge is a traced line asked of R-5 lots:

* MUC-2: OCMC 17.29.080.E holds every residential use but live/work to upper
  stories over a non-residential ground floor, so the pod is refused there.
* R-5: 17.10.070.C.3 sets primary structures forty feet from the area's
  southern boundary (Beavercreek Road to the eastern-most point of Tax Lot
  00316) on a lot any portion of which is within twenty feet of it. The fact
  is that distance (``within_ft``), not a share of the lot: a lot that comes
  that near stays out of GREEN, named, on the rear yard it qualifies; a lot
  inside the area that does not keeps the base R-5 setbacks.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import shapely
from shapely.geometry import box

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.geom.drawn import line_edge_ft, load_area, load_line, observed_within, within_line
from flats.ingest.quadfit import drawn_edges, lot_from_row, observed_facts, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.rules.conditions import CONDITIONS, DRAWN_CONDITIONS
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.flags import fact_code
from flats.tests.test_quadfit_bridge import row
from flats.tests.test_utility_easement import lot_row

pytestmark = pytest.mark.unit

OC = "or/clackamas/oregon-city"
FACT = "oregon_city_thimble_creek"
FILE = "or/clackamas/oregon-city/thimble-creek-beavercreek-concept-plan.geojson"
LINE = "or/clackamas/oregon-city/thimble-creek-southern-boundary.geojson"
#: The boundary layer's bottom-edge vertex at Beavercreek Road (west end).
WEST = (7674854.94, 606981.26)
#: Tax Lot 32E15A 00316's eastern-most corner, Metro RLIS taxlots 2026-10-01.
TL316_EAST = (7676217.80, 606948.19)


@pytest.fixture(scope="module")
def corpus():
    return load_rules()


@pytest.fixture(scope="module")
def layers():
    return load_trusted(strict=False).rules.layers


def test_the_fact_is_a_drawn_site_fact_with_no_assumption() -> None:
    defn = CONDITIONS[FACT]
    assert defn.kind == "site_fact"
    assert defn.assume is None
    assert FACT in DRAWN_CONDITIONS
    assert fact_code(FACT) in flag_plan.registry().types


def test_oregon_city_declares_the_area_for_muc2_and_the_line_for_r5(corpus) -> None:
    areas = {a.file: a for a in corpus[OC].drawn_areas.values() if a.condition == FACT}
    assert set(areas) == {FILE, LINE}
    assert areas[FILE].zones == ("MUC-2",) and areas[FILE].within_ft is None
    assert areas[LINE].zones == ("R-5",) and areas[LINE].within_ft == 20


def test_the_line_runs_from_beavercreek_road_to_tax_lot_316() -> None:
    area, line = load_area(FILE), load_line(LINE)
    assert line.geom_type == "LineString"
    (x0, y0), (x1, y1) = line.coords
    assert (x0, y0) == WEST
    # The whole line lies on the boundary layer's own southern edge.
    assert line.difference(area.exterior.buffer(0.01)).is_empty
    # The east end is the edge point nearest Tax Lot 00316's eastern corner.
    assert shapely.Point(TL316_EAST).distance(shapely.Point(x1, y1)) < 0.5
    assert 1363 < line.length < 1364
    assert line_edge_ft(LINE) == 1.0
    data = json.loads((Path(__file__).parents[1] / "config/areas" / LINE).read_text(encoding="utf-8"))
    src = data["source"]
    assert src["drawn"] is True and src["traced_on"] == "2026-11-28"
    assert "32E15A 00316" in src["inputs"]["taxlots"]
    assert "BEAVERCREEK" in src["inputs"]["streets"]


def test_the_quoted_lines_are_the_rules() -> None:
    store = ProvenanceStore()
    setback = store.quote("or/clackamas/oregon-city/17.zoning.txt#L4427-L4430")
    assert "within twenty feet" in setback and "forty feet" in setback
    ends = store.quote("or/clackamas/oregon-city/17.zoning.txt#L4412-L4416")
    assert "Beavercreek Road" in ends and "Tax Lot" in ends and "00316" in ends
    upper = store.quote("or/clackamas/oregon-city/17.zoning.txt#L7254-L7257")
    assert "upper stories only" in upper
    assert "17.16.155" not in corpus_header()


def corpus_header() -> str:
    text = (Path(__file__).parents[1] / "config/jurisdictions" / f"{OC}.yaml").read_text(
        encoding="utf-8"
    )
    return text[:3000]


def test_muc2_inside_the_area_refuses_the_pod(corpus) -> None:
    rs = RuleSet(corpus)
    assert rs.resolve(OC, "MUC-2").get("quadplex_allowed") is True
    assert rs.resolve(OC, "MUC-2", [FACT]).get("quadplex_allowed") is False


def test_r5_rear_yard_is_held_on_the_area_and_keeps_its_number(corpus) -> None:
    held = corpus[OC].zones["R-5"].values["setback_rear_ft"]
    assert held.qualified_by == FACT
    assert "17.10.070.C.3" in held.qualified_cite
    res = RuleSet(corpus).resolve(OC, "R-5")
    assert res.get("setback_rear_ft") == 20
    assert FACT in res.unencoded
    # R-3.5 prints the same table row and is not in the area's reach.
    assert FACT not in RuleSet(corpus).resolve(OC, "R-3.5").unencoded


def test_a_muc2_lot_inside_is_inside_and_one_far_away_is_not(layers) -> None:
    area = load_area(FILE)
    biggest = max(getattr(area, "geoms", [area]), key=lambda g: g.area)
    inside = biggest.representative_point().buffer(3)
    minx, miny, _, _ = area.bounds
    outside = shapely.box(minx - 3000, miny - 3000, minx - 2900, miny - 2900)

    def oc(lot) -> dict:
        return observed_facts(
            row(jurisdiction="oregon_city", zone="MUC-2", lot_wkb=shapely.to_wkb(lot)), layers
        )

    assert oc(inside)[FACT] is True
    assert oc(outside)[FACT] is False


def _line_y(x: float) -> float:
    """The traced line's y at ``x`` (it is one straight segment)."""
    (x0, y0), (x1, y1) = load_line(LINE).coords
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def _north_of_line(gap: float, x: float = 7675500.0, w: float = 100.0, d: float = 200.0):
    """A w x d lot inside the area whose south side stands ``gap`` ft north
    of the traced line at its nearer corner (the line barely slopes)."""
    y = max(_line_y(x), _line_y(x + w)) + gap
    return shapely.box(x, y, x + w, y + d)


def test_the_answer_is_any_portion_within_twenty_feet_not_a_share() -> None:
    line = load_line(LINE)
    # Twenty feet plus the tracing's 1 ft edge.
    assert observed_within(_north_of_line(0.5), LINE, 20) is True
    assert observed_within(_north_of_line(20.5), LINE, 20) is True
    assert observed_within(_north_of_line(22.0), LINE, 20) is False
    # A big lot of which only a corner reaches the strip: well under 1 % of
    # it lies within twenty feet, which a share test would call outside.
    x = 7675500.0
    corner = shapely.Polygon(
        [
            (x, _line_y(x) + 10),
            (x + 400, _line_y(x) + 300),
            (x + 400, _line_y(x) + 900),
            (x - 400, _line_y(x) + 900),
        ]
    )
    assert corner.intersection(line.buffer(20)).area / corner.area < 0.01
    assert observed_within(corner, LINE, 20) is True
    # Beyond the line's ends nothing is reached: west of the Beavercreek
    # Road corner and east of Tax Lot 00316.
    (x0, y0), (x1, y1) = line.coords
    assert observed_within(shapely.box(x0 - 140, y0, x0 - 40, y0 + 200), LINE, 20) is False
    assert observed_within(shapely.box(x1 + 40, y1, x1 + 140, y1 + 200), LINE, 20) is False
    # No shape, no answer.
    assert within_line(None, line, 20) is None
    assert within_line(shapely.Polygon(), line, 20) is None


def test_an_r5_lot_is_asked_the_line_not_the_area(layers) -> None:
    def oc(lot) -> dict:
        return observed_facts(
            row(jurisdiction="oregon_city", zone="R-5", lot_wkb=shapely.to_wkb(lot)), layers
        )

    area = load_area(FILE)
    assert area.contains(_north_of_line(30.0))
    assert oc(_north_of_line(5.0))[FACT] is True
    # Inside the area, clear of the strip: the base R-5 rear yard stands.
    assert oc(_north_of_line(30.0))[FACT] is False
    assert oc(area.representative_point().buffer(3))[FACT] is False
    # A line has no other side: no district-edge piece is asked of it.
    r = row(jurisdiction="oregon_city", zone="R-5", lot_wkb=shapely.to_wkb(_north_of_line(5.0)))
    assert drawn_edges(r, layers, {FACT: True}) == ()


def test_a_lot_of_another_zone_is_not_asked(layers) -> None:
    area = load_area(FILE)
    inside = area.representative_point().buffer(3)
    got = observed_facts(
        row(jurisdiction="oregon_city", zone="R-6", lot_wkb=shapely.to_wkb(inside)), layers
    )
    assert FACT not in got


def _r5_lot(x0: float, y0: float, w: float = 100.0, d: float = 200.0) -> dict[str, object]:
    edges = [
        [x0, y0, x0 + w, y0, "F"],
        [x0 + w, y0, x0 + w, y0 + d, "S"],
        [x0 + w, y0 + d, x0, y0 + d, "R"],
        [x0, y0 + d, x0, y0, "S"],
    ]
    return lot_row(
        w,
        d,
        TLID="3S2E15A00999",
        jurisdiction="oregon_city",
        zone="R-5",
        edges_json=json.dumps(edges),
        wkb=shapely.to_wkb(box(x0 + 5, y0 + 10, x0 + w - 5, y0 + d - 15)),
        lot_wkb=shapely.to_wkb(box(x0, y0, x0 + w, y0 + d)),
        # The other two Oregon City maps, read clear, so only the area moves.
        ovl_oregon_city_nrod_sqft=0.0,
        ovl_oregon_city_greenway=False,
    )


def _screen(corpus, row_):
    lot = lot_from_row(row_, corpus.layers)
    (s,) = screen_lot(
        lot,
        [load_catalog().latest("pod56x36")],
        rules=corpus,
        policy=slack.load_policy(),
        relief=relief.load_policy(),
        step_deg=30.0,
    )
    return lot, s


def _r5_box(lot) -> dict[str, object]:
    x0, y0, x1, y1 = lot.bounds
    return _r5_lot(x0, y0, x1 - x0, y1 - y0)


def test_an_r5_lot_near_the_southern_boundary_is_held_and_one_clear_of_it_is_green() -> None:
    corpus = load_trusted(strict=False).rules
    minx, miny, _, _ = load_area(FILE).bounds

    out_lot, outside = _screen(corpus, _r5_lot(minx - 3000, miny - 3000))
    assert out_lot.observed[FACT] is False
    assert outside.signed.colour is flag_plan.Colour.green

    # Inside the area, 30 ft clear of the line: the whole-area hold is gone.
    clear_lot, clear = _screen(corpus, _r5_box(_north_of_line(30.0)))
    assert clear_lot.observed[FACT] is False
    assert clear.signed.colour is flag_plan.Colour.green
    assert fact_code(FACT) not in {f.code for f in clear.signed.flags}

    # Backing onto the line: held out of GREEN, named.
    near_lot, near = _screen(corpus, _r5_box(_north_of_line(5.0)))
    assert near_lot.observed[FACT] is True
    assert near.signed.colour is flag_plan.Colour.yellow
    assert fact_code(FACT) in {f.code for f in near.signed.flags}


# --- the loader's within_ft --------------------------------------------------------


def _block_with(file: str, within: str) -> str:
    from flats.tests.test_drawn_areas import BLOCK, TRACING

    return BLOCK.replace(TRACING, file).replace("    cite: TDC 58.110\n", f"    cite: TDC 58.110\n    within_ft: {within}\n")


def test_a_within_ft_block_loads_on_a_line_file(tmp_path: Path) -> None:
    from flats.tests.test_rules import PORTLAND, portland

    root = tmp_path / "jurisdictions"
    portland(root, "  CM2:\n    quadplex_allowed: true\n", extra=_block_with(LINE, "20"))
    assert load_rules(root)[PORTLAND].drawn_areas["sub_district"].within_ft == 20.0


@pytest.mark.parametrize(
    ("polygon", "within", "message"),
    [(False, "0", "a positive distance in feet"), (False, "yes", "a positive distance"), (True, "20", "lines only")],
)
def test_a_within_ft_block_is_refused_off_a_line_or_a_distance(
    tmp_path: Path, polygon: bool, within: str, message: str
) -> None:
    from flats.rules.loader import RuleLoadError
    from flats.tests.test_drawn_areas import TRACING
    from flats.tests.test_rules import portland

    root = tmp_path / "jurisdictions"
    portland(root, "  CM2:\n    quadplex_allowed: true\n", extra=_block_with(TRACING if polygon else LINE, within))
    with pytest.raises(RuleLoadError, match=message):
        load_rules(root)
