"""The planted parking strip against OAR 660-046-0220(2)(e)(E) (2026-12-05).

A Large City "must apply the same off-street parking surfacing, dimensional,
landscaping, access, and circulation standards that apply to single-family
detached dwellings in the same zone" (or/660/660-046-0220.txt#L79-L80).
Steph held strips as a yellow question (2026-10-04) because that rule might
strike them. Read per city (coordinator call
2026-12-05-oar-strip-same-as-house):

- Oregon City, West Linn and Wood Village (2026-12-13) exempt the detached house from the chapter that
  sets the strip but not the quadplex. In a zone that permits the house the
  state rule strikes the strip: ``exempt: true``.
- Where the zone allows no new detached house or is zoned primarily
  commercial, the land is not "zoned for residential use" (ORS
  197A.420(1)(j), post-2027 world) and the rule cannot reach it: the strip
  stands (``parking_lot_line_buffer_binds``) and a plan that misses only by
  it is a miss, not a question.
- Washington County unincorporated, Hillsboro, Tualatin and Gladstone: Steph
  ruled the strip designed into the plan (2026-12-05-planted-strip-designed-in-*):
  ``parking_lot_line_buffer_binds`` in the place's defaults.
- Everywhere else the question stays open and the flag stands.
"""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("shapely")

from flats.score import flags as fp  # noqa: E402
from flats.score.screen import PARKING_STRIP_UNCONFIRMED, STRIP_FIELD  # noqa: E402
from flats.tests.test_strip_question import (  # noqa: E402
    CODE,
    Undecided,
    corpus,  # noqa: F401 - fixture
    pod,  # noqa: F401 - fixture
    screened,
)

pytestmark = pytest.mark.unit

BINDS = "parking_lot_line_buffer_binds"


@pytest.mark.parametrize("zone", ["R-10", "R-8", "R-6", "R-5", "R-3.5"])
def test_oregon_city_house_zones_drop_the_strip(corpus, zone) -> None:  # noqa: F811
    got = corpus.resolve("or/clackamas/oregon-city", zone)
    assert got.get(STRIP_FIELD) is None
    assert STRIP_FIELD in got.exempted


@pytest.mark.parametrize("zone", ["R-40", "R-20", "R-15", "R-10", "R-7", "R-5", "R-4.5", "R-3", "R-2.1"])
def test_west_linn_house_zones_drop_the_strip(corpus, zone) -> None:  # noqa: F811
    got = corpus.resolve("or/clackamas/west-linn", zone)
    assert got.get(STRIP_FIELD) is None
    assert STRIP_FIELD in got.exempted


@pytest.mark.parametrize("zone", ["LR 7.5", "LR 12", "MR 2", "MR 4"])
def test_wood_village_house_zones_drop_the_strip(corpus, zone) -> None:  # noqa: F811
    # Coordinator call 2026-12-13-oar-strip-same-as-house-wood-village: WVDC
    # 350.065(A) leaves the house's parking to 350.055, so the Table 350-2
    # strip falls to the state rule in every zone that permits the house.
    got = corpus.resolve("or/multnomah/wood-village", zone)
    assert got.get(STRIP_FIELD) is None
    assert STRIP_FIELD in got.exempted


def test_wood_village_town_center_keeps_the_strip(corpus) -> None:  # noqa: F811
    # TC is `like: MR 2`; it must not inherit MR 2's override. Not zoned for
    # residential use, so the strip stands and binds.
    got = corpus.resolve("or/multnomah/wood-village", "TC")
    assert got.get(STRIP_FIELD) == 5
    assert got.get(BINDS) is True


@pytest.mark.parametrize(
    "juris, zone",
    [
        ("oregon-city", "MUC-1"),
        ("oregon-city", "MUC-2"),
        ("oregon-city", "MUD"),
        ("oregon-city", "C"),
        ("_unincorporated", "MR1"),
        ("_unincorporated", "MR2"),
        ("_unincorporated", "HDR"),
        ("_unincorporated", "RCHDR"),
        ("_unincorporated", "C3"),
        ("_unincorporated", "CC"),
        ("_unincorporated", "OC"),
        ("_unincorporated", "RCC"),
    ],
)
def test_the_strip_stands_where_the_oar_cannot_reach(corpus, juris, zone) -> None:  # noqa: F811
    got = corpus.resolve(f"or/clackamas/{juris}", zone)
    assert got.get(STRIP_FIELD) == 5
    assert got.get(BINDS) is True


@pytest.mark.parametrize(
    "juris, zone",
    [
        ("oregon-city", "R-2"),  # no detached house, but the 10 ft variant is applied coarsely
        ("west-linn", "MU"),
    ],
)
def test_the_question_stays_open_elsewhere(corpus, juris, zone) -> None:  # noqa: F811
    got = corpus.resolve(f"or/clackamas/{juris}", zone)
    assert got.get(BINDS) is None


class _Binding:
    """``rules`` with the strip stated to bind in every zone that has one."""

    def __init__(self, rules) -> None:
        self._rules = rules

    def resolve(self, *args, **kwargs):
        got = self._rules.resolve(*args, **kwargs)
        strip = got.values.get(STRIP_FIELD)
        if strip is None:
            return got
        values = dict(got.values)
        values[BINDS] = dataclasses.replace(strip, value=True)
        return dataclasses.replace(got, values=values)

    def __getattr__(self, name):
        return getattr(self._rules, name)


def test_a_binding_strip_is_a_miss_not_a_question(corpus, pod) -> None:  # noqa: F811
    # The fixture lot test_strip_question holds yellow on the strip alone.
    s = screened(_Binding(corpus), pod, 70, 125)
    assert not s.facts.strip_waived
    assert PARKING_STRIP_UNCONFIRMED not in s.signed.reasons
    assert CODE not in [f.code for f in s.signed.flags]
    assert s.signed.binds
    assert fp.colour(s.signed.binds, s.signed.flags) is fp.Colour.red


@pytest.mark.parametrize(
    "juris, zone, width",
    [
        ("or/washington/_unincorporated", "R-5", 5),
        ("or/washington/_unincorporated", "R-9", 5),
        ("or/washington/_unincorporated", "R-24", 5),
        ("or/washington/_unincorporated", "CCMU", 5),
        ("or/washington/hillsboro", "R-7", 4),
        ("or/washington/hillsboro", "MR-1", 4),
        ("or/clackamas/tualatin", "RL", 5),
        ("or/clackamas/tualatin", "RML", 5),
        ("or/clackamas/gladstone", "R7.2", 5),
        ("or/clackamas/gladstone", "R5", 5),
    ],
)
def test_the_strip_is_designed_in_where_steph_ruled_it(corpus, juris, zone, width) -> None:  # noqa: F811
    # Steph 2026-12-05 (rulings.yaml 2026-12-05-planted-strip-designed-in-*):
    # "Can we not design in the strip so that in those areas, we have a
    # stripped parking lot?" The strip stands at the code's printed width.
    got = corpus.resolve(juris, zone)
    assert got.get(STRIP_FIELD) == width
    assert got.get(BINDS) is True


def test_the_designed_in_rulings_name_where_they_are_encoded() -> None:
    import yaml

    root = __import__("pathlib").Path(__file__).resolve().parents[1] / "config"
    rulings = {r["id"]: r for r in yaml.safe_load((root / "rulings.yaml").read_text(encoding="utf-8"))}
    for place, path in [
        ("unincorporated", "or/washington/_unincorporated.yaml"),
        ("hillsboro", "or/washington/hillsboro.yaml"),
        ("tualatin", "or/clackamas/tualatin.yaml"),
        ("gladstone", "or/clackamas/gladstone.yaml"),
    ]:
        r = rulings[f"2026-12-05-planted-strip-designed-in-{place}"]
        assert f"flats/config/jurisdictions/{path}" in r["encoded_in"]
        text = (root / "jurisdictions" / path).read_text(encoding="utf-8")
        assert f"2026-12-05-planted-strip-designed-in-{place}" in text


def test_gladstone_strip_keeps_the_court_off_and_not_the_lane(corpus) -> None:  # noqa: F811
    # 17.48.040(2)(e) sets back "Parking spaces along the outer boundaries of
    # a parking lot" (gladstone/17.48/17.48.040.txt#L49): the lane may use the
    # whole side setback, the court only what the five feet leave.
    from flats.score.paper import side_yard_court_overlap_ft, side_yard_lane_overlap_ft, strip_reaches_lane

    got = corpus.resolve("or/clackamas/gladstone", "R7.2")
    assert got.get("parking_lot_line_buffer_lane") is False
    assert not strip_reaches_lane(got)
    assert side_yard_lane_overlap_ft(got, 12.0) == 7.5
    assert side_yard_court_overlap_ft(got, 20.0, lane_ft=12.0) == 2.5


@pytest.mark.parametrize(
    "juris, zone",
    [
        ("or/washington/_unincorporated", "R-5"),  # 407-6.4 "including access roads"
        ("or/clackamas/tualatin", "RL"),  # 73C.210(3) "vehicular circulation areas"
        ("or/washington/hillsboro", "R-7"),  # perimeter of the parking area, read to the drive (conservative)
    ],
)
def test_elsewhere_the_strip_keeps_the_lane_off_too(corpus, juris, zone) -> None:  # noqa: F811
    from flats.score import paper

    got = corpus.resolve(juris, zone)
    assert paper.strip_reaches_lane(got)
    # The lane gets only what the strip leaves of the side setback, as the court does.
    assert paper.side_yard_lane_overlap_ft(got, 12.0) == min(12.0, paper._side_yard_clearance_ft(got))
    assert paper._side_yard_clearance_ft(got, lane=True) == paper._side_yard_clearance_ft(got)


def test_gladstone_designed_in_strip_turns_the_held_lot_red(corpus, pod) -> None:  # noqa: F811
    # The fixture lot test_strip_question holds yellow while the strip is a
    # question; with the strip designed in it is the miss it always was.
    held = screened(Undecided(corpus), pod, 70, 125)
    assert held.facts.strip_waived
    s = screened(corpus, pod, 70, 125)
    assert not s.facts.strip_waived
    assert CODE not in [f.code for f in s.signed.flags]
    assert [b.check for b in s.signed.binds] == ["fit_ft"]
    assert fp.colour(s.signed.binds, s.signed.flags) is fp.Colour.red


def test_gladstone_lane_may_use_the_side_setback(corpus, pod) -> None:  # noqa: F811
    # 58 ft wide: the lane fits only in the side setback, which the
    # spaces-only strip leaves it. Never GREEN on that alone: the driveway
    # floor (PWDS 5.0070(D)(5), 8 or 11 ft) still asks a closer look.
    s = screened(corpus, pod, 58, 135)
    assert s.signed.binds == ()
    assert fp.colour(s.signed.binds, s.signed.flags) is not fp.Colour.green
    assert "ACCESS-DRIVEWAY-LOT-LINE" in [f.code for f in s.signed.flags]

    class LaneReached(Undecided):
        DROP = ("parking_lot_line_buffer_lane",)

    kept = screened(LaneReached(corpus), pod, 58, 135)
    assert [b.check for b in kept.signed.binds] == ["fit_ft"]
