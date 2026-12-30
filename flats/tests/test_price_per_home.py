"""Price per home (FOLLOWUPS 66 and 561): the homes it is over, the zone's limits
on a lot nothing was placed on, and the price-source seam.

Pure arithmetic -- no database. The SQL form that drives the Lots page filter
is held to these same answers in ``tests/api/test_ui_flats_price.py``.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from flats.score import price as p

CFG = p.settings()
ROLL = {"assessor": {"total_value": 360_000, "sale_price": 100_000, "sale_date": "20190305"}}


def test_the_defaults_are_the_rulings():
    assert CFG.homes_shown == 4
    assert CFG.pod_sqft == 4500
    assert CFG.default_per_home_max == 100_000


def test_a_placed_lot_is_priced_over_the_one_building_shown_to_fit_whatever_its_size():
    """FOLLOWUPS 561: a 15,195 sq ft R7 lot was priced over 8 homes it was never shown to hold."""
    for area in (None, 3000, 5000, 13_500, 15_195, 90_000, 1_000_000):
        got = p.price_per_home(area, ROLL, CFG, placed=True)
        assert (got.homes, got.per_home) == (4, Decimal(90_000)), area


def test_a_lot_that_is_not_placed_never_counts_more_than_one_building_either():
    for area in (4500, 15_195, 1_000_000):
        assert p.price_per_home(area, ROLL, CFG).homes == 4
    for area in (None, 0, 4499):
        got = p.price_per_home(area, ROLL, CFG)
        assert (got.homes, got.per_home) == (0, None), area


def test_a_zone_limit_under_four_homes_leaves_an_unplaced_lot_with_no_price_per_home():
    for cap, homes in (
        (p.ZoneCap(du_per_acre=Decimal(10)), 0),  # 9,000 sf at 10 an acre is 2 homes
        (p.ZoneCap(du_per_acre=Decimal(20)), 4),
        (p.ZoneCap(unit_lot_sqft=Decimal(2500)), 0),
        (p.ZoneCap(unit_lot_sqft=Decimal(2250)), 4),
        (p.ZoneCap(max_units=Decimal(3)), 0),
        (p.ZoneCap(max_units=Decimal(8)), 4),
        (p.ZoneCap(du_per_acre=Decimal(100), max_units=Decimal(3)), 0),
    ):
        assert p.price_per_home(9_000, ROLL, CFG, cap=cap).homes == homes, cap
        # The screen placed the building: its own rules decided, not this one.
        assert p.price_per_home(9_000, ROLL, CFG, cap=cap, placed=True).homes == 4, cap


def test_net_density_uses_a_lot_net_area_only_when_present_and_never_exceeds_gross():
    cap = p.ZoneCap(du_per_acre=Decimal(10), density_on_net_area=True)

    def homes(area, net=None):
        return p.homes_on(area, CFG, cap=cap, net_area_sqft=net)

    assert homes(20_000) == 4  # gross: 4.6 homes
    assert homes(20_000, 15_000) == 0  # net: 3.4
    assert homes(20_000, "unknown") == 4
    assert homes(15_000, 180_000) == 0  # a net figure over gross cannot relax the limit
    assert homes(20_000, 0) == 0


def test_a_missing_or_zero_value_is_no_price_not_zero():
    for facts in (None, {}, {"assessor": {}}, {"assessor": {"total_value": None}}, {"assessor": {"total_value": 0}}):
        got = p.price_per_home(5000, facts, CFG)
        assert got.quote is None and got.per_home is None and got.homes == 4


def test_the_quote_carries_its_source_and_as_of_date():
    got = p.price_per_home(5000, ROLL, CFG, county_as_of="RLIS 2026_08 release")
    assert got.quote is not None
    assert got.quote.source == "County real market value"
    assert got.quote.as_of == "RLIS 2026_08 release"
    assert got.quote.amount == 360_000


def test_a_second_source_slots_in_ahead_of_the_county_roll():
    feed = p.PriceSource(
        name="Paid feed", amount_path=("price_feed", "price"), as_of_path=("price_feed", "as_of"), basis="vendor AVM"
    )
    facts = {**ROLL, "price_feed": {"price": 500_000, "as_of": "2026-12-01"}}
    got = p.price_per_home(5000, facts, CFG, sources=(feed, *p.PRICE_SOURCES))
    assert got.quote is not None and got.quote.source == "Paid feed" and got.quote.as_of == "2026-12-01"
    assert got.per_home == Decimal(125_000)
    # The feed has nothing on a lot -> the roll answers, under its own name.
    other = p.price_per_home(5000, ROLL, CFG, sources=(feed, *p.PRICE_SOURCES))
    assert other.quote is not None and other.quote.source == "County real market value"


def test_the_real_rules_state_caps_for_a_known_zone():
    from flats.encode.load import load_trusted
    from flats.rules.resolver import RuleSet

    layers = load_trusted(strict=False).layers
    caps = p.zone_caps(RuleSet(layers), layers)
    assert len(caps) > 50
    assert caps[("or/clackamas/happy-valley", "R5")].du_per_acre == Decimal(25)
    assert caps[("or/clackamas/estacada", caps_zone("or/clackamas/estacada", caps))].unit_lot_sqft is not None
    assert any(cap.max_units is not None for cap in caps.values())
    assert any(cap.density_on_net_area for cap in caps.values())


def caps_zone(layer: str, caps: dict) -> str:
    return next(z for (lid, z), c in caps.items() if lid == layer and c.unit_lot_sqft is not None)


def test_the_larger_of_the_county_value_and_a_floor_is_the_price():
    """FOLLOWUPS 620: 2830 NE 111th's county value was $384,500 and the page showed nearby
    sales' $219,132; 8707 SE 92nd sold for $400,000 and the page showed the county's $175,936."""
    floors = (p.NEARBY_LAND_SALES, p.RECENT_SALE)

    def quote(county=None, near=None, sale=None):
        facts = {"assessor": {"total_value": county}, "nearby_sales": {"amount": near, "as_of": "2026-05"},
                 "recent_sale": {"amount": sale, "month": "2025-11"}}
        return p.quote_for(facts, county_as_of="county copy", floors=floors)

    assert (quote(384_500, 219_132).amount, quote(384_500, 219_132).source) == (384_500, "County real market value")
    got = quote(40_000, near=800_000)
    assert (got.amount, got.source, got.as_of) == (800_000, "Nearby land sales", "2026-05")
    got = quote(175_936, sale=400_000)
    assert (got.amount, got.source, got.as_of) == (400_000, "Recent sale of this lot", "2025-11")
    assert quote(300_000, near=500_000, sale=450_000).source == "Nearby land sales"
    assert quote(500_000, sale=450_000).source == quote(450_000, sale=450_000).source == "County real market value"
    # A lot the county does not value is priced by what it sold for; with nothing held, no price.
    assert quote(0, sale=90_000).amount == 90_000 and quote() is None
    # Not asked for, not used.
    assert p.quote_for({"assessor": {"total_value": 1}, "recent_sale": {"amount": 9}}).amount == 1


def test_a_sale_is_recent_for_two_years_before_the_county_copy():
    assert CFG.recent_sale_months == 24
    assert p.sale_since(date(2026, 10, 1), 24) == "202410"
    assert p.sale_since(date(2026, 1, 31), 24) == "202401"
    assert p.sale_since(date(2026, 1, 31), 1) == "202512"
