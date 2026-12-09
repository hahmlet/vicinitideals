"""FOLLOWUPS 219 parking-layout trial switch (flats/score/parking_trial.py).

The trial must be inert unless FLATS_PARKING_TRIAL names a mode: merging the
prototype cannot change a colour."""

from __future__ import annotations

import pytest

from flats.designs.model import load_catalog
from flats.score import parking_trial, turns
from flats.score.turns import UNSEARCHED, Shape


def test_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(parking_trial.ENV, raising=False)
    assert parking_trial.mode() == ""
    catalog = load_catalog().active()
    got = parking_trial.designs(catalog)
    assert [d.id for d in got] == [d.id for d in catalog]
    assert [d.parking for d in got] == [d.parking for d in catalog]
    sentinel = object()
    assert parking_trial.rules(sentinel) is sentinel


def test_unknown_mode_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(parking_trial.ENV, "tandem")
    with pytest.raises(ValueError):
        parking_trial.mode()


def test_off_leaves_turn_ledger_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(parking_trial.ENV, raising=False)
    shape = Shape(4, 22.5, 9.0, 20.0, 12.0, 5.0)
    assert parking_trial.is_parallel(shape)
    # Off: the standard ledger answers (and it holds no parallel row).
    assert turns.fixes(shape) is UNSEARCHED


def test_parallel_unsearched_never_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(parking_trial.ENV, "parallel")
    parking_trial._ledger.cache_clear()
    monkeypatch.setattr(parking_trial, "LEDGER_PATH", parking_trial.LEDGER_PATH.with_name("nope.json"))
    shape = Shape(4, 21.0, 8.0, 24.0, 12.0, 5.0)
    assert turns.fixes(shape) is UNSEARCHED
    parking_trial._ledger.cache_clear()


def test_modes_rename_designs(monkeypatch: pytest.MonkeyPatch) -> None:
    catalog = load_catalog().active()
    monkeypatch.setenv(parking_trial.ENV, "bare")
    bare = parking_trial.designs(catalog)
    assert all(d.id.endswith("-bare") for d in bare)
    assert all(d.parking.stalls_per_unit.floor == 0.0 for d in bare)
    monkeypatch.setenv(parking_trial.ENV, "parallel")
    par = parking_trial.designs(catalog)
    assert all(d.id.endswith("-parallel") for d in par)
    assert all(d.parking.stall_depth_ft == parking_trial.TURNABLE_DEPTH_FT for d in par)


def test_parallel_restores_ninety_outside_read_places(monkeypatch: pytest.MonkeyPatch) -> None:
    from flats.encode.load import load_trusted

    monkeypatch.setenv(parking_trial.ENV, "parallel")
    catalog = load_catalog().active()
    parking_trial.designs(catalog)
    ruleset = load_trusted(strict=False).rules
    trial = parking_trial.rules(ruleset)
    # Gresham is not read for the row: its court stays 90 degrees deep.
    got = trial.resolve("or/multnomah/gresham", "LDR-7")
    width, depth, aisle = parking_trial._ninety()
    assert got.get("parking_stall_depth_ft") >= depth
    pdx = trial.resolve("or/multnomah/portland", "R2.5")
    assert pdx.get("parking_stall_depth_ft") == parking_trial.TURNABLE_DEPTH_FT
    assert pdx.get("parking_stall_width_ft") == parking_trial.TURNABLE_CURB_FT

