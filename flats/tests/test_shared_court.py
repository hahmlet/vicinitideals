"""When a private way is known not to be a shared court (FOLLOWUPS 326).

Portland allows no fourplex on a lot whose front lot line is on a shared court
(PCC 33.110.263.C.1, 33.120.282.C.1). A private way is ruled out where no land
division since 2006-01-20 reaches it, or where the lot is a plain corner whose
shorter street line -- its front -- is the public street. Anything else stays
unanswered, and the lot held.
"""

from __future__ import annotations

import json

import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import box  # noqa: E402

from flats.geom import shared_court as sc  # noqa: E402
from flats.ingest import shared_court as plats  # noqa: E402
from flats.ingest.quadfit import SHARED_COURT_FACT, observed_shared_court_front  # noqa: E402
from flats.provenance.store import ProvenanceStore  # noqa: E402

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
PLACE = sc.load()[PORTLAND]
#: A 60 ft by 150 ft corner lot: its 60 ft south line on a public street, its
#: 150 ft east line on a private way.
LOT = box(0, 0, 60, 150)
EDGES = [[0, 0, 60, 0, "F"], [60, 0, 60, 150, "F"], [60, 150, 0, 150, "R"], [0, 150, 0, 0, "S"]]
KINDS = ["street", "drive", None, None]
BEARINGS = [0.0, 90.0]
#: The private way: a 20 ft tract along the whole east line, inside a plat.
TRACT = box(60, 0, 80, 150)
PLAT = box(60, 0, 200, 150)


def _index(*shapes):
    return shapely.STRtree(list(shapes)), list(shapes)


def _row(edges=EDGES, kinds=KINDS, bearings=BEARINGS, lot=LOT):
    return {
        "edges_json": json.dumps(edges),
        "street_kind_json": json.dumps(kinds),
        "front_bearings_json": json.dumps(bearings),
        "lot_wkb": shapely.to_wkb(lot),
    }


def _why(row, new=(PLAT,), tracts=(TRACT,)):
    return plats.ruled_out(row, _index(*new), _index(*tracts))


# --- no land division since the shared court existed ----------------------------


def test_a_way_no_newer_plat_reaches_is_not_a_court() -> None:
    assert _why(_row(), new=(box(300, 0, 400, 150),)) == sc.NO_NEW_PLAT
    # Even where the private way is the lot's only street.
    only = _row(kinds=["drive", None, None, None], edges=[[*e[:4], c] for e, c in zip(EDGES, "FSRS")])
    assert _why(only, new=(box(300, 0, 400, 150),)) == sc.NO_NEW_PLAT
    assert _why(only, new=(box(0, -100, 60, 0),)) is None


def test_a_newer_plat_beside_any_private_line_or_under_the_lot_holds_it() -> None:
    three = _row(kinds=["drive", "drive", None, None])
    assert _why(three, new=(PLAT,)) is None
    # The lot's own plat counts: its street tract may be part of it.
    assert _why(three, new=(LOT,)) is None
    # A plat drawn a few feet off the tax lots is still met.
    assert _why(three, new=(box(75, 0, 200, 150),)) is None


@pytest.mark.parametrize(
    ("survey", "new"),
    [
        ("PN2005-120", False),
        ("PN2006-001", True),
        ("PL1270-010", False),
        ("PL1271-001", True),
        ("RECBK A-12", False),
        ("", True),
        (None, True),
        ("SN12345", True),
    ],
)
def test_a_plat_is_dated_by_its_number_and_one_that_cannot_be_is_held(survey, new) -> None:
    assert plats.since(survey, PLACE) is new


def test_a_plat_the_survey_map_lacks_is_taken_from_the_tax_roll() -> None:
    old = ("subdivision", {"SURVEYID": "PL0414-020", "SURVEYTYPE": "Subdivision Plat", "SUBDIVISIO": "OLD PARK"}, PLAT)

    def kept(legal, tlid="1S2E15BD  -00602", surveys=(old,)):
        return [
            (k["source"], k["plat"])
            for k in plats.classify(list(surveys), [({"LEGAL_DESC": legal, "TLID": tlid}, TRACT)], PLACE)
        ]

    assert kept("PARTITION PLAT 2020-30, LOT 1") == [("roll", "PARTITION PLAT 2020-30, LOT 1")]
    assert kept("PARTITION PLAT 1994-30, TRACT B") == []
    assert kept("NEW HEIGHTS, TRACT C") == [("roll", "NEW HEIGHTS, TRACT C")]
    assert kept("OLD PARK, TRACT A") == []
    # A tract with no description is dated by the plat under it; under none, held.
    assert kept("", "1S2E15BD  -TR-A") == []
    assert kept("", "1S2E15BD  -TR-A", surveys=()) == [("roll", "1S2E15BD  -TR-A")]


def test_only_a_tract_itself_is_measured_as_one() -> None:
    new = ("partition", {"SURVEYID": "PN2010-069", "SURVEYTYPE": "Partition Plat", "SUBDIVISIO": None}, PLAT)

    def sources(legal, tlid):
        got = plats.classify([new], [({"LEGAL_DESC": legal, "TLID": tlid}, TRACT)], PLACE)
        return [k["source"] for k in got]

    assert sources("", "1S2E02DA  -TR-A") == ["survey", "tract"]
    assert sources("PARTITION PLAT 2010-69, TRACT A", "1S2E02DA  -00101") == ["survey", "tract"]
    assert sources("PARTITION PLAT 2010-69, LOT 1, INC UND INT TRACT A", "1S2E02DA  -00102") == ["survey"]


# --- the front lot line is the public street ------------------------------------


def test_a_corner_whose_shorter_line_is_the_public_street_fronts_it() -> None:
    assert _why(_row()) == sc.PUBLIC_FRONT


def test_a_corner_whose_shorter_line_is_the_private_way_is_held() -> None:
    assert _why(_row(kinds=["drive", "street", None, None]), new=(box(0, -50, 60, 0),), tracts=(box(0, -20, 60, 0),)) is None


def test_the_front_can_be_the_short_segment_the_tract_touches() -> None:
    # 33.910.030: "A lot line, or segment of a lot line, that abuts a street".
    assert _why(_row(), tracts=(box(60, 0, 80, 50),)) is None
    # No tract read beside the line: nothing says how far the way runs.
    assert _why(_row(), tracts=(box(500, 0, 520, 50),)) is None
    # Equal lines are the owner's choice, which nothing here makes.
    assert _why(_row(), tracts=(box(60, 0, 80, 60.5),)) is None


def test_a_through_lot_has_a_front_on_each_street() -> None:
    ends = [[0, 0, 60, 0, "F"], [60, 0, 60, 150, "S"], [60, 150, 0, 150, "F"], [0, 150, 0, 0, "S"]]
    way = box(0, 150, 80, 170)
    row = _row(edges=ends, kinds=["street", None, "drive", None], bearings=[0.0])
    assert _why(row, new=(way,), tracts=(way,)) is None
    # A third street line is not read either.
    third = [*EDGES[:2], [60, 150, 0, 150, "F"], EDGES[3]]
    assert _why(_row(edges=third, kinds=["street", "drive", "street", None])) is None


def test_two_streets_that_do_not_meet_at_the_lot_are_not_a_corner() -> None:
    apart = [[0, 0, 40, 0, "F"], [40, 0, 60, 20, "S"], [60, 20, 60, 150, "F"], [60, 150, 0, 150, "R"], [0, 150, 0, 0, "S"]]
    row = _row(edges=apart, kinds=["street", None, "drive", None, None])
    assert _why(row, tracts=(box(60, 20, 80, 150),)) is None


# --- through the fact ------------------------------------------------------------


@pytest.mark.parametrize("why", sorted(sc.RULED_OUT))
def test_the_fact_is_answered_false_where_the_bridge_ruled_the_way_out(why) -> None:
    assert observed_shared_court_front({**_row(), sc.ROW_KEY: why}, PORTLAND, "R5") == {SHARED_COURT_FACT: False}


def test_a_row_the_bridge_did_not_rule_on_stays_unanswered() -> None:
    assert observed_shared_court_front(_row(), PORTLAND, "R5") == {}
    assert observed_shared_court_front({**_row(), sc.ROW_KEY: None}, PORTLAND, "R5") == {}
    assert observed_shared_court_front({**_row(), sc.ROW_KEY: float("nan")}, PORTLAND, "R5") == {}


def test_the_bridge_marks_only_rows_of_the_place_with_a_private_way() -> None:
    far = [[x + 7_600_000, y + 650_000, a + 7_600_000, b + 650_000, c] for x, y, a, b, c in EDGES]
    rows = [_row(edges=far), _row(edges=far, kinds=["street", None, None, None]), _row(edges=far)]
    layers = {id(rows[0]): PORTLAND, id(rows[1]): PORTLAND, id(rows[2]): "or/multnomah/gresham"}
    got = plats.with_ruled_out(rows, lambda r: layers[id(r)])
    assert [r.get(sc.ROW_KEY) for r in rows] == [sc.NO_NEW_PLAT, None, None]
    assert got == {sc.NO_NEW_PLAT: 1, sc.PUBLIC_FRONT: 0}


# --- the committed data and the quotes -------------------------------------------


def test_the_committed_plats_are_all_dated_since_or_undatable() -> None:
    import pandas as pd

    frame = pd.read_parquet(plats.ROOT / PLACE.plats)
    assert set(frame["source"]) == {"survey", "roll", "tract"}
    surveys = frame[frame["source"] == "survey"]
    assert len(surveys) > 2000 and all(plats.since(p, PLACE) for p in surveys["plat"])
    # The first partition of 2006 and the plat of a private street beside a held lot.
    assert {"PN2006-089", "PL1284-066-067"} <= set(surveys["plat"])


def test_a_condominium_plat_is_not_a_land_division() -> None:
    # Its drive lies in no tract, so only subdivisions and partitions are pulled.
    assert set(plats.SURVEY_LAYERS) == {"subdivision", "partition"}


def test_the_quotes_say_what_the_readings_say() -> None:
    store = ProvenanceStore()
    said = {k: " ".join(store.quote(v).split()) for k, v in PLACE.quotes.items()}
    assert "Ordinance #: 179845" in said["effective"] and "January 20, 2006" in said["effective"]
    assert "new definition for the “shared court” concept" in said["new_concept"]
    assert "They must be in a tract" in said["in_a_tract"]
    assert "A shared court must be a dead-end street" in said["still_in_a_tract"]
    assert "must be in a tract" in said["still_in_a_tract"]
    assert "not dedicated or deeded to the public will be in a tract" in said["private_way_in_a_tract"]
    assert "created and designated as part of a land division" in said["tract"]
    assert "the front lot line is the shortest of the lot lines that abut a street" in said["front_line"]
