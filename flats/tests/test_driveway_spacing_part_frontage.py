"""Driveway spacing on a frontage only part of which a street runs beside (FOLLOWUPS 297 (a), (b)).

A lot line can run past the end of the street it faces (a dead end, a
cul-de-sac's stem) or beside a private drive that stops short of the lot's
far corner. Every sample point beside no street left the whole frontage
"street class not read", and the lot YELLOW on driveway spacing alone
(tails-294: 21E13CD02300 West Linn, 22E21CD03200 Oregon City). The frontage
is now read on the stretch a street runs beside, and only there: the
driveway is placed on that stretch, which must hold the full 20 ft apron
and its 5 ft insets, and is spaced as any frontage of that class. Anything
less stays unread (lane proposal 2026-12-19-driveway-spacing-part-frontage).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import build
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"
PORTLAND = "or/multnomah/portland"
RULING = ds.PARTIAL_RULING
END_RUN = "street's end read by that street"  # drive-spacing-unread wording
PRIVATE_RULING = "2026-12-13-private-road-frontage-read-local"

FAR = LineString(((X0 - 3000, Y0 + 3000), (X0 - 2000, Y0 + 3000)))


def _edges(width: float = 100.0) -> str:
    return json.dumps(
        [
            [X0, Y0, X0 + width, Y0, "F"],
            [X0 + width, Y0, X0 + width, Y0 + 150, "S"],
            [X0 + width, Y0 + 150, X0, Y0 + 150, "R"],
            [X0, Y0 + 150, X0, Y0, "S"],
        ]
    )


def _street(east_end: float) -> LineString:
    """A street 15 ft south of the lot's front, from far west to ``east_end``
    feet along the front (its dead end)."""
    return LineString(((X0 - 400, Y0 - 15), (X0 + east_end, Y0 - 15)))


def _map(layer: str, streets, tsp=()):
    lines = [FAR, *(g for g, _ in tsp)]
    return build(
        [layer],
        lines,
        ["other" for _ in lines],
        ["" for _ in lines],
        [g for g, _ in streets],
        ["" for _ in streets],
        [t for _, t in streets],
        [0, *(r for _, r in tsp)],
        key="street_class_test",
    )


def _read(layer: str, street: LineString, kind: int, *, tsp_rank: int | None = None, width: float = 100.0):
    network = StreetNetwork.build([street], ["SOME ST"])
    tsp = [] if tsp_rank is None else [(street, tsp_rank)]
    return ds.read_lot(_edges(width), [0.0], network, _map(layer, [(street, kind)], tsp), ds.rules_for(layer))


def test_the_register_holds_the_lane_proposal() -> None:
    path = Path(__file__).resolve().parents[1] / "config" / "rulings.yaml"
    entries = {e["id"]: e for e in yaml.safe_load(path.read_text(encoding="utf-8"))}
    assert RULING in entries
    assert "flats/geom/driveway_spacing.py" in entries[RULING]["encoded_in"]


def test_a_private_drive_stopping_short_reads_on_its_stretch() -> None:
    # 22E21CD03200's shape (FOLLOWUPS 297 b): the private drive runs beside
    # the first 60 ft of a 100 ft frontage and stops. Before: unread.
    answer, why = _read(HILLSBORO, _street(60.0), 1700)
    assert answer == ds.CLEAR, why
    # rel25: drive-spacing-unread's end-run reading (same stretch, same
    # answer) can now name the reading instead of this ruling.
    assert PRIVATE_RULING in why or (RULING in why and END_RUN in why)


def test_a_classed_street_ending_partway_reads_on_its_stretch() -> None:
    # A lot line running past a public street's dead end (FOLLOWUPS 297 a):
    # the street, a Local Road on the map, runs beside 60 of the 100 ft.
    answer, why = _read(HILLSBORO, _street(60.0), 1500, tsp_rank=0)
    assert answer == ds.CLEAR, why
    assert (RULING in why or END_RUN in why) and "local" in why


def test_the_same_frontage_wholly_beside_the_street_is_the_ordinary_reading() -> None:
    answer, why = _read(HILLSBORO, _street(400.0), 1500, tsp_rank=0)
    assert answer == ds.CLEAR, why
    assert RULING not in why


# Must-not-clear shapes nearby.


def test_a_stretch_too_short_for_the_apron_stays_unread() -> None:
    # 25 ft beside the street: under the 20 ft apron and its two 5 ft insets.
    answer, why = _read(HILLSBORO, _street(25.0), 1700)
    assert answer == ds.UNREAD, why
    assert "street class not read" in why


def test_a_public_street_the_map_leaves_out_stays_unread() -> None:
    # Beside a public street with no map line (Hillsboro draws its locals;
    # no omitted-street reading): no point reads, nothing is cleared.
    answer, why = _read(HILLSBORO, _street(60.0), 1500)
    assert answer == ds.UNREAD, why
    assert RULING not in why


def test_a_stretch_beside_no_street_between_two_read_stretches_stays_unread() -> None:
    west = LineString(((X0 - 400, Y0 - 15), (X0 + 35, Y0 - 15)))
    east = LineString(((X0 + 65, Y0 - 15), (X0 + 400, Y0 - 15)))
    network = StreetNetwork.build([west, east], ["SOME ST", "SOME ST"])
    cmap = _map(HILLSBORO, [(west, 1500), (east, 1500)], [(west, 0), (east, 0)])
    answer, why = ds.read_lot(_edges(), [0.0], network, cmap, ds.rules_for(HILLSBORO))
    assert answer == ds.UNREAD, why


def test_a_private_drive_meeting_a_public_street_on_one_frontage_stays_unread() -> None:
    priv = LineString(((X0 - 400, Y0 - 15), (X0 + 50, Y0 - 15)))
    pub = LineString(((X0 + 50, Y0 - 15), (X0 + 400, Y0 - 15)))
    network = StreetNetwork.build([priv, pub], ["PRIVATE DR", "PUBLIC ST"])
    cmap = _map(HILLSBORO, [(priv, 1700), (pub, 1500)], [(pub, 0)])
    answer, why = ds.read_lot(_edges(), [0.0], network, cmap, ds.rules_for(HILLSBORO))
    assert answer == ds.UNREAD, why
    assert RULING not in why


def test_the_stretch_is_still_spaced_from_a_busy_corner() -> None:
    # The private drive meets an arterial 15 ft west of the lot: Hillsboro's
    # 100 ft from Point A is not met on the 60 ft stretch.
    drive = _street(60.0)
    west = LineString(((X0 - 15, Y0 - 300), (X0 - 15, Y0 + 400)))
    network = StreetNetwork.build([drive, west], ["PRIVATE DR", "BIG AVE"])
    cmap = _map(HILLSBORO, [(drive, 1700), (west, 1300)], [(west, 3)])
    answer, why = ds.read_lot(_edges(), [0.0], network, cmap, ds.rules_for(HILLSBORO))
    assert answer != ds.CLEAR, why


def test_portland_reads_a_private_road_stopping_short_on_its_own_stretch() -> None:
    # Portland holds private_roads, not private_class: no rule reaches a drive
    # off a private road (PCC 17.28.110 B), and where the road stops short of
    # the lot's far corner the drive is placed only beside it (FOLLOWUPS 616;
    # 1S2E20DB  -03600, 7230 SE Lambert St: 45 ft of a 100 ft line).
    network = StreetNetwork.build([_street(45.0)], ["OAK ST"])
    cmap = _map(PORTLAND, [(_street(45.0), 1700)])
    each: list = []
    answer, why = ds.read_lot(_edges(), [0.0], network, cmap, ds.rules_for(PORTLAND), each=each)
    assert answer == ds.CLEAR and RULING in why, why
    beside = LineString(((X0 + 15, Y0), (X0 + 35, Y0)))
    past = LineString(((X0 + 60, Y0), (X0 + 80, Y0)))
    assert ds.span_clear(each, beside, 9.0) is True
    assert ds.span_clear(each, past, 9.0) is not True


def test_portland_a_public_street_stopping_short_is_not_read_as_private() -> None:
    # The street 45 ft along is a public one the city's map gives no class:
    # its stretch reads local and is spaced, never cleared as a private road.
    _, why = _read(PORTLAND, _street(45.0), 1500)
    assert "no driveway cut into a public street" not in why


def test_portland_a_private_road_too_short_for_the_drive_stays_unread() -> None:
    answer, why = _read(PORTLAND, _street(35.0), 1700)
    assert answer == ds.UNREAD, why


def test_the_stretch_is_the_part_beside_the_street() -> None:
    chain = ds.frontage_chains(_edges(), (0.0,))[0]
    got = ds.partial_reading(chain, _map(HILLSBORO, [(_street(60.0), 1700)]), ds.rules_for(HILLSBORO))
    assert got is not None
    stretch, cls, private = got
    assert cls == "local" and private
    assert stretch[0].x1 == pytest.approx(X0 + 10.0)  # the first sample point (1/10 of 100 ft)
    assert stretch[-1].x2 <= X0 + 60.0  # never past the street's end


def test_the_street_is_followed_past_its_last_sample_point() -> None:
    # A 200 ft frontage samples every 20 ft: the street, ending 55 ft along,
    # is beside the points at 20 and 40 ft only (20 ft, under the 30). It is
    # followed foot by foot toward the point at 60 ft, which reads nothing:
    # the stretch runs 20 to 55 ft, never past the street's end.
    chain = ds.frontage_chains(_edges(200.0), (0.0,))[0]
    got = ds.partial_reading(chain, _map(HILLSBORO, [(_street(55.0), 1700)]), ds.rules_for(HILLSBORO))
    assert got is not None
    stretch = got[0]
    assert stretch[0].x1 == pytest.approx(X0 + 20.0)
    assert X0 + 50.0 <= stretch[-1].x2 <= X0 + 55.0
    answer, why = _read(HILLSBORO, _street(55.0), 1700, width=200.0)
    assert answer == ds.CLEAR, why


def test_short_of_the_apron_even_followed_stays_unread() -> None:
    # The street ends 39 ft along a 100 ft frontage: points at 10 to 30 ft
    # read, followed to 39 ft -- 29 ft, under the 30.
    answer, why = _read(HILLSBORO, _street(39.0), 1700)
    assert answer == ds.UNREAD, why


# Washington County's gate (CDC 501-8.5 reaches a lot only when every
# frontage is a collector or arterial): a frontage read on its stretch counts
# as that stretch's class, and the answer names the stretch reading
# (1S201DA04400's shape: an arterial frontage and a partly-read local one).

WASHINGTON = "or/washington/_unincorporated"


def _corner() -> str:
    return json.dumps(
        [
            [X0, Y0, X0 + 100, Y0, "F"],
            [X0 + 100, Y0, X0 + 100, Y0 + 100, "S"],
            [X0 + 100, Y0 + 100, X0, Y0 + 100, "R"],
            [X0, Y0 + 100, X0, Y0, "F"],
        ]
    )


def _gate(monkeypatch, part_cls: str | None) -> tuple[str, str]:
    county = ds.rules_for(WASHINGTON)
    assert county is not None and county.applies is not None

    def chain_class(chain, cmap, rules, *_):
        # The south frontage (y == Y0) is the arterial; the west one unread.
        return "arterial" if all(abs(e.y1 - Y0) < 1e-6 and abs(e.y2 - Y0) < 1e-6 for e in chain) else None

    def partial(chain, cmap, rules, *_):
        if part_cls is None:
            return None
        return ds._cut(chain, 0.0, 60.0), part_cls, False

    monkeypatch.setattr(ds, "chain_class", chain_class)
    monkeypatch.setattr(ds, "partial_reading", partial)
    return ds.read_lot(_corner(), [0.0, 90.0], None, None, county)


def test_washington_gate_clears_on_a_local_stretch_and_names_it(monkeypatch) -> None:
    answer, why = _gate(monkeypatch, "local")
    assert answer == ds.CLEAR, why
    assert RULING in why and "60 ft of a 100 ft frontage" in why


def test_washington_gate_unread_without_the_stretch(monkeypatch) -> None:
    answer, why = _gate(monkeypatch, None)
    assert answer == ds.UNREAD, why


def test_washington_gate_blocks_when_the_stretch_is_busy_too(monkeypatch) -> None:
    answer, why = _gate(monkeypatch, "collector")
    assert answer == ds.BLOCKED, why
    assert RULING in why
