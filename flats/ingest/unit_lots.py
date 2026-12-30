"""Would each of the four new lots have its street line? (FOLLOWUPS 615)

Some GREEN plans stand only as four townhouses, each home on its own lot: the
apartment form of the same building is not GREEN. The land division is then the
plan's only way through, and Portland's business zones make each new lot touch a
street for 10 ft (PCC 33.613.100). A row that stands end on to its only street
gives that line to one home of four. ``flats/config/unit_lots.yaml`` holds each
zone's figure, cited, and the zones whose land division asks none.

**How it is measured**, off the plan as drawn, so no scan is needed. The row is
cut into its four homes. Each home's lot is the ground straight out from one of
its own walls to the lot's edge: its front, its back, or, for the two end homes,
the end. It has a street line where that ground runs clear to one: the parking
court, the drive and the lane are not a home's ground (the townhouse form parks in
a shared tract), so what lies behind them does not count. The line is measured
across the ground, never longer than it is, and in one piece: two streets round a
corner do not add up. Lots of other shapes could be drawn, a thin arm out to the
street above all; nobody has drawn one, so they are not counted.

**What it does.** A GREEN townhouse-only plan with fewer than four such homes is
held YELLOW (:data:`NO_LINE`), and so is one that cannot be measured or whose zone
nobody read (:data:`UNREAD`). Where the lot's lines have two readings
(:data:`flats.ingest.window_check.AGAIN`) the plan must pass on both. A plan that
works as an apartment building too keeps its colour; its record stops saying that it
works as townhouses (:func:`flats.ingest.finished_forms.with_lot_lines`).
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from flats.foundation.frame import frame
from flats.ingest import finished_forms
from flats.ingest.finished_forms import APARTMENT, HOMES, TOWNHOMES
from flats.ingest.holds import held
from flats.ingest.window_check import AGAIN

CONFIG = Path(__file__).resolve().parents[1] / "config" / "unit_lots.yaml"
FLAG = "NEW-LOT-STREET-LINE"
NO_LINE = "NEW_LOT_NO_STREET_LINE"
UNREAD = "NEW_LOT_STREET_LINE_UNREAD"

#: The lot's ground may stop this far from a wall or a line and still touch it:
#: drawings are kept to a tenth of a foot.
TOUCH_FT = 0.1
#: Street lines whose bearings differ by no more are one line (a bend, a curve).
BEND_DEG = 45.0

Pt = tuple[float, float]


@dataclass(frozen=True)
class Asked:
    ft: float
    #: The section that prints it, as a person would look it up.
    section: str


@dataclass(frozen=True)
class Rules:
    jurisdiction: str
    street_kinds: frozenset[str | None]
    asked: Mapping[str, Asked]
    own_route: frozenset[str]


def load_rules(path: Path = CONFIG) -> Rules:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    asked: dict[str, Asked] = {}
    for row in raw["asked"]:
        ft = float(row["front_lot_line_ft"])
        if not ft > 0 or not all(row.get(k) for k in ("section", "cite", "quote")):
            raise ValueError(f"{path.name}: {row.get('zones')} needs a length and the line that prints it")
        for zone in row["zones"]:
            if str(zone) in asked:
                raise ValueError(f"{path.name}: {zone} is named twice")
            asked[str(zone)] = Asked(ft, str(row["section"]))
    own = frozenset(map(str, raw["own_route"]["zones"]))
    if both := own & asked.keys():
        raise ValueError(f"{path.name}: {sorted(both)} is asked and has its own route")
    return Rules(str(raw["jurisdiction"]), frozenset(raw["street_kinds"]), asked, own)


# --- off the drawing ---------------------------------------------------------------


def home_walls(ring: Sequence[Sequence[float]]) -> list[list[tuple[Pt, Pt, Pt]]]:
    """Each home's outside walls: the two ends of the wall and the way it looks out."""
    fr = frame(ring, ())

    def on(a: Pt, b: Pt, k: int) -> Pt:
        return a[0] + (b[0] - a[0]) * k / HOMES, a[1] + (b[1] - a[1]) * k / HOMES

    def way(a: Pt, b: Pt) -> Pt:
        ft = math.dist(a, b)
        return (b[0] - a[0]) / ft, (b[1] - a[1]) / ft

    ahead, right = way(fr.bl, fr.fl), way(fr.fl, fr.fr)
    back, left = (-ahead[0], -ahead[1]), (-right[0], -right[1])
    homes = [
        [(on(fr.fl, fr.fr, k), on(fr.fl, fr.fr, k + 1), ahead), (on(fr.bl, fr.br, k), on(fr.bl, fr.br, k + 1), back)]
        for k in range(HOMES)
    ]
    homes[0].append((fr.fl, fr.bl, left))
    homes[-1].append((fr.fr, fr.br, right))
    return homes


def _street_ft(wall: tuple[Pt, Pt, Pt], lot: Any, paved: Any, lines: Sequence[tuple[Any, float]]) -> float:
    """The longest single street line the ground straight out from ``wall`` runs clear
    to, in ft across that ground. ``lines``: each street line and its bearing."""
    import shapely

    a, b, out = wall
    wide = math.dist(a, b)
    along = (b[0] - a[0]) / wide, (b[1] - a[1]) / wide
    x0, y0, x1, y1 = lot.bounds
    far = math.hypot(x1 - x0, y1 - y0) + wide

    def across(g: Any) -> tuple[float, float]:
        at = (shapely.get_coordinates(g) - a) @ along
        return max(0.0, float(at.min())), min(wide, float(at.max()))

    def ahead(u0: float, u1: float) -> list[Any]:
        """The lot's ground out from the wall between two points of it."""
        p, q = ((a[0] + along[0] * u, a[1] + along[1] * u) for u in (u0, u1))
        strip = shapely.Polygon([p, q, (q[0] + out[0] * far, q[1] + out[1] * far), (p[0] + out[0] * far, p[1] + out[1] * far)])
        foot = shapely.LineString([p, q])
        return [g for g in shapely.get_parts(strip.intersection(lot)) if g.area > 0 and g.distance(foot) <= TOUCH_FT]

    whole = shapely.union_all(ahead(0.0, wide))
    shut = sorted(across(g) for g in shapely.get_parts(paved.intersection(whole)) if not g.is_empty)
    clear, at = [], 0.0
    for lo, hi in shut:
        if lo > at:
            clear.append((at, lo))
        at = max(at, hi)
    clear.append((at, wide))

    best = 0.0
    for lo, hi in clear:
        if hi - lo <= TOUCH_FT:
            continue
        for ground in ahead(lo, hi):
            near = ground.buffer(TOUCH_FT / 2)
            met = [(across(g), deg) for line, deg in lines if (g := line.intersection(near)).length > 0]
            for _, bearing in met:
                one = [
                    (u, v) for (u, v), deg in met
                    if abs((deg - bearing + 180.0) % 360.0 - 180.0) <= BEND_DEG
                ]
                best = max(best, sum(max(0.0, min(v, hi) - max(u, lo)) for u, v in one))
    return best


def homes_with_line(row: Mapping[str, Any], lot: Mapping[str, Any] | None, rules: Rules, ft: float) -> tuple[int | None, str]:
    """How many of the four homes drawn on an assign ``row`` have ``ft`` of street
    line of their own on its ``lot`` (``edges_json``, ``street_kind_json``); None and
    why where that cannot be measured."""
    import shapely

    drawing = json.loads(row.get("drawing") or "{}") or {}
    if not drawing.get("building"):
        return None, "no building is drawn"
    if lot is None or not lot.get("edges_json"):
        return None, "the lot's street lines are not to hand"
    edges = json.loads(lot["edges_json"])
    kinds = json.loads(lot.get("street_kind_json") or "null") or [None] * len(edges)
    ground = shapely.Polygon([e[:2] for e in edges]) if len(edges) > 2 else None
    if ground is None or not ground.is_valid or len(kinds) != len(edges):
        return None, "the lot's lines do not close"
    lines = [
        (shapely.LineString([e[:2], e[2:4]]), math.degrees(math.atan2(e[3] - e[1], e[2] - e[0])))
        for e, kind in zip(edges, kinds, strict=True)
        if e[4] == "F" and kind in rules.street_kinds and tuple(e[:2]) != tuple(e[2:4])
    ]
    paved = shapely.union_all([
        shapely.make_valid(shapely.Polygon(drawing[part])) for part in ("court", "lane", "drive") if drawing.get(part)
    ])
    got = sum(any(_street_ft(w, ground, paved, lines) >= ft for w in walls) for walls in home_walls(drawing["building"]))
    return got, ""


# --- at the assign step ------------------------------------------------------------


def _forms(row: Mapping[str, Any]) -> dict[str, Any]:
    raw = row.get("forms")
    return (json.loads(raw) if isinstance(raw, str) and raw else None) or {}


def _green(forms: Mapping[str, Any], form: str) -> bool:
    return (forms.get(form) or {}).get("colour") == "green"


def _ours(frame_: Any, rules: Rules) -> list[Any]:
    """The GREEN rows that work as townhouses, in a zone with no route of its own."""
    if not len(frame_) or "forms" not in frame_:
        return []
    rows = frame_[(frame_["colour"] == "green") & (frame_["layer_id"] == rules.jurisdiction)]
    return [i for i, z in zip(rows.index, rows["zone"], strict=True)
            if str(z) not in rules.own_route and _green(_forms(rows.loc[i]), TOWNHOMES)]


def lots(frame_: Any, rules: Rules) -> set[str]:
    """The lots :func:`run` needs the street lines of."""
    return {str(frame_.at[i, "TLID"]).rstrip() for i in _ours(frame_, rules)}


def _count(homes: int) -> str:
    return "none of the four homes" if homes <= 0 else f"only {homes} of the four homes"


def run(frame_: Any, streets: Mapping[str, Mapping[str, Any]], rules: Rules) -> tuple[Any, dict[str, Any]]:
    """Every GREEN that works as townhouses in a zone that asks a street line of each
    new lot, asked it. And the lots held, by reason, those whose record of the
    townhouse form changed, and those that pass."""
    no_line: dict[str, str] = {}
    unread: dict[str, str] = {}
    label: dict[Any, int | None] = {}
    passed: set[str] = set()
    for i in _ours(frame_, rules):
        row = frame_.loc[i]
        tlid, zone = str(row["TLID"]).rstrip(), str(row["zone"])
        rule = rules.asked.get(zone)
        homes: int | None = None
        why = f"nobody has read what a new lot in {zone} must have"
        if rule is not None:
            lot = streets.get(tlid)
            homes, why = homes_with_line(row, lot, rules, rule.ft)
            if homes is not None and lot is not None and lot.get(AGAIN):
                other, why = homes_with_line(row, lot[AGAIN], rules, rule.ft)
                homes = None if other is None else min(homes, other)
        if homes == HOMES:
            passed.add(tlid)
        elif _green(_forms(row), APARTMENT):
            label[i] = homes
        elif homes is None:
            unread[tlid] = (
                "the plan works only as four townhouses, each on its own new lot, and whether each lot "
                f"would have the street line the code asks was not measured: {why}"
            )
        else:
            assert rule is not None
            no_line[tlid] = (
                "the plan works only as four townhouses, each on its own new lot; the code asks each new lot "
                f"for {rule.ft:g} ft of street line, and as drawn {_count(homes)} would have it ({rule.section})"
            )
    changed = sorted({str(frame_.at[i, "TLID"]).rstrip() for i in label})
    if label:
        frame_ = frame_.copy()
        for i, homes in label.items():
            forms = finished_forms.with_lot_lines(_forms(frame_.loc[i]), homes)
            frame_.at[i, "forms"] = json.dumps(forms, separators=(",", ":"))
    frame_, held_no = held(frame_, no_line, FLAG, NO_LINE)
    frame_, held_un = held(frame_, unread, FLAG, UNREAD)
    return frame_, {NO_LINE: held_no, UNREAD: held_un, "not_as_townhomes": changed, "passed": sorted(passed)}


__all__ = ["FLAG", "NO_LINE", "UNREAD", "Rules", "home_walls", "homes_with_line", "load_rules", "lots", "run"]
