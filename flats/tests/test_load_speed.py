"""The bridge's loading, made faster, reads what it read before.

The readings asked of many points or rows at once are held here to the same
readings asked one at a time, on streets drawn at random and on the awkward
ones (a line of two parts, a point at a line's drawn end, two lines as near as
each other). ``scripts/flats_loader_proof.py`` proves the whole loading the
same on real lots; these say which piece moved.
"""

from __future__ import annotations

import dataclasses
import math
import random
import sys

import pytest
import shapely
from shapely.geometry import LineString, MultiLineString, Point

from flats.geom import corridor, durham_apron, street_class
from flats.geom.corridor import Lines
from flats.geom.durham_apron import StreetNetwork, chain_junctions, frontage_chains
from flats.geom.edges import bearing_delta, bearing_deg
from flats.ingest import load_rows


def _streets(seed: int, n: int = 160) -> tuple[list, list[str]]:
    """A rough street grid: bent lines, most meeting at shared corners."""
    rng = random.Random(seed)
    at = {
        (i, j): (i * 260.0 + rng.uniform(-25, 25), j * 300.0 + rng.uniform(-25, 25))
        for i in range(9) for j in range(9)
    }
    lines, names = [], []
    for (i, j), p in at.items():
        for k, q in (((i + 1, j), at.get((i + 1, j))), ((i, j + 1), at.get((i, j + 1)))):
            if q is None or rng.random() < 0.08:
                continue
            mid = ((p[0] + q[0]) / 2 + rng.uniform(-12, 12), (p[1] + q[1]) / 2 + rng.uniform(-12, 12))
            lines.append(LineString([p, mid, q]))
            names.append(f"NE {'STREET' if k[0] == i else 'AVENUE'} {i if k[0] == i else j} ST")
    lines.append(MultiLineString([[(-100, 40), (60, 45)], [(90, 45), (900, 60)]]))
    names.append("SE SPLIT ST")
    lines.append(LineString([(100, 5), (1500, 1400)]))
    names.append("")
    return lines[:n], names[:n]


def _edges(seed: int, n: int = 250) -> list[tuple[float, float, float, float]]:
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        x, y, turn = rng.uniform(-50, 2200), rng.uniform(-50, 2500), rng.uniform(-8, 8) + rng.choice([0, 90])
        long = rng.choice([8, 30, 60, 120, 400])
        out.append((x, y, x + long * math.cos(math.radians(turn)), y + long * math.sin(math.radians(turn))))
    return out


def test_many_points_at_once_read_as_each_point_alone() -> None:
    lines, names = _streets(1)
    streets = Lines.build(lines, names)
    read = 0
    for edge in _edges(2):
        points, own = street_class._samples(edge)
        each = [corridor._fronted(p, own, streets) for p in points]
        assert corridor.fronted_each(points, own, streets) == each
        assert list(corridor.fronts_of(edge, points, own, streets)) == each
        assert list(corridor.fronts_of(edge, points, own, streets)) == each  # kept
        for reach in (60.0, 150.0):
            assert corridor.abreast_of(points, own, streets, reach) == [
                [(i, streets.lines[i].distance(p)) for i in streets.near(p, reach)
                 if corridor._abreast(streets.lines[i], p, own, reach)]
                for p in points
            ]
        on = [(p, s) for p, s in zip(points, each) if s is not None]
        if on:
            read += len(on)
            feet = corridor.feet_of([p for p, _ in on], [s for _, s in on], streets)
            assert [f.wkb for f in feet] == [
                streets.lines[s].interpolate(streets.lines[s].project(p)).wkb for p, s in on
            ]
    assert read > 300


def test_a_point_past_a_drawn_end_and_two_streets_as_near() -> None:
    twins = Lines.build([LineString([(0, 20), (100, 20)]), LineString([(0, -20), (100, -20)])], ["A ST", "B ST"])
    points = [Point(0, 0), Point(50, 0), Point(100, 0), Point(130, 0)]
    got = corridor.fronted_each(points, 0.0, twins)
    assert got == [corridor._fronted(p, 0.0, twins) for p in points]
    assert got[0] is None and got[1] is not None and got[2] is None and got[3] is None
    assert corridor.fronted_each([], 0.0, twins) == []
    assert corridor.fronted_each(points, 0.0, Lines.build([], [])) == [None] * 4


def test_the_streets_near_a_map_are_those_its_whole_buffer_meets() -> None:
    lines, names = _streets(3)
    roads = street_class._Roads(Lines.build(lines, names), tuple(names), (1500,) * len(names))
    rng = random.Random(4)
    for _ in range(60):
        x, y = rng.uniform(-400, 2500), rng.uniform(-400, 2800)
        drawn = [
            LineString([(x, y), (x + rng.uniform(-300, 300), y + rng.uniform(-300, 300)), (x + 350, y + 20)]),
            LineString([(x + 40, y - 60), (x + 60, y + 90)]),
        ]
        for reach in (20.0, 210.0):
            zone = shapely.unary_union(drawn).buffer(reach)
            assert street_class._roads_near(drawn, roads, reach) == [
                i for i, g in enumerate(roads.lines.lines) if g.intersects(zone)
            ]


def _junctions_one_by_one(chain, streets, apron_width_ft, clearance_ft):
    """:func:`chain_junctions` as it stood before the meetings were kept: every
    pair of streets met again for every lot, every road asked of every edge."""
    reach = durham_apron.FRONT_REACH_FT + clearance_ft + durham_apron.DEFAULT_CROSS_STREET_HALF_ROW_FT + apron_width_ft
    line_of = {e: LineString(((e.x1, e.y1), (e.x2, e.y2))) for e in chain}
    chain_line = LineString([(chain[0].x1, chain[0].y1), *((e.x2, e.y2) for e in chain)])
    run = max(chain, key=lambda e: e.length_ft).bearing_deg
    eligible = [
        e for e in chain
        if e.length_ft >= apron_width_ft or bearing_delta(e.bearing_deg, run) <= durham_apron._PARALLEL_TOL_DEG
    ]
    nearest: set[str] = set()
    for e in eligible:
        middle = line_of[e].interpolate(line_of[e].length / 2.0)
        ranked = []
        for i in streets.tree.query(middle, predicate="dwithin", distance=durham_apron.FRONT_REACH_FT):
            b = durham_apron._bearing(streets.geoms[i], middle)
            if b is not None and bearing_delta(e.bearing_deg, b) <= durham_apron._PARALLEL_TOL_DEG:
                ranked.append((streets.geoms[i].distance(middle), i))
        if not ranked:
            return None
        nearest.update(streets.names[i] for d, i in ranked if d <= min(ranked)[0] + 1e-6 and streets.names[i])
    parallel: set[int] = set()
    for i in streets.tree.query(chain_line.buffer(durham_apron.FRONT_REACH_FT), predicate="intersects"):
        road = streets.geoms[i]
        for e in eligible:
            if road.distance(line_of[e]) > durham_apron.FRONT_REACH_FT:
                continue
            end = shapely.get_coordinates(shapely.shortest_line(line_of[e], road))[-1]
            b = durham_apron._bearing(road, Point(*end))
            if b is not None and bearing_delta(e.bearing_deg, b) <= durham_apron._PARALLEL_TOL_DEG:
                parallel.add(int(i))
                break
    out: dict[tuple[float, float], set[int]] = {}
    for p in parallel:
        if nearest and streets.names[p] and streets.names[p] not in nearest:
            continue
        for i in map(int, streets.tree.query(chain_line.buffer(reach), predicate="intersects")):
            if i == p:
                continue
            one, two = streets.geoms[p], streets.geoms[i]
            for at in shapely.get_parts(shapely.intersection(one, two)):
                if at.geom_type != "Point" or at.is_empty:
                    continue
                a, b = durham_apron._bearing(two, at), durham_apron._bearing(one, at)
                if a is None or b is None or bearing_delta(a, b) <= durham_apron._COLLINEAR_TOL_DEG:
                    continue
                if at.distance(chain_line) > reach:
                    continue
                if streets.names[p] and streets.names[p] == streets.names[i] and durham_apron._bend(streets, one, two, at):
                    continue
                out.setdefault((round(at.x, 6), round(at.y, 6)), set()).add(i)
    return {k: tuple(sorted(v)) for k, v in out.items()}


def test_the_junctions_kept_by_street_are_those_met_lot_by_lot() -> None:
    lines, names = _streets(5)
    streets = StreetNetwork.build(lines, names)
    met = unread = 0
    for x1, y1, x2, y2 in _edges(6, 400):
        bend = (x2 + (x2 - x1) * 0.4, y2 + (y2 - y1) * 0.4 + 5)
        for edges in ([[x1, y1, x2, y2, "F"]], [[x1, y1, x2, y2, "F"], [x2, y2, *bend, "F"]]):
            for chain in frontage_chains(edges, [bearing_deg(x1, y1, x2, y2)]):
                want = _junctions_one_by_one(chain, streets, 20.0, 100.0)
                got = chain_junctions(chain, streets, 20.0, 100.0)
                if want is None:
                    unread += 1
                    assert got is None
                    continue
                assert {j.point: j.others for j in got} == want
                met += len(want)
    assert met > 50 and unread > 50


def test_a_map_read_as_drawn_never_takes_the_other_readings_answer() -> None:
    # Two maps of one city, one ranking the streets it leaves out: the answers
    # kept for one are not handed to the other, whichever is asked first.
    quiet = street_class.build(
        ["or/clackamas/milwaukie"], [LineString([(0, 400), (300, 400)])], ["OAK ST"], ["other"],
        [LineString([(0, 0), (300, 0)])], ["MAIN ST"], [1500], ranks=[2], unlisted=0, unlisted_osm=False,
    )
    edge = (50.0, 25.0, 150.0, 25.0)
    for _ in range(2):
        assert street_class.edge_rank(edge, quiet) == 0
        assert street_class.edge_rank(edge, street_class.as_drawn(quiet)) is None
        assert street_class.edge_rank(edge, dataclasses.replace(quiet, unlisted=3)) == 3
    assert street_class.as_drawn(quiet) is street_class.as_drawn(quiet)
    plain = street_class.as_drawn(quiet)
    assert street_class.as_drawn(plain) is plain


def test_lines_travel_without_what_was_worked_out_from_them() -> None:
    import pickle

    lines, names = _streets(7)
    streets = Lines.build(lines, names)
    corridor.fronts_of((0.0, 20.0, 100.0, 20.0), *street_class._samples((0.0, 20.0, 100.0, 20.0)), streets)
    streets.memo["a"] = 1
    back = pickle.loads(pickle.dumps(streets))
    assert back.lines == streets.lines and back.names == streets.names
    assert not back.memo and not back._fronts


def test_the_kept_maps_are_let_go_once_the_lots_are_loaded() -> None:
    cmap = street_class.build(
        ["or/x/y"], [LineString([(0, 0), (300, 0)])], ["collector"], ["MAIN ST"],
        [LineString([(0, 0), (300, 0)])], ["MAIN ST"], [1500], ranks=[2],
    )
    street_class.edge_rank((50.0, 25.0, 150.0, 25.0), cmap)
    assert any(r.cmap is cmap for r in street_class._READ.values())
    street_class.forget_maps()
    assert not street_class._READ


# --- the rows ----------------------------------------------------------------------


def test_the_rows_come_back_in_order_and_the_log_says_how_far(monkeypatch) -> None:
    monkeypatch.setattr(load_rows, "PROGRESS_ROWS", 10)
    monkeypatch.setattr(load_rows, "CHUNK_ROWS", 5)
    said: list[str] = []
    assert load_rows.each(range(35), lambda v: v * 2, label="doubling", log=said.append, jobs=1) == [
        v * 2 for v in range(35)
    ]
    assert len(said) == 4 and "10 of 35 lots" in said[0] and "35 lots in" in said[-1]
    assert load_rows.each([], str, label="none") == []


def test_a_reading_that_takes_a_run_of_rows_answers_for_each() -> None:
    assert load_rows.each_run([3, 1, 2], lambda run: [v + 1 for v in run], label="one more") == [4, 2, 3]
    with pytest.raises(ValueError, match="2 answers for 3 rows"):
        load_rows.each_run([3, 1, 2], lambda run: [0, 0], label="short")


def test_a_few_rows_are_read_in_the_parent() -> None:
    assert load_rows.jobs_for(10) == 1
    assert load_rows.jobs_for(10, asked=8) == 1


linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="children are forked on Linux only")


@linux
def test_the_children_are_as_many_as_memory_holds(monkeypatch) -> None:
    free = [64.0]
    monkeypatch.setattr("flats.ingest.batch.available_gb", lambda: free[0])
    many = load_rows.FEW_ROWS
    assert load_rows.jobs_for(many, asked=5) == 5
    monkeypatch.setenv(load_rows.JOBS_ENV, "3")
    assert load_rows.jobs_for(many) == 3
    free[0] = load_rows.RESERVE_GB + 2 * load_rows.JOB_GB
    assert load_rows.jobs_for(many) == 2
    free[0] = 0.5
    assert load_rows.jobs_for(many) == 1


@linux
def test_children_answer_as_the_parent_would(monkeypatch) -> None:
    monkeypatch.setattr(load_rows, "CHUNK_ROWS", 7)
    monkeypatch.setattr(load_rows, "FEW_ROWS", 0)
    monkeypatch.setattr("flats.ingest.batch.available_gb", lambda: 64.0)
    rows = [{"n": n, "ft": n / 3} for n in range(100)]
    read = lambda r: (r["n"], repr(r["ft"]), [None, r["ft"]])  # noqa: E731
    assert load_rows.each(rows, read, label="x", jobs=3) == [read(r) for r in rows]


@linux
def test_a_child_that_fails_or_dies_fails_the_run(monkeypatch) -> None:
    import os

    monkeypatch.setattr(load_rows, "CHUNK_ROWS", 5)
    monkeypatch.setattr(load_rows, "FEW_ROWS", 0)
    monkeypatch.setattr("flats.ingest.batch.available_gb", lambda: 64.0)
    parent = os.getpid()

    def bad(n: int) -> int:
        if n == 13 and os.getpid() != parent:
            raise ValueError("lot thirteen")
        return n

    def dies(n: int) -> int:
        if n == 13 and os.getpid() != parent:
            os._exit(9)
        return n

    with pytest.raises(RuntimeError, match="lot thirteen"):
        load_rows.each(range(40), bad, label="x", jobs=2)
    with pytest.raises(RuntimeError, match="died"):
        load_rows.each(range(40), dies, label="x", jobs=2)
