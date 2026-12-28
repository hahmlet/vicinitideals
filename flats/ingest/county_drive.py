"""GREEN plans whose drive is narrower than the county's own drawing asks of four homes: a note.

Clackamas County's Drawing R100 prints 20 ft of travel width for a private drive serving
four homes or more, and 12 ft for up to three. State law makes a county hold a fourplex to
what it asks of a single house, and Steph ruled so on 2026-12-27: "Treat like home"
(FOLLOWUPS 350). The house standard, 12 ft, governs. The county has said nothing either
way, so the plan's page names the drawing. **No colour comes from this.**

The width is read off the plan drawn, so it needs no re-screen. ``flats/config/county_drive.yaml``
names the place, the two widths and the lots a trial at 20 ft found no GREEN plan for.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from flats.ingest.window_check import noted

CONFIG = Path(__file__).resolve().parents[1] / "config" / "county_drive.yaml"
FLAG = "COUNTY-DRIVE-WIDTH"
COUNTY_DRIVE_WIDTH = "COUNTY_DRIVE_WIDTH"
#: Drawings are kept to a tenth of a foot.
ROUNDED_FT = 0.2


@dataclass(frozen=True)
class Rules:
    jurisdiction: str
    house_ft: float
    drawing_ft: float
    no_wider_plan: frozenset[str]


def load_rules(path: Path = CONFIG) -> Rules:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    house, drawing = float(raw["house_ft"]), float(raw["drawing_ft"])
    if not 0 < house < drawing:
        raise ValueError(f"{path.name}: the drawing's {drawing:g} ft is not wider than a house's {house:g} ft")
    return Rules(str(raw["jurisdiction"]), house, drawing, frozenset(str(t).rstrip() for t in raw["no_wider_plan"]))


def drive_width(drawing: Any) -> float | None:
    """The width of the drive lane the plan draws, or None where it draws none (the
    parking court opens on the street)."""
    import shapely

    plan = json.loads(drawing) if isinstance(drawing, str) and drawing else {}
    ring = plan.get("lane")
    if not ring:
        return None
    (ax, ay), (bx, by), (cx, cy) = list(shapely.minimum_rotated_rectangle(shapely.Polygon(ring)).exterior.coords)[:3]
    return min(((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5, ((bx - cx) ** 2 + (by - cy) ** 2) ** 0.5)


def run(frame: Any, rules: Rules) -> tuple[Any, list[str]]:
    """The assign ``frame`` with the note on every GREEN row it is true of, and those lots."""
    if "drawing" not in frame:
        return frame, []
    notes: dict[Any, tuple[str, str]] = {}
    ours = (frame["colour"] == "green") & (frame["jurisdiction"] == rules.jurisdiction)
    for i in frame.index[ours]:
        width = drive_width(frame.at[i, "drawing"])
        if width is None or width >= rules.drawing_ft - ROUNDED_FT:
            continue
        said = (
            f"the plan's drive is {width:.0f} ft wide, what the county asks of a house ({rules.house_ft:g} ft); its Drawing "
            f"R100 shows {rules.drawing_ft:g} ft for a private drive serving four homes or more"
        )
        if str(frame.at[i, "TLID"]).rstrip() in rules.no_wider_plan:
            said += f". A trial with a {rules.drawing_ft:g} ft drive found no plan here that passes"
        notes[i] = (COUNTY_DRIVE_WIDTH, said)
    return noted(frame, notes, FLAG), sorted({str(frame.at[i, "TLID"]).rstrip() for i in notes})
