"""Partial re-screen: select a scope, splice it into the last run, audit a full run against it."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest.quadfit import scope_mask
from flats.ingest.splice import MAX_AGE_DAYS, MAX_SPLICES, audit, due, report, splice

LOTS = [("W1", "Wood Village", "TC"), ("W2", "Wood Village", "LR"), ("T1", "Troutdale", "R7"), ("G1", "Gresham", "TC")]


def bridge(path: Path, verdicts: dict[str, str], *, s4: str = "s4.parquet", s5o: str = "s5o.parquet", **meta) -> Path:
    """A bridge directory: one row per lot x design, the lots named in ``verdicts``."""
    path.mkdir(parents=True)
    rows = [
        {"TLID": t, "jurisdiction": j, "zone": z, "design": d, "triage": verdicts[t], "if_signed": verdicts[t]}
        for t, j, z in LOTS
        if t in verdicts
        for d in ("pod56x36@2", "pod80x25@2")
    ]
    pd.DataFrame(rows).to_parquet(path / "lots.parquet", index=False)
    base = {"s4": s4, "s5o": s5o, "sample": None, "limit": None, "jurisdictions": [], "zones": [], "tlids": []}
    (path / "meta.json").write_text(json.dumps({**base, **meta}), encoding="utf-8")
    return path


ALL_RED = {t: "red" for t, _, _ in LOTS}


def test_a_zone_is_named_with_its_city_because_the_code_repeats() -> None:
    frame = pd.DataFrame(LOTS, columns=["TLID", "jurisdiction", "zone"])

    assert scope_mask(frame) is None
    assert list(frame[scope_mask(frame, zones=["Wood Village:TC"])]["TLID"]) == ["W1"]
    assert list(frame[scope_mask(frame, jurisdictions=["Troutdale"], tlids=["G1"])]["TLID"]) == ["T1", "G1"]
    with pytest.raises(ValueError, match="jurisdiction"):
        scope_mask(frame, zones=["TC"])


def test_a_splice_replaces_only_the_lots_the_partial_run_screened(tmp_path: Path) -> None:
    base = bridge(tmp_path / "full", ALL_RED, finished_at="2026-09-25T00:00:00+00:00")
    part = bridge(tmp_path / "wv", {"W1": "green"}, zones=["Wood Village:TC"], finished_at="2026-09-26T00:00:00+00:00")

    meta = splice(base, part, tmp_path / "out", change="WV TC front 10")

    got = pd.read_parquet(tmp_path / "out" / "lots.parquet")
    assert len(got) == 8
    assert dict(zip(got["TLID"], got["if_signed"])) == {"W1": "green", "W2": "red", "T1": "red", "G1": "red"}
    assert meta["lineage"]["full"]["bridge"] == str(base.resolve())
    assert [s["change"] for s in meta["lineage"]["splices"]] == ["WV TC front 10"]
    # The spliced run is not itself partial: the loader and the next splice see a whole county.
    assert meta["zones"] == [] and meta["lots"] == 4


@pytest.mark.parametrize("base_law, part_law", [("2026-12-16", "2027-01-01"), ("2027-01-01", "2026-12-23"), (None, "2027-01-01")])
def test_a_splice_carries_the_later_law_not_the_bases(tmp_path: Path, base_law, part_law) -> None:
    """rel31 to rel39 all said 2026-12-16, their first base's day. A run with
    lots under the 2027 law must say so, or nothing stops it going live early."""
    full = bridge(tmp_path / "full", ALL_RED, **({"law_on": base_law, "law_in_force": []} if base_law else {}))
    part = bridge(tmp_path / "part", {"W1": "green"}, zones=["Wood Village:TC"], law_on=part_law, law_in_force=["new"])
    meta = splice(full, part, tmp_path / "out", change="249")
    assert meta["law_on"] == "2027-01-01"
    assert meta["law_in_force"] == (["new"] if part_law == "2027-01-01" else [])
    assert meta["lineage"]["splices"][-1]["law_on"] == part_law


def test_splices_chain_on_one_full_run(tmp_path: Path) -> None:
    base = bridge(tmp_path / "full", ALL_RED)
    one = splice(base, bridge(tmp_path / "p1", {"W1": "green"}, tlids=["W1"]), tmp_path / "s1", change="one")
    two = splice(tmp_path / "s1", bridge(tmp_path / "p2", {"G1": "yellow"}, tlids=["G1"]), tmp_path / "s2", change="two")

    assert one["lineage"]["full"] == two["lineage"]["full"]
    assert [s["change"] for s in two["lineage"]["splices"]] == ["one", "two"]
    got = pd.read_parquet(tmp_path / "s2" / "lots.parquet")
    assert dict(zip(got["TLID"], got["if_signed"]))["W1"] == "green"


@pytest.mark.parametrize(
    "base_meta, part_meta, why",
    [
        ({}, {}, "no scope"),
        ({"sample": 20000}, {"tlids": ["W1"]}, "sample"),
        ({}, {"tlids": ["W1"], "limit": 10}, "sample"),
        ({"jurisdictions": ["Troutdale"]}, {"tlids": ["W1"]}, "itself partial"),
        ({"s4": "other.parquet"}, {"tlids": ["W1"]}, "s4 differs"),
    ],
)
def test_a_splice_refuses_runs_that_do_not_describe_the_same_county(tmp_path: Path, base_meta, part_meta, why) -> None:
    base = bridge(tmp_path / "full", ALL_RED, **base_meta)
    part = bridge(tmp_path / "p", {"W1": "green"}, **part_meta)

    with pytest.raises(SystemExit, match=why):
        splice(base, part, tmp_path / "out", change="x")


def _measured(path: Path, rows: dict[str, float]) -> str:
    pd.DataFrame({"TLID": list(rows), "area_sqft": list(rows.values())}).to_parquet(path, index=False)
    return str(path)


def test_a_partial_run_may_measure_from_files_that_only_add_its_own_lots(tmp_path: Path) -> None:
    """quadfit kept a zone it used to drop (the state middle housing law, 2026-09-30):
    every old lot measured the same, the new ones are the partial run's scope."""
    s4a = _measured(tmp_path / "s4a.parquet", {"W1": 1.0, "W2": 2.0})
    s4b = _measured(tmp_path / "s4b.parquet", {"W1": 1.0, "W2": 2.0, "T1": 3.0})
    s5a = _measured(tmp_path / "s5a.parquet", {"W1": 1.0, "W2": 2.0})
    s5b = _measured(tmp_path / "s5b.parquet", {"W1": 1.0, "W2": 2.0, "T1": 3.0})
    base = bridge(tmp_path / "full", {"W1": "red", "W2": "red"}, s4=s4a, s5o=s5a)
    part = bridge(tmp_path / "p", {"T1": "yellow"}, s4=s4b, s5o=s5b, tlids=["T1"])

    meta = splice(base, part, tmp_path / "out", change="T1 measured")

    assert meta["s4"] == s4b and meta["s5o"] == s5b
    assert meta["lineage"]["splices"][-1]["measured"] == {"s4": s4b, "s5o": s5b}
    got = pd.read_parquet(tmp_path / "out" / "lots.parquet")
    assert dict(zip(got["TLID"], got["if_signed"])) == {"W1": "red", "W2": "red", "T1": "yellow"}


@pytest.mark.parametrize(
    "grown, why",
    [
        ({"W1": 1.5, "W2": 2.0, "T1": 3.0}, "changed 'area_sqft'"),
        ({"W1": 1.0, "T1": 3.0}, "missing"),
        ({"W1": 1.0, "W2": 2.0, "T1": 3.0, "G1": 4.0}, "outside the partial run's scope"),
    ],
)
def test_measurement_files_that_change_an_old_lot_are_another_county(tmp_path: Path, grown, why) -> None:
    s4a = _measured(tmp_path / "s4a.parquet", {"W1": 1.0, "W2": 2.0})
    s4b = _measured(tmp_path / "s4b.parquet", grown)
    base = bridge(tmp_path / "full", {"W1": "red", "W2": "red"}, s4=s4a)
    part = bridge(tmp_path / "p", {"T1": "yellow"}, s4=s4b, tlids=["T1"])

    with pytest.raises(SystemExit, match=why):
        splice(base, part, tmp_path / "out", change="x")


def test_a_full_re_screen_is_due_after_enough_splices_or_enough_days() -> None:
    fresh = "2026-09-25T00:00:00+00:00"
    now = datetime(2026, 9, 30, tzinfo=timezone.utc)

    def meta(n: int, finished: str) -> dict:
        return {"lineage": {"full": {"finished_at": finished}, "splices": [{}] * n}}

    assert due({}, now=now) == []
    assert due(meta(1, fresh), now=now) == []
    assert "partial re-screens" in due(meta(MAX_SPLICES, fresh), now=now)[0]
    assert "days ago" in due(meta(1, "2026-08-01T00:00:00+00:00"), now=now)[0]
    # Steph, 2026-10-29: a full re-screen every two weeks (FOLLOWUPS 124)
    assert (MAX_AGE_DAYS, MAX_SPLICES) == (14, 10)
    assert due(meta(1, "2026-09-17T00:00:00+00:00"), now=now) == []
    assert "14 days ago" in due(meta(1, "2026-09-16T00:00:00+00:00"), now=now)[0]


def test_the_audit_accepts_a_move_no_change_declared_as_a_known_unknown(tmp_path: Path) -> None:
    # Steph's example: a change "only in Wood Village" also moved a Troutdale lot.
    base = bridge(tmp_path / "full", ALL_RED)
    splice(base, bridge(tmp_path / "wv", {"W1": "green"}, jurisdictions=["Wood Village"]), tmp_path / "s", change="WV")
    full = bridge(tmp_path / "next", {**ALL_RED, "W1": "green", "T1": "yellow"})

    got = audit(tmp_path / "s", full)

    assert got.changes == ("WV",)
    assert sum(got.in_scope.values()) == 0
    assert got.out_of_scope[("if_signed", "red", "yellow")] == 2
    assert {m["TLID"] for m in got.moves} == {"T1"}
    text = report(got)
    assert "known unknowns" in text and "Troutdale R7: 2" in text


def test_the_audit_flags_a_full_run_that_disagrees_with_a_splice_on_its_own_lots(tmp_path: Path) -> None:
    base = bridge(tmp_path / "full", ALL_RED)
    splice(base, bridge(tmp_path / "wv", {"W1": "green"}, tlids=["W1"]), tmp_path / "s", change="WV")
    full = bridge(tmp_path / "next", ALL_RED)

    got = audit(tmp_path / "s", full)

    assert got.in_scope[("triage", "green", "red")] == 2
    assert not got.out_of_scope


def test_the_audit_needs_a_full_run(tmp_path: Path) -> None:
    base = bridge(tmp_path / "full", ALL_RED)
    splice(base, bridge(tmp_path / "wv", {"W1": "green"}, tlids=["W1"]), tmp_path / "s", change="WV")

    with pytest.raises(SystemExit, match="not a full"):
        audit(tmp_path / "s", tmp_path / "wv")


def test_a_partial_run_may_re_measure_the_lots_it_screened(tmp_path: Path) -> None:
    """rel10b (2026-11-18): s4 re-run with the wide-road street line and s5o with the
    FEMA layer that gained Portland's own study change the rows of the lots the
    partial run re-screens. Those rows are replaced whole, so the splice takes them;
    a changed row on a lot the partial run did not screen is still another county."""
    s4a = _measured(tmp_path / "s4a.parquet", {"W1": 1.0, "W2": 2.0, "T1": 3.0})
    s4b = _measured(tmp_path / "s4b.parquet", {"W1": 1.5, "W2": 2.0, "T1": 3.0})
    s4c = _measured(tmp_path / "s4c.parquet", {"W1": 1.5, "W2": 2.5, "T1": 3.0})
    base = bridge(tmp_path / "full", {"W1": "green", "W2": "red", "T1": "red"}, s4=s4a)
    part = bridge(tmp_path / "p", {"W1": "yellow"}, s4=s4b, tlids=["W1"])

    meta = splice(base, part, tmp_path / "out", change="W1 re-measured")

    assert meta["s4"] == s4b
    assert meta["lineage"]["splices"][-1]["measured"] == {"s4": s4b}
    got = pd.read_parquet(tmp_path / "out" / "lots.parquet")
    assert dict(zip(got["TLID"], got["if_signed"])) == {"W1": "yellow", "W2": "red", "T1": "red"}

    wider = bridge(tmp_path / "p2", {"W1": "yellow"}, s4=s4c, tlids=["W1"])
    with pytest.raises(SystemExit, match="1 measured lots changed 'area_sqft' outside"):
        splice(base, wider, tmp_path / "out2", change="x")


def test_a_new_measurement_column_splices_only_when_declared(tmp_path: Path) -> None:
    """The item 50 site twins: the partial's s5o adds a column and changes no old
    one. Undeclared it is another county; declared it splices and is recorded."""
    s5a = _measured(tmp_path / "s5a.parquet", {"W1": 1.0, "W2": 2.0})
    pd.read_parquet(s5a).assign(ovl_x_site=[True, False]).to_parquet(tmp_path / "s5b.parquet", index=False)
    s5b = str(tmp_path / "s5b.parquet")
    base = bridge(tmp_path / "full", {"W1": "red", "W2": "red"}, s5o=s5a)
    part = bridge(tmp_path / "p", {"W1": "yellow"}, s5o=s5b, tlids=["W1"])

    with pytest.raises(SystemExit, match="different columns"):
        splice(base, part, tmp_path / "out", change="x")
    with pytest.raises(SystemExit, match="different columns"):
        splice(base, part, tmp_path / "out", change="x", added_columns=("ovl_y_site",))
    meta = splice(base, part, tmp_path / "out", change="twins", added_columns=("ovl_x_site",))

    assert meta["s5o"] == s5b
    assert meta["lineage"]["splices"][-1]["added_columns"] == ["ovl_x_site"]


def test_a_declared_column_does_not_excuse_a_changed_old_one(tmp_path: Path) -> None:
    s5a = _measured(tmp_path / "s5a.parquet", {"W1": 1.0, "W2": 2.0})
    pd.DataFrame({"TLID": ["W1", "W2"], "area_sqft": [1.0, 9.0], "ovl_x_site": [True, False]}).to_parquet(
        tmp_path / "s5b.parquet", index=False
    )
    base = bridge(tmp_path / "full", {"W1": "red", "W2": "red"}, s5o=s5a)
    part = bridge(tmp_path / "p", {"W1": "yellow"}, s5o=str(tmp_path / "s5b.parquet"), tlids=["W1"])

    with pytest.raises(SystemExit, match="changed 'area_sqft'"):
        splice(base, part, tmp_path / "out", change="x", added_columns=("ovl_x_site",))


def _reading(path: Path, tlids: list[str]) -> str:
    """An institutional reading (flats.ingest.institutional) naming ``tlids`` whole."""
    pd.DataFrame(
        {
            "county": "multnomah", "TLID": tlids, "category": "school", "share": 1.0,
            "source": "osm", "name": "x", "whole_tlid": True,
        }
    ).to_parquet(path, index=False)
    return str(path)


def test_an_added_lot_the_institutional_reading_names_is_red_not_missing(tmp_path: Path) -> None:
    """The as-if re-run kept a zone and with it a school lot. The bridge leaves
    institutional lots out of the scan, so the lot has no rows -- and the splice used
    to refuse ('outside the partial run's scope'). A full run answers it RED through
    assign's reading; so must the splice, and the reading must travel with it."""
    s4a = _measured(tmp_path / "s4a.parquet", {"W1": 1.0, "W2": 2.0})
    s4b = _measured(tmp_path / "s4b.parquet", {"W1": 1.0, "W2": 2.0, "T1": 3.0, "G1": 4.0})
    old = _reading(tmp_path / "old.parquet", ["W2"])
    new = _reading(tmp_path / "new.parquet", ["G1"])
    base = bridge(tmp_path / "full", {"W1": "red", "W2": "red"}, s4=s4a, institutional=old)
    # Scope: T1 and G1; G1 is institutional so only T1 was screened.
    part = bridge(tmp_path / "p", {"T1": "yellow"}, s4=s4b, tlids=["T1", "G1"], institutional=new)

    meta = splice(base, part, tmp_path / "out", change="as-if")

    got = pd.read_parquet(tmp_path / "out" / "lots.parquet")
    assert "G1" not in set(got["TLID"])  # no bridge rows, as in a full run
    from flats.ingest.institutional import skip_tlids

    assert skip_tlids(Path(meta["institutional"])) == {"W2", "G1"}  # RED in assign, base's kept
    assert meta["lineage"]["splices"][-1]["institutional_added"] == 1


def test_an_added_lot_nothing_accounts_for_still_refuses(tmp_path: Path) -> None:
    s4a = _measured(tmp_path / "s4a.parquet", {"W1": 1.0})
    s4b = _measured(tmp_path / "s4b.parquet", {"W1": 1.0, "T1": 3.0, "G1": 4.0})
    new = _reading(tmp_path / "new.parquet", ["W2"])  # names some other lot
    base = bridge(tmp_path / "full", {"W1": "red"}, s4=s4a)
    part = bridge(tmp_path / "p", {"T1": "yellow"}, s4=s4b, tlids=["T1", "G1"], institutional=new)

    with pytest.raises(SystemExit, match="outside the partial run's scope"):
        splice(base, part, tmp_path / "out", change="x")


def test_the_bridge_refuses_a_lot_list_mixed_with_a_whole_city_or_zone(capsys) -> None:
    """scope_mask ORs its selectors: --tlid-file + --jurisdiction screened whole cities."""
    from flats.ingest.quadfit import main, mixed_scope

    assert mixed_scope([], [], ["T1"]) is None
    assert mixed_scope(["Gresham"], ["Wood Village:TC"], []) is None
    assert "OR-ed" in mixed_scope(["Gresham"], [], ["T1"])
    assert "OR-ed" in mixed_scope([], ["Wood Village:TC"], ["T1"])
    with pytest.raises(SystemExit) as stop:
        main(["--jurisdiction", "Gresham", "--tlid", "T1", "--out", "unused"])
    assert stop.value.code == 2 and "cannot be combined" in capsys.readouterr().err


def test_remeasure_red_lets_a_red_lot_outside_the_scope_carry_a_new_measurement(tmp_path: Path) -> None:
    """rel16 bound, 2026-12-04: a quadfit re-run filled ~79,000 missing widths county-wide,
    mostly on RED lots the bound did not re-screen. --remeasure-red lets those RED lots
    carry the new measurement and keep RED (only a gain can be missed); a non-RED lot
    outside the scope still refuses, and the splice owes a full re-screen."""
    s4a = _measured(tmp_path / "s4a.parquet", {"W1": 1.0, "W2": 2.0, "G1": 4.0})
    s4b = _measured(tmp_path / "s4b.parquet", {"W1": 1.0, "W2": 2.5, "G1": 4.0, "T1": 3.0})
    base = bridge(tmp_path / "full", {"W1": "red", "W2": "red", "G1": "green"}, s4=s4a)
    part = bridge(tmp_path / "p", {"T1": "yellow"}, s4=s4b, tlids=["T1"])

    with pytest.raises(SystemExit, match="changed 'area_sqft'"):
        splice(base, part, tmp_path / "plain", change="x")
    meta = splice(base, part, tmp_path / "out", change="x", remeasure_red=True)

    assert meta["lineage"]["splices"][-1]["remeasured_red"] == {"s4": {"area_sqft": 1}}
    got = pd.read_parquet(tmp_path / "out" / "lots.parquet")
    assert dict(zip(got["TLID"], got["if_signed"])) == {"W1": "red", "W2": "red", "G1": "green", "T1": "yellow"}
    assert any("remeasure-red" in why for why in due(meta))

    # A lot whose rows read yellow (assign may still colour it RED) has no GREEN to keep: allowed.
    base_y = bridge(tmp_path / "full_y", {"W1": "red", "W2": "yellow", "G1": "green"}, s4=s4a)
    meta_y = splice(base_y, part, tmp_path / "out_y", change="x", remeasure_red=True)
    assert meta_y["lineage"]["splices"][-1]["remeasured_red"] == {"s4": {"area_sqft": 1}}

    s4c = _measured(tmp_path / "s4c.parquet", {"W1": 1.0, "W2": 2.0, "G1": 4.5, "T1": 3.0})
    part2 = bridge(tmp_path / "p2", {"T1": "yellow"}, s4=s4c, tlids=["T1"])
    with pytest.raises(SystemExit, match="changed 'area_sqft'"):
        splice(base, part2, tmp_path / "out2", change="x", remeasure_red=True)
