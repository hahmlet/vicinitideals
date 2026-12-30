"""The state's 100 ft riparian setback measured from the plan drawn
(:mod:`flats.ingest.stream_setback`, FOLLOWUPS 349, rulings.yaml
2026-12-23-state-riparian-from-the-plan): OAR 660-046-0010(3)(a)(A)(iii)
(flats/provenance/docs/or/660/660-046-0010.txt#L38-L39) sets the homes back,
not the lot."""

from __future__ import annotations

import dataclasses
import json

import pytest
import shapely
from shapely.geometry import LineString, Polygon, box

from flats.ingest import quadfit, stream_setback
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.rules.resource_overlays import PERMITS
from flats.score.screen import CLOSER_LOOK_RESOURCE, Triage
from flats.tests.test_quadfit_bridge import (
    X0,
    Y0,
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
    row,
)
from flats.tests.test_split_zone import big_row

pytestmark = pytest.mark.unit

#: A deep lot, its plan at the west end.
LOT = box(0, 0, 400, 100)
COVER = LOT.buffer(1000)
KEY = "state_riparian_nhd"


def _ring(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def _drawing(**over):
    return {
        "fits": True,
        "building": _ring(20, 10, 45, 90),
        "lane": _ring(45, 10, 57, 90),
        "court": _ring(57, 10, 100, 90),
        "drive": None,
        **over,
    }


def _held(monkeypatch, lines=Polygon(), areas=Polygon(), cover=COVER) -> None:
    monkeypatch.setattr(stream_setback, "held", lambda: (lines, areas, cover))


def _stream(x: float) -> LineString:
    return LineString([(x, -900), (x, 900)])


# --- which flags, on which lots -------------------------------------------


def test_every_state_riparian_flag_but_molallas_is_measured() -> None:
    keys = {p.key for p in PERMITS if stream_setback.measured_by_plan(p.key)}
    assert keys == {
        "state_riparian_nhd",
        "state_riparian_nhd_area",
        "state_riparian_nhd_lake",
        "state_riparian_clackamas",
        "state_riparian_clackamas_area",
        "state_riparian_canby",
        "state_riparian_sandy",
        "state_riparian_medium_area",
    }


def test_split_takes_only_the_states_flags(monkeypatch) -> None:
    _held(monkeypatch)
    keys = ("pdx_ezone_c", KEY, "metro_wetlands", "state_riparian_molalla")
    assert stream_setback.split(keys, LOT) == (
        ("pdx_ezone_c", "metro_wetlands", "state_riparian_molalla"),
        (KEY,),
    )


def test_split_leaves_a_lot_the_file_does_not_cover(monkeypatch) -> None:
    _held(monkeypatch, cover=LOT.buffer(120))
    assert stream_setback.split((KEY,), LOT) == ((KEY,), ())
    assert stream_setback.split((KEY,), None) == ((KEY,), ())


# --- the plan's distance --------------------------------------------------


@pytest.mark.parametrize("gap,clear", [(300, True), (125.5, True), (124, False), (100, False), (0, False)])
def test_a_stream_is_measured_at_125_ft(monkeypatch, gap, clear) -> None:
    _held(monkeypatch, lines=_stream(100 + gap))
    assert stream_setback.stands_clear(_drawing()) is clear


@pytest.mark.parametrize("gap,clear", [(125, True), (100.5, True), (99, False), (0, False)])
def test_a_river_or_lake_is_measured_at_100_ft(monkeypatch, gap, clear) -> None:
    _held(monkeypatch, areas=box(100 + gap, -900, 900, 900))
    assert stream_setback.stands_clear(_drawing()) is clear


def test_clear_of_the_line_but_not_of_the_river(monkeypatch) -> None:
    _held(monkeypatch, lines=_stream(300), areas=box(190, -900, 500, 900))
    assert not stream_setback.stands_clear(_drawing())


@pytest.mark.parametrize("part", ["lane", "court", "drive"])
def test_one_part_too_near_holds_the_plan(monkeypatch, part) -> None:
    _held(monkeypatch, lines=_stream(250))
    assert stream_setback.stands_clear(_drawing())
    assert not stream_setback.stands_clear(_drawing(**{part: _ring(57, 0, 130, 12)}))


@pytest.mark.parametrize("off,clear", [(134, True), (132, False)])
def test_the_doors_steps_count_out_from_the_long_walls(monkeypatch, off, clear) -> None:
    """Six risers run 97 in out (config/foundation.yaml): a building 132 ft
    from the stream's line has steps within 125."""
    _held(monkeypatch, lines=_stream(20 - off))
    assert stream_setback.stands_clear(_drawing()) is clear


def test_no_steps_run_out_of_the_short_walls(monkeypatch) -> None:
    _held(monkeypatch, lines=LineString([(-900, -118), (900, -118)]))
    bare = {k: None for k in ("lane", "court", "drive")}
    assert stream_setback.stands_clear(_drawing(**bare))


def test_a_drive_that_crosses_itself_counts_whole(monkeypatch) -> None:
    _held(monkeypatch, lines=_stream(250))
    bow = [[60, 0], [140, 12], [140, 0], [60, 12], [60, 0]]
    assert not stream_setback.stands_clear(_drawing(drive=bow))


@pytest.mark.parametrize("drawing", [None, {}, _drawing(fits=False), _drawing(building=None)])
def test_no_plan_is_not_clear(monkeypatch, drawing) -> None:
    _held(monkeypatch)
    assert not stream_setback.stands_clear(drawing)


def test_a_plan_whose_reach_leaves_the_file_is_not_clear(monkeypatch) -> None:
    _held(monkeypatch, cover=box(-80, -900, 900, 900))
    assert not stream_setback.stands_clear(_drawing())


# --- the bridge and the finished answer -----------------------------------


def _lot(monkeypatch, **flags):
    return quadfit.lot_from_row(row(jurisdiction="portland", lot_wkb=shapely.to_wkb(LOT), **flags))


def test_the_bridge_holds_the_flag_off_for_the_plan(monkeypatch) -> None:
    _held(monkeypatch)
    lot = _lot(monkeypatch, ovl_state_riparian_nhd=True, ovl_metro_wetlands=True)
    assert lot.stream_setback == (KEY,)
    assert lot.facts.resource_permits == ("metro_wetlands",)


def test_the_bridge_keeps_the_flag_off_the_file(monkeypatch) -> None:
    _held(monkeypatch, cover=Polygon())
    lot = _lot(monkeypatch, ovl_state_riparian_nhd=True)
    assert lot.stream_setback == () and lot.facts.resource_permits == (KEY,)


@dataclasses.dataclass(frozen=True)
class _Screening:
    triage: Triage
    reasons: tuple[str, ...] = ()
    flags: tuple = ()


@dataclasses.dataclass(frozen=True)
class _Answer:
    screening: _Screening
    signed: _Screening


def _answer(triage: Triage, *reasons: str) -> _Answer:
    x = _Screening(triage, reasons)
    return _Answer(x, x)


def test_a_clear_plan_is_left_as_it_came(monkeypatch) -> None:
    _held(monkeypatch, lines=_stream(400))
    s = _answer(Triage.green)
    assert stream_setback.checked(s, (KEY,), _drawing()) is s


def test_a_near_plan_gets_the_permit_flag_back(monkeypatch) -> None:
    _held(monkeypatch, lines=_stream(200))
    got = stream_setback.checked(_answer(Triage.green), (KEY,), _drawing())
    for x in (got.screening, got.signed):
        assert x.triage is Triage.yellow and x.reasons == (CLOSER_LOOK_RESOURCE,)
        (flag,) = x.flags
        assert flag.code == "RESOURCE-PERMIT" and KEY in flag.key and flag.source == "mapped"


@pytest.mark.parametrize("triage", [Triage.red, Triage.yellow, Triage.unknown])
def test_the_flag_back_moves_no_other_colour(monkeypatch, triage) -> None:
    _held(monkeypatch)
    got = stream_setback.checked(_answer(triage, "X"), (KEY,), None)
    assert got.signed.triage is triage and got.signed.reasons == ("X", CLOSER_LOOK_RESOURCE)


def test_a_lot_with_no_state_flag_is_not_asked(monkeypatch) -> None:
    s = _answer(Triage.green)
    assert stream_setback.checked(s, (), None) is s


# --- the held file --------------------------------------------------------

#: Two Portland lots as rel28 drew them (EPSG:2913).
CLEAR = {  # 1S1E21BD  -02300: 157.7 ft from the nearest stream line.
    "fits": True,
    "building": [[7639368.3, 665466.2], [7639319.1, 665529.3], [7639299.4, 665513.9], [7639348.6, 665450.8], [7639368.3, 665466.2]],
    "lane": [[7639345.9, 665448.7], [7639296.6, 665511.7], [7639287.2, 665504.3], [7639336.4, 665441.3], [7639345.9, 665448.7]],
    "court": [[7639319.1, 665529.3], [7639292.6, 665563.1], [7639253.2, 665532.4], [7639279.7, 665498.5], [7639319.1, 665529.3]],
}
NEAR = {  # 1N1E02DD  -00200: 174 ft from the line, 48.5 ft from the river.
    "fits": True,
    "building": [[7653229.0, 709301.1], [7653205.3, 709293.4], [7653230.0, 709217.3], [7653253.8, 709225.0], [7653229.0, 709301.1]],
    "lane": [[7653254.8, 709221.7], [7653231.1, 709214.0], [7653234.8, 709202.6], [7653258.5, 709210.3], [7653254.8, 709221.7]],
    "court": [[7653269.9, 709314.4], [7653229.0, 709301.1], [7653258.5, 709210.3], [7653299.4, 709223.6], [7653269.9, 709314.4]],
}


METRO = {  # 1S1E20DB  -01300: 128.4 ft from the federal line, 94.3 ft from Metro's.
    "fits": True,
    "building": [[7635760.3, 663938.8], [7635682.7, 663958.1], [7635676.7, 663933.9], [7635754.3, 663914.6], [7635760.3, 663938.8]],
    "lane": [[7635764.3, 663954.8], [7635686.7, 663974.1], [7635683.8, 663962.4], [7635761.4, 663943.1], [7635764.3, 663954.8]],
    "court": [[7635688.7, 663982.4], [7635647.0, 663992.8], [7635634.9, 663944.3], [7635676.7, 663933.9], [7635688.7, 663982.4]],
}


def test_another_map_s_stream_or_a_wetland_beside_it_holds_the_plan() -> None:
    """The federal map alone raised the flag; it is not enough to drop it."""
    assert not stream_setback.stands_clear(METRO)
    data = json.loads((AREAS_ROOT / stream_setback.FILE).read_text(encoding="utf-8"))
    layers = data["source"]["layers"]
    assert {"state_riparian_nhd", "washington_drainage_hazard_metro", "gresham_streams"} <= set(layers["line"])
    assert {"state_riparian_nhd_area", "dsl_nwi_wetlands", "dsl_lwi_wetlands", "metro_wetlands"} <= set(layers["area"])
    store = ProvenanceStore()
    assert "wetlands within the riparian area boundary" in store.quote("or/660/660-023-0090.txt#L14")


def test_the_real_file_on_two_real_plans() -> None:
    lines, areas, cover = stream_setback.held()
    assert not lines.is_empty and not areas.is_empty and not cover.is_empty
    assert stream_setback.stands_clear(CLEAR)
    assert not stream_setback.stands_clear(NEAR)


# --- the whole screen -----------------------------------------------------


def _roomy_row() -> dict:
    """big_row's lot at 140 x 220, where the plan fits."""
    w, d = 140, 220
    ring = [(X0, Y0), (X0 + w, Y0), (X0 + w, Y0 + d), (X0, Y0 + d), (X0, Y0)]
    edges = [[*a, *b, role] for a, b, role in zip(ring, ring[1:], "FSRS")]
    return {
        **big_row(jurisdiction="oregon_city", zone="R-6", ovl_state_riparian_clackamas=True),
        "area_sqft": w * d,
        "frontage_ft": w,
        "lot_width_ft": w,
        "lot_depth_ft": d,
        "edges_json": json.dumps(edges),
        "lot_wkb": shapely.to_wkb(box(X0, Y0, X0 + w, Y0 + d)),
    }


@pytest.fixture
def screened(monkeypatch, corpus, policies):  # noqa: F811
    def run(lines):
        _held(monkeypatch, lines=lines, cover=box(X0 - 5000, Y0 - 5000, X0 + 5000, Y0 + 5000))
        lot = quadfit.lot_from_row(_roomy_row(), corpus.layers)
        assert lot.stream_setback == ("state_riparian_clackamas",)
        (s,) = quadfit.screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
        return s

    return run


def test_the_screen_asks_the_plan_it_shows(screened) -> None:
    far = screened(LineString([(X0 - 3000, Y0 - 3000), (X0 - 3000, Y0 + 3000)]))
    near = screened(LineString([(X0 - 60, Y0 - 3000), (X0 - 60, Y0 + 3000)]))
    assert far.drawing["fits"] and far.drawing == near.drawing
    for x in (far.screening, far.signed):
        assert CLOSER_LOOK_RESOURCE not in x.reasons
    for x in (near.screening, near.signed):
        assert CLOSER_LOOK_RESOURCE in x.reasons and x.triage is not Triage.green
        assert [f.key for f in x.flags if f.code == "RESOURCE-PERMIT"] == ["@|state_riparian_clackamas"]


def test_neither_form_works_where_the_stream_permit_holds_the_lot(screened) -> None:
    """The forms are recorded before the permit is asked for good: the lot
    page and its filter said "works as both" on a lot held YELLOW."""
    far = screened(LineString([(X0 - 3000, Y0 - 3000), (X0 - 3000, Y0 + 3000)]))
    near = screened(LineString([(X0 - 60, Y0 - 3000), (X0 - 60, Y0 + 3000)]))
    for form in (quadfit.APARTMENT, quadfit.TOWNHOMES):
        assert "RESOURCE-PERMIT" not in [f["code"] for f in far.forms[form].get("flags", ())]
        assert near.forms[form]["colour"] != "green"
        assert "RESOURCE-PERMIT" in [f["code"] for f in near.forms[form]["flags"]]
    assert near.forms["works_as"] == "neither"


@pytest.mark.parametrize("module,name,nth", [
    ("drive_elsewhere", "replaced", 1), ("drive_elsewhere", "replaced", 2), ("drive_elsewhere", "replaced", 3),
    ("drive_elsewhere", "replaced", 4), ("drive_elsewhere", "replaced", 5), ("drive_elsewhere", "replaced", 6),
    ("drive_elsewhere", "replaced", 7), ("drive_elsewhere", "replaced", 8),
    ("each_reading", "checked", 1), ("steps_elsewhere", "opened", 1),
])
@pytest.mark.parametrize("stream_x,held", [(-60, False), (-560, True)])
def test_a_plan_a_late_step_moves_is_measured_where_it_ends_up(monkeypatch, screened, module, name, nth, stream_x, held) -> None:
    """The drive search (FOLLOWUPS 318), the search for several holds at once
    (325, 376, 388, 518, 526, 624: the same function's later calls) and the other readings may show another
    plan than the first: here each stands it 500 ft west, onto a stream the first
    stood clear of, or off one it stood beside."""
    line = LineString([(X0 + stream_x, Y0 - 3000), (X0 + stream_x, Y0 + 3000)])
    stays = screened(line)
    assert (CLOSER_LOOK_RESOURCE in stays.signed.reasons) is not held
    module = getattr(quadfit, module)
    was = getattr(module, name)
    calls = []

    def moved(lot, *args, **kwargs):
        calls.append(lot)
        if len(calls) != nth:
            return was(lot, *args, **kwargs)

        def west(s):
            drawing = {
                k: [[x - 500, y] for x, y in v] if k in stream_setback.RINGS and v else v for k, v in s.drawing.items()
            }
            return dataclasses.replace(s, drawing=drawing)

        return [west(s) for s in was(lot, *args, **kwargs)]

    monkeypatch.setattr(module, name, moved)
    got = screened(line)
    # A search added beside these is one more call to move the plan at.
    assert len(calls) == (8 if name == "replaced" else 1)
    assert got.drawing["building"][0][0] == pytest.approx(stays.drawing["building"][0][0] - 500)
    for x in (got.screening, got.signed):
        assert (CLOSER_LOOK_RESOURCE in x.reasons) is held
    forms = quadfit.finished_forms(got)
    worn = forms[forms["kept"]]
    assert worn["colour"] == got.signed.colour.value
    assert any(f["code"] == "RESOURCE-PERMIT" for f in worn.get("flags", ())) is held
