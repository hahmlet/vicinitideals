"""West Linn CDC 42.040: an accessway 24 ft or wider keeps clear a triangle each
side, legs of 30 ft along the right-of-way line and the accessway's line
(west-linn/42.clear-vision.txt#L27,L29); 42.050's apex is for one under 24
(#L33). The pod's drive is two-way, held to 24 ft by 48.030(E)(1), so it takes
42.040's triangles as well as the apex (lane clack-gaps-1204, 2026-12-04).
"""

from __future__ import annotations

import pytest
from shapely.geometry import Polygon

from flats.encode.load import load_trusted
from flats.geom import sight_triangle as sight
from flats.provenance.store import ProvenanceStore

WEST_LINN = "or/clackamas/west-linn"


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def drive_rule(corpus):
    return corpus.layers[WEST_LINN].clear_vision.driveway


def _mouth(half: float) -> sight.Mouth:
    # Street line along y = 0, the lot above it, the drive centred on x = 0.
    return sight.Mouth(0.0, 0.0, 1.0, 0.0, 0.0, 1.0, half)


def test_the_rule_holds_both_figures(drive_rule, corpus) -> None:
    assert drive_rule.kind == "apex" and drive_rule.base_ft == 30
    assert drive_rule.wide_from_ft == 24 and drive_rule.wide_legs_ft == (30.0,)
    # The two-way drive the pod takes is the 24 ft that reaches 42.040.
    for zone in corpus.layers[WEST_LINN].zones:
        width = corpus.resolve(WEST_LINN, zone, ()).get("driveway_min_width_two_way_ft")
        assert width is None or width >= 24
    text = ProvenanceStore().text_path("or/clackamas/west-linn/42.clear-vision.txt").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert "24 feet or more in width" in lines[26] and "30 feet distant" in lines[26]
    assert "less than 24 feet" in lines[32]


def test_a_24_ft_drive_keeps_the_edge_triangles_clear(drive_rule) -> None:
    area = sight.driveway_area(_mouth(12.0), drive_rule, front_setback_ft=20.0)
    # A building beside the drive, 20 ft back (the front setback), 2 ft off
    # its edge: outside the apex, inside 42.040's triangle (14 + 20 < 42).
    building = Polygon([(14, 20), (60, 20), (60, 50), (14, 50)])
    apex_only = sight.driveway_area(_mouth(7.0), drive_rule, front_setback_ft=20.0)
    assert not sight.reaches(apex_only, building)
    assert sight.reaches(area, building)
    # Past the hypotenuse (x + y >= 42) it is clear.
    assert not sight.reaches(area, Polygon([(23, 20), (60, 20), (60, 50), (23, 50)]))


def test_a_drive_drawn_narrow_is_read_at_the_codes_width(drive_rule) -> None:
    narrow = sight.driveway_area(_mouth(6.0), drive_rule, front_setback_ft=20.0)
    built = sight.driveway_area(_mouth(6.0), drive_rule, front_setback_ft=20.0, drive_ft=24.0)
    assert built.area > narrow.area
    assert built.equals(sight.driveway_area(_mouth(12.0), drive_rule, front_setback_ft=20.0))


def test_a_drive_under_the_band_keeps_the_apex_alone(drive_rule) -> None:
    got = sight.driveway_area(_mouth(7.5), drive_rule, front_setback_ft=20.0)
    assert got.area == pytest.approx(600.0)
    # Within the tolerance below 24 ft, the wide area is added.
    assert sight.driveway_area(_mouth(11.6), drive_rule, front_setback_ft=20.0).area > 600.0


def test_the_loader_wants_the_pair(drive_rule) -> None:
    from flats.rules.model import SightRule

    with pytest.raises(ValueError):
        SightRule(status="read", kind="apex", base_ft=30.0, depth_from="front_setback", wide_from_ft=24.0)


def test_the_chapter_42_note_cites_section_files_and_the_wide_drive() -> None:
    """FOLLOWUPS 222: the Chapter 42 note had gone stale twice -- once still
    calling the clear-vision rule left out after it was built, then without the
    2026-12-04 wide-drive legs. It now cites the section files, and each cited
    line holds the words the note leans on."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    text = (root / "config/jurisdictions/or/clackamas/west-linn.yaml").read_text(encoding="utf-8")
    assert "42/42.040.txt#L3" in text and "42/42.050.txt#L3" in text
    assert "2026-12-04, the 42.040 legs of 30 ft each side of a drive 24 ft or wider" in text

    def line(name: str, n: int) -> str:
        path = root / "provenance/docs/or/clackamas/west-linn/42" / name
        return path.read_text(encoding="utf-8").splitlines()[n - 1]

    assert "three feet in height" in line("42.020.txt", 5)
    assert "24 feet or more in width" in line("42.040.txt", 3)
    assert "front setback line of a single-family" in line("42.050.txt", 3)
