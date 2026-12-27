"""Whether a miss of the maximum front setback is proven (FOLLOWUPS 323).

The maximum front setback is measured on the drawn building
(:func:`flats.ingest.quadfit.front_max_checked`). A miss there is a fact
about one drawing, not about the lot: rel26 turned 98 Portland lots RED on
it, and on 38 of them a building could stand at the owed street, where the
search had tried no place at all (its listing keeps a window only where the
building stands nearer EVERY street than its court does, which on a corner
throws out the plan with its building on the transit street and its drive
off the other one).

So a settled miss (:func:`settled`) fails only where it is proven, one of
two ways:

* **tried**: the search stood the building within the maximum on every owed
  street, with a drive in, at least once, and every such place failed another
  check outright (:class:`Tried`);
* **no place**: nowhere on the buildable ground, at any angle, does the
  building stand within the maximum on the owed streets and leave the ground
  room for its row of parking (:func:`no_place`). Everything the test leaves
  out (the drive, the yards, the doors, the steps) could only take places
  away, so "none" is certain and "some" is only a question.

Any other miss is held (:func:`held`, MEASURE-FRONT-MAX-UNTRIED) once every
other try of the screen has run: YELLOW, never GREEN. A street the code
leaves open, or a maximum it measures to something other than the facade, is
not this module's: the screen's answer stands as it was. The rule is the
coordinator's call, not Steph's
(rulings.yaml ``2026-12-19-pdx-front-max-settled-miss-red-coordinator-call``,
amended 2026-12-22).
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import shapely
from shapely import affinity

from flats.fit.searches import exact, kept
from flats.score import flags as flag_plan
from flats.score.paper import court_across
from flats.score.screen import (
    FRONT_MAX_DRAWN_TOL_FT,
    HIGHEST,
    NAMED_FRONT,
    TRANSIT_ELSE_ONE,
    TRANSIT_READINGS,
    Triage,
    _front_max_conditional,
    front_max_owed,
)

#: What a miss nothing proves is held with.
UNTRIED = "MEASURE-FRONT-MAX-UNTRIED"
REASON = "FACT_UNOBSERVED"
#: Fails read on the spot the building is drawn at. On a plan the maximum
#: rules out there, they say nothing of a spot at the owed street; each with
#: the reason that names it.
AT_THE_SPOT: dict[str, str | None] = {
    "fire_access_ft": None,
    "foundation_steps_cap": "FOUNDATION_STEPS_CAP",
    "foundation_stair_room": "FOUNDATION_STAIR_ROOM",
}
#: The sweep's cell, feet, and the most cells a side of the lot is cut into:
#: a bigger lot takes bigger cells.
CELL_FT = 1.0
CELLS_MAX = 260
#: Degrees between the sweep's angles; the owed streets' own directions are
#: always among them.
STEP_DEG = 2.0
#: How far off the ground a place may stand and still count: the cell's own
#: rounding is added to it. Loose on purpose, a place nearly there is a
#: question, not a proof.
SLOP_FT = 0.5
#: A miss this far past the maximum is still inside the fit's tolerance
#: (:func:`flats.score.screen._front_max`), so a place there counts.
RASTER_FT = 0.5
#: Feet the fit's listing measures a street distance loose by.
LISTED_FT = 2.0
#: Points read along each wall for its distance from a curved street.
WALL_POINTS = 5
#: A wall at this many degrees or less from a street line faces it
#: (:func:`flats.ingest.quadfit._facade_reach`); the sweep's own half step is
#: added.
FACING_DEG = 45.0


@dataclasses.dataclass
class Tried:
    """What the window search met at the owed streets."""

    #: Places within the maximum on every owed street, with a drive in, that
    #: failed another check outright.
    failed: int = 0
    #: Such places that failed nothing (held only by a question).
    stood: int = 0
    #: Whether any street's listing was left with places not asked.
    short: bool = False

    @property
    def proven(self) -> bool:
        return self.failed > 0 and not self.stood and not self.short


@dataclasses.dataclass(frozen=True)
class Owed:
    """The streets a miss was read on: each street's segments (x1, y1, x2,
    y2, strip given up), and whether the building must stand within the
    maximum on every one or any one will do."""

    streets: tuple[np.ndarray, ...]
    every: bool
    slack_ft: tuple[float, ...]

    def each(self, cap_ft: float) -> tuple[tuple[tuple[tuple[float, float, float, float], ...], float], ...]:
        """Each street by itself: its lines, and how far from them a building
        within the maximum may stand, the listing's two feet of rounding
        added (what is kept is measured exactly)."""
        return tuple(
            (
                tuple(tuple(float(v) for v in row[:4]) for row in segs),
                cap_ft + float(segs[:, 4].max(initial=0.0)) + slack + FRONT_MAX_DRAWN_TOL_FT + LISTED_FT,
            )
            for segs, slack in zip(self.streets, self.slack_ft, strict=True)
        )


def owed_streets(
    rules: Any, facts: Any, chains: Sequence[Sequence[Any]], *, strips: bool
) -> Owed | None:
    """The streets a failed maximum was read on, as
    :func:`flats.score.screen._front_max` reads them, off ``chains`` (the
    lot's streets in the order of ``facts.front_max_streets``; ``strips``
    where the maximum is measured past the road strip each gives up). None
    where none is measured."""
    rows = facts.front_max_streets if facts is not None else None
    got = front_max_owed(rules, facts) if rows else None
    if got is None or got[0] == "none" or len(chains) != len(rows):
        return None
    how = got[0]
    which = rules.get("setback_front_max_streets")
    settled = how == TRANSIT_ELSE_ONE and facts.front_max_settled
    at = list(range(len(rows)))
    if which in TRANSIT_READINGS or settled:
        at = [i for i, r in enumerate(facts.front_max_reach or ()) if r]
    elif which in ("front", NAMED_FRONT) and any(r[0] for r in rows):
        at = [i for i, r in enumerate(rows) if r[0]]
    elif how == HIGHEST:
        at = [i for i, r in enumerate(facts.front_max_highest or ()) if r]
    if not at:
        return None
    return Owed(
        streets=tuple(
            np.array([[e.x1, e.y1, e.x2, e.y2, e.dedication_ft if strips else 0.0] for e in chains[i]], float)
            for i in at
        ),
        every=how == "every" or settled,
        slack_ft=tuple(float(rows[i][3]) for i in at),
    )


def _turned(segs: np.ndarray, deg: float, origin: tuple[float, float]) -> np.ndarray:
    c, n = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    out = segs.copy()
    for i in (0, 2):
        x, y = segs[:, i] - origin[0], segs[:, i + 1] - origin[1]
        out[:, i], out[:, i + 1] = origin[0] + x * c - y * n, origin[1] + x * n + y * c
    return out


def _off(px: np.ndarray, py: np.ndarray, segs: np.ndarray) -> np.ndarray:
    """Each point's distance from the nearest of ``segs``, less its strip."""
    best = np.full(px.shape, np.inf)
    for x1, y1, x2, y2, strip in segs:
        dx, dy = x2 - x1, y2 - y1
        t = np.clip(((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy or 1.0), 0.0, 1.0)
        best = np.minimum(best, np.hypot(px - x1 - t * dx, py - y1 - t * dy) - strip)
    return best


def _stands(mask: np.ndarray, high: int, wide: int) -> np.ndarray:
    """Where a box ``high`` by ``wide`` cells stands wholly on ``mask``, by
    its low corner."""
    rows, cols = mask.shape
    if high > rows or wide > cols or high < 1 or wide < 1:
        return np.zeros((0, 0), dtype=bool)
    total = np.zeros((rows + 1, cols + 1), dtype=np.int64)
    total[1:, 1:] = mask.cumsum(0).cumsum(1)
    count = total[high:, wide:] - total[:-high, wide:] - total[high:, :-wide] + total[:-high, :-wide]
    return count == high * wide


def _within(
    x0: np.ndarray, y0: np.ndarray, wide: float, high: float, segs: np.ndarray, share: float, line: float
) -> np.ndarray:
    """Which boxes stand within ``line`` of the street ``segs``: ``share`` of
    the length of a wall facing it, at 45 degrees or less from one of its
    lines, as :func:`flats.ingest.quadfit.front_max_streets` measures them;
    where two walls face it, the nearer one (a place it may be, not a
    proof)."""
    along = np.linspace(0.0, 1.0, WALL_POINTS)
    turn = np.degrees(np.arctan2(segs[:, 3] - segs[:, 1], segs[:, 2] - segs[:, 0])) % 180.0
    slant = np.minimum(turn, 180.0 - turn)  # off the frame's own x
    limit = FACING_DEG + STEP_DEG / 2.0
    reach = np.full(x0.shape, np.inf)
    for ax, ay, bx, by in ((0, 0, 1, 0), (1, 0, 1, 1), (0, 1, 1, 1), (0, 0, 0, 1)):
        if (slant if ay == by else 90.0 - slant).min() > limit:
            continue
        offs = np.sort(
            [_off(x0 + (ax + (bx - ax) * t) * wide, y0 + (ay + (by - ay) * t) * high, segs) for t in along],
            axis=0,
        )
        low = min(int(share * (WALL_POINTS - 1)), WALL_POINTS - 2)
        part = share * (WALL_POINTS - 1) - low
        reach = np.minimum(reach, offs[low] + part * (offs[low + 1] - offs[low]))
    return reach <= line


def _beside_court(
    x0: np.ndarray, y0: np.ndarray, wide: float, high: float, ground: np.ndarray, court: tuple[int, int],
    frame: tuple[float, float, float],
) -> np.ndarray:
    """Which boxes leave the ground room for the court clear of them: two
    boxes square to each other are apart exactly where one lies wholly past
    a side of the other, so the court places farthest each way decide."""
    minx, miny, cell = frame
    ok = np.zeros(x0.shape, dtype=bool)
    for h, w in {court, court[::-1]}:
        r, c = np.nonzero(_stands(ground, h, w))
        if not len(r):
            continue
        left, low = minx + c * cell, miny + r * cell
        ok |= (
            (left.min() + w * cell <= x0 + cell) | (left.max() >= x0 + wide - cell)
            | (low.min() + h * cell <= y0 + cell) | (low.max() >= y0 + high - cell)
        )
    return ok


def settled(rules: Any, facts: Any) -> bool:
    """Whether the code fixes the streets the maximum is owed on and measures
    it to the facade, so that a miss is a fact this module can prove: the
    streets the city's map settles (:attr:`flats.score.screen.LotFacts.
    front_max_settled`), or the ones ``setback_front_max_streets`` names --
    every street, the front, both of a corner, the highest-classed, or any
    one the applicant picks. Not where the code leaves which street open,
    nor where it measures to something else (``setback_front_max_measure``:
    a main door, a share of the building's ground)."""
    if facts is None or rules is None or rules.get("setback_front_max_measure") is not None:
        return False
    if facts.front_max_settled:
        return True
    got = front_max_owed(rules, facts)
    named = {"every", "one", HIGHEST}
    return got is not None and got[0] in named and not _front_max_conditional(rules)


def held(s: Any, check: str) -> Any:
    """``s`` with a RED reading that fails ``check`` held YELLOW instead,
    with MEASURE-FRONT-MAX-UNTRIED: alone, or with fails that are only about
    the spot it is drawn at (:data:`AT_THE_SPOT`). Both readings are of one
    drawing, so a fail at its spot falls with it on the reading that does not
    ask the maximum too. A reading RED on anything else is left RED, and then
    the other is left too. Not screened again: what the later steps added to
    the answer stays."""
    failed = {b.check for r in (s.screening, s.signed) for b in r.binds}
    if check not in failed or failed - {check} - set(AT_THE_SPOT):
        return s
    spot = sorted(failed - {check})
    gone = {check, *spot}
    also = f"; it also fails {', '.join(spot)} at the spot drawn, which is not the spot to be judged" if spot else ""
    if s.front_max_failed:
        also += f"; {s.front_max_failed} places tried at that street failed, and others there were not tried"
    flag = flag_plan.make(
        UNTRIED, REASON, {"lot": flag_plan.LOT, "design": s.design.key},
        source="the drawn building stands past the maximum front setback, and no place tried or shape of the lot rules it out" + also,
    )

    reasons = {AT_THE_SPOT[c] for c in spot}

    def ask(x: Any) -> Any:
        if not x.binds:
            return x
        return dataclasses.replace(
            x,
            triage=Triage.unknown,
            checks=tuple(c for c in x.checks if c.check not in gone),
            binding=tuple(c for c in x.binding if c.check not in gone),
            dominant=None if x.dominant in gone else x.dominant,
            relief=tuple(r for r in x.relief if r.check not in gone),
            binds=(),
            unchecked=tuple(dict.fromkeys((*x.unchecked, check, *spot))),
            reasons=tuple(dict.fromkeys((*(r for r in x.reasons if r not in reasons), REASON))),
            flags=(*x.flags, flag),
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def parked(s: Any) -> tuple[float, float] | None:
    """The smallest plain piece of any court the pod parks in here, feet:
    two of its stalls side by side, and the stall and aisle deep. Every
    shape the screen draws (one row, two facing rows, an L) holds it. None
    where the pod parks none, or beside or along an alley, whose courts are
    shaped otherwise."""
    alley = s.lot.facts.alley
    if s.fit.beside or s.fit.column or alley is not None or not s.design.parking.parks:
        return None
    across = court_across(s.design, s.rules, alley, corner=s.lot.facts.corner)
    stall = s.design.parking.stall_depth_ft
    aisle = s.rules.get("parking_aisle_two_way_ft")
    aisle = float(aisle) if isinstance(aisle, (int, float)) and not isinstance(aisle, bool) else s.design.parking.aisle_ft
    if not across.stalls or not across.stall_ft:
        return None
    return min(across.stalls, 2) * across.stall_ft, stall + min(aisle, s.design.parking.aisle_ft)


def no_place(s: Any, owed: Owed | None, ground: Any = None) -> bool:
    """Whether geometry alone proves the maximum unmeetable: at no angle does
    the building stand on the buildable area within the maximum on the owed
    streets and leave ``ground`` (the parking's; the lot where not given)
    room for :func:`parked`. False where anything needed is not there."""
    cap = s.rules.get("setback_front_max_ft")
    env = s.envelope.geom if s.envelope is not None else None
    if owed is None or env is None or env.is_empty or isinstance(cap, bool) or not isinstance(cap, (int, float)):
        return False
    share = s.rules.get("setback_front_max_facade_pct")
    share = float(share) / 100.0 if isinstance(share, (int, float)) and not isinstance(share, bool) else 0.0
    line = float(cap) + FRONT_MAX_DRAWN_TOL_FT + RASTER_FT
    foot = s.design.footprint
    court = parked(s)
    ground = ground if ground is not None else s.lot.lot_geom
    # Asked again of every plan the search stands on the same ground, and
    # nothing of where that plan stands is read: worked out once a ground.
    key = (
        exact(env), exact(ground), tuple(x.tobytes() for x in owed.streets), owed.every, owed.slack_ft,
        share, line, foot.width_ft, foot.depth_ft, court,
    )
    return kept(
        s.lot, "front max place", key,
        lambda: _nowhere(env, ground, owed, share, line, foot.width_ft, foot.depth_ft, court),
    )


def _nowhere(
    env: Any, ground: Any, owed: Owed, share: float, line: float, wide: float, high: float,
    court: tuple[float, float] | None,
) -> bool:
    """:func:`no_place`, swept over the ground."""
    land = shapely.union_all([g for g in (env, ground) if g is not None])
    span = max(land.bounds[2] - land.bounds[0], land.bounds[3] - land.bounds[1]) * math.sqrt(2.0)
    cell = max(CELL_FT, span / CELLS_MAX)
    slop = SLOP_FT + cell / 2.0
    env, land = env.buffer(slop), land.buffer(slop)
    origin = (env.centroid.x, env.centroid.y)
    own = [
        math.degrees(math.atan2(y2 - y1, x2 - x1)) % 90.0
        for segs in owed.streets for x1, y1, x2, y2, _ in segs if math.hypot(x2 - x1, y2 - y1) >= 10.0
    ]
    sweep: Sequence[float] = [*dict.fromkeys(round(a, 1) for a in own), *np.arange(0.0, 90.0, STEP_DEG)]
    for deg in sweep:
        e, g = (affinity.rotate(x, -deg, origin=origin) for x in (env, land))
        minx, miny, maxx, maxy = g.union(e).bounds
        xs = np.arange(minx + cell / 2, maxx, cell)
        ys = np.arange(miny + cell / 2, maxy, cell)
        gx, gy = np.meshgrid(xs, ys)
        room = shapely.contains_xy(e, gx, gy)
        paved = None
        segs = [_turned(x, -deg, origin) for x in owed.streets]
        for w, h in ((wide, high), (high, wide)):
            r, c = np.nonzero(_stands(room, int(h / cell), int(w / cell)))
            if not len(r):
                continue
            x0, y0 = minx + c * cell, miny + r * cell
            held = [_within(x0, y0, w, h, x, share, line + k) for x, k in zip(segs, owed.slack_ft, strict=True)]
            ok = np.logical_and.reduce(held) if owed.every else np.logical_or.reduce(held)
            if ok.any() and court is not None:
                if paved is None:
                    paved = shapely.contains_xy(g, gx, gy)
                size = (max(1, int(court[1] / cell)), max(1, int(court[0] / cell)))
                ok[ok] = _beside_court(x0[ok], y0[ok], w, h, paved, size, (minx, miny, cell))
            if ok.any():
                return False
    return True


__all__ = ["Owed", "Tried", "held", "no_place", "owed_streets", "parked", "settled"]
