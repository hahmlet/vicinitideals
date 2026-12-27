"""Clackamas County's 20 ft drive for four homes is a note, never a colour (FOLLOWUPS 350)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import county_drive

pytestmark = pytest.mark.unit

RULES = county_drive.load_rules()
TIGHT = sorted(RULES.no_wider_plan)[0]


def _row(tlid: str, width: float | None, **over: str) -> dict[str, str]:
    lane = None if width is None else [[3, 0], [3 + width, 0], [3 + width, 90], [3, 90], [3, 0]]
    base = {"TLID": tlid, "design": "d", "colour": "green", "jurisdiction": RULES.jurisdiction, "flags": "[]"}
    base |= {"reasons": "", "if_signed": "green", "if_signed_reasons": "", "triage": "green"}
    return base | {"drawing": json.dumps({"building": [], "lane": lane})} | over


def test_a_green_with_a_house_width_drive_says_so_and_stays_green() -> None:
    frame = pd.DataFrame([
        _row("A", 12.0), _row(TIGHT, 12.0), _row("B", 20.0), _row("C", None),
        _row("D", 12.0, colour="yellow"), _row("E", 12.0, jurisdiction="or/clackamas/oregon_city"),
    ])
    got, lots = county_drive.run(frame, RULES)
    assert lots == sorted(["A", TIGHT]) and list(got["colour"]) == list(frame["colour"])
    said = [json.loads(f) for f in got["flags"]]
    assert [len(s) for s in said] == [1, 1, 0, 0, 0, 0]
    assert said[0][0]["code"] == county_drive.FLAG and "20 ft" in json.dumps(said[0]) and "A trial" not in json.dumps(said[0])
    assert "found no plan here that passes" in json.dumps(said[1])


def test_a_turned_drive_measures_across_and_not_along() -> None:
    ring = [[0, 0], [8.485, 8.485], [-41.0, 57.97], [-49.485, 49.485], [0, 0]]
    assert county_drive.drive_width(json.dumps({"lane": ring})) == pytest.approx(12, abs=0.05)
    assert county_drive.drive_width(None) is None and county_drive.drive_width("{}") is None


def test_the_widths_are_the_ones_the_county_prints(tmp_path: Path) -> None:
    docs = Path(county_drive.__file__).parents[1] / "provenance/docs/or/clackamas/_unincorporated"
    drawing = (docs / "roadway.r100.txt").read_text(encoding="utf-8").splitlines()
    assert "1-3UNITS 12" in drawing[39] and "4+UNITS 20" in drawing[41]
    assert "minimum of 12 feet" in (docs / "roadway.230.txt").read_text(encoding="utf-8").splitlines()[38]
    assert (RULES.house_ft, RULES.drawing_ft, len(RULES.no_wider_plan)) == (12, 20, 120)
    text = county_drive.CONFIG.read_text(encoding="utf-8")
    path = tmp_path / "county_drive.yaml"
    path.write_text(text.replace("drawing_ft: 20", "drawing_ft: 12"), encoding="utf-8")
    with pytest.raises(ValueError, match="not wider"):
        county_drive.load_rules(path)
