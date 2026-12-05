"""The planted parking strip against OAR 660-046-0220(2)(e)(E) (2026-12-05).

A Large City "must apply the same off-street parking surfacing, dimensional,
landscaping, access, and circulation standards that apply to single-family
detached dwellings in the same zone" (or/660/660-046-0220.txt#L79-L80).
Steph held strips as a yellow question (2026-10-04) because that rule might
strike them. Read per city (coordinator call
2026-12-05-oar-strip-same-as-house):

- Oregon City and West Linn exempt the detached house from the chapter that
  sets the strip but not the quadplex. In a zone that permits the house the
  state rule strikes the strip: ``exempt: true``.
- Where the zone allows no new detached house or is zoned primarily
  commercial, the land is not "zoned for residential use" (ORS
  197A.420(1)(j), post-2027 world) and the rule cannot reach it: the strip
  stands (``parking_lot_line_buffer_binds``) and a plan that misses only by
  it is a miss, not a question.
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
        ("gladstone", "R7.2"),  # the strip reaches houses and middle housing alike, or neither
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
