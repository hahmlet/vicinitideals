"""A lot still RED is asked once more what its RED rests on (FOLLOWUPS 641,
:mod:`flats.ingest.red_reread`).

A reader found 7 of 31 lots a release turned RED that ought to be YELLOW. What
must hold of each answer here: it is asked of a RED lot only, a plan found on
what nobody has settled is YELLOW and never GREEN, and a lot RED every way
stays RED.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit.frontage import bends_are_joined, joined_chains, street_chains
from flats.geom.edges import Tier
from flats.ingest import held_plan
from flats.ingest import quadfit as q
from flats.ingest import red_reread as rr
from flats.score import relief, slack
from flats.score.flags import Colour
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_round2_rulings import F, R, S, _edges

pytestmark = pytest.mark.unit

#: 31023 SW Sandy Ct, Wilsonville (31W24CB04200): one street, bending at its
#: south end, 76 ft of it and then 23 ft.
SANDY = [
    (7619667.32, 602060.72, 7619546.89, 602058.78, S),
    (7619546.89, 602058.78, 7619540.73, 602140.85, R),
    (7619540.73, 602140.85, 7619672.10, 602154.44, S),
    (7619672.10, 602154.44, 7619679.62, 602078.79, F),
    (7619679.62, 602078.79, 7619676.24, 602069.01, F),
    (7619676.24, 602069.01, 7619667.32, 602060.72, F),
]
#: 32475 SW Estates Post Rd's kind: streets at both ends that never touch.
THROUGH = [(0, 0, 80, 0, F), (80, 0, 80, 120, S), (80, 120, 0, 120, F), (0, 120, 0, 0, S)]


# --- a street that bends ---------------------------------------------------------


def test_the_touching_pieces_of_a_street_line_are_read_as_one() -> None:
    edges = _edges(SANDY, (95.68, 42.91))
    assert len(street_chains(edges)) == 2
    (one,) = joined_chains(edges)
    assert sum(e.length_ft for e in one) == pytest.approx(98.5, abs=0.2)


def test_streets_that_do_not_touch_stay_two() -> None:
    edges = _edges(THROUGH, (0.0,))
    assert len(joined_chains(edges)) == len(street_chains(edges))


def test_a_lot_shown_to_be_a_corner_is_no_bend(green) -> None:  # noqa: F811
    edges = _edges(SANDY, (95.68, 42.91))
    for corner, bend in ((None, True), (False, True), (True, False)):
        lot = dataclasses.replace(green.lot, edges=edges, observed={**green.lot.observed, "corner_lot": corner})
        assert rr.bends(dataclasses.replace(green, lot=lot, street_edges=None)) is bend


# --- who is asked, and what may take a RED's place -----------------------------------


def _never(*a, **k):
    pytest.fail("asked")


def _ask(s, lot, again, *, first=lambda here, design: None, held=_never):
    return rr.checked(s, lot, s.design, first=first, again=again, silent_held=held)


def _two(green):  # noqa: F811
    """The lot with a second reading of the lane beside it, the worse kept."""
    other = dataclasses.replace(green.lot, edges=dataclasses.replace(green.lot.edges))
    return dataclasses.replace(green.lot, second=other, second_better=False), other


def _own(s):
    """``s`` fitted on ground cut from its own reading's lines, as the scan's is."""
    return dataclasses.replace(s, envelope=dataclasses.replace(s.envelope, source="flats"))


def test_no_green_and_no_yellow_is_asked(green) -> None:  # noqa: F811
    lot, _ = _two(green)
    yellow = held_plan.held_over(green, _red(green), "a doubt")
    assert yellow.signed.colour is Colour.yellow
    for s in (green, yellow):
        assert _ask(s, lot, _never) is s


def test_a_lot_red_on_one_reading_of_a_private_lane_is_yellow_never_green(green) -> None:  # noqa: F811
    """1600 SE Waverly Dr, Milwaukie (11E26DB00500): its lines miss a width with
    the lane not a street, and fit with it one."""
    lot, other = _two(green)
    red = _red(green)
    asked = []

    def again(here, design):
        assert here.second is None
        asked.append(here is other)
        return _own(green) if here is not other else red

    out = _ask(red, lot, again)
    assert out.signed.colour is Colour.yellow and out.screening.colour is Colour.yellow
    (flag,) = [f for f in out.signed.flags if f.code == held_plan.UNSETTLED]
    assert rr.LANE_DOUBT in flag.source
    assert out.foundation[rr.KEY]["look"] == "one reading of a lane" and asked == [False]


def test_a_lot_red_on_both_readings_stays_red(green) -> None:  # noqa: F811
    lot, _ = _two(green)
    red = _red(green)
    asked = []
    out = _ask(red, lot, lambda here, design: asked.append(here) or red)
    assert out is red and len(asked) == 2


def test_a_reading_that_misses_what_no_plan_answers_is_not_searched(green) -> None:  # noqa: F811
    lot, other = _two(green)
    red = _red(green)
    small = dataclasses.replace(red, forms={}, signed=dataclasses.replace(
        red.signed, binds=(dataclasses.replace(red.signed.binds[0], check="min_lot_area_sqft"),)))
    asked = []
    out = _ask(red, lot, lambda here, design: asked.append(here is other) or red,
               first=lambda here, design: small if here is not other else red)
    assert out is red and asked == [True]


def test_a_reading_with_a_rule_of_its_own_is_not_asked(green) -> None:  # noqa: F811
    red = _red(green)
    lot, other = _two(green)
    for over in (
        {"second": None}, {"second_better": True}, {"strip_reading": "closed"},
        {"second": dataclasses.replace(other, facts=dataclasses.replace(other.facts, limited_way="east"))},
    ):
        assert _ask(red, dataclasses.replace(lot, **over), _never) is red


def test_a_reading_fitted_on_the_other_readings_ground_is_no_answer(green) -> None:  # noqa: F811
    lot, _ = _two(green)
    red = _red(green)
    assert green.envelope.source == "quadfit"
    assert _ask(red, lot, lambda here, design: green) is red


# --- the side yard behind a sideways plan --------------------------------------------


def test_a_court_may_be_short_by_two_yards_or_twenty_feet(green, monkeypatch) -> None:  # noqa: F811
    """1N231AC00122, Hillsboro: 17.5 ft short with a 6 ft side yard, and it fits."""
    monkeypatch.setattr(rr, "side_yard_mode", lambda rules: "lane_and_court")
    monkeypatch.setattr(rr, "_live", lambda s, checks: True)
    red = _red(green)
    lot = dataclasses.replace(green.lot, edges=_edges(THROUGH, (0.0,)))
    lot = dataclasses.replace(lot, edges=dataclasses.replace(lot.edges, tier=Tier.clean))
    for yard, feet, asked in ((6.0, 17.5, True), (6.0, 20.5, False), (15.0, 29.0, True), (15.0, 31.0, False), (0.0, 1.0, False)):
        monkeypatch.setattr(rr, "_side_yard_clearance_ft", lambda rules, y=yard: y)
        bind = dataclasses.replace(red.signed.binds[0], check="fit_ft", shortfall=feet)
        s = dataclasses.replace(red, signed=dataclasses.replace(red.signed, binds=(bind,)))
        assert rr.side_yard_short(s, lot) is asked, (yard, feet)


@pytest.fixture
def short(monkeypatch):
    monkeypatch.setattr(rr, "side_yard_short", lambda s, lot: True)

    def stated(mode, used=1):
        monkeypatch.setattr(rr, "side_yard_stated_mode", lambda rules: mode)
        monkeypatch.setattr(rr, "yards_used", lambda s: used)

    return stated


def _fits(s):
    return dataclasses.replace(s, drawing={**s.drawing, "fits": True})


def test_the_side_yard_behind_is_yellow_where_the_code_is_silent(green, short) -> None:  # noqa: F811
    """8535 SW Miami, 31023 SW Sandy Ct (Wilsonville), 850 Nicole Ct (West Linn),
    12052 McCord Heights Ct (Oregon City): silent codes all four."""
    short("none")
    red, seen = _red(green), []

    def again(here, design):
        seen.append(here.side_yard_behind)
        return _fits(green)

    def held(found, s):
        return held_plan.held_over(found, s, "the side yard")

    out = _ask(red, green.lot, again, first=again, held=held)
    assert out.signed.colour is Colour.yellow and seen == [True, True]
    assert out.foundation[rr.KEY]["look"] == "side yard behind"
    # A hold that leaves it GREEN is refused, and so is a plan in two side yards
    # or one whose yards cannot be told.
    assert _ask(red, green.lot, again, first=again, held=lambda found, s: found) is red
    for used in (2, None):
        short("none", used)
        assert _ask(red, green.lot, again, first=again, held=held) is red


def test_a_code_that_allows_it_outright_is_measured_as_written(green, short) -> None:  # noqa: F811
    short("lane_and_court", 2)
    fits = lambda here, design: _fits(green)  # noqa: E731
    out = _ask(_red(green), green.lot, fits, first=fits)
    assert out.signed.colour is Colour.green and out.foundation[rr.KEY]["look"] == "side yard behind"


def test_the_whole_screen_is_not_run_where_the_yard_does_not_answer_the_miss(green, short) -> None:  # noqa: F811
    short("none")
    red = _red(green)
    still = dataclasses.replace(
        red, signed=dataclasses.replace(red.signed, binds=(dataclasses.replace(red.signed.binds[0], check=rr.FIT),))
    )
    assert _ask(red, green.lot, _never, first=lambda here, design: still) is red


def test_a_bend_is_joined_only_while_its_own_look_runs(green, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(rr, "bends", lambda s: True)
    monkeypatch.setattr(rr, "_live", lambda s, checks: checks is rr.CAPS)
    seen = []

    def again(here, design):
        seen.append(bends_are_joined())
        return _fits(green)

    out = _ask(_red(green), green.lot, again)
    assert seen == [True] and not bends_are_joined()
    assert out.signed.colour is Colour.yellow
    (flag,) = [f for f in out.signed.flags if f.code == held_plan.UNSETTLED]
    assert rr.BEND_DOUBT in flag.source


# --- a real lot, as the scan screens it ------------------------------------------------


def test_850_nicole_ct_west_linn_is_yellow_on_the_side_yard_behind(monkeypatch) -> None:
    """21E34DC02300, R-7: the plan stood sideways was 7 ft short of its court, and
    RED, with a 7.5 ft side yard behind it West Linn's code says nothing about."""
    row = json.loads((Path(__file__).parent / "fixtures" / "red_reread_lots.json").read_text(encoding="utf-8"))
    row = row["lots"]["21E34DC02300"]
    row = {k: bytes.fromhex(v["hex"]) if isinstance(v, dict) else v for k, v in row.items()}
    monkeypatch.setattr(q, "_WORKER", {
        "rules": load_trusted(strict=False).rules, "corridors": (), "designs": load_catalog().active(),
        "policy": slack.load_policy(), "relief": relief.load_policy(), "step_deg": 1.0,
    })
    (out,) = q._work_chunk([dict(row)])
    assert out["colour"] == "yellow" and "SIDE-YARD-PARKING-SILENT" in str(out["flags"])
    assert json.loads(out["foundation_cap"])[rr.KEY] == {"look": "side yard behind", "first_failed": ["fit_ft"]}
    monkeypatch.setattr(rr, "checked", lambda s, *a, **k: s)
    (was,) = q._work_chunk([dict(row)])
    assert was["colour"] == "red" and "fit_ft" in str(was["failing"])
