"""Where a stored map layer sits against the tax lots (FOLLOWUPS 398).

Gresham's open space layer was drawn a datum step off, and ODOT's, DSL's and
FEMA's servers added one that was not wanted. What is driven: the check finds a
known shift and says nothing where it cannot tell; the fetch asks each declared
layer for the CRS the registry names and moves it by the feet it declares; and
the six layers found off stay declared.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
import shapely
from shapely.affinity import rotate, translate

from flats.ingest.acquire import _spec_sha, acquire, read_manifest
from flats.ingest.sources import PipelineError, load_pipeline

pytestmark = pytest.mark.unit

_spec = importlib.util.spec_from_file_location(
    "flats_layer_offsets", Path(__file__).resolve().parents[2] / "scripts/flats_layer_offsets.py"
)
assert _spec and _spec.loader
offsets = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(offsets)

URL = "https://example.gov/arcgis/rest/services/Zones/MapServer/0"


def lots() -> list[Any]:
    """Two blocks of 50 x 100 ft lots, one of them turned off north."""
    block = [shapely.box(x * 50, y * 100, x * 50 + 50, y * 100 + 100) for x in range(12) for y in range(4)]
    turned = [rotate(b, 25, origin=(0, 0)) for b in block]
    return block + [translate(b, 3_000, 0) for b in turned]


@pytest.mark.parametrize("shift", [(0.0, 0.0), (0.4, -1.7), (3.7, -2.1)])
def test_a_known_shift_is_found(shift: tuple[float, float]) -> None:
    drawn = np.array(lots())
    stored = np.array([translate(g, -shift[0], -shift[1]) for g in lots()[::3]])
    found = offsets.offset(offsets.edges(stored, 15.0), offsets.edges(drawn, 8.0))
    assert (found["dx"], found["dy"]) == pytest.approx(shift, abs=0.21)
    assert found["best"] > 0.95
    assert offsets.verdict(found) == ("ok" if shift == (0.0, 0.0) else "OFF")


def test_a_layer_that_follows_no_lot_line_is_never_called_ok() -> None:
    blob = np.array([shapely.Point(300 + 700 * k, 200).buffer(180, quad_segs=3) for k in range(5)])
    found = offsets.offset(offsets.edges(blob, 15.0), offsets.edges(np.array(lots()), 8.0))
    assert offsets.verdict({**found, "best": min(found["best"], 0.01)}) == "?"
    assert offsets.verdict({"edges": 0, "dx": 0.0, "dy": 0.0, "best": 0.0, "stored": 0.0}) == "?"


def _registry(tmp_path: Path, extra: str) -> Path:
    p = tmp_path / "pipeline.yaml"
    p.write_text(
        f"""working_srid: 2913
display_srid: 4326
jurisdictions:
  or/multnomah/gresham: true
datasets:
  overlay_x:
    kind: arcgis
    label: x
    provides: overlay
    url: {URL}
    fields: [STUDY]
    serves: [or/multnomah/gresham]
{extra}""",
        encoding="utf-8",
    )
    return p


def _server(asked: list[str]) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        if not request.url.path.endswith("/query"):
            return httpx.Response(200, json={"fields": [{"name": "STUDY"}]})
        if request.url.params.get("returnIdsOnly"):
            return httpx.Response(200, json={"objectIdFieldName": "OBJECTID", "objectIds": [1, 2]})
        asked.append(httpx.QueryParams(request.content.decode())["outSR"])
        ring = [[0, 0], [0, 100], [100, 100], [100, 0], [0, 0]]
        return httpx.Response(200, json={"features": [
            {"attributes": {"STUDY": s}, "geometry": {"rings": [ring]}} for s in ("A", "B")
        ]})

    return httpx.Client(transport=httpx.MockTransport(answer))


def _corners(tmp_path: Path, extra: str) -> tuple[list[str], dict[str, tuple[float, float]], dict[str, Any]]:
    asked: list[str] = []
    out = tmp_path / "2026-12-23"
    acquire(load_pipeline(_registry(tmp_path, extra)), out, client=_server(asked), log=lambda _: None)
    entry = read_manifest(out)["datasets"]["overlay_x"]
    doc = json.loads((out / "overlay_x.geojson").read_text(encoding="utf-8"))
    return asked, {
        f["properties"]["STUDY"]: tuple(shapely.geometry.shape(f["geometry"]).bounds[:2]) for f in doc["features"]
    }, entry


def test_a_layer_with_nothing_declared_is_stored_as_the_server_gives_it(tmp_path: Path) -> None:
    asked, at, entry = _corners(tmp_path, "")
    assert asked == ["2913"] and at == {"A": (0, 0), "B": (0, 0)}
    assert entry["fetch_srid"] is None and entry["shift_ft"] is None


def test_a_declared_step_is_asked_for_and_a_declared_shift_is_written(tmp_path: Path) -> None:
    asked, at, entry = _corners(tmp_path, "    fetch_srid: 2269\n    shift_ft: [0.4, -1.7]\n    notes: measured\n")
    assert asked == ["2269"]
    assert at["A"] == at["B"] == pytest.approx((0.4, -1.7))
    assert entry["fetch_srid"] == 2269 and entry["shift_ft"] == [0.4, -1.7]
    assert entry["srid"] == 2913


def test_a_shift_by_attribute_moves_only_the_shapes_it_names(tmp_path: Path) -> None:
    _, at, entry = _corners(tmp_path, "    shift_by: {STUDY: {B: [0.3, -1.7]}}\n    notes: measured\n")
    assert at["A"] == (0, 0) and at["B"] == pytest.approx((0.3, -1.7))
    assert entry["shift_by"] == {"STUDY": {"B": [0.3, -1.7]}}


@pytest.mark.parametrize(
    "extra, says",
    [
        ("    shift_ft: [0.4, -1.7]\n", "notes"),
        ("    shift_ft: [0, -40]\n    notes: measured\n", "not a datum step"),
        ("    shift_by: {OTHER: {B: [0.3, -1.7]}}\n    notes: measured\n", "not fetched"),
        ("    fetch_srid: 2992\n    notes: measured\n", "2269"),
    ],
)
def test_a_careless_declaration_is_refused(tmp_path: Path, extra: str, says: str) -> None:
    with pytest.raises((PipelineError, ValueError), match=says):
        load_pipeline(_registry(tmp_path, extra))


def test_the_layers_found_off_stay_declared() -> None:
    held = load_pipeline().datasets
    assert held["overlay_gresham_open_space"].shift_ft == (0.4, -1.7)
    for key in (
        "overlay_dsl_lwi_wetlands", "overlay_dsl_nwi_wetlands", "overlay_fema_flood",
        "state_highways_odot", "signals_odot",
    ):
        assert held[key].fetch_srid == 2269, key
    # OpenStreetMap's roads were declared too, and are no nearer the middle of
    # the street without the step than with it (FOLLOWUPS 602).
    assert held["osm_roads"].fetch_srid is None and held["osm_roads"].shift_ft is None
    fema = held["overlay_fema_flood"]
    assert {s: fema.shift_of({"DFIRM_ID": s}) for s in ("41051C", "41005C", "410183", "41067C")} == {
        "41051C": (0.3, -1.7), "41005C": (0.3, -1.7), "410183": (0.3, -1.7), "41067C": (0.0, 0.0),
    }


def test_every_layer_of_a_server_that_adds_the_step_asks_without_it() -> None:
    """The step is the server's, so a layer added from one of these later owes
    the same line; one that is measured right would say so here."""
    servers = ("hydro.nationalmap.gov", "/Milwaukie_Zoning/", "maps.dsl.state.or.us", "gis.odot.state.or.us")
    held = {k: d for k, d in load_pipeline().datasets.items() if any(s in (d.url or "") for s in servers)}
    assert len(held) >= 28
    # The USGS network service holds its lines already moved, so the step undoes
    # it: Ash Creek's corner by 1S124DD00301 is Metro's and the nhd layer's only
    # when asked for in the working grid.
    right_as_given = {"overlay_washington_drainage_hazard_nhd", "overlay_title3_offmap_nhd_small"}
    assert {k for k, d in held.items() if "/NHDPlus_HR/" in d.url} == right_as_given
    assert {k for k, d in held.items() if d.fetch_srid != 2269} == right_as_given


def test_a_layer_with_nothing_declared_keeps_its_fingerprint() -> None:
    # The stored snapshots were fetched before the three fields existed; an
    # untouched layer must still read as present, not as edited.
    ds = load_pipeline().datasets["zoning_portland"]
    assert _spec_sha(ds) == _spec_sha(ds.model_copy(update={"fetch_srid": None, "shift_ft": None}))
    assert _spec_sha(ds) != _spec_sha(ds.model_copy(update={"fetch_srid": 2269}))
