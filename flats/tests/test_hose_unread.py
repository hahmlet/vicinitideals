"""A lot whose hose nobody measured says so and is never GREEN (rel34 reading L)."""

from __future__ import annotations

import json

import pytest

from flats.ingest import hose_unread
from flats.score import flags as flag_plan
from flats.tests.test_assign import DESIGNS, GHOST, MEASURED, _bridge_row, world  # noqa: F401

pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")
pytestmark = pytest.mark.unit

OPEN = "stories,fire_access_ft,far"


def _flag(code: str) -> str:
    return json.dumps([{"code": code, "key": "x|y", "by": "FACT_UNOBSERVED"}], separators=(",", ":"))


def _held(**over):
    frame = pd.DataFrame([_bridge_row(MEASURED, DESIGNS[1], unchecked=OPEN, **over)])
    out, lots, green = hose_unread.held(frame)
    return out.iloc[0], lots, green, frame


def test_a_yellow_whose_hose_was_left_out_says_so() -> None:
    """1S304CB13000: YELLOW on its lot width, the hose unchecked, no word of it."""
    row, lots, green, _ = _held(colour="yellow", if_signed="unknown", if_signed_reasons="FACT_UNOBSERVED", flags=_flag("MEASURE-LOT-WIDTH-LINE"))
    said = json.loads(row["flags"])
    assert [f["code"] for f in said] == ["MEASURE-LOT-WIDTH-LINE", hose_unread.FLAG]
    assert said[-1]["key"] == f"{MEASURED}|{DESIGNS[1]}" and "not measured" in said[-1]["source"]
    assert row["colour"] == "yellow" and row["if_signed_reasons"] == "FACT_UNOBSERVED"  # named once
    assert lots == [MEASURED] and green == []


def test_no_lot_goes_out_green_with_its_hose_unmeasured() -> None:
    row, lots, green, _ = _held(colour="green", triage="green")
    assert (row["colour"], row["triage"], row["if_signed"]) == ("yellow", "unknown", "unknown")
    assert lots == green == [MEASURED]
    reg = flag_plan.registry()
    assert reg[hose_unread.FLAG].severity >= flag_plan.colour_rules().yellow_at_severity


@pytest.mark.parametrize("code", hose_unread.SAID)
def test_a_row_that_says_why_already_is_left_alone(code) -> None:
    row, lots, _, frame = _held(colour="yellow", flags=_flag(code))
    assert lots == [] and row["flags"] == frame.iloc[0]["flags"]


def test_a_red_row_and_one_whose_hose_was_measured_are_left_alone() -> None:
    assert _held(colour="red")[1] == []
    frame = pd.DataFrame([_bridge_row(MEASURED, DESIGNS[0], unchecked="stories"), _bridge_row(MEASURED, DESIGNS[1], unchecked=None)])
    out, lots, _ = hose_unread.held(frame)
    assert out is frame and lots == []


def test_the_map_step_asks_it_last(world, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from flats.ingest import maintained_street
    from flats.ingest.assign import assign

    monkeypatch.setattr(maintained_street, "asked", lambda _frame: set())  # no lot lines here to ask it of
    path = world["bridge"] / "lots.parquet"
    frame = pd.read_parquet(path)
    frame.loc[frame["TLID"].isin([MEASURED, GHOST]), "unchecked"] = OPEN
    frame.loc[frame["TLID"] == GHOST, "colour"] = "red"
    frame.to_parquet(path, index=False)
    meta = assign(world["normalized"], world["bridge"], world["out"])
    out = pd.read_parquet(world["out"] / "lots.parquet")
    assert set(out[out["TLID"] == MEASURED]["colour"]) == {"yellow"}
    assert set(out[out["TLID"] == GHOST]["colour"]) == {"red"}
    assert meta["assign"]["hose_unread_lots"] == 1 and meta["assign"]["hose_unread_were_green"] == [MEASURED]
