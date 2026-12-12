"""Gresham's ten-home cap on a Minor Access Street holds the lot YELLOW.

A5.501(F)1 (or/multnomah/gresham/a5.000.public-facilities.txt#L793-L794):
"The maximum length of a minor access street shall be 250 feet. No more than
ten residential units can have frontage and/or access to a minor access
street." Nothing counts the homes on a street, so Steph 2026-12-12 (rulings.yaml
2026-12-12-gresham-dead-end-ten-homes-yellow, Duet batch 1 Q1.4, answer B):
a Gresham lot whose only street is a minor dead-end street is YELLOW until the
homes on it are counted; a lot with another street is unaffected
(:func:`flats.geom.minor_access.dead_end_only`, reason
``MINOR_ACCESS_HOMES_UNCOUNTED``, flag ``ACCESS-MINOR-STREET-HOMES``).
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import shapely
from shapely.geometry import LineString, box

from flats.geom import minor_access as ma
from flats.ingest.quadfit import iter_rows, lot_from_row
from flats.rules.resolver import RuleSet
from flats.score.flags import Colour, colour_rules, load_registry
from flats.score.screen import MINOR_ACCESS_HOMES_UNCOUNTED
from flats.tests.test_housing_authority_hold import _screen, corpus  # noqa: F401  (the fixture)
from flats.tests.test_minor_access import EAST, WEST, _write
from flats.tests.test_quadfit_bridge import row

pytestmark = pytest.mark.unit

FLAG = "ACCESS-MINOR-STREET-HOMES"


def _court(length: float) -> LineString:
    """A dead end named COURT off MAIN (y=0), north from x=500."""
    return LineString([(500, 0), (500, length)])


def _lot(tlid: str, poly, edges, jurisdiction: str = "gresham") -> dict:
    return {
        "TLID": tlid,
        "jurisdiction": jurisdiction,
        "zone": "LDR-5",
        "wkb": shapely.to_wkb(poly),
        "edges_json": json.dumps([[*e, "F"] for e in edges]),
    }


#: Beside the end of the court, its one street line on the court.
AT_THE_END = ("end", box(510, 150, 560, 210), [(510, 150, 510, 210)])
#: On the corner of MAIN and the court: a street line on each.
ON_THE_CORNER = ("corner", box(510, 10, 560, 60), [(510, 10, 560, 10), (510, 10, 510, 60)])
#: On MAIN only, far from the court.
ON_MAIN = ("main", box(1000, 10, 1050, 60), [(1000, 10, 1050, 10)])


def _bridge(tmp_path: Path, court: float, *lots, jurisdiction: str = "gresham") -> dict:
    frame = pd.DataFrame([_lot(t, p, e, jurisdiction) for t, p, e in lots])
    s4, s5o, streets = _write(tmp_path, frame, [WEST, EAST, _court(court)], ["MAIN", "MAIN", "COURT"])
    return {r["TLID"]: r for r in iter_rows(s4, s5o, streets=streets)}


def test_a_lot_whose_only_street_is_a_short_dead_end_is_held(tmp_path: Path) -> None:
    got = _bridge(tmp_path, 200.0, AT_THE_END)
    assert got["end"]["minor_access_only"] is True
    assert lot_from_row(row(**got["end"])).facts.minor_access_only is True


def test_a_lot_with_another_street_is_not_held(tmp_path: Path) -> None:
    got = _bridge(tmp_path, 200.0, ON_THE_CORNER, ON_MAIN)
    assert got["corner"]["minor_access_only"] is False
    assert got["main"]["minor_access_only"] is False


def test_a_dead_end_proven_longer_than_250_ft_holds_nothing(tmp_path: Path) -> None:
    # 400 ft less the 54 ft margin is longer than 250 ft: no Minor Access Street.
    long_end = ("end", box(510, 350, 560, 410), [(510, 350, 510, 410)])
    got = _bridge(tmp_path, 400.0, long_end)
    assert got["end"]["minor_access_only"] is False


def test_only_gresham_is_read(tmp_path: Path) -> None:
    got = _bridge(tmp_path, 200.0, AT_THE_END, jurisdiction="portland")
    assert got["end"]["minor_access_only"] is None
    assert lot_from_row(row(**got["end"])).facts.minor_access_only is False


def test_the_reading_holds_only_a_lot_along_a_possible_run_of_its_one_street() -> None:
    # (name, street line to the run ft, lot to the run ft)
    along = [("COURT", 10.0, 5.0)]
    assert ma.dead_end_only({"COURT"}, along) is True
    assert ma.dead_end_only({"COURT", "MAIN"}, along) is False  # another street
    assert ma.dead_end_only({"MAIN"}, along) is False  # the run is another street's
    assert ma.dead_end_only({"COURT"}, [("COURT", 120.0, 100.0)]) is False  # not along it
    # No street line read: held within the street-end check's reach.
    assert ma.dead_end_only(set(), [("COURT", None, 150.0)]) is True
    assert ma.dead_end_only(set(), [("COURT", None, 250.0)]) is False


def test_a_lot_on_the_through_stretch_of_a_street_with_a_dead_end_is_not_held(
    tmp_path: Path,
) -> None:
    # COURT runs on south of MAIN as a through street to SOUTH; its north
    # stub is the dead end. A lot on COURT's south stretch is not on it.
    south = LineString([(500, 0), (500, -400)])
    cross = LineString([(-3000, -400), (4000, -400)])
    lot = ("south", box(510, -300, 560, -240), [(510, -300, 510, -240)])
    frame = pd.DataFrame([_lot(*lot)])
    s4, s5o, streets = _write(
        tmp_path, frame, [WEST, EAST, _court(200.0), south, cross],
        ["MAIN", "MAIN", "COURT", "COURT", "SOUTH"],
    )
    (got,) = list(iter_rows(s4, s5o, streets=streets))
    assert got["minor_access_only"] is False


# --- the screen -----------------------------------------------------------------


def test_a_lot_that_would_be_green_is_yellow_with_the_plain_reason(corpus: RuleSet) -> None:
    plain = _screen(corpus)
    assert plain.colour is Colour.green  # the guard lot
    assert MINOR_ACCESS_HOMES_UNCOUNTED not in plain.reasons

    held = _screen(corpus, minor_access_only=True)
    assert held.colour is Colour.yellow
    assert MINOR_ACCESS_HOMES_UNCOUNTED in held.reasons
    assert FLAG in {f.code for f in held.flags}


def test_the_flag_alone_holds_a_lot_yellow() -> None:
    entry = load_registry()[FLAG]
    assert entry.severity >= colour_rules().yellow_at_severity
    assert list(entry.raised_from) == [MINOR_ACCESS_HOMES_UNCOUNTED]
    assert entry.kind == "categorical"
