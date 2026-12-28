"""A scan runs on one geometry library, the one its code was proven on (FOLLOWUPS 574)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from flats.geom import library
from flats.ingest import pool, quadfit

ROOT = Path(__file__).resolve().parents[2]


def test_the_pin_the_lock_and_the_check_name_one_version() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    assert [p["version"] for p in lock["package"] if p["name"] == "shapely"] == [library.SHAPELY]
    extras = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    asked = {name: [d for d in deps if d.startswith("shapely")] for name, deps in extras.items()}
    assert {k: v for k, v in asked.items() if v} == {
        "flats": [f"shapely=={library.SHAPELY}"], "gis": [f"shapely=={library.SHAPELY}"],
    }


def test_this_machine_runs_the_library_the_code_was_proven_on() -> None:
    """Fails on a machine not upgraded yet: docs/ops/compute-pool.md, 'Moving the geometry library'."""
    library.refuse_another()


def test_another_version_is_refused(monkeypatch) -> None:
    for name, other in (("__version__", "2.1.2"), ("geos_version_string", "3.13.1")):
        with monkeypatch.context() as m:
            m.setattr(library.shapely, name, other)
            with pytest.raises(RuntimeError, match=other.replace(".", r"\.")):
                library.refuse_another()


def test_a_run_asks_before_it_screens(monkeypatch) -> None:
    """:func:`quadfit.run` calls the check, after the lots are read and before a road or a lot is."""
    import inspect

    body = inspect.getsource(quadfit.run)
    assert body.index("library.refuse_another()") < body.index("fire_roads = build_fire_roads(")


def test_a_worker_on_another_version_is_no_match(monkeypatch) -> None:
    ours = pool.stamp({})
    assert ours["geometry"] == library.loaded() and pool.stamp_mismatch(ours, pool.stamp({})) == []
    monkeypatch.setattr(library.shapely, "__version__", "2.1.2")
    assert pool.stamp_mismatch(ours, pool.stamp({})) == ["geometry"]
    # A worker of code that does not say is no match either.
    assert pool.stamp_mismatch(ours, {k: v for k, v in ours.items() if k != "geometry"}) == ["geometry"]
