"""A past release's plan offered as one more place to look (FOLLOWUPS 526)."""

from __future__ import annotations

import json

import pytest

from flats.fit.rectangle import Orientation, orientation_held
from flats.ingest import foundation_cap as fc
from flats.ingest import known_plan, quadfit
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_passing_plan import _held

pytestmark = pytest.mark.unit


def _plan(s, colour: str) -> dict:
    return {"colour": colour, "way": s.fit.orientation.value, "building": s.drawing["building"], "release": "r1"}


def _run(first, *others):
    """A lot's whole screen answering ``first``, then each of ``others`` at the
    spot asked for, noting how wide that spot was and which way round."""
    asked: list[float] = []
    answers = iter(others)

    def run(lot, designs):
        room = designs[0].stairs
        if room is None:
            return [first]
        xs = [x for x, _ in room.spot]
        assert room.spot_any_angle and lot.searches is not first.lot.searches  # nothing held from the first screen
        assert orientation_held() is first.fit.orientation
        asked.append(max(xs) - min(xs))
        return [next(answers)]

    return run, asked


def _wide(s) -> float:
    xs = [x for x, _ in s.drawing["building"]]
    return max(xs) - min(xs)


def test_a_lot_as_good_as_it_was_is_not_asked(green) -> None:  # noqa: F811
    held = _held(green, fc.NEAR_FLAG)
    for s, plans in ((green, {green.design.key: _plan(green, "green")}), (held, {held.design.key: _plan(green, "yellow")}),
                     (_red(green), {}), (_red(green), {"another": _plan(green, "green")})):
        run, asked = _run(s)
        (out,) = known_plan.screened(s.lot, [s.design], run, plans)
        assert out is s and not asked


def test_a_worse_lot_is_screened_on_its_old_spot_then_a_few_feet_about_it(green) -> None:  # noqa: F811
    """1N135BC01100: the spot itself lost, 3.6 ft over GREEN."""
    red, held = _red(green), _held(green, fc.NEAR_FLAG)
    plans = {green.design.key: _plan(green, "green")}
    run, asked = _run(red, red, green)
    (out,) = known_plan.screened(green.lot, [green.design], run, plans)
    assert out.signed is green.signed and out.drawing is green.drawing
    assert out.foundation[known_plan.KEY] == {
        "release": "r1", "colour": "green", "near_ft": 4.0, "instead_of": red.signed.colour.value}
    assert [round(w - _wide(green), 3) for w in asked] == [0.0, 8.0]
    # The first that is as good as it was ends it; one better than nothing is kept.
    run, asked = _run(red, green)
    assert known_plan.screened(green.lot, [green.design], run, plans)[0].signed is green.signed and len(asked) == 1
    run, asked = _run(red, held, red)
    assert known_plan.screened(green.lot, [green.design], run, plans)[0].signed is held.signed and len(asked) == 2


def test_a_plan_no_better_today_changes_nothing(green) -> None:  # noqa: F811
    """The past says where to look, never what the lot reads."""
    held = _held(green, fc.NEAR_FLAG)
    run, asked = _run(held, held, _red(green))
    (out,) = known_plan.screened(green.lot, [green.design], run, {green.design.key: _plan(green, "green")})
    assert out is held and len(asked) == 2


def test_the_file_keeps_each_lots_best_plan_and_the_newest_of_those(tmp_path) -> None:
    pd = pytest.importorskip("pandas")

    def release(name, *lots):
        rows = [{"TLID": t, "design": "pod", "colour": c, "fit_orientation": "depth_facing",
                 "drawing": json.dumps({"fits": True, "building": [[at, 0.0], [at + 80, 0], [at + 80, 25], [at, 25]]})}
                for t, c, at in lots]
        path = tmp_path / f"{name}.parquet"
        pd.DataFrame(rows).to_parquet(path)
        return name, path

    old = release("r1", ("A  1", "green", 1.0), ("B", "yellow", 1.0), ("C", "red", 1.0), ("D", "yellow", 1.0))
    new = release("r2", ("A  1", "yellow", 2.0), ("B", "yellow", 2.0), ("C", "red", 2.0), ("D", "red", 2.0))
    out = tmp_path / "known.parquet"
    assert known_plan.build([old, new], out) == 3
    held = known_plan.read(out)
    assert {t: (p["pod"]["colour"], p["pod"]["release"], p["pod"]["building"][0][0]) for t, p in held.items()} == {
        "A  1": ("green", "r1", 1.0), "B": ("yellow", "r2", 2.0), "D": ("yellow", "r1", 1.0)}
    assert known_plan.due(out, new[1]) == ["A  1", "D"]
    rows = [{"TLID": "A  1"}, {"TLID": "C"}]
    assert known_plan.with_plans(rows, out) == 1 and known_plan.KEY not in rows[1]
    assert known_plan.of_row(rows[0]) == held["A  1"] and known_plan.of_row(rows[1]) == {}


def test_the_committed_plans_are_ones_the_screen_can_look_for() -> None:
    pytest.importorskip("pandas")
    held = known_plan.read(known_plan.CURRENT)
    assert len(held) > 30_000
    for designs in held.values():
        for plan in designs.values():
            assert plan["colour"] in known_plan.RANK and Orientation(plan["way"]) and len(plan["building"]) >= 4


def test_the_batch_asks_for_the_rows_own_plan(green, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(quadfit, "screen_lot",
                        lambda lot, designs, **kw: [_red(green) if designs[0].stairs is None else green])
    monkeypatch.setattr(quadfit, "lot_from_row", lambda *a: green.lot)
    monkeypatch.setattr(quadfit, "with_steep", lambda lot, terrain: lot)
    monkeypatch.setattr(quadfit, "_WORKER", {
        "rules": type("R", (), {"layers": {}})(), "corridors": {}, "designs": [green.design],
        "policy": None, "relief": None, "step_deg": 1.0})
    plans = json.dumps({green.design.key: _plan(green, "green")})
    assert quadfit._work_chunk([{}])[0]["colour"] == "red"
    row = quadfit._work_chunk([{known_plan.KEY: plans}])[0]
    assert row["colour"] == "green" and known_plan.KEY in json.loads(row["foundation_cap"])
