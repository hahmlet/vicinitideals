"""Driveway spacing read at a street's end (lane driveway-street-end, 2026-12-05).

A frontage on the lot line a public street ends against (a cul-de-sac bulb,
a stub) has no street beside it to class. No code read measures its spacing
from a street end: each measures from an intersection or another access (the
entry's ``street_end`` quotes it). Such a frontage is read by the street that
ends there and spaced from the junctions in reach; anything doubtful stays
unread, never blocked.
"""

from __future__ import annotations

import json
import re

import pytest
from shapely.geometry import LineString, box

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import build
from flats.provenance.store import ProvenanceStore
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

TIGARD = "or/washington/tigard"
PUBLIC = 1500

# The subject lot: 100 ft of frontage along y = Y0, 200 ft deep to the north.
EDGES = json.dumps(
    [
        [X0, Y0, X0 + 100, Y0, "F"],
        [X0 + 100, Y0, X0 + 100, Y0 + 200, "S"],
        [X0 + 100, Y0 + 200, X0, Y0 + 200, "R"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
)
STEM_X = X0 + 50
END_Y = Y0 - 20  # the stub's centreline stops 20 ft short of the frontage


def _scene(
    stem_len: float,
    cross_rank: int,
    *,
    extra: list[tuple[LineString, str, int | None]] = (),
    lots: list = (),
    types: list[int] | None = None,
):
    """A local stub ("ELM CT") running north from a cross street ("MAIN ST",
    two lines noded at the stub's foot) and ending 20 ft short of the lot's
    frontage. ``extra`` lines: ``(line, name, rank or None)``."""
    jy = END_Y - stem_len
    stem = LineString(((STEM_X, jy), (STEM_X, END_Y)))
    west = LineString(((X0 - 600, jy), (STEM_X, jy)))
    east = LineString(((STEM_X, jy), (X0 + 700, jy)))
    lines = [stem, west, east] + [e[0] for e in extra]
    names = ["ELM CT", "MAIN ST", "MAIN ST"] + [e[1] for e in extra]
    ranks = [0, cross_rank, cross_rank] + [e[2] for e in extra]
    ranked = [(g, n, r) for g, n, r in zip(lines, names, ranks) if r is not None]
    cmap = build(
        [TIGARD],
        [g for g, _, _ in ranked],
        ["" for _ in ranked],
        [n for _, n, _ in ranked],
        [g for g, _, _ in ranked],
        [n for _, n, _ in ranked],
        [PUBLIC for _ in ranked],
        [r for _, _, r in ranked],
        key="street_class_tigard",
        access=False,
        by_name=True,
    )
    network = StreetNetwork.build(lines, names)
    t = types if types is not None else [PUBLIC] * len(lines)
    ends = ds.StreetEnds.build(network, t, [False] * len(lines))
    # The stub's neighbours: lots 20 ft either side of its centreline.
    fabric_lots = [
        box(STEM_X - 120, jy + 30, STEM_X - 20, END_Y - 5),
        box(STEM_X + 20, jy + 30, STEM_X + 120, END_Y - 5),
        *lots,
    ]
    return network, cmap, ends, ds.Fabric.build(fabric_lots)


def _read(
    stem_len: float, cross_rank: int, *, with_ends: bool = True, **kw
) -> tuple[str, str]:
    network, cmap, ends, fabric = _scene(stem_len, cross_rank, **kw)
    return ds.read_lot(
        EDGES,
        [0.0],
        network,
        cmap,
        ds.rules_for(TIGARD),
        fabric=fabric,
        ends=ends if with_ends else None,
    )


# --- the reading -------------------------------------------------------------


def test_a_stub_far_from_a_collector_clears() -> None:
    # TDC 18.920.030.I.2: 150 ft from a collector's right-of-way line. The
    # collector junction is 420 ft from the frontage: past 150 + 40 + 40.
    answer, why = _read(400.0, 2)
    assert answer == ds.CLEAR, why
    assert "street end" in why


def test_a_short_stub_by_a_collector_stays_unread() -> None:
    # The collector junction 120 ft from the frontage, inside 230 ft: never
    # blocked on a straight-line distance, only unread.
    answer, why = _read(100.0, 2)
    assert answer == ds.UNREAD, why


def test_a_short_stub_off_a_local_street_clears() -> None:
    # Tigard's intersection rule holds a driveway from collector and arterial
    # streets only: a local junction 120 ft off is no rule's.
    answer, why = _read(100.0, 0)
    assert answer == ds.CLEAR, why


def test_without_the_ends_the_frontage_stays_unread() -> None:
    answer, why = _read(400.0, 2, with_ends=False)
    assert answer == ds.UNREAD, why


def test_a_lot_between_the_end_and_the_frontage_keeps_it_unread() -> None:
    # A neighbour's lot fills the ground between the stub's end and the
    # frontage: the street may not reach this lot at all.
    answer, why = _read(400.0, 2, lots=[box(X0 + 20, END_Y + 2, X0 + 80, Y0 - 1)])
    assert answer == ds.UNREAD, why


def test_a_street_end_facing_a_same_name_end_is_a_gap_not_an_end() -> None:
    # ELM CT runs on north of the lot through a gap the file did not draw
    # (another ELM CT end 260 ft away over open ground): not at its end.
    beyond = LineString(((X0 + 150, Y0 + 240), (X0 + 150, Y0 + 600)))
    answer, why = _read(400.0, 2, extra=[(beyond, "ELM CT", 0)])
    assert answer == ds.UNREAD, why
    # Another street's end there is no gap in this one.
    answer, why = _read(400.0, 2, extra=[(beyond, "OAK CT", 0)])
    assert answer == ds.CLEAR, why


def test_a_frontage_another_street_runs_beside_is_not_read_at_the_end() -> None:
    # A highway no map classes runs 45 ft off the frontage: the lot may front
    # it, not the stub's end.
    near = LineString(((X0 + 70, Y0 - 45), (X0 + 600, Y0 - 45)))
    answer, why = _read(400.0, 2, extra=[(near, "US 26", None)])
    assert answer == ds.UNREAD, why
    # The same highway out of reach of the frontage: the end reads.
    far = LineString(((X0 + 200, Y0 - 45), (X0 + 600, Y0 - 45)))
    answer, why = _read(400.0, 2, extra=[(far, "US 26", None)])
    assert answer == ds.CLEAR, why


def test_a_private_stub_is_not_a_street_end() -> None:
    # RLIS 1700 (private road): not a public street's end.
    answer, why = _read(400.0, 2, types=[1700, PUBLIC, PUBLIC])
    assert answer == ds.UNREAD, why


def test_a_stub_whose_class_is_not_read_stays_unread() -> None:
    network, cmap, ends, fabric = _scene(400.0, 2)
    # A map without the stub: its class unread.
    west = network.geoms[1]
    east = network.geoms[2]
    bare = build(
        [TIGARD],
        [west, east],
        ["", ""],
        ["MAIN ST", "MAIN ST"],
        [west, east],
        ["MAIN ST", "MAIN ST"],
        [PUBLIC, PUBLIC],
        [2, 2],
        key="street_class_tigard",
        access=False,
        by_name=True,
    )
    answer, why = ds.read_lot(
        EDGES, [0.0], network, bare, ds.rules_for(TIGARD), fabric=fabric, ends=ends
    )
    assert answer == ds.UNREAD, why


def test_an_orphan_stub_is_not_read() -> None:
    # A stub that meets nothing at either end: the file does not connect it.
    stem = LineString(((STEM_X, END_Y - 300), (STEM_X, END_Y)))
    network = StreetNetwork.build([stem], ["ELM CT"])
    ends = ds.StreetEnds.build(network, [PUBLIC], [False])
    cmap = build(
        [TIGARD],
        [stem],
        [""],
        ["ELM CT"],
        [stem],
        ["ELM CT"],
        [PUBLIC],
        [0],
        key="street_class_tigard",
        access=False,
        by_name=True,
    )
    assert ds._stem(ends, network, 0) is None and ds._stem(ends, network, 1) is None
    answer, why = ds.read_lot(
        EDGES,
        [0.0],
        network,
        cmap,
        ds.rules_for(TIGARD),
        fabric=ds.Fabric.build([]),
        ends=ends,
    )
    assert answer == ds.UNREAD, why


def test_canby_reads_no_street_end() -> None:
    # Canby's county roads would ask whether the dead-end street is the
    # county's: the entry quotes no street_end, and the end is not read.
    assert ds.rules_for("or/clackamas/canby").street_end is None


# --- StreetEnds --------------------------------------------------------------


def test_ends_and_junctions() -> None:
    network, _cmap, ends, _fabric = _scene(400.0, 2)
    got = {(round(x), round(y)) for x, y in ends.ends}
    # The stub's end, and the cross street's two far ends.
    assert (round(STEM_X), round(END_Y)) in got
    assert (round(STEM_X), round(END_Y - 400)) not in got
    assert len(got) == 3
    assert any(
        abs(x - STEM_X) < 1 and abs(y - (END_Y - 400)) < 1 for x, y in ends.junctions
    )


def test_an_unnoded_tee_is_a_meeting_not_an_end() -> None:
    # The stub's foot touches the cross street's middle with no node there.
    jy = END_Y - 400
    stem = LineString(((STEM_X, jy), (STEM_X, END_Y)))
    cross = LineString(((X0 - 600, jy), (X0 + 700, jy)))
    network = StreetNetwork.build([stem, cross], ["ELM CT", "MAIN ST"])
    ends = ds.StreetEnds.build(network, [PUBLIC, PUBLIC], [False, False])
    got = {(round(x), round(y)) for x, y in ends.ends}
    assert (round(STEM_X), round(jy)) not in got
    assert (round(STEM_X), round(END_Y)) in got


def test_a_private_or_alley_line_ends_nothing_but_still_meets() -> None:
    # A private drive (1700) running on from the stub's end: the stub does
    # not end there (something meets it), and the drive's far end is no
    # public street's end.
    jy = END_Y - 400
    stem = LineString(((STEM_X, jy), (STEM_X, END_Y)))
    drive = LineString(((STEM_X, END_Y), (STEM_X + 200, END_Y)))
    alley = LineString(((STEM_X, jy), (STEM_X - 300, jy)))
    network = StreetNetwork.build([stem, drive, alley], ["ELM CT", "", ""])
    ends = ds.StreetEnds.build(network, [PUBLIC, 1700, PUBLIC], [False, False, True])
    assert ends.ends == ()


def test_load_street_ends_needs_its_columns(tmp_path) -> None:
    import pandas as pd
    import shapely

    stem = LineString(((0, 0), (0, 300)))
    network = StreetNetwork.build([stem], ["ELM CT"])
    path = tmp_path / "s1_streets.parquet"
    pd.DataFrame({"wkb": [shapely.to_wkb(stem)]}).to_parquet(path)
    assert ds.load_street_ends(path, network) is None
    pd.DataFrame(
        {"type": [PUBLIC], "alley": [False], "wkb": [shapely.to_wkb(stem)]}
    ).to_parquet(path)
    got = ds.load_street_ends(path, network)
    assert got is not None and len(got.ends) == 2
    # A file out of step with the network: not read.
    two = StreetNetwork.build(
        [stem, LineString(((5, 0), (5, 300)))], ["ELM CT", "OAK CT"]
    )
    assert ds.load_street_ends(path, two) is None


# --- the citations -----------------------------------------------------------


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def test_every_street_end_quote_prints_its_words() -> None:
    store = ProvenanceStore()
    seen = 0
    for layer, rules in ds.load_rules().items():
        end = rules.street_end
        if end is None:
            continue
        seen += 1
        assert _norm(end.words) in _norm(store.quote(end.quote)), (layer, end.quote)
        if end.quote_also:
            assert _norm(end.words_also) in _norm(store.quote(end.quote_also)), (
                layer,
                end.quote_also,
            )
    assert seen >= 19
