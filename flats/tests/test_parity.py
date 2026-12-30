"""State parity: a quadplex lot minimum no stricter than the zone's detached one.

OAR 660-046-0220(2)(a)(B), in force 2027-01-01 (or/660/660-046-0220.txt#L8,L11,L17):
a Large City's minimum lot size for a quadplex "may be no greater than" its
minimum for a detached single-unit dwelling. The ceiling is each zone's own
detached row (``detached_min_lot_sqft``), so the rule lives on the state layer
as a ``parity:`` item and the resolver clips after every layer has spoken.

What must hold:
- a clip lands on the zone's detached figure, with its citation, and keeps the
  city's own figure as the shadowed one;
- nothing is clipped where the detached row is unread, on county land, on a
  non-residential zone, under the split-plat (unit_lots) path, or where the
  detached figure is not smaller;
- the loader refuses a pair that is not two minimums, or an item with no quote.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

from flats.rules.loader import _parse_parity, amendments_in_force, law_in_force, load_rules
from flats.rules.resolver import RuleSet

OC = "or/clackamas/oregon-city"
STATE = "or"


@lru_cache(maxsize=1)
def _layers():
    return load_rules()


def _rs(layers=None) -> RuleSet:
    return RuleSet(dict(layers or _layers()))


def test_the_state_layer_states_the_rule_with_its_2027_quote() -> None:
    (rule,) = _layers()[STATE].parity
    assert (rule.field, rule.ceiling) == ("min_lot_sqft", "detached_min_lot_sqft")
    assert rule.large_city_only and rule.residential_use_only
    assert rule.kinds == ("city",)
    assert rule.unless == ("unit_lots",)
    assert rule.prov.quote == "or/660/660-046-0220.txt#L8,L11,L17"


def test_a_large_city_zone_is_clipped_to_its_detached_row() -> None:
    r = _rs().resolve(OC, "R-6").values["min_lot_sqft"]
    assert r.value == 6000
    assert r.preempted and r.shadowed == 7000
    # The figure is the zone's detached row, so it cites that row.
    assert r.prov.quote == "or/clackamas/oregon-city/17.zoning.txt#L4112-L4117"
    assert r.layer == OC


def test_the_rule_waits_for_new_years_day() -> None:
    """Merged early or not, a screen of 2026 keeps the city's own 7,000."""
    before = law_in_force(_layers(), date(2026, 12, 31))
    after = law_in_force(_layers(), date(2027, 1, 1))
    assert before[STATE].parity == ()
    assert _rs(before).resolve(OC, "R-6").values["min_lot_sqft"].value == 7000
    assert _rs(after).resolve(OC, "R-6").values["min_lot_sqft"].value == 6000
    # The run key tells the two runs apart, so a cache is not replayed.
    label = "or:parity:min_lot_sqft:2027-01-01"
    assert label in amendments_in_force(after)
    assert label not in amendments_in_force(before)


def test_the_split_plat_path_is_not_clipped() -> None:
    plain = _rs().resolve(OC, "R-6").values["min_lot_sqft"]
    split = _rs().resolve(OC, "R-6", ["unit_lots"]).values["min_lot_sqft"]
    assert split.shadowed != 7000 or not split.preempted
    assert split.prov.quote != plain.prov.quote


def test_no_detached_row_means_no_clip() -> None:
    layers = dict(_layers())
    oc = layers[OC]
    r6 = oc.zones["R-6"]
    values = {k: v for k, v in r6.values.items() if k != "detached_min_lot_sqft"}
    layers[OC] = oc.model_copy(
        update={"zones": {**oc.zones, "R-6": r6.model_copy(update={"values": values})}}
    )
    r = _rs(layers).resolve(OC, "R-6").values["min_lot_sqft"]
    assert r.value == 7000
    assert r.shadowed is None


def test_a_city_that_is_not_large_is_not_clipped() -> None:
    layers = dict(_layers())
    layers[OC] = layers[OC].model_copy(update={"large_city": False})
    assert _rs(layers).resolve(OC, "R-6").values["min_lot_sqft"].value == 7000


def test_county_land_is_held_off() -> None:
    layers = dict(_layers())
    layers[OC] = layers[OC].model_copy(update={"kind": "unincorporated"})
    assert _rs(layers).resolve(OC, "R-6").values["min_lot_sqft"].value == 7000


def test_a_detached_figure_no_smaller_moves_nothing() -> None:
    layers = dict(_layers())
    oc = layers[OC]
    r6 = oc.zones["R-6"]
    det = r6.values["detached_min_lot_sqft"]
    values = {**r6.values, "detached_min_lot_sqft": det.model_copy(update={"value": 7000})}
    layers[OC] = oc.model_copy(
        update={"zones": {**oc.zones, "R-6": r6.model_copy(update={"values": values})}}
    )
    r = _rs(layers).resolve(OC, "R-6").values["min_lot_sqft"]
    assert r.value == 7000
    assert not r.preempted


def test_every_clip_is_a_reduction_to_a_cited_detached_row() -> None:
    rs = _rs()
    clipped = 0
    for lid, layer in _layers().items():
        for zone in layer.zones:
            res = rs.resolve(lid, zone)
            v = res.values.get("min_lot_sqft")
            det = res.values.get("detached_min_lot_sqft")
            if det is None or v is None or v.shadowed is None:
                continue
            if v.value != det.value:
                continue
            clipped += 1
            assert v.value < v.shadowed
            assert v.prov.quote == det.prov.quote
    # 25 base zones in 8 cities plus Sherwood's PUD borrowers (2026-12-12).
    assert clipped >= 25


def test_the_loader_refuses_a_floor_paired_with_a_cap() -> None:
    problems: list[str] = []
    out = _parse_parity(
        [{"field": "min_lot_sqft", "ceiling": "max_height_ft", "quote": "x#L1"}],
        {"cite": "c", "url": "https://example.org", "retrieved": "2026-12-12"},
        where="t",
        problems=problems,
    )
    assert out == () and problems


def test_the_loader_refuses_an_item_with_no_quote() -> None:
    problems: list[str] = []
    out = _parse_parity(
        [{"field": "min_lot_sqft", "ceiling": "detached_min_lot_sqft"}],
        {"cite": "c", "url": "https://example.org", "retrieved": "2026-12-12"},
        where="t",
        problems=problems,
    )
    assert out == () and any("quote" in p for p in problems)


def test_the_2027_texts_are_not_merged_before_their_day() -> None:
    """The lock on the release itself. The lot-size cap waits for its date by
    :attr:`Parity.effective`, but the state texts, their cites and Estacada's
    stream flag switch on with the merge. The gate a push to main needs runs
    this file, so before 2027-01-01 in Oregon it stops the push. The real day
    is asked, not ``FLATS_LAW_ON``. Steph 2026-12-12: "switch on 2027-01-01".
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo("America/Los_Angeles")).date()
    assert today >= date(2027, 1, 1), (
        "expected before New Year: this branch holds the state law of 2027-01-01 (FOLLOWUPS 249); "
        "do not push it to main or deploy it until then"
    )
