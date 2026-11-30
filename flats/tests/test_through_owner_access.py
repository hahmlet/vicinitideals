"""Happy Valley and Milwaukie through lots: the owner names the front, the
code names the driveway's street (FOLLOWUPS 41, 2026-11-30).

Both codes let the applicant choose a through lot's front (HV 16.12,
happy-valley/16.12/16.12.030.txt#L1050-L1053; MMC 19.201,
milwaukie/19/19.201.txt#L395-L399), and both send a lot with more than one
frontage to the lowest-class street (HV 16.44.120.B.4.b.iv,
happy-valley/16.44/16.44.120.txt#L195-L197; MMC 12.16.040(B)(2),
milwaukie/12.16/12.16.040.txt#L34-L37). The screen draws the court off the
front, so a reading that fronts the busier street, or one with an end no map
ranks, would take its driveway off the street behind the building: held
YELLOW (THROUGH_ACCESS_BACK_STREET), and never chosen over a reading that
fronts the quieter street. Until 2026-11-30 the better reading was kept
with no look at which street the driveway used.
"""

from __future__ import annotations

import json

import pytest
import shapely

from flats.encode.load import load_trusted
from flats.geom.corner import through_back_access, through_ends, through_plans
from flats.geom.edges import EdgeClass
from flats.ingest.quadfit import lot_from_row, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.score import relief, slack
from flats.score.screen import THROUGH_ACCESS_BACK_STREET
from flats.tests.test_quadfit_bridge import X0, Y0, pod, row
from flats.tests.test_through_shortest import RECTANGLE, TRAPEZOID, lot

pytestmark = pytest.mark.unit

HV = "or/clackamas/happy-valley"
MILWAUKIE = "or/clackamas/milwaukie"
OWNER = "owner"


def _fronts(reading) -> list[int]:
    return [i for i, e in enumerate(reading.edges) if e.cls is EdgeClass.front]


def test_only_the_reading_fronting_the_busier_street_is_held() -> None:
    for shape in (TRAPEZOID, RECTANGLE):
        busy_bottom = lot(shape, [3, None, 1, None])
        readings, worst = through_plans(busy_bottom, OWNER)
        got = through_back_access(busy_bottom, OWNER, True)
        assert not worst and len(got) == len(readings) == 2
        for reading, held in zip(readings, got):
            (front,) = _fronts(reading)
            # Edge 0 is the busier (rank 3) street: fronting it is held.
            assert held is (front == 0), (shape, front)


def test_equal_classes_hold_neither_and_an_unranked_end_holds_both() -> None:
    assert through_back_access(lot(RECTANGLE, [2, None, 2, None]), OWNER, True) == (False, False)
    for ranks in ([None, None, 1, None], [1, None, None, None], [None] * 4):
        assert through_back_access(lot(RECTANGLE, ranks), OWNER, True) == (True, True), ranks


def test_nothing_is_held_without_the_lowest_class_rule_or_off_a_through_lot() -> None:
    busy = lot(RECTANGLE, [3, None, 1, None])
    assert through_back_access(busy, OWNER, False) == (False, False)
    corner = lot([(0, 0, "F"), (100, 0, "F"), (100, 100, "S"), (0, 100, "S")], [3, 1, None, None])
    assert through_ends(corner) is None
    assert through_back_access(corner, OWNER, True) == ()


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def test_both_codes_read_owner_and_lowest_class(corpus) -> None:
    for layer_id in (HV, MILWAUKIE):
        layer = corpus.layers[layer_id]
        assert layer.defaults["front_lot_line_through"].value == OWNER
        assert layer.defaults["corner_access_street"].value == "lowest_class"
    store = ProvenanceStore()
    text = " ".join(store.quote("or/clackamas/happy-valley/16.44/16.44.120.txt#L195-L197").split())
    assert "more than one frontage shall access the street with the lowest street classification" in text
    text = " ".join(store.quote("or/clackamas/milwaukie/12.16/12.16.040.txt#L34-L37").split())
    assert "access must be provided first from the street with the lowest classification" in text


def test_milwaukie_sends_only_a_corner_townhouse_plat_to_the_side_street(corpus) -> None:
    # 19.505.5.F.2.b is "Townhouse development that includes a corner lot"
    # (19.505/19.505.5.txt#L301); a through lot is no corner lot (19.201 B),
    # so on four unit lots it still takes the lowest-class street.
    def access(conditions):
        return corpus.resolve(MILWAUKIE, "R-MD", conditions).get("corner_access_street")

    assert access(()) == "lowest_class"
    assert access(("unit_lots",)) == "lowest_class"
    assert access(("unit_lots", "corner_lot")) == "side"
    text = " ".join(
        ProvenanceStore().quote("or/clackamas/milwaukie/19.505/19.505.5.txt#L301").split()
    )
    assert text.startswith("Townhouse development that includes a corner lot")


def screened(corpus, policies, jurisdiction, zone, ring, ranks):
    raw = [[X0 + a, Y0 + b, X0 + c, Y0 + d, k] for (a, b, k), (c, d, _) in zip(ring, ring[1:] + ring[:1])]
    poly = shapely.Polygon([(X0 + a, Y0 + b) for a, b, _ in ring])
    r = row(
        jurisdiction=jurisdiction, zone=zone, edges_json=json.dumps(raw), lot_wkb=shapely.to_wkb(poly),
        street_ranks_json=json.dumps(ranks), area_sqft=poly.area,
    )
    (s,) = screen_lot(
        lot_from_row(r, corpus.layers), [pod()], rules=corpus, policy=policies[0], relief=policies[1],
        step_deg=30.0,
    )
    return s


@pytest.mark.parametrize("zone", ["R5", "SFA"])
def test_the_screen_fronts_the_quieter_street_and_holds_an_unranked_end(corpus, policies, zone) -> None:
    # A Happy Valley through lot: the reading the code allows is kept over
    # the held one. Before 2026-11-30 the 100 x 200 ft lot fronting the
    # busier street was the plan kept, its driveway drawn off that street.
    jurisdiction = "happy_valley"
    for ranks in ([3, None, 1, None], [1, None, 3, None]):
        s = screened(corpus, policies, jurisdiction, zone, RECTANGLE, ranks)
        # The reading fronting the quieter street is the one kept.
        assert THROUGH_ACCESS_BACK_STREET not in s.signed.reasons, ranks
        (front,) = _fronts(s.lot.edges)
        assert ranks[front] == 1, ranks
    unread = screened(corpus, policies, jurisdiction, zone, RECTANGLE, [None] * 4)
    assert unread.signed.colour.value != "green"
    if unread.signed.colour.value != "red":
        assert THROUGH_ACCESS_BACK_STREET in unread.signed.reasons
        assert "THROUGH-ACCESS-BACK-STREET" in {f.code for f in unread.signed.flags}
