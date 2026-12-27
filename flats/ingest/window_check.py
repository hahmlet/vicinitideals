"""Does our building have the windows a place asks for, on each wall its rule
reaches (FOLLOWUPS 187)?

Steph, 2026-12-27: "You need to work out what cities we comply with ... you
govern what lots we comply with." The question is the drawn plan's: which of the
building's four walls look at a street depends on how it stands on its lot, so
it is asked of each GREEN at the assign step, off the drawing and the lot's
street lines (quadfit's ``s4_lots.parquet``). No scan is needed.

* ``flats/config/window_rules.yaml``: each place's share, the walls it reaches
  and what counts, cited.
* ``flats/config/building_glass.yaml``: the glass of both our buildings, wall by
  wall. A design change is one line there.

**What it does to a lot.** While ``colour`` in the rules says ``note``, a lot
that misses carries a flag and keeps its colour. Whether a miss holds a lot
YELLOW is Steph's decision: the word ``hold`` does it, and then for the misses no
``approved`` building option clears. A lot GREEN only through the side-door
building has a switch of its own, ``side_door_only``: on ``hold``, one that misses
as drawn is YELLOW.

**The bare foundation** (:func:`bare_ground`). A wall's area runs down to the
ground where the place says so (``base``), so each GREEN's ground is read again,
at the plan's own floor. Where the code does not say, it is counted, and a plan
that misses for nothing else says so.

**What is tried for a lot that misses** (:func:`tries`): the plan turned end for
end, the side-door building (home 1's front door on its outside end), that building with one more
window in that end, windows in the last home's outside end (three, then four),
and the side-door building with those, each either way round. They need no new
search: the building covers the same ground. The building facing the lot's other
street does need one and is not tried.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from flats.foundation.frame import Frame, frame

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "flats" / "config" / "window_rules.yaml"
GLASS = ROOT / "flats" / "config" / "building_glass.yaml"

#: Quadfit's lot table, where the street lines are.
LOTS = "s4_lots.parquet"
#: The flag's reasons, by what would fix it: nothing tried, the side-door
#: building (or only turning the plan), one more window in home 1's end, windows in
#: the far end wall; or it has enough unless the bare foundation counts; or not judged.
WINDOWS_SHORT, WINDOWS_SIDE_DOOR = "WINDOWS_SHORT", "WINDOWS_SIDE_DOOR"
WINDOWS_HOME1_END, WINDOWS_FAR_END = "WINDOWS_HOME1_END", "WINDOWS_FAR_END"
WINDOWS_BARE_BASE = "WINDOWS_BARE_BASE"
WINDOWS_UNCHECKED = "WINDOWS_UNCHECKED"
#: The flag of a miss that is a note, and of one that holds the lot.
FLAG, HELD_FLAG = "WINDOWS-SHORT", "WINDOWS-HELD"
NOTE, HOLD = "note", "hold"

WALLS = ("front", "back", "stair_end", "plumbing_end")
WORDS = {
    "front": "the front",
    "back": "the back",
    "stair_end": "home 1's end (left, seen from the front)",
    "plumbing_end": "the last home's end (right, seen from the front)",
}
GROUPS = ("street", "front_street", "side_street", "door_street", "other_street", "not_street")
WINDOW = ("frame", "glass", "unsaid")
DOOR = ("slab", "slab_if_glazed", "glass")
STANDARD, SIDE_DOOR = "standard", "side_door"
#: Windows in the last home's outside end, the fewer first.
FAR_ENDS = ("far_end_3", "far_end_4")
#: One more window in home 1's outside end: the side-door building alone has any there.
HOME1_END = "stair_end_4"
OPTIONS = (HOME1_END, *FAR_ENDS)
#: What each building asks of Steph beyond the standard one, the least change first.
NEEDS: dict[str, frozenset[str]] = {
    STANDARD: frozenset(), SIDE_DOOR: frozenset({SIDE_DOOR}), **{f: frozenset({f}) for f in FAR_ENDS},
    **{f"{SIDE_DOOR}+{f}": frozenset({SIDE_DOOR, f}) for f in OPTIONS},
}
COUNTED, UNSAID, DRAWN = "counted", "unsaid", "drawn"
SQIN = 144.0
#: A wall is short only past this many sq ft: under it is the sums' own rounding.
TIE_SQFT = 0.05


# --- the building ----------------------------------------------------------------


@dataclass(frozen=True)
class Glass:
    """One building's walls: area, and what stands in each, by floor."""

    area: Mapping[str, float]
    ground: Mapping[str, float]
    #: Feet along each wall: what a foot of bare foundation adds to it.
    wide_ft: Mapping[str, float]
    #: wall -> ((piece, homes, on the ground floor), ...)
    pieces: Mapping[str, tuple[tuple[str, int, bool], ...]]
    windows: Mapping[str, Mapping[str, float]]
    doors: Mapping[str, Mapping[str, Any]]

    def has(self, wall: str, *, window: str, door: str, ground: bool = False) -> float:
        """Sq ft on ``wall`` that count the way a rule counts them."""
        got = 0.0
        for name, homes, low in self.pieces[wall]:
            if ground and not low:
                continue
            if name in self.windows:
                got += homes * self.windows[name]["frame" if window == "frame" else "glass"]
                continue
            d = self.doors[name]
            if door == "glass":
                got += homes * d["glass"]
            elif d["entrance"] and (door == "slab" or d["glass"] > 0):
                got += homes * d["slab"]
        return got


def buildings(doc: Mapping[str, Any]) -> dict[str, Glass]:
    """The buildings of :data:`NEEDS`, of the loaded ``building_glass.yaml``."""
    homes = int(doc["homes"])
    side, end = float(doc["home_width_in"]) * homes, float(doc["end_width_in"])
    wide = {"front": side, "back": side, "stair_end": end, "plumbing_end": end}
    known = {**doc["windows"], **doc["doors"]}
    if set(doc["buildings"]) != {STANDARD, SIDE_DOOR} or set(doc["options"]) != set(OPTIONS):
        raise ValueError(f"the buildings are {STANDARD} and {SIDE_DOOR}, and the options {', '.join(OPTIONS)}")
    every = {}
    for name, asks in NEEDS.items():
        every[name] = dict(doc["buildings"][SIDE_DOOR if SIDE_DOOR in asks else STANDARD])
        for option in asks - {SIDE_DOOR}:
            every[name].update(doc["options"][option])
    out = {}
    for name, walls in every.items():
        if set(walls) != set(WALLS):
            raise ValueError(f"{name}: the walls are {', '.join(WALLS)}")
        pieces: dict[str, tuple[tuple[str, int, bool], ...]] = {}
        for wall, rows in walls.items():
            got = [
                (piece, int(row["homes"]), floor == "ground")
                for row in rows for floor in ("ground", "upper") for piece in row.get(floor) or ()
            ]
            if bad := sorted({p for p, _, _ in got} - set(known)):
                raise ValueError(f"{name} {wall}: {bad} is no window or door in the list")
            if sum(int(row["homes"]) for row in rows) > homes:
                raise ValueError(f"{name} {wall}: more homes than the building has")
            pieces[wall] = tuple(got)
        out[name] = Glass(
            area={w: wide[w] * float(doc["wall_height_in"]) / SQIN for w in WALLS},
            ground={w: wide[w] * float(doc["floor_height_in"]) / SQIN for w in WALLS},
            wide_ft={w: wide[w] / 12.0 for w in WALLS},
            pieces=pieces, windows=doc["windows"], doors=doc["doors"],
        )
    return out


def load_glass(path: Path = GLASS) -> dict[str, Glass]:
    return buildings(yaml.safe_load(path.read_text(encoding="utf-8")))


# --- the rules -------------------------------------------------------------------


@dataclass(frozen=True)
class Owe:
    walls: str
    share: float
    window: str
    door: str
    ground: bool = False
    together: bool = False


@dataclass(frozen=True)
class Rule:
    id: str
    layer: str
    zones: tuple[str, ...]
    owes: tuple[Owe, ...] = ()
    #: Why nothing is asked, or why the lot is not judged.
    none: str = ""
    unread: str = ""
    exempt: tuple[str, ...] = ()
    not_where: tuple[str, ...] = ()
    cite: str = ""
    quote: str = ""
    #: Whether bare foundation is wall: COUNTED, or UNSAID or only DRAWN so in the
    #: code's figure (counted, and said so).
    base: str = ""


@dataclass(frozen=True)
class Rules:
    colour: str
    facing_deg: float
    facing_min_ft: float
    not_a_street: frozenset[str]
    rules: tuple[Rule, ...]
    #: The building options Steph has approved: a miss one of them clears is
    #: never held.
    approved: frozenset[str] = frozenset()
    #: NOTE or HOLD, for a lot GREEN only through the side-door building.
    side_door_only: str = HOLD

    def of(self, layer: str | None, zone: str | None) -> Rule | None:
        for r in self.rules:
            if r.layer == layer and (zone in r.zones or "*" in r.zones):
                return r
        return None


def _rule(row: Mapping[str, Any]) -> Rule:
    owes = []
    for o in row.get("owes") or ():
        got = Owe(
            o["walls"], float(o["share"]), o["window"], o["door"],
            {"wall": False, "ground": True}[o.get("of", "wall")], bool(o.get("together", False)),
        )
        if got.walls not in GROUPS or got.window not in WINDOW or got.door not in DOOR or not 0 < got.share < 1:
            raise ValueError(f"{row['id']}: {o} is no rule this check can read")
        owes.append(got)
    if sum(bool(x) for x in (owes, row.get("none"), row.get("unread"))) != 1:
        raise ValueError(f"{row['id']}: says one of owes, none, unread")
    if not (row.get("cite") or row.get("ruling") or row.get("unread")):
        raise ValueError(f"{row['id']}: cites nothing")
    if (row.get("base") in (COUNTED, UNSAID, DRAWN)) != bool(owes):
        raise ValueError(f"{row['id']}: a share says whether bare foundation is wall, {COUNTED}, {UNSAID} or {DRAWN}")
    if (row.get("base") == DRAWN) != bool((row.get("drawn") or {}).get("seen")):
        raise ValueError(f"{row['id']}: {DRAWN} says which figure and where it was seen")
    if bad := set(row.get("exempt") or ()) - {"flag_lot"}:
        raise ValueError(f"{row['id']}: nothing tells {sorted(bad)}")
    return Rule(
        str(row["id"]), str(row["layer"]), tuple(map(str, row["zones"])), tuple(owes),
        str(row.get("none") or ""), str(row.get("unread") or ""), tuple(row.get("exempt") or ()),
        tuple(row.get("not_where") or ()), str(row.get("cite") or ""), str(row.get("quote") or ""),
        str(row.get("base") or ""),
    )


def load_rules(path: Path = RULES) -> Rules:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if doc["colour"] not in (NOTE, HOLD):
        raise ValueError(f"{path.name}: colour is {NOTE} or {HOLD}")
    if doc["side_door_only"] not in (NOTE, HOLD):
        raise ValueError(f"{path.name}: side_door_only is {NOTE} or {HOLD}")
    rules = tuple(_rule(r) for r in doc["rules"])
    if len({r.id for r in rules}) != len(rules):
        raise ValueError(f"{path.name}: an id is used twice")
    if bad := set(doc["approved"]) - {SIDE_DOOR, *OPTIONS}:
        raise ValueError(f"{path.name}: {sorted(bad)} is no building option")
    return Rules(
        doc["colour"], float(doc["facing_deg"]), float(doc["facing_min_ft"]), frozenset(doc["not_a_street"]), rules,
        frozenset(doc["approved"]), doc["side_door_only"],
    )


# --- which walls face a street ------------------------------------------------------

Vec = tuple[float, float]


@dataclass(frozen=True)
class StreetLine:
    seg: tuple[float, float, float, float]
    out: Vec
    ft: float


def street_lines(edges: Sequence[Sequence[Any]], kinds: Sequence[str | None], rules: Rules) -> list[StreetLine]:
    """The lot's street lines and the way each looks out. ``edges`` is the lot's
    ring in order (``edges_json``: x1, y1, x2, y2, letter), ``kinds`` beside it."""
    twice = sum(e[0] * e[3] - e[2] * e[1] for e in edges)
    turn = 1.0 if twice > 0 else -1.0  # anticlockwise: out is to the right
    got = []
    for e, kind in zip(edges, kinds, strict=True):
        x1, y1, x2, y2, letter = e
        ft = math.hypot(x2 - x1, y2 - y1)
        if letter == "F" and kind not in rules.not_a_street and ft > 0:
            got.append(StreetLine((x1, y1, x2, y2), (turn * (y2 - y1) / ft, -turn * (x2 - x1) / ft), ft))
    return got


def looks(fr: Frame) -> dict[str, Vec]:
    """The way each wall looks out of the building."""
    ax, ay = fr.fr[0] - fr.fl[0], fr.fr[1] - fr.fl[1]
    bx, by = fr.bl[0] - fr.fl[0], fr.bl[1] - fr.fl[1]
    a, b = math.hypot(ax, ay), math.hypot(bx, by)
    right, back = (ax / a, ay / a), (bx / b, by / b)
    # Left and right are seen from the street, looking AT the building.
    return {
        "front": (-back[0], -back[1]), "back": back,
        "stair_end": (-right[0], -right[1]), "plumbing_end": right,
    }


def _facing(look: Vec, lines: Sequence[StreetLine], deg: float) -> float:
    """Ft of street line within ``deg`` of the way a wall looks."""
    floor = math.cos(math.radians(deg)) - 1e-9
    return sum(ln.ft for ln in lines if look[0] * ln.out[0] + look[1] * ln.out[1] >= floor)


OPPOSITE = {"front": "back", "back": "front", "stair_end": "plumbing_end", "plumbing_end": "stair_end"}


@dataclass(frozen=True)
class Stand:
    """How a building stands: the walls that face a street, and the front street."""

    street: tuple[str, ...]
    #: The walls facing the lot's front street, or the street across the lot from it.
    front_street: tuple[str, ...]
    #: Ft of bare foundation along each wall, on average (:func:`bare_ground`).
    bare: Mapping[str, float] = field(default_factory=dict)

    def turned(self) -> Stand:
        """The plan turned end for end: every wall trades places with its opposite."""
        def flip(ws: Iterable[str]) -> tuple[str, ...]:
            got = {OPPOSITE[w] for w in ws}
            return tuple(w for w in WALLS if w in got)
        return Stand(flip(self.street), flip(self.front_street), {OPPOSITE[w]: ft for w, ft in self.bare.items()})

    def group(self, name: str) -> tuple[str, ...]:
        if name == "street":
            return self.street
        if name == "not_street":
            return tuple(w for w in WALLS if w not in self.street)
        if name == "front_street":
            return self.front_street
        if name == "side_street":
            return tuple(w for w in self.street if w not in self.front_street)
        if name == "door_street":
            return tuple(w for w in self.street if w == "front")
        return tuple(w for w in self.street if w != "front")


def stand(fr: Frame, lines: Sequence[StreetLine], rules: Rules) -> Stand:
    """Which walls of the building at ``fr`` face a street, and which face the
    front street: the narrowest frontage, each line given to the wall it faces
    most squarely."""
    look = looks(fr)
    street = tuple(w for w in WALLS if _facing(look[w], lines, rules.facing_deg) >= rules.facing_min_ft)
    if not street:
        return Stand((), ())
    width = dict.fromkeys(street, 0.0)
    for ln in lines:
        width[max(street, key=lambda w: look[w][0] * ln.out[0] + look[w][1] * ln.out[1])] += ln.ft
    narrow = min(street, key=lambda w: width[w])
    return Stand(street, tuple(w for w in street if w in (narrow, OPPOSITE[narrow])))


# --- the answer ------------------------------------------------------------------


@dataclass(frozen=True)
class Miss:
    walls: tuple[str, ...]
    has: float
    owes: float
    ground: bool

    @property
    def short(self) -> float:
        return self.owes - self.has

    def text(self) -> str:
        where = " and ".join(WORDS[w] for w in self.walls) + (", ground floor" if self.ground else "")
        return f"{where}: {self.has:.0f} sq ft of the {self.owes:.0f} asked, {self.short:.0f} short"


def misses(rule: Rule, glass: Glass, at: Stand) -> list[Miss]:
    """Each wall (or walls taken together) of ``glass`` standing ``at`` that has
    less than ``rule`` asks."""
    out = []
    for o in rule.owes:
        walls = at.group(o.walls)
        area = dict(glass.ground if o.ground else glass.area)
        if not o.ground:
            for w in walls:
                area[w] += glass.wide_ft[w] * at.bare.get(w, 0.0)
        for ws in ([walls] if o.together and walls else [(w,) for w in walls]):
            has = sum(glass.has(w, window=o.window, door=o.door, ground=o.ground) for w in ws)
            owes = o.share * sum(area[w] for w in ws)
            if owes - has > TIE_SQFT:
                out.append(Miss(ws, has, owes, o.ground))
    return out


TURNED = "turned"
#: The drawing's key for home 1's front door on the street end (FOLLOWUPS 179).
END_DOOR = "end_door"
#: ``foundation_cap``'s word for doors the code makes face the street.
DOORS_TO_STREET = "entrance_faces_street"


def tries(
    rule: Rule, glass: Mapping[str, Glass], at: Stand, *, door_to_street: bool, drawn: str = STANDARD
) -> list[str]:
    """The changes with no new search that clear ``rule`` on a plan standing
    ``at``, a building of :data:`NEEDS` or one with ``_turned``, the least change
    first. ``door_to_street``: the code makes a main entrance face a street, so a
    plan with none there is no answer. ``drawn``: the building the plan already
    has."""
    out = []
    for name in sorted(NEEDS, key=lambda n: len(NEEDS[n] ^ NEEDS[drawn])):
        for turned in (False, True):
            if name == drawn and not turned:
                continue
            s = at.turned() if turned else at
            doors = {"front"} | ({"stair_end"} if SIDE_DOOR in NEEDS[name] else set())
            if door_to_street and not doors & set(s.street):
                continue
            if not misses(rule, glass[name], s):
                out.append(TURNED if name == STANDARD and turned else name + ("_turned" if turned else ""))
    return out


@dataclass(frozen=True)
class Answer:
    """One drawn plan. ``state``: passes, misses, no_rule, unread or unmeasured."""

    state: str
    why: str = ""
    rule: Rule | None = None
    at: Stand | None = None
    short: tuple[Miss, ...] = ()
    clears: tuple[str, ...] = ()
    #: Where the code does not say whether bare foundation is wall: whether the
    #: plan passes if it is not, and what else would clear it then.
    unless_bare: bool = False
    clears_unless_bare: tuple[str, ...] = ()
    #: The ground was not read: the bare foundation is a cautious stand-in.
    guessed: bool = False

    def cleared_by(self, approved: Iterable[str]) -> bool:
        """Whether a building that asks for no more than ``approved`` clears it."""
        return any(_asks(c) <= frozenset(approved) for c in self.clears)

    @property
    def by(self) -> str:
        """The flag's reason: what would fix it."""
        if self.state != "misses":
            return WINDOWS_UNCHECKED
        if self.unless_bare:
            return WINDOWS_BARE_BASE
        for c in (self.clears or self.clears_unless_bare)[:1]:
            if HOME1_END in _asks(c):
                return WINDOWS_HOME1_END
            return WINDOWS_FAR_END if _asks(c) & set(FAR_ENDS) else WINDOWS_SIDE_DOOR
        return WINDOWS_SHORT


def _asks(change: str) -> frozenset[str]:
    return NEEDS.get(change.removesuffix("_turned"), frozenset())


FIXES = {
    STANDARD: "the standard building fixes it",
    TURNED: "turning the plan end for end fixes it",
    SIDE_DOOR: "the side-door building fixes it",
    FAR_ENDS[0]: "three windows in the far end wall fix it",
    FAR_ENDS[1]: "four windows in the far end wall fix it",
    f"{SIDE_DOOR}+{HOME1_END}": "the side-door building with one more window in home 1's end wall fixes it",
    f"{SIDE_DOOR}+{FAR_ENDS[0]}": "the side-door building with three windows in the far end wall fixes it",
    f"{SIDE_DOOR}+{FAR_ENDS[1]}": "the side-door building with four windows in the far end wall fixes it",
}


def _fix(clears: Sequence[str]) -> str:
    """The least change's words (:func:`tries` lists it first)."""
    first = clears[0]
    turned = first != TURNED and first.endswith("_turned")
    return FIXES[first.removesuffix("_turned")] + (", the plan turned end for end" if turned else "")


#: Reads the bare foundation of a plan: its frame and assign row in, ft by wall
#: out, or None where no ground is held.
Ground = Callable[[Frame, Mapping[str, Any]], "dict[str, float] | None"]
#: ``flats.foundation.measure``'s names for the outside walls.
MEASURED = {"front": "front", "back": "back", "left end": "stair_end", "right end": "plumbing_end"}


def bare_ground(dem: Any) -> Ground:
    """The mean height of foundation left bare along each wall, ft, off ``dem``: the
    plan's own floor over the highest ground (8 in on a slab, 18 in raised, or the
    lower floor the plan was given), and the fall of the ground along the wall."""
    import numpy as np

    from flats.foundation import ground as grounds
    from flats.foundation import measure, place, settings

    s = settings.load()
    gx, gy = place.grid_xy(s)

    def read(fr: Frame, row: Mapping[str, Any]) -> dict[str, float] | None:
        cap = json.loads(row.get("foundation_cap") or "{}") or {}
        pts = fr.world(gx.ravel(), gy.ravel(), s.length_ft, s.width_ft, s.box_ft)
        ring = [fr.fl, fr.fr, fr.br, fr.bl, fr.fl]
        for coarse in (False, True):
            z_of, name, cell = dem.z_reader(ring, coarse=coarse)
            if z_of is None:
                continue
            z = np.asarray(z_of(pts), dtype=float).reshape(gy.shape)
            if np.isfinite(z).all():
                break
        else:
            return None
        g = grounds.cell_grid(z.tolist(), s, cell, f"{name} grid")
        low = float((cap.get("lowered") or {}).get("lower_in") or 0.0)
        got = measure.measure_lowered(g, low, s) if low else measure.measure(g, s)
        floor = s.slab_top_in if str(cap.get("best") or "").startswith("A") else s.clear_in
        return {MEASURED[ln.name]: (floor + ln.drop_mean_in) / 12.0 for ln in got.lines if ln.outside}

    return read


def ground_at(raw: str | Path | None) -> Ground | None:
    """:func:`bare_ground` off the elevation models the bridge run read (its
    ``meta.json``'s ``dem``); None where they are not on this machine."""
    if not raw or not (Path(raw) / "dem").is_dir():
        return None
    from flats.ingest import foundation_cap, quadfit

    return bare_ground(foundation_cap.dem_of(quadfit.terrain_at(Path(raw))))


def _bare(fr: Frame, row: Mapping[str, Any], ground: Ground | None) -> tuple[dict[str, float], bool]:
    """Ft of bare foundation by wall, and whether it was read: without the ground,
    every wall stands as high as the plan's worst door, and 18 in at least."""
    got = ground(fr, row) if ground is not None else None
    if got is not None:
        return got, True
    from flats.foundation import settings

    cap = json.loads(row.get("foundation_cap") or "{}") or {}
    worst = max(settings.load().clear_in, float(cap.get("height_in") or 0.0))
    return dict.fromkeys(WALLS, worst / 12.0), False


def posed(row: Mapping[str, Any], lot: Mapping[str, Any] | None, rules: Rules) -> tuple[tuple[Frame, Stand] | None, str]:
    """The building drawn on an assign ``row``, its front doors at the front, and how
    it stands to the streets of its ``lot`` (``edges_json``, ``street_kind_json``);
    None and why where that is not known."""
    drawing = json.loads(row.get("drawing") or "{}") or {}
    ring = drawing.get("building")
    if not ring:
        return None, "no building is drawn"
    if lot is None or not lot.get("edges_json"):
        return None, "the lot's street lines are not to hand"
    edges = json.loads(lot["edges_json"])
    kinds = json.loads(lot.get("street_kind_json") or "null") or [None] * len(edges)
    lines = street_lines(edges, kinds, rules)
    if not lines:
        return None, "no street line of the lot is known"
    fr = frame(ring, [ln.seg for ln in lines])
    mark = drawing.get(END_DOOR)
    if mark:
        # The side-door building is drawn (FOLLOWUPS 179): its front is the long
        # wall the other three doors stand on.
        out = looks(fr)["front"]
        if out[0] * mark["others_look"][0] + out[1] * mark["others_look"][1] < 0:
            fr = fr.turned()
        return (fr, stand(fr, lines, rules)), ""
    cap = json.loads(row.get("foundation_cap") or "{}") or {}
    if cap.get("door_face") == "away":
        fr = fr.turned()
    at = stand(fr, lines, rules)
    # The frame calls the long wall NEARER a street the front. Where the code
    # makes the doors face a street and only the other long wall does, the doors
    # are there: the screen held the plan to it.
    if cap.get("door_face_rule") == DOORS_TO_STREET and "front" not in at.street and "back" in at.street:
        fr = fr.turned()
        at = stand(fr, lines, rules)
    return (fr, at), ""


def by_side_door(row: Mapping[str, Any]) -> bool:
    """Whether the plan drawn on an assign ``row`` has home 1's front door on the
    street end. The screen tries that only on a lot with no GREEN without it
    (:mod:`flats.ingest.end_door`), so such a GREEN rests on that building."""
    return bool((json.loads(row.get("drawing") or "{}") or {}).get(END_DOOR))


def check(
    row: Mapping[str, Any], lot: Mapping[str, Any] | None, rules: Rules, glass: Mapping[str, Glass],
    ground: Ground | None = None,
) -> Answer:
    """The building drawn on an assign ``row`` -- the standard one, or the
    side-door one where the drawing says so -- against the place's rule.
    ``ground`` is :func:`bare_ground`'s; without it the bare foundation is a
    cautious stand-in."""
    rule = rules.of(row.get("layer_id"), row.get("zone"))
    if rule is None:
        return Answer("unread", f"nobody has read a window rule for {row.get('layer_id')} {row.get('zone')}")
    if rule.unread:
        return Answer("unread", rule.unread, rule)
    seen = json.loads(row.get("observed") or "{}") or {}
    if other := [k for k in rule.not_where if seen.get(k)]:
        return Answer("unread", f"another text governs here ({', '.join(other)})", rule)
    if rule.none:
        return Answer("no_rule", rule.none, rule)
    if "flag_lot" in rule.exempt and (seen.get("pdx_flag_lot") or seen.get("flag_lot")):
        return Answer("no_rule", "a flag lot is let off", rule)
    pose, why = posed(row, lot, rules)
    if pose is None:
        return Answer("unmeasured", why, rule)
    fr, at = pose
    bare, read = _bare(fr, row, ground)
    at = replace(at, bare=bare)
    drawn = SIDE_DOOR if by_side_door(row) else STANDARD
    short = misses(rule, glass[drawn], at)
    if not short:
        return Answer("passes", "", rule, at, guessed=not read)
    cap = json.loads(row.get("foundation_cap") or "{}") or {}
    to_street = drawn == SIDE_DOOR or cap.get("door_face_rule") == DOORS_TO_STREET
    clears = tuple(tries(rule, glass, at, drawn=drawn, door_to_street=to_street))
    unless, more = False, ()
    if rule.base in (UNSAID, DRAWN):
        left_out = replace(at, bare={})
        unless = not misses(rule, glass[drawn], left_out)
        more = tuple(tries(rule, glass, left_out, drawn=drawn, door_to_street=to_street))
    return Answer("misses", "", rule, at, tuple(short), clears, unless, more, not read)


BARE = {
    UNSAID: "bare foundation is not counted as wall, and the code does not say",
    DRAWN: "bare foundation is not counted as wall: the code's figure counts it, its words do not say",
}


def said(a: Answer) -> str:
    """The flag's own words, for a plan that misses or could not be judged."""
    if a.state != "misses":
        return f"the building's windows were not checked: {a.why}"
    bare = BARE.get(a.rule.base if a.rule else "", BARE[UNSAID])
    words = "too little window for the code on " + "; ".join(m.text() for m in a.short)
    if a.guessed:
        words += " (the ground along the wall was not read, so its bare foundation is a cautious stand-in)"
    if a.unless_bare:
        words += f". It has enough if {bare}"
    if a.clears:
        words += f". {_fix(a.clears).capitalize()}"
    less = a.clears_unless_bare[:1] if not a.unless_bare else ()
    if less and (not a.clears or len(_asks(less[0])) < len(_asks(a.clears[0]))):
        words += f". {_fix(a.clears_unless_bare).capitalize()} if {bare}"
    elif not a.clears and not a.unless_bare:
        words += (
            ". Nothing tried fixes it: not the side-door building, one more window in home 1's end, "
            "or windows in the far end wall"
        )
    if a.rule and a.rule.cite:
        words += f" ({a.rule.cite})"
    return words


# --- at the assign step ----------------------------------------------------------


def street_table(quadfit_dir: Path, tlids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The street lines of ``tlids``, of quadfit's lot table."""
    import pyarrow.parquet as pq

    want = {str(t).rstrip() for t in tlids}
    # The table pads some numbers with spaces, so it is matched here, not filtered.
    table = pq.read_table(quadfit_dir / LOTS, columns=["TLID", "edges_json", "street_kind_json"]).to_pylist()
    rows = [r for r in table if str(r["TLID"]).rstrip() in want]
    got: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = str(r["TLID"]).rstrip()
        if key in got and got[key]["edges_json"] != r["edges_json"]:
            r = {**r, "edges_json": None}  # one number, two lots: neither is judged
        got[key] = r
    return got


def side_door_greens(frame_: Any) -> list[str]:
    """The lots GREEN on a plan with home 1's door on the street end."""
    if not len(frame_):
        return []
    green = frame_[frame_["colour"] == "green"]
    return sorted(str(t).rstrip() for t, d in zip(green["TLID"], green["drawing"], strict=True)
                  if isinstance(d, str) and by_side_door({"drawing": d}))


def noted(frame_: Any, notes: Mapping[Any, tuple[str, str]]) -> Any:
    """``frame_`` with the flag added to each row of ``notes`` (index -> reason, words).
    Nothing else changes: not the colour, not the reasons."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    if not notes:
        return frame_
    frame_ = frame_.copy()
    frame_["flags"] = frame_["flags"].astype(object)
    for i, (by, words) in notes.items():
        parts = {"lot": str(frame_.at[i, "TLID"]).rstrip(), "design": frame_.at[i, "design"]}
        flag = flag_plan.make(FLAG, by, parts, source=words)
        flag_plan.validate([flag])
        flags = json.loads(frame_.at[i, "flags"] or "[]") + json.loads(flag_plan.dumps(cites.cited([flag])))
        frame_.at[i, "flags"] = json.dumps(flags, separators=(",", ":"))
    return frame_


def run(
    frame_: Any, streets: Mapping[str, Mapping[str, Any]], rules: Rules, glass: Mapping[str, Glass],
    ground: Ground | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Every GREEN row of the assign ``frame_`` checked: a miss is noted, or held
    YELLOW where the rules say so and no approved building option clears it. A plan
    with home 1's door on the street end follows ``side_door_only`` instead, and is
    held for any miss as drawn. And the count, by place, and of what would fix the
    misses."""
    from flats.ingest.holds import held

    counts: dict[str, dict[str, int]] = {}
    notes: dict[Any, tuple[str, str]] = {}
    hold: dict[str, dict[str, str]] = {}
    fixes: dict[str, int] = {}
    for i in frame_.index[frame_["colour"] == "green"] if len(frame_) else ():
        row = frame_.loc[i].to_dict()
        row = {k: v if isinstance(v, str) else None for k, v in row.items()}
        a = check(row, streets.get(str(row["TLID"]).rstrip()), rules, glass, ground)
        place = counts.setdefault(a.rule.id if a.rule else f"{row['layer_id']} {row['zone']}", {})
        place[a.state] = place.get(a.state, 0) + 1
        if a.state in ("misses", "unmeasured", "unread"):
            fixes[a.by] = fixes.get(a.by, 0) + 1
            if by_side_door(row):
                keep = rules.side_door_only == NOTE
            else:
                keep = rules.colour == NOTE or a.cleared_by(rules.approved)
            if not keep:
                hold.setdefault(a.by, {})[str(row["TLID"]).rstrip()] = said(a)
            else:
                notes[i] = (a.by, said(a))
    lots = {str(frame_.at[i, "TLID"]).rstrip() for i in notes}.union(*hold.values())
    frame_ = noted(frame_, notes)
    for by, words in sorted(hold.items()):
        frame_, _ = held(frame_, words, HELD_FLAG, by)
    return frame_, {
        "colour": rules.colour, "side_door_only": rules.side_door_only,
        "by_place": dict(sorted(counts.items())), "fixes": dict(sorted(fixes.items())),
        "held": sorted(set().union(*hold.values())), "lots": sorted(lots),
    }


__all__ = [
    "Answer", "Glass", "Rules", "Stand", "bare_ground", "buildings", "check", "ground_at", "load_glass", "load_rules", "misses", "run",
    "said", "stand", "street_table", "tries",
]
