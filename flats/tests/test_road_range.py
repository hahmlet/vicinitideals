"""Right-of-way widths printed as a range (flats/config/road_ranges.yaml).

Coordinator call 2026-12-04 (rulings.yaml 2026-12-04-road-width-range):
the jurisdiction files hold the TOP of a printed range; a plan that misses
there and fits at the BOTTOM is YELLOW with MEASURE-ROW-WIDTH-RANGE, and a
plan that misses at the bottom too stays RED. Green still needs the top, so
nothing moves toward GREEN; only RED -> YELLOW. A line whose class is unread
keeps the deepest distance (rulings.yaml 2026-10-14-road-dedication).
"""

from __future__ import annotations

import json
import pathlib

import pytest
import shapely

from flats.geom import dedication
from flats.geom.edges import EdgeClass
from flats.ingest import quadfit
from flats.ingest.quadfit import dedicated, lot_from_row, screen_lot
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score import flags as flag_plan

pytestmark = pytest.mark.unit

CLACKAMAS = "or/clackamas/_unincorporated"
TIGARD = "or/washington/tigard"
MILWAUKIE = "or/clackamas/milwaukie"
WILSONVILLE = "or/clackamas/wilsonville"
DOCS = pathlib.Path(__file__).resolve().parents[1] / "provenance" / "docs"

X, Y = 7_660_000.0, 640_000.0


@pytest.fixture(scope="module")
def layers():
    return load_rules()


@pytest.fixture(scope="module")
def rules(layers):
    return RuleSet(layers)


def _row(w: float, d: float, half: float | None, cls: str | None, zone: str = "R7") -> dict[str, object]:
    edges = [
        [X, Y, X + w, Y, "F"],
        [X + w, Y, X + w, Y + d, "S"],
        [X + w, Y + d, X, Y + d, "R"],
        [X, Y + d, X, Y, "S"],
    ]
    return {
        "TLID": "12E29ZZ99999",
        "jurisdiction": "clackamas_unincorporated",
        "zone": zone,
        "tier": "A",
        "area_sqft": w * d,
        "frontage_ft": w,
        "lot_width_ft": w,
        "lot_depth_ft": d,
        "edges_json": json.dumps(edges),
        "front_bearings_json": "[0.0]",
        "fronts_cul_de_sac": False,
        "split_zone": False,
        "wkb": shapely.to_wkb(shapely.box(X + 5, Y + 10, X + w - 5, Y + d - 5)),
        "lot_wkb": shapely.to_wkb(shapely.box(X, Y, X + w, Y + d)),
        "road_widths_json": json.dumps(
            [[*dedication.key(*edges[0][:4]), half, True, ["SE KING RD"], {"street_row_clackamas": cls}]]
        ),
    }


def _front_strip(lot, res) -> float:
    (front,) = [e for e in dedicated(lot.edges, res, lot.zone).edges if e.cls is EdgeClass.front]
    return front.dedication_ft


# --- the register -------------------------------------------------------------


def test_every_range_matches_a_held_top_and_prints_its_bottom(rules, layers) -> None:
    held = dedication.ranges()
    assert set(held) == {CLACKAMAS, TIGARD, MILWAUKIE, WILSONVILLE}
    for layer_id, rows in held.items():
        zones = list(layers[layer_id].zones)
        for r in rows:
            assert 0 < r.low < r.high, (layer_id, r)
            seen = set()
            for z in zones:
                v = rules.resolve(layer_id, z).get(r.field)
                if r.row is None:
                    seen.add(v)
                elif isinstance(v, (list, tuple)):
                    seen.update(ft for label, ft in v if dedication._row_key(label) == dedication._row_key(r.row))
            assert r.high in seen, (layer_id, r.field, r.row, r.high)


def test_the_stored_text_prints_each_bottom() -> None:
    tig = (DOCS / "or/washington/tigard/18.910/18.910.030.txt").read_text(encoding="utf-8").splitlines()
    assert (tig[224], tig[234], tig[244]) == ("64′—128′", "58′—96′", "50′—58′")
    mil = (DOCS / "or/clackamas/milwaukie/pws.5-transportation.txt").read_text(encoding="utf-8").splitlines()
    for line, printed in ((122, "54'-89'"), (124, "40'-74'"), (125, "20'-68'"), (126, "20'-68'"), (127, "34'-89'"), (129, "30'-89'")):
        assert printed in mil[line - 1], line
    wil = (DOCS / "or/clackamas/wilsonville/tsp.txt").read_text(encoding="utf-8").splitlines()
    assert "varies between 59 to 89 feet" in " ".join(wil[2803].split())
    sv1 = (DOCS / "or/clackamas/_unincorporated/comp.10.sv1.txt").read_text(encoding="utf-8").splitlines()
    assert "61' -63'" in sv1[24]


def test_gladstone_and_places_without_a_range_are_not_read() -> None:
    # Gladstone's read classes already take the bottom (Steph 2026-11-30).
    for layer in ("or/clackamas/gladstone", "or/clackamas/oregon-city", "or/multnomah/gresham", None):
        assert dedication.ranges_for(layer) == ()


# --- the narrow reading -------------------------------------------------------


def test_outside_narrowed_the_rule_is_unchanged(rules) -> None:
    rule = dedication.rule_of(rules.resolve(CLACKAMAS, "R10"))
    assert rule.narrow == {} and rule.narrow_rows == {}
    assert rule.required(["OAK ST"], {"street_row_clackamas": "collector"}) == 52.5


def test_clackamas_read_classes_take_the_bottom_unread_keeps_the_deepest(rules) -> None:
    with dedication.narrowed():
        rule = dedication.rule_of(rules.resolve(CLACKAMAS, "R10"))
    # Half of 56, 70 and 92; local's 54 is not a range top.
    assert dict(rule.narrow) == {"collector": 28.0, "minor_arterial": 35.0, "major_arterial": 46.0}
    assert dict(rule.classes) == {"local": 27.0, "collector": 52.5, "minor_arterial": 61.0, "major_arterial": 53.0}
    assert rule.required(["OAK ST"], {"street_row_clackamas": "collector"}) == 28.0
    assert rule.required(["OAK ST"], {"street_row_clackamas": "local"}) == 27.0
    # An unread class, and an unread name, keep the widest.
    assert rule.required(["OAK ST"], {"street_row_clackamas": None}) == 61.0
    assert rule.deepest() == 79.0
    # A named Chapter 10 street keeps its own row.
    assert rule.required(["SUNNYSIDE RD"], {"street_row_clackamas": "collector"}) == 79.0


def test_sunnyside_village_reads_61_and_other_zones_keep_their_own_local(rules) -> None:
    with dedication.narrowed():
        village = dedication.rule_of(rules.resolve(CLACKAMAS, "VR57"))
        r10 = dedication.rule_of(rules.resolve(CLACKAMAS, "R10"))
    assert village.narrow["local"] == 30.5 and village.classes["local"] == 31.5
    assert "local" not in r10.narrow


def test_tigard_and_wilsonville_and_milwaukie_take_the_bottom(rules) -> None:
    with dedication.narrowed():
        tig = dedication.rule_of(rules.resolve(TIGARD, list(rules.layers[TIGARD].zones)[0]))
        wil = dedication.rule_of(rules.resolve(WILSONVILLE, list(rules.layers[WILSONVILLE].zones)[0]))
        mil = dedication.rule_of(rules.resolve(MILWAUKIE, "R-MD"))
    assert {k: tig.narrow[k] for k in ("arterial", "collector", "neighborhood_route")} == {
        "arterial": 32.0, "collector": 29.0, "neighborhood_route": 25.0,
    }
    assert wil.narrow_rows[("street_row_wilsonville", "major_arterial")] == 47.5
    assert wil.narrow_rows[("street_row_wilsonville", "collector")] == 29.5
    assert ("street_row_wilsonville", "local") not in wil.narrow_rows
    row, truck, transit, bike = (
        "street_row_milwaukie", "street_route_milwaukie_truck", "street_route_milwaukie_transit",
        "street_route_milwaukie_bike",
    )
    off = {truck: "", transit: "", bike: "", "street_route_milwaukie_county": ""}
    assert mil.floor_for({row: "local", **off}, "R-MD", ("R-MD",)) == 10.0
    assert mil.floor_for({row: "collector", **off}, "R-MD", ("R-MD",)) == 20.0
    # On a truck route: that row's bottom too.
    assert mil.floor_for({row: "local", **{**off, truck: "route"}}, "R-MD", ("R-MD",)) == 17.0
    # On the bicycle map (FOLLOWUPS 381): "up to" 6 ft more is none at the
    # least, and at the row's own top the class row unwidened.
    on = {row: "local", **{**off, bike: "route"}}
    assert mil.floor_for(on, "R-MD", ("R-MD",)) == 10.0
    assert mil.floor_for({**on, row: None}, "R-MD", ("R-MD",)) == 44.5
    assert mil.floor_for({**on, bike: None}, "R-MD", ("R-MD",)) == 44.5
    with dedication.narrowed(dedication.ROW_TOP):
        between = dedication.rule_of(rules.resolve(MILWAUKIE, "R-MD"))
    assert between.floor_for(on, "R-MD", ("R-MD",)) == 34.0
    assert between.floor_for({**on, row: "arterial"}, "R-MD", ("R-MD",)) == 44.5
    assert between.floor_for({row: "local", **off}, "R-MD", ("R-MD",)) == 10.0
    # Unread on a route map, an unread class, downtown: the widest stays.
    assert mil.floor_for({row: "local", **{**off, truck: None}}, "R-MD", ("R-MD",)) == 44.5
    assert mil.floor_for({row: None, **off}, "R-MD", ("R-MD",)) == 44.5
    assert mil.floor_for({row: "local", **off}, "DMU", ("R-MD",)) == 44.5


def test_the_strip_narrows_only_inside_narrowed(rules, layers) -> None:
    lot = lot_from_row(_row(90.0, 110.0, 28.0, "collector"), layers)
    res = rules.resolve(CLACKAMAS, "R7")
    assert _front_strip(lot, res) == 24.5
    with dedication.narrowed():
        assert _front_strip(lot, res) == 0.0
    assert _front_strip(lot, res) == 24.5
    # An unread class narrows nothing.
    unread = lot_from_row(_row(90.0, 110.0, 28.0, None), layers)
    with dedication.narrowed():
        assert _front_strip(unread, res) == 33.0


# --- the screen ---------------------------------------------------------------


@pytest.fixture(scope="module")
def screened(layers):
    from flats.designs.model import load_catalog
    from flats.encode.load import load_trusted
    from flats.score import relief, slack

    corpus = load_trusted(strict=False).rules
    pod = load_catalog().latest("pod56x36")

    def run(d: float, whole: bool):
        lot = lot_from_row(_row(90.0, d, 28.0, "collector"), corpus.layers)
        go = screen_lot if whole else quadfit._screen_lot_whole
        (s,) = go(lot, [pod], rules=corpus, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0)
        return s

    return run


def test_red_at_the_widest_and_fitting_at_the_narrowest_is_yellow(screened) -> None:
    wide = screened(105.0, whole=False)
    assert quadfit._red(wide)
    got = screened(105.0, whole=True)
    assert not quadfit._red(got)
    assert flag_plan.Colour.green not in (got.screening.colour, got.signed.colour)
    (flag,) = [f for f in got.signed.flags if f.code == quadfit.ROW_WIDTH_RANGE]
    assert flag.bounds == pytest.approx((0.0, 24.5))
    # The write gate the bridge row passes (row_for): a flag carrying bounds
    # must be a parametric type, or every rescued lot dies in the bound.
    flag_plan.validate(got.signed.flags)
    flag_plan.validate(got.screening.flags)
    quadfit.row_for(got)
    assert flag_plan.severity_of(flag) >= flag_plan.colour_rules().yellow_at_severity


def test_red_at_the_narrowest_too_stays_red(screened) -> None:
    got = screened(40.0, whole=True)
    assert quadfit._red(got)
    assert quadfit.ROW_WIDTH_RANGE not in {f.code for f in got.signed.flags}


@pytest.mark.parametrize(
    ("widened", "fits_at", "want", "asked"),
    [
        # Fits at the bottom: one more read.
        (True, "bottom", "yellow", ["bottom"]),
        # RED at both ends and fits in between (FOLLOWUPS 381).
        (True, "row_top", "yellow", ["bottom", "row_top"]),
        (True, None, "red", ["bottom", "row_top"]),
        # A street nothing widens reads the same strip twice: asked once.
        (False, "row_top", "red", ["bottom"]),
    ],
)
def test_a_widened_street_red_at_both_ends_is_read_in_between(monkeypatch, widened, fits_at, want, asked) -> None:
    seen: list[str] = []

    def again(designs):
        seen.append(dedication._NARROW.get())
        return ["yellow" if seen[-1] == fits_at else "red" for _ in designs]

    monkeypatch.setattr(quadfit, "_red", lambda s: s == "red")
    monkeypatch.setattr(quadfit, "range_narrows", lambda lot, s, reading="bottom": (4.0, 1.0))
    monkeypatch.setattr(quadfit, "row_top_differs", lambda lot, s: widened)
    monkeypatch.setattr(quadfit, "range_held", lambda a, wide, strips: a)
    lot = type("Lot", (), {"layer_id": MILWAUKIE})()
    assert quadfit.road_range_checked(lot, ["d"], ["red"], again=again) == [want]
    assert seen == asked


def test_a_plan_not_red_at_the_widest_is_not_read_again(screened) -> None:
    wide = screened(140.0, whole=False)
    got = screened(140.0, whole=True)
    assert not quadfit._red(wide)
    assert (got.screening.colour, got.signed.colour) == (wide.screening.colour, wide.signed.colour)
    assert quadfit.ROW_WIDTH_RANGE not in {f.code for f in got.signed.flags}
