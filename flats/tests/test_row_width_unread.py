"""A dedication to widths no stored text prints holds a GREEN (lane pws-gw,
coordinator 2026-11-29: "hold YELLOW, with a flag, the Wilsonville greens on
any street whose class or width is unknown").

Wilsonville 4.177(.02)C.1 dedicates right-of-way to the Transportation System
Plan at building permit, and the plan prints its widths only inside its
street-section drawings. The contracts:

* a Wilsonville GREEN with a public street line is YELLOW with
  MEASURE-ROW-WIDTH-UNREAD;
* a lot elsewhere is untouched, and a lot already YELLOW or RED keeps its
  triage; nothing moves toward GREEN;
* the place table names only places whose stored text has no width.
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


def test_the_table_names_wilsonville_and_its_tsp() -> None:
    words = dedication.widths_unread("or/clackamas/wilsonville")
    assert words is not None and "4.177(.02)C.1" in words
    assert dedication.widths_unread("or/clackamas/oregon-city") is None
    assert dedication.widths_unread(None) is None


def test_a_wilsonville_green_with_a_street_line_is_held_yellow(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "wilsonville", "R")
    assert lot.layer_id == "or/clackamas/wilsonville"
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


def test_a_lot_with_no_public_street_line_gives_nothing_up(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "wilsonville", "R")
    private = dataclasses.replace(
        lot,
        edges=dataclasses.replace(
            lot.edges, edges=tuple(dataclasses.replace(e, road_private=True) for e in lot.edges.edges)
        ),
    )
    assert row_width_unread_checked(s, private) is s


def test_a_lot_whose_lines_are_unread_is_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "wilsonville", "R")
    got = row_width_unread_checked(s, dataclasses.replace(lot, edges=None))
    (flag,) = held(got)
    assert "unread" in flag.source
    assert got.signed.triage is Triage.yellow
