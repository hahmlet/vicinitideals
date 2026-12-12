"""A lot needing a city Willamette Greenway permit is YELLOW, never RED on that
alone and never GREEN (Steph 2026-12-12, Duet batch 1 Q1.2, answer B: "both
yellow for a closer look, matching the Clackamas greenway answer").

rulings.yaml 2026-12-12-greenway-permit-yellow-oregon-city and
2026-12-12-greenway-permit-yellow-milwaukie. Oregon City's WRG (OCMC 17.48)
closed the fourplex until then, so its lots were RED; Milwaukie's WG (MMC
19.401.3) opened GREEN with CLEAR-OBJECTIVE inside the UGB. Both are now the
RESOURCE-PERMIT flag of :mod:`flats.rules.resource_overlays`, screened end to
end here on the same lot with the greenway on and off.
"""

from __future__ import annotations

import pytest

from flats.encode.load import load_trusted
from flats.score import flags as flag_plan
from flats.tests.test_oregon_city_thimble_creek import _r5_lot, _screen

pytestmark = pytest.mark.unit

#: Far from every Oregon City drawn area, so only the greenway moves.
FAR = (-3000.0, -3000.0)


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def _permits(s) -> set[str]:
    return {f.key.split(flag_plan.SEP)[-1] for f in s.signed.flags if f.code == "RESOURCE-PERMIT"}


def _far_oc(greenway: bool) -> dict[str, object]:
    from flats.geom.drawn import load_area
    from flats.tests.test_oregon_city_thimble_creek import FILE

    minx, miny, _, _ = load_area(FILE).bounds
    r = _r5_lot(minx + FAR[0], miny + FAR[1])
    r["ovl_oregon_city_greenway"] = greenway
    return r


def test_an_oregon_city_lot_in_the_greenway_is_yellow_not_red(corpus) -> None:
    _, clear = _screen(corpus, _far_oc(False))
    assert clear.signed.colour is flag_plan.Colour.green  # the guard lot

    lot, held = _screen(corpus, _far_oc(True))
    assert lot.observed["willamette_greenway_zone"] is True
    assert lot.facts.resource_permits == ("oregon_city_greenway",)
    # RED on the use rule until 2026-12-12; a closer look now.
    assert held.rules.get("quadplex_allowed") is True
    assert held.signed.colour is flag_plan.Colour.yellow
    assert _permits(held) == {"oregon_city_greenway"}


def test_a_milwaukie_green_in_the_greenway_drops_to_yellow() -> None:
    """MMC 19.401.3 makes the fourplex a conditional use in the WG Zone, which
    ORS 197A.400 opens GREEN with CLEAR-OBJECTIVE inside the UGB (the
    milwaukie.yaml variant pair; the rule is unchanged). The greenway's own
    flag now holds that lot YELLOW; the guard lot, the same lot off the
    greenway, stays GREEN."""
    from flats.tests.test_clear_objective import CU, facts, run, rules

    held_use = rules(quadplex_allowed=False, relief=CU)
    guard = run(facts(), held_use)
    assert guard.colour is flag_plan.Colour.green
    assert [f.code for f in guard.flags if f.code == "CLEAR-OBJECTIVE"]

    got = run(facts(resource_permits=("milwaukie_greenway",)), held_use)
    assert got.colour is flag_plan.Colour.yellow
    assert {f.code for f in got.flags} >= {"CLEAR-OBJECTIVE", "RESOURCE-PERMIT"}
    assert _permits_of(got) == {"milwaukie_greenway"}


def _permits_of(result) -> set[str]:
    return {f.key.split(flag_plan.SEP)[-1] for f in result.flags if f.code == "RESOURCE-PERMIT"}


def test_milwaukie_s_greenway_closes_no_unit_lot_path(corpus) -> None:
    """R-MD/R-HD keep their conditional-use pair (ORS 197A.400 clears it
    inside the UGB). The DMU and GMU unit-lot paths the greenway closed by
    right until 2026-12-12 stay open on it: a lot red only on the greenway
    is the flag's YELLOW, as in Oregon City (coordinator reading of Steph's
    "both yellow")."""
    for zone in ("R-MD", "R-HD"):
        got = corpus.resolve("or/clackamas/milwaukie", zone, conditions=["willamette_greenway_zone"])
        assert got.get("quadplex_allowed") is False
    gmu = corpus.resolve(
        "or/clackamas/milwaukie", "GMU", conditions=["unit_lots", "willamette_greenway_zone"]
    )
    assert gmu.get("quadplex_allowed") is True
    dmu = corpus.resolve(
        "or/clackamas/milwaukie",
        "DMU",
        conditions=["unit_lots", "inside_mapped_use_area", "willamette_greenway_zone"],
    )
    assert dmu.get("quadplex_allowed") is True


def test_a_milwaukie_lot_red_only_on_the_greenway_is_yellow_and_red_on_fit_stays_red() -> None:
    from flats.score.screen import USE_PROHIBITED
    from flats.tests.test_clear_objective import facts, run, rules

    on_greenway = facts(resource_permits=("milwaukie_greenway",))
    # Before 2026-12-12 the variant closed the use: RED on that alone.
    before = run(on_greenway, rules(quadplex_allowed=False))
    assert before.colour is flag_plan.Colour.red
    assert USE_PROHIBITED in before.reasons
    # Now the use is open and the greenway permit holds the lot YELLOW.
    got = run(on_greenway, rules(quadplex_allowed=True))
    assert got.colour is flag_plan.Colour.yellow
    assert _permits_of(got) == {"milwaukie_greenway"}
    # A lot that misses a measured standard stays RED, greenway or not.
    short = run(facts(lot_sqft=2000, resource_permits=("milwaukie_greenway",)), rules(min_lot_sqft=7000))
    assert short.colour is flag_plan.Colour.red
