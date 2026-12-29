"""What the lot page says of two things its stored row leaves unsaid (FOLLOWUPS 599).

A lot's page is written from the row its last scan stored. Two readings are
looked up again here, from the same committed lists the scan read, so a page can
say them without a new scan. Nothing here moves a colour.

* A **strip**: a sliver of another owner's land between the lot and the street.
  The scan reads such a lot twice, the strip counted as street and not, and
  keeps the worse answer (:mod:`flats.ingest.strip_lines`). Only a lot RED on
  one reading alone was stored saying so.
* A **lane** too narrow for a fire truck, or a dead end with nowhere to turn,
  that was measured on an aerial photo (:mod:`flats.geom.private_lanes`). The
  stored flag is the one a city's own width record raises, and says "recorded".

Some of those lanes are public streets whose mapped line runs onto a lot, so no
words here call one private.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from shapely.geometry import shape

from flats.geom import private_lanes
from flats.ingest import missed_streets, strip_lines

#: The flag a lot read two ways carries, and the words the scan writes on it for a strip.
UNSETTLED = "LOT-READING-UNSETTLED"
#: How near a lot a measured lane runs to be the lane it fronts: half the
#: widest lane right-of-way, and the foot or two the two maps disagree by.
BESIDE_FT = 60.0
#: How far apart two rows of one name may be and still be one lane.
SAME_LANE_FT = 1000.0
#: The clear width a fire truck is asked, and the one place that asks more.
CLEAR_FT, CLEAR_AT = 20.0, {"or/clackamas/canby": 26.0}
NARROW, DEAD_END = "FIRE-NARROW-STREET", "FIRE-DEAD-END"
LANE_RULING = "2026-12-28-private-lane-fire"
_LANE_RULING_WORDS = (
    "A lane no city keeps a width for is asked what any street is: too narrow for a fire truck on an aerial photo, "
    "or a long dead end with nowhere to turn, and the lot is YELLOW, never RED for this."
)

STRIP_WORDS = (
    "A narrow strip of land someone else owns lies between this lot and a street. The lot was screened twice, "
    "with that street counted as the lot's own and without it, and the worse answer is shown: which one is right is not "
    "settled. Find out who owns the strip and whether this lot may cross it"
)


@lru_cache(maxsize=1)
def _strip_lots() -> frozenset[str]:
    """The lots read both ways because of a strip."""
    cut = {t for t, got in strip_lines.load().items() if got.get("columns") is not None}
    behind = {
        t for t, got in missed_streets.load().items()
        if got.get("kind") == missed_streets.STRIP and got.get("columns") is not None
    }
    return frozenset(cut | behind)


def behind_strip(tlid: str) -> bool:
    try:
        return tlid in _strip_lots()
    except Exception:  # noqa: BLE001 -- a bad list must not take the page down
        return False


def _lane_beside(geojson: str | None, wanted: Any) -> private_lanes.Lane | None:
    """The nearest measured lane beside the lot that ``wanted`` takes."""
    if not geojson:
        return None
    try:
        lot = shape(json.loads(geojson))
        near = [(lot.distance(lane.line), i, lane) for i, lane in enumerate(private_lanes.load()) if wanted(lane)]
    except Exception:  # noqa: BLE001 -- a bad table or outline must not take the page down
        return None
    best = min(near, default=None, key=lambda n: n[:2])
    return best[2] if best is not None and best[0] <= BESIDE_FT else None


def _dead_end(geojson: str | None) -> private_lanes.Lane | None:
    """The looked-at dead end of the lane beside the lot. A row for an end is
    often its last few feet alone, so a lot farther back finds it by the name."""
    end = _lane_beside(geojson, lambda ln: ln.turn == private_lanes.NONE)
    if end is not None:
        return end
    lane = _lane_beside(geojson, lambda ln: True)
    if lane is None:
        return None
    return next(
        (
            ln for ln in private_lanes.load()
            if ln.turn == private_lanes.NONE and ln.name == lane.name and ln.line.distance(lane.line) <= SAME_LANE_FT
        ),
        None,
    )


def _lane_words(code: str, lane: private_lanes.Lane, clear_ft: float) -> tuple[str, str]:
    """(what the open question says, what was measured) for one lane."""
    if code == DEAD_END:
        return (
            f"Long dead-end street: the lane beside this lot ({lane.name}) ends with nowhere seen on an aerial photo for a "
            "fire truck to turn around, and the hose reaches only if the truck may drive in farther than the fire code "
            "allows without that; ask the fire marshal",
            f"the end of the lane, looked at on an aerial photo ({lane.source})",
        )
    if not lane.width_ft:
        return (
            f"Narrow street: no paving is to be seen on an aerial photo where the map draws the lane beside this lot "
            f"({lane.name}), and a fire truck needs {clear_ft:g} ft; ask the fire marshal",
            f"no made way seen on an aerial photo ({lane.source})",
        )
    return (
        f"Narrow street: the lane beside this lot ({lane.name}) is about {lane.width_ft:g} ft wide, measured on an aerial "
        f"photo, and a fire truck needs {clear_ft:g} ft; fire review often refuses such a street, so ask the fire marshal",
        f"the lane's paving, about {lane.width_ft:g} ft, measured on an aerial photo ({lane.source})",
    )


def say_lane(flags: list[dict[str, Any]], geojson: str | None, place: str | None) -> None:
    """Give a narrow or dead-end lane's own measure on the flags it raised."""
    clear = CLEAR_AT.get(place or "", CLEAR_FT)
    for flag in flags:
        code = flag["code"]
        if code == NARROW:
            lane = _lane_beside(geojson, lambda ln: ln.width_ft is not None and ln.width_ft < clear)
        elif code == DEAD_END:
            lane = _dead_end(geojson)
        else:
            continue
        if lane is None:
            continue
        flag["what"], measured = _lane_words(code, lane, clear)
        cite: Mapping[str, Any] = flag.get("cite") or {"code": [], "design": ""}
        flag["cite"] = {**cite, "ruling": [{"id": LANE_RULING, "ruling": _LANE_RULING_WORDS}], "measure": measured}


def say_strip(card: dict[str, Any]) -> None:
    """Say a YELLOW lot was read both ways where its row does not."""
    if card["colour"] != "yellow" or any(f["code"] == UNSETTLED for f in card["flags"]):
        return
    # The row does not say which reading gave which question, so the strip is
    # never said to be what holds it: the other questions may do that alone.
    card["flags"].insert(
        0,
        {
            "code": UNSETTLED, "what": STRIP_WORDS, "key": "", "beyond": "", "severity": None, "counts": False,
            "bearing": "may be what holds it at yellow", "bounds": None, "source": strip_lines.DOUBT, "cite": None,
        },
    )


def way_in(card: Mapping[str, Any]) -> str | None:
    """How cars reach a court drawn with no driveway: one that opens on the side street."""
    plan = card.get("plan") or {}
    if not plan.get("court") or plan.get("lane") or plan.get("drive") or not card.get("side_street"):
        return None
    return "Cars come in to the parking from the side street; that way in is not drawn."


__all__ = ["behind_strip", "say_lane", "say_strip", "way_in"]
