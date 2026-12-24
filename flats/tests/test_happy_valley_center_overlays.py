"""Happy Valley's two center overlays (FOLLOWUPS 232, hv-trace-232, 2026-11-29;
Steph 2026-11-30, "Green with a warning").

The Pleasant Valley Neighborhood Center (HVMC 16.36) and Carver Riverfront
Center (16.37) overlays apply "to all properties within the area shown on"
a code figure, and inside them development needs a master plan (Chapter
16.65: rights-of-way, corridors, trails, a park, 20 percent useable open
space) or, in Carver under five acres, a showing of 16.37.040's alignments.
Nothing here measures that ground. It was held YELLOW 2026-11-29; Steph
2026-11-30 (rulings.yaml 2026-11-30-happy-valley-center-overlays-green-flag)
made it GREEN with HAPPY-VALLEY-CENTER-PLAN, below the yellow line, the
2026-10-15 clear-objective pattern: a lot any other hold keeps off GREEN
keeps its colour.

The PVNC area is the city's own layer (it matches Figure 16.36.020-1). The
Carver area is traced from Figure 16.37.020-1 and held beside the city's
Carver layer, because the two differ twice: the layer takes a north-west
block the figure leaves out, and the figure takes a strip by the OR 224
bridge the layer leaves out. A lot inside either statement is inside.

What is guarded: the quotes say what the hold claims; the file carries drawn
provenance and its three features; every zone whose quadplex can open is
asked the fact and no standard leans on it; a lot inside PVNC, inside the
Carver tracing alone and inside the Carver layer alone reads the fact, and
one well outside does not; the same R5 lot is GREEN inside and out, carrying
HAPPY-VALLEY-CENTER-PLAN only inside; and an inside lot another hold keeps
YELLOW stays YELLOW.
"""

from __future__ import annotations

import dataclasses
import json

import pytest
import shapely
from shapely.geometry import box, shape

from flats.designs.model import load_catalog
from flats.ingest.quadfit import lot_from_row, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.rules import loader
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.flags import fact_code
from flats.score.screen import AREA_FLAGS, HAPPY_VALLEY_CENTER_PLAN

pytestmark = pytest.mark.unit

HV = "or/clackamas/happy-valley"
HOLD = "happy_valley_center_overlay"
FLAG = "HAPPY-VALLEY-CENTER-PLAN"
TRACING = f"{HV}/center-overlays.geojson"
PV_QUOTE = "or/clackamas/happy-valley/16.36.pleasant-valley-center.txt#L53,L71"
CR_QUOTE = "or/clackamas/happy-valley/16.37.carver-riverfront.txt#L61,L79,L83"
OPEN_SPACE = "or/clackamas/happy-valley/16.65.master-plans.txt#L229"
#: Every Happy Valley zone block whose quadplex_allowed is true or has a
#: variant that makes it true (the rest are RED on the use table already).
OPENING = {
    "R40",
    "R20",
    "R15",
    "R10",
    "R8.5",
    "R7",
    "R5",
    "MURS",
    "SFA",
    "MURA",
    "VTH",
    "FU10",
}


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


def _features() -> dict[str, object]:
    data = json.loads((loader.AREAS_ROOT / TRACING).read_text(encoding="utf-8"))
    return {f["properties"]["name"]: f for f in data["features"]}


def _geom(prefix: str):
    (f,) = [f for name, f in _features().items() if name.startswith(prefix)]
    return shape(f["geometry"])


def test_the_quotes_say_what_the_hold_claims() -> None:
    store = ProvenanceStore()
    pv = " ".join(store.quote(PV_QUOTE).split())
    assert (
        "The PVNC Overlay Zone applies to all properties within the area shown on Figure 16.36.020-1"
        in pv
    )
    assert "Development in the PVNC Overlay Zone requires a master plan" in pv
    cr = " ".join(store.quote(CR_QUOTE).split())
    assert (
        "The CR Overlay Zone applies to all properties within the area shown on Figure 16.37.020-1"
        in cr
    )
    assert (
        "Development that is five acres or larger in the CR Overlay Zone requires a master plan"
        in cr
    )
    assert (
        "Development less than five acres must show compliance with Section 16.37.040"
        in cr
    )
    assert "a minimum of 20 percent useable open space" in store.quote(OPEN_SPACE)


def test_the_file_carries_drawn_provenance_and_three_features() -> None:
    src = json.loads((loader.AREAS_ROOT / TRACING).read_text(encoding="utf-8"))[
        "source"
    ]
    assert (
        src["drawn"] is True and src["traced_by"] and src["traced_on"] == "2026-11-29"
    )
    assert (
        "Figure 16.37.020-1" in src["map"]
        and "9a64eac7c529491e80bbcfe642f1afe5" in src["inputs"]["pvnc"]
    )
    names = _features()
    assert len(names) == 3
    drawn = {name: f["properties"]["drawn"] for name, f in names.items()}
    assert sorted(drawn.values()) == [False, False, True]
    (traced,) = [f for f in names.values() if f["properties"]["drawn"]]
    assert traced["properties"]["EDGE_FT"] > 0


def test_the_carver_tracing_and_layer_agree_but_for_two_pieces() -> None:
    traced, layer = (
        _geom("Carver Riverfront Center Overlay (traced"),
        _geom("Carver Riverfront Center Overlay (city"),
    )
    acre = 43_560
    assert 120 * acre < traced.area < 135 * acre
    # The north-west block only the layer takes, and the bridge strip only the figure takes.
    assert 12 * acre < layer.difference(traced).area < 16 * acre
    assert 2.5 * acre < traced.difference(layer).area < 4.5 * acre
    pv = _geom("Pleasant Valley")
    assert 100 * acre < pv.area < 108 * acre


#: Townhouses on split lots are printed as allowed here, but no size is, so no
#: lot in them is ever measured or GREEN (test_happy_valley_attached.py).
MASTER_PLANNED = {"MURM", "MURX", "PMU"}


def test_every_opening_zone_is_asked_and_no_standard_leans_on_it(corpus) -> None:
    """Steph 2026-11-30: the fact only carries a flag below the yellow line,
    so it qualifies no standard; the screen applies it (AREA_FLAGS)."""
    layer = loader.load_rules()[HV]
    area = layer.drawn_areas["center_overlays"]
    assert area.condition == HOLD and set(area.zones) == OPENING
    assert CR_QUOTE.split("#")[0] in area.cite and "16.37.030(A)-(B)" in area.cite
    assert AREA_FLAGS[HOLD] == (FLAG, HAPPY_VALLEY_CENTER_PLAN)
    entry = flag_plan.load_registry()[FLAG]
    assert entry.severity < flag_plan.colour_rules().yellow_at_severity
    assert HAPPY_VALLEY_CENTER_PLAN in entry.raised_from
    for name, zone in layer.zones.items():
        q = zone.values.get("quadplex_allowed")
        if q is None:
            continue
        assert q.qualified_by != HOLD, name
        assert HOLD not in q.levers, name
        if name in MASTER_PLANNED:
            assert q.value is False, name
        elif name not in OPENING:
            assert q.value is False and not q.variants, name


def _lot(
    corpus, x: float, y: float, w: float = 100.0, d: float = 200.0, zone: str = "R5"
):
    x0, y0 = x - w / 2, y - d / 2
    edges = [
        [x0, y0, x0 + w, y0, "F"],
        [x0 + w, y0, x0 + w, y0 + d, "S"],
        [x0 + w, y0 + d, x0, y0 + d, "R"],
        [x0, y0 + d, x0, y0, "S"],
    ]
    r = {
        "TLID": "22E00AA00100",
        "jurisdiction": "happy_valley",
        "zone": zone,
        "tier": "A",
        "area_sqft": w * d,
        "frontage_ft": w,
        "lot_width_ft": w,
        "lot_depth_ft": d,
        "edges_json": json.dumps(edges),
        "front_bearings_json": "[0.0]",
        "fronts_cul_de_sac": False,
        # A local street: the 2026-12-04 driveway-spacing rule (TSP Table 8-2)
        # binds only collectors and arterials, so the reading clears this lot.
        "driveway_spacing": "clear",
        "split_zone": False,
        "ovl_fema_sfha": False,
        "ovl_fema_floodway": False,
        "sewer_main_dist_ft": 12.0,
        "in_sewer_district": None,
        "wkb": shapely.to_wkb(box(x0 + 5, y0 + 10, x0 + w - 5, y0 + d - 15)),
        "lot_wkb": shapely.to_wkb(box(x0, y0, x0 + w, y0 + d)),
    }
    return lot_from_row(r, corpus.layers)


def _inside(area, w: float = 100.0, d: float = 200.0):
    pt = area.buffer(-0.75 * max(w, d)).representative_point()
    assert area.contains(box(pt.x - w / 2, pt.y - d / 2, pt.x + w / 2, pt.y + d / 2))
    return pt.x, pt.y


def test_lots_inside_either_statement_read_the_hold(corpus) -> None:
    traced, layer = (
        _geom("Carver Riverfront Center Overlay (traced"),
        _geom("Carver Riverfront Center Overlay (city"),
    )
    assert _lot(corpus, *_inside(_geom("Pleasant Valley"))).observed.get(HOLD) is True
    assert _lot(corpus, *_inside(traced), zone="R15").observed.get(HOLD) is True
    north_west = max(
        getattr(g := layer.difference(traced), "geoms", [g]), key=lambda p: p.area
    )
    assert (
        _lot(corpus, *_inside(north_west, 60, 60), w=60, d=60, zone="R20").observed.get(
            HOLD
        )
        is True
    )
    bridge = max(
        getattr(g := traced.difference(layer), "geoms", [g]), key=lambda p: p.area
    )
    assert (
        _lot(corpus, *_inside(bridge, 30, 30), w=30, d=30, zone="R15").observed.get(
            HOLD
        )
        is True
    )


def test_a_lot_well_outside_does_not_read_it(corpus) -> None:
    minx, miny, _, _ = _geom("Pleasant Valley").bounds
    assert _lot(corpus, minx - 2_000, miny - 2_000).observed.get(HOLD) is False


def _screen(corpus, lot):
    (s,) = screen_lot(
        lot,
        [load_catalog().latest("pod56x36")],
        rules=corpus,
        policy=slack.load_policy(),
        relief=relief.load_policy(),
        step_deg=30.0,
    )
    return s.signed


def _answered(lot):
    # Every other open fact answered off, the child-lot note (an assumption
    # the use table carries) among them.
    off = {k: False for k, v in lot.observed.items() if v is None} | {
        "middle_housing_child_lot": False
    }
    return dataclasses.replace(lot, observed={**lot.observed, **off})


def test_an_inside_lot_is_green_with_the_warning(corpus) -> None:
    """Steph 2026-11-30, "Green with a warning": the same R5 lot is GREEN
    inside and out; inside it carries the flag naming the requirement."""
    lot = _lot(corpus, *_inside(_geom("Pleasant Valley")))
    assert lot.observed.get(HOLD) is True
    inside = _answered(lot)
    outside = dataclasses.replace(inside, observed={**inside.observed, HOLD: False})
    clear = _screen(corpus, outside)
    assert clear.colour is flag_plan.Colour.green
    assert FLAG not in {f.code for f in clear.flags}
    warned = _screen(corpus, inside)
    assert warned.colour is flag_plan.Colour.green
    codes = {f.code for f in warned.flags}
    assert FLAG in codes and fact_code(HOLD) not in codes
    (flag,) = [f for f in warned.flags if f.code == FLAG]
    assert flag.by == HAPPY_VALLEY_CENTER_PLAN


def test_an_inside_lot_another_hold_keeps_yellow_stays_yellow(corpus) -> None:
    """Only the master-plan hold is lifted: an inside lot whose child-lot
    question is unanswered stays YELLOW, and still carries the warning."""
    lot = _answered(_lot(corpus, *_inside(_geom("Pleasant Valley"))))
    open_q = dataclasses.replace(
        lot, observed={k: v for k, v in lot.observed.items() if k != "middle_housing_child_lot"}
    )
    got = _screen(corpus, open_q)
    assert got.colour is flag_plan.Colour.yellow
    assert FLAG in {f.code for f in got.flags}
