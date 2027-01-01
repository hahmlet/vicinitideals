"""A parking area is finished no steeper than its place allows (FOLLOWUPS 667):
1S104BD01400 was GREEN, its building and parking 4.9 percent together, its
parking alone 10.9 where Washington County allows 5, and nothing said so."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

shapely = pytest.importorskip("shapely")
pytest.importorskip("rasterio")
from shapely.geometry import box  # noqa: E402

from flats.fit.slope import FT_PER_M, ONE_M, Terrain  # noqa: E402
from flats.ingest import court_grade, quadfit  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_PARKING_GRADE, PARKING_GRADE_NOTED  # noqa: E402
from flats.tests.test_climb_518 import corpus, green, policies  # noqa: E402, F401
from flats.tests.test_fire import X0, Y0  # noqa: E402
from flats.tests.test_slope import terrain  # noqa: E402

pytestmark = pytest.mark.unit
HERE = "or/washington/_unincorporated"


def at(s, layer=HERE):
    return dataclasses.replace(s.lot, layer_id=layer)


def land(pct, depth, source=ONE_M):
    asked = []
    got = None if pct is None else SimpleNamespace(pct=pct, depth_ft=depth, source=source)
    return SimpleNamespace(regrade=lambda court, cap: (asked.append((court, cap)), got)[1], asked=asked)


def codes(s):
    return [f.code for x in (s.screening, s.signed) for f in x.flags]


def test_parking_over_the_limit_that_grading_meets_is_noted_and_stays_green(green) -> None:  # noqa: F811
    ground = land(10.9, 3.8)
    got = court_grade.checked(green, at(green), ground)
    assert got.signed.colour is flag_plan.Colour.green
    assert (got.signed.reasons, got.signed.triage) == (green.signed.reasons, green.signed.triage)
    assert codes(got).count(court_grade.NOTE) == 2 and court_grade.FLAG not in codes(got)
    (flag,) = [f for f in got.signed.flags if f.code == court_grade.NOTE]
    assert PARKING_GRADE_NOTED in dataclasses.astuple(flag)
    assert "falls 10.9 percent, against the 5 percent" in flag.source and "3.8 ft of cut or fill" in flag.source
    ((court, cap),) = ground.asked
    assert cap == 5 and court.equals(shapely.Polygon(green.drawing["court"]))


@pytest.mark.parametrize("ground", [land(12.0, 4.0), land(12.0, 6.5), land(None, None)])
def test_four_feet_of_grading_or_ground_not_read_is_yellow(green, ground) -> None:  # noqa: F811
    got = court_grade.checked(green, at(green), ground)
    assert got.signed.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_PARKING_GRADE in got.signed.reasons and court_grade.NOTE not in codes(got)


def test_inside_the_limit_elsewhere_or_not_green_is_left_alone(green, monkeypatch) -> None:  # noqa: F811
    assert court_grade.checked(green, at(green), land(5.0, 0.0)) is green
    # Portland prints no such limit, and is not even asked.
    ground = land(12.0, 6.5)
    assert court_grade.checked(green, at(green, "or/multnomah/portland"), ground) is green and not ground.asked
    assert court_grade.checked(green, at(green), None) is green
    monkeypatch.setattr(quadfit, "_shown_green", lambda s: False)
    assert court_grade.checked(green, at(green), land(12.0, 6.5)) is green


#: 60 ft of parking down the slope, 40 across it.
COURT = box(X0 + 20, Y0 + 20, X0 + 60, Y0 + 80)


def test_the_depth_is_the_fall_over_the_limit_across_the_parking(tmp_path) -> None:
    t = terrain(tmp_path, lambda east, north: 0.10 * north)
    got = t.regrade(COURT, 5.0)
    assert got.pct == pytest.approx(10, abs=0.1) and got.source == ONE_M
    assert got.depth_ft == pytest.approx(60 * 0.05, abs=0.25)
    assert t.regrade(COURT, 12.0).depth_ft == 0.0


def test_a_bank_inside_the_parking_counts_by_its_own_depth(tmp_path) -> None:
    """A 5 ft step across its middle, flat above and below: half is cut, half filled."""
    t = terrain(tmp_path, lambda east, north: np.where(north > 50 / FT_PER_M, 5 / FT_PER_M, 0.0))
    got = t.regrade(COURT, 5.0)
    assert got.pct > 5 and got.depth_ft > 2.5


def test_the_ten_metre_model_cannot_say_how_deep(tmp_path) -> None:
    assert Terrain(None, None).regrade(COURT, 5.0) is None
    t = terrain(tmp_path, lambda east, north: 0.10 * north, res_m=10.0, fine=False)
    assert t.grade([COURT]) is not None and t.regrade(COURT, 5.0) is None


def test_each_limit_is_on_the_line_it_cites() -> None:
    docs = Path(court_grade.__file__).resolve().parents[1] / "provenance" / "docs"
    assert set(court_grade.limits()) == {HERE, "or/clackamas/_unincorporated", "or/clackamas/west-linn"}
    for rule in court_grade.limits().values():
        path, line = re.fullmatch(r"(.+)#L(\d+)", rule["quote"]).groups()
        text = (docs / path).read_text(encoding="utf-8", errors="replace").splitlines()[int(line) - 1]
        assert rule["max_pct"] == 5 and re.search(r"5\s*%|five percent", text) and re.search("slope|grade", text)


def test_it_is_the_screens_last_word_on_the_plan_shown() -> None:
    src = Path(quadfit.__file__).read_text(encoding="utf-8")
    assert src.index("court_grade.checked(s, lot, terrain)") > src.index("rear_half.checked(s, lambda at")


def test_the_words_are_held() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    assert "the colour does not move" in _REASON_WORDS[PARKING_GRADE_NOTED]
    assert "closer look" in _REASON_WORDS[CLOSER_LOOK_PARKING_GRADE]
    assert flag_plan.registry()[court_grade.NOTE].severity == 1 and flag_plan.registry()[court_grade.FLAG].severity == 4
