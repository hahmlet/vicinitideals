"""A drive drawn onto a state highway (FOLLOWUPS 343).

A driveway onto a state highway is the state's to allow, and OAR 734-051-4020
(or/oar.734-051-4020.txt#L169-L172) spaces it, centre to centre, from the
nearest driveway or street on the same side both ways: 150 ft at the least
(flats/config/state_highways.yaml). No map holds the neighbours' driveways, so
no lot can be shown to keep it; a lot could only keep it on its own land with
a highway frontage twice the figure. So a plan whose drive opens on a state
highway is YELLOW with the busy-road flag (rulings.yaml
2026-11-09-busy-road-driveway-spacing-yellow): call ODOT about access. Never
RED on this, never moved toward GREEN.

A lot that only touches a highway, its drive on another street or an alley, is
left alone: what is read is where the drive SHOWN meets the street line, not
which streets the lot fronts.

**Which street lines are on a state highway** (:func:`lines_of`): the street a
lot line abuts (:func:`flats.geom.street_class._beside_each`) is a state
highway where a line of ODOT's own highway inventory coincides with it. The
inventory (flats/config/areas/or/state-highways.geojson, built and dated by
scripts/flats_state_highways.py) holds what the state owns and no more, so a
stretch the state gave a city (82nd Avenue, Powell in Gresham) is not on it. Any one
sample point is enough, a line with no street read beside it is taken for the
highway abreast of it, a rounded corner or a jog takes the highway of the
line it joins, and so does a line that runs straight on from one: the same road
past the place where the state's ownership ends, where a drive is still as near
the highway's driveways (1S224CA01400, SW Farmington Rd). Each on the cautious
side.

The row's lines also hold the stretches with somebody else's ground outside
them (:mod:`flats.ingest.others_ground`, FOLLOWUPS 546), which a drive keeps
off the same way and for its own reason.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from flats.geom.corridor import STREET_CLASS, abreast_of
from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, bearing_delta
from flats.geom.street_class import ClassMap, _beside_each, _samples, build
from flats.rules.loader import AREAS_ROOT, CONFIG_ROOT
from flats.score import flags as flag_plan
from flats.score.screen import STATE_HIGHWAY_DRIVEWAY, Screening, Triage

#: The row's key: ``((x1, y1, x2, y2), words)`` per street line on a highway.
ROW_KEY = "state_highway_at"
CONFIG = CONFIG_ROOT.parent / "state_highways.yaml"
FLAG = "ACCESS-DRIVEWAY-SPACING"
RULING = "rulings.yaml 2026-12-23-state-highway-drive-yellow"
#: A lot nearer a highway line than this is read, feet: past the widest
#: right of way its street lines could stand back by.
NEAR_FT = 160.0
#: A street line with no street read beside it is on the highway abreast of it
#: within this, feet: not a code figure.
UNFRONTED_FT = 75.0
#: A street line shorter than this has no direction to read its street by, and
#: takes the highway of the line it joins, feet.
SHORT_FT = 10.0
#: How near two lines' ends make one join, feet: drafting.
JOIN_FT = 1.0
#: How far off a drawn line a drive's mouth is on it, feet, and how much of
#: the mouth: less is the corner of a mouth on the next street.
ON_LINE_FT = 2.0
ON_LEAST_FT = 3.0

HighwayAt = tuple[tuple[float, float, float, float], str]


@dataclasses.dataclass(frozen=True)
class Highways:
    """ODOT's highway lines and each one's words."""

    lines: tuple[Any, ...]
    words: tuple[str, ...]


def _config() -> dict[str, Any]:
    import yaml

    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def spacing_of(props: Mapping[str, Any], config: Mapping[str, Any]) -> tuple[int, int, int] | None:
    """``(table, urban feet, rural feet)`` OAR 734-051-4020 asks on a stretch
    with ``props``, or None where its speed or traffic is not on file or the
    table prints no figure for it. A stretch with no class on file is an
    unclassified highway only where the inventory calls it a frontage road
    (or/oar.734-051-4020.txt#L169)."""
    speed, volume, cls = props.get("SPEED"), props.get("AADT"), props.get("CLASS")
    fast = bool(props.get("EXPRESSWAY"))
    if cls is None and props.get("RDWY_TYP") == "frt":
        cls = "Unclassified"
    if speed is None or cls is None or (volume is None and not fast):
        return None
    band = next(i for i, least in enumerate(config["speed_at_least"]) if speed >= least)
    low = not fast and volume <= config["low_volume_aadt"]
    for table in config["tables"]:
        if cls not in table["classes"] or bool(table["low_volume"]) is not low:
            continue
        way = "expressway_" if fast else ""
        urban, rural = table[way + "urban"][band], table[way + "rural"][band]
        return None if urban is None or rural is None else (table["table"], urban, rural)
    return None


def words_of(props: Mapping[str, Any], config: Mapping[str, Any]) -> str:
    """One highway stretch in plain words, with what the state asks there."""
    name = f"{str(props.get('HWYNAME') or 'unnamed').title()} (state highway {props.get('HWYNUMB')})"
    got = spacing_of(props, config)
    if got is None:
        return (
            f"{name}: its class, speed or traffic is not on file, or the state's tables print none for it, so "
            f"the spacing figure is unread (no table prints less than {config['least_ft']} ft)"
        )
    kind = "expressway" if props.get("EXPRESSWAY") else f"{props.get('CLASS') or 'unclassified'} highway"
    volume = f", {props['AADT']:,} vehicles a day" if props.get("AADT") else ""
    return (
        f"{name}, {kind}, {props['SPEED']} mph{volume}: OAR 734-051-4020 Table {got[0]} asks "
        f"{got[1]:,} ft (rural {got[2]:,}) to the nearest driveway or street on the same side"
    )


@lru_cache(maxsize=1)
def load(path: Path | None = None) -> Highways:
    """The held inventory; an unreadable one raises: no scan runs without it."""
    from shapely.geometry import shape

    config = _config()
    data = json.loads((path or AREAS_ROOT / config["map"]).read_text(encoding="utf-8"))
    kept = [(shape(f["geometry"]), words_of(f["properties"], config)) for f in data["features"]]
    return Highways(tuple(g for g, _ in kept), tuple(w for _, w in kept))


def class_map(highways: Highways, network: Any) -> ClassMap:
    """``highways`` beside the street ``network`` the lot lines are read on."""
    blank = [""] * len(highways.lines)
    geoms, names = ((), ()) if network is None else (network.geoms, network.names)
    return build((), highways.lines, blank, blank, geoms, names, [None] * len(geoms), key="state_highways")


def lines_of(lines: Sequence[Sequence[float]], highways: Highways, cmap: ClassMap) -> tuple[HighwayAt, ...]:
    """Each of a lot's street ``lines`` that is on a state highway, with the
    highway's words (module docstring)."""
    import math

    got: dict[int, int] = {}
    loose: list[int] = []
    onward: dict[int, int] = {}
    for k, line in enumerate(lines):
        x1, y1, x2, y2 = (float(v) for v in line[:4])
        read = _samples((x1, y1, x2, y2)) if math.hypot(x2 - x1, y2 - y1) >= SHORT_FT else None
        if read is None:
            loose.append(k)
            continue
        points, own = read
        beside = _beside_each(points, own, cmap)
        found = [i for _, on in beside for i in on]
        if not found and any(s is None for s, _ in beside):
            bare = [p for p, (s, _) in zip(points, beside) if s is None]
            near = [hit for at in abreast_of(bare, own, cmap.lines, UNFRONTED_FT) for hit in at]
            found = [i for i, _ in sorted(near, key=lambda hit: hit[1])]
            if not found and all(s is None for s, _ in beside):
                loose.append(k)
        if found:
            got[k] = max(set(found), key=lambda i: (found.count(i), -i))
    # The same road straight on, one line at most from a line read on the highway.
    for k, line in enumerate(lines):
        if k in got or k in loose:
            continue
        on = [j for j in got if _runs_on(line, lines[j])]
        if on:
            onward[k] = got[on[0]]
    got.update(onward)
    # Round a corner or a jog a piece at a time, from the highway's line on.
    grown = True
    while grown and loose:
        grown = False
        for k in list(loose):
            ends = _ends(lines[k])
            for j, i in list(got.items()):
                if any(math.dist(a, b) <= JOIN_FT for a in ends for b in _ends(lines[j])):
                    got[k] = i
                    loose.remove(k)
                    grown = True
                    break
    return tuple(
        (tuple(float(v) for v in lines[k][:4]), highways.words[i])  # type: ignore[misc]
        for k, i in sorted(got.items())
    )


def _ends(line: Sequence[float]) -> tuple[tuple[float, float], tuple[float, float]]:
    return (float(line[0]), float(line[1])), (float(line[2]), float(line[3]))


def _runs_on(line: Sequence[float], other: Sequence[float]) -> bool:
    """Whether ``line`` goes straight on from ``other``, a jog between them at
    most: a bend no wider than one street line's own pieces are read with
    (:data:`flats.geom.edges.BEARING_CLUSTER_TOL_DEG`)."""
    import math

    if min(math.dist(a, b) for a in _ends(line) for b in _ends(other)) > SHORT_FT + JOIN_FT:
        return False
    at = [math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) for a, b in (_ends(line), _ends(other))]
    return bearing_delta(at[0], at[1]) <= BEARING_CLUSTER_TOL_DEG


def mark(rows: Sequence[dict[str, Any]], network: Any, highways: Highways | None = None) -> int:
    """Write :data:`ROW_KEY` on every row with a street line on a state
    highway, and say how many. The street lines are the row's own and those of
    s4's second readings of it (``sans_drive_json``): each is screened as a
    lot of its own."""
    import shapely

    held = highways or load()
    cmap = class_map(held, network)
    streets: list[list[Sequence[float]]] = [_street_lines(row) for row in rows]
    shapes = [shapely.MultiLineString([[e[:2], e[2:4]] for e in on]) if on else None for on in streets]
    near = sorted(set(shapely.STRtree(held.lines).query(shapes, predicate="dwithin", distance=NEAR_FT)[0].tolist()))
    marked = 0
    for n in near:
        got = lines_of(streets[n], held, cmap)
        if got:
            rows[n][ROW_KEY] = got
            marked += 1
    return marked


def _street_lines(row: Mapping[str, Any]) -> list[Sequence[float]]:
    out: dict[tuple[float, ...], Sequence[float]] = {}
    edges = [json.loads(row.get("edges_json") or "[]")]
    sans = json.loads(row.get("sans_drive_json") or "null")
    if isinstance(sans, dict):
        edges += [alt.get("edges") or [] for alt in sans.values() if isinstance(alt, dict)]
    for each in edges:
        for e in each:
            if e[4] == STREET_CLASS:
                out.setdefault(tuple(float(v) for v in e[:4]), e)
    return list(out.values())


def met(at: Sequence[HighwayAt], mouth: Any) -> str | None:
    """The words of the highway a drive's ``mouth`` (a shapely line along the
    lot line) opens on, or None: at least :data:`ON_LEAST_FT` of it, or half a
    shorter one, lies on a street line of ``at``."""
    from shapely.geometry import LineString

    for (x1, y1, x2, y2), words in at:
        beside = LineString(((x1, y1), (x2, y2))).buffer(ON_LINE_FT, cap_style="flat")
        if mouth.intersection(beside).length >= min(ON_LEAST_FT, mouth.length / 2.0):
            return words
    return None


def left_ft(at: Sequence[HighwayAt], line: Sequence[float]) -> float:
    """How many feet of a lot ``line`` lie on no line of ``at``, all told."""
    from shapely.geometry import LineString

    rest = LineString((line[:2], line[2:4]))
    for (x1, y1, x2, y2), _ in at:
        rest = rest.difference(LineString(((x1, y1), (x2, y2))).buffer(ON_LINE_FT, cap_style="flat"))
    return float(rest.length)


def hold(s: Any, off: Sequence[str]) -> Any:
    """``s`` held YELLOW for its drive onto a state highway (module docstring);
    ``off`` says, in words, where each drive of its plan opens."""
    flag = flag_plan.Flag(
        FLAG,
        flag_plan.LOT,
        STATE_HIGHWAY_DRIVEWAY,
        source=(
            "the drawn plan's drive opens on a state highway, and no map holds the driveways the state "
            f"spaces it from ({RULING}): " + "; ".join(dict.fromkeys(off))
        ),
    )

    def ask(x: Screening) -> Screening:
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if STATE_HIGHWAY_DRIVEWAY in x.reasons else (*x.reasons, STATE_HIGHWAY_DRIVEWAY),
            flags=x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag),
        )

    # drive_held: another drive may be looked for (flats.ingest.drive_elsewhere).
    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed), drive_held=True)
