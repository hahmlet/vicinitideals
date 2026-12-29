"""A plan RED on its front steps alone, stood where the steps clear
(FOLLOWUPS 338).

The six-step cap and the room for the steps (:mod:`flats.ingest.
foundation_cap`) are read once, on the plan every search kept: they never
choose where the building stands. So a lot whose first plan stands on its
steepest ground, or with a door's steps on the parking, read RED though the
same building a few feet over, at the other end or the other way round has
every door within six steps. Steph 2026-11-03 (rulings.yaml
``2026-11-03-green-plan-beats-yellow-preferred``: "A yellow or red preferred
plan never hides a fully passing one") and the coordinator's
``2026-12-17-judged-at-a-legal-position`` (any legal position on the lot
counts before a lot is RED on its steps).

So a lot whose finished answer is RED and bound on those checks alone
(:func:`held_alone`) is screened again, the whole way, the ask carried on the
lot as :mod:`flats.ingest.drive_elsewhere` carries its own
(:attr:`flats.ingest.drive_elsewhere.DriveTry.steps`): a plan whose doors do
not read clear is stood at another placement the fit lists, each angle, then
with the lane on the other flank, the flattest ground at the doors first
(:func:`spot_checked`). First one that clears
everything a spot decides at once, the drive and the court included, as
:mod:`flats.ingest.all_holds` asks it; else one whose doors clear; else one
whose doors only hold a question. Every check then runs on the new spot as on
any other.

A plan over the cap where it first stood was never given room for its steps
(:func:`flats.ingest.quadfit.foundation_checked` stops at the cap), so every
flatter spot listed for it may have its steps on the court or the lane. Where
none cleared, and some failed for that room alone, the same way is screened
once more with the least of those rooms kept (:func:`room_for`).

A plan with its parking beside the building is moved only to a spot its drive
is proven from. Where none is, its RED is no proof either: a spot whose steps
clear and whose drive nobody has proven is a YELLOW (:func:`spot_checked`'s
last look), and the end of the screen reads that drive as on any plan. And the
first car park the lot holds is not the only one: where no spot clears beside
it, each other the ledger offers is looked for the same way
(:func:`_car_parks`; FOLLOWUPS 585). Both are kept until every search has left
the lot RED (:mod:`flats.ingest.last_looks`).

A very large lot is searched only as far as :data:`flats.ingest.all_holds.
SWEPT_MAX` lets one be. A lot holding what no spot answers is screened the
first way only: at best it turns YELLOW.

The answer is taken only where the whole screen of it, and of each reading of
a doubtful drive alone, is:

* GREEN by :func:`flats.ingest.all_holds.passes`, the bar every plan stood
  elsewhere meets: nothing held, the drive standing, the court and its way in
  sound; or, no way giving that,
* failing nothing, but holding something for a look (:func:`opens`): YELLOW.

Else the RED stands, object for object. The search comes after every other
one, on a RED they left, so it never takes a better answer's place
(1N2E22BD  -12200, GREEN by a later try, was lost to a YELLOW when the search
ran before it).

Most such lots have no ground flat enough for the building anywhere, and that
is measured first (:meth:`Ground.holds`): the 1 m ground under the building
at every :data:`LATTICE_FT` over the lot and every :data:`TURN_DEG`. Where the
lowest door of every one of those spots is over the cap by more than the
lattice can hide, no screen is run. Ground the 1 m model does not cover stops
nothing.
"""

from __future__ import annotations

import contextlib
import dataclasses
import math
from collections.abc import Callable, Iterable, Sequence
from types import SimpleNamespace
from typing import Any

from flats.fit.searches import Itself, exact, kept
from flats.fit.slope import FINE
from flats.foundation import settings as foundation_settings
from flats.designs.model import StairRoom
from flats.foundation import cap as caps
from flats.foundation import lowered, measure
from flats.ingest import all_holds, court_spot, drive_elsewhere, last_looks, passing_plan, turned
from flats.ingest import foundation_cap as fc
from flats.score.flags import Colour

RULING = ("Steph 2026-11-03, rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred; coordinator "
          "2026-12-17, 2026-12-17-judged-at-a-legal-position")
#: The row facts' key.
KEY = "steps_elsewhere"
#: The checks a plan is searched for: RED on these, and on nothing else.
CHECKS = frozenset({fc.CHECK, fc.STAIR_CHECK})
#: Placements whose steps are read whole, at most, in one search (each reads
#: the foundation on the ground); every other listed is passed over on
#: :meth:`Ground.clears` alone.
READ_MAX = 40
#: Of the spots listed, how many are read before any other is looked at, half
#: the flattest and half spread over the rest: where the steps fail at every
#: one, they do at the rest too (the lane or the court lies as near the doors
#: at each), and the listing is left there.
SAMPLED = 16
#: Spots screened at most in one listing, as :data:`flats.ingest.all_holds.
#: VERIFY_MAX`.
VERIFY_MAX = 12
#: Searches of one plan (its size, its angle, its court's side) that may find
#: nothing before the same screen of the lot stops looking for it.
MISSES_MAX = 2
#: Other car parks beside the building looked for, at most, on one lot.
COURTS_MAX = 3
#: Ways screened with a YELLOW in hand, at most, for a GREEN.
PAST_YELLOW = 2
#: How far apart the spots the lot's ground is first read at stand, and how
#: far apart they are turned.
LATTICE_FT = 3.0
TURN_DEG = 15.0
#: What a spot between two of those can stand better by than either, inches.
LATTICE_IN = 6.0
#: The same for one spot read off the model itself and off the foot-square
#: grid the cap is worked on.
GRID_IN = 1.5


#: The spots whose worst door is kept, on one lot's ground.
SPOTS_KEPT = 50_000


# --- the ground ---------------------------------------------------------------


class Ground:
    """The 1 m ground over one lot, and the least a building's worst door can
    stand above it. Never more than the cap's own reading (:func:`flats.
    foundation.model.slab`, the lowest floor any method gives), which takes in
    the ground at the foot of the steps too: a spot passed over here fails
    there."""

    def __init__(self, terrain: Any, lot: Any, *, end: bool = False) -> None:
        """``end``: home 1's front door stands on the building's street end
        (:mod:`flats.ingest.end_door`), and is read there."""
        import numpy as np

        s = self._s = foundation_settings.end_door() if end else foundation_settings.load()
        self._z: Any = None
        dem = fc.dem_of(terrain)
        self._lot = lot
        self._worst: dict[Any, float | None] = {}
        if dem is not None and lot is not None and not lot.is_empty:
            z_of, source, _cell = dem.z_reader(list(lot.minimum_rotated_rectangle.exterior.coords))
            if source in FINE:
                self._z = z_of
        long, wide = s.length_ft, s.width_ft
        self._under = np.array([(x, y) for x in np.linspace(0, long, 11) for y in np.linspace(0, wide, 4)])
        doors = np.array([(x, y) for _face, x, y in measure.door_points(s)])
        # The front doors on either long face.
        self._doors = (doors, np.array([long, wide]) - doors)
        #: The highest the worst door may stand: over that it is RED, not held
        #: near the cap.
        self.most_in = float(s.cap_in + s.near_cap_in)

    @classmethod
    def of(cls, terrain: Any, lot: Any) -> Ground:
        """The ground of ``lot`` (:class:`flats.ingest.quadfit.QuadfitLot`),
        one for all that is screened of it."""
        shape, end = lot.lot_geom, bool(lot.facts.end_door)
        return kept(lot, "steps ground", (Itself(terrain), None if shape is None else exact(shape), end),
                    lambda: cls(terrain, shape, end=end))

    def _worst_in(self, middles: Any, along: Any) -> Any:
        """The worst door above the ground, inches, of the building with its
        middle at each of ``middles`` and its length along ``along``."""
        import numpy as np

        over = np.array([-along[1], along[0]])
        half = np.array([self._s.length_ft, self._s.width_ft]) / 2

        def z(points: Any) -> Any:
            at = (points[:, :1] - half[0]) * along + (points[:, 1:] - half[1]) * over
            return self._z((middles[:, None] + at[None]).reshape(-1, 2)).reshape(len(middles), -1)

        # Set lower into the slope the slab stands that much lower, and no door
        # below the dug ground it stands on (FOLLOWUPS 528).
        lower_ft = lowered.ACTIVE.get() / 12.0
        top = z(self._under).max(axis=1) - lower_ft
        drops = [(top[:, None] - z(doors)).max(axis=1) for doors in self._doors]
        if lower_ft:
            drops = [np.maximum(d, 0.0) for d in drops]
        return self._s.slab_top_in + 12.0 * np.minimum(*drops)

    def worst_in(self, ring: Sequence[Sequence[float]]) -> float | None:
        """The least the worst door of the building drawn as ``ring`` can
        stand above the ground, inches; None where the ground is not read."""
        import numpy as np

        if self._z is None:
            return None
        # A slow lot reads the same few thousand spots over and over.
        key = (tuple((float(p[0]), float(p[1])) for p in ring[:4]), lowered.ACTIVE.get())
        if key in self._worst:
            return self._worst[key]
        at = np.asarray(ring, dtype=float)[:4, :2]
        sides = np.diff(at, axis=0)
        side = sides[int(np.argmax(np.hypot(*sides.T)))]
        worst = float(self._worst_in(at.mean(axis=0)[None], side / np.hypot(*side))[0])
        if len(self._worst) >= SPOTS_KEPT:
            self._worst.clear()
        self._worst[key] = None if np.isnan(worst) else worst
        return self._worst[key]

    def clears(self, ring: Sequence[Sequence[float]]) -> bool:
        """Whether that building may have every door within the cap; True where
        the ground is not read."""
        worst = self.worst_in(ring)
        return worst is None or worst <= self.most_in + GRID_IN

    def risers(self, ring: Sequence[Sequence[float]]) -> int:
        """How many risers that building's worst door asks for at least: what
        the spots listed are read in the order of, the flattest first. All
        alike where the ground is not read."""
        worst = self.worst_in(ring)
        return 0 if worst is None else max(0, math.ceil((worst - self._s.landing_drop_in) / self._s.riser_in))

    def holds(self, way_deg: float = 0.0) -> bool:
        """Whether any spot on the lot may, the building turned every
        :data:`TURN_DEG` from ``way_deg``; True where the ground is not
        read."""
        import numpy as np
        import shapely

        if self._z is None:
            return True
        x0, y0, x1, y1 = self._lot.bounds
        gx, gy = np.meshgrid(np.arange(x0, x1, LATTICE_FT), np.arange(y0, y1, LATTICE_FT))
        middles = np.c_[gx.ravel(), gy.ravel()]
        ground = self._lot.buffer(LATTICE_FT / 2)
        shapely.prepare(ground)
        middles = middles[shapely.contains_xy(ground, middles[:, 0], middles[:, 1])]
        half = np.array([self._s.length_ft, self._s.width_ft]) / 2
        for k in range(round(180 / TURN_DEG)):
            a = math.radians(way_deg + k * TURN_DEG)
            along = np.array([math.cos(a), math.sin(a)])
            over = np.array([-along[1], along[0]])
            on = middles
            # Turned half a step either way too, a corner moves up to five
            # feet: read on the middle of each end, not its corners.
            for end in (-1, 1):
                foot = on + end * (half[0] - 1.0) * along
                on = on[shapely.contains_xy(ground, foot[:, 0], foot[:, 1])]
            for side in (-1, 1):
                foot = on + side * (half[1] - 1.0) * over
                on = on[shapely.contains_xy(ground, foot[:, 0], foot[:, 1])]
            if not len(on):
                continue
            worst = self._worst_in(on, along)
            if np.isnan(worst).any() or float(worst.min()) <= self.most_in + LATTICE_IN:
                return True
        return False


# --- the ask --------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Steps:
    """What a plan stood elsewhere for its steps is put to, carried on
    :attr:`flats.ingest.drive_elsewhere.DriveTry.steps`: the screen's own
    readings of a plan at a spot."""

    #: Given a plan and the terrain, the cap's facts on a plan where it stands
    #: (:func:`flats.ingest.quadfit._doors_read`).
    doors: Callable[[Any, Any], Callable[[Any], Any]]
    #: Whether what a spot decides clears, off a drawing not screened yet
    #: (:func:`flats.ingest.quadfit._spot_holds_clear`).
    clears: Callable[[Any, Any], bool]
    #: A plan screened at a spot as the end of the screen leaves it
    #: (:func:`flats.ingest.quadfit._end_read`).
    end: Callable[[Any, Any], Any]
    #: The lot's ground, read once.
    ground: Ground
    #: The plans searched for in vain in one screen of the lot.
    missed: list[Any] = dataclasses.field(default_factory=list)
    #: The places taken in it: the plan, how well it cleared, its angle and
    #: its drawing. The same plan met again is stood there first.
    found: list[Any] = dataclasses.field(default_factory=list)
    #: The room the steps asked for at each spot read within the cap whose
    #: steps alone had none (:func:`room_for`).
    wanted: list[StairRoom] = dataclasses.field(default_factory=list)


def held_alone(s: Any) -> bool:
    """Whether ``s``, a lot's finished answer, is RED on the map and every
    bind on either reading is its steps' (:data:`CHECKS`)."""
    if not (s.drawing or {}).get("fits") or not fc._red(s.signed):
        return False
    views = (s.screening, s.signed)
    if any(fc._red(x) and not x.binds for x in views):
        return False
    return all(b.check in CHECKS for x in views for b in x.binds)


def _room_wanted(s: Any, facts: dict[str, Any] | None) -> StairRoom | None:
    """The room ``facts``, the cap's on ``s`` stood at another spot, ask for
    its steps, more than ``s`` keeps; None where the doors are over the cap
    there, or the steps have room."""
    if not facts or facts.get("state") == caps.RED:
        return None
    return fc.next_room(SimpleNamespace(foundation=facts, design=s.design))


def room_for(wanted: Sequence[StairRoom]) -> StairRoom | None:
    """The least room of those: the likeliest to be found on the lot. The
    screen asks for more itself where the steps still have none."""
    if not wanted:
        return None
    least = min(wanted, key=lambda r: (r.court_ft + r.flank_ft + r.lot_ft, r.yard_risers))
    return least.model_copy(update={"passes": 1, "fixes_tried": ()})


def way_deg(s: Any) -> float:
    return float(s.fit.angle_deg) if s.fit is not None else 0.0


def opens(s: Any, first: Any, lot: Any) -> bool:
    """Whether ``s``, ``first``'s lot screened with its plan stood elsewhere,
    fails nothing on either reading, its steps with room and its lane reaching
    a street, and holds something for a look: a YELLOW. A plan whose colour is
    GREEN but which :func:`flats.ingest.all_holds.passes` refuses is not
    one."""
    if fc.blocked(s) or not (s.drawing or {}).get("fits") or s.signed.colour is not Colour.yellow:
        return False
    if any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return False
    return turned.approach_held(s, lot) is not None


def _grade(s: Any | None, first: Any, lot: Any, by: Any) -> Colour | None:
    """The colour ``s`` may take ``first``'s place at; None where it may not."""
    if s is None or passing_plan._ring(s) == passing_plan._ring(first):
        return None
    if all_holds.passes(s, first, lot, by):
        return Colour.green
    return Colour.yellow if opens(s, first, lot) else None


def _over_cap(s: Any | None) -> bool:
    """Whether ``s`` is RED on the cap itself, where no room was ever kept
    for its steps."""
    return s is not None and any(b.check == fc.CHECK for x in (s.screening, s.signed) for b in x.binds)


def could_be_green(s: Any) -> bool:
    """Whether nothing but what a spot decides stands beside the steps on
    ``s``: another way than the first is worth a whole screen."""
    return all_holds.spot_asks(s.signed) <= all_holds.SPOT_FLAGS | {fc.STAIR_ROOM_FLAG}


def opened(
    lot: Any,
    got: Sequence[Any],
    *,
    by: drive_elsewhere.DriveTry,
    steps: Callable[[], Steps],
    run: Callable[[Any, Any], Any | None],
    fronts: Callable[[Any], Sequence[float]],
    fronting: Callable[[Any], contextlib.AbstractContextManager[Any]],
    courts: Callable[[Any], Sequence[Any]] = lambda s: (),
) -> list[Any]:
    """``got`` -- the lot's finished answers -- with each one RED on its steps
    alone taken from the first way that is GREEN there, else the first that is
    YELLOW (module docstring). ``run``, ``fronts`` and ``fronting`` are
    :func:`flats.ingest.drive_elsewhere.replaced`'s. ``courts`` lists the car
    parks beside the building the ledger offers a plan, in its order."""
    out = list(got)
    if getattr(lot, "drive_try", None) is not None:
        return out
    asking: Steps | None = None
    for i, s in enumerate(out):
        if not held_alone(s):
            continue
        asking = asking or steps()
        if not asking.ground.holds(way_deg(s)):
            continue
        best: tuple[Colour, Any, dict[str, Any]] | None = None
        ways = all_holds.ways(s, fronts(s))
        looks = [(n, way, ()) for n, way in enumerate(ways)]
        looks += [(0, ways[0], tried) for tried in _car_parks(s, courts(s))]
        for n, (way, off, named), tried in looks:
            if all_holds.spent(lot) or (tried and best is not None):
                break
            if n and (not could_be_green(s) or (best is not None and n >= PAST_YELLOW)):
                continue
            # (``end`` without ``every``: neither :mod:`flats.ingest.all_holds`
            # nor the drive's own search looks again after this one.)
            how = dataclasses.replace(
                by, front=off == "front", court=off == "court", every=None, end=lambda at, here: True,
                steps=dataclasses.replace(asking, found=[], wanted=[]),
            )
            # The design as the lot came with it: room kept for the steps of
            # the first spot is not the next one's.
            bare = s.design.model_copy(update={"stairs": None})
            if tried:
                bare = bare.reserving(StairRoom(fixes_tried=tried))

            def once(here: Any, design: Any) -> Any | None:
                how.steps.missed.clear()  # another reading of the lot may hold it
                with contextlib.nullcontext() if named is None else fronting(named):
                    return run(drive_elsewhere.asked(here, how), design)

            design = bare
            answer = once(lot, design)
            colours = [_grade(answer, s, lot, by)]
            room = room_for(how.steps.wanted) if colours[0] is None and _over_cap(answer) else None
            if room is not None:
                design = bare.reserving(room.model_copy(update={"fixes_tried": tried}))
                answer = once(lot, design)
                colours = [_grade(answer, s, lot, by)]
            if colours[0] is None:
                continue
            # A doubtful private drive, with it and without it: each alone too.
            colours += [_grade(once(here, design), s, lot, by) for here in drive_elsewhere._readings(lot)]
            if None in colours:
                continue
            green = all(c is Colour.green for c in colours)
            if not green and answer.signed.colour is Colour.green:
                continue  # GREEN with both readings, held on one alone
            if green or best is None:
                said = {"way": way, "readings": len(colours), **({"fixes_tried": [list(f) for f in tried]} if tried else {})}
                best = (Colour.green if green else Colour.yellow, answer, said)
            if green:
                break
        if best is not None:
            out[i] = _noted(s, *best)
    return out


def _car_parks(s: Any, offered: Sequence[Any]) -> list[tuple[tuple[float, ...], ...]]:
    """For each car park of ``offered`` after the one ``s`` stands beside, those
    to pass over for the fit to take it (:attr:`flats.designs.model.StairRoom.
    fixes_tried`)."""
    if not s.fit.beside or s.fit.court_fix is None:
        return []
    fixes = [tuple(f) for f in offered]
    taken = tuple(s.fit.court_fix)
    if taken not in fixes:
        return []
    left = [tuple(fixes[:k]) for k in range(fixes.index(taken) + 1, len(fixes))][:COURTS_MAX]
    return left if left and last_looks.on() else []


def _noted(first: Any, colour: Colour, answer: Any, said: dict[str, Any]) -> Any:
    facts = dict(answer.foundation or {})
    facts[KEY] = {
        **said,
        "colour": colour.value,
        "first_held": sorted(passing_plan.held(first.signed)),
        "first_over_in": (first.foundation or {}).get("over_by_in"),
        "first_building": passing_plan._ring(first),
        "ruling": RULING,
    }
    on = answer.screened_on
    return dataclasses.replace(
        answer, foundation=facts, lot=drive_elsewhere.asked(answer.lot, None),
        screened_on=None if on is None else drive_elsewhere.asked(on, None),
    )


def _unproven(at: Any, drawn: dict[str, Any]) -> bool:
    """A court's way in where none was proven: the end of the screen reads it
    (:mod:`flats.ingest.court_mouth`), and holds the plan where it finds none."""
    return True


# --- the spot ---------------------------------------------------------------------


def spot_checked(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    *,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
) -> Any:
    """``s``, or, where ``lot`` asks for it, the same plan stood at another
    placement whose doors' steps clear (module docstring), through the whole
    chain again and no worse than ``s`` in anything. Colours nothing: the cap
    is worked on the answer, once, as always."""
    from flats.ingest.wall_openings import stood_elsewhere

    by = getattr(lot, "drive_try", None)
    ask: Steps | None = None if by is None else by.steps
    if ask is None or fitter is None or terrain is None or s.facts is None or not s.drawing:
        return s
    if all_holds.spent(s.lot) or (fc._red(s.screening) and fc._red(s.signed)):
        return s
    if any(b.check.startswith(all_holds.NO_SPOT) for x in (s.screening, s.signed) for b in x.binds):
        return s  # a form of the building the lot does not hold, wherever it stands
    # Read on the lot this pass was handed, as the cap at the end reads it
    # (:func:`flats.ingest.passing_plan.spot_checked`, FOLLOWUPS 310).
    here = dataclasses.replace(s, screened_on=lot)
    read_doors = ask.doors(here, terrain)
    facts: dict[str, Any] = {}

    def doors(at: Any, drawn: dict[str, Any]) -> Any | None:
        """The cap's facts on the plan drawn there; None where its ground
        already fails, or :data:`READ_MAX` have been read."""
        key = repr([drawn.get(k) for k in drive_elsewhere._SPOT])
        if key not in facts:
            if not ask.ground.clears(drawn["building"]):
                facts[key] = None
            elif sum(f is not None for f in facts.values()) >= READ_MAX:
                return None
            else:
                facts[key] = read_doors(dataclasses.replace(at, fit=s.fit, drawing=drawn, screened_on=lot)) or {}
                room = _room_wanted(s, facts[key])
                if room is not None:
                    ask.wanted.append(room)
        return facts[key]

    def clear(at: Any, drawn: dict[str, Any]) -> bool:
        return fc.clear_of(doors(at, drawn))

    def unfailed(at: Any, drawn: dict[str, Any]) -> bool:
        got = doors(at, drawn)
        return bool(got) and not fc.fails_of(got)

    def every(at: Any, drawn: dict[str, Any]) -> bool:
        return ask.clears(dataclasses.replace(at, fit=s.fit, drawing=drawn), lot) and clear(at, drawn)

    def ends_clear(cand: Any) -> bool:
        return all_holds.end_clear(ask.end(cand, lot))

    def ends_unfailed(cand: Any) -> bool:
        read = ask.end(cand, lot)
        return not any(fc._red(x) or x.binds for x in (read.screening, read.signed))

    if drive_elsewhere.stands(s, lot, by) and every(s, s.drawing) and ends_clear(s):
        return s
    # The screen's many forms of one plan (a reading of a road, an easement, a
    # yard) list much the same places: asked again only so often.
    form = (s.fit.beside, *(round(v or 0.0) for v in (s.fit.angle_deg, s.fit.width_ft, s.fit.depth_ft)))
    if ask.missed.count(form) >= MISSES_MAX:
        return s
    free = drive_elsewhere.asked(lot, None)  # a spot for a look need not have its drive stand
    how: dict[str, Any] = {
        "rules": rules, "policy": policy, "relief": relief, "step_deg": step_deg, "roads": roads,
        "side_fed": True, "way_in": court_spot.alley_way_in(s), "verify_max": VERIFY_MAX,
        "swept_max": all_holds.SWEPT_MAX,
    }

    def flattest(spots: Iterable[tuple[Any, dict[str, Any]]]) -> list[tuple[Any, dict[str, Any]]]:
        return sorted(spots, key=lambda spot: ask.ground.risers(spot[1]["building"]))

    def listed(on: Any, side: Callable[[Any, dict[str, Any]], bool]) -> list[tuple[Any, dict[str, Any]]]:
        """Every place the fit lists on ground its doors may clear, once: the
        fewest risers at the worst door first, so the :data:`READ_MAX` read
        are the likeliest, then the fit's own order, nearest the street."""
        found: dict[str, tuple[Any, dict[str, Any]]] = {}

        def noted(at: Any, drawn: dict[str, Any]) -> bool:
            if ask.ground.clears(drawn["building"]) and side(at, drawn):
                found.setdefault(repr([drawn.get(k) for k in drive_elsewhere._SPOT]), (at, drawn))
            return False

        stood_elsewhere(s, free, on, terrain, noted, across=True, **how)
        return flattest(found.values())

    def hopeless(spots: Sequence[tuple[Any, dict[str, Any]]]) -> bool:
        """Whether the steps fail at each of a few of ``spots`` spread over
        them (:data:`SAMPLED`). Never said of a plan that keeps room for its
        steps: there what fails them is the ground at each, and one far down
        the listing may clear (1S111BC01500)."""
        if s.design.stairs is not None and s.design.stairs != StairRoom(fixes_tried=s.design.stairs.fixes_tried):
            return False
        half = SAMPLED // 2
        rest = spots[half:]
        some = [*spots[:half], *(rest[k * len(rest) // half] for k in range(half if rest else 0))]
        return not any(unfailed(at, drawn) for at, drawn in some)

    def stood(spots: list[Any], tier: int) -> Any | None:
        on_lot, keep, take = tiers[tier]
        kept: list[tuple[Any, dict[str, Any]]] = []

        def keeps(at: Any, drawn: dict[str, Any]) -> bool:
            if not keep(at, drawn):
                return False
            kept[:] = [(at, drawn)]  # the one taken is the last kept
            return True

        moved = stood_elsewhere(s, on_lot, fitter, terrain, keeps, take=take, given=spots, **how) if spots else None
        if moved is None:
            return None
        at, drawn = kept[0]
        ask.found.append((form, s.design, tier, at.fit.angle_deg, drawn, how["way_in"]))
        return dataclasses.replace(moved, door_moved=True)

    tiers = ((lot, every, ends_clear), (free, clear, ends_unfailed), (free, unfailed, ends_unfailed))
    known = next((k for k in reversed(ask.found) if k[:2] == (form, s.design)), None)
    if known is not None:
        _, _, tier, angle, drawn, way_in = known
        first, how["way_in"] = how["way_in"], way_in
        moved = stood([(dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=angle)), drawn)], tier)
        if moved is not None:
            return moved
        how["way_in"] = first
    spots = listed(fitter, lambda at, drawn: True)
    if hopeless(spots):
        spots = []
    moved = stood(spots, 0)
    if moved is None:
        other = drive_elsewhere.mirrored(s, fitter)
        if other is not None:
            more = listed(other, lambda at, drawn: drive_elsewhere.clear_of_side(s, lot, drawn))
            if hopeless(more):
                more = []
            moved = stood(more, 0)
            spots = flattest([*spots, *more])
    for tier in (1, 2):
        # As good where it stands: whatever holds it is no step's.
        if moved is None and not tiers[tier][1](s, s.drawing):
            moved = stood(spots, tier)
    if moved is None and s.fit.beside and how["way_in"] is None and last_looks.on():
        # No spot its drive is proven from: one whose steps clear all the same
        # is a YELLOW for its drive, never a RED (FOLLOWUPS 585).
        how["way_in"] = _unproven
        spots = listed(fitter, lambda at, drawn: True)
        if hopeless(spots):
            spots = []
        for tier in (1, 2):
            if moved is None and not tiers[tier][1](s, s.drawing):
                moved = stood(spots, tier)
    if moved is None:
        ask.missed.append(form)
        return s
    return moved


__all__ = ["CHECKS", "KEY", "Ground", "Steps", "could_be_green", "held_alone", "opened", "opens", "spot_checked"]
