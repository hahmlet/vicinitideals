"""Wilsonville's Road Interchange Area Management Plan overlay (WDC 4.133).

The overlay sends every access onto a public street through a joint City and
ODOT Class II review, and every development needing a Development Permit
through a Traffic Impact Analysis judged on "the least negative impact", after
which "The City may deny". That is a review deciding on more than measured
standards, so inside the urban growth boundary the lot keeps its colour and
carries CLEAR-OBJECTIVE (Steph 2026-10-15); outside it, a closer look. The
boundary is the city's Figure I-1, traced from its GeoPDF (cov-clack-c,
2026-12-05).
"""

from __future__ import annotations

import json

import pytest

from flats.rules.loader import load_rules
from flats.rules.model import Layer

pytestmark = pytest.mark.unit

WV = "or/clackamas/wilsonville"
FILE = "or/clackamas/wilsonville/iamp-overlay.geojson"


@pytest.fixture(scope="module")
def wilsonville() -> Layer:
    return load_rules()[WV]


def _file() -> dict:
    from flats.rules import loader

    return json.loads((loader.AREAS_ROOT / FILE).read_text(encoding="utf-8"))


def _area():
    from shapely.geometry import shape

    (feat,) = _file()["features"]
    return shape(feat["geometry"])


def _facts(zone: str, lot) -> dict:
    import shapely

    from flats.encode.load import load_trusted
    from flats.ingest.quadfit import observed_facts
    from flats.tests.test_quadfit_bridge import row

    layers = load_trusted(strict=False).rules.layers
    return observed_facts(row(jurisdiction="wilsonville", zone=zone, lot_wkb=shapely.to_wkb(lot)), layers)


def _box(p, half: float = 4.0):
    from shapely.geometry import box

    return box(p.x - half, p.y - half, p.x + half, p.y + half)


def test_the_overlay_is_a_drawn_fact_on_every_zone(wilsonville: Layer) -> None:
    area = wilsonville.drawn_areas["iamp_overlay"]
    assert area.condition == "wilsonville_iamp_overlay"
    assert area.file == FILE
    assert area.quote == "or/clackamas/wilsonville/4.133/4.133.02.txt#L2"
    # The overlay lays its review over whatever zone lies beneath (4.133.03).
    assert set(area.zones) == set(wilsonville.zones)


def test_the_tracing_is_figure_i1_around_the_interchange() -> None:
    from pyproj import Transformer

    data = _file()
    src = data["source"]
    assert src["drawn"] is True
    assert "DocumentCenter/View/9141" in src["map"]
    assert "e48946de79c08387bd28f55b04a966355d761ebace029b8dff9c5771da645d68" in src["map"]
    assert "residual 0.72 ft" in src["how"]
    (feat,) = data["features"]
    assert feat["properties"]["EDGE_FT"] == 24.0
    area = _area()
    assert area.is_valid
    assert 955 < area.area / 43_560 < 968
    lon, lat = Transformer.from_crs(2913, 4326, always_xy=True).transform(area.centroid.x, area.centroid.y)
    # The I-5 / Wilsonville Road interchange.
    assert abs(lat - 45.302) < 0.004 and abs(lon + 122.767) < 0.005


def test_a_lot_inside_is_asked_and_one_far_off_is_not() -> None:
    from shapely.geometry import Point

    area = _area()
    p = area.representative_point()
    assert _facts("R", _box(p))["wilsonville_iamp_overlay"] is True
    far = Point(area.bounds[0] - 5000, area.bounds[1] - 5000)
    assert _facts("R", _box(far))["wilsonville_iamp_overlay"] is False


def _screen(*, inside_ugb: bool = True):
    from flats.score import relief, slack
    from flats.score.configure import Configuration
    from flats.score.screen import screen
    from flats.tests.test_clear_objective import facts, rules
    from flats.tests.test_round2_rulings import DESIGN, fit

    return screen(
        rules(),
        facts(inside_ugb=inside_ugb),
        DESIGN,
        fit(),
        policy=slack.SlackPolicy(tolerance={"fit_ft": 0.5}),
        relief=relief.load_policy(),
        config=Configuration(conditions=("wilsonville_iamp_overlay",)),
    )


def test_inside_the_ugb_the_review_is_green_with_clear_objective() -> None:
    from flats.score.flags import Colour
    from flats.score.screen import CLOSER_LOOK_REVIEW_CONDITIONS

    got = _screen()
    assert got.colour is Colour.green
    (flag,) = [f for f in got.flags if f.code == "CLEAR-OBJECTIVE"]
    assert "wilsonville_iamp_overlay" in flag.key
    assert "4.133.05(.01)" in flag.source and "may deny" in flag.source
    outside = _screen(inside_ugb=False)
    assert outside.colour is Colour.yellow
    assert CLOSER_LOOK_REVIEW_CONDITIONS in outside.reasons
