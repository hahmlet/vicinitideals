"""A busy street line long enough to hold a drive wherever the neighbours'
drives are (FOLLOWUPS 368, lane spacing-long-line-368; rulings.yaml
2026-12-23-long-street-line-holds-a-drive, coordinator call).

West Linn and Gladstone measure between driveways on the same side of the
street, so a frontage on a busy street is no longer barred whole where one
straight line of it is twice the figure long, plus the wings and the drive.
What must never clear: a corner's two lines added together, a line round a
bend, a drive drawn outside the middle stretch, a drive near a street corner,
a busier street than another of the lot's, and any city whose text counts
driveways across the street or does not say.
"""

from __future__ import annotations

import json
import math

import pytest
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom import own_line
from flats.geom.durham_apron import StreetNetwork
from flats.geom.edges import Edge, EdgeClass, bearing_deg
from flats.provenance.store import ProvenanceStore
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

WEST_LINN = "or/clackamas/west-linn"
GLADSTONE = "or/clackamas/gladstone"
#: Both ends' keep and the apron: West Linn's neighborhood route (50 ft and
#: two 5 ft wings), Gladstone's collector (75 ft and two 6 ft wings).
NR_FT, GL_FT = 2 * 60 + 20, 2 * 87 + 20

FRONT = LineString(((X0 - 2000, Y0 - 30), (X0 + 3000, Y0 - 30)))


def _rules(layer: str) -> ds.SpacingRules:
    rules = ds.rules_for(layer)
    assert rules is not None
    return rules


def _lot(width: float, corner: bool = False) -> str:
    east = "F" if corner else "S"
    return json.dumps([
        [X0, Y0, X0 + width, Y0, "F"],
        [X0 + width, Y0, X0 + width, Y0 + 120, east],
        [X0 + width, Y0 + 120, X0, Y0 + 120, "R"],
        [X0, Y0 + 120, X0, Y0, "S"],
    ])


def _read(monkeypatch, layer, width, cls="collector", *, streets=(), corner=None, county=None):
    """A lot ``width`` ft along its south street, of class ``cls``;
    ``corner`` the class of an east street the lot also fronts ("unread": not
    read)."""
    lines = [FRONT, *streets]
    if corner is not None:
        lines.append(LineString(((X0 + width + 30, Y0 - 400), (X0 + width + 30, Y0 + 900))))
    network = StreetNetwork.build(lines, [f"S{i}" for i in range(len(lines))])

    def chain_class(chain, *_a, **_k):
        return cls if abs(chain[0].y2 - chain[0].y1) < 1 else (None if corner == "unread" else corner)

    monkeypatch.setattr(ds, "chain_class", chain_class)
    monkeypatch.setattr(ds, "_with_county_road", county or (lambda chain, got, said, *_a, **_k: (got, said)))
    each: list = []
    bearings = [0.0] if corner is None else [0.0, 90.0]
    got = ds.read_lot(_lot(width, corner is not None), bearings, network, None, _rules(layer), each=each)
    return got, each


def _drive(at: float, wide: float = 20.0) -> LineString:
    return LineString(((X0 + at, Y0), (X0 + at + wide, Y0)))


# --- what clears, and where the drive must stand ---------------------------


@pytest.mark.parametrize(
    ("layer", "cls", "need"),
    [(WEST_LINN, "neighborhood_route", NR_FT), (WEST_LINN, "collector", 2 * 160 + 20),
     (GLADSTONE, "collector", GL_FT), (GLADSTONE, "arterial", 2 * 162 + 20)],
)
def test_a_long_line_clears_and_a_shorter_one_stays_barred(monkeypatch, layer, cls, need) -> None:
    (answer, why), each = _read(monkeypatch, layer, need + 1, cls)
    assert answer == ds.CLEAR, why
    assert "2026-12-23-long-street-line-holds-a-drive" in why
    assert _read(monkeypatch, layer, need - 1, cls)[0][0] == ds.BLOCKED


def test_the_drive_stands_in_the_middle_stretch_or_nowhere(monkeypatch) -> None:
    _, each = _read(monkeypatch, GLADSTONE, 240.0)
    assert ds.span_clear(each, _drive(87.5), 20.0) is True
    assert ds.span_clear(each, _drive(132.5), 20.0) is True
    # 75 ft from the line's end alone leaves no room for the two wings.
    assert ds.span_clear(each, _drive(76.0), 20.0) is False
    assert ds.span_clear(each, _drive(0.0), 20.0) is False
    assert ds.span_clear(each, _drive(146.0), 20.0) is False
    assert ds.span_clear(each, _drive(220.0), 20.0) is False


# --- one street line at a time ---------------------------------------------


def test_a_corners_two_lines_are_never_added_together(monkeypatch) -> None:
    # 180 ft on one collector and 120 ft on the other: neither holds it.
    assert _read(monkeypatch, GLADSTONE, 180.0, corner="collector")[0][0] == ds.BLOCKED


def _run(*points) -> list[Edge]:
    return [
        Edge(*a, *b, math.dist(a, b), bearing_deg(*a, *b), EdgeClass.front) for a, b in zip(points, points[1:], strict=False)
    ]


def test_only_a_straight_unbroken_run_is_measured() -> None:
    def length(run) -> float:
        return sum(e.length_ft for e in run)

    assert length(own_line.straight_run(_run((0, 0), (90, 1), (200, 0)))) == pytest.approx(200, abs=0.1)
    # A 20 degree bend: the longer leg alone.
    assert length(own_line.straight_run(_run((0, 0), (100, 0), (250, 55)))) == pytest.approx(159.8, abs=0.1)
    # A gap (a flag's pole, someone else's ground) ends the run.
    gap = [*_run((0, 0), (100, 0)), *_run((112, 0), (230, 0))]
    assert length(own_line.straight_run(gap)) == pytest.approx(118)
    assert own_line.straight_run([]) == ()


# --- the lowest class of street ---------------------------------------------


@pytest.mark.parametrize("other", ["local", "unread"])
def test_a_quieter_or_unread_other_street_keeps_the_busy_one_barred(monkeypatch, other) -> None:
    _, each = _read(monkeypatch, GLADSTONE, 700.0, corner=other)
    south = next(row for row in each if abs(row[0][0][3] - row[0][0][1]) < 1)
    assert south[1] == ds.BLOCKED


@pytest.mark.parametrize(("bend", "want"), [("local", ds.BLOCKED), (None, ds.BLOCKED), ("collector", ds.CLEAR)])
def test_a_frontage_bent_onto_a_quieter_street_stays_barred(monkeypatch, bend, want) -> None:
    # 22E16C 03001: 429 ft on a collector, then 193 ft turned 34 degrees along
    # a local street. The two read as one frontage, on the busier.
    chain = _run((X0, Y0), (X0 + 429, Y0), (X0 + 589, Y0 + 108))
    monkeypatch.setattr(ds, "chain_class", lambda c, *_a, **_k: "collector" if len(c) > 1 else bend)
    monkeypatch.setattr(ds, "_with_county_road", lambda chain, got, said, *_a, **_k: (got, said))
    edges = json.dumps([
        *([e.x1, e.y1, e.x2, e.y2, "F"] for e in chain),
        [X0 + 589, Y0 + 108, X0 + 589, Y0 + 400, "S"],
        [X0 + 589, Y0 + 400, X0, Y0 + 400, "R"],
        [X0, Y0 + 400, X0, Y0, "S"],
    ])
    network = StreetNetwork.build([FRONT], ["S0"])
    assert ds.read_lot(edges, [0.0], network, None, _rules(GLADSTONE))[0] == want


def test_lowest_needs_every_class() -> None:
    order = ("local", "collector", "arterial")
    assert own_line.lowest("collector", ["collector", "arterial"], order)
    assert not own_line.lowest("collector", ["collector", "local"], order)
    assert not own_line.lowest("collector", ["collector", None], order)
    assert not own_line.lowest("highway", ["highway"], order)


# --- street corners ---------------------------------------------------------


def _cross(at: float, north: float = 900.0, south: float = -900.0) -> LineString:
    return LineString(((X0 + at, Y0 + south), (X0 + at, Y0 + north)))


def test_a_street_corner_pushes_the_drive_off(monkeypatch) -> None:
    # A street down the lot's west side, its line 30 ft past the lot's: an
    # unread queue, 150 ft and the allowances, on top of the figure.
    (answer, why), each = _read(monkeypatch, GLADSTONE, 400.0, streets=[_cross(-30.0)])
    assert answer == ds.CLEAR, why
    assert ds.span_clear(each, _drive(90.0), 20.0) is False
    assert ds.span_clear(each, _drive(280.0), 20.0) is True
    # On a lot 30 ft past the shortest, the corner leaves nowhere.
    assert _read(monkeypatch, GLADSTONE, GL_FT + 30, streets=[_cross(-30.0)])[0][0] == ds.BLOCKED


def test_a_street_meeting_from_across_counts_on_a_busy_street(monkeypatch) -> None:
    stem = _cross(150.0, north=-30.0)
    assert _read(monkeypatch, GLADSTONE, 300.0, streets=[stem])[0][0] == ds.BLOCKED


# --- the other holds stay ----------------------------------------------------


def test_a_county_road_keeps_its_own_rule(monkeypatch) -> None:
    def county(chain, got, said, *_a, **_k):
        return ds.BLOCKED, said + "; county road"

    assert _read(monkeypatch, GLADSTONE, 700.0, county=county)[0][0] == ds.BLOCKED


def test_west_linns_arterials_stay_barred(monkeypatch) -> None:
    assert _read(monkeypatch, WEST_LINN, 2000.0, "arterial")[0][0] == ds.BLOCKED


def test_no_place_whose_text_counts_both_sides_or_is_silent_is_opened() -> None:
    """A place joins only with its own sentence measuring on one side."""
    opened = {layer: r.own_line for layer, r in ds.load_rules().items() if r.own_line is not None}
    assert set(opened) == {WEST_LINN, GLADSTONE}
    store = ProvenanceStore()
    for layer, own in opened.items():
        doc, span = own.quote.split("#L")
        lo, hi = (int(v) for v in (span.split("-L") * 2)[:2])
        text = store.text_path(doc).read_text(encoding="utf-8").splitlines()
        printed = " ".join(" ".join(text[lo - 1 : hi]).split())
        assert own.words in printed and "same side" in own.words, layer
        for cls in own.figures:
            assert cls in ds.load_rules()[layer].frontage  # barred without the proof


def test_an_entry_not_spaced_from_every_corner_is_refused() -> None:
    raw = {
        "order": ["local", "collector"], "wing_ft": 5, "wing_cite": "c", "wing_quote": "q", "cite": "c",
        "quote": "q", "words": "same side", "ruling": "r",
        "figures": {"collector": {"figure_ft": 75, "cite": "c", "quote": "q"}},
    }
    with pytest.raises(ValueError, match="not spaced"):
        own_line.parse("x", raw, ())
    assert own_line.parse("x", None, ()) is None
