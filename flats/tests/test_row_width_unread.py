"""A dedication whose width a street line cannot be read for holds a GREEN
(lane pws-gw, coordinator 2026-11-29: "keep MEASURE-ROW-WIDTH-UNREAD only
for lines still unmeasurable: no class, a private road, or a state road").

Wilsonville 4.177(.02)C.1 dedicates right-of-way to the Transportation System
Plan at building permit; the plan's drawn widths are encoded by class for the
city's own streets. The contracts:

* a Wilsonville GREEN with a street line the city's map does not read (no
  class, or a state, county or private road it is kept from), or on a
  private road, is YELLOW with MEASURE-ROW-WIDTH-UNREAD;
* one whose every street line reads a class is untouched;
* a lot elsewhere is untouched, and a lot already YELLOW or RED keeps its
  triage; nothing moves toward GREEN.
"""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("shapely")

from flats.geom import dedication  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    ROW_WIDTH_UNREAD,
    lot_from_row,
    row_width_unread_checked,
    screen_lot,
)
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_ROW_WIDTH_UNREAD, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_split_zone import big_row  # noqa: E402

pytestmark = pytest.mark.unit


def _coloured(s, triage):
    def paint(x):
        return dataclasses.replace(x, triage=triage, reasons=(), flags=(), binds=())

    return dataclasses.replace(s, screening=paint(s.screening), signed=paint(s.signed))


def _screened(corpus, policies, jurisdiction, zone, triage=Triage.green):  # noqa: F811
    lot = lot_from_row(big_row(jurisdiction=jurisdiction, zone=zone), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return lot, _coloured(s, triage)


def held(s):
    return [f for f in s.signed.flags if f.code == ROW_WIDTH_UNREAD]


ROW = "street_row_wilsonville"


def _lines(lot, **changes):
    return dataclasses.replace(
        lot,
        edges=dataclasses.replace(
            lot.edges, edges=tuple(dataclasses.replace(e, **changes) for e in lot.edges.edges)
        ),
    )


def test_the_table_names_wilsonville_and_its_map() -> None:
    held_by = dedication.widths_unread("or/clackamas/wilsonville")
    assert held_by is not None
    key, words = held_by
    assert key == ROW and key in dedication.READS and "4.177(.02)C.1" in words
    assert dedication.widths_unread("or/clackamas/oregon-city") is None
    assert dedication.widths_unread(None) is None


def test_a_wilsonville_green_with_an_unread_street_line_is_held_yellow(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "wilsonville", "R")
    assert lot.layer_id == "or/clackamas/wilsonville"
    lot = _lines(lot, road_classes=((ROW, None),))
    got = row_width_unread_checked(s, lot)
    (flag,) = held(got)
    assert "Transportation System Plan" in flag.source
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert got.signed.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_ROW_WIDTH_UNREAD in got.signed.reasons
    # Asked twice, one flag and one reason.
    again = row_width_unread_checked(got, lot)
    assert len(held(again)) == 1
    assert again.signed.reasons.count(CLOSER_LOOK_ROW_WIDTH_UNREAD) == 1


def test_a_lot_elsewhere_is_untouched(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "oregon_city", "R-6")
    assert row_width_unread_checked(s, lot) is s


def test_a_lot_already_held_keeps_its_colour(corpus, policies) -> None:  # noqa: F811
    for triage in (Triage.yellow, Triage.red):
        lot, s = _screened(corpus, policies, "wilsonville", "R", triage)
        got = row_width_unread_checked(s, lot)
        # The triage never moves; the record may sit beside it.
        assert got.signed.triage is triage and got.screening.triage is triage


def test_a_lot_whose_every_street_line_reads_a_class_is_untouched(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "wilsonville", "R")
    for cls in ("local", "collector", "minor_arterial", "major_arterial"):
        assert row_width_unread_checked(s, _lines(lot, road_classes=((ROW, cls),))) is s


def test_a_line_off_the_city_map_or_on_a_private_road_is_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "wilsonville", "R")
    # No reading of the city's map at all (a state or county road is kept off it).
    assert held(row_width_unread_checked(s, _lines(lot, road_classes=())))
    # A private road, even one the map ranks.
    private = _lines(lot, road_classes=((ROW, "local"),), road_private=True)
    assert held(row_width_unread_checked(s, private))


def test_a_lot_whose_lines_are_unread_is_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "wilsonville", "R")
    got = row_width_unread_checked(s, dataclasses.replace(lot, edges=None))
    (flag,) = held(got)
    assert "unread" in flag.source
    assert got.signed.triage is Triage.yellow


# --- Gladstone and Sandy (lane dedicate-sandy-glad, 2026-11-30): a line the
# traced TSP figure (FOLLOWUPS 263 D9) does not class holds the lot.


@pytest.mark.parametrize(("jurisdiction", "zone", "layer", "words", "CITY_ROW"), [
    ("gladstone", "R7.2", "or/clackamas/gladstone", "GMC 17.50.040(1)(a)", "street_row_gladstone"),
    ("sandy", "R-1", "or/clackamas/sandy", "SDC 17.84.50 F.7.f", "street_row_sandy"),
])
def test_a_gladstone_or_sandy_green_off_a_quiet_street_is_held(
    corpus, policies, jurisdiction, zone, layer, words, CITY_ROW  # noqa: F811, N803
) -> None:
    lot, s = _screened(corpus, policies, jurisdiction, zone)
    assert lot.layer_id == layer
    got = row_width_unread_checked(s, _lines(lot, road_classes=((CITY_ROW, None),)))
    (flag,) = held(got)
    assert words in flag.source
    assert got.signed.triage is Triage.yellow
    # A quiet street reads the Local row: untouched.
    assert row_width_unread_checked(s, _lines(lot, road_classes=((CITY_ROW, "local"),))) is s
    # A private road is held even where it reads local.
    private = _lines(lot, road_classes=((CITY_ROW, "local"),), road_private=True)
    assert held(row_width_unread_checked(s, private))


# --- West Linn CDC 38.030 B and C (FOLLOWUPS 222, fg-222-rest): every street,
# private ones included, keeps the wall 25 ft plus the yard off its centre
# line; the TSP's constrained cross-sections are all within that, except on
# Highway 43 and the freeways, which Exhibits 6 to 9 do not draw.

WEST_LINN_MAP = "street_class_west_linn"


def test_west_linn_reads_the_four_exhibit_classes_and_no_other() -> None:
    from flats.geom.street_class import CLASS_MAPS

    held_by = dedication.widths_unread("or/clackamas/west-linn")
    assert held_by is not None
    key, words = held_by
    assert key == WEST_LINN_MAP and dedication.READS[key] == ("or/clackamas/west-linn",)
    assert "38.030" in words and "Highway 43" in words and "private" in words
    buckets = dedication.BUCKETS[key]
    rank = dict(CLASS_MAPS[key].rank)
    # CITYCLASS 9 Local, 7 Neighborhood Route, 6 Collector, 5 Minor Arterial
    # read; 3 Major Arterial (Highway 43) and 1 / 99 Freeway unread.
    assert [buckets.get(rank[c]) for c in ("9", "7", "6", "5")] == [
        "local",
        "neighborhood_route",
        "collector",
        "minor_arterial",
    ]
    assert all(buckets.get(rank[c]) is None for c in ("3", "1", "99"))
    # The distance stays one figure for every street: no class picks it.
    assert dedication.CLASS_BY_MAP.get("west_linn") is None


def test_a_west_linn_green_on_highway_43_a_private_street_or_an_unclassed_one_is_held(
    corpus, policies  # noqa: F811
) -> None:
    lot, s = _screened(corpus, policies, "west_linn", "R-10")
    assert lot.layer_id == "or/clackamas/west-linn"
    for cls in ("local", "neighborhood_route", "collector", "minor_arterial"):
        assert row_width_unread_checked(s, _lines(lot, road_classes=((WEST_LINN_MAP, cls),))) is s
    # Highway 43 and a freeway read as unread (no bucket), as does an unclassed line.
    got = row_width_unread_checked(s, _lines(lot, road_classes=((WEST_LINN_MAP, None),)))
    (flag,) = held(got)
    assert "38.030" in flag.source
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    # A private street is a street in West Linn (CDC 02.030), and its strip is unmeasured.
    private = _lines(lot, road_classes=((WEST_LINN_MAP, "local"),), road_private=True)
    assert held(row_width_unread_checked(s, private))
