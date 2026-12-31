"""Does our building have the windows a place asks for, on each wall its rule
reaches (FOLLOWUPS 187)?

Steph, 2026-12-27: "You need to work out what cities we comply with ... you
govern what lots we comply with." The question is the drawn plan's: which of the
building's four walls look at a street depends on how it stands on its lot, so
it is asked of each GREEN at the assign step, off the drawing and the lot's
street lines (quadfit's ``s4_lots.parquet``). No scan is needed.

* ``flats/config/window_rules.yaml``: each place's share, the walls it reaches
  and what counts, cited.
* ``flats/config/building_glass.yaml``: the sizes and the glass of both our
  buildings, wall by wall, for each design. A design change is one line there. A
  design with no block there is not judged: it is never read off another's walls.
* ``flats/config/street_features.yaml``: the places whose building has grids in its
  street-facing windows, and the clear glass they leave (FOLLOWUPS 606).

**What it does to a lot.** With ``colour: hold`` in the rules a GREEN lot that
misses, and that no ``approved`` building option clears, is YELLOW, never RED (Steph,
2026-12-27, rulings.yaml ``2026-12-27-window-miss-turns-yellow``). A lot whose rule
nobody has read, or whose plan cannot be judged, is no miss: it keeps its colour, says
so, and is counted. ``colour: note`` flags the miss alone. A lot GREEN only through
the side-door building has a switch of its own, ``side_door_only``: on ``hold``, one
that misses where it stands, or cannot be judged, is YELLOW.

**An option that was never measured does not keep a lot GREEN**
(:meth:`Answer.cleared_by`): the plan turned end for end puts its doors on ground
nobody read, and the side-door building on a plan drawn without it puts a door and its
steps on a new wall. The second is read here (:mod:`flats.ingest.end_door_swap`).

**The bare foundation** (:func:`bare_ground`). A wall's area runs down to the
ground where the place says so (``base``), so each GREEN's ground is read again,
at the plan's own floor. Where the code does not say, it is counted, and a plan
that misses for nothing else says so.

**What is tried for a lot that misses** (:func:`tries`): the plan turned end for
end, the side-door building (home 1's front door on its outside end), and either with more glass --
a bigger window in each home's front, one more in home 1's end, and, only where
nothing else tried works and the code asks windows of that wall, windows in the last home's
outside end -- alone and together, each either way round. They need no
new search: the building covers the same ground. The building facing the lot's other
street does need one and is not tried; the flag says so.

**The lines are the ones the screen read** (:func:`street_table`): a jog, a street, an
unbuilt strip or a footpath the lot map misses faces a wall as much as any other. Where
nobody has settled whether a line is street line, the plan has to pass both ways. So too
beside a private lane only OpenStreetMap shows, where the place's code makes it a
street (``lanes`` in the rules, :mod:`flats.ingest.side_lanes`, FOLLOWUPS 610).

**The glass is an estimate.** A wall counted by its glass that has nearly what it
owes, over or under (``glass_estimate_within``), carries a second flag and no colour.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
from pathlib import Path
from typing import Any

import yaml

from flats.foundation.frame import Frame, frame
from flats.ingest import drive_off, missed_streets, short_lines, side_lanes
from flats.ingest.end_door_swap import UNREAD, Swap
from flats.rules import street_features

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "flats" / "config" / "window_rules.yaml"
GLASS = ROOT / "flats" / "config" / "building_glass.yaml"

#: Quadfit's lot table, where the street lines are.
LOTS = "s4_lots.parquet"
#: The flag's reasons, by what would fix it: nothing tried, the side-door
#: building (or only turning the plan), more glass in the front, home 1's end or the
#: far end wall, or in several of them at once; or it has enough unless the bare foundation counts; or not judged.
WINDOWS_SHORT, WINDOWS_SIDE_DOOR = "WINDOWS_SHORT", "WINDOWS_SIDE_DOOR"
WINDOWS_HOME1_END, WINDOWS_FAR_END = "WINDOWS_HOME1_END", "WINDOWS_FAR_END"
WINDOWS_FRONT, WINDOWS_SEVERAL = "WINDOWS_FRONT", "WINDOWS_SEVERAL"
WINDOWS_BARE_BASE = "WINDOWS_BARE_BASE"
#: Only options agreed to one by one, on a building nobody has designed with them together.
WINDOWS_NOT_DESIGNED = "WINDOWS_NOT_DESIGNED"
#: A wall within ``glass_estimate_within`` of what it owes, pass or miss.
WINDOWS_ESTIMATE = "WINDOWS_ESTIMATE"
WINDOWS_UNCHECKED = "WINDOWS_UNCHECKED"
#: The flag of a miss that is a note, of one that holds the lot, and of a wall
#: whose answer rests on the glass estimate.
FLAG, HELD_FLAG, NEAR_FLAG = "WINDOWS-SHORT", "WINDOWS-HELD", "WINDOWS-NEAR"
NOTE, HOLD = "note", "hold"

WALLS = ("front", "back", "stair_end", "plumbing_end")
WORDS = {
    "front": "the front",
    "back": "the back",
    "stair_end": "home 1's end (left, seen from the front)",
    "plumbing_end": "the last home's end (right, seen from the front)",
}
#: The other text a rule's ``not_where`` sends a lot to, in words.
OTHER_TEXT = {
    "pdx_gateway_min_far": "Portland's Gateway plan district",
    "pdx_hollywood_min_far": "Portland's Hollywood plan district",
    "pdx_nw_min_far_cm2": "Portland's Northwest plan district",
    "pdx_nw_min_far_cm3": "Portland's Northwest plan district",
    "south_hillsboro_plan_district": "the South Hillsboro plan district",
    "hillsboro_downtown_plan_district": "Hillsboro's Downtown plan district",
}
GROUPS = ("street", "front_street", "side_street", "door_street", "other_street", "not_street")
WINDOW = ("frame", "glass", "unsaid")
DOOR = ("slab", "slab_if_glazed", "glass")
STANDARD, SIDE_DOOR = "standard", "side_door"
#: Windows in the last home's outside end, the fewer first: upstairs only, then both floors.
FAR_ENDS = ("far_end_a", "far_end_ab")
#: One more window in home 1's outside end: the side-door building alone has any there.
HOME1_END = "stair_end_4"
#: One upstairs window in each home's front made 60x60.
FRONT = "front_70"
OPTIONS = (FRONT, HOME1_END, *FAR_ENDS)


def _every() -> dict[str, frozenset[str]]:
    """Either building with every set of options that can stand on it together: one
    window more in home 1's end is the side-door building's, and the far end has
    upstairs windows only or both floors'."""
    got: dict[str, frozenset[str]] = {}
    for n in range(len(OPTIONS) + 1):
        for more in combinations(OPTIONS, n):
            if set(FAR_ENDS) <= set(more):
                continue
            for base in (STANDARD, SIDE_DOOR):
                if HOME1_END in more and base == STANDARD:
                    continue
                asks = (SIDE_DOOR, *more) if base == SIDE_DOOR else more
                got["+".join(asks) or STANDARD] = frozenset(asks)
    return got


#: What each building asks of Steph beyond the standard one, the least change first.
NEEDS = _every()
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
    #: The walls whose windows have grids in them.
    grids: tuple[str, ...] = ()

    def _window(self, wall: str, name: str, how: str) -> float:
        if how == "frame":
            return self.windows[name]["frame"]
        return street_features.load().grid_glass[name] if wall in self.grids else self.windows[name]["glass"]

    def has(self, wall: str, *, window: str, door: str, ground: bool = False) -> float:
        """Sq ft on ``wall`` that count the way a rule counts them (``door`` "none":
        its windows alone)."""
        got = 0.0
        for name, homes, low in self.pieces[wall]:
            if ground and not low:
                continue
            if name in self.windows:
                got += homes * self._window(wall, name, window)
                continue
            d = self.doors[name]
            if door == "glass":
                got += homes * d["glass"]
            elif door != "none" and d["entrance"] and (door == "slab" or d["glass"] > 0):
                got += homes * d["slab"]
        return got


def buildings(doc: Mapping[str, Any]) -> dict[str, Glass]:
    """The buildings of :data:`NEEDS`, of one design of ``building_glass.yaml`` with
    the file's ``windows`` and ``doors``."""
    homes = int(doc["homes"])
    side, end = float(doc["home_width_in"]) * homes, float(doc["end_width_in"])
    wide = {"front": side, "back": side, "stair_end": end, "plumbing_end": end}
    known = {**doc["windows"], **doc["doors"]}
    if set(doc["buildings"]) != {STANDARD, SIDE_DOOR} or set(doc["options"]) != set(OPTIONS):
        raise ValueError(f"the buildings are {STANDARD} and {SIDE_DOOR}, and the options {', '.join(OPTIONS)}")
    every = {}
    for name, asks in NEEDS.items():
        base = SIDE_DOOR if SIDE_DOOR in asks else STANDARD
        every[name] = dict(doc["buildings"][base])
        for option in sorted(asks - {SIDE_DOOR}):
            drawn = doc["options"][option]
            if base not in drawn and "either" not in drawn:
                raise ValueError(f"{option}: not drawn on the {base} building")
            every[name].update(drawn.get(base) or drawn["either"])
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


#: design (as an assign row names it) -> its buildings.
Designs = Mapping[str, Mapping[str, Glass]]


def load_glass(path: Path = GLASS) -> dict[str, dict[str, Glass]]:
    """Every design the file holds sizes and windows for."""
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    shared = {"windows": doc["windows"], "doors": doc["doors"]}
    return {str(name): buildings({**row, **shared}) for name, row in doc["designs"].items()}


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


#: What ``one_lot`` of a place's ``lanes`` may say.
OTHER_LAND = "other_land"
#: What ``condominium`` of a place's ``lanes`` may say.
DRIVEWAY = "driveway"


@dataclass(frozen=True)
class Lane:
    """What a private lane only OpenStreetMap shows has to be before its place calls it a
    street (``lanes``): serving this many lots, 0 for never, and on ground of this kind."""

    from_lots: int
    ground: str = side_lanes.LOT
    cite: str = ""
    quote: str = ""
    #: A way to one lot is a street too where it runs over somebody else's land
    #: (``one_lot: other_land``): not that lot's own driveway.
    one_lot: bool = False
    #: The zones whose rule on where parking stands beside a street reaches such a lane too
    #: (``parking``, :mod:`flats.ingest.side_roads`); "*" every zone, none where it does not.
    parking: tuple[str, ...] = ()
    #: A condominium's drive on its own common ground is the site's driveway there, no street
    #: (``condominium: driveway``).
    condo_drive: bool = False

    def keeps_parking(self, zone: str | None) -> bool:
        """Whether parking in ``zone`` is kept off such a lane as off any street."""
        return "*" in self.parking or zone in self.parking

    def counts(self, row: Mapping[str, Any], from_lots: int | None = None) -> bool:
        """Whether ``row`` of :mod:`flats.ingest.side_lanes` is a street."""
        least = self.from_lots if from_lots is None else from_lots
        if not self.from_lots:
            return False
        if side_lanes.is_road(row):
            return True
        if self.condo_drive and row.get("condo"):
            return False
        if self.one_lot and not row["own"]:
            least = 1
        return row["lots"] >= least and (self.ground != side_lanes.TRACT or row["on"] == side_lanes.TRACT)


def _lane(layer: str, row: Mapping[str, Any]) -> Lane:
    least = row["from_lots"]
    parking = row.get("parking")
    if parking is not None and (least == "never" or not parking["zones"] or not (parking["cite"] and parking["quote"])):
        raise ValueError(f"lanes: {layer}: parking names its zones, cites and quotes its rule, and is of a place that has such streets")
    if least == "never":
        return Lane(0, side_lanes.LOT, row["cite"], row["quote"])
    if type(least) is not int or least < 1 or row["ground"] not in ("any", side_lanes.TRACT) or row.get("one_lot", OTHER_LAND) != OTHER_LAND:
        raise ValueError(f"lanes: {layer}: from_lots is 1 or more or never, ground any or tract, and one_lot {OTHER_LAND}")
    condo = row.get("condominium")
    if condo is not None and (condo["is"] != DRIVEWAY or not (condo["cite"] and condo["quote"] and condo["ruling"])):
        raise ValueError(f"lanes: {layer}: condominium is a {DRIVEWAY}, cited, quoted and by a ruling")
    ground = side_lanes.TRACT if row["ground"] == side_lanes.TRACT else side_lanes.LOT
    return Lane(least, ground, row["cite"], row["quote"], "one_lot" in row, tuple(map(str, parking["zones"])) if parking else (), condo is not None)


def _no_street(doc: Mapping[str, Any], places: Iterable[str]) -> dict[str, frozenset[str]]:
    """The ways read on an aerial photo and found no street (``no_street``): a lot's number
    -> those beside it. A row says what its place's words call the way, and what was seen."""
    texts = doc["texts"]
    for layer, kinds in texts.items():
        if layer not in places or any(not (t.get("ruling") or (t.get("cite") and t.get("quote"))) for t in kinds.values()):
            raise ValueError(f"no_street: {layer}: a place of lanes, each text cited and quoted or a ruling")
    got: dict[str, set[str]] = {}
    for way, row in doc["ways"].items():
        if row["is"] not in texts.get(row["in"], ()) or not row["lots"] or not str(row.get("saw") or "").strip():
            raise ValueError(f"no_street: way {way}: what its place calls it, its lots, and what was seen")
        for tlid in row["lots"]:
            got.setdefault(str(tlid), set()).add(str(way))
    return {tlid: frozenset(ways) for tlid, ways in got.items()}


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
    #: What to say of a GREEN that needs all of some options (window_rules.yaml ``remarks``).
    remarks: tuple[tuple[frozenset[str], str], ...] = field(default=(), kw_only=True)
    #: Options no building has together yet (:attr:`Answer.undesigned`).
    undesigned: tuple[frozenset[str], ...] = ()
    #: NOTE or HOLD, for a lot GREEN only through the side-door building.
    side_door_only: str = HOLD
    #: How near what it owes a wall counted by glass rests on the glass estimate.
    near: float = 0.05
    #: layer -> which private lane is a street there.
    lanes: Mapping[str, Lane] = field(default_factory=dict)
    #: A lot's number -> the ways beside it that somebody looked at and are no street.
    no_street: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def ways(self, tlid: str, beside: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """``beside``, the lot's rows of :mod:`flats.ingest.side_lanes`, without those, and
        without the ones on ground the county's words show is no tract (FOLLOWUPS 649)."""
        gone = self.no_street.get(tlid.rstrip(), frozenset())
        off = drive_off.load().get(tlid.rstrip())
        return [x for x in beside if x["osm"] not in gone and not (off and x["osm"] in off.osm)]

    def is_street(self, letter: str, kind: str | None) -> bool:
        return letter == "F" and kind != DRIVEWAY and kind not in self.not_a_street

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
    if bad := set(row.get("not_where") or ()) - set(OTHER_TEXT):
        raise ValueError(f"{row['id']}: no words for {sorted(bad)}")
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
    undesigned = tuple(frozenset(row["options"]) for row in doc["not_designed"] or ())
    if bad := [sorted(x) for x in undesigned if len(x) < 2 or not any(x <= asks for asks in NEEDS.values())]:
        raise ValueError(f"{path.name}: not_designed names options that are not two or more of one building: {bad}")
    if any(not str(row.get("why") or "").strip() for row in doc["not_designed"] or ()):
        raise ValueError(f"{path.name}: not_designed says who said so of each")
    remarks = tuple((frozenset(row["options"]), str(row.get("says") or "").strip()) for row in doc.get("remarks") or ())
    if bad := [sorted(x) for x, words in remarks if not words or not any(x <= asks for asks in NEEDS.values())]:
        raise ValueError(f"{path.name}: remarks need words and the options of one building: {bad}")
    if any(not str(why or "").strip() for why in doc["corner_read"].values()):
        raise ValueError(f"{path.name}: corner_read says why each lot is a corner")
    lanes = {str(layer): _lane(layer, row) for layer, row in doc["lanes"].items()}
    if bad := sorted({x.layer for x in rules if x.owes} ^ set(lanes)):
        raise ValueError(f"{path.name}: lanes says of each place with a window share, and no other, what is a street: {bad}")
    return Rules(
        doc["colour"], float(doc["facing_deg"]), float(doc["facing_min_ft"]), frozenset(doc["not_a_street"]), rules,
        frozenset(doc["approved"]), undesigned, doc["side_door_only"], float(doc["glass_estimate_within"]),
        lanes, _no_street(doc["no_street"], lanes), remarks=remarks,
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
        if rules.is_street(letter, kind) and ft > 0:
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
    #: Whether the place's building has grids in the windows that face a street.
    grids: bool = False

    def of(self, glass: Glass) -> Glass:
        """``glass`` as it stands here: with grids in its street walls, or none."""
        return replace(glass, grids=self.street) if self.grids else glass

    def turned(self) -> Stand:
        """The plan turned end for end: every wall trades places with its opposite."""
        def flip(ws: Iterable[str]) -> tuple[str, ...]:
            got = {OPPOSITE[w] for w in ws}
            return tuple(w for w in WALLS if w in got)
        bare = {OPPOSITE[w]: ft for w, ft in self.bare.items()}
        return Stand(flip(self.street), flip(self.front_street), bare, self.grids)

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


#: Less street line than this facing a wall is a jog or a corner cut, no frontage, ft.
JOG_FT = 5.0


def stand(fr: Frame, lines: Sequence[StreetLine], rules: Rules) -> Stand:
    """Which walls of the building at ``fr`` face a street, and which face the
    front street: the narrowest frontage, each line given to the wall it faces
    most squarely. A wall that only a jog faces (:data:`JOG_FT`) owes a street's windows
    (FOLLOWUPS 650) and makes no jog the lot's front street, for which the other walls
    would owe less."""
    look = looks(fr)
    street = tuple(w for w in WALLS if _facing(look[w], lines, rules.facing_deg) >= rules.facing_min_ft)
    if not street:
        return Stand((), ())
    width = dict.fromkeys(street, 0.0)
    for ln in lines:
        width[max(street, key=lambda w: look[w][0] * ln.out[0] + look[w][1] * ln.out[1])] += ln.ft
    wide = [w for w in street if _facing(look[w], lines, rules.facing_deg) >= JOG_FT]
    narrow = min(wide or street, key=lambda w: width[w])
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
        # A miss under a square foot keeps its decimal: "244 of the 244 asked, 0 short" says nothing.
        at = 0 if self.short >= 1 else 1
        return f"{self.where()}: {self.has:.{at}f} sq ft of the {self.owes:.{at}f} asked, {self.short:.{at}f} short"

    def where(self) -> str:
        return " and ".join(WORDS[w] for w in self.walls) + (", ground floor" if self.ground else "")


def owed(rule: Rule, glass: Glass, at: Stand) -> list[tuple[Owe, Miss]]:
    """Each wall (or walls taken together) of ``glass`` standing ``at`` that
    ``rule`` reaches: what it has and what it owes, short or not."""
    out, glass = [], at.of(glass)
    for o in rule.owes:
        walls = at.group(o.walls)
        area = dict(glass.ground if o.ground else glass.area)
        if not o.ground:
            for w in walls:
                area[w] += glass.wide_ft[w] * at.bare.get(w, 0.0)
        for ws in ([walls] if o.together and walls else [(w,) for w in walls]):
            has = sum(glass.has(w, window=o.window, door=o.door, ground=o.ground) for w in ws)
            owes = o.share * sum(area[w] for w in ws)
            out.append((o, Miss(ws, has, owes, o.ground)))
    return out


def misses(rule: Rule, glass: Glass, at: Stand) -> list[Miss]:
    """The walls that have less than ``rule`` asks."""
    return [m for _, m in owed(rule, glass, at) if m.short > TIE_SQFT]


def nearly(rule: Rule, glass: Glass, at: Stand, within: float) -> tuple[Miss, ...]:
    """The walls counted by their glass that have within ``within`` of what they
    owe, over or under: the answer there rests on the factory's glass estimate."""
    return tuple(m for o, m in owed(rule, glass, at) if o.window != "frame" and abs(m.short) <= within * m.owes)


TURNED = "turned"
#: The drawing's key for home 1's front door on the street end (FOLLOWUPS 179).
END_DOOR = "end_door"
#: ``foundation_cap``'s word for doors the code makes face the street.
DOORS_TO_STREET = "entrance_faces_street"


def far_end_owes(rule: Rule, glass: Glass, at: Stand) -> bool:
    """Whether ``rule`` asks windows of the last home's outside end, standing ``at``."""
    return any("plumbing_end" in m.walls for _, m in owed(rule, glass, at))


def tries(
    rule: Rule, glass: Mapping[str, Glass], at: Stand, *, door_to_street: bool, drawn: str = STANDARD,
    approved: frozenset[str] = frozenset(),
) -> list[str]:
    """The changes with no new search that clear ``rule`` on a plan standing
    ``at``, a building of :data:`NEEDS` or one with ``_turned``: those that ask for
    no more than is ``approved``, then the rest. In each, the order Steph set
    (2026-12-27): the drawn building, that plan turned, the other building, and
    windows in the last home's end only after all of those, and only where the code asks
    windows of that wall (:func:`far_end_owes`): on a corner, by a second street that
    makes none, or beside a private road the place counts as a street (Steph, 2026-12-31,
    FOLLOWUPS 629). ``door_to_street``: the code makes a main entrance face a street, so a
    plan with none there is no answer. ``drawn``: the building the plan already has."""
    def order(change: tuple[str, bool]) -> tuple[Any, ...]:
        name, turned = change
        asks = NEEDS[name]
        far = max((FAR_ENDS.index(o) + 1 for o in asks & set(FAR_ENDS)), default=0)
        return (not asks <= approved, far, (SIDE_DOOR in asks) != (drawn == SIDE_DOOR), turned, len(asks))

    out = []
    for name, turned in sorted(((n, t) for n in NEEDS for t in (False, True)), key=order):
        if name == drawn and not turned:
            continue
        s = at.turned() if turned else at
        if NEEDS[name] & set(FAR_ENDS) and not far_end_owes(rule, glass[name], s):
            continue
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
    #: The walls, as drawn, whose answer rests on the glass estimate; and whether
    #: the fix named first leaves one.
    near: tuple[Miss, ...] = ()
    fix_near: bool = False
    #: The building the plan is drawn with.
    drawn: str = STANDARD
    #: Why the side-door building is not shown to stand where the standard one is
    #: drawn; "" where it is. Read only where the answer rests on it.
    swap: str = UNREAD
    #: Whether the plan has enough at the smaller share state law makes a city allow:
    #: YES, ONLY_DOORS where it does if its doors count toward the least the law asks
    #: for "as window area", which the law does not say, or "" for neither.
    waived: str = ""
    #: The building that has enough there, in words.
    waived_on: str = ""
    #: The lanes counted as streets in this reading (:func:`readings`), and why there.
    lanes: tuple[Mapping[str, Any], ...] = ()
    lane_cite: str = ""
    #: The sets of options no building has together yet (window_rules.yaml ``not_designed``).
    undesigned: tuple[frozenset[str], ...] = ()
    #: What the owner must know of some options (window_rules.yaml ``remarks``).
    remarks: tuple[tuple[frozenset[str], str], ...] = ()
    #: The change named first would clear the plan today were it designed: all else holds.
    waits: bool = False

    def cleared_by(self, approved: Iterable[str]) -> bool:
        """Whether a building that asks for no more than ``approved``, is designed, and is
        measured where this plan stands, clears it."""
        return any(self._can(c, approved) == 0 for c in self.clears)

    def designed(self, change: str) -> bool:
        """Whether a building with all that ``change`` asks for has been designed."""
        return not any(both <= _asks(change) for both in self.undesigned)

    def _can(self, change: str, approved: Iterable[str]) -> int:
        """0 where the lot can have ``change`` today, 1 where only its design is missing, 2
        where more is."""
        if not (_asks(change) <= frozenset(approved) and self.measured(change)):
            return 2
        return 0 if self.designed(change) else 1

    def first(self, clears: Iterable[str], approved: Iterable[str]) -> tuple[str, ...]:
        """``clears`` with what the lot can have first, then what only waits for a design."""
        return tuple(sorted(clears, key=lambda c: self._can(c, approved)))

    def measured(self, change: str) -> bool:
        """Whether ``change`` puts every door where its steps were measured: not the
        plan turned end for end, and the other building only where :attr:`swap` shows
        it. The standard building on a side-door plan was tried first, and did not
        make the lot GREEN."""
        if change == TURNED or change.endswith("_turned"):
            return False
        side = SIDE_DOOR in _asks(change)
        return side if self.drawn == SIDE_DOOR else not side or not self.swap

    @property
    def by(self) -> str:
        """The flag's reason: what would fix it."""
        if self.state != "misses":
            return WINDOWS_UNCHECKED
        if self.waits:
            return WINDOWS_NOT_DESIGNED
        if self.unless_bare:
            return WINDOWS_BARE_BASE
        for c in (self.clears or self.clears_unless_bare)[:1]:
            more = sorted(_asks(c) - {SIDE_DOOR})
            if len(more) > 1:
                return WINDOWS_SEVERAL
            return BY.get(more[0], WINDOWS_FAR_END) if more else WINDOWS_SIDE_DOOR
        return WINDOWS_SHORT


def _asks(change: str) -> frozenset[str]:
    return NEEDS.get(change.removesuffix("_turned"), frozenset())


BY = {FRONT: WINDOWS_FRONT, HOME1_END: WINDOWS_HOME1_END}
MORE = {
    FRONT: "a bigger upstairs front window in each home",
    HOME1_END: "one more window in home 1's end wall",
    FAR_ENDS[0]: "two upstairs windows in the far end wall",
    FAR_ENDS[1]: "two upstairs and three downstairs windows in the far end wall",
}


def _change(change: str) -> str:
    """A change of :func:`tries` in words."""
    asks = _asks(change)
    more = " and ".join(MORE[o] for o in OPTIONS if o in asks)
    if change == TURNED:
        return "turning the plan end for end"
    if SIDE_DOOR in asks:
        return "the side-door building" + (f" with {more}" if more else "")
    return more or "the standard building"


def _fix(clears: Sequence[str]) -> str:
    """The least change's words (:func:`tries` lists it first)."""
    first = clears[0]
    asks = _asks(first)
    many = bool(asks) and SIDE_DOOR not in asks and asks != {FRONT}
    turned = first != TURNED and first.endswith("_turned")
    return f"{_change(first)} {'fix' if many else 'fixes'} it" + (", the plan turned end for end" if turned else "")


def _named(name: str, drawn: str) -> str:
    """A building of :data:`NEEDS` in words, where ``drawn`` is the plan's own."""
    asks = _asks(name)
    more = " and ".join(MORE[o] for o in OPTIONS if o in asks)
    which = "the side-door building" if SIDE_DOOR in asks and drawn == STANDARD else "the building"
    return which + (f" with {more}" if more else "")


#: Reads the bare foundation of a plan: its frame and assign row in, ft by wall
#: out, or None where no ground is held.
Ground = Callable[[Frame, Mapping[str, Any]], "dict[str, float] | None"]
#: How far a drawn building's sides may be from the foundation model's own, ft.
FOOTPRINT_FT = 0.5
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
        drawn = math.dist(fr.fl, fr.fr), math.dist(fr.fl, fr.bl)
        if any(abs(a - b) > FOOTPRINT_FT for a, b in zip(drawn, s.box_ft, strict=True)):
            return None  # the grid is one building's: another size has no reading of its own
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


def swap_at(raw: str | Path | None) -> Swap | None:
    """:func:`flats.ingest.end_door_swap.reader` off the same elevation models."""
    if not raw or not (Path(raw) / "dem").is_dir():
        return None
    from flats.ingest import end_door_swap, quadfit

    return end_door_swap.reader(quadfit.terrain_at(Path(raw)))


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
    # A lane beside the lot (LANE) is one more street the walls face. The doors stay
    # where the plan was drawn with them, by the lot's own streets.
    own = street_lines(edges, kinds, _plain(rules)) or lines
    fr = frame(ring, [ln.seg for ln in own])

    def stood(fr: Frame) -> Stand:
        # A lane narrower than the front street may be the front one too: both owe as fronts.
        at, plain = stand(fr, lines, rules), stand(fr, own, rules)
        front = {*at.front_street, *plain.front_street}
        return replace(at, front_street=tuple(w for w in WALLS if w in front))

    mark = drawing.get(END_DOOR)
    if mark:
        # The side-door building is drawn (FOLLOWUPS 179): its front is the long
        # wall the other three doors stand on.
        out = looks(fr)["front"]
        if out[0] * mark["others_look"][0] + out[1] * mark["others_look"][1] < 0:
            fr = fr.turned()
        return (fr, stood(fr)), ""
    cap = json.loads(row.get("foundation_cap") or "{}") or {}
    if cap.get("door_face") == "away":
        fr = fr.turned()
    at = stand(fr, own, rules)
    # The frame calls the long wall NEARER a street the front. Where the code
    # makes the doors face a street and only the other long wall does, the doors
    # are there: the screen held the plan to it.
    if cap.get("door_face_rule") == DOORS_TO_STREET and "front" not in at.street and "back" in at.street:
        fr = fr.turned()
    return (fr, stood(fr)), ""


#: The ``street_kind`` of a lot line beside a private lane only OpenStreetMap shows
#: (:func:`with_lanes`): the walls that face it owe what a street's do, and nothing else reads it.
LANE = "lane"


def _plain(rules: Rules) -> Rules:
    """``rules`` with such a lane no street."""
    return replace(rules, not_a_street=rules.not_a_street | {LANE})


def with_lanes(lot: Mapping[str, Any], lanes: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    """``lot`` with each of ``lanes`` (:mod:`flats.ingest.side_lanes`) a street line, or
    None where every line of theirs is a street's already. A lane that lies on none of the
    lot's lines raises: the file is older than the lot table."""
    edges = json.loads(lot["edges_json"])
    kinds = json.loads(lot.get("street_kind_json") or "null") or [None] * len(edges)
    changed = False
    for lane in lanes:
        at = side_lanes.matched(edges, lane)
        if not at:
            raise side_lanes.Moved(str(lot.get("TLID")))
        for k in at:
            if edges[k][4] != "F" or kinds[k] == DRIVEWAY:
                edges[k], kinds[k], changed = [*edges[k][:4], "F"], LANE, True
    return {**lot, "edges_json": json.dumps(edges), "street_kind_json": json.dumps(kinds)} if changed else None


def without_drives(lot: Mapping[str, Any], tlid: str, layer: str | None, rules: Rules) -> Mapping[str, Any]:
    """``lot`` with its lines along a private drive of Metro's that is no street at its place
    (:mod:`flats.ingest.drive_off`) called a driveway's: ``lanes``'s own words put to such a
    drive (FOLLOWUPS 649). One nobody read, or with a name, stays a street, and so does every
    one of a lot that would have no street left."""
    lane = rules.lanes.get(str(layer))
    if lane is None or not lane.from_lots or not lot.get("edges_json"):
        return lot
    why = {drive_off.ONE_HOME} if lane.from_lots > 1 else set()
    if lane.ground == side_lanes.TRACT:
        why |= {drive_off.PLAT_LOT, *([drive_off.COMMON] if lane.condo_drive else ())}
    edges = json.loads(lot["edges_json"])
    kinds = json.loads(lot.get("street_kind_json") or "null") or [None] * len(edges)
    if len(kinds) != len(edges) or not (off := drive_off.lines_off(tlid, edges, kinds, why)):
        return lot
    kinds = [DRIVEWAY if k in off else kind for k, kind in enumerate(kinds)]
    if not any(rules.is_street(e[4], kind) for e, kind in zip(edges, kinds, strict=True)):
        return lot
    return {**lot, "street_kind_json": json.dumps(kinds)}


def without_short(lot: Mapping[str, Any], tlid: str) -> Mapping[str, Any]:
    """``lot`` with its short lines that lie on the lot next door no street's
    (:mod:`flats.ingest.short_lines`, FOLLOWUPS 650), all but where no street would be left."""
    if not lot.get("edges_json"):
        return lot
    edges = json.loads(lot["edges_json"])
    kinds = json.loads(lot.get("street_kind_json") or "null") or [None] * len(edges)
    if len(kinds) != len(edges) or not (gone := set(short_lines.off(tlid, edges, kinds))) or all(k in gone for k, e in enumerate(edges) if e[4] == "F"):
        return lot
    return {**lot, "edges_json": json.dumps([[*e[:4], "S"] if k in gone else e for k, e in enumerate(edges)])}


def by_side_door(row: Mapping[str, Any]) -> bool:
    """Whether the plan drawn on an assign ``row`` has home 1's front door on the
    street end. The screen tries that only on a lot with no GREEN without it
    (:mod:`flats.ingest.end_door`), so such a GREEN rests on that building."""
    return bool((json.loads(row.get("drawing") or "{}") or {}).get(END_DOOR))


#: How much of a city's window share state law makes it give up on request: at most
#: this part of it, and never under this share of the wall (``state_waiver.yaml``).
Cut = tuple[float, float]
NOT_DESIGNED = "that version of the building is not designed yet"
YES, ONLY_DOORS = "yes", "if its doors count"


def cut(rule: Rule, by: Cut) -> Rule:
    """``rule`` at the smallest shares state law lets a housing project ask for."""
    most, floor = by
    return replace(rule, owes=tuple(
        replace(o, share=min(o.share, max(o.share * (1 - most), floor))) for o in rule.owes))


def check(
    row: Mapping[str, Any], lot: Mapping[str, Any] | None, rules: Rules, designs: Designs,
    ground: Ground | None = None, swap: Swap | None = None, waiver: Cut | None = None,
) -> Answer:
    """The building drawn on an assign ``row`` -- the standard one, or the
    side-door one where the drawing says so -- against the place's rule. The sizes
    and windows are those ``designs`` holds for the row's own design, and a design
    it does not hold is not judged.
    ``ground`` is :func:`bare_ground`'s; without it the bare foundation is a
    cautious stand-in. ``swap`` is :func:`flats.ingest.end_door_swap.reader`'s; without
    it no plan is shown to be the side-door building where it is not drawn with it.
    ``waiver``: the cut state law makes a city grant."""
    rule = rules.of(row.get("layer_id"), row.get("zone"))
    if rule is None:
        return Answer("unread", f"nobody has read a window rule for {row.get('layer_id')} {row.get('zone')}")
    if rule.unread:
        return Answer("unread", rule.unread, rule)
    seen = json.loads(row.get("observed") or "{}") or {}
    if other := [k for k in rule.not_where if seen.get(k)]:
        return Answer("unread", f"another text governs here ({', '.join(dict.fromkeys(OTHER_TEXT[k] for k in other))})", rule)
    if rule.none:
        return Answer("no_rule", rule.none, rule)
    if "flag_lot" in rule.exempt and (seen.get("pdx_flag_lot") or seen.get("flag_lot")):
        return Answer("no_rule", "a flag lot is let off", rule)
    glass = designs.get(str(row.get("design")))
    if glass is None:
        return Answer("unmeasured", f"no sizes or windows are held for the design {row.get('design')}", rule)
    pose, why = posed(row, lot, rules)
    if pose is None:
        return Answer("unmeasured", why, rule)
    fr, at = pose
    bare, read = _bare(fr, row, ground)
    at = replace(at, bare=bare, grids=street_features.grids(row.get("layer_id"), row.get("zone")) is not None)
    drawn = SIDE_DOOR if by_side_door(row) else STANDARD
    short = misses(rule, glass[drawn], at)
    near = nearly(rule, glass[drawn], at, rules.near)
    if not short:
        return Answer("passes", "", rule, at, guessed=not read, near=near)
    cap = json.loads(row.get("foundation_cap") or "{}") or {}
    to_street = drawn == SIDE_DOOR or cap.get("door_face_rule") == DOORS_TO_STREET

    def fixes(at: Stand, rule: Rule = rule) -> tuple[str, ...]:
        return tuple(tries(
            rule, glass, at, drawn=drawn, door_to_street=to_street, approved=rules.approved))

    clears = fixes(at)
    # A plan the side-door building saves only at the state's share needs that door
    # shown to stand too, before the law is named.
    less = cut(rule, waiver) if waiver is not None else None
    asked = clears + (fixes(at, less) if less is not None else ())
    got = Answer("misses", "", rule, at, tuple(short), clears, near=near, guessed=not read, drawn=drawn,
                 undesigned=rules.undesigned, remarks=rules.remarks)
    if drawn == STANDARD and not got.cleared_by(rules.approved) and any(
        SIDE_DOOR in _asks(c) and not c.endswith("_turned") for c in asked
    ):
        got = replace(got, swap=_swapped(fr, at, row, lot, rules, swap, to_street))
    # What the lot can have is named first.
    clears = got.first(clears, rules.approved)
    unless, more = False, ()
    if rule.base in (UNSAID, DRAWN):
        left_out = replace(at, bare={})
        unless = not misses(rule, glass[drawn], left_out)
        more = got.first(fixes(left_out), rules.approved)
    fix_near = bool(clears) and bool(nearly(
        rule, glass[STANDARD if clears[0] == TURNED else clears[0].removesuffix("_turned")],
        at.turned() if clears[0].endswith(TURNED) else at, rules.near,
    ))
    waived = waived_on = ""
    if waiver is not None and less is not None:
        floor = waiver[1]
        for name in [drawn, *(n for n in NEEDS if NEEDS[n] <= rules.approved and got.designed(n) and got.measured(n))]:
            if NEEDS[name] & set(FAR_ENDS) and not far_end_owes(less, glass[name], at):
                continue
            wall = glass[name].area
            window = all(
                sum(at.of(glass[name]).has(w, window=o.window, door="none") for w in m.walls)
                >= floor * sum(wall[w] + glass[name].wide_ft[w] * at.bare.get(w, 0.0) for w in m.walls)
                for o, m in owed(less, glass[name], at) if o.share >= floor)
            if waived != YES and (window or not waived) and not misses(less, glass[name], at):
                waived, waived_on = YES if window else ONLY_DOORS, _named(name, drawn)
    return replace(
        got, clears=clears, waits=bool(clears) and got._can(clears[0], rules.approved) == 1, unless_bare=unless,
        clears_unless_bare=more, fix_near=fix_near, waived=waived, waived_on=waived_on)


def _swapped(
    fr: Frame, at: Stand, row: Mapping[str, Any], lot: Mapping[str, Any] | None, rules: Rules, swap: Swap | None,
    to_street: bool,
) -> str:
    """Why the side-door building is not shown to stand where this standard one is
    drawn; "" where it is."""
    if to_street and "front" not in at.street:
        return "the other three front doors would face no street"
    if to_street and "stair_end" not in at.street:
        return "home 1's front door would face no street"
    if swap is None or lot is None:
        return UNREAD
    edges = json.loads(lot["edges_json"])
    kinds = json.loads(lot.get("street_kind_json") or "null") or [None] * len(edges)
    # A lane is no street to the steps: they keep to the side yard they were screened with.
    return swap(fr, row, edges, [ln.seg for ln in street_lines(edges, kinds, _plain(rules))])


BARE = {
    UNSAID: "bare foundation is not counted as wall, and the code does not say",
    DRAWN: "bare foundation is not counted as wall: the code's figure counts it, its words do not say",
}


def _walls(near: Iterable[Miss]) -> str:
    return "; ".join(f"{m.where()}, {m.has:.1f} sq ft of the {m.owes:.1f} asked" for m in near)


def _sides(a: Answer) -> tuple[list[Miss], list[Miss]]:
    """The walls near the line that fall short of it, and those that make it."""
    return [m for m in a.near if m.short > TIE_SQFT], [m for m in a.near if m.short <= TIE_SQFT]


def _estimate(a: Answer) -> str:
    """Which walls rest on the glass estimate, each said for what it is."""
    under, over = _sides(a)
    said = []
    if under:
        said.append(f"So small a miss rests on the factory's glass estimate: {_walls(under)}")
    if over:
        said.append(f"Enough window, but only narrowly, by the factory's glass estimate: {_walls(over)}")
    return ". ".join(said)


def estimated(a: Answer) -> str:
    """The words of the flag on a lot whose answer rests on the glass estimate:
    the wall that is short by a hair, or the one that has enough by a hair and,
    where the plan misses all the same, the wall that is truly short."""
    under, over = _sides(a)
    if a.state == "passes":
        words = f"enough window by a small margin. This rests on the factory's glass estimate: {_walls(a.near)}"
    elif under:
        words = f"too little window by a small margin on a wall. This rests on the factory's glass estimate: {_walls(under)}"
        if over:
            words += f". Enough window, but only narrowly, on: {_walls(over)}"
    else:
        words = (
            f"one wall has enough window, but only by a small margin on the factory's glass estimate: {_walls(over)}. "
            f"The miss on this lot is another wall's: {'; '.join(m.text() for m in a.short)}"
        )
    return words + (f" ({a.rule.cite})" if a.rule and a.rule.cite else "") + (f". {_lanes(a)}" if a.lanes else "")


def said(a: Answer, approved: Iterable[str] = ()) -> str:
    """The flag's own words, for a plan that misses or could not be judged. One that a
    change already ``approved`` clears where it stands has its windows, and says that first."""
    if a.state != "misses":
        return f"the building's windows were not checked: {a.why}"
    bare = BARE.get(a.rule.base if a.rule else "", BARE[UNSAID])
    fixed = a.cleared_by(approved)
    short = "; ".join(m.text() for m in a.short)
    if fixed:
        words = f"enough window for the code with a building change that is already approved: {_change(a.clears[0])}"
        if a.fix_near:
            words += ", by a margin that rests on the factory's glass estimate"
        words += f". The standard drawing alone is short on {short}"
        if a.drawn == SIDE_DOOR:
            words = words.replace("The standard drawing alone", "Without it this plan")
        words += "".join(f". {says}" for options, says in a.remarks if options <= _asks(a.clears[0]))
    else:
        words = f"too little window for the code on {short}"
    if a.guessed:
        words += " (the ground along the wall was not read, so its bare foundation is a cautious stand-in)"
    if a.unless_bare:
        words += f". It has enough if {bare}"
    if a.clears and not fixed:
        words += f". {_fix(a.clears).capitalize()}"
        if a.fix_near:
            words += ", by a margin that rests on the factory's glass estimate"
        built = a.designed(a.clears[0])
        if not built:
            words += f", but {NOT_DESIGNED}"
        if not a.measured(a.clears[0]):
            why = a.swap if a.drawn == STANDARD and SIDE_DOOR in _asks(a.clears[0]) and a.swap else ""
            words += f", {'but that' if built else 'and it'} was not shown to work here: {why or 'the ground at its doors was not read'}"
    less = a.clears_unless_bare[:1] if not a.unless_bare else ()
    if less and not fixed and (not a.clears or len(_asks(less[0])) < len(_asks(a.clears[0]))):
        words += f". {_fix(a.clears_unless_bare).capitalize()} if {bare}"
        words += "" if a.designed(less[0]) else f", but {NOT_DESIGNED}"
    elif not a.clears and not a.unless_bare:
        words += (
            ". Nothing tried fixes it: not the side-door building, and not more glass in the front, "
            "home 1's end or the far end wall"
        )
    if a.at and len(a.at.street) > 1 and not (a.clears and not _asks(a.clears[0]) & set(FAR_ENDS)):
        words += ". The building fronting the lot's other street was not tried"
    if a.near:
        words += f". {_estimate(a)}"
    if a.rule and a.rule.cite:
        words += f" ({a.rule.cite})"
    if a.lanes:
        words += f". {_lanes(a)}"
    return words


def _lanes(a: Answer) -> str:
    """The private lanes counted as streets, in words."""
    named = " and ".join(dict.fromkeys(
        (x.get("name") or "a private lane")
        + (f" that serves {x['lots']} lots" if x["lots"] > 1 else "") for x in a.lanes))
    return (
        f"{named[0].upper()}{named[1:]} runs along the side of the lot, on OpenStreetMap and not in Metro's street "
        f"file, and the code here counts it as a street ({a.lane_cite})"
    )


# --- at the assign step ----------------------------------------------------------


#: A lot's other reading, where nobody has settled which is right (:func:`street_table`).
AGAIN = "again"
#: A lot's lines a private lane runs beside (:mod:`flats.ingest.side_lanes`).
LANES = "lanes"
#: The kinds of missed line that are known to be street line. Beside any other the
#: lot table's own lines are asked of as well.
SURE = frozenset({missed_streets.STREET, missed_streets.JOG, missed_streets.FOOTPATH})


def street_table(quadfit_dir: Path, tlids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The street lines of ``tlids`` the screen read: quadfit's lot table with the
    lines it misses laid over it (:mod:`flats.ingest.strip_lines`, FOLLOWUPS 582), and
    under :data:`AGAIN` the lot's other lines where the two are not settled: the
    table's own, or the ones with the street behind another owner's strip."""
    import pandas as pd
    import pyarrow.parquet as pq

    from flats.ingest import strip_lines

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
    if not got:
        return got
    plain = pd.DataFrame(list(got.values()), dtype=object)
    laid, opened = strip_lines.both(plain)
    laid = laid.astype(object)
    laid = strip_lines.fold(laid.where(laid.notna(), None).to_dict("records"), opened)
    for key, new in zip(got, laid, strict=True):
        if new.get(strip_lines.OPEN):
            got[key] = read_lines(new, tuple(plain.columns)) or got[key]
    held = side_lanes.load()
    for key in got:
        if key in held:
            got[key][LANES] = held[key]
    return got


def read_lines(
    row: Mapping[str, Any], columns: Sequence[str] = ("TLID", "edges_json", "street_kind_json"),
) -> dict[str, Any] | None:
    """A lot's street lines (:func:`street_table`) off its ``row`` with the lines quadfit
    misses laid over it: None where both its readings are the same ones."""
    from flats.ingest import strip_lines

    other = row.get(strip_lines.OPEN)
    if other and all(row.get(c) == other.get(c) for c in ("edges_json", "street_kind_json")):
        return None
    got = {c: row.get(c) for c in columns}
    if other and row.get(missed_streets.KIND) not in SURE:
        got[AGAIN] = {c: other.get(c) for c in columns}
    return got


def side_door_greens(frame_: Any) -> list[str]:
    """The lots GREEN on a plan with home 1's door on the street end."""
    if not len(frame_):
        return []
    green = frame_[frame_["colour"] == "green"]
    return sorted(str(t).rstrip() for t, d in zip(green["TLID"], green["drawing"], strict=True)
                  if isinstance(d, str) and by_side_door({"drawing": d}))


def noted(frame_: Any, notes: Mapping[Any, tuple[str, str]], code: str = FLAG) -> Any:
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
        flag = flag_plan.make(code, by, parts, source=words)
        flag_plan.validate([flag])
        flags = json.loads(frame_.at[i, "flags"] or "[]") + json.loads(flag_plan.dumps(cites.cited([flag])))
        frame_.at[i, "flags"] = json.dumps(flags, separators=(",", ":"))
    return frame_


def _kept(row: Mapping[str, Any], a: Answer, rules: Rules) -> bool:
    """Whether a GREEN that misses, or was not judged, keeps its colour with a note."""
    if by_side_door(row):
        return rules.side_door_only == NOTE or a.cleared_by(rules.approved)
    return rules.colour == NOTE or a.state != "misses" or a.cleared_by(rules.approved)


def _worst(row: Mapping[str, Any], got: Sequence[Answer], rules: Rules) -> Answer:
    """Of a lot's readings the one it fails worst, by :func:`_fails` and then the walls short."""
    return max(got, key=lambda a: (_fails(row, a, rules), len(a.short)))


def readings(
    lot: Mapping[str, Any], lanes: Sequence[Mapping[str, Any]],
) -> list[tuple[Mapping[str, Any], tuple[Mapping[str, Any], ...]]]:
    """Every way to read a lot's street lines, and the lanes counted in each: as the
    screen read them, the other way where that is not settled (:data:`AGAIN`), and either
    with each of ``lanes`` a street, and all of them."""
    out: list[tuple[Mapping[str, Any], tuple[Mapping[str, Any], ...]]] = []
    plain = [lot, *([lot[AGAIN]] if lot.get(AGAIN) else ())]
    out += [(x, ()) for x in plain]
    for some in [*((x,) for x in lanes), *([tuple(lanes)] if len(lanes) > 1 else ())]:
        for x in plain:
            if x.get("edges_json") and (more := with_lanes(x, some)) is not None:
                out.append((more, some))
    return out


def streets_beside(tlid: str, layer: str | None, rules: Rules) -> list[dict[str, Any]]:
    """The private lanes beside a lot that its place counts as streets."""
    lane = rules.lanes.get(str(layer))
    if lane is None:
        return []
    return [x for x in rules.ways(tlid, side_lanes.load().get(tlid.rstrip(), ())) if lane.counts(x)]


#: What :func:`_fails` says of an answer that turns the lot YELLOW.
HELD = 3


def _fails(row: Mapping[str, Any], a: Answer, rules: Rules) -> int:
    """How much worse one answer of a lot is than another: held, a miss, not judged."""
    if a.state not in ("misses", "unmeasured", "unread"):
        return 0
    return HELD if not _kept(row, a, rules) else 2 if a.state == "misses" else 1


def judged(
    row: Mapping[str, Any], lot: Mapping[str, Any] | None, rules: Rules, designs: Designs,
    ground: Ground | None = None, swap: Swap | None = None, waiver: Cut | None = None,
    lanes: Sequence[Mapping[str, Any]] | None = None,
) -> Answer:
    """:func:`check`, the worst of every reading of the lot's lines (:func:`readings`):
    the plan has to pass on each. ``lanes`` are the private lanes to count as streets;
    None is every one the lot's place counts, and none where its lines have moved since."""
    if lot is None:
        return check(row, lot, rules, designs, ground, swap, waiver)
    def told(x: Mapping[str, Any]) -> Mapping[str, Any]:
        return without_drives(without_short(x, str(row["TLID"])), str(row["TLID"]), row["layer_id"], rules)

    lot = {**told(lot), **({AGAIN: told(lot[AGAIN])} if lot.get(AGAIN) else {})}
    if lanes is None:
        try:
            return judged(row, lot, rules, designs, ground, swap, waiver, streets_beside(str(row["TLID"]), row["layer_id"], rules))
        except side_lanes.Moved:
            lanes = ()
    cite = rules.lanes[str(row["layer_id"])].cite if lanes else ""
    return _worst(row, [
        replace(check(row, x, rules, designs, ground, swap, waiver), lanes=some, lane_cite=cite if some else "")
        for x, some in readings(lot, lanes)], rules)


def holds(row: Mapping[str, Any], a: Answer, rules: Rules) -> bool:
    """Whether :func:`run` would hold a GREEN ``row`` YELLOW on the answer ``a``."""
    return _fails(row, a, rules) == HELD


def run(
    frame_: Any, streets: Mapping[str, Mapping[str, Any]], rules: Rules, designs: Designs,
    ground: Ground | None = None, swap: Swap | None = None, waiver: Cut | None = None,
    waived: Callable[[Mapping[str, Any], bool, str], str] | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Every GREEN row of the assign ``frame_`` checked: a miss is noted, or held
    YELLOW where the rules say so and no approved building option clears it. A plan
    that could not be judged is noted. One with home 1's door on the street end follows
    ``side_door_only`` instead, and is held for either. ``waived`` words what state law
    lets a row's city be asked for (:func:`flats.ingest.state_waiver.window_words`),
    said where that share would cure a hold (and whether only if doors count). And the count, by place, of what would fix
    the misses, and of the lots not judged."""
    from flats.ingest.holds import held

    counts: dict[str, dict[str, int]] = {}
    notes: dict[Any, tuple[str, str]] = {}
    hold: dict[str, dict[str, str]] = {}
    fixes: dict[str, int] = {}
    near: dict[Any, tuple[str, str]] = {}
    near_counts: dict[str, dict[str, int]] = {}
    unjudged: dict[str, list[str]] = {}
    held_by: dict[str, int] = {}
    swaps: dict[str, int] = {}
    asked: list[str] = []
    beside: dict[str, dict[str, int]] = {}
    one_house: dict[str, list[str]] = {}
    moved: list[str] = []
    for i in frame_.index[frame_["colour"] == "green"] if len(frame_) else ():
        row = frame_.loc[i].to_dict()
        row = {k: v if isinstance(v, str) or (isinstance(v, int | float) and math.isfinite(v)) else None
               for k, v in row.items()}
        tlid = str(row["TLID"]).rstrip()
        lot = streets.get(tlid)

        def ask(lanes: Sequence[Mapping[str, Any]], row: Mapping[str, Any] = row, lot: Mapping[str, Any] | None = lot) -> Answer:
            return judged(row, lot, rules, designs, ground, swap, waiver, lanes)

        a = ask(())
        here = a.rule.id if a.rule else f"{row['layer_id']} {row['zone']}"
        lane = rules.lanes.get(str(row["layer_id"]))
        known = rules.ways(tlid, (lot or {}).get(LANES) or ())
        if known and lane is not None and a.state in ("passes", "misses", "unmeasured"):
            plain, streets_too = a, [x for x in known if lane.counts(x)]
            try:
                a = ask(streets_too)
                # A drive to one house is no street here, and Steph may say it is: what that would hold.
                every = [x for x in known if lane.counts(x, 1)]
                if len(every) > len(streets_too) and _fails(row, a, rules) < HELD <= _fails(row, ask(every), rules):
                    one_house.setdefault(here, []).append(tlid)
            except side_lanes.Moved:
                moved.append(tlid)
            if streets_too:
                count = beside.setdefault(here, {"lots": 0, "held": 0})
                count["lots"] += 1
                count["held"] += _fails(row, plain, rules) < HELD <= _fails(row, a, rules)
        place = counts.setdefault(here, {})
        place[a.state] = place.get(a.state, 0) + 1
        if a.near and a.rule:
            near[i] = (WINDOWS_ESTIMATE, estimated(a))
            count = near_counts.setdefault(a.rule.id, {})
            count[a.state] = count.get(a.state, 0) + 1
        if a.state in ("unmeasured", "unread"):
            unjudged.setdefault(f"{here}: {a.why}", []).append(tlid)
        if a.state in ("misses", "unmeasured", "unread"):
            fixes[a.by] = fixes.get(a.by, 0) + 1
            keep = _kept(row, a, rules)
            if keep and rules.colour == HOLD and a.drawn == STANDARD and not replace(a, swap=UNREAD).cleared_by(rules.approved):
                swaps["shown"] = swaps.get("shown", 0) + 1
            if not keep:
                words = said(a)
                if a.waived and waived is not None and (law := waived(row, a.waived == ONLY_DOORS, a.waived_on)):
                    words += f". {law}"
                    asked.append(tlid)
                held_by[here] = held_by.get(here, 0) + 1
                if a.swap and a.clears and a.drawn == STANDARD and replace(a, swap="").cleared_by(rules.approved):
                    swaps["held"] = swaps.get("held", 0) + 1
                hold.setdefault(a.by, {})[tlid] = words
            else:
                notes[i] = (a.by, said(a, rules.approved))
    lots = {str(frame_.at[i, "TLID"]).rstrip() for i in notes}.union(*hold.values())
    frame_ = noted(noted(frame_, notes), near, NEAR_FLAG)
    for by, words in sorted(hold.items()):
        frame_, _ = held(frame_, words, HELD_FLAG, by)
    return frame_, {
        "colour": rules.colour, "side_door_only": rules.side_door_only,
        "by_place": dict(sorted(counts.items())), "fixes": dict(sorted(fixes.items())),
        "held": sorted(set().union(*hold.values())), "lots": sorted(lots), "near": dict(sorted(near_counts.items())),
        # Of those held, by place; the lots kept or held on the side-door building where
        # it is not drawn; the held ones a state request could cure; and the lots
        # nobody could judge, by place and why.
        "held_by_place": dict(sorted(held_by.items())), "side_door_swap": dict(sorted(swaps.items())),
        # GREENs beside a private lane that is a street there, and those held for it alone;
        # the ones a drive to one house would hold if it were a street; and the ones whose
        # lot lines have moved since the lanes were read.
        "lanes": dict(sorted(beside.items())), "one_house_lanes": {k: sorted(v) for k, v in sorted(one_house.items())},
        "lanes_moved": sorted(moved),
        "state_could_waive": sorted(asked), "not_judged": {k: sorted(v) for k, v in sorted(unjudged.items())},
    }


__all__ = [
    "Answer", "Glass", "Rules", "Stand", "bare_ground", "buildings", "check", "ground_at", "holds", "judged", "load_glass", "load_rules", "misses",
    "read_lines", "run", "said", "stand", "street_table", "swap_at", "tries",
]
