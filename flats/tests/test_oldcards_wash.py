"""oldcards-wash (2026-12-04): Washington County's drive sight distance.

CDC 501-8.1 B(1)(d) and B(3) put middle housing on a single lot under the
501-8.5 F intersectional sight distance at its site access: ten times the
road's speed along the crossroad, the driver's eye 15 ft from the near
pavement edge. The road's speed is not mapped, so the table's largest
(550 ft) is the area checked; a building in it is YELLOW, never RED.
"""

from __future__ import annotations

from pathlib import Path

from flats.rules.loader import load_rules

STORE = Path(__file__).resolve().parents[1] / "provenance" / "docs"
DOC = "or/washington/_unincorporated/501/501-8.txt"


def _lines() -> list[str]:
    return (STORE / DOC).read_text(encoding="utf-8").split("\n")


def test_washington_county_drive_holds_the_501_8_sight_distance() -> None:
    drive = load_rules()["or/washington/_unincorporated"].clear_vision.driveway
    assert drive is not None and drive.status == "read" and drive.kind == "wedge"
    assert drive.sight_ft == (250.0, 550.0)
    assert drive.eye_back_ft == 15.0 and drive.basis == "pavement_edge"
    assert not drive.note_only


def test_the_figures_are_the_ones_printed() -> None:
    text = _lines()
    assert "Middle Housing on a single shared lot" in text[22 - 1]
    assert "Site access is consistent with Sight Distance" in text[35 - 1]
    assert "driveways intersecting public roads" in text[350 - 1]
    assert "15 feet from the near edge of pavement" in text[369 - 1]
    assert "ten times the vehicular speed" in text[370 - 1]
    assert text[375 - 1].strip() == "25 250"
    assert text[384 - 1].strip() == "55 550"
