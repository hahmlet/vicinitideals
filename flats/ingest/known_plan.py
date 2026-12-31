"""The best plan the lot had in a past release, offered as one more place to
look (FOLLOWUPS 526).

The screen does not read every place a building could stand: it lists the
windows nearest the street and a thinned few of the rest, on a lattice laid
from the ground left to build on. Move that ground a few feet and the lattice
falls elsewhere. Release 31 corrected where the elevation model lies by 4 ft
(:mod:`flats.geom.ground_grid`, FOLLOWUPS 510), and of the lots it took out of
GREEN, 34 had a plan that still passed the whole screen where the last release
drew it, or a few feet over: it was never asked about. Nothing about those lots
got worse, only where the search looked.

So the plans past releases published are kept (:data:`CURRENT`), each lot's
best and of those the newest, and a lot whose finished answer is a worse colour
than its kept plan had is screened again, the whole way, with the building
asked for on that plan's spot, then within :data:`NEAR_FT` of it
(:func:`flats.ingest.stair_slide.on_spot`, as :mod:`flats.ingest.each_reading`
asks for another reading's plan), the same way round, with the same room for
its steps, and with the same street its front where the owner may name it. The
better colour is kept.

A plan that was itself a past release's may stand away from where it was asked
for: a later check moved it. It is asked for where it was drawn, and then where
the plan it came of was, for only that spot may answer every way the lot is
read (1S2E20AB  -08000: 19 ft over, and with a private drive no street the hose
reaches from the first spot alone; FOLLOWUPS 538).

Only where to look is taken from the past, never an answer: the plan is drawn
on today's ground from a window today's fit lists, and every check reads it as
it reads any other. A plan that was GREEN by a mistake since put right fails
the check that put it right. A lot that reads as well as it ever did is not
asked, and costs nothing.

A spot RED on its fire hose is tried once more with the hose measured from
every street the lot touches (FOLLOWUPS 601). Where a private road runs on a
neighbour's land the lot is read with and without its line, and the reading
without it had no hose from that road either, though a truck stands on it as
well: 1S124AC02900, 128 ft from both its private roads and 173 ft from the one.
What passes only that way is YELLOW, never GREEN.

Nor is a plan a person read and called wrong offered again (FOLLOWUPS 530):
what they found wrong may be nothing the screen measures. ``build`` is given
each release's holds and verdicts (:func:`verdicts`), and the newest on the
same drawing decides (:func:`_said_of`): one refused stays out, in whatever
release it was drawn, until a later release's reader calls that drawing right.
A hold taken off its list says nothing by itself, for a rule may have changed
and nobody have looked again.

A plan only HELD, for a question nobody had answered, is no worse than that
question (FOLLOWUPS 538): it is offered as the YELLOW it stood at, and a lot
that stands on it is YELLOW at best, whatever the screen makes of it
(:func:`_capped`). 1S1E01BA  -00102 was RED on its steps with a plan 444 ft off
that passes them, held for a street its lines had missed.

A lot on the list of holds in force when the file is made can be left out of
it whole (``without``): it reads YELLOW by its hold whatever plan is found, and
a plan is offered again once the hold is off and the file made anew.

A reader who finds a place the screen never looked at gives it here the same
way (:data:`FOUND`, one lot a line): 1N1E11CC  -01600 was RED on its fire hose,
205 ft to where it was drawn and 142 ft to another spot in its yards. It is
offered before a past release's plan of no better colour, and is only a place
to look like any other.

``build`` makes the file from the screens' own answers (``lots.parquet`` of
each release), and is run once a release is out. The order the releases are
named in, oldest first, is the order they and their readers count in:

    python -m flats.ingest.known_plan rel31=.../lots.parquet rel32=.../lots.parquet
        --read rel31=c3f603191:flats/config/reader_holds.yaml --read rel31=rel31.N4.verdicts.csv

``due`` lists
the lots whose kept plan had a better colour than a release gives them: the
lots a new file can move.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import dataclasses
import functools
import itertools
import json
import math
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import shapely
import yaml

from flats.designs.model import StairRoom
from flats.fit.rectangle import Orientation, only_orientation
from flats.fit.searches import Work
from flats.geom.edges import bearing_delta
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan
from flats.ingest.reader_holds import FLAG, READER_HOLD
from flats.ingest.widened_street import CHECK as HOSE
from flats.score import flags as flag_plan
from flats.score.screen import Screening, Triage

#: The plans the bridge reads when it is given none (committed).
CURRENT = Path(__file__).resolve().parents[2] / "data" / "flats" / "known_plans" / "known_plans.parquet"
#: Plans a reader found where the screen had not looked, in the same words:
#: ``why`` says who found it and what stopped the screen.
FOUND = Path(__file__).resolve().parents[1] / "config" / "found_plans.jsonl"
#: The row's and the row facts' key.
KEY = "known_plan"
#: How far each way of the spot the building may stand, tried in turn: on it,
#: then a few feet about it (1N135BC01100, 12E29CC04300, 1N2E22BC  -11100: the
#: spot itself lost its ground or its steps' room, and 3 to 4 ft over passes),
#: then further, where corrected ground took the room those steps had
#: (2S123DC00600 stands again within 12 ft, 1S129DB00600 within 40; FOLLOWUPS
#: 535). Each look is the whole screen, so a wider one finds or it does not.
NEAR_FT = (0.0, 4.0, 12.0, 40.0)
#: How far apart two drawings of a building may be and a refusal of the one be
#: the other's too: a plan is looked for :data:`NEAR_FT` each way of its spot,
#: so one offered there could be drawn on the refused one again.
REFUSED_FT = math.hypot(NEAR_FT[-1], NEAR_FT[-1])
#: And for a reader's yes to one to be a yes to the other: the same drawing.
SAME_FT = 0.5
#: How far a front's bearing may have moved between two releases' lot lines
#: and be the same street.
SAME_FRONT_DEG = 5.0
#: What :mod:`flats.ingest.held_plan` ranks a colour.
RANK = {"green": 2, "yellow": 1}
READ = ("TLID", "design", "colour", "fit_orientation", "front_deg", "drawing", "foundation_cap")
COLUMNS = ("TLID", "design", "colour", "way", "front_deg", "building", "room", "release", "asked", "held")
#: What a person said of a plan (:func:`verdicts`), least good first: called it
#: wrong; held its lot, for what the plan alone may not have done; called it
#: right.
WRONG, HELD, RIGHT = "wrong", "held", "right"
SAID = (WRONG, HELD, RIGHT)
#: What nobody settled where the hose reaches only from a doubted road.
DOUBT = "the fire hose reaches it only from a private road on other land, and whether that road is this lot's street is not settled"
#: What of the room a plan kept for its steps is asked for with its spot
#: (:class:`flats.designs.model.StairRoom`): the court's and the flank's, and
#: the court turn fixes it passed over, which set how deep the court is
#: (1S111DD01900), and which side of its aisle the stalls stood on. Its long
#: faces' own strips are the spot's to answer.
ROOM = ("court_ft", "flank_ft", "short_ft", "fixes_tried", "by_wall", "yard_ft")


def of_row(row: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The kept plans of ``row``'s lot, by design."""
    return json.loads(row.get(KEY) or "{}")


def _asked(design: Any, plan: Mapping[str, Any], near: float) -> Any:
    """``design`` asked for within ``near`` feet of ``plan``'s building."""
    ring = shapely.Polygon(plan["building"])
    ring = ring.buffer(near, join_style="mitre") if near else ring
    spot = tuple((float(x), float(y)) for x, y in ring.exterior.coords)
    room = plan.get("room") or {}
    return design.reserving(StairRoom(**room, passes=fc.STAIR_PASSES, spot=spot, spot_any_angle=True))


def _front(plan: Mapping[str, Any], s: Any, others: Callable[[Any], Sequence[float]]) -> float | None:
    """The front ``plan`` faced, where the owner of ``s``'s lot may name it:
    ``s``'s own, or one of the ``others`` on offer. None where the code leaves
    one front, or names it."""
    was, offered = plan.get("front_deg"), others(s)
    if was is None or not offered:
        return None
    return next((f for f in (s.front_deg, *offered) if bearing_delta(float(f), float(was)) <= SAME_FRONT_DEG), None)


def _afresh(lot: Any, work: Work, *way: Any) -> Any:
    """``lot`` with no search held from the screen before, its searching
    counted on ``work``: the looks at its past plan have a share of their own
    (:data:`flats.fit.searches.WORK_MAX`). A lot whose first screen had used up
    its share stood its past plan and could then try no room for the steps and
    no way in, so it failed what it had passed (1N3E36A   -01002, 1S129DB00600:
    YELLOW to RED, and eight GREENs lost, in release 32; FOLLOWUPS 535). ``way``
    is how the plan is asked to stand (:meth:`flats.fit.searches.Searches.afresh`)."""
    second = lot.second and dataclasses.replace(lot.second, searches=lot.second.searches.afresh("past", *way, work=work))
    return dataclasses.replace(lot, second=second, searches=lot.searches.afresh("past", *way, work=work))


def _spots(plan: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """``plan`` where it was drawn, then where it had been asked for."""
    return [plan, {**plan, "building": plan["asked"]}] if plan.get("asked") else [plan]


def _looks(plan: Mapping[str, Any]) -> Iterable[tuple[Mapping[str, Any], float]]:
    """Where ``plan`` is asked for, and within how many feet. One told ``either_way``
    (:func:`shown`) is asked for both ways round on each: which way round a building stands is
    told from the lot's front, and the row asked may have another."""
    if not plan.get("either_way"):
        return itertools.product(_spots(plan), NEAR_FT)
    ways = [Orientation(plan["way"]), *(o for o in Orientation if o is not Orientation(plan["way"]))]
    return [({**plan, "way": way.value}, near) for near in NEAR_FT for way in ways]


def shown(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """The plan a written row shows, as a plan to ask another row of its lot for (the lot
    with a private lane a street: :mod:`flats.ingest.lane_streets`); None where it draws none.
    One with home 1's front door on the street end is asked for with it (:func:`flats.ingest.end_door.asked`):
    with the lane a front too, the search never came to that door (1S110AD01902)."""
    drawing = json.loads(row.get("drawing") or "null") or {}
    if not (drawing.get("building") and drawing.get("fits") and row.get("fit_orientation") and row.get("colour") in RANK):
        return None
    front = row.get("front_deg")
    return {
        "colour": str(row["colour"]), "way": row["fit_orientation"], "front_deg": None if front is None else float(front),
        "building": drawing["building"], "room": _room_of(json.loads(row.get("foundation_cap") or "{}")),
        "release": "this screen", "asked": None, "held": False, "either_way": True,
        "end_door": "end_door" in drawing,
    }


def _on_hose(s: Any) -> bool:
    """Whether the hose is among what ``s`` is RED on."""
    return any(b.check == HOSE for x in (s.screening, s.signed) for b in x.binds)


def _noted(s: Any, plan: Mapping[str, Any], near: float, first: Any) -> Any:
    facts = dict(s.foundation or {})
    facts[KEY] = {"release": plan["release"], "colour": plan["colour"], "near_ft": near,
                  "instead_of": first.signed.colour.value, "room": plan.get("room") or {}}
    if plan["building"] is plan.get("asked"):
        facts[KEY]["asked"] = plan["asked"]
    if plan.get("held"):
        facts[KEY]["held"] = True
        s = _capped(s, plan)
    return dataclasses.replace(s, foundation=facts)


def _capped(s: Any, plan: Mapping[str, Any]) -> Any:
    """``s``, a lot standing on a ``plan`` a person held: YELLOW at best, for
    what they found may be nothing the screen measures."""
    flag = flag_plan.Flag(
        FLAG, flag_plan.LOT, READER_HOLD,
        source=f"the plan is a past release's ({plan['release']}) that a person held and nobody has cleared (FOLLOWUPS 538)",
    )

    def ask(x: Screening) -> Screening:
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if READER_HOLD in x.reasons else (*x.reasons, READER_HOLD),
            flags=(*x.flags, flag),
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def screened(
    lot: Any, designs: Sequence[Any], run: Callable[[Any, Sequence[Any]], Sequence[Any]],
    plans: Mapping[str, Mapping[str, Any]],
    *,
    fronts: Callable[[Any, Any], Sequence[float]],
    fronting: Callable[[float], contextlib.AbstractContextManager[Any]],
    every_street: Callable[[Any], Any | None] = lambda lot: None,
) -> list[Any]:
    """``run(lot, designs)``, each answer of a worse colour than its design's
    plan in ``plans`` had put beside the screen of the lot at that plan's spot,
    and the first of the better colour kept (module docstring). ``fronts`` lists
    the other streets an owner could name an answer's front, and ``fronting``
    screens with one named (:func:`flats.ingest.quadfit._fronts_on_offer`,
    :func:`flats.ingest.quadfit._front_taken`). ``every_street`` is the lot
    with its hose from every street it touches, None where it already is
    (:func:`flats.ingest.quadfit.hose_from_every_street`)."""
    out, reached = [], every_street(lot)
    for design, s in zip(designs, run(lot, designs), strict=True):
        plan, first, work = plans.get(design.key), s, Work()
        for spot, near in _looks(plan) if plan is not None else ():
            if held_plan.rank(s) >= RANK.get(plan["colour"], 0):
                break
            front = _front(plan, first, lambda one: fronts(lot, one))
            named = contextlib.nullcontext() if front is None else fronting(front)
            with only_orientation(Orientation(spot["way"])), named:
                here, asked = _afresh(lot, work, spot["way"], front), _asked(design, spot, near)
                if plan.get("end_door"):
                    from flats.ingest import end_door  # it reads this module

                    other = end_door.asked(here, asked, lambda at, one: run(at, [one])[0])
                    if other is None:
                        continue
                else:
                    (other,) = run(here, [asked])
                if reached is not None and not held_plan.rank(s) and not held_plan.rank(other) and _on_hose(other):
                    (there,) = run(_afresh(reached, work, spot["way"], front, HOSE), [_asked(design, spot, near)])
                    other = held_plan.held_over(there, other, DOUBT)
            if held_plan.rank(other) > held_plan.rank(s):
                s = _noted(other, spot, near, first)
        for key, ways in work.on_steps.items():
            lot.searches.work.on_steps.setdefault(key, set()).update(ways)
        out.append(s)
    return out


def _room_of(cap: Mapping[str, Any]) -> dict[str, Any]:
    """The room (:data:`ROOM`) a plan whose steps read ``cap`` stood with: what
    it kept, and the depth it left behind the building, which a plan a search
    stood elsewhere no longer says it kept (21E34DA00801: 8 ft, and its steps
    land on a court 5 ft back). A plan that was itself a past release's stands
    with the room it was asked for with, which its steps do not say either
    (1S117CB02300: 4.42 ft of flank). One slid over its court (:func:`flats.
    ingest.end_spot.slid`) stands only with the strip it kept, which its steps
    say only where they moved it."""
    steps = cap.get("stair_room") or {}
    kept = steps.get("kept") or {}
    room = {**((cap.get(KEY) or {}).get("room") or {}), **{k: kept[k] for k in ROOM if kept.get(k)}}
    strip = (cap.get("end_spot") or {}).get("yard_ft")
    if strip:
        room["yard_ft"] = strip
    behind = max(room.get("court_ft", 0.0), steps.get("standoff_ft") or 0.0)
    return {**room, "court_ft": behind} if behind else room


def _text(where: str) -> str:
    """The file at ``where``, or, written ``REV:PATH``, as this repository had
    it then: the holds are taken off their file once a release settles them."""
    if Path(where).exists():
        return Path(where).read_text(encoding="utf-8-sig")
    root = Path(__file__).resolve().parents[2]
    return subprocess.run(["git", "-C", str(root), "show", where], check=True, capture_output=True).stdout.decode("utf-8")


def verdicts(where: str) -> dict[str, str]:
    """What the file at ``where`` (:func:`_text`) says of the plans a person
    read, by lot (:data:`SAID`). A list of holds
    (``flats/config/reader_holds.yaml``, or a ``.tsv`` with the lot first)
    holds every lot on it. Of a reader's verdicts (``.csv``: ``tlid``,
    ``transition``, ``verdict``) only those on a GREEN count: a wrong RED or
    YELLOW is no fault of the plan's, a right one no praise, and one they could
    not tell says neither."""
    text = _text(where)
    said: dict[str, str] = {}
    if where.endswith(".csv"):
        for row in csv.DictReader(text.splitlines()):
            if row["verdict"] in (RIGHT, WRONG) and row["transition"].upper().endswith("GREEN"):
                lot = row["tlid"].rstrip()
                said[lot] = _worse(row["verdict"], said.get(lot, RIGHT))
    elif where.endswith(".tsv"):
        said = {line.split("\t")[0].rstrip(): HELD for line in text.splitlines() if line.strip()}
    else:
        said = {str(tlid).rstrip(): HELD for tlid in yaml.safe_load(text)["lots"] or ()}
    return said


def _worse(*said: str) -> str:
    """The least good of what was ``said``."""
    return min(said, key=SAID.index)


def _apart(a: Sequence[Any], b: Sequence[Any]) -> float:
    """How far apart two drawn buildings stand, by their corners."""
    return float(shapely.hausdorff_distance(shapely.MultiPoint(a), shapely.MultiPoint(b)))


def _said_of(building: Sequence[Any], read: Sequence[tuple[Sequence[Any] | None, str]]) -> str:
    """What stands of a plan drawn at ``building`` (:data:`SAID`), by the lot's
    drawings its readers ``read``, oldest first, and what they said of each:
    the newest that speaks of this one decides, and none, that it may be
    offered. A lot still held is not a plan called wrong before it cleared. A
    refusal or a hold with no drawing left to compare is of every plan."""
    held = False
    for ring, said in reversed(read):
        if _apart(building, ring) <= (SAME_FT if said == RIGHT else REFUSED_FT) if ring is not None else said != RIGHT:
            if said != HELD:
                return HELD if held and said == RIGHT else said
            held = True
    return HELD if held else RIGHT


def _newest_best(plans: Sequence[tuple[Any, ...]]) -> tuple[Any, ...] | None:
    """Of ``plans``, oldest first, the best colour's newest, one nobody holds
    before one of its colour somebody does."""
    return max(enumerate(plans), key=lambda at: (RANK[at[1][2]], not at[1][-1], at[0]), default=(0, None))[1]


def _best(
    frames: Iterable[tuple[str, Any]], said: Mapping[str, Mapping[str, str]] | None = None,
    shown: Iterable[str] = (),
) -> dict[tuple[str, str], tuple[Any, ...]]:
    """Each lot and design's best plan of ``frames`` (release, answers), of
    those as good the newest, that its readers' verdicts (``said``: release,
    lot, :data:`SAID`) leave to offer (:func:`_said_of`). The plans of a
    release in ``shown`` are what its readers read, and not offered."""
    said, shown = said or {}, set(shown)
    read_of = {lot for by_lot in said.values() for lot in by_lot}
    best: dict[tuple[str, str], tuple[Any, ...]] = {}
    #: Of the lots anybody read: every plan, and every drawing read.
    plans: dict[tuple[str, str], list[tuple[Any, ...]]] = {}
    read: dict[tuple[str, str], list[tuple[Any, str]]] = {}
    unseen: dict[str, dict[str, str]] = {name: dict(by_lot) for name, by_lot in said.items()}
    for release, frame in frames:
        for tlid, design, colour, way, front, drawing, cap in frame.itertuples(index=False):
            key, lot = (tlid, design), tlid.rstrip()
            rank = RANK.get(colour, 0)
            held = best.get(key)
            drawn = isinstance(drawing, str) and isinstance(way, str)  # a null is a float off a parquet column
            judged = lot in read_of
            if not rank or not drawn or (not judged and (release in shown or (held is not None and RANK[held[2]] > rank))):
                continue
            plan = json.loads(drawing) or {}
            if not (plan.get("building") and plan.get("fits")):
                continue
            if judged and lot in said.get(release, {}):
                read.setdefault(key, []).append((plan["building"], said[release][lot]))
                unseen[release].pop(lot, None)
            if release in shown:
                continue
            steps = json.loads(cap) if isinstance(cap, str) else {}
            past = steps.get(KEY)
            asked = None
            if past is not None:
                # The plan it was given: the best there was.
                given = _newest_best(plans.get(key, ())) if judged else held
                if "room" not in past:  # release 32's did not say (FOLLOWUPS 530)
                    past["room"] = json.loads(given[6]) if given else {}
                asked = past.get("asked") or (json.loads(given[5]) if given and given[7] == past["release"] else None)
                if asked is not None and _apart(asked, plan["building"]) <= SAME_FT:
                    asked = None
            room = json.dumps(_room_of(steps))
            asked = asked and json.dumps(asked)
            kept = (tlid, design, colour, way, front, json.dumps(plan["building"]), room, release, asked, False)
            if judged:
                plans.setdefault(key, []).append(kept)
            else:
                best[key] = kept
        # A plan refused that the release's answers no longer draw: which one
        # it was cannot be said, so it is every one there was.
        for lot, what in unseen.get(release, {}).items():
            for key in plans if what != RIGHT else ():
                if key[0].rstrip() == lot:
                    read.setdefault(key, []).append((None, what))
    for key, some in plans.items():
        of = functools.partial(_said_of, read=read.get(key, ()))
        stands = [(p, of(json.loads(p[5]))) for p in some]
        # Nor is a spot asked for that they said worse of than of the plan.
        stands = [
            ((*p[:8], None, p[9]), what) if p[8] and _worse(of(json.loads(p[8])), what) != what else (p, what)
            for p, what in stands
        ]
        left = [(*p[:2], "yellow", *p[3:-1], True) if what == HELD else p for p, what in stands if what != WRONG]
        if left:
            best[key] = _newest_best(left)
    return best


def _read(path: Path) -> Any:
    import pandas as pd

    kept = [("colour", "in", list(RANK))]
    return pd.read_parquet(path, columns=list(READ), filters=kept)


def build(
    releases: Sequence[tuple[str, Path]], out: Path, read: Sequence[tuple[str, str]] = (), shown: Sequence[str] = (),
    without: Sequence[str] = (),
) -> int:
    """Write each lot's best plan of ``releases`` (name, ``lots.parquet``,
    oldest first) to ``out``, less those a person called wrong and with those
    they held marked so (``read``: release, file of :func:`verdicts`), and with
    none of the releases named in ``shown`` or of the lots held on a list in
    ``without`` (as :func:`verdicts` reads one); how many there are. Of one
    release's files the worst any says stands."""
    import pandas as pd

    said: dict[str, dict[str, str]] = {}
    names = {name for name, _ in releases}
    for name in (*(name for name, _ in read), *shown):
        if name not in names:
            raise ValueError(f"{name!r} is read, and no release given")
    for name, where in read:
        of = said.setdefault(name, {})
        for lot, what in verdicts(where).items():
            of[lot] = _worse(what, of.get(lot, RIGHT))
    best = _best(((name, _read(path)) for name, path in releases), said, shown)
    barred = {lot for where in without for lot, what in verdicts(where).items() if what != RIGHT}
    frame = pd.DataFrame([best[k] for k in sorted(best) if k[0].rstrip() not in barred], columns=list(COLUMNS))
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out, index=False, compression="zstd")
    return len(frame)


def read(path: Path) -> dict[str, dict[str, dict[str, Any]]]:
    """The kept plans by lot, then by design."""
    import pandas as pd

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for tlid, design, *plan in pd.read_parquet(path)[list(COLUMNS)].itertuples(index=False):
        kept = dict(zip(COLUMNS[2:], plan, strict=True))
        front = kept["front_deg"]
        out.setdefault(tlid, {})[design] = {
            **kept, "building": json.loads(kept["building"]), "room": json.loads(kept["room"]),
            "front_deg": None if front is None or math.isnan(front) else float(front), "held": bool(kept["held"]),
            "asked": json.loads(kept["asked"]) if isinstance(kept["asked"], str) else None,
        }
    return out


def found(path: Path = FOUND) -> dict[str, dict[str, dict[str, Any]]]:
    """The plans readers found (:data:`FOUND`), as :func:`read` gives a
    release's."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            plan = {"front_deg": None, "room": {}, "held": False, "asked": None, **json.loads(line)}
            tlid, design, _ = plan.pop("tlid"), plan.pop("design"), plan.pop("why")
            if out.setdefault(tlid, {}).setdefault(design, plan) is not plan:
                raise ValueError(f"{path}: {tlid} {design} is given twice")
    return out


def with_plans(rows: Sequence[dict[str, Any]], path: Path | None) -> int:
    """Each row's kept plans put on it under :data:`KEY`; how many have any.
    Put on after the rows' marks are written (:func:`flats.ingest.batch.
    write_row_marks`): a plan is where to look on a lot that reads worse, not
    something measured of the lot, and :func:`due` lists what it can move."""
    plans = read(path) if path is not None else {}
    for tlid, designs in found().items() if path is not None else ():
        mine = plans.setdefault(tlid, {})
        for design, plan in designs.items():
            if RANK[plan["colour"]] >= RANK.get(mine.get(design, {}).get("colour"), 0):
                mine[design] = plan
    held = 0
    for row in rows:
        mine = plans.get(str(row["TLID"]))
        if mine:
            row[KEY] = json.dumps(mine, sort_keys=True)
            held += 1
    return held


def due(path: Path, answers: Path) -> list[str]:
    """The lots whose kept plan in ``path`` had a better colour than the
    release ``answers`` (its ``lots.parquet``) gives them."""
    now = {(t, d): RANK[c] for t, d, c, *_ in _read(answers).itertuples(index=False)}
    return sorted({
        tlid for tlid, designs in read(path).items() for design, plan in designs.items()
        if RANK[plan["colour"]] > now.get((tlid, design), 0)
    })


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The past releases' best plans, as places to look (FOLLOWUPS 526).")
    ap.add_argument("releases", nargs="*", metavar="NAME=LOTS_PARQUET", help="oldest first; without any, only --due")
    ap.add_argument("--read", action="append", default=[], metavar="NAME=FILE",
                    help="a release's reader holds (.yaml, .tsv, or REV:PATH in git) or verdicts (.csv)")
    ap.add_argument("--shown", action="append", default=[], metavar="NAME",
                    help="a release named for what its readers read, whose plans are not offered")
    ap.add_argument("--without", action="append", default=[], metavar="FILE",
                    help="a list of holds in force, whose lots are offered no plan")
    ap.add_argument("--out", type=Path, default=CURRENT)
    ap.add_argument("--due", type=Path, metavar="LOTS_PARQUET", help="print the lots the plans can lift there")
    args = ap.parse_args(argv)
    if args.releases:
        named = [(name, Path(path)) for name, _, path in (r.partition("=") for r in args.releases)]
        said = [(name, where) for name, _, where in (r.partition("=") for r in args.read)]
        print(f"{build(named, args.out, said, args.shown, args.without):,} plans in {args.out}", file=sys.stderr)
    if args.due:
        print("\n".join(due(args.out, args.due)))
    return 0


__all__ = ["CURRENT", "FOUND", "KEY", "NEAR_FT", "build", "due", "found", "of_row", "read", "screened", "verdicts", "with_plans"]

if __name__ == "__main__":
    raise SystemExit(main())
