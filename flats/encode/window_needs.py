"""How much window each place asks of a building of a given size, wall by wall
(FOLLOWUPS 560).

Steph, 2026-12-27: "I do want to work out the window requirements as buildings grow
and shrink so that they are compatible with zoning requirements." It is a table for
whoever designs the building. **No lot is judged by it and no colour comes from it**;
the lot check is :mod:`flats.ingest.window_check`, and the shares both read are the
same file.

* ``flats/config/window_sizes.yaml`` and the factory's own table beside it: every
  size, its wall heights and its windows. Not checked for strength by anyone. Which floor
  a window is on is told for most walls; where it is not, what a floor has is not told.
* ``flats/config/window_rules.yaml``: the shares the lot check asks (``lot check``).
* ``flats/config/window_rules_more.yaml``: the other window rules we have read
  (``read only``), each off ``design_catalog.yaml``, and those it does not work out.

A wall is asked about three ways: facing the front street, facing a side street, and
facing none. Where a code does not say how a window is measured its glass is counted,
the smaller, and where it does not say whether bare foundation is wall it is counted. A share of a
band of the wall (``2 to 10 ft up``) is measured from the finished ground, which stands
below the slab by the foundation showing, and a window counts for the part of it inside.

**The one set** (:func:`one_set`) is the least window, by glass alone, that answers
every place of the lot check at once whichever wall faces a street; :func:`left` is
what every place we have read would still find short of it.

Run it::

    uv run python -m flats.encode.window_needs --out DIR   # the four tables
"""

from __future__ import annotations

import argparse
import csv
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from flats.encode import design_catalog
from flats.ingest import window_check as wc

ROOT = Path(__file__).resolve().parents[2]
SIZES = ROOT / "flats" / "config" / "window_sizes.yaml"
MORE = ROOT / "flats" / "config" / "window_rules_more.yaml"
STORED = "flats/provenance/docs/"

FRONT_STREET, SIDE_STREET, NO_STREET = "front street", "side street", "no street"
FACINGS = (FRONT_STREET, SIDE_STREET, NO_STREET)
ENDS = ("stair_end", "plumbing_end")
LONG = ("front", "back")
WALL, GROUND, UPPER, BAND, LENGTH = "wall", "ground", "upper", "band", "length"
#: A band that stops at the ground floor's ceiling or a height, whichever is less.
CEILING = "ceiling"
FINISHED, FRAMING = "finished", "framing"
STANDARD, SIDE_DOOR = wc.STANDARD, wc.SIDE_DOOR
CHECKED, READ_ONLY = "lot check", "read only"
#: Set aside by Steph's word: printed apart from the rest.
APART = "gresham"
#: What a share says of bare foundation, past window_check's own three.
NOT_WALL = "not_wall"
NOT_LOOKED = "not_looked"
#: How wide each window's opening is, ft.
WIDE_FT = {"w36x60": 3.0, "w60x60": 5.0}
#: The factory's names for a wall, and how many of the four homes a row stands for.
FACTORY_WALLS = {
    "front home 1": ("front", 1), "front homes 2-4 each": ("front", 3), "back home 1": ("back", 1),
    "back homes 2-4 each": ("back", 3), "end wall home 1 (stair end)": ("stair_end", 1),
    "end wall last home (far end)": ("plumbing_end", 1),
}
FACTORY_DESIGNS = {"standard": STANDARD, "side-door": SIDE_DOOR}
GROUPS = (*wc.GROUPS, "front", "back", "ends", "each", "end_street")
DOORS = (*wc.DOOR, "none", "any_glazed")


# --- the sizes -------------------------------------------------------------------

#: wall -> ((window or door, how many, on the ground floor or None: not told), ...)
Pieces = Mapping[str, tuple[tuple[str, int, "bool | None"], ...]]


@dataclass(frozen=True)
class Size:
    #: Finished, outside to outside.
    width_ft: float
    depth_ft: float
    #: finished or framing -> ft along each wall.
    wide: Mapping[str, Mapping[str, float]]
    wall_ft: float
    floor_ft: float
    ceiling_ft: float = 0.0
    #: Sill and head above the slab, ft: True the ground floor's windows, False the
    #: upstairs ones, "door" a door.
    heights: Mapping[Any, tuple[float, float]] = field(default_factory=dict)
    #: building -> its walls' windows and doors.
    built: Mapping[str, Pieces] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return f"{self.width_ft:g}x{self.depth_ft:g}"

    def area(self, wall: str, of: str, showing_in: float = 0.0, face: str = FINISHED) -> float:
        """Sq ft of ``wall``. Bare foundation is under the whole wall and is no part of a
        floor."""
        high = {GROUND: self.floor_ft, UPPER: self.wall_ft - self.floor_ft, WALL: self.wall_ft + showing_in / 12.0}[of]
        return self.wide[face][wall] * high

    def band(self, ask: Ask, showing_in: float) -> tuple[float, float]:
        """The bottom and top of ``ask``'s band, ft above the finished ground."""
        up = showing_in / 12.0
        top = self.wall_ft + up
        if ask.high == CEILING:
            top = min(self.ceiling_ft + up, ask.high_ft)
        elif ask.high_ft:
            top = min(top, ask.high_ft)
        return ask.low_ft, top

    def inside(self, name: str, low: Any, ask: Ask, showing_in: float) -> float:
        """The part of a window or door that stands in ``ask``'s band, by its height."""
        sill, head = (h + showing_in / 12.0 for h in self.heights[low if name in WIDE_FT else "door"])
        bottom, top = self.band(ask, showing_in)
        return max(0.0, min(head, top) - max(sill, bottom)) / (head - sill)


@dataclass(frozen=True)
class Sizes:
    homes: int
    showing_in: tuple[float, ...]
    headline: tuple[float, ...]
    sizes: tuple[Size, ...]
    windows: Mapping[str, Mapping[str, float]]
    doors: Mapping[str, Mapping[str, Any]]


def disagreements(
    rows: Sequence[Mapping[str, str]], doc: Mapping[str, Any], windows: Mapping[str, Mapping[str, float]],
    doors: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    """The rows of the factory's table that disagree with their own sums, or with the
    lengths, heights and glass of ``window_sizes.yaml`` and ``building_glass.yaml``."""
    skin, gaps = 2 * float(doc["skin_in"]), (int(doc["homes"]) - 1) * float(doc["party_gap_in"])
    out = []
    for i, r in enumerate(rows, start=2):
        x = {k: float(v) for k, v in r.items() if k not in ("design", "wall")}
        depth, small, big = x["finished_depth_ft"], x["windows_36x60"], x["windows_60x60"]
        end = "end wall" in r["wall"]
        length = x["framing_depth_in" if end else "framing_width_a_home_in"] / 12
        high = doc["wall_height_ft"].get(depth)
        tests = {
            "the finished width": (x["finished_width_ft"], (doc["homes"] * x["framing_width_a_home_in"] + gaps + skin) / 12, 0.006),
            "the finished depth": (depth, (x["framing_depth_in"] + skin) / 12, 0.006),
            "the wall's length": (x["wall_framing_length_ft"], length, 0.006),
            "the wall's height": (x["wall_height_above_slab_ft"], -1.0 if high is None else high, 0.051),
            "the wall's area": (x["wall_area_sqft_no_foundation"], x["wall_framing_length_ft"] * x["wall_height_above_slab_ft"], 0.3),
            "the glass": (x["glass_sqft_est"], small * windows["w36x60"]["glass"] + big * windows["w60x60"]["glass"], 0.06),
            "the whole windows": (x["whole_window_nominal_sqft"], small * windows["w36x60"]["opening"] + big * windows["w60x60"]["opening"], 0.06),
            "the doors": (x["doors_whole_sqft_est"], x["doors"] * doors["front"]["slab"], 0.06),
        }
        out += [f"line {i}, {r['wall']}: {what} is {a:g}, not {b:g}" for what, (a, b, by) in tests.items() if abs(a - b) > by]
        if r["wall"] not in FACTORY_WALLS or r["design"] not in FACTORY_DESIGNS:
            out.append(f"line {i}: {r['design']} {r['wall']} is no wall this table knows")
    return out


def _told(doc: Mapping[str, Any], row: Mapping[str, str], size: str, has: Mapping[str, int]) -> Mapping[str, int] | None:
    """How many of a wall's windows stand on the ground floor, a home; None: not told."""
    if not any(has.values()):
        return {}
    for f in doc["floors"]:
        if (
            f["design"] == row["design"] and row["wall"].startswith(f["wall"]) and size in f.get("sizes", (size,))
            and float(row["finished_depth_ft"]) in f.get("depths", (float(row["finished_depth_ft"]),))
            and f.get("windows", has) in (has, {k: v for k, v in has.items() if v})
        ):
            ground = {**f["ground"], **f.get("but", {}).get(size, {})}
            if any(n > has[k] for k, n in ground.items()):
                raise ValueError(f"{size}: {row['design']} {row['wall']} has fewer windows than are told of its ground floor")
            return ground
    return None


def load_sizes(path: Path = SIZES, glass: Path = wc.GLASS) -> Sizes:
    doc, held = yaml.safe_load(path.read_text(encoding="utf-8")), yaml.safe_load(glass.read_text(encoding="utf-8"))
    windows, doors = held["windows"], held["doors"]
    with (path.parent / doc["walls"]).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if bad := disagreements(rows, doc, windows, doors):
        raise ValueError(f"{doc['walls']}: {len(bad)} rows disagree: " + "; ".join(bad))
    by: dict[tuple[float, float], list[dict[str, str]]] = {}
    for r in rows:
        by.setdefault((float(r["finished_width_ft"]), float(r["finished_depth_ft"])), []).append(r)
    corner = doc["corner_version"]
    got = []
    for (width, depth), mine in sorted(by.items()):
        built: dict[str, dict[str, tuple[tuple[str, int, bool | None], ...]]] = {n: dict.fromkeys(wc.WALLS, ()) for n in FACTORY_DESIGNS.values()}
        for r in mine:
            wall, homes = FACTORY_WALLS[r["wall"]]
            door = "back" if wall == "back" else "front"
            has = {"w60x60": int(r["windows_60x60"]), "w36x60": int(r["windows_36x60"])}
            told = _told(doc, r, f"{width:g}x{depth:g}", has)
            pieces: list[tuple[str, int, bool | None]] = [(door, int(r["doors"]), True)]
            for n, k in has.items():
                low = None if told is None else told.get(n, 0)
                pieces += [(n, k, None)] if low is None else [(n, low, True), (n, k - low, False)]
            built[FACTORY_DESIGNS[r["design"]]][wall] += tuple((n, homes * k, low) for n, k, low in pieces if k)
        if len(mine) != len(FACTORY_WALLS) * len(FACTORY_DESIGNS):
            raise ValueError(f"{doc['walls']}: {width:g}x{depth:g} has {len(mine)} rows")
        if f"{width:g}x{depth:g}" == doc["by_floor"]["size"]:
            floors = wc.load_glass(glass)[doc["by_floor"]["design"]]
            for name in built:
                told = floors[doc["by_floor"][name]].pieces
                for wall in wc.WALLS:
                    if _tally(told[wall]) != _tally(built[name][wall]):
                        raise ValueError(f"{doc['walls']}: {wall} of the {name} building is not building_glass.yaml's {doc['by_floor'][name]}")
                built[name] = dict(told)
        built[corner["name"]] = {**built[SIDE_DOOR], "plumbing_end": tuple(
            (n, k, low) for n, all_ in corner["windows"].items()
            for k, low in ((corner["ground"][n], True), (all_ - corner["ground"][n], False)) if k
        )}
        first = mine[0]
        framing = {
            **dict.fromkeys(LONG, int(doc["homes"]) * float(first["framing_width_a_home_in"]) / 12),
            **dict.fromkeys(ENDS, float(first["framing_depth_in"]) / 12),
        }
        heights = {"door": doc["heights_in"]["door"], True: doc["heights_in"]["ground"], False: doc["heights_in"]["upstairs"][depth]}
        got.append(Size(
            width, depth, {FINISHED: {**dict.fromkeys(LONG, width), **dict.fromkeys(ENDS, depth)}, FRAMING: framing},
            float(first["wall_height_above_slab_ft"]), doc["floor_height_in"][depth] / 12, built=built,
            ceiling_ft=doc["ceiling_in"] / 12, heights={k: (low / 12, high / 12) for k, (low, high) in heights.items()},
        ))
    return Sizes(
        int(doc["homes"]), tuple(map(float, doc["showing_in"])), tuple(map(float, doc["headline_showing_in"])), tuple(got), windows, doors,
    )


def _tally(pieces: Iterable[tuple[str, int, Any]]) -> dict[tuple[str, Any], int]:
    """How many of each window and door, floor by floor."""
    out: dict[tuple[str, Any], int] = {}
    for name, n, low in pieces:
        out[name, low] = out.get((name, low), 0) + n
    return out


# --- the rules -------------------------------------------------------------------


@dataclass(frozen=True)
class Ask:
    walls: str
    window: str = wc.UNSAID
    door: str = "none"
    of: str = WALL
    share: float = 0.0
    #: In place of a share: a flat figure, or a window for each so many ft.
    sqft: float = 0.0
    every_ft: float = 0.0
    together: bool = False
    #: Of a band: from and to, ft above the finished ground (0: the wall's top), and
    #: whether it stops at the ground floor's ceiling where that is lower.
    low_ft: float = 0.0
    high_ft: float = 0.0
    high: str = ""
    cite: str = ""

    def reaches(self, wall: str, facing: str) -> bool:
        street = facing != NO_STREET
        return {
            "street": street, "not_street": not street,
            "front_street": facing == FRONT_STREET, "side_street": facing == SIDE_STREET,
            "door_street": street and wall == "front", "other_street": street and wall != "front",
            "front": wall == "front", "back": wall == "back", "ends": wall in ENDS, "each": True,
            "end_street": street and wall in ENDS,
        }[self.walls]


@dataclass(frozen=True)
class Place:
    id: str
    layer: str
    zones: tuple[str, ...]
    source: str
    asks: tuple[Ask, ...] = ()
    base: str = ""
    #: Why it asks for no share; or why its text is not worked out.
    none: str = ""
    unread: str = ""
    cite: str = ""
    note: str = ""


def _checked() -> list[Place]:
    notes = {r["id"]: r.get("note", "") for r in yaml.safe_load(wc.RULES.read_text(encoding="utf-8"))["rules"]}
    return [
        Place(
            r.id, r.layer, r.zones, CHECKED,
            tuple(Ask(o.walls, o.window, o.door, GROUND if o.ground else WALL, o.share, together=o.together, cite=r.cite)
                  for o in r.owes),
            r.base, r.none, r.unread, r.cite, notes[r.id] or "",
        )
        for r in wc.load_rules().rules
    ]


def load_more(path: Path = MORE) -> Mapping[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _more(doc: Mapping[str, Any], catalog: Mapping[str, Mapping[str, Any]]) -> list[Place]:
    out = []
    for row in doc["shares"]:
        asks: list[Ask] = []
        seen = []
        for o in row["owes"]:
            source = catalog[o["from"]]
            seen.append(source)
            ask = Ask(
                o["walls"], o.get("window", wc.UNSAID), o.get("door", "none"), o.get("of", WALL), float(o.get("share", 0)),
                float(o.get("at_least_sqft", 0)), float(o.get("every_ft", 0)), bool(o.get("together")),
                float(o.get("from_ft", 0)), float(o.get("to_ft", 0)), CEILING if o.get("or_ceiling") else "",
                STORED + source["quote"] + (f"; {STORED}{o['figure_cite']}" if "figure_cite" in o else ""),
            )
            if (
                ask.walls not in GROUPS or ask.window not in wc.WINDOW or ask.door not in DOORS
                or ask.of not in (WALL, GROUND, UPPER, BAND, LENGTH) or sum(map(bool, (ask.share, ask.sqft, ask.every_ft))) != 1
                or not 0 <= ask.share < 1
            ):
                raise ValueError(f"{row['id']}: {o} is no rule this table can read")
            twin = next((i for i, a in enumerate(asks) if replace(a, cite="") == replace(ask, cite="")), None)
            if twin is None:
                asks.append(ask)
            else:  # the same words in two chapters
                asks[twin] = replace(asks[twin], cite=f"{asks[twin].cite}; {ask.cite}")
        base = row.get("base", NOT_LOOKED)
        if base not in (NOT_LOOKED, NOT_WALL) or (base == NOT_WALL) != bool(row.get("base_cite")):
            raise ValueError(f"{row['id']}: {NOT_WALL} says where the code does")
        out.append(Place(
            row["id"], seen[0]["jurisdiction"], tuple(dict.fromkeys(z for s in seen for z in s.get("zones") or ("*",))),
            READ_ONLY, tuple(asks), base, cite=asks[0].cite, note=row.get("note", ""),
        ))
    return out


def load_places() -> tuple[Place, ...]:
    """Every place whose window rule we have read: the lot check's, then the rest."""
    catalog = {r["id"]: r for r in design_catalog.load()["rules"]}
    return (*_checked(), *_more(load_more(), catalog))


# --- what counts, and what is owed ---------------------------------------------------


def counts(
    pieces: Sequence[tuple[str, int, bool | None]], ask: Ask, sizes: Sizes, size: Size | None = None, showing_in: float = 0.0,
) -> float | None:
    """What a wall of ``pieces`` has the way ``ask`` counts it: sq ft; for a share of the
    wall's length, ft of windows; for a count of windows the emptier floor's. A band is
    read on ``size``, ``showing_in`` above the ground. None: it turns on a floor nobody
    has told."""
    if any(low is None for _, _, low in pieces) and (ask.of != WALL or ask.every_ft):
        return None
    got, number = 0.0, {True: 0, False: 0}
    for name, homes, low in pieces:
        if name in sizes.windows and low is not None:
            number[low] += homes
        part = 1.0
        if ask.of in (BAND, LENGTH):
            part = size.inside(name, low, ask, showing_in)
        elif ask.of != WALL and low != (ask.of == GROUND):
            continue
        if ask.of == LENGTH:
            got += homes * WIDE_FT.get(name, 0.0) if part else 0.0
            continue
        if name in sizes.windows:
            got += part * homes * sizes.windows[name]["frame" if ask.window == "frame" else "glass"]
            continue
        door = sizes.doors[name]
        whole = {
            "slab": door["entrance"], "slab_if_glazed": door["entrance"] and door["glass"] > 0,
            "any_glazed": door["glass"] > 0,
        }.get(ask.door, False)
        got += part * homes * (door["slab"] if whole else door["glass"] if ask.door == "glass" else 0.0)
    return float(min(number.values())) if ask.every_ft else got


def owes(size: Size, wall: str, ask: Ask, showing_in: float, base: str, face: str = FINISHED) -> float:
    """What ``ask`` wants of ``wall``: sq ft, or windows on each floor."""
    if ask.every_ft:
        return float(math.ceil(size.wide[face][wall] / ask.every_ft - 1e-9))
    if ask.sqft:
        return ask.sqft
    if ask.of == LENGTH:
        return ask.share * size.wide[face][wall]
    if ask.of == BAND:
        low, high = size.band(ask, showing_in)
        return ask.share * size.wide[face][wall] * (high - low)
    return ask.share * size.area(wall, ask.of, 0.0 if base == NOT_WALL else showing_in, face)


FOUNDATION = {
    wc.COUNTED: "counted", wc.DRAWN: "counted: the code's figure draws it as wall, its words do not say",
    wc.UNSAID: "the code does not say: counted, the cautious reading",
    NOT_LOOKED: "not looked for in this code: counted, the cautious reading", NOT_WALL: "not counted: the code says so",
}
WINDOWS = {
    "frame": "whole window, to the outside of its frame", "glass": "glass only",
    wc.UNSAID: "the code does not say: glass only, the cautious reading",
}
DOOR_WORDS = {
    "slab": "a front door counts whole", "slab_if_glazed": "a front door counts whole if it has glass",
    "glass": "only a door's glass counts", "none": "doors do not count", "any_glazed": "any door with glass counts whole",
}


def _share(ask: Ask) -> str:
    if ask.every_ft:
        return f"a window every {ask.every_ft:g} ft, each floor"
    top = f"to {ask.high_ft:g} ft up" + (" or the ceiling" if ask.high else "") if ask.high_ft else "up"
    band = f"from {ask.low_ft:g} ft {top}"
    where = {
        WALL: "", GROUND: " of the ground floor", UPPER: " of the wall above the ground floor", BAND: f" of the wall {band}",
        LENGTH: f" of the wall's length, {band}",
    }[ask.of]
    more = ", added up with the other walls it reaches" if ask.together else ""
    return (f"{ask.sqft:g} sq ft" if ask.sqft else f"{ask.share * 100:g}%") + where + more


FROM_GROUND = "the code measures from the finished ground"
NOT_TOLD = "not told: which floor each window is on"


def table(sizes: Sizes, places: Sequence[Place]) -> list[dict[str, Any]]:
    """The whole table, a row for each size, place, wall, facing and foundation."""
    out = []
    for size in sizes.sizes:
        for p in places:
            head = {
                "size": size.name, "place": p.id, "layer": p.layer, "zones": " ".join(p.zones), "source": p.source, "cite": p.cite,
            }
            if not p.asks:
                state = "NOT READ: never a pass" if p.unread else "asks for no share of window"
                out.append({**head, "state": state, "note": p.unread or p.none})
                continue
            for wall in wc.WALLS:
                for facing in FACINGS:
                    for ask in (a for a in p.asks if a.reaches(wall, facing)):
                        banded = ask.of in (BAND, LENGTH)
                        floor_only = ask.of in (GROUND, UPPER) or ask.every_ft or ask.sqft
                        for showing in sizes.showing_in[:1] if floor_only else sizes.showing_in:
                            need, framed = (owes(size, wall, ask, showing, p.base, face) for face in (FINISHED, FRAMING))
                            row = {
                                **head, "cite": ask.cite, "wall": wc.WORDS[wall], "facing": facing, "asks": _share(ask),
                                "foundation showing, in": "any" if floor_only else f"{showing:g}",
                                "needed": f"{need:.1f}",
                                "needed, by the framing": f"{framed:.1f}",
                                "unit": "windows on each floor" if ask.every_ft else "ft of windows" if ask.of == LENGTH else "sq ft",
                                "windows count as": "" if ask.every_ft else WINDOWS[ask.window],
                                "doors": "" if ask.every_ft else DOOR_WORDS[ask.door],
                                "foundation": "not part of a floor" if floor_only else FROM_GROUND if banded else FOUNDATION[p.base],
                                "state": "worked out",
                                "note": p.note,
                            }
                            for name, walls in size.built.items():
                                has = counts(walls[wall], ask, sizes, size, showing)
                                row[f"has: {name}"] = NOT_TOLD if has is None else f"{has:.1f}"
                                row[f"short: {name}"] = NOT_TOLD if has is None else f"{max(0.0, need - has):.1f}"
                            out.append(row)
    return out


# --- one window set for every place -------------------------------------------------------


@dataclass(frozen=True)
class Wall:
    """What one wall needs, by glass alone. ``all`` is the wall, ``ground`` what of it
    must be on the ground floor."""

    all: float
    ground: float
    #: The front doors standing in it, their whole slab and their glass.
    slab: float = 0.0
    door_glass: float = 0.0
    strictest: tuple[str, ...] = ()

    @property
    def glass(self) -> float:
        """The window glass: what is left once the front doors are counted."""
        return max(0.0, self.all - self.slab)


def one_set(
    size: Size, places: Iterable[Place], showing_in: float, *, front_doors: tuple[float, float],
    facings: Mapping[str, Sequence[str]] | None = None, face: str = FINISHED,
) -> dict[str, Wall]:
    """The least window by glass that answers every one of ``places`` at once. Each
    wall may face any street, or only what ``facings`` lets it. ``front_doors``: slab
    and glass of the doors in the front."""
    out = {}
    for wall in wc.WALLS:
        most: dict[str, float] = {}
        ground = 0.0
        for p in places:
            for ask in p.asks:
                if ask.every_ft or not any(ask.reaches(wall, f) for f in (facings or {}).get(wall, FACINGS)):
                    continue
                need = owes(size, wall, ask, showing_in, p.base, face)
                if ask.of == GROUND:
                    ground = max(ground, need)
                else:
                    most[p.id] = max(most.get(p.id, 0.0), need)
        top = max(most.values(), default=0.0)
        slab, door_glass = front_doors if wall == "front" else (0.0, 0.0)
        out[wall] = Wall(
            top, ground, slab, door_glass,
            tuple(p for p, need in most.items() if need > top - wc.TIE_SQFT) if top else (),
        )
    return out


@dataclass(frozen=True)
class Left:
    """A place the set still misses, on one wall: sq ft owed, held and short."""

    place: Place
    walls: tuple[str, ...]
    facing: str
    ask: Ask
    needs: float
    has: float

    @property
    def short(self) -> float:
        return self.needs - self.has


def _of_set(wall: Wall, ask: Ask) -> float:
    """What a wall of the set has, the way ``ask`` counts it. A whole window counts for
    no more than its glass: the set is sized by glass."""
    door = 0.0 if ask.of == UPPER else {
        "slab": wall.slab, "slab_if_glazed": wall.slab, "any_glazed": wall.slab, "glass": wall.door_glass, "none": 0.0,
    }[ask.door]
    if ask.of == WALL:
        return wall.glass + door
    low = max(0.0, wall.ground - wall.slab)
    return low + door if ask.of == GROUND else wall.glass - low


def left(size: Size, places: Iterable[Place], got: Mapping[str, Wall], showing_in: float) -> list[Left]:
    """The places ``got`` still misses, and where. A count of windows and a band of
    the wall are not told by area, and are left out."""
    short = []
    for p in places:
        for ask in p.asks:
            if ask.every_ft or ask.of in (BAND, LENGTH):
                continue
            reached = [(w, f) for w in wc.WALLS for f in FACINGS if ask.reaches(w, f)]
            if ask.together and ask.walls == "ends":
                groups = [(ENDS, "any")]
            else:  # one wall alone is the hardest a share taken together can be
                groups = [((w,), " or ".join(f for x, f in reached if x == w)) for w in wc.WALLS if w in {x for x, _ in reached}]
            for walls, facing in groups:
                need = [owes(size, w, ask, showing_in, p.base) for w in walls]
                has = [_of_set(got[w], ask) for w in walls]
                miss = Left(p, walls, facing, ask, sum(need), sum(has))
                if miss.short > wc.TIE_SQFT:
                    short.append(miss)
    return short


def fewest(glass_sqft: float, windows: Mapping[str, Mapping[str, float]]) -> dict[str, int]:
    """The fewest of our windows whose glass reaches ``glass_sqft``, then the smallest."""
    names = sorted(windows, key=lambda n: -windows[n]["glass"])
    big, small = windows[names[0]]["glass"], windows[names[1]]["glass"]
    if glass_sqft <= wc.TIE_SQFT:
        return {}
    n = math.ceil((glass_sqft - wc.TIE_SQFT) / big)
    small_n = max(k for k in range(n + 1) if k * small + (n - k) * big >= glass_sqft - wc.TIE_SQFT)
    return {k: v for k, v in ((names[0], n - small_n), (names[1], small_n)) if v}


# --- the page ---------------------------------------------------------------------------


def _windows(glass_sqft: float, windows: Mapping[str, Mapping[str, float]]) -> str:
    return " and ".join(f"{n} {name.removeprefix('w')}" for name, n in fewest(glass_sqft, windows).items()) or "none"


def most_laid_out(sizes: Sizes) -> dict[str, float]:
    """The most window glass the factory has laid out on each wall, at any size. Not the
    most a wall can take: nobody knows that."""
    glass = {n: w["glass"] for n, w in sizes.windows.items()}
    return {
        wall: max(sum(k * glass.get(n, 0.0) for n, k, _ in b[wall]) for s in sizes.sizes for b in s.built.values()) for wall in wc.WALLS
    }


def missed(short: Iterable[Left]) -> dict[str, str]:
    """Each place's shortfalls, a rule at a time: what it asks, and how short on which wall."""
    out: dict[str, dict[str, dict[str, str]]] = {}
    for m in short:
        wall = "both ends together" if len(m.walls) > 1 else m.walls[0] if m.walls[0] in LONG else "each end"
        out.setdefault(m.place.id, {}).setdefault(_share(m.ask), {})[wall] = f"{m.short:.0f}"
    return {
        place: "; ".join(f"{asks} ({', '.join(f'{w} {n}' for w, n in walls.items())})" for asks, walls in rules.items())
        for place, rules in out.items()
    }


#: How a wall of the one set is measured against what a building has: by glass, a front door whole.
BY_GLASS = Ask("each", "glass", "slab", share=0.5)


def sets(sizes: Sizes, places: Sequence[Place]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The one set at each size and headline foundation, without Gresham and with it, a
    row for each wall beside what our buildings have; and what each still misses."""
    checked = [p for p in places if p.source == CHECKED]
    most = most_laid_out(sizes)
    rows, misses = [], []
    for size in sizes.sizes:
        doors = {
            name: {w: sum(k for n, k, _ in walls[w] if n == "front") for w in wc.WALLS} for name, walls in size.built.items()
        }
        four = (doors[STANDARD]["front"] * sizes.doors["front"]["slab"], doors[STANDARD]["front"] * sizes.doors["front"]["glass"])
        for showing in sizes.headline:
            for name, asked in (("without Gresham", [p for p in checked if p.id != APART]), ("with Gresham", checked)):
                got = one_set(size, asked, showing, front_doors=four)
                framed = one_set(size, asked, showing, front_doors=four, face=FRAMING)
                quiet = one_set(size, asked, showing, front_doors=four, facings=dict.fromkeys(wc.WALLS, (NO_STREET,)))
                head = {"size": size.name, "foundation showing, in": f"{showing:g}", "set": name}
                for wall in wc.WALLS:
                    need = got[wall]
                    row = {
                        **head, "wall": wc.WORDS[wall], "needed": f"{need.all:.1f}", "needed, by the framing": f"{framed[wall].all:.1f}",
                        "of it on the ground floor": f"{need.ground:.1f}",
                        "needed if it never faces a street": f"{quiet[wall].all:.1f}",
                        "strictest": " ".join(need.strictest),
                    }
                    for b, walls in size.built.items():
                        has = counts(walls[wall], BY_GLASS, sizes) or 0.0
                        row[f"has: {b}"], row[f"short: {b}"] = f"{has:.1f}", f"{max(0.0, need.all - has):.1f}"
                    door = min(d[wall] for d in doors.values()) if wall == "front" else max(d[wall] for d in doors.values())
                    glass = max(0.0, need.all - door * sizes.doors["front"]["slab"])
                    row["window glass, beside the doors"] = f"{glass:.1f} with {door} front door{'' if door == 1 else 's'}"
                    row["in our windows, the fewest"] = (
                        _windows(glass / sizes.homes, sizes.windows) + " a home, about" if wall in LONG else _windows(glass, sizes.windows)
                    )
                    row["more than the factory has laid out on this wall at any size"] = "yes" if glass > most[wall] + wc.TIE_SQFT else "no"
                    rows.append(row)
                for place, says in missed(left(size, places, got, showing)).items():
                    misses.append({**head, "place": place, "still short, sq ft": says})
    return rows, misses


def write(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    names = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, names)
        w.writeheader()
        w.writerows(rows)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sizes", type=Path, default=SIZES)
    args = ap.parse_args(argv)
    sizes, places = load_sizes(args.sizes), load_places()
    args.out.mkdir(parents=True, exist_ok=True)
    needs, (one, misses), listed = table(sizes, places), sets(sizes, places), load_more()["listed"]
    write(args.out / "window-needs.csv", needs)
    write(args.out / "window-set.csv", one)
    write(args.out / "window-set-misses.csv", misses)
    write(args.out / "window-not-worked-out.csv", [{"rule": r["from"], "grows with the building": r["grows"], "why": r["why"]} for r in listed])
    print(f"{len(sizes.sizes)} sizes: {len(needs):,} rows of needs, {len(one)} walls of one set, {len(listed)} rules not worked out: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["Ask", "Place", "Size", "Sizes", "Wall", "counts", "fewest", "left", "load_places", "load_sizes", "one_set", "owes", "sets", "table"]
