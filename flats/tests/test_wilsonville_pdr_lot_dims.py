"""Wilsonville PDR Table 2: the lot width and lot depth columns.

WDC 4.124(.07) Table 2 prints, per PDR zone, "Minimum Lot Width at building
Line/Minimum Street Frontage of Lot" (two figures, width first) and "Minimum
Lot Depth". Until 2026-11-29 (FOLLOWUPS 232, rel14-b) the six PDR blocks held
the frontage half of the first column and neither width nor depth, so a PDR lot
narrow or shallow against its row could screen clear. Footnote E: "For
townhouses the minimum lot width at building line and minimum street frontage
is 20 feet in all PDR zones" -- the pod on four unit lots.

Each figure is pinned to the line it is quoted from, and the screen is shown
refusing a lot under it and passing one over it, on the corpus resolution.
"""

from __future__ import annotations

import pytest

pytest.importorskip("shapely")

from flats.designs.model import load_catalog  # noqa: E402
from flats.fit.rectangle import Fit  # noqa: E402
from flats.provenance.store import ProvenanceStore, parse_quote  # noqa: E402
from flats.rules.loader import load_rules  # noqa: E402
from flats.rules.resolver import RuleSet  # noqa: E402
from flats.score.screen import LotFacts, screen  # noqa: E402
from flats.score.slack import SlackPolicy, Verdict  # noqa: E402

pytestmark = pytest.mark.unit

WV = "or/clackamas/wilsonville"
T = "or/clackamas/wilsonville/4/4.124.txt"

#: zone -> (width, depth), as Table 2 prints them.
TABLE_2 = {
    "PDR1": (80, 100),
    "PDR2": (60, 70),
    "PDR3": (40, 60),
    "PDR4": (35, 60),
    "PDR5": (30, 60),
    "PDR6": (30, 60),
}

DESIGN = load_catalog().latest("pod56x36")
POLICY = SlackPolicy(tolerance={"fit_ft": 0.5})


@pytest.fixture(scope="module")
def rules() -> RuleSet:
    return RuleSet(load_rules())


def _text(quote: str) -> str:
    ref = parse_quote(quote)
    return " ".join(ProvenanceStore().load(ref.path).lines(ref).splitlines())


@pytest.mark.parametrize("zone", sorted(TABLE_2))
def test_each_pdr_zone_holds_its_table_2_width_and_depth(rules: RuleSet, zone: str) -> None:
    width, depth = TABLE_2[zone]
    got = rules.resolve(WV, zone, [], lot={"lot_sqft": 12000})

    assert got.values["min_lot_width_ft"].value == width
    assert got.values["min_lot_depth_ft"].value == depth


@pytest.mark.parametrize("zone", sorted(TABLE_2))
def test_townhouses_take_footnote_e_on_width_and_nothing_on_depth(rules: RuleSet, zone: str) -> None:
    got = rules.resolve(WV, zone, ["unit_lots"], lot={"lot_sqft": 12000})

    assert got.values["min_lot_width_ft"].value == 20
    assert got.values["min_lot_depth_ft"].value == TABLE_2[zone][1]


@pytest.mark.parametrize("zone", sorted(TABLE_2))
def test_the_quotes_print_the_numbers(zone: str) -> None:
    layer = load_rules()[WV]
    values = layer.zones[zone].values
    width = values["min_lot_width_ft"]
    depth = values["min_lot_depth_ft"]

    assert width.prov.quote.startswith(f"{T}#L92-L94,")
    assert "Minimum Lot Width at building Line" in _text(width.prov.quote)
    assert f"{TABLE_2[zone][0]}/" in _text(width.prov.quote)
    assert depth.prov.quote.startswith(f"{T}#L95-L97,")
    assert "Lot Depth" in _text(depth.prov.quote)
    assert str(TABLE_2[zone][1]) in _text(depth.prov.quote)
    (townhouse,) = width.variants
    assert "minimum lot width at building line" in _text(townhouse.prov.quote)
    assert "20 feet in all PDR zones" in _text(townhouse.prov.quote)


def _fit() -> Fit:
    depth_ft = 36.0
    best = depth_ft + DESIGN.parking.court_depth_ft + 4.0
    return Fit(
        fits=True,
        width_ft=56.0,
        depth_ft=depth_ft,
        best_depth_ft=best,
        slack_ft=best - depth_ft,
        across_ft=max(56.0 + DESIGN.parking.lane_width_ft, DESIGN.court_width_ft),
    )


def _check(rules: RuleSet, zone: str, name: str, *, wide: float, deep: float):
    lot = LotFacts(
        lot_sqft=12000,
        frontage_ft=120.0,
        lot_width_ft=wide,
        lot_depth_ft=deep,
        driveway_spacing="clear",
    )
    resolution = rules.resolve(WV, zone, [], lot={"lot_sqft": 12000, "lot_width_ft": wide})
    result = screen(resolution, lot, DESIGN, _fit(), policy=POLICY)
    return next(c for c in result.checks if c.check == name)


@pytest.mark.parametrize("zone", ["PDR1", "PDR2", "PDR4"])
def test_the_screen_refuses_a_lot_narrower_than_the_row(rules: RuleSet, zone: str) -> None:
    width, _ = TABLE_2[zone]
    assert _check(rules, zone, "min_lot_width_ft", wide=width - 5, deep=150).verdict is not Verdict.passes
    assert _check(rules, zone, "min_lot_width_ft", wide=width + 5, deep=150).verdict is Verdict.passes


@pytest.mark.parametrize("zone", ["PDR1", "PDR2", "PDR4"])
def test_the_screen_refuses_a_lot_shallower_than_the_row(rules: RuleSet, zone: str) -> None:
    _, depth = TABLE_2[zone]
    assert _check(rules, zone, "min_lot_depth_ft", wide=120, deep=depth - 5).verdict is not Verdict.passes
    assert _check(rules, zone, "min_lot_depth_ft", wide=120, deep=depth + 5).verdict is Verdict.passes
