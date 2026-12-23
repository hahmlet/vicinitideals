"""Clackamas County's stream corridor measured off the ground model
(:mod:`flats.ingest.stream_corridor`, FOLLOWUPS 349, rulings.yaml
2026-12-23-clackamas-corridor-measured): ZDO Table 709-1
(flats/provenance/docs/or/clackamas/_unincorporated/zdo.709.txt#L27-L36)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
import shapely
from affine import Affine
from shapely.geometry import LineString, box, mapping

from flats.ingest import stream_corridor
from flats.ingest.quadfit import held_permits_on
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
FT = 0.3048
KEY = "clackamas_wqra_nhd"


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("wqra", ROOT / "scripts" / "flats_clackamas_wqra_measured.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Ground:
    """A ground model over a plane whose height turns only on x (feet)."""

    def __init__(self, height, missing: bool = False):
        self.height, self.missing = height, missing
        self._fwd = self

    def transform(self, x, y):
        return np.asarray(x) * FT, np.asarray(y) * FT

    def _to(self, geom, _):
        return shapely.transform(geom, lambda c: c * FT)

    def _fine(self, bounds, strict=False):
        if self.missing:
            return None
        x0, y0, x1, y1 = (int(np.floor(bounds[0])), int(np.floor(bounds[1])), int(np.ceil(bounds[2])), int(np.ceil(bounds[3])))
        xs = (np.arange(x0, x1) + 0.5) / FT
        z = np.tile(np.array([self.height(x) for x in xs]) * FT, (y1 - y0, 1))
        return z, Affine(1, 0, x0, 0, -1, y1)


STREAM = LineString([(0, -100), (0, 100)])
LOT = box(210, -40, 300, 40)


def _bank(start: float, run: float, pct: float):
    return lambda x: float(np.clip(x - start, 0, run)) * pct / 100


def test_the_code_measures_the_slope_out_from_the_water() -> None:
    store = ProvenanceStore()
    text = " ".join(store.quote("or/clackamas/_unincorporated/zdo.709.txt#L27-L36").split())
    assert "< 25 percent" in text and "50 feet" in text and "200 feet[3]" in text
    assert "until slope is less than 25 percent or a point 150 feet from the starting point" in text
    assert "containing a Water Quality Resource Area" in store.quote("or/clackamas/_unincorporated/zdo.709.txt#L7")


@pytest.mark.parametrize(
    ("height", "ends"),
    [
        (lambda x: 0.0, 25 + 50),  # flat: 50 ft from the channel's edge, 25 out
        (lambda x: 0.2 * abs(x), 25 + 50),  # 20 percent
        (lambda x: 0.3 * abs(x), 25 + 200),  # 30 percent all the way
        (lambda x: -0.3 * abs(x), 25 + 200),  # downhill reads the same
        # A bank that starts well past where the code has stopped measuring.
        (_bank(110, 60, 40), 25 + 50),
    ],
)
def test_the_corridor_s_end(script, height, ends) -> None:
    assert script.corridor_ft(_Ground(height), STREAM, LOT, 25.0) == ends


def test_a_steep_bank_puts_the_corridor_50_ft_past_its_top(script) -> None:
    got = script.corridor_ft(_Ground(_bank(0, 100, 40)), STREAM, LOT, 25.0)
    assert 150 <= got <= 180  # the top at 100, a slanted line reading it later, and 50


def test_one_gentle_step_does_not_stop_the_reading(script) -> None:
    def benched(x):
        return _bank(0, 50, 40)(x) + _bank(72, 50, 40)(x)

    assert script.corridor_ft(_Ground(benched), STREAM, LOT, 25.0) >= 122 + 50


def test_an_area_starts_at_its_own_edge(script) -> None:
    assert script.corridor_ft(_Ground(lambda x: 0.0), box(-20, -100, 0, 100), LOT, 0.0) == 50


def test_ground_not_modelled_is_no_reading(script) -> None:
    assert script.corridor_ft(_Ground(lambda x: 0.0, missing=True), STREAM, LOT, 25.0) is None


# --- the release ----------------------------------------------------------


def _row(geom=LOT, **over):
    return {"jurisdiction": "clackamas_unincorporated", "lot_wkb": shapely.to_wkb(geom), f"ovl_{KEY}": True, **over}


@pytest.fixture
def measured(monkeypatch, tmp_path):
    def hold(gap: float, state: float, geom=LOT):
        path = tmp_path / stream_corridor.FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        feature = {"properties": {"tlid": "x", "gap_ft": gap, "state_gap_ft": state}, "geometry": mapping(geom)}
        path.write_text(json.dumps({"features": [feature]}), encoding="utf-8")
        monkeypatch.setattr("flats.rules.loader.AREAS_ROOT", tmp_path)
        stream_corridor.clear.cache_clear()

    yield hold
    stream_corridor.clear.cache_clear()


@pytest.mark.parametrize(
    ("gap", "state", "held"),
    [
        (75.0, 25.0, ()),
        (10.0, 0.1, ()),
        (9.9, 25.0, (KEY,)),  # nearer than the margin
        (-15.0, 25.0, (KEY,)),  # inside the corridor
        (30.0, 0.0, (KEY,)),  # inside the state's 100 ft
    ],
)
def test_a_lot_is_let_go_only_clear_of_both(measured, gap, state, held) -> None:
    measured(gap, state)
    assert held_permits_on(_row()) == held


def test_a_lot_not_measured_or_redrawn_since_stays_held(measured) -> None:
    measured(75.0, 25.0)
    assert held_permits_on(_row(box(1000, 0, 1100, 100))) == (KEY,)
    assert held_permits_on(_row(box(200, -40, 300, 40))) == (KEY,)
    assert held_permits_on(_row(lot_wkb=None)) == (KEY,)


def test_only_the_county_s_five_stream_and_wetland_flags_go(measured) -> None:
    measured(75.0, 25.0)
    on = {f"ovl_{k}": True for k in (*stream_corridor.KEYS, "clackamas_wqra", "fema_sfha", "dsl_nwi_wetlands")}
    left = held_permits_on(_row(**on))
    assert {"clackamas_wqra", "fema_sfha", "dsl_nwi_wetlands"} <= set(left) and not set(left) & set(stream_corridor.KEYS)
    assert not stream_corridor.released(_row(jurisdiction="milwaukie"))


def test_the_real_file() -> None:
    data = json.loads((AREAS_ROOT / stream_corridor.FILE).read_text(encoding="utf-8"))
    lots = {f["properties"]["tlid"]: f for f in data["features"]}
    stream_corridor.clear.cache_clear()

    def ask(tlid: str) -> bool:
        return stream_corridor.released(_row(shapely.geometry.shape(lots[tlid]["geometry"])))

    assert ask("21E13BA01100")  # flat, 180 ft off
    assert ask("21E12BD03000")  # a bank ending 105 ft out, 205 ft off
    assert not ask("21E12BA05400")  # 58.6 ft off
    assert not ask("21E12BD02500")  # the stream is on it
    # Inside Clackamas County Service District No. 1: never measured.
    assert not {"22E07DA01701", "12E33BB04100", "12E30DA01000", "12E32DD03600"} & set(lots)
