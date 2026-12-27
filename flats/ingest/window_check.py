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
YELLOW is Steph's decision: the word ``hold`` does it.

**What is tried for a lot that misses** (:func:`tries`): the plan turned end for
end, and the side-door building (home 1's front door on its outside end), either
way round. Those need no new search: the building covers the same ground. The
building facing the lot's other street does need one and is not tried.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from flats.foundation.frame import Frame, frame

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "flats" / "config" / "window_rules.yaml"
GLASS = ROOT / "flats" / "config" / "building_glass.yaml"

#: Quadfit's lot table, where the street lines are.
LOTS = "s4_lots.parquet"
WINDOWS_SHORT = "WINDOWS_SHORT"
FLAG = "WINDOWS-SHORT"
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
SQIN = 144.0
#: A wall is short only past this many sq ft: under it is the sums' own rounding.
TIE_SQFT = 0.05


# --- the building ----------------------------------------------------------------


@dataclass(frozen=True)
class Glass:
    """One building's walls: area, and what stands in each, by floor."""

    area: Mapping[str, float]
    ground: Mapping[str, float]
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
    """Both buildings, of the loaded ``building_glass.yaml``."""
    homes = int(doc["homes"])
    side, end = float(doc["home_width_in"]) * homes, float(doc["end_width_in"])
    wide = {"front": side, "back": side, "stair_end": end, "plumbing_end": end}
    known = {**doc["windows"], **doc["doors"]}
    out = {}
    for name, walls in doc["buildings"].items():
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
            pieces=pieces, windows=doc["windows"], doors=doc["doors"],
        )
    if set(out) != {STANDARD, SIDE_DOOR}:
        raise ValueError(f"the buildings are {STANDARD} and {SIDE_DOOR}")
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


@dataclass(frozen=True)
class Rules:
    colour: str
    facing_deg: float
    facing_min_ft: float
    not_a_street: frozenset[str]
    rules: tuple[Rule, ...]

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
    if bad := set(row.get("exempt") or ()) - {"flag_lot"}:
        raise ValueError(f"{row['id']}: nothing tells {sorted(bad)}")
    return Rule(
        str(row["id"]), str(row["layer"]), tuple(map(str, row["zones"])), tuple(owes),
        str(row.get("none") or ""), str(row.get("unread") or ""), tuple(row.get("exempt") or ()),
        tuple(row.get("not_where") or ()), str(row.get("cite") or ""), str(row.get("quote") or ""),
    )


def load_rules(path: Path = RULES) -> Rules:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if doc["colour"] not in (NOTE, HOLD):
        raise ValueError(f"{path.name}: colour is {NOTE} or {HOLD}")
    rules = tuple(_rule(r) for r in doc["rules"])
    if len({r.id for r in rules}) != len(rules):
        raise ValueError(f"{path.name}: an id is used twice")
    return Rules(
        doc["colour"], float(doc["facing_deg"]), float(doc["facing_min_ft"]), frozenset(doc["not_a_street"]), rules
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

    def turned(self) -> Stand:
        """The plan turned end for end: every wall trades places with its opposite."""
        def flip(ws: Iterable[str]) -> tuple[str, ...]:
            got = {OPPOSITE[w] for w in ws}
            return tuple(w for w in WALLS if w in got)
        return Stand(flip(self.street), flip(self.front_street))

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

    def words(self) -> str:
        where = " and ".join(WORDS[w] for w in self.walls) + (", ground floor" if self.ground else "")
        return f"{where}: {self.has:.0f} sq ft of the {self.owes:.0f} asked, {self.short:.0f} short"


def misses(rule: Rule, glass: Glass, at: Stand) -> list[Miss]:
    """Each wall (or walls taken together) of ``glass`` standing ``at`` that has
    less than ``rule`` asks."""
    out = []
    for o in rule.owes:
        walls = at.group(o.walls)
        area = glass.ground if o.ground else glass.area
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
    ``at``: ``turned``, ``side_door``, ``side_door_turned``. ``door_to_street``:
    the code makes a main entrance face a street, so a plan with none there is no
    answer. ``drawn``: the building the plan already has."""
    out = []
    for name in (STANDARD, SIDE_DOOR):
        for turned in (False, True):
            if name == drawn and not turned:
                continue
            s = at.turned() if turned else at
            doors = {"front"} | ({"stair_end"} if name == SIDE_DOOR else set())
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
    clears: tuple[str, ...] = field(default=())


CLEARS = {
    STANDARD: "the standard building",
    TURNED: "the plan turned end for end",
    SIDE_DOOR: "the side-door building",
    SIDE_DOOR + "_turned": "the side-door building turned end for end",
}


def standing(row: Mapping[str, Any], lot: Mapping[str, Any] | None, rules: Rules) -> tuple[Stand | None, str]:
    """How the plan drawn on an assign ``row`` stands to the streets of its
    ``lot`` (``edges_json``, ``street_kind_json``); None and why where it is not
    known."""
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
        return stand(fr, lines, rules), ""
    cap = json.loads(row.get("foundation_cap") or "{}") or {}
    if cap.get("door_face") == "away":
        fr = fr.turned()
    at = stand(fr, lines, rules)
    # The frame calls the long wall NEARER a street the front. Where the code
    # makes the doors face a street and only the other long wall does, the doors
    # are there: the screen held the plan to it.
    if cap.get("door_face_rule") == DOORS_TO_STREET and "front" not in at.street and "back" in at.street:
        at = at.turned()
    return at, ""


def check(
    row: Mapping[str, Any], lot: Mapping[str, Any] | None, rules: Rules, glass: Mapping[str, Glass]
) -> Answer:
    """The building drawn on an assign ``row`` -- the standard one, or the
    side-door one where the drawing says so -- against the place's rule."""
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
    at, why = standing(row, lot, rules)
    if at is None:
        return Answer("unmeasured", why, rule)
    drawn = SIDE_DOOR if (json.loads(row["drawing"]) or {}).get(END_DOOR) else STANDARD
    short = misses(rule, glass[drawn], at)
    if not short:
        return Answer("passes", "", rule, at)
    cap = json.loads(row.get("foundation_cap") or "{}") or {}
    clears = tries(rule, glass, at, drawn=drawn,
                   door_to_street=drawn == SIDE_DOOR or cap.get("door_face_rule") == DOORS_TO_STREET)
    return Answer("misses", "", rule, at, tuple(short), tuple(clears))


def said(a: Answer) -> str:
    """The flag's own words, for a plan that misses or could not be judged."""
    if a.state != "misses":
        return f"the building's windows were not checked: {a.why}"
    words = "too little window for the code on " + "; ".join(m.words() for m in a.short)
    words += ". Clears with " + " or ".join(CLEARS[c] for c in a.clears) if a.clears else (
        ". Neither turning the plan end for end nor the side-door building clears it")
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


def noted(frame_: Any, notes: Mapping[Any, str]) -> Any:
    """``frame_`` with the flag added to each row of ``notes`` (index -> words).
    Nothing else changes: not the colour, not the reasons."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    if not notes:
        return frame_
    frame_ = frame_.copy()
    frame_["flags"] = frame_["flags"].astype(object)
    for i, words in notes.items():
        parts = {"lot": str(frame_.at[i, "TLID"]).rstrip(), "design": frame_.at[i, "design"]}
        flag = flag_plan.make(FLAG, WINDOWS_SHORT, parts, source=words)
        flag_plan.validate([flag])
        flags = json.loads(frame_.at[i, "flags"] or "[]") + json.loads(flag_plan.dumps(cites.cited([flag])))
        frame_.at[i, "flags"] = json.dumps(flags, separators=(",", ":"))
    return frame_


def run(
    frame_: Any, streets: Mapping[str, Mapping[str, Any]], rules: Rules, glass: Mapping[str, Glass]
) -> tuple[Any, dict[str, Any]]:
    """Every GREEN row of the assign ``frame_`` checked: a miss is noted, or held
    YELLOW where the rules say so. And the count, by place."""
    from flats.ingest.holds import held

    counts: dict[str, dict[str, int]] = {}
    notes: dict[Any, str] = {}
    for i in frame_.index[frame_["colour"] == "green"] if len(frame_) else ():
        row = frame_.loc[i].to_dict()
        row = {k: v if isinstance(v, str) else None for k, v in row.items()}
        a = check(row, streets.get(str(row["TLID"]).rstrip()), rules, glass)
        place = counts.setdefault(a.rule.id if a.rule else f"{row['layer_id']} {row['zone']}", {})
        place[a.state] = place.get(a.state, 0) + 1
        if a.state in ("misses", "unmeasured", "unread"):
            notes[i] = said(a)
    of = {i: str(frame_.at[i, "TLID"]).rstrip() for i in notes}
    if rules.colour == HOLD:
        frame_, _ = held(frame_, {of[i]: words for i, words in notes.items()}, FLAG, WINDOWS_SHORT)
    else:
        frame_ = noted(frame_, notes)
    return frame_, {"colour": rules.colour, "by_place": dict(sorted(counts.items())), "lots": sorted(set(of.values()))}


__all__ = [
    "Answer", "Glass", "Rules", "Stand", "buildings", "check", "load_glass", "load_rules", "misses", "run",
    "said", "stand", "street_table", "tries",
]
