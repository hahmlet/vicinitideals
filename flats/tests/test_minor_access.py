"""Gresham's Minor Access Street, measured (FOLLOWUPS 58; coordinator call
2026-12-05-gresham-minor-access-by-measure).

A5.501(F)1 caps a Minor Access Street at 250 ft (a5.000.public-facilities.txt
#L793), so a lot whose every nearby street end closes a longer dead end is not
at the end of one, and Table 4.0131 note 5's 25 ft maximum does not reach it.
Being minor access only tightens, so these tests pin every way the measure
errs SHORT: the right-of-way margin, a junction of any line, a touching line,
a name change at a bend, and a run that meets nothing.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely
from shapely.geometry import LineString, box

from flats.geom import minor_access as ma
from flats.geom.street_end import (
    REACH_FT,
    STREET_END_FACT,
    observed_street_end,
    street_ends,
)
from flats.ingest.quadfit import S4_COLUMNS, iter_rows, observed_facts

DOC = (
    Path(__file__).resolve().parents[1]
    / "provenance"
    / "docs"
    / "or"
    / "multnomah"
    / "gresham"
)

# A long through street along y=0, its file ends far from every test lot.
WEST = LineString([(-3000, 0), (500, 0)])
EAST = LineString([(500, 0), (4000, 0)])


def _net(lines, types=None, names=None):
    types = types or [1500] * len(lines)
    return ma._Network(
        lines, types, [t == 1600 for t in types], names or ["MAIN"] * len(lines)
    )


def _stub(length: float) -> LineString:
    return LineString([(500, 0), (500, length)])


def test_the_figures_are_the_codes() -> None:
    a5 = (DOC / "a5.000.public-facilities.txt").read_text(encoding="utf-8").splitlines()
    assert "minor access street shall be 250" in " ".join(a5[792].split())
    assert ma.MAX_LENGTH_FT == 250.0
    # Half the widest right-of-way Table A5.501 prints (Major Arterial 104 ft)
    # plus note 2's 4 ft.
    assert "104’" in a5[725]
    assert "increased by 4 feet" in " ".join(a5[759].split())
    assert ma.ROW_MARGIN_FT == (104 + 4) / 2
    pws = (DOC / "pws.txt").read_text(encoding="utf-8").splitlines()
    assert "dead-end street is measured" in " ".join(
        pws[3060].replace("dead- end", "dead-end").split()
    )


def test_a_long_dead_end_is_proven_and_a_short_one_is_not() -> None:
    net = _net([WEST, EAST, _stub(400)], names=["MAIN", "MAIN", "STUB"])
    assert ma.run_length(net, (500, 400)) == pytest.approx(400.0)
    assert ma.proven_long(ma.run_length(net, (500, 400)))
    # 300 ft of centreline is under 250 once the cross street's half
    # right-of-way is taken off.
    net = _net([WEST, EAST, _stub(300)], names=["MAIN", "MAIN", "STUB"])
    assert not ma.proven_long(ma.run_length(net, (500, 300)))
    assert ma.proven_long(ma.MAX_LENGTH_FT + ma.ROW_MARGIN_FT + 0.1)
    assert not ma.proven_long(ma.MAX_LENGTH_FT + ma.ROW_MARGIN_FT)
    assert not ma.proven_long(None)


def test_a_run_through_bends_of_the_same_street_is_one_run() -> None:
    a = LineString([(500, 0), (500, 200)])
    b = LineString([(500, 200), (700, 200)])
    net = _net([WEST, EAST, a, b], names=["MAIN", "MAIN", "STUB", "STUB"])
    assert ma.run_length(net, (700, 200)) == pytest.approx(400.0)


def test_a_name_change_at_a_bend_stops_the_run() -> None:
    a = LineString([(500, 0), (500, 200)])
    b = LineString([(500, 200), (700, 200)])
    net = _net([WEST, EAST, a, b], names=["MAIN", "MAIN", "DAY", "9TH"])
    assert ma.run_length(net, (700, 200)) == pytest.approx(200.0)


def test_a_driveway_junction_cuts_the_run() -> None:
    drive = LineString([(500, 250), (600, 250)])
    lines = [
        WEST,
        EAST,
        LineString([(500, 0), (500, 250)]),
        LineString([(500, 250), (500, 400)]),
        drive,
    ]
    net = _net(
        lines,
        types=[1500, 1500, 1500, 1500, 1800],
        names=["MAIN", "MAIN", "STUB", "STUB", ""],
    )
    assert ma.run_length(net, (500, 400)) == pytest.approx(150.0)


def test_a_line_drawn_across_without_a_shared_vertex_cuts_the_run() -> None:
    across = LineString([(400, 120), (600, 120)])
    net = _net([WEST, EAST, _stub(400), across], names=["MAIN", "MAIN", "STUB", "X"])
    assert ma.run_length(net, (500, 400)) == pytest.approx(280.0, abs=ma.TOUCH_FT + 0.5)
    assert not ma.proven_long(ma.run_length(net, (500, 400)))


def test_a_run_that_meets_no_street_is_not_measured() -> None:
    alone = LineString([(0, 1000), (0, 1300)])
    net = _net([alone], names=["LONE"])
    assert ma.run_length(net, (0, 1000)) is None
    assert ma.run_length(net, (0, 1300)) is None


def test_a_public_end_that_runs_on_as_a_private_road_is_not_cleared() -> None:
    private = LineString([(500, 400), (500, 700)])
    net = _net(
        [WEST, EAST, _stub(400), private],
        types=[1500, 1500, 1500, 1700],
        names=["MAIN", "MAIN", "STUB", "STUB"],
    )
    assert (500, 400) in street_ends(net.lines, [1500, 1500, 1500, 1700], [False] * 4)
    assert not ma.proven_long(ma.run_length(net, (500, 400)))


def _lot_check(lines, names, lot):
    types = [1500] * len(lines)
    ends = street_ends(lines, types, [False] * len(lines))
    tree = shapely.STRtree(shapely.points(np.asarray(ends, dtype=float)))
    return ma.ends_all_long(lot, ends, tree, _net(lines, names=names), {})


def test_every_end_within_reach_must_be_proven() -> None:
    lot = box(480, 400, 520, 460)
    assert _lot_check([WEST, EAST, _stub(400)], ["MAIN", "MAIN", "STUB"], lot) is True
    # A short stub 100 ft east, its end within reach of the lot, keeps it held.
    short = LineString([(600, 0), (600, 240)])
    west2 = LineString([(500, 0), (600, 0)])
    east2 = LineString([(600, 0), (4000, 0)])
    assert (
        _lot_check(
            [WEST, west2, east2, _stub(400), short],
            ["MAIN"] * 3 + ["STUB", "SHORT"],
            lot,
        )
        is False
    )
    # No end within reach: the plain distance answers that lot, not this.
    assert (
        _lot_check(
            [WEST, EAST, _stub(400)],
            ["MAIN", "MAIN", "STUB"],
            box(2000, 600, 2050, 650),
        )
        is None
    )


def test_the_fact_turns_false_only_on_a_proven_long_run() -> None:
    assert observed_street_end(10.0, True) == {STREET_END_FACT: False}
    assert observed_street_end(10.0, False) == {}
    assert observed_street_end(None, None) == {}
    assert observed_street_end(REACH_FT * 2, None) == {STREET_END_FACT: False}
    assert (
        observed_facts({"street_end_ft": 10.0, "street_end_runs_long": np.True_})[
            STREET_END_FACT
        ]
        is False
    )
    for row in (
        {"street_end_ft": 10.0, "street_end_runs_long": False},
        {"street_end_ft": 10.0, "street_end_runs_long": None},
    ):
        assert STREET_END_FACT not in observed_facts(row)


def _write(tmp_path: Path, lots: pd.DataFrame, lines, names) -> tuple[Path, Path, Path]:
    s4, s5o, streets = (
        tmp_path / "s4.parquet",
        tmp_path / "s5o.parquet",
        tmp_path / "s1_streets.parquet",
    )
    lots[[c for c in S4_COLUMNS if c in lots] + ["wkb"]].to_parquet(s4, index=False)
    lots[["TLID"]].to_parquet(s5o, index=False)
    frame = {
        "type": [1500] * len(lines),
        "alley": [False] * len(lines),
        "wkb": [shapely.to_wkb(g) for g in lines],
    }
    if names is not None:
        frame["name"] = names
    pd.DataFrame(frame).to_parquet(streets, index=False)
    return s4, s5o, streets


def test_the_bridge_answers_gresham_only(tmp_path: Path) -> None:
    lots = pd.DataFrame(
        [
            {
                "TLID": "g",
                "jurisdiction": "gresham",
                "zone": "LDR-5",
                "wkb": shapely.to_wkb(box(480, 400, 520, 460)),
            },
            {
                "TLID": "p",
                "jurisdiction": "portland",
                "zone": "RM1",
                "wkb": shapely.to_wkb(box(480, 400, 520, 460)),
            },
        ]
    )
    s4, s5o, streets = _write(
        tmp_path, lots, [WEST, EAST, _stub(400)], ["MAIN", "MAIN", "STUB"]
    )
    got = {r["TLID"]: r for r in iter_rows(s4, s5o, streets=streets)}
    assert got["g"]["street_end_runs_long"] is True
    assert observed_facts(got["g"])[STREET_END_FACT] is False
    assert got["p"]["street_end_runs_long"] is None
    assert STREET_END_FACT not in observed_facts(got["p"])


def test_a_street_file_without_names_measures_nothing(tmp_path: Path) -> None:
    lots = pd.DataFrame(
        [
            {
                "TLID": "g",
                "jurisdiction": "gresham",
                "zone": "LDR-5",
                "wkb": shapely.to_wkb(box(480, 400, 520, 460)),
            }
        ]
    )
    s4, s5o, streets = _write(tmp_path, lots, [WEST, EAST, _stub(400)], None)
    got = next(iter(iter_rows(s4, s5o, streets=streets)))
    assert got["street_end_runs_long"] is None
    assert STREET_END_FACT not in observed_facts(got)
