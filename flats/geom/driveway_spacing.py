"""Driveway spacing from intersections and along busy streets (FOLLOWUPS 169).

Many codes hold a new driveway back from street intersections, and space
driveways along collectors and arterials, by the street's class: Tigard
18.920.030.I wants 150 ft from a collector or arterial intersection and 600 ft
between driveways and streets along an arterial; Tualatin Table 75-1 200 ft
from an arterial or collector intersection; Clackamas County 100 ft from an
arterial. The blind read of 2026-11-09 (fg-rate-B, lot 2S110DB01500) found a
Tigard GREEN whose only frontage is Highway 99W, 270 ft from Naeve St: no new
driveway can go in.

The rules, figures as printed and their stored lines, are in
``flats/config/driveway_spacing.yaml`` (that file's header says how a lot is
answered). This module reads them, and answers each lot one of three ways:

* :data:`CLEAR` -- some street frontage has a stretch where an apron meets
  every rule, with the cross street's half right-of-way taken off where the
  code measures from its right-of-way line and every unread cross street
  taken as the strictest class;
* :data:`BLOCKED` -- every frontage is a street whose rule spaces the
  driveway from existing driveways (no map holds them) or is measured short
  of a rule at every placement, centreline to centreline;
* :data:`UNREAD` -- anything else: a frontage whose class no map reads, a
  geometry the intersections cannot be found on, or a placement between the
  two bounds.

Only CLEAR leaves the lot alone. BLOCKED is YELLOW with a flag, never GREEN
and never RED on this ground alone, whether or not a driveway is there today
(:data:`~flats.score.screen.DRIVEWAY_SPACING_BLOCKED`; Steph 2026-11-09,
rulings.yaml ``2026-11-09-busy-road-driveway-spacing-yellow``: "Yellow with flag", call the city or ODOT about
access). UNREAD is YELLOW too
(:data:`~flats.score.screen.DRIVEWAY_SPACING_UNREAD`).

**Street class.** The frontage street's class is read off the jurisdiction's
TSP map along each frontage edge (the busiest reading wins); a cross street's
off a short line laid beside it just past the intersection. On a map matched
by position that draws only some streets, a street with no TSP line abreast
takes the entry's ``unlisted`` class only where Metro types it a local street
and OpenStreetMap calls it residential, as every other reader of these maps
does (Steph 2026-10-09, "yes, when both agree"); otherwise it is unread.

The maps a rule reads that no other rule does (Clackamas County's road
inventory, Tualatin's street classification) are :data:`SPACING_MAPS`, loaded
apart from :data:`flats.geom.street_class.CLASS_MAPS` so that no corner-lot,
dedication or ``local_street`` reading moves with them.

**Industrial streets.** Canby's code spaces driveways on an industrial street
as on a busy one (cmc.16.10.070 L263), but no map classes a street
industrial. (Cornelius's TSP figure does, so its entry holds none.) Where an entry holds ``industrial_streets``, a
street the map reads as neither collector nor arterial is held unread
wherever it may be industrial: any of its lines (by name) within
``reach_ft`` of an industrial district on the city's zoning map
(:class:`IndustrialReach`; coordinator 2026-11-10, never a false GREEN).

**Private roads.** Where an entry holds ``private_roads``, its code reaches
only a driveway cut into the public right-of-way (Portland: TRN-10.40 is the
permit rule of PCC 17.28.110 B). A frontage on a Metro private road or drive
(RLIS 1700 / 1800 at every sample point, and no TSP line on it;
:func:`chain_private`) is clear: the pod's driveway there is off private
land. D.6's lowest class is chosen among the public frontages only, and the
private frontage stays open beside them. A private road meeting a public
street beside a lot is still a corner there (rulings.yaml
``2026-12-07-private-road-frontage-no-public-cut``, coordinator call;
``2026-12-05-private-drive-is-a-corner``). Elsewhere such a frontage stays
unread, as any the map does not class.

**Private roads read as streets** (an entry's ``private_class``; FOLLOWUPS
247(c), lane unread-drive-2, rulings.yaml
``2026-12-13-private-road-frontage-read-local``). Elsewhere a private road is
a street for where the parking goes (Steph 2026-09-30, ``2026-09-30-
private-roads``), and the driveway spacing is a rule about where the
driveway goes. A frontage on one (:func:`chain_private`) is read as the
entry's lowest class, the only class a street its TSP map does not draw as a
public street can take (Tigard's map already reads PRIVATE as local), and
spaced from every junction in reach as any frontage of that class: nothing
is cleared that the code's local figures would not clear. Never with
``private_roads``.

A private road or drive MEETING the frontage street is a corner
(``2026-12-05-private-drive-is-a-corner``); where neither the row nor the
taxlot fabric measures its width, it is taken as 20 ft wide
(:data:`PRIVATE_CROSS_HALF_FT`; Steph 2026-12-07,
``2026-12-07-private-drive-corner-20-ft``), in every entry, in place of the
40 ft public-street default.

**Rules the screen cannot weigh** (FOLLOWUPS 178). A class under an entry's
``unread`` holds every frontage on it unread: its code states a rule nothing
measures there (Gresham's arterial queue length, PWS 6.03; Fairview's
collector and arterial spacing, left to a TSP not held; Sherwood's
Neighborhood Route queues). An intersection rule's ``unread_cross`` names the
cross classes beside which the code adds such a rule (Sherwood's standing
queues at a Neighborhood Route, collector or arterial; Fairview's controlled
intersections): a driveway within :data:`UNREAD_CROSS_REACH_FT` of one, by the
rule's basis, is never shown clear, and never fails on that ground alone.

**Every corner held** (an entry's ``corner_unread``). Fairview sends a
driveway near a controlled intersection (four-way stop or signal) to a TSP
not held, and stop signs are not mapped; Steph ruled every corner lot held,
not only corners by a busier street (rulings.yaml
``2026-11-14-fairview-hold-every-corner``). A lot with two street directions
(a corner, or one street bending: either may be one) is never shown clear
there, and never fails on that ground alone.

**Two figures by a condition** (an intersection rule's ``fail_figure_ft``).
Portland's TRN-10.40 Table 1 prints a District Collector's and a Major City
Traffic street's separation twice, for a signalized and an unsignalized
intersection. An entry's ``signals`` maps settle it (:class:`SignalPoints`: a
signal within :data:`SIGNAL_REACH_FT`, the signalized figure; none, the
unsignalized, but only where the maps cover whoever would run a signal
there: inside the ``covered`` area by more than the reach, and, by a state
route, only with the state's own signal map loaded). Where it is not
settled a pass clears the larger, a miss is short of the smaller, and
between them the frontage is unread.

**The top of a "T"** (an entry's ``t_intersection``; TRN-10.40 D.1). A
driveway may sit at the top of a "T" of two Local Service streets, aligned
with the opposing street and out of the legal crosswalk, in place of that
intersection's separation: the apron inside the window :func:`t_top_half`
measures off the stem's recorded pavement width, every other intersection's
separation still met. Unmeasured, the relief is not taken.

**The code's class for an undrawn street** (``unlisted_default``). Portland's
TSP classes every street it does not class higher Local Service, so a street
its map leaves out is Local Service where Metro types it a public local
street, without OpenStreetMap's agreement
(:attr:`flats.geom.street_class.ClassSpec.unlisted_osm`).

**Only the lowest-classified frontage** (an entry's ``lowest_only``; Portland
TRN-10.40 D.6, FOLLOWUPS 227). On a lot with more than one street frontage
the driveway may use only the street of the lowest class, so the lot is
answered on those frontages alone (:func:`lowest_frontages`): a busier
frontage that clears does not clear the lot. Where a frontage is unread and
no read frontage is of the lowest rank there is, which street is lowest is
not known, and the lot is unread.
**A zone's own corner relief** (an entry's ``zone_relief``). Beaverton's
plex zones replace the Engineering Design Manual's corner clearance with
BDC Table 60.05.60.2 S12's "as close as 3 or 6 feet from property lines"
(FOLLOWUPS 201 item 3). On a lot in one of the relief's ``zones`` its own
``from_intersections`` stand in for the entry's (:meth:`SpacingRules.for_zone`);
barred and unread classes stay as the entry holds them. A zone's code may
also be the stricter one: Cornelius's A-2, C-2, CR, GMU, LI and M-1 hold an
entrance 100 ft from every intersection, local streets included (CMC 18.35
Internal Access; FOLLOWUPS 201 hunt, 2026-12-05).
**County roads inside a city** (an entry's ``county_roads``; Canby,
FOLLOWUPS 247(c), coordinator 2026-12-05). A county road inside a city is
still a right-of-way under the county's jurisdiction, whose standards and
Entrance Permit reach a new driveway onto it. Where the county's inventory
map draws a frontage's street, that frontage is also read by the county
entry's rules (``rules_of``) off the county map, and takes the stricter
answer of the two (blocked over unread over clear); a frontage the county
map draws but cannot class is unread.
**Street ends** (an entry's ``street_end``; FOLLOWUPS 246, coordinator
2026-12-05). No code read measures driveway spacing from a street end: each
measures from an intersection (its corner, right-of-way lines or curb) or
from another access, as the entry's ``street_end`` quotes. A frontage on the
lot line a public street ends against (a cul-de-sac bulb, a stub) sits beside
no street to class, so it is read by the street that ends there (its stem):
the stem's class, and every junction the stem or anything else reaches near
the frontage, held from it by the class's figure as the code measures it
(:func:`end_reading`, :func:`end_answer`). Clear only where every junction
lies farther than the figure plus its basis; anything short, unread (never
blocked: the straight-line distance is not the code's). An entry without
``street_end`` leaves such a frontage unread.
**A zone's own barred streets** (an entry's ``zone_bar``). Beaverton BDC
60.55.35.3.E allows no vehicular access onto a Cooper Mountain Neighborhood
Route between intersections 350 feet apart or less, and one access per 350
feet beyond; no map holds the accesses already there, so on a lot in one of
the bar's ``zones`` the bar's ``frontage`` classes are barred on top of the
entry's (:meth:`SpacingRules.for_zone`).
"""

from __future__ import annotations

import functools
import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import yaml

from flats import kept
from flats.geom import block_corner, busy_fronts, house_drives, own_line
from flats.geom.corridor import FRONT_REACH_FT
from flats.geom.corner_rank import Classed
from flats.geom.cross_alley import alley_half_width
from flats.geom.durham_apron import (
    _PARALLEL_TOL_DEG,
    CURB_RETURN_ALLOWANCE_FT,
    DEFAULT_CROSS_STREET_HALF_ROW_FT,
    StreetNetwork,
    _bearing,
    _best_clearance_with_allowances,
    chain_junctions,
    frontage_chains,
)
from flats.geom.edges import Edge, EdgeClass, bearing_deg, bearing_delta
from flats.geom.one_class_around import rank_around
from flats.geom.spacing_spot import agreed_rank, clears, edges_to_try, half_width, open_stretch
from flats.geom.street_class import (
    CLASS_MAPS,
    ClassMap,
    ClassSpec,
    as_drawn,
    edge_rank,
    street_key,
)

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "driveway_spacing.yaml"

CLEAR = "clear"
BLOCKED = "blocked"
UNREAD = "unread"

#: The apron a pass is proved for: not a code figure. Two-way driveway
#: minimums here run 15 to 24 ft; 20 ft (cut to the frontage where shorter,
#: a flag lot's pole) is the conservative middle the screen draws its drive at.
PASS_APRON_FT = 20.0
#: Kept off each end of a frontage on the pass bound (Tualatin 75.020(4)(c)'s
#: 5 ft from the property line; elsewhere conservative).
PASS_INSET_FT = 5.0
#: A drive crosses the frontage whose line it lies this near, feet: the lot's
#: lines are what it was drawn to, so only drafting parts them.
SPOT_LINE_FT = 2.0
#: A cross street's class is read on a line laid from this far along it from
#: the intersection ...
CROSS_FROM_FT = 20.0
#: ... to this far, ...
CROSS_TO_FT = 60.0
#: ... this far off its centreline (inside a lot-line reach).
CROSS_OFFSET_FT = 12.0
#: Shortest frontage edge whose class is read.
MIN_READ_EDGE_FT = 10.0
#: The rounded corner between two frontages: at most this much line at a
#: frontage's end where another frontage meets it (rel16 Multnomah read,
#: finding 4). Its chords lie between the two streets' directions, so their
#: sample points can read neither street or both; not a code figure.
CORNER_PIECE_FT = 20.0
#: A corner chord turns at least this far off its frontage's run (the
#: frontage's longest line); a line running on straight is the street itself,
#: and an unread one leaves the frontage unread. Not a code figure.
CORNER_TURN_DEG = 15.0
#: The rounded corner where two differently named streets join
#: (:func:`named_corners`) runs longer than :data:`CORNER_PIECE_FT`: a square
#: corner's curve of 30 ft radius is 47 ft of line. Past this much the line is
#: a street that bends and is renamed, not a corner. Not a code figure.
NAMED_CORNER_FT = 50.0
#: How far, by an intersection rule's basis, a cross street of an
#: ``unread_cross`` class holds a driveway unread: not a code figure. The
#: codes that ask it (a standing queue, a controlled intersection's TSP
#: spacing) print no distance; 150 ft is six queued cars, the conservative
#: reach a corner lot's driveway is judged against (FOLLOWUPS 178).
UNREAD_CROSS_REACH_FT = 150.0

#: Signals within this of an intersection's point make it signalized: not a
#: code figure. PBOT's signals sit on the street node (within 1 ft of both
#: streets' TSP lines at every one of 145 checked, 2026-11-29); Metro's node
#: may stand a few feet off, and a nearer signal only makes the reading
#: stricter.
SIGNAL_REACH_FT = 50.0
#: How far into the stem of a "T" its pavement width is read, past the
#: through street's curb return: not a code figure.
T_STEM_READ_FT = 50.0
#: A stem's centreline may stray this far onto the lot's side of the
#: junction and still be a stem on the far side; the through street's
#: centreline is looked for this far either side of a point on it.
T_SIDE_TOL_FT = 3.0
#: The through street must run on at least this far both ways past the stem
#: (else the junction is a bend or an end, not a "T").
T_THROUGH_FT = 40.0
#: The stem must meet the frontage street within this of square.
T_SQUARE_DEG = 20.0
#: A cross street meeting the frontage street past the end of the lot's own
#: frontage is measured off the lot (:func:`lot_half_width`) only where the
#: lot stops at least this far from its centreline: half of a 30 ft
#: right-of-way, narrower than any public street. A lot line nearer than
#: that may be drawn into the road, and the cross street keeps the width the
#: row holds. Not a code figure (driveway-unread-2, 2026-12-05).
LOT_HALF_FLOOR_FT = 15.0
#: How far along a crossing line, from the junction, it is probed for
#: running into the lot's side of the frontage street
#: (:func:`cross_abuts_lot`). Not a code figure.
CROSS_ABUT_PROBE_FT = 30.0
#: Where along a cross street (from the junction, each way) its
#: right-of-way is read off the taxlot fabric (:func:`fabric_half_width`):
#: past the corner, where the lots either side of it stand square to it.
#: Not code figures.
CROSS_ROW_AT_FT: tuple[float, ...] = (40.0, 60.0, 80.0)
#: How far a ray looks out from the cross street's centreline for a lot:
#: half of a 200 ft right-of-way, past any street in the region.
CROSS_ROW_RAY_FT = 100.0
#: A lot this near the centreline is drawn into the road (a deed to the
#: centre line, an overlap): the cross street is then not measured at all.
CROSS_ROW_NEAR_FT = 10.0
#: Places (rays both ways) that must find a lot on each side for the cross
#: street to be read.
CROSS_ROW_MIN_READ = 2
#: A fabric reading narrower than this (half of a 40 ft right-of-way) is not
#: trusted: a lane, a private drive's own tract, or lots drawn up to a
#: centreline set off the middle. The cross street then keeps the width the
#: row holds. Not a code figure.
CROSS_ROW_MIN_HALF_FT = 20.0
#: The line followed along the lot's own block (:func:`own_side_half`) runs
#: this far inside its lots. Not a code figure.
OWN_SIDE_IN_FT = 5.0
#: Ground no lot covers shorter than this along that line is drafting.
OWN_SIDE_SLIVER_FT = 0.5
#: A private road or drive (RLIS 1700 / 1800) meeting the frontage street
#: whose width nothing measures is taken as 20 ft wide (10 ft each side of
#: its centreline), where the 40 ft public-street default stood. Steph
#: 2026-12-07 (rulings.yaml 2026-12-07-private-drive-corner-20-ft): "assume
#: 20 ft". A width the row names or the taxlot fabric reads wins.
PRIVATE_CROSS_HALF_FT = 10.0

#: A frontage line no street centreline runs beside (a cul-de-sac bulb's
#: chords, the lot line a stub street ends on) is read as at a public
#: street's dead end only where that end lies within this of the line (the
#: largest bulb s4 fits is 80 ft in radius; driveway-street-end, 2026-12-05).
#: Not a code figure.
END_NEAR_FT = 100.0
#: ... and every such line of the frontage lies within this of the end, so a
#: frontage running on along a street the file does not hold is not read as
#: at the end. Not a code figure.
END_SPAN_FT = 150.0
#: The straight run from the end to each such line may cross a private lot
#: (or the subject lot) for no more than this (s4's WIDE_ROAD_CROSS_MIN_FT):
#: the end opens onto the lot over the street's own land.
END_OPEN_CROSS_FT = 5.0
#: Another end of a street of the same name this near, over open ground,
#: is the same street drawn with a gap: neither is read as an end. Not a
#: code figure.
END_GAP_FT = 300.0
#: The dead-end street is followed back from its end at most this far
#: looking for its first intersection: past every reach the rules ask.
END_WALK_FT = 1000.0

#: The curve-aware "beside" reading (:func:`curve_rank`; FOLLOWUPS 247(c),
#: lane drive-unread-3). A lot line no centreline runs beside point by point
#: (a chord across a curving street, whose bearing differs from the street's
#: at its ends by more than the parallel tolerance) is read off the one
#: street that runs along the WHOLE of it: at every sample point (the middle
#: 80 % of the line) within :data:`CURVE_REACH_FT`, its foot inside that
#: street (never past an end), on the side away from the lot, with nothing
#: else nearer. These are the screen's own figures, not a code's.
#: The offset limit: the reach the point-by-point reading already uses.
CURVE_REACH_FT = FRONT_REACH_FT
#: The street's chord between the feet of the first and last sample points
#: lies within this of the lot line's bearing (a curve concentric with the
#: lot line gives 0).
CURVE_CHORD_DEG = 20.0
#: The street's own bearing at any foot within this of the lot line's: a
#: curve, not a street meeting the line square on.
CURVE_TURN_DEG = 45.0
#: The offset from the lot line to the street varies by no more than this
#: over the sample points (a chord's sag off a 100 ft radius over 100 ft is
#: 12.5 ft).
CURVE_SPREAD_FT = 15.0
#: The stretch of street between the first and last feet is this share of
#: the lot line between its first and last sample points, or more, and no
#: more than :data:`CURVE_SPAN_MAX` of it: a street running along the line,
#: not a stub whose end every point falls on.
CURVE_SPAN_MIN = 0.5
CURVE_SPAN_MAX = 2.0
#: A foot this close to a street's drawn end is at the end.
CURVE_END_FT = 1.0
#: The line from a sample point to its foot may cross no more of the lot
#: than this (the street is outside the lot, not across it).
CURVE_LOT_CROSS_FT = 1.0
#: Same-named centrelines this far beyond :data:`CURVE_REACH_FT` are merged
#: with the ones in reach, so a street split at a node is read as one.
CURVE_MERGE_FT = 60.0

#: The divided-street reading (:func:`divided_reading`; lane drive-unread-3).
#: Metro draws a divided street (a median, a MAX line between) as two
#: one-way centrelines of one name; a city's TSP map may draw it as one line
#: down the middle, beyond :data:`~flats.geom.corridor.COINCIDE_FT` of the
#: near carriageway the lot line fronts. The middle line is read where, at
#: every sample point, it lies strictly between that carriageway and the
#: same-named far one, both running beside the point, the two no more than
#: this apart. A screen figure, not a code's.
DIVIDED_GAP_FT = 120.0

#: The reading of a lot line that runs on past the end of the street it is
#: beside (:func:`end_run`; lane drive-spacing-unread, 2026-12-19). At least
#: this many of the line's sample points (of
#: :data:`~flats.geom.corridor.SAMPLES`, nine) must be beside the street:
#: more than half, as :data:`~flats.geom.corridor.MIN_SHARE` asks. A screen
#: figure, not a code's.
END_RUN_MIN_READ = 5
#: The street's drawn end lies within this of the last sample point beside
#: it and of the first one past it, and nothing but that street lies within
#: it of any point past it (Metro's front reach,
#: :data:`~flats.geom.corridor.FRONT_REACH_FT`).
END_RUN_REACH_FT = FRONT_REACH_FT
#: Another line within this of a line's end point meets it there: the end is
#: not a dead end.
END_RUN_NODE_FT = 1.0
#: :func:`end_run`'s answer for a line beside a private road or drive
#: (RLIS 1700 / 1800, no TSP line on it) that runs on past its end.
END_RUN_PRIVATE = "private"
#: How much nearer a point past the street's end the street's own class
#: line may lie than the street's drawn end (:func:`end_run`).
END_RUN_LINE_SLACK_FT = 5.0

BASES =frozenset({"centreline", "right_of_way_line", "curb_return"})

#: Feet in a metre's reciprocal: a code that prints its figures in metres
#: (Multnomah County's Design and Construction Manual, Table 1.2.5) is held
#: as printed (``figure_m``) and read in feet (FOLLOWUPS 263).
FT_PER_M = 1 / 0.3048


def _figure(v: Mapping[str, Any], key: str) -> tuple[float | None, bool]:
    """``key`` (``figure`` / ``fail_figure``) of one rule in feet, and
    whether the code printed it in metres (``<key>_m``) rather than feet
    (``<key>_ft``); (None, False) where neither is given."""
    ft, m = v.get(f"{key}_ft"), v.get(f"{key}_m")
    if ft is not None and m is not None:
        raise ValueError(f"{key}_ft and {key}_m both given")
    if m is not None:
        return float(m) * FT_PER_M, True
    return (None if ft is None else float(ft)), False


def printed(feet: float | None, metres: bool) -> float | None:
    """A figure as the code prints it: feet, or metres where it prints
    metres (rounded to the millimetre the conversion strays by)."""
    if feet is None or not metres:
        return feet
    return round(feet / FT_PER_M, 3)


@dataclass(frozen=True)
class FrontageRule:
    """A street class whose driveways are spaced from other driveways."""

    cls: str
    figure_ft: float | None
    cite: str
    quote: str
    quote_also: str = ""
    #: The code prints the figure in metres (``figure_m``); ``figure_ft``
    #: holds it converted.
    metres: bool = False


@dataclass(frozen=True)
class IntersectionRule:
    """A driveway on an ``on`` street held ``figure_ft`` from ``cross`` streets."""

    on: frozenset[str]
    cross: frozenset[str]
    figure_ft: float
    basis: str
    cite: str
    quote: str
    quote_also: str = ""
    #: Cross classes beside which the code adds a rule nothing measures
    #: (a standing queue, a TSP figure not held): see the module docstring.
    unread_cross: frozenset[str] = frozenset()
    unread_cite: str = ""
    unread_quote: str = ""
    #: The figure the fail bound takes where the code prints two by a
    #: condition no map holds (Portland's signalized and unsignalized
    #: intersections, TRN-10.40 Table 1): ``figure_ft`` the larger, for a
    #: pass; this the smaller, for a miss. None: ``figure_ft`` both ways.
    fail_figure_ft: float | None = None
    fail_quote: str = ""
    #: The code prints its figures in metres (``figure_m``,
    #: ``fail_figure_m``); the ``_ft`` fields hold them converted.
    metres: bool = False
    #: The code measures the figure to the driveway's centre
    #: (``driveway_point: centre``), not its nearest edge: a drive with a
    #: place is then tested at its centre (:func:`span_clear`,
    #: drive-spot-344). ``driveway_quote`` is the line that says so and
    #: ``driveway_words`` what it prints. A frontage with no drive placed on
    #: it is still cleared edge to edge (:func:`chain_answer`): stricter.
    centre: bool = False
    driveway_quote: str = ""
    driveway_words: str = ""

    @property
    def fail_ft(self) -> float:
        return self.figure_ft if self.fail_figure_ft is None else self.fail_figure_ft


@dataclass(frozen=True)
class LowestOnly:
    """A code that lets a lot with more than one frontage take its driveway
    only from the lowest-classified street (``lowest_only``; Portland
    TRN-10.40 D.6). ``order`` ranks the entry's class words, lowest 0; two
    words of one rank are the same tier (either street serves)."""

    order: Mapping[str, int]
    cite: str
    quote: str


@dataclass(frozen=True)
class TIntersection:
    """A driveway let sit at the top of a "T" of two ``on`` / ``cross``
    streets, aligned with the opposing street and out of the legal
    crosswalk, where the corner separation cannot be met (Portland
    TRN-10.40 D.1, FOLLOWUPS 227): see :func:`t_top_half`."""

    on: frozenset[str]
    cross: frozenset[str]
    cite: str
    quote: str


@dataclass(frozen=True)
class Signals:
    """The signal maps that settle which of an intersection rule's two
    figures applies (``figure_ft`` signalized, ``fail_figure_ft``
    unsignalized; Portland TRN-10.40 Table 1).

    ``map`` and ``also`` are the signal datasets. ``covered`` is the area
    (a polygon dataset) inside which ``map`` holds every signal not on a
    state route: a corner within :data:`SIGNAL_REACH_FT` of its edge, or
    beyond it, may be another agency's signal, and is never read
    unsignalized. ``state_routes`` are the state highways (a line dataset)
    and ``state_map`` the state's own signal dataset (one of ``also``): a
    corner by a state route reads unsignalized only where that map is
    loaded and shows none. FOLLOWUPS 227, 2026-11-29."""

    map: str
    cite: str
    also: tuple[str, ...] = ()
    covered: str = ""
    state_routes: str = ""
    state_map: str = ""

    def datasets(self) -> tuple[str, ...]:
        return tuple(k for k in (self.map, *self.also, self.covered, self.state_routes) if k)


@dataclass(frozen=True)
class UnlistedDefault:
    """The code's own class for every street its map does not draw
    (Portland's TSP: streets not classified higher are Local Service):
    a street the map leaves out takes ``rank`` where Metro types it a local
    street, with no need for OpenStreetMap to agree."""

    rank: int
    cite: str
    quote: str


@dataclass(frozen=True)
class SignalPoints:
    """The traffic signals of one snapshot, indexed, with where they are
    known to be every signal (:class:`Signals`).

    ``inner`` is the covered area shrunk by :data:`SIGNAL_REACH_FT` (None:
    nowhere is covered, so no corner reads unsignalized). ``routes`` are the
    state routes' lines (None: not read, so every corner might be on one);
    ``routes_covered`` whether the state's signal map is loaded."""

    geoms: tuple[Any, ...]
    tree: Any
    inner: Any = None
    routes: Any = None
    routes_covered: bool = False

    @classmethod
    def build(
        cls,
        points: Sequence[Any],
        covered: Any = None,
        routes: Sequence[Any] | None = (),
        routes_covered: bool = False,
    ) -> SignalPoints:
        import shapely

        kept = tuple(g for g in points if g is not None and not g.is_empty)
        inner = None
        if covered is not None and not covered.is_empty:
            inner = covered.buffer(-SIGNAL_REACH_FT)
            shapely.prepare(inner)
        lines = None
        if routes is not None:
            held = tuple(g for g in routes if g is not None and not g.is_empty)
            lines = shapely.STRtree(held) if held else ()
        return cls(kept, shapely.STRtree(kept) if kept else None, inner, lines, routes_covered)

    def near(self, point: tuple[float, float]) -> bool:
        """Whether a signal stands within :data:`SIGNAL_REACH_FT` of ``point``."""
        if self.tree is None:
            return False
        from shapely.geometry import Point

        return len(self.tree.query(Point(point), predicate="dwithin", distance=SIGNAL_REACH_FT)) > 0

    def settle(self, point: tuple[float, float]) -> bool | None:
        """True where a signal stands within reach; False only where no
        signal does and the maps cover every agency that could run one
        there; else None (not settled: the stricter figure passes)."""
        if self.near(point):
            return True
        from shapely.geometry import Point

        here = Point(point)
        # Near or past the covered area's edge: a neighbour's signal.
        if self.inner is None or self.inner.is_empty or not self.inner.contains(here):
            return None
        if self.routes is None:
            return None
        if self.routes != () and len(self.routes.query(here, predicate="dwithin", distance=SIGNAL_REACH_FT)) > 0:
            return False if self.routes_covered else None
        return False


@dataclass(frozen=True)
class Applies:
    """When the rules reach the pod at all (Washington County's middle housing)."""

    when: str
    busy: frozenset[str]
    cite: str
    quote: str
    quote_also: str = ""


@dataclass(frozen=True)
class QuietUnlisted:
    """A street the map leaves out, read quiet where Metro and OpenStreetMap
    both say so (``unlisted_quiet``, ruling 2026-10-09-quiet-street-both-agree),
    on a map that draws its local streets too and so ranks nothing it omits
    (Gresham's, which omits the Regional Center: FOLLOWUPS 194 item 4).
    ``held_zones`` keep the map as drawn: a code there whose own street types
    govern the curb cut (Gresham's Downtown, GDC 4.1142(B)(7))."""

    rank: int
    ruling: str
    held_zones: frozenset[str]
    held_cite: str
    held_quote: str


@dataclass(frozen=True)
class CornerHold:
    """A code whose corner rule nothing measures, held on every corner lot
    by a ruling (``corner_unread``): see the module docstring."""

    cite: str
    quote: str
    ruling: str


@dataclass(frozen=True)
class IndustrialStreets:
    """Where a code has industrial streets no map classes: the zoning map
    (registry dataset ``zoning``, its polygons of ``city``) whose
    ``zones`` districts make a street within ``reach_ft`` possibly one."""

    zoning: str
    city_field: str
    city: str
    zones: frozenset[str]
    reach_ft: float
    cite: str
    quote: str
    street_quote: str


@dataclass(frozen=True)
class CountyRoads:
    """A county's roads inside a city: the county entry (``rules_of``) whose
    rules and map also read a frontage on one."""

    rules_of: str
    cite: str
    quote: str
    quote_also: str = ""


@dataclass(frozen=True)
class StreetEnd:
    """Where the entry's code measures its spacing from (an intersection, the
    intersecting street's right-of-way or curb, another access): the reading
    that lets a frontage at a public street end be read by its stem."""

    cite: str
    quote: str
    #: Words the quoted text prints (case and line breaks aside).
    words: str
    quote_also: str = ""
    words_also: str = ""


@dataclass(frozen=True)
class PrivateRoads:
    """Where the entry's code reaches only a driveway in the public
    right-of-way (``private_roads``; Portland PCC 17.28.110 B): a frontage on
    a private road or drive (Metro's RLIS 1700 / 1800, and no TSP line on
    it) is reached by none of its spacing, since the pod's driveway there
    needs no permit to cut into a public street (drive-unread-big3,
    2026-12-07). ``words`` the quote prints, as :class:`StreetEnd`."""

    cite: str
    quote: str
    words: str
    quote_also: str = ""
    words_also: str = ""


@dataclass(frozen=True)
class PrivateClass:
    """The class a frontage on a private road or drive is read as, where the
    entry's code does not say its rules reach only the public right-of-way
    (``private_class``): ``word`` is the entry's lowest class, ``ruling``
    the register entry the reading rests on."""

    word: str
    ruling: str


@dataclass(frozen=True)
class EitherStreet:
    """The classes a lot fronting only those may take its driveway off as the
    owner likes, by the code's own sentence (``corner_rank.either``;
    :mod:`flats.ingest.either_street`, FOLLOWUPS 365)."""

    classes: tuple[str, ...]
    cite: str
    quote: str


@dataclass(frozen=True)
class CornerRank:
    """The code's own sentence sending a lot of more than one street to the
    one of the lowest class (``corner_rank``), on an entry whose classes also
    rank a corner lot's streets for it (:mod:`flats.geom.corner_rank`;
    FOLLOWUPS 359). Not on an entry whose map the city has not adopted."""

    cite: str
    quote: str
    either: EitherStreet | None = None


@dataclass(frozen=True)
class AcrossT:
    """Where the entry's corner rule does not reach a street meeting the
    frontage street from across it only (``across_t``; Portland TRN-10.40
    D.1, "the corner of a lot where two streets intersect"): the lot facing
    the top of a "T" has no corner of its own there, so that junction is not
    spaced from (Steph 2026-12-09, ``ruling``; see :func:`cross_from_across`
    for what counts as across). Carried by analogy (coordinator 2026-12-11,
    lane ttops-outside-pdx) only to codes that measure from a point on the
    lot's own side of the street: Hillsboro's Point A, "the point of
    intersection ... of right-of-way lines" (DCS Figure 230.6); Oregon
    City's street corner, "on the same side of the road" (OCMC 16.12.035
    A.3); and Beaverton's plex zones, "from property lines" (BDC Table
    60.05.60.2 S12, through :class:`ZoneRelief`). Then by Steph 2026-12-11
    ("Yes, let them through") to codes measuring from the side street's curb
    or edge: Gresham, West Linn, Gladstone, Fairview and Beaverton's EDM.
    Not to codes counting accesses on both sides of the road (Clackamas
    County, Sherwood). ``words`` the quote prints, as :class:`StreetEnd`."""

    ruling: str
    cite: str
    quote: str
    words: str


@dataclass(frozen=True)
class ZoneRelief:
    """Intersection rules a zone's own code puts in place of the entry's."""

    zones: frozenset[str]
    intersections: tuple[IntersectionRule, ...]
    cite: str
    quote: str
    #: The zone's own rule measures from the lot's side of the street, so a
    #: street meeting from across is no corner of the lot's there (Beaverton
    #: S12, "from property lines"); None: the entry's ``across_t`` stands.
    across_t: AcrossT | None = None


@dataclass(frozen=True)
class ZoneBar:
    """Street classes a zone's own code bars driveways onto, beyond the entry's."""

    zones: frozenset[str]
    frontage: Mapping[str, FrontageRule]
    cite: str
    quote: str


@dataclass(frozen=True)
class DriveWidth:
    """An entry's ``drive`` (FOLLOWUPS 616): the code measures its distances
    to the driveway itself, not to its wings or a curb cut (``quote`` prints
    ``words``), so a frontage is read for the plan's own drive, ``width_ft``
    wide, anywhere on it, and not for a 20 ft apron 5 ft in from each end.

    A clear answer opens nothing on its own: the drive as drawn is held to
    the same distances at its own place and width afterwards
    (:func:`span_clear`, quadfit's ``drive_spot_checked``)."""

    width_ft: float
    cite: str
    quote: str
    words: str
    width_cite: str
    width_quote: str | None = None


@dataclass(frozen=True)
class SpacingRules:
    """One jurisdiction's spacing rules (one entry of the config file)."""

    layer: str
    map: str | None
    classes: Mapping[str, str]
    unlisted: str | None
    frontage: Mapping[str, FrontageRule]
    intersections: tuple[IntersectionRule, ...]
    applies: Applies | None = None
    #: The ruling that lets a map serve a place its registry entry does not
    #: (Cornelius reads Washington County's for busy streets only).
    map_ruling: str | None = None
    #: Industrial streets no map classes (Canby); None elsewhere.
    industrial: IndustrialStreets | None = None
    #: Classes whose frontage the code holds to a rule nothing measures
    #: (``figure_ft`` None): every frontage on one is unread.
    unread: Mapping[str, FrontageRule] = field(default_factory=dict)
    #: Every corner lot held unread (Fairview); None elsewhere.
    corner_hold: CornerHold | None = None
    #: The map's rank a street it leaves out takes where Metro and
    #: OpenStreetMap agree it is quiet (Gresham); None elsewhere.
    quiet_unlisted: QuietUnlisted | None = None
    #: The driveway only on the lowest-classified frontage (Portland);
    #: None elsewhere (any frontage that clears serves).
    lowest_only: LowestOnly | None = None
    #: The driveway at the top of a "T" (Portland); None elsewhere.
    t_intersection: TIntersection | None = None
    #: The signal map settling a rule's two figures (Portland); None elsewhere.
    signals: Signals | None = None
    #: The code's class for a street its map leaves out (Portland); None
    #: elsewhere. Never with ``quiet_unlisted``.
    unlisted_default: UnlistedDefault | None = None
    #: Zones whose own code relieves the intersection rules (Beaverton S12).
    zone_relief: ZoneRelief | None = None
    #: The county's roads inside the city, read by the county's rules too
    #: (Canby); None elsewhere.
    county_roads: CountyRoads | None = None
    #: Where the code measures from, read: a frontage at a public street end
    #: is read by its stem (see the module docstring). None: such a frontage
    #: stays unread. Never with ``county_roads``.
    street_end: StreetEnd | None = None
    #: Zones whose own code bars more street classes (Beaverton 60.55.35.3.E).
    zone_bar: ZoneBar | None = None
    #: The code reaches only a driveway in the public right-of-way: a
    #: frontage on a private road or drive is clear of it (Portland). None:
    #: such a frontage is unread, as any the map does not class.
    private_roads: PrivateRoads | None = None
    #: A frontage on a private road or drive read as this class and spaced
    #: as any (every entry but Portland); None: such a frontage is unread.
    #: Never with ``private_roads``.
    private_class: PrivateClass | None = None
    #: A street meeting the frontage street from across it only is no
    #: corner of the lot's (Portland, Steph 2026-12-09; Hillsboro and Oregon
    #: City, coordinator 2026-12-11; Gresham, West Linn, Gladstone, Fairview
    #: and Beaverton, Steph 2026-12-11); None elsewhere: it is spaced from as
    #: any junction.
    across_t: AcrossT | None = None
    #: The code's sentence sending a corner lot's driveway to the street of
    #: the lowest class, where the classes this entry reads rank its streets
    #: (:mod:`flats.geom.corner_rank`); None: they rank no corner.
    corner_rank: CornerRank | None = None
    #: The city measures between driveways on one side of the street, so a
    #: long enough straight street line holds a drive wherever the neighbours'
    #: are (:mod:`flats.geom.own_line`); None: a ``frontage`` class stays barred.
    own_line: own_line.OwnLine | None = None
    #: The drive's own width, where the code measures to the driveway itself
    #: (:class:`DriveWidth`); None: the 20 ft apron 5 ft in from each end.
    drive: DriveWidth | None = None
    #: The code spaces a drive from the corner of the lot's own block, one
    #: figure whatever street crosses (:mod:`flats.geom.block_corner`,
    #: Portland); None: read off the centrelines alone.
    block_corner: block_corner.BlockCorner | None = None
    #: The code leaves houses' driveways out of the distance, so a ``frontage``
    #: class opens where every neighbour in reach is one
    #: (:mod:`flats.geom.house_drives`); None: it stays barred.
    house_drives: house_drives.HouseDrives | None = None
    #: Parking barred from a townhouse's front yard where the site fronts busy
    #: streets alone (:mod:`flats.geom.busy_fronts`, Washington County); None
    #: elsewhere.
    townhouse_front: busy_fronts.TownhouseFront | None = None

    def for_zone(self, zone: str | None) -> SpacingRules:
        """The rules as a lot of ``zone`` reads them: a ``zone_relief`` zone
        takes the relief's intersection rules in place of the entry's, and a
        ``zone_bar`` zone has the bar's classes barred as well."""
        out = self
        z = str(zone or "")
        relief = self.zone_relief
        if relief is not None and z in relief.zones:
            out = replace(
                out,
                intersections=relief.intersections,
                zone_relief=None,
                across_t=relief.across_t if relief.across_t is not None else out.across_t,
            )
        bar = self.zone_bar
        if bar is not None and z in bar.zones:
            out = replace(out, frontage={**out.frontage, **bar.frontage}, zone_bar=None)
        return out

    @property
    def county_roads_only(self) -> bool:
        """An entry read on its county roads alone (Wood Village, FOLLOWUPS
        263): the place prints no spacing of its own, so a frontage it reads
        at a street's dead end has no rule of its own to fail, and is read
        there without a ``street_end`` (unread only where the dead-end street
        may be a county road, :func:`stem_on_county_road`)."""
        return self.county_roads is not None and not (
            self.frontage or self.intersections or self.unread or self.applies
            or self.industrial or self.corner_hold or self.lowest_only
            or self.t_intersection or self.signals or self.zone_relief or self.zone_bar
        )

    def quotes(self) -> list[tuple[str, float | None, str]]:
        """Every ``(quote, printed figure or None, cite)`` the entry holds."""
        out: list[tuple[str, float | None, str]] = []
        for f in self.frontage.values():
            out.append((f.quote, printed(f.figure_ft, f.metres), f.cite))
            if f.quote_also:
                out.append((f.quote_also, None, f.cite))
        for r in self.intersections:
            out.append((r.quote, printed(r.figure_ft, r.metres), r.cite))
            if r.quote_also:
                out.append((r.quote_also, None, r.cite))
            if r.unread_cross:
                out.append((r.unread_quote, None, r.unread_cite))
            if r.fail_figure_ft is not None:
                out.append((r.fail_quote, printed(r.fail_figure_ft, r.metres), r.cite))
        for u in self.unread.values():
            out.append((u.quote, None, u.cite))
            if u.quote_also:
                out.append((u.quote_also, None, u.cite))
        if self.applies is not None:
            out.append((self.applies.quote, None, self.applies.cite))
            if self.applies.quote_also:
                out.append((self.applies.quote_also, None, self.applies.cite))
        if self.industrial is not None:
            out.append((self.industrial.quote, None, self.industrial.cite))
            out.append((self.industrial.street_quote, None, self.industrial.cite))
        if self.corner_hold is not None:
            out.append((self.corner_hold.quote, None, self.corner_hold.cite))
        if self.quiet_unlisted is not None and self.quiet_unlisted.held_quote:
            out.append((self.quiet_unlisted.held_quote, None, self.quiet_unlisted.held_cite))
        if self.lowest_only is not None:
            out.append((self.lowest_only.quote, None, self.lowest_only.cite))
        if self.t_intersection is not None:
            out.append((self.t_intersection.quote, None, self.t_intersection.cite))
        if self.unlisted_default is not None:
            out.append((self.unlisted_default.quote, None, self.unlisted_default.cite))
        if self.county_roads is not None:
            out.append((self.county_roads.quote, None, self.county_roads.cite))
            if self.county_roads.quote_also:
                out.append((self.county_roads.quote_also, None, self.county_roads.cite))
        if self.street_end is not None:
            out.append((self.street_end.quote, None, self.street_end.cite))
            if self.street_end.quote_also:
                out.append((self.street_end.quote_also, None, self.street_end.cite))
        if self.private_roads is not None:
            out.append((self.private_roads.quote, None, self.private_roads.cite))
            if self.private_roads.quote_also:
                out.append((self.private_roads.quote_also, None, self.private_roads.cite))
        if self.block_corner is not None:
            out.append((self.block_corner.quote, None, self.block_corner.cite))
        if self.drive is not None:
            out.append((self.drive.quote, None, self.drive.cite))
            if self.drive.width_quote:
                out.append((self.drive.width_quote, self.drive.width_ft, self.drive.width_cite))
        if self.across_t is not None:
            out.append((self.across_t.quote, None, self.across_t.cite))
        if self.corner_rank is not None:
            out.append((self.corner_rank.quote, None, self.corner_rank.cite))
            if self.corner_rank.either is not None:
                out.append((self.corner_rank.either.quote, None, self.corner_rank.either.cite))
        if self.own_line is not None:
            out.extend(self.own_line.quotes())
        if self.house_drives is not None:
            out.extend(self.house_drives.quotes())
        if self.townhouse_front is not None:
            out.append((self.townhouse_front.quote, None, self.townhouse_front.cite))
            out.append((self.townhouse_front.drive_quote, None, self.townhouse_front.cite))
        if self.zone_relief is not None:
            out.append((self.zone_relief.quote, None, self.zone_relief.cite))
            if self.zone_relief.across_t is not None:
                out.append((self.zone_relief.across_t.quote, None, self.zone_relief.across_t.cite))
            for r in self.zone_relief.intersections:
                out.append((r.quote, r.figure_ft, r.cite))
                if r.quote_also:
                    out.append((r.quote_also, None, r.cite))
        if self.zone_bar is not None:
            out.append((self.zone_bar.quote, None, self.zone_bar.cite))
            for f in self.zone_bar.frontage.values():
                out.append((f.quote, f.figure_ft, f.cite))
                if f.quote_also:
                    out.append((f.quote_also, None, f.cite))
        return out

    def class_of_rank(self, rank: int | None, spec: ClassSpec | None) -> str | None:
        """The code's word for a map rank; None where the entry names none."""
        if rank is None or spec is None:
            return None
        if spec.unlisted is not None and rank == spec.unlisted and self.unlisted:
            listed = {self.classes.get(v) for v, r in spec.rank.items() if r == rank} - {None}
            return next(iter(listed)) if listed else self.unlisted
        words = {self.classes[v] for v, r in spec.rank.items() if r == rank and v in self.classes}
        return words.pop() if len(words) == 1 else None

    def strictest_cross(self, on: str) -> float:
        """The largest figure a cross street could carry for a frontage class
        (an ``unread_cross`` rule reaching :data:`UNREAD_CROSS_REACH_FT`)."""
        return max(
            (
                max(r.figure_ft, UNREAD_CROSS_REACH_FT if r.unread_cross else 0.0)
                for r in self.intersections
                if on in r.on
            ),
            default=0.0,
        )


def _frontage_rules(raw: Mapping[str, Any] | None) -> dict[str, FrontageRule]:
    out: dict[str, FrontageRule] = {}
    for cls, v in (raw or {}).items():
        feet, metres = _figure(v, "figure")
        out[cls] = FrontageRule(
            cls,
            feet,
            str(v["cite"]),
            str(v["quote"]),
            str(v.get("quote_also") or ""),
            metres,
        )
    return out


def _intersection_rules(layer: str, raw: Sequence[Mapping[str, Any]] | None) -> list[IntersectionRule]:
    out: list[IntersectionRule] = []
    for v in raw or ():
        basis = str(v["basis"])
        if basis not in BASES:
            raise ValueError(f"{layer}: unknown basis {basis!r}")
        feet, metres = _figure(v, "figure")
        fail_feet, fail_metres = _figure(v, "fail_figure")
        if feet is None:
            raise ValueError(f"{layer}: an intersection rule without a figure")
        if fail_feet is not None and fail_metres != metres:
            raise ValueError(f"{layer}: figure and fail_figure in different units")
        out.append(
            IntersectionRule(
                frozenset(v["driveway_on"]),
                frozenset(v["cross"]),
                feet,
                basis,
                str(v["cite"]),
                str(v["quote"]),
                str(v.get("quote_also") or ""),
                frozenset(v.get("unread_cross") or ()),
                str(v.get("unread_cite") or ""),
                str(v.get("unread_quote") or ""),
                fail_feet,
                str(v.get("fail_quote") or ""),
                metres,
                v.get("driveway_point") == "centre",
                str(v.get("driveway_quote") or ""),
                str(v.get("driveway_words") or ""),
            )
        )
        if v.get("driveway_point") not in (None, "centre"):
            raise ValueError(f"{layer}: driveway_point is centre or left out")
        if out[-1].centre != bool(out[-1].driveway_quote and out[-1].driveway_words):
            raise ValueError(f"{layer}: driveway_point, driveway_quote and driveway_words go together")
        if out[-1].unread_cross and not out[-1].unread_quote:
            raise ValueError(f"{layer}: unread_cross without unread_quote")
        if out[-1].fail_figure_ft is not None and (
            not out[-1].fail_quote or out[-1].fail_figure_ft > out[-1].figure_ft
        ):
            raise ValueError(f"{layer}: fail_figure_ft needs fail_quote and may not exceed figure_ft")
    return out


def _across_t(raw: Mapping[str, Any] | None) -> AcrossT | None:
    """An ``across_t`` block (an entry's, or its ``zone_relief``'s)."""
    if not raw:
        return None
    return AcrossT(str(raw["ruling"]), str(raw["cite"]), str(raw["quote"]), str(raw["words"]))


def _parse(layer: str, raw: Mapping[str, Any]) -> SpacingRules:
    frontage = _frontage_rules(raw.get("frontage"))
    unread = _frontage_rules(raw.get("unread"))
    if set(frontage) & set(unread):
        raise ValueError(f"{layer}: a class both barred and unread: {sorted(set(frontage) & set(unread))}")
    rules = list(_intersection_rules(layer, raw.get("from_intersections")))
    relief = None
    if raw.get("zone_relief"):
        z = raw["zone_relief"]
        relief = ZoneRelief(
            frozenset(str(v) for v in z["zones"]),
            tuple(_intersection_rules(layer, z["from_intersections"])),
            str(z["cite"]),
            str(z["quote"]),
            _across_t(z.get("across_t")),
        )
        if not relief.zones or not relief.intersections:
            raise ValueError(f"{layer}: zone_relief needs zones and from_intersections")
    bar = None
    if raw.get("zone_bar"):
        z = raw["zone_bar"]
        bar = ZoneBar(
            frozenset(str(v) for v in z["zones"]),
            _frontage_rules(z["frontage"]),
            str(z["cite"]),
            str(z["quote"]),
        )
        if not bar.zones or not bar.frontage:
            raise ValueError(f"{layer}: zone_bar needs zones and frontage")
        if set(bar.frontage) & set(unread):
            raise ValueError(f"{layer}: a zone_bar class the entry holds unread: {sorted(set(bar.frontage) & set(unread))}")
    applies = None
    if raw.get("applies"):
        a = raw["applies"]
        applies = Applies(
            str(a["when"]), frozenset(a["busy"]), str(a["cite"]), str(a["quote"]),
            str(a.get("quote_also") or ""),
        )
    industrial = None
    if raw.get("industrial_streets"):
        i = raw["industrial_streets"]
        industrial = IndustrialStreets(
            str(i["zoning"]), str(i["city_field"]), str(i["city"]), frozenset(i["zones"]),
            float(i["reach_ft"]), str(i["cite"]), str(i["quote"]), str(i["street_quote"]),
        )
    corner_hold = None
    if raw.get("corner_unread"):
        c = raw["corner_unread"]
        corner_hold = CornerHold(str(c["cite"]), str(c["quote"]), str(c["ruling"]))
    quiet = None
    if raw.get("unlisted_quiet"):
        q = raw["unlisted_quiet"]
        quiet = QuietUnlisted(
            int(q["rank"]), str(q["ruling"]), frozenset(str(z) for z in q.get("held_zones") or ()),
            str(q.get("held_cite") or ""), str(q.get("held_quote") or ""),
        )
        if quiet.held_zones and not quiet.held_quote:
            raise ValueError(f"{layer}: unlisted_quiet held_zones without held_quote")
    lowest = None
    if raw.get("lowest_only"):
        lo = raw["lowest_only"]
        lowest = LowestOnly(
            {str(k): int(v) for k, v in (lo.get("order") or {}).items()}, str(lo["cite"]), str(lo["quote"]),
        )
    t_rule = None
    if raw.get("t_intersection"):
        t = raw["t_intersection"]
        t_rule = TIntersection(frozenset(t["driveway_on"]), frozenset(t["cross"]), str(t["cite"]), str(t["quote"]))
    signals = None
    if raw.get("signals"):
        g = raw["signals"]
        signals = Signals(
            str(g["map"]),
            str(g["cite"]),
            tuple(str(k) for k in g.get("also") or ()),
            str(g.get("covered") or ""),
            str(g.get("state_routes") or ""),
            str(g.get("state_map") or ""),
        )
        if signals.state_map and signals.state_map not in signals.also:
            raise ValueError(f"{layer}: signals state_map not among its maps")
        if bool(signals.state_routes) != bool(signals.state_map):
            raise ValueError(f"{layer}: signals state_routes and state_map go together")
        if not any(r.fail_figure_ft is not None for r in rules):
            raise ValueError(f"{layer}: signals without a rule of two figures")
    default = None
    if raw.get("unlisted_default"):
        d = raw["unlisted_default"]
        default = UnlistedDefault(int(d["rank"]), str(d["cite"]), str(d["quote"]))
        if quiet is not None:
            raise ValueError(f"{layer}: unlisted_default and unlisted_quiet both")
    county = None
    if raw.get("county_roads"):
        c = raw["county_roads"]
        county = CountyRoads(str(c["rules_of"]), str(c["cite"]), str(c["quote"]), str(c.get("quote_also") or ""))
    end = None
    if raw.get("street_end"):
        e = raw["street_end"]
        end = StreetEnd(
            str(e["cite"]), str(e["quote"]), str(e["words"]),
            str(e.get("quote_also") or ""), str(e.get("words_also") or ""),
        )
        if bool(end.quote_also) != bool(end.words_also):
            raise ValueError(f"{layer}: street_end quote_also and words_also go together")
    private = None
    if raw.get("private_roads"):
        pr = raw["private_roads"]
        private = PrivateRoads(
            str(pr["cite"]), str(pr["quote"]), str(pr["words"]),
            str(pr.get("quote_also") or ""), str(pr.get("words_also") or ""),
        )
        if bool(private.quote_also) != bool(private.words_also):
            raise ValueError(f"{layer}: private_roads quote_also and words_also go together")
    private_class = None
    if raw.get("private_class"):
        pc = raw["private_class"]
        private_class = PrivateClass(str(pc["class"]), str(pc["ruling"]))
        if private is not None:
            raise ValueError(f"{layer}: private_class and private_roads both")
        words = set((raw.get("classes") or {}).values()) | {raw.get("unlisted")}
        if private_class.word not in words:
            raise ValueError(f"{layer}: private_class {private_class.word!r} is not one of the entry's classes")
    across = _across_t(raw.get("across_t"))
    return SpacingRules(
        layer=layer,
        map=raw.get("map"),
        classes={str(k): str(v) for k, v in (raw.get("classes") or {}).items()},
        unlisted=raw.get("unlisted"),
        frontage=frontage,
        intersections=tuple(rules),
        applies=applies,
        map_ruling=raw.get("map_ruling"),
        industrial=industrial,
        unread=unread,
        corner_hold=corner_hold,
        quiet_unlisted=quiet,
        lowest_only=lowest,
        t_intersection=t_rule,
        signals=signals,
        unlisted_default=default,
        zone_relief=relief,
        county_roads=county,
        street_end=end,
        zone_bar=bar,
        private_roads=private,
        private_class=private_class,
        across_t=across,
        block_corner=None if not raw.get("block_corner") else block_corner.BlockCorner(
            *(str(raw["block_corner"][k]) for k in ("cite", "quote", "words", "ruling"))
        ),
        drive=None if not raw.get("drive") else DriveWidth(
            float(raw["drive"]["width_ft"]), str(raw["drive"]["cite"]), str(raw["drive"]["quote"]),
            str(raw["drive"]["words"]), str(raw["drive"]["width_cite"]), raw["drive"].get("width_quote"),
        ),
        corner_rank=_corner_rank(raw.get("corner_rank")),
        townhouse_front=busy_fronts.parse(raw.get("townhouse_front")),
        own_line=own_line.parse(layer, raw.get("own_line"), rules),
        house_drives=house_drives.parse(layer, raw.get("house_drives"), rules),
    )


def _corner_rank(raw: Mapping[str, Any] | None) -> CornerRank | None:
    if not raw:
        return None
    either = raw.get("either")
    return CornerRank(
        str(raw["cite"]),
        str(raw["quote"]),
        EitherStreet(tuple(str(c) for c in either["classes"]), str(either["cite"]), str(either["quote"]))
        if either
        else None,
    )


@functools.lru_cache(maxsize=4)
def load_rules(path: Path = CONFIG_PATH) -> dict[str, SpacingRules]:
    """Every jurisdiction's spacing rules, by layer id."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {layer: _parse(layer, v) for layer, v in (raw.get("jurisdictions") or {}).items()}


def rules_for(layer_id: str | None) -> SpacingRules | None:
    """The spacing rules of one layer, None where it holds none."""
    return load_rules().get(layer_id or "")


#: The maps only these rules read (see the module docstring), by registry
#: dataset. Matched by position: neither layer's names match Metro's
#: spelling, and both draw only some streets.
SPACING_MAPS: dict[str, ClassSpec] = {
    # Clackamas County's road inventory ("Functional Class (RIMS)", as of
    # 2024-07-01): county roads only, the classes of Roadway Standards
    # Table 2-1. State highways and city streets are not drawn.
    "street_class_clackamas": ClassSpec(
        field="Class",
        local=frozenset(),
        other=frozenset(),
        rank={"LOCAL": 0, "CONNECTOR": 1, "COLLECTOR": 2, "MINOR ARTERIAL": 3, "MAJOR ARTERIAL": 4},
        unlisted=0,
        access=False,
    ),
    # Tualatin's street classification (Street Explorer layer 83, edited
    # 2024-12): classified streets only, no local street drawn.
    "street_class_tualatin": ClassSpec(
        field="TYPE",
        local=frozenset(),
        other=frozenset(),
        rank={
            "CONNECTOR COMMERCIAL INDUSTRIAL": 1,
            "CONNECTOR DOWNTOWN CORE": 1,
            "MINOR COLLECTOR": 2,
            "MAJOR COLLECTOR": 2,
            "MINOR ARTERIAL": 3,
            "MAJOR ARTERIAL": 3,
        },
        unlisted=0,
        access=False,
    ),
    # Estacada's 2024 TSP Figure 12 (Ord. 2023-007), published only as a
    # picture and traced onto Metro's centrelines (``traced``; the file's
    # ``source`` says how). Every centreline in the city is typed: the four
    # classes the map draws, a planned collector the map dashes over an
    # existing street taken as that collector, and "Undrawn" where no map
    # line runs along it, which ranks nothing -- unread, never local.
    "street_class_estacada": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Minor Collector": 1, "Major Collector": 2, "Arterial": 3},
        access=False,
        traced="or/clackamas/estacada/street-class.geojson",
        serves=("or/clackamas/estacada",),
    ),
    # Canby's 2026 TSP Figure 18 (adopted 2026-05-20), a picture traced onto
    # Metro's centrelines (FOLLOWUPS 247(c)). It colours the Arterials,
    # Collectors and Neighborhood Routes only; the file holds the lines it
    # colours (Highway = OR 99E, class left to the state, ranks nothing, as
    # does Undrawn). A street it does not colour is local by the TSP's own
    # catch-all (tsp.functional-class#L64-L65), but read local only where
    # Metro and OSM both say so (``unlisted``; 2026-10-09 ruling).
    "street_class_canby": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Neighborhood Route": 1, "Collector": 2, "Arterial": 3},
        unlisted=0,
        access=False,
        traced="or/clackamas/canby/street-class.geojson",
        serves=("or/clackamas/canby",),
    ),
    # Cornelius's TSP Figure 8-1 as amended 2020 (Ord. 2020-02; "Revised
    # March 15, 2019"), its vector street lines traced onto Metro's
    # centrelines. The figure draws local streets too, so a centreline it
    # does not draw ("Undrawn"), a private road and a Cornelius Industrial
    # Street (no class row spaces it) rank nothing: unread, never local.
    "street_class_cornelius": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Collector": 2, "Arterial": 3, "Principal Arterial": 4},
        access=False,
        traced="or/washington/cornelius/street-class.geojson",
        serves=("or/washington/cornelius",),
    ),
    # Hillsboro's 2022 TSP Figure 5-1 as the layer TSP Roadway Functional
    # Class Plan 2022 holds it (a Portland State University ArcGIS account,
    # not the city's server; the file's ``source`` says so), raised to
    # Washington County's class where that is busier. The layer draws local
    # streets (from the county's 2019 street file): a street it has no line
    # for ranks nothing -- unread, never local. Highway and Unclassified
    # rank nothing either.
    "street_class_hillsboro": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Neighborhood Route": 1, "Collector": 2, "Arterial": 3},
        access=False,
        traced="or/washington/hillsboro/street-class.geojson",
        serves=("or/washington/hillsboro",),
    ),
    # Troutdale's street centreline layer ("Street Labels", City GIS layer
    # 43: "Record of street centerlines within the City of Troutdale ...
    # maintained and used regularly by the City", read 2026-12-12; 775
    # lines), whose CLASS carries the TSP's functional classes (Major
    # Arterial, Arterial, Collector, Neighborhood Collector, Local), checked
    # line by line against the 2022-amended TSP's Figure 4-6 and corrected
    # to it where the figure's colour differs (FOLLOWUPS 263 D9; the file's
    # ``source`` and each line's ``layer_class`` / ``fig_2022`` say how; a
    # line the figure colours two ways is "Undrawn", ranking nothing). Held
    # in the repository (``traced``), so the bound needs no fetch. Every
    # line is classed: a street it has no line for reads local only where
    # Metro and OpenStreetMap agree (the entry's ``unlisted_quiet``), else
    # unread (FOLLOWUPS 263).
    "street_class_troutdale": ClassSpec(
        field="class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Neighborhood Collector": 1, "Collector": 2, "Arterial": 3, "Major Arterial": 4},
        access=False,
        traced="or/multnomah/troutdale/street-class.geojson",
        serves=("or/multnomah/troutdale",),
    ),
    # Molalla's 2018 TSP Figure 8, Functional Classification Plan (Ord.
    # 2018-14; tsp.2018.txt#L2569-L2580: "Figure 8 illustrates functional
    # classification plan for all existing streets", Table 13 "All remaining
    # streets" Local), a vector map traced onto Metro's centrelines (the
    # file's ``source`` says how; FOLLOWUPS 263 D9). It draws local streets
    # too: a line it leaves out entirely reads local only where Metro and
    # OpenStreetMap both say so (``unlisted``, Table 13's catch-all and the
    # 2026-10-09 quiet-street ruling). "Undrawn" (a line the figure strokes
    # two ways, or grey on a busier Metro type) and "Private" rank nothing:
    # unread, never local.
    "street_class_molalla": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Neighborhood Street": 1, "Minor Collector": 2, "Major Collector": 3, "Arterial": 4},
        unlisted=0,
        access=False,
        traced="or/clackamas/molalla/street-class.geojson",
        serves=("or/clackamas/molalla",),
    ),
    # Gladstone's 2017 TSP Figure 9, Functional Classification (a vector
    # map), traced onto Metro's centrelines (FOLLOWUPS 263 D9). Its classes
    # are Freeway (I-205, "Interstate Hwy"), Arterial, Collector and Local;
    # McLoughlin Blvd (99E) is drawn as a "District Hwy". Neither highway
    # ranks (the state's road: unread), nor do "Undrawn" (stroked two ways,
    # or grey on a busier Metro type) and "Private". The figure draws local
    # streets; a line it leaves out entirely reads local only where Metro
    # and OpenStreetMap both say so (``unlisted``, the 2026-10-09 quiet-
    # street ruling), as the county map it replaces was read.
    "street_class_gladstone": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Collector": 2, "Arterial": 3},
        unlisted=0,
        access=False,
        traced="or/clackamas/gladstone/street-class.geojson",
        serves=("or/clackamas/gladstone",),
    ),
    # Sandy's 2023 TSP Figure 13, Functional Classification (the stored
    # tsp.2023 text; the classes are Principal Arterial, Minor Arterial,
    # Collector and Local), as the transit-street trace of the same figure
    # holds its coloured lines (or/clackamas/sandy/transit-streets.geojson,
    # lane clack-gaps; the file's ``source`` says how). It colours the
    # busier classes only; a street it leaves out reads local only where
    # Metro and OpenStreetMap both say so (``unlisted``). "Undrawn" (a line
    # partly coloured, or beside a coloured stroke) ranks nothing.
    "street_class_sandy": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Collector": 2, "Minor Arterial": 3, "Principal Arterial": 4},
        unlisted=0,
        access=False,
        traced="or/clackamas/sandy/street-class.geojson",
        serves=("or/clackamas/sandy",),
    ),
    # Forest Grove's TSP Figure 8-1 (Ord. 2014-03 as Ord. 2022-05 amended
    # it), the same trace the dedication reads unranked
    # (``street_row_forest_grove``), ranked here for the driveway spacing
    # alone, as Canby's traced figure is (fg-holds-2, 2026-12-14). Only a
    # busier class than local ranks, so a ranked line can only bar a frontage
    # (17.8.130 D) or be the cross street C measures from; it never reads a
    # street local. Partly drawn lines, Table 3-6 names and the county map's
    # own lines (County ...) rank nothing: unread. A street the trace leaves
    # out reads local only where Metro and OpenStreetMap both say so
    # (``unlisted``; 2026-10-09-quiet-street-both-agree), as before.
    "street_class_forest_grove": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Neighborhood Route": 1, "Collector": 2, "Arterial": 3, "Principal Arterial": 4},
        unlisted=0,
        access=False,
        traced="or/washington/forest-grove/street-class.geojson",
        serves=("or/washington/forest-grove",),
    ),
}


def spec_of(key: str | None) -> ClassSpec | None:
    if not key:
        return None
    return SPACING_MAPS.get(key) or CLASS_MAPS.get(key)


def load_maps(sources: Path, rules: Mapping[str, SpacingRules] | None = None) -> dict[str, ClassMap]:
    """The class maps the rules name, by dataset key; one missing from the
    snapshot is left out, and its lots read unread."""
    from flats.geom.street_class import load_class_maps

    rules = load_rules() if rules is None else rules
    specs = {k: s for k in wanted_maps(rules) if (s := spec_of(k)) is not None}
    # A map that draws its local streets too ranks nothing it omits; an entry
    # naming `unlisted_quiet` reads an omitted street quiet where Metro and
    # OpenStreetMap agree (street_class._rank_at), on this reading only.
    for r in rules.values():
        if r.quiet_unlisted is not None and r.map in specs and specs[r.map].unlisted is None:
            specs[r.map] = replace(specs[r.map], unlisted=r.quiet_unlisted.rank)
        # The code's own class for every street it does not draw: Metro's
        # local type is enough (Portland's TSP, FOLLOWUPS 227).
        if r.unlisted_default is not None and r.map in specs and specs[r.map].unlisted in (None, r.unlisted_default.rank):
            specs[r.map] = replace(specs[r.map], unlisted=r.unlisted_default.rank, unlisted_osm=False)
    if not specs:
        return {}
    return {m.key: m for m in load_class_maps(sources, specs=specs)}


def map_for(rules: SpacingRules, cmap: ClassMap | None, zone: str | None) -> ClassMap | None:
    """``cmap`` as one lot of ``zone`` reads it: a zone ``unlisted_quiet``
    holds reads the map as drawn, every street it omits unread."""
    q = rules.quiet_unlisted
    if cmap is None or q is None or str(zone or "") not in q.held_zones:
        return cmap
    return as_drawn(cmap)


def wanted_maps(rules: Mapping[str, SpacingRules] | None = None) -> tuple[str, ...]:
    """The dataset keys of every map a rule names."""
    rules = load_rules() if rules is None else rules
    keys = {r.map for r in rules.values() if r.map}
    for r in rules.values():
        if r.county_roads is not None and (county := rules.get(r.county_roads.rules_of)) and county.map:
            keys.add(county.map)
        if r.house_drives is not None:
            keys.add(r.house_drives.owner_map)
    return tuple(sorted(keys))


def missing(sources: Path) -> tuple[str, ...]:
    """The maps a rule names that the acquire snapshot lacks. Without one a
    whole jurisdiction would read unread (YELLOW), so the bridge refuses the
    snapshot instead (as it does Portland's overlays)."""
    from flats.geom.street_class import _dataset_path

    manifest_path = sources / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    # A traced map is held in the repository, not the snapshot.
    wanted = {k for k in wanted_maps() if not getattr(spec_of(k), "traced", "")}
    wanted |= {r.industrial.zoning for r in load_rules().values() if r.industrial}
    wanted |= {k for r in load_rules().values() if r.signals for k in r.signals.datasets()}
    return tuple(k for k in sorted(wanted) if not _dataset_path(sources, manifest, k).is_file())


@dataclass(frozen=True)
class IndustrialReach:
    """The street lines that may be industrial streets: every line within
    reach of an industrial district, and every line named as one of them.
    ``everywhere`` where no district could be read, so that every street the
    map reads local is held unread."""

    lines: frozenset[int]
    names: frozenset[str]
    everywhere: bool = False

    def may_be(self, network: StreetNetwork | None, idxs: Sequence[int]) -> bool:
        """Whether any of the lines ``idxs`` may be an industrial street;
        True where there are none (the street is not known)."""
        if self.everywhere or network is None or not idxs:
            return True
        return any(
            i in self.lines or bool(network.names[i] and network.names[i] in self.names)
            for i in idxs
        )


#: Held unread everywhere: no zoning read.
NO_INDUSTRIAL_READ = IndustrialReach(frozenset(), frozenset(), everywhere=True)


def industrial_reach(
    network: StreetNetwork | None, polygons: Sequence[Any] | None, reach_ft: float
) -> IndustrialReach:
    """The lines of ``network`` that may be industrial streets, off the
    industrial districts ``polygons``; :data:`NO_INDUSTRIAL_READ` where the
    zoning was not read (``polygons`` None) or there are no lines."""
    if polygons is None or network is None or network.tree is None:
        return NO_INDUSTRIAL_READ
    hit: set[int] = set()
    for poly in polygons:
        hit.update(int(i) for i in network.tree.query(poly, predicate="dwithin", distance=reach_ft))
    return IndustrialReach(frozenset(hit), frozenset(network.names[i] for i in hit if network.names[i]))


def industrial_polygons(sources: Path, layer_id: str, spec: IndustrialStreets) -> list[Any] | None:
    """The polygons of ``spec.city`` on the zoning map that are an industrial
    district, or carry a code the city's layer neither holds nor has ruled
    on (it may be one). None where the map is missing or draws nothing of
    the city: the zoning is unread."""
    import shapely
    from shapely.geometry import shape

    from flats.geom.street_class import _dataset_path
    from flats.ingest.delta import iter_features
    from flats.ingest.normalize import zone_for
    from flats.ingest.sources import load_pipeline
    from flats.rules.loader import load_rules as load_layers

    manifest_path = sources / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    path = _dataset_path(sources, manifest, spec.zoning)
    ds = load_pipeline().datasets.get(spec.zoning)
    layer = load_layers().get(layer_id)
    if not path.is_file() or ds is None or not ds.zone_field or layer is None:
        return None
    city_key = spec.city_field.lower()
    zone_key = ds.zone_field.lower()
    seen = 0
    out: list[Any] = []
    for feature in iter_features(path):
        props = {str(k).lower(): v for k, v in (feature.get("properties") or {}).items()}
        if str(props.get(city_key) or "").strip().lower() != spec.city.lower():
            continue
        seen += 1
        code, held = zone_for(layer, props.get(zone_key))
        if code is None:
            continue
        if held is None and code in layer.zone_rulings:
            continue  # ruled (a county sliver, a pocket): not the city's district
        if held is not None and held not in spec.zones:
            continue
        raw = feature.get("geometry")
        if not raw:
            continue
        geom = shape(raw)
        if geom.is_empty:
            continue
        out.append(geom if geom.is_valid else shapely.make_valid(geom))
    return out if seen else None


def frontage_lines(chain: Sequence[Edge], network: StreetNetwork | None) -> tuple[int, ...]:
    """The street lines one frontage chain is on: per edge, the nearest
    centreline running alongside it within reach (as
    :func:`~flats.geom.durham_apron.chain_junctions` finds them)."""
    if network is None or network.tree is None:
        return ()
    from shapely.geometry import LineString

    out: set[int] = set()
    for e in chain:
        if e.length_ft < MIN_READ_EDGE_FT:
            continue
        line = LineString(((e.x1, e.y1), (e.x2, e.y2)))
        middle = line.interpolate(line.length / 2.0)
        ranked: list[tuple[float, int]] = []
        for raw in network.tree.query(middle, predicate="dwithin", distance=FRONT_REACH_FT):
            idx = int(raw)
            road = network.geoms[idx]
            bearing = _bearing(road, middle)
            if bearing is None or bearing_delta(e.bearing_deg, bearing) > _PARALLEL_TOL_DEG:
                continue
            ranked.append((float(road.distance(middle)), idx))
        if ranked:
            nearest = min(d for d, _ in ranked)
            out.update(i for d, i in ranked if d <= nearest + 1e-6)
    return tuple(sorted(out))


def line_rank(edge: Sequence[float], cmap: ClassMap) -> int | None:
    """One line's class rank on ``cmap``, read as every lot line is
    (:func:`flats.geom.street_class.edge_rank`): None where its sample
    points disagree or any reads nothing."""
    return edge_rank(edge, cmap)


def corner_pieces(chain: Sequence[Edge]) -> frozenset[int]:
    """The indices of ``chain``'s lines that make a rounded corner at one of
    its ends: from that end inward, each line turned at least
    :data:`CORNER_TURN_DEG` off the frontage's run (its longest line), while
    the run of them stays within :data:`CORNER_PIECE_FT`. The corner may meet
    the lot's other street or only bend toward a street the lot does not
    front; either way it is the frontage's own street turning. Empty for a
    frontage of one line."""
    if len(chain) < 2:
        return frozenset()
    run_bearing = max(chain, key=lambda e: e.length_ft).bearing_deg
    out: set[int] = set()
    n = len(chain)
    for order in (list(range(n)), list(range(n - 1, -1, -1))):
        run = 0.0
        for k in order:
            e = chain[k]
            if bearing_delta(e.bearing_deg, run_bearing) < CORNER_TURN_DEG:
                break
            run += e.length_ft
            if run > CORNER_PIECE_FT:
                break
            out.add(k)
    return frozenset(out)


def named_corners(edges: Sequence[Any]) -> tuple[tuple[tuple[float, float, float, float], ...], ...]:
    """The rounded corners of a lot, each where the lot line turns from one
    street onto another of a different name: the lines of the curve between
    the two streets' own runs, ``edges`` being the whole ring's
    (:attr:`flats.geom.edges.LotEdges.edges`), in order.

    :func:`corner_pieces` reads one frontage's end and stops at
    :data:`CORNER_PIECE_FT`; a frontage split in the middle of a curve leaves
    each half too long or too straight for it. Here the names say where the
    corner is, so the curve is followed both ways from it: every line no name
    was read on, and each line turned at least :data:`CORNER_TURN_DEG` off its
    street's run (its longest line, where longer than
    :data:`CORNER_PIECE_FT`; else every line that short). A curve longer than
    :data:`NAMED_CORNER_FT` is no corner. No lot line's name read, none
    found (FOLLOWUPS 524: unincorporated Washington 1S113BB05100, a drive on
    the curve of Whitepine Ln and Crestwood Dr, 37 ft long)."""
    n = len(edges)

    def street(e: Any) -> bool:
        return e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley

    def turned(start: int, step: int, name: str) -> list[int]:
        run = max((e for e in edges if street(e) and e.street_name == name), key=lambda e: e.length_ft)
        out: list[int] = []
        k = start
        while len(out) < n and street(edges[k]) and edges[k].street_name == name:
            straight = edges[k].length_ft > CORNER_PIECE_FT
            if run.length_ft > CORNER_PIECE_FT:
                straight = bearing_delta(edges[k].bearing_deg, run.bearing_deg) < CORNER_TURN_DEG
            if straight:
                break
            out.append(k)
            k = (k + step) % n
        return out

    found: list[tuple[tuple[float, float, float, float], ...]] = []
    for i, e in enumerate(edges):
        if not street(e) or not e.street_name:
            continue
        between: list[int] = []
        k = (i + 1) % n
        while len(between) < n and street(edges[k]) and not edges[k].street_name:
            between.append(k)
            k = (k + 1) % n
        if k == i or not street(edges[k]) or not edges[k].street_name or edges[k].street_name == e.street_name:
            continue
        curve = [edges[m] for m in (*turned(i, -1, e.street_name)[::-1], *between, *turned(k, 1, edges[k].street_name))]
        if curve and sum(x.length_ft for x in curve) <= NAMED_CORNER_FT:
            found.append(tuple((x.x1, x.y1, x.x2, x.y2) for x in curve))
    return tuple(found)


def off_corner_ft(corners: Sequence[Sequence[Sequence[float]]], mouth: Any) -> float:
    """The longest unbroken part of ``mouth`` (a drive's, along the lot line)
    on none of ``corners`` (:func:`named_corners`), in feet."""
    import shapely
    from shapely.geometry import LineString

    curves = [LineString((line[:2], line[2:])).buffer(SPOT_LINE_FT, cap_style="flat") for c in corners for line in c]
    left = shapely.line_merge(mouth.difference(shapely.union_all(curves))) if curves else mouth
    return max((g.length for g in shapely.get_parts(left)), default=0.0)


def _curve_streets(segment: Any, cmap: ClassMap) -> list[tuple[Any, frozenset[int]]]:
    """The streets in reach of one lot line, each as one merged line and the
    Metro centrelines it is made of. Two centrelines that meet end to end
    are one street where they carry the same name, or where they are the
    only two lines meeting at that node (a street that bends or is renamed
    with no other street there); otherwise each is a street of its own. A
    street that branches gives each branch."""
    import shapely
    from shapely.ops import linemerge

    lines = cmap.streets.lines
    near = cmap.streets.near(segment, CURVE_REACH_FT + CURVE_MERGE_FT)
    ends: dict[tuple[float, float], list[int]] = {}
    for i in near:
        line = lines[i]
        if line.geom_type != "LineString" or line.length <= 0:
            continue
        for x, y in (line.coords[0], line.coords[-1]):
            ends.setdefault((round(x, 1), round(y, 1)), []).append(i)
    parent = {i: i for i in near}

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for (x, y), at in ends.items():
        degree = len(cmap.streets.near(shapely.Point(x, y), 0.2))
        for a in at:
            for b in at:
                if a < b and (
                    (cmap.streets.names[a] and cmap.streets.names[a] == cmap.streets.names[b]) or degree == 2
                ):
                    parent[root(a)] = root(b)
    groups: dict[int, list[int]] = {}
    for i in near:
        if lines[i].geom_type == "LineString" and lines[i].length > 0:
            groups.setdefault(root(i), []).append(i)
    out: list[tuple[Any, frozenset[int]]] = []
    for idx in groups.values():
        parts = [lines[i] for i in idx]
        merged = linemerge(parts) if len(parts) > 1 else parts[0]
        for line in [merged] if merged.geom_type == "LineString" else shapely.get_parts(merged).tolist():
            if line.geom_type != "LineString" or line.distance(segment) > CURVE_REACH_FT:
                continue
            on = frozenset(i for i in idx if line.distance(lines[i].interpolate(0.5, normalized=True)) < 0.01)
            if on:
                out.append((line, on))
    return out


def curve_reading(edge: Sequence[float], cmap: ClassMap, lot: Any) -> tuple[int | None, str]:
    """``(rank, why)`` of one street lot line read curve-aware: the class of
    the one street that runs along the whole of it (:data:`CURVE_REACH_FT`
    and the figures after it), read at each sample point's foot on that
    street, with the street's own bearing there, as every lot line beside
    the street is read (:func:`flats.geom.street_class._drawn_rank`); None
    and the first test failed where no street, or more than one, runs along
    it, or the feet read no single rank. Never reads without the lot."""
    from shapely.geometry import LineString, Point

    from flats.geom.corridor import _along, fronts_of
    from flats.geom.street_class import _beside_each, _beside_named, _drawn_rank, _osm_agrees, _samples

    if lot is None:
        return None, "no lot polygon"
    got = _samples(edge)
    if got is None:
        return None, "no line"
    points, own = got
    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    # Only a line some point of which no centreline runs beside: where one
    # runs beside every point, the point-by-point reading stands.
    fronts = fronts_of((x1, y1, x2, y2), points, own, cmap.streets)
    if None not in fronts:
        return None, "a street beside every point"
    segment = LineString(((x1, y1), (x2, y2)))
    first, last = points[0], points[-1]
    lot_span = float(first.distance(last))
    passing: list[tuple[Any, frozenset[int], list[Any]]] = []
    why = "no street in reach"
    why_at = math.inf
    middle = segment.interpolate(0.5, normalized=True)
    for line, on in _curve_streets(segment, cmap):
        feet: list[Any] = []
        stations: list[float] = []
        offsets: list[float] = []
        failed = ""
        for p in points:
            d = float(line.distance(p))
            if d > CURVE_REACH_FT:
                failed = "out of reach"
                break
            s = float(line.project(p))
            if s <= CURVE_END_FT or s >= float(line.length) - CURVE_END_FT:
                failed = "past the street's end"
                break
            foot = line.interpolate(s)
            if bearing_delta(own, _along(line, foot)) > CURVE_TURN_DEG:
                failed = "turned off the lot line"
                break
            if lot.intersection(LineString((p, foot))).length > CURVE_LOT_CROSS_FT:
                failed = "across the lot"
                break
            feet.append(foot)
            stations.append(s)
            offsets.append(d)
        if not failed:
            steps = [b - a for a, b in zip(stations, stations[1:])]
            span = abs(stations[-1] - stations[0])
            if not (all(t > 0 for t in steps) or all(t < 0 for t in steps)):
                failed = "feet out of order"
            elif not (CURVE_SPAN_MIN * lot_span <= span <= CURVE_SPAN_MAX * lot_span):
                failed = "street's stretch out of proportion"
            elif max(offsets) - min(offsets) > CURVE_SPREAD_FT:
                failed = "offset varies"
            elif feet[0].distance(feet[-1]) <= 0 or bearing_delta(
                own, bearing_deg(feet[0].x, feet[0].y, feet[-1].x, feet[-1].y)
            ) > CURVE_CHORD_DEG:
                failed = "street's chord off the lot line"
        if failed:
            # The account is the nearest street's.
            if float(line.distance(middle)) < why_at:
                why, why_at = failed, float(line.distance(middle))
            continue
        passing.append((line, on, feet))
    if not passing:
        return None, why
    if len(passing) > 1:
        return None, "more than one street along the line"
    line, on, feet = passing[0]
    if any(s is not None and s not in on for s in fronts):
        return None, "another street beside a point"
    # Nothing else nearer the lot line than the street it is read off.
    for p, foot in zip(points, feet):
        d = float(p.distance(foot))
        for i in cmap.streets.near(p, d):
            if i not in on and float(cmap.streets.lines[i].distance(p)) < d - 0.5:
                return None, "another street nearer"
    ranks: set[int | None] = set()
    for foot in feet:
        s = min(on, key=lambda i: float(cmap.streets.lines[i].distance(foot)))
        along = _along(line, foot)
        here = Point(foot.x, foot.y)
        if cmap.by_name:
            s_at, lines = _beside_named(here, along, cmap, s)
        else:
            s_at, lines = _beside_each([here], along, cmap, [s])[0]
        rank, if_agreed = _drawn_rank(s_at, lines, cmap)
        if rank is not None and if_agreed and not _osm_agrees([here], along, [s], cmap):
            rank = None
        ranks.add(rank)
        if rank is None or len(ranks) > 1:
            return None, "the street's class not read"
    return ranks.pop(), "read along the curve"


def curve_rank(edge: Sequence[float], cmap: ClassMap, lot: Any) -> int | None:
    """:func:`curve_reading`'s rank alone."""
    return curve_reading(edge, cmap, lot)[0]


def divided_reading(edge: Sequence[float], cmap: ClassMap) -> tuple[int | None, str]:
    """``(rank, why)`` of one street lot line on a divided street
    (:data:`DIVIDED_GAP_FT`): the rank of the TSP lines running between the
    carriageway the line fronts and the same-named far carriageway, read at
    every sample point, all agreeing; None and why where any point does
    not read so. Only on a map whose lines carry no names (a named map
    reads by name, :func:`flats.geom.street_class._beside_named`), and only
    where no TSP line already lies on the near carriageway (the
    point-by-point reading stands there)."""
    from shapely.geometry import LineString

    from flats.geom.corridor import CORRIDOR_REACH_FT, abreast_of, fronts_of
    from flats.geom.street_class import _beside_each, _samples

    if cmap.by_name:
        return None, "a map read by name"
    got = _samples(edge)
    if got is None:
        return None, "no line"
    points, own = got
    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    fronts = fronts_of((x1, y1, x2, y2), points, own, cmap.streets)
    if None in fronts:
        return None, "no street beside a point"
    if any(lines for _, lines in _beside_each(points, own, cmap, fronts)):
        return None, "a TSP line on the near carriageway"
    streets = abreast_of(points, own, cmap.streets, CORRIDOR_REACH_FT)
    tsp = abreast_of(points, own, cmap.lines, CORRIDOR_REACH_FT)
    ranks: set[int | None] = set()
    for p, s, near_streets, near_tsp in zip(points, fronts, streets, tsp):
        name = cmap.streets.names[s]  # type: ignore[index]
        if not name:
            return None, "the street carries no name"
        street = cmap.streets.lines[s]  # type: ignore[index]
        foot = street.interpolate(street.project(p))
        own_gap = float(street.distance(p))
        far = [
            j for j, gap in near_streets
            if j != s and cmap.streets.names[j] == name and gap > own_gap
        ]
        if len(far) != 1:
            return None, "no single far carriageway"
        other = cmap.streets.lines[far[0]]
        far_foot = other.interpolate(other.project(p))
        across = LineString((foot, far_foot))
        if across.length > DIVIDED_GAP_FT or LineString((p, far_foot)).distance(foot) > 1.0:
            return None, "the carriageways not side by side"
        # Nothing else drawn between the carriageways but the middle line.
        between_streets = [j for j, _ in near_streets if j not in (s, far[0]) and cmap.streets.lines[j].intersects(across)]
        if between_streets:
            return None, "another street between the carriageways"
        middle = [i for i, gap in near_tsp if own_gap < gap and cmap.lines.lines[i].intersects(across)]
        if not middle:
            return None, "no TSP line between the carriageways"
        found = {cmap.ranks[i] for i in middle}
        ranks |= found
        if None in ranks or len(ranks) > 1:
            return None, "the middle line's class not read"
    return ranks.pop(), "read between the carriageways"


def end_run(edge: Sequence[float], cmap: ClassMap) -> int | str | None:
    """One street lot line that runs on past the drawn end of the street it
    is beside, read by that street (lane drive-spacing-unread, 2026-12-19):
    a lot at the end of a dead-end street or private lane whose line goes on
    beyond the centreline's end, so the points past it have no street beside
    them and the point-by-point reading (:func:`line_rank`) gives nothing.

    Read only where every part of that is plain:

    * at least :data:`END_RUN_MIN_READ` of the sample points are beside a
      street, all of them in one run from one end of the line, the rest in
      one run to the other end (a gap in the middle, or none beside at both
      ends, is not read);
    * the points beside a street are beside one street (one centreline, or
      lines of one name);
    * that street has a drawn end no other line meets
      (:data:`END_RUN_NODE_FT`) within :data:`END_RUN_REACH_FT` of both the
      last point beside it and the first point past it: the street ends
      there;
    * within :data:`END_RUN_REACH_FT` of every point past it, no other
      street of any kind (Metro's file, every type) and no TSP line that is
      not on the street the line is beside, nor that street's own TSP line
      running on past its drawn end (nearer the point than the end, by more
      than :data:`END_RUN_LINE_SLACK_FT`): nothing past the end that the
      line could front instead.

    Then the class is the street's, read at the points beside it as every
    lot line is (:func:`flats.geom.street_class._drawn_rank`, with
    OpenStreetMap's agreement where the map asks it); one rank, or None. A
    private road or drive (every point beside it RLIS 1700 / 1800, no TSP
    line on it) gives :data:`END_RUN_PRIVATE` for :func:`chain_private`."""
    from shapely.geometry import Point

    from flats.geom.corridor import fronts_of
    from flats.geom.dedication import PRIVATE_TYPES
    from flats.geom.street_class import _beside_each, _drawn_rank, _osm_agrees, _rank_of, _samples

    got = _samples(edge)
    if got is None:
        return None
    points, own = got
    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    fronts = fronts_of((x1, y1, x2, y2), points, own, cmap.streets)
    pattern = "".join("n" if s is None else "r" for s in fronts)
    beside = pattern.count("r")
    if beside < END_RUN_MIN_READ or beside == len(pattern):
        return None
    if "n" in pattern.strip("n") or (pattern[0] == "n" and pattern[-1] == "n"):
        return None
    on = [s for s in fronts if s is not None]
    if len(set(on)) > 1:
        keys = {street_key(cmap.streets.names[s]) for s in on}
        if len(keys) != 1 or "" in keys:
            return None
    past = [k for k, s in enumerate(fronts) if s is None]
    first_past = points[past[0]] if pattern[0] == "r" else points[past[-1]]
    last_beside = points[past[0] - 1] if pattern[0] == "r" else points[past[-1] + 1]
    ends_here = False
    for s in set(on):
        line = cmap.streets.lines[s]
        if line.geom_type != "LineString":
            return None
        for c in (line.coords[0], line.coords[-1]):
            end = Point(c[0], c[1])
            if any(i != s for i in cmap.streets.near(end, END_RUN_NODE_FT)):
                continue
            if end.distance(first_past) <= END_RUN_REACH_FT and end.distance(last_beside) <= END_RUN_REACH_FT:
                ends_here = True
    if not ends_here:
        return None
    read_points = [points[k] for k, s in enumerate(fronts) if s is not None]
    readings = _beside_each(read_points, own, cmap, on)
    tsp_on = {i for _, lines in readings for i in lines}
    street_set = set(on)
    for k in past:
        p = points[k]
        if any(i not in street_set for i in cmap.streets.near(p, END_RUN_REACH_FT)):
            return None
        # The street's own class line may end there too, but never run on
        # nearer the point than the street's drawn end: a class line past
        # the end draws a street the centrelines leave out.
        end_off = min(cmap.streets.lines[s].distance(p) for s in street_set)
        for i in cmap.lines.near(p, END_RUN_REACH_FT):
            if i not in tsp_on or cmap.lines.lines[i].distance(p) < end_off - END_RUN_LINE_SLACK_FT:
                return None
    if not cmap.by_name and cmap.types and not tsp_on and all(cmap.types[s] in PRIVATE_TYPES for s in on):
        return END_RUN_PRIVATE
    ranks: set[int] = set()
    quiet: list[tuple[Any, int]] = []
    for p, s, (s_read, lines) in zip(read_points, on, readings):
        if cmap.by_name:
            rank, if_agreed = _rank_of(p, own, s_read, lines, cmap), False
        else:
            rank, if_agreed = _drawn_rank(s, lines, cmap)
        if rank is None:
            return None
        ranks.add(rank)
        if if_agreed:
            quiet.append((p, s))
    if len(ranks) != 1:
        return None
    if quiet and not _osm_agrees([p for p, _ in quiet], own, [s for _, s in quiet], cmap):
        return None
    return ranks.pop()


def end_run_kept(edge: Sequence[float], cmap: ClassMap) -> tuple[float, float, float, float] | None:
    """The part of a lot line read by :func:`end_run` that is beside the
    street: from its end beside the street to the last sample point beside
    it, ``(x1, y1, x2, y2)`` in the line's own direction. None where
    :func:`end_run` reads nothing. A drive is placed only on that part: past
    the street's end the line fronts no street a drive could meet."""
    if end_run(edge, cmap) is None:
        return None
    from flats.geom.corridor import fronts_of
    from flats.geom.street_class import _samples

    got = _samples(edge)
    if got is None:
        return None
    points, own = got
    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    fronts = fronts_of((x1, y1, x2, y2), points, own, cmap.streets)
    beside = [k for k, s in enumerate(fronts) if s is not None]
    if fronts[0] is not None:
        last = points[beside[-1]]
        return x1, y1, float(last.x), float(last.y)
    last = points[beside[0]]
    return float(last.x), float(last.y), x2, y2


def trim_end_runs(chain: Sequence[Edge], cmap: ClassMap | None) -> list[Edge] | None:
    """``chain`` with each line :func:`end_run` reads cut back to the part
    beside the street (:func:`end_run_kept`), so the drive's spot and its
    distances are measured only where the line fronts the street. The part
    past the street's end must lie at the chain's own end; a line read so
    in the middle of a chain, or a cut that leaves the chain broken, gives
    None (unread)."""
    if cmap is None:
        return list(chain)
    out = list(chain)
    for k, e in enumerate(chain):
        if e.length_ft < MIN_READ_EDGE_FT:
            continue
        kept = end_run_kept((e.x1, e.y1, e.x2, e.y2), cmap)
        if kept is None:
            continue
        cut_start = (kept[0], kept[1]) != (e.x1, e.y1)
        if (cut_start and k != 0) or (not cut_start and k != len(chain) - 1):
            return None
        length = math.hypot(kept[2] - kept[0], kept[3] - kept[1])
        out[k] = replace(e, x1=kept[0], y1=kept[1], x2=kept[2], y2=kept[3], length_ft=length)
    return out


def chain_class(
    chain: Sequence[Edge],
    cmap: ClassMap | None,
    rules: SpacingRules,
    lot: Any | None = None,
    how: set[str] | None = None,
    seen: list[int] | None = None,
) -> str | None:
    """The code's class of the street one frontage chain is on; None unread.

    A line of a rounded corner at the frontage's end (:func:`corner_pieces`,
    20 ft or less, turned off the frontage's run) that reads no class is left
    out, and the frontage takes the class the rest of its line reads (rel16
    Multnomah read, finding 4: the corner's chord read no street and left the
    whole frontage unread). Any other line that reads nothing still leaves it
    unread, and so does a frontage whose only read lines are its corner.

    With the ``lot`` polygon, a line no street runs beside point by point is
    read curve-aware (:func:`curve_rank`): the one street running along the
    whole of it; else, on a divided street, off the line drawn between its
    carriageways (:func:`divided_reading`); else, where it runs on past the
    end of the street it is beside, by that street (:func:`end_run`); or
    unread. ``how`` gathers ``"curve"``, ``"divided"`` and ``"end_run"`` for
    the readings that gave a line's class; ``seen`` takes the map rank of
    every line, where the frontage reads."""
    if cmap is None:
        return None
    spec = spec_of(rules.map)
    corner = corner_pieces(chain)
    ranks: list[int] = []
    skipped = False
    off_corner = False
    for k, e in enumerate(chain):
        if e.length_ft < MIN_READ_EDGE_FT:
            continue
        rank = line_rank((e.x1, e.y1, e.x2, e.y2), cmap)
        if rank is None and lot is not None:
            rank = curve_rank((e.x1, e.y1, e.x2, e.y2), cmap, lot)
            if rank is not None and how is not None:
                how.add("curve")
            if rank is None:
                rank = divided_reading((e.x1, e.y1, e.x2, e.y2), cmap)[0]
                if rank is not None and how is not None:
                    how.add("divided")
            if rank is None:
                run = end_run((e.x1, e.y1, e.x2, e.y2), cmap)
                rank = run if isinstance(run, int) else None
                if rank is not None and how is not None:
                    how.add("end_run")
        if rank is None:
            if k in corner:
                skipped = True
                continue
            return None
        ranks.append(rank)
        off_corner = off_corner or k not in corner
    if skipped and not off_corner:
        return None
    if not ranks:
        return None
    if seen is not None:
        seen.extend(ranks)
    return rules.class_of_rank(max(ranks), spec)


def around_class(chain: Sequence[Edge], cmap: ClassMap, rules: SpacingRules, lot: Any) -> str | None:
    """The class of a frontage :func:`chain_class` leaves unread, each line of
    it that reads nothing beside it taking the one class every street about
    it reads (:func:`~flats.geom.one_class_around.rank_around`); the busiest
    of its lines, None where any reads neither way."""
    ranks: list[int] = []
    for e in chain:
        if e.length_ft < MIN_READ_EDGE_FT:
            continue
        edge = (e.x1, e.y1, e.x2, e.y2)
        rank = line_rank(edge, cmap)
        if rank is None:
            rank = curve_rank(edge, cmap, lot)
        if rank is None:
            rank = rank_around(edge, cmap)
        if rank is None:
            return None
        ranks.append(rank)
    return rules.class_of_rank(max(ranks), spec_of(rules.map)) if ranks else None


def chain_private(chain: Sequence[Edge], cmap: ClassMap | None, past_end: bool = True) -> bool:
    """Whether one frontage chain is on a private road or drive: at every
    sample point of every line of it at least :data:`MIN_READ_EDGE_FT` long
    (a rounded corner's chord aside, as :func:`chain_class` reads), the
    street the line abuts is a Metro private road or driveway (RLIS 1700 /
    1800, :data:`flats.geom.dedication.PRIVATE_TYPES`) on which the TSP map
    draws no line. Any point beside a public street, beside none, or beside
    a line the map draws, and the chain is not read as private.

    A line the map draws only with no type (:attr:`ClassSpec.untyped`:
    Oregon City's "Unclassified - In Area, but not a valid street", West
    Linn's CITYCLASS 10, Milwaukie's blank) counts as no line, as
    :func:`flats.geom.street_class._drawn_rank` reads it (Steph 2026-12-07,
    2026-12-07-untyped-street-both-agree: such a line "is read as a street
    the map omits"); a typed line beside it keeps it drawn (FOLLOWUPS 294).

    A line that runs on past the end of the private road it is beside, with
    nothing else beside it there (:func:`end_run`, :data:`END_RUN_PRIVATE`),
    counts as on the private road (lane drive-spacing-unread); not with
    ``past_end`` False, the reading before that lane."""
    if cmap is None or cmap.by_name or not cmap.types:
        return False
    from flats.geom.dedication import PRIVATE_TYPES
    from flats.geom.street_class import _beside_each, _samples

    untyped_read = bool(cmap.untyped) and cmap.unlisted is not None
    corner = corner_pieces(chain)
    read = False
    for k, e in enumerate(chain):
        if e.length_ft < MIN_READ_EDGE_FT or k in corner:
            continue
        got = _samples((e.x1, e.y1, e.x2, e.y2))
        if got is None:
            return False
        points, own = got
        for s, lines in _beside_each(points, own, cmap):
            if lines and untyped_read and all(cmap.untyped[i] for i in lines):
                lines = []
            if s is None or lines or cmap.types[s] not in PRIVATE_TYPES:
                # A line running on past the private lane's end, nothing
                # else beside it there (:func:`end_run`), is on the lane.
                if past_end and end_run((e.x1, e.y1, e.x2, e.y2), cmap) == END_RUN_PRIVATE:
                    break
                return False
        read = True
    return read


#: The register entry the part-frontage reading rests on (:func:`partial_reading`).
PARTIAL_RULING = "2026-12-19-driveway-spacing-part-frontage"


def _cut(chain: Sequence[Edge], start: float, stop: float) -> tuple[Edge, ...]:
    """The stretch of ``chain`` from ``start`` to ``stop`` feet along it,
    as edges: a line cut where the stretch begins or ends inside it."""
    out: list[Edge] = []
    at = 0.0
    for e in chain:
        lo, hi = at, at + e.length_ft
        at = hi
        a, b = max(lo, start), min(hi, stop)
        if b - a <= 1e-6:
            continue
        f0, f1 = (a - lo) / e.length_ft, (b - lo) / e.length_ft
        x1, y1 = e.x1 + (e.x2 - e.x1) * f0, e.y1 + (e.y2 - e.y1) * f0
        x2, y2 = e.x1 + (e.x2 - e.x1) * f1, e.y1 + (e.y2 - e.y1) * f1
        out.append(replace(e, x1=x1, y1=y1, x2=x2, y2=y2, length_ft=b - a))
    return tuple(out)


def partial_reading(
    chain: Sequence[Edge], cmap: ClassMap | None, rules: SpacingRules, seen: list[int] | None = None
) -> tuple[tuple[Edge, ...], str | None, bool] | None:
    """A frontage only part of which a street runs beside, read on that part
    alone (FOLLOWUPS 297 (a) and (b); lane proposal :data:`PARTIAL_RULING`):
    ``(stretch, class, private)``, or None where it is not so read. On an entry
    with ``private_roads`` (Portland) the class of a private road's stretch is
    None: the code reaches no drive there, so only where the drive goes is read.

    Each line of the chain is read as :func:`chain_class` reads it; a line
    that reads no class is read point by point (the same sample points
    :func:`flats.geom.street_class.edge_rank` reads). A point beside no street
    at all (a lot line past a street's end, a cul-de-sac bulb, a private drive
    that stops short) reads nothing; every other point must read: a street's
    class as :func:`flats.geom.street_class.edge_rank` reads it (OpenStreetMap's
    agreement asked where the map's omitted-street reading needs it), or,
    where the entry holds ``private_class``, a private road or drive no typed
    map line is on (:func:`chain_private`). Any point beside a street that
    reads no class, a private road mixed with a public street, or a stretch
    beside no street BETWEEN two read stretches, and the frontage stays
    unread. The class is the busiest read (as :func:`chain_class`), or the
    private class.

    The stretch is the chain cut from its first read point to its last
    (a wholly read line counts to its ends; beside a sample point that reads
    no street, the reading is followed foot by foot toward it, and the
    stretch runs on only over points that read the same), so the driveway is placed only
    where a street runs beside the lot; it must hold the full
    :data:`PASS_APRON_FT` apron with :data:`PASS_INSET_FT` at each end, else
    the frontage stays unread. It is then spaced as any frontage
    (:func:`_chain_reading`): nothing is cleared that the code's figures
    would not clear on a frontage of that length. ``seen`` takes the map
    rank of every line and point read."""
    if cmap is None or cmap.by_name or not cmap.types:
        return None
    from flats.geom.corridor import fronts_of
    from flats.geom.dedication import PRIVATE_TYPES
    from flats.geom.street_class import _beside_each, _drawn_rank, _osm_agrees, _samples

    spec = spec_of(rules.map)
    untyped_read = bool(cmap.untyped) and cmap.unlisted is not None
    corner = corner_pieces(chain)
    bad = ("bad",)

    def read_point(s: int | None, lines: Sequence[int]) -> tuple[Any, ...] | None:
        # None: beside no street; ``bad``: beside a street that reads no
        # class (or a private road the entry does not read); else the
        # reading, ``("private",)`` or ``("rank", rank, quiet)``.
        if s is None:
            return None
        drawn = [] if lines and untyped_read and all(cmap.untyped[i] for i in lines) else list(lines)
        if cmap.types[s] in PRIVATE_TYPES and not drawn:
            return bad if rules.private_class is None and rules.private_roads is None else ("private",)
        r, if_agreed = _drawn_rank(s, list(lines), cmap)
        return bad if r is None else ("rank", r, if_agreed)

    def edge_point(e: Edge, f: float) -> Any:
        from shapely.geometry import Point

        return Point(e.x1 + (e.x2 - e.x1) * f, e.y1 + (e.y2 - e.y1) * f)

    ranks: list[int] = []
    private = False
    # Feet along the chain of every point read (a wholly read line, both its
    # ends) and of every point beside no street.
    read_at: list[float] = []
    none_at: list[float] = []
    at = 0.0
    for k, e in enumerate(chain):
        start, at = at, at + e.length_ft
        if e.length_ft < MIN_READ_EDGE_FT:
            continue
        rank = line_rank((e.x1, e.y1, e.x2, e.y2), cmap)
        if rank is not None:
            ranks.append(rank)
            read_at += [start, at]
            continue
        got = _samples((e.x1, e.y1, e.x2, e.y2))
        if got is None:
            return None
        points, own = got
        fronts = fronts_of((e.x1, e.y1, e.x2, e.y2), points, own, cmap.streets)
        n = len(points)
        reads = [read_point(s, lines) for s, lines in _beside_each(points, own, cmap, fronts)]
        if bad in reads:
            return None
        quiet = [j for j, r in enumerate(reads) if r is not None and r[0] == "rank" and r[2]]
        if quiet and not _osm_agrees(
            [points[j] for j in quiet], own, [fronts[j] for j in quiet], cmap  # type: ignore[misc]
        ):
            return None
        if k in corner and all(r is None for r in reads):
            continue  # a rounded corner's chord beside no street
        for j, r in enumerate(reads):
            station = start + e.length_ft * (j + 1) / (n + 1)
            if r is None:
                none_at.append(station)
                continue
            if r[0] == "private":
                private = True
            else:
                ranks.append(r[1])
            read_at.append(station)
            # Where the next sample along reads no street, the street's
            # reach is found foot by foot toward it: the stretch runs on to
            # the last point that reads the same, and stops at the first
            # that does not (OpenStreetMap asked again where it must be).
            for step in (-1, 1):
                nb = j + step
                if not 0 <= nb < n or reads[nb] is not None:
                    continue
                gap = e.length_ft / (n + 1)
                foot = 1.0
                while foot < gap:
                    f = (j + 1 + step * foot / gap) / (n + 1)
                    pt = edge_point(e, f)
                    (s1, l1), = _beside_each([pt], own, cmap)
                    if read_point(s1, l1) != r or (
                        r[0] == "rank" and r[2] and not _osm_agrees([pt], own, [s1], cmap)  # type: ignore[list-item]
                    ):
                        break
                    read_at.append(station + step * foot)
                    foot += 1.0
    if not read_at or not none_at:
        return None  # wholly read (chain_class's) or wholly unread
    if private and ranks:
        return None
    lo, hi = min(read_at), max(read_at)
    if any(lo < st < hi for st in none_at):
        return None
    if hi - lo < PASS_APRON_FT + 2 * PASS_INSET_FT:
        return None
    cls: str | None
    if private:
        cls = rules.private_class.word if rules.private_class is not None else None
    else:
        cls = rules.class_of_rank(max(ranks), spec)
        if cls is None:
            return None
        if seen is not None:
            seen.extend(ranks)
    return _cut(chain, lo, hi), cls, private


def cross_class(
    network: StreetNetwork, others: Sequence[int], point: tuple[float, float],
    cmap: ClassMap | None, rules: SpacingRules, industrial: IndustrialReach | None = None,
) -> str | None:
    """The class of the street meeting the frontage street at ``point``: each
    crossing line read just past the intersection, both ways, the busiest
    reading winning; None where any leg reads nothing, or where it reads
    neither collector nor arterial and may be an industrial street."""
    if cmap is None:
        return None
    from shapely.geometry import Point

    spec = spec_of(rules.map)
    at_point = Point(point)
    ranks: list[int] = []
    for idx in others:
        road = network.geoms[idx]
        length = float(road.length)
        at = float(road.project(at_point))
        for sign in (1.0, -1.0):
            room = (length - at) if sign > 0 else at
            if room < CROSS_FROM_FT + MIN_READ_EDGE_FT:
                continue
            a = at + sign * CROSS_FROM_FT
            b = at + sign * min(CROSS_TO_FT, room)
            pa = road.interpolate(a)
            pb = road.interpolate(b)
            dx, dy = pb.x - pa.x, pb.y - pa.y
            run = math.hypot(dx, dy)
            if run < MIN_READ_EDGE_FT:
                continue
            nx, ny = -dy / run * CROSS_OFFSET_FT, dx / run * CROSS_OFFSET_FT
            rank = line_rank((pa.x + nx, pa.y + ny, pb.x + nx, pb.y + ny), cmap)
            if rank is None:
                return None
            ranks.append(rank)
    if not ranks:
        return None
    got = rules.class_of_rank(max(ranks), spec)
    if (
        got is not None
        and rules.industrial is not None
        and got not in rules.frontage
        and (industrial or NO_INDUSTRIAL_READ).may_be(network, others)
    ):
        return None
    return got


@dataclass(frozen=True)
class Fabric:
    """The private lots of the taxlot fabric, indexed: the county's own lot
    lines, between which a street's right-of-way runs (as
    :mod:`flats.geom.row_width` reads it, coordinator 2026-12-05)."""

    polys: tuple[Any, ...]
    tree: Any
    #: :func:`fabric_half_width`'s readings, keyed by the exact junction point
    #: AND the crossing lines read there: one junction is read for a different
    #: street from each frontage that meets it, so a key of the point alone
    #: handed a lot the width read for its neighbour's cross street -- its own
    #: frontage street's -- and the answer turned on which lot of the batch
    #: came first (rel18-repro, 2026-12-11).
    memo: dict[tuple[float, float, tuple[int, ...]], float | None] = field(
        default_factory=dict, compare=False, hash=False
    )

    @classmethod
    def build(cls, polys: Sequence[Any]) -> Fabric:
        import shapely

        return cls(tuple(polys), shapely.STRtree(list(polys)))

    def first_hit(self, x: float, y: float, ux: float, uy: float) -> float | None:
        """Distance from ``(x, y)`` along ``(ux, uy)`` to the first private
        lot within :data:`CROSS_ROW_RAY_FT`; 0.0 where the point is inside
        one; None where the ray meets none."""
        from shapely.geometry import LineString, Point

        origin = Point(x, y)
        ray = LineString([(x, y), (x + ux * CROSS_ROW_RAY_FT, y + uy * CROSS_ROW_RAY_FT)])
        best: float | None = None
        for i in self.tree.query(ray, predicate="intersects"):
            poly = self.polys[int(i)]
            if poly.contains(origin):
                return 0.0
            hit = ray.intersection(poly)
            if hit.is_empty:
                continue
            d = float(origin.distance(hit))
            best = d if best is None else min(best, d)
        return best


def load_fabric(path: Path | None) -> Fabric | None:
    """The private lots of the taxlot fabric at ``path`` (quadfit s1's
    ``s1_lots.parquet``); None where it is not there (every cross street
    keeps the width the row holds)."""
    if path is None or not Path(path).is_file():
        return None
    polys, tree = private_lots(Path(path))
    return Fabric(tuple(polys), tree)


def private_lots(path: Path) -> tuple[Any, Any]:
    """The private lots of the taxlot fabric at ``path`` and their index, read
    once for the readings of a run that ask (:func:`forget_lots`)."""
    st = path.stat()
    return _private_lots(str(path), st.st_size, st.st_mtime_ns)


@functools.lru_cache(maxsize=1)
def _private_lots(path: str, size: int, mtime_ns: int) -> tuple[Any, Any]:
    import pandas as pd
    import shapely

    from flats.ingest.normalize import NOT_A_TAXLOT_RE

    frame = pd.read_parquet(path, columns=["TLID", "wkb"])
    private = ~frame["TLID"].astype(str).str.contains(NOT_A_TAXLOT_RE.pattern, regex=True).to_numpy()
    polys = shapely.from_wkb(frame.loc[private, "wkb"].to_numpy())
    return polys, shapely.STRtree(polys)


def forget_lots() -> None:
    """Let go of the fabric :func:`private_lots` holds."""
    _private_lots.cache_clear()


def fabric_half_width(
    network: StreetNetwork, others: Sequence[int], point: tuple[float, float], fabric: Fabric | None
) -> float | None:
    """The half right-of-way of the street meeting the frontage street at
    ``point``, read off the taxlot fabric (driveway-unread-2, 2026-12-05).

    At :data:`CROSS_ROW_AT_FT` along each crossing line, both ways from the
    junction, a ray is cast square to it on each side to the first private
    lot: the lots' lines are the right-of-way's (the coordinator's
    2026-12-05 Gladstone check read the platted widths to the foot). The
    reading is the LARGEST distance from the centreline to a lot over every
    place both sides read -- the farther side, wherever the centreline is
    drawn off the middle -- so it is never narrower than the right-of-way
    on the lot's side. None (unmeasured) where fewer than
    :data:`CROSS_ROW_MIN_READ` places read, or any place finds a lot within
    :data:`CROSS_ROW_NEAR_FT` of the centreline (a lot drawn into the road),
    or the reading is under :data:`CROSS_ROW_MIN_HALF_FT`."""
    if fabric is None or not others:
        return None
    key = (float(point[0]), float(point[1]), tuple(sorted(int(k) for k in others)))
    if key in fabric.memo:
        return fabric.memo[key]
    from shapely.geometry import Point

    at_point = Point(point)
    reads: list[float] = []
    got: float | None = None
    near = False
    for idx in others:
        road = network.geoms[idx]
        length = float(road.length)
        at = float(road.project(at_point))
        for sign in (1.0, -1.0):
            for f in CROSS_ROW_AT_FT:
                s = at + sign * f
                if not 5.0 < s < length - 5.0:
                    continue
                p, a, b = road.interpolate(s), road.interpolate(s - 5.0), road.interpolate(s + 5.0)
                dx, dy = b.x - a.x, b.y - a.y
                run = math.hypot(dx, dy)
                if run <= 0:
                    continue
                nx, ny = -dy / run, dx / run
                left = fabric.first_hit(p.x, p.y, nx, ny)
                right = fabric.first_hit(p.x, p.y, -nx, -ny)
                if left is None or right is None:
                    continue
                if min(left, right) < CROSS_ROW_NEAR_FT:
                    near = True
                    break
                reads.append(max(left, right))
            if near:
                break
        if near:
            break
    if not near and len(reads) >= CROSS_ROW_MIN_READ and max(reads) >= CROSS_ROW_MIN_HALF_FT:
        got = max(reads)
    fabric.memo[key] = got
    return got


def cross_abuts_lot(
    chain: Sequence[Edge], network: StreetNetwork, others: Sequence[int], point: tuple[float, float]
) -> bool:
    """Whether a crossing line at ``point`` runs on into the lot's side of
    the frontage street (driveway-unread-2, 2026-12-05).

    Only then can the lot bound the cross street's right-of-way
    (:func:`lot_half_width`): a street meeting from ACROSS the frontage
    street (a "T" whose stem is on the far side) has its right-of-way on the
    far side, and the lot's corner says nothing of its width. The lot's side
    is the direction from ``point`` to the nearest point of the frontage; a
    crossing line runs into it where a point :data:`CROSS_ABUT_PROBE_FT`
    along it, either way, lies more than half that far toward the lot."""
    from shapely.geometry import MultiLineString, Point
    from shapely.ops import nearest_points

    if not chain or not others:
        return False
    at = Point(point)
    front = MultiLineString([[(e.x1, e.y1), (e.x2, e.y2)] for e in chain])
    near = nearest_points(front, at)[0]
    vx, vy = near.x - point[0], near.y - point[1]
    run = math.hypot(vx, vy)
    if run <= 1.0:
        return False
    vx, vy = vx / run, vy / run
    for idx in others:
        road = network.geoms[idx]
        s0 = float(road.project(at))
        for s in (s0 - CROSS_ABUT_PROBE_FT, s0 + CROSS_ABUT_PROBE_FT):
            if not 0.0 <= s <= float(road.length):
                continue
            p = road.interpolate(s)
            if (p.x - point[0]) * vx + (p.y - point[1]) * vy > CROSS_ABUT_PROBE_FT / 2:
                return True
    return False


def cross_from_across(
    chain: Sequence[Edge], network: StreetNetwork, others: Sequence[int], point: tuple[float, float]
) -> bool:
    """Whether every crossing line at ``point`` runs off to the FAR side of
    the frontage street and none into the lot's (Steph 2026-12-09, Portland:
    the lot facing the top of a "T" has no corner of its own there).

    The other half of :func:`cross_abuts_lot`, read the same way but proven
    rather than assumed: each line must have a point
    :data:`CROSS_ABUT_PROBE_FT` along it, one way or the other, lying more
    than half that far away from the lot, and no such point lying more than
    half that far toward it. A line too short to probe, one meeting so
    obliquely that neither point is clear of the frontage street, or no
    crossing line at all: not proven, False (the junction stays one the
    driveway is spaced from)."""
    from shapely.geometry import MultiLineString, Point
    from shapely.ops import nearest_points

    if not chain or not others:
        return False
    if cross_abuts_lot(chain, network, others, point):
        return False
    at = Point(point)
    front = MultiLineString([[(e.x1, e.y1), (e.x2, e.y2)] for e in chain])
    near = nearest_points(front, at)[0]
    vx, vy = near.x - point[0], near.y - point[1]
    run = math.hypot(vx, vy)
    if run <= 1.0:
        return False
    vx, vy = vx / run, vy / run
    for idx in others:
        road = network.geoms[idx]
        s0 = float(road.project(at))
        far = False
        for s in (s0 - CROSS_ABUT_PROBE_FT, s0 + CROSS_ABUT_PROBE_FT):
            if not 0.0 <= s <= float(road.length):
                continue
            p = road.interpolate(s)
            if (p.x - point[0]) * vx + (p.y - point[1]) * vy < -CROSS_ABUT_PROBE_FT / 2:
                far = True
        if not far:
            return False
    return True


def lot_half_width(chain: Sequence[Edge], station: float, half_width: float) -> float:
    """The cross street's half right-of-way at ``station``, as measured off
    the lot where it can be (driveway-unread-2, 2026-12-05).

    A tax lot is private land, so a cross street meeting the frontage street
    past the end of the lot's frontage has its right-of-way line no farther
    from its centreline, along the frontage, than the lot's own corner. On
    a corner lot that corner IS the right-of-way line (the code's "corner
    of a lot where two streets intersect", Portland TRN-10.40 D.1). The
    corner is taken at the end of the frontage's straight run, short of a
    rounded corner (:func:`corner_pieces`; TRN-10.40 D.1 keeps a driveway out
    of the curve), which makes the width larger, never smaller. The
    smaller of that and ``half_width`` (measured, or the 40 ft default) is
    returned; a junction inside the frontage (the top of a "T"), or a lot
    that stops within :data:`LOT_HALF_FLOOR_FT` of the cross centreline
    (it may be drawn into the road), keeps ``half_width``."""
    if not chain:
        return half_width
    length = sum(e.length_ft for e in chain)
    corner = corner_pieces(chain)
    lead = 0.0
    for k in range(len(chain)):
        if k not in corner:
            break
        lead += chain[k].length_ft
    tail = 0.0
    for k in range(len(chain) - 1, -1, -1):
        if k not in corner:
            break
        tail += chain[k].length_ft
    if station <= 0.0:
        gap, room = -station, lead - station
    elif station >= length:
        gap, room = station - length, station - (length - tail)
    else:
        return half_width
    if gap < LOT_HALF_FLOOR_FT:
        return half_width
    return min(half_width, room)


def own_side_half(
    chain: Sequence[Edge], station: float, point: tuple[float, float], fabric: Fabric | None
) -> float | None:
    """The cross street's half right-of-way on the LOT'S side of the frontage
    street, read along the lot's own block (FOLLOWUPS 616): how far short of
    the crossing centreline (``station``, along the frontage's line run
    straight on) the private lots stop.

    The codes measured from a right-of-way line measure from the one the
    drive's own side of the street meets (Portland TRN-10.40 D.1 "the corner
    of a lot where two streets intersect", Hillsboro Figure 230.6's Point A,
    Oregon City 16.12.035 A.3 "on the same side of the road"), and that is
    where the block's lots end. :func:`fabric_half_width` takes the widest
    reading of either side, a block away on both, so a far corner cut back or
    a street that jogs widens it (4705 NE 62nd Ave, 73 ft for a 25 ft half).

    A line :data:`OWN_SIDE_IN_FT` inside the lots is followed from the
    frontage's end toward the crossing street, and the FIRST ground on it no
    private lot covers is taken as the street's: a rounded corner, a lot set
    back, a walk or an alley before it all make the width larger, never
    smaller. Never under :data:`CROSS_ROW_MIN_HALF_FT`. None (not measured)
    where the crossing street meets inside the frontage, or the lots run to
    within :data:`LOT_HALF_FLOOR_FT` of its centreline (a lot drawn into the
    road, a street on private ground)."""
    if fabric is None or not chain:
        return None
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union

    length = sum(e.length_ft for e in chain)
    long = [e for e in chain if e.length_ft >= MIN_READ_EDGE_FT]
    if not long:
        return None
    if station < 0.0:
        gap, e, ax, ay, sign = -station, long[0], chain[0].x1, chain[0].y1, -1.0
    elif station > length:
        gap, e, ax, ay, sign = station - length, long[-1], chain[-1].x2, chain[-1].y2, 1.0
    else:
        return None
    ux, uy = sign * (e.x2 - e.x1) / e.length_ft, sign * (e.y2 - e.y1) / e.length_ft
    nx, ny = -uy, ux
    side = (point[0] - ax) * nx + (point[1] - ay) * ny
    if abs(side) < CROSS_ROW_NEAR_FT:
        return None
    if side > 0.0:
        nx, ny = -nx, -ny
    bx, by = ax + nx * OWN_SIDE_IN_FT, ay + ny * OWN_SIDE_IN_FT
    line = LineString([(bx, by), (bx + ux * gap, by + uy * gap)])
    lots = [fabric.polys[int(i)] for i in fabric.tree.query(line, predicate="intersects")]
    bare = line.difference(unary_union([line.intersection(g) for g in lots])) if lots else line
    starts = [
        min(float(line.project(Point(c))) for c in piece.coords)
        for piece in getattr(bare, "geoms", [bare])
        if piece.length > OWN_SIDE_SLIVER_FT
    ]
    if not starts:
        return None
    own = gap - min(starts)
    return None if own < LOT_HALF_FLOOR_FT else max(own, CROSS_ROW_MIN_HALF_FT)


def _block_figure(cls: str, rules: SpacingRules) -> float | None:
    """The one distance an entry with ``block_corner`` prints for a frontage of
    class ``cls`` whatever street crosses it (the larger where a signal
    splits it); None where it prints none, or more than one."""
    rows = [r for r in rules.intersections if cls in r.on]
    if rules.block_corner is None or cls in rules.frontage or cls in rules.unread or len(rows) != 1:
        return None
    row = rows[0]
    if row.basis != "right_of_way_line" or row.centre or row.unread_cross:
        return None
    return row.figure_ft if set(rules.classes.values()) <= set(row.cross) else None


def _off_block(
    chain: Sequence[Edge], cls: str, rules: SpacingRules, network: StreetNetwork | None, fabric: Fabric | None,
    *, mixed: bool = False,
) -> list[tuple[Any, ...]] | None:
    """The distances a drive on a frontage of class ``cls`` keeps from the
    corners of its own block (:func:`flats.geom.block_corner.needs`), where
    they leave room for one; None where they do not, or are not read.

    ``mixed`` is a frontage beside streets of more than one class: None where
    the block turns a corner on it, the lot's lines being then on two streets
    and the drive the quieter one's (TRN-10.40 D.6), which this does not say."""
    figure = _block_figure(cls, rules)
    if figure is None:
        return None
    kept = block_corner.needs(chain, figure, network, fabric)
    if kept is None:
        return None
    length = sum(e.length_ft for e in chain)
    if mixed and any(-PASS_INSET_FT < at < length + PASS_INSET_FT for at, _ in kept):
        return None
    drive, inset = PASS_APRON_FT, PASS_INSET_FT
    if rules.drive is not None:
        drive, inset = min(rules.drive.width_ft, length), 0.0
    if length < drive + 2.0 * inset or _best_clearance_with_allowances(length, kept, drive, inset=inset) < 0.0:
        return None
    return list(kept)


def _allowance(basis: str, half_width: float) -> float:
    if basis == "centreline":
        return 0.0
    if basis == "right_of_way_line":
        return half_width
    return half_width + CURB_RETURN_ALLOWANCE_FT


#: One frontage as the code's spacing reads it (:func:`read_lot`'s
#: ``each``): its street lines in order, its answer, and the intersections a
#: driveway there keeps off -- ``(station along those lines, feet from it the
#: driveway's near side stands at least)``, a third item True where the feet
#: run to its centre (:attr:`IntersectionRule.centre`) -- or None where they were not
#: read, so no spot on it is known to clear -- and, where the frontage was
#: read on a stretch of itself alone (:func:`partial_reading`, a line past a
#: street's end :func:`trim_end_runs` cut back), the frontage's whole lines,
#: else None: a drive meeting those lines off the stretch stands where the
#: spacing is not read (:func:`span_clear`; rel24 read, finding 1). A row
#: written before that fourth item (three items) reads as None. A fifth item,
#: on a lot with two frontages or more whose street reads one class, is its
#: rank on the entry's map (:func:`flats.geom.spacing_spot.agreed_rank`), for
#: which street a corner lot's drive may use (:mod:`flats.ingest.spot_rank`);
#: left out where it is not known.
FrontageAt = tuple[
    tuple[tuple[float, float, float, float], ...],
    str,
    "tuple[tuple[Any, ...], ...] | None",
    "tuple[tuple[float, float, float, float], ...] | None",
    "int | None",
]


def chain_needs(
    junctions: Sequence[tuple[Any, ...]], on: str, rules: SpacingRules
) -> tuple[tuple[Any, ...], ...]:
    """``(junction, station, feet)`` (and True where the code measures to the
    drive's centre, :attr:`IntersectionRule.centre`) for each distance a driveway on a
    frontage of class ``on`` must keep to pass: the figure with its basis'
    allowance (:func:`_allowance`), and :data:`UNREAD_CROSS_REACH_FT` beside
    a cross street whose added rule nothing measures (never cleared within
    reach, never failed on). The distances :func:`chain_answer` clears a
    frontage on."""
    out: list[tuple[Any, ...]] = []
    for k, junction in enumerate(junctions):
        station, half_width, cross = junction[0], junction[1], junction[2]
        signalized = junction[3] if len(junction) > 3 else None
        for r in rules.intersections:
            if on not in r.on:
                continue
            pass_ft = r.figure_ft
            if r.fail_figure_ft is not None and signalized is False:
                pass_ft = r.fail_figure_ft
            if cross is None or cross in r.cross:
                need = (k, station, pass_ft + _allowance(r.basis, half_width))
                out.append((*need, True) if r.centre else need)
            if r.unread_cross and (cross is None or cross in r.unread_cross):
                out.append((k, station, UNREAD_CROSS_REACH_FT + _allowance(r.basis, half_width)))
    return tuple(out)


def spot_clear(each: Sequence[FrontageAt], at: tuple[float, float], width_ft: float) -> bool:
    """Whether a drive ``width_ft`` wide, centred where it crosses the lot
    line at ``at``, keeps every distance its own frontage's spacing asks:
    the frontage ``at`` lies on answers :data:`CLEAR` (the street the code
    lets the drive use among them, :func:`read_lot`), and the drive stands
    off each of its intersections. False where that frontage was not read.
    The relief at the top of a "T" is not taken: stricter, never laxer."""
    import shapely

    return bool(spots_clear(each, shapely.points([at]), np.array([width_ft]))[0])


def spots_clear(
    each: Sequence[FrontageAt], at: np.ndarray, width_ft: np.ndarray, unread: bool = False
) -> np.ndarray:
    """:func:`spot_clear` of many drives: one of ``width_ft`` centred at each
    of the points ``at``. ``unread``: a frontage whose spacing nobody read is
    let through, off whatever intersections of it were read -- for a caller
    whose plan is held on it (:mod:`flats.ingest.pdx_lane_past`); a frontage
    read as blocked never is."""
    import shapely

    clear = np.zeros(len(at), dtype=bool)
    read = [got for got in each if got[0]]
    if not read or not len(at):
        return clear
    paths = [
        shapely.linestrings([(lines[0][0], lines[0][1]), *((x2, y2) for _, _, x2, y2 in lines)])
        for lines, *_ in read
    ]
    off = np.stack([shapely.distance(path, at) for path in paths])
    # The frontage it lies on: of two as near, the first.
    own = np.argmin(off, axis=0)
    on = ~(off[own, np.arange(len(at))] > SPOT_LINE_FT)
    for i, (path, got) in enumerate(zip(paths, read)):
        answer, needs = got[1], got[2]
        if unread and answer == UNREAD:
            needs = needs or ()
        elif answer != CLEAR or needs is None:
            continue
        here = np.nonzero(on & (own == i))[0]
        along = shapely.line_locate_point(path, at[here])
        fine = np.ones(len(here), dtype=bool)
        for need in needs:
            fine &= np.abs(along - need[0]) - half_width(need, width_ft[here]) >= need[1] - 1e-6
        clear[here] = fine
    return clear


#: Drafting slack on a drive's width where its mouth must lie on a read
#: stretch (:func:`span_clear`), feet: not a code figure. The stretch's ends
#: are found foot by foot (:func:`partial_reading`), so half a foot parts
#: them from a drawn line by drafting alone.
SPAN_SLACK_FT = 0.5


def _path(lines: Sequence[tuple[float, float, float, float]]) -> Any:
    from shapely.geometry import LineString

    return LineString([(lines[0][0], lines[0][1]), *((x2, y2) for _, _, x2, y2 in lines)])


#: A frontage's lines as one shapely line, for :mod:`flats.ingest.drive_elsewhere`.
path_of = _path


def cut_frontages(each: Sequence[FrontageAt]) -> bool:
    """Whether any frontage of ``each`` answers :data:`CLEAR` on a stretch of
    itself alone (:data:`FrontageAt`'s fourth item): the lot's clear then
    holds only for a drive whose mouth lies on that stretch
    (:func:`span_clear`)."""
    return any(len(got) > 3 and got[3] and got[1] == CLEAR for got in each)


def spot_asked(each: Sequence[FrontageAt]) -> bool:
    """Whether a lot read frontage by frontage as ``each`` clears on some
    frontage: its clear then holds only for a drive drawn where it clears
    (:func:`span_clear`) -- on that frontage, on the stretch it was read on,
    at a spot keeping its distances (rel24 read finding 1; rel25 read)."""
    return any(got[1] == CLEAR for got in each)


def frontage_of(each: Sequence[FrontageAt], mouth: Any) -> FrontageAt | None:
    """The frontage of ``each`` whose whole lines ``mouth`` lies within
    :data:`SPOT_LINE_FT` of (the nearest), or None: it meets none."""
    best: tuple[float, FrontageAt] | None = None
    for got in each:
        whole = got[3] if len(got) > 3 and got[3] else got[0]
        if not whole:
            continue
        off = _path(whole).distance(mouth)
        if best is None or off < best[0]:
            best = (off, got)
    if best is None or best[0] > SPOT_LINE_FT:
        return None
    return best[1]


def span_clear(each: Sequence[FrontageAt], mouth: Any, width_ft: float) -> bool | None:
    """Whether a drive whose mouth is ``mouth`` (a shapely line along the lot
    line where the drawn drive meets it) stands where a clear spacing reading
    holds it (rel24 read, finding 1):

    * on a frontage that answers :data:`CLEAR`, True only where ``width_ft``
      of the mouth (all of it where shorter; :data:`SPAN_SLACK_FT` less) lies
      on the lines the frontage was read on -- a frontage read on a stretch
      of itself alone (:func:`partial_reading`, :func:`trim_end_runs`) on that
      stretch, never past its ends -- within :data:`SPOT_LINE_FT` of them, and
      that span keeps every distance the frontage's spacing asks (its near
      side that far from each intersection's station, as :func:`spot_clear`).
      A whole frontage is held to its distances too (rel25 read,
      1N2E22BB  -03600: a lane 38 ft from a corner needing 85 ft, on a
      frontage clear only further along);
    * False on a frontage that does not answer clear, or whose distances were
      not read (a frontage at a street's dead end some of which is too near an
      intersection), or off the stretch
      of a cut one;
    * None where the mouth lies on no frontage at all (an alley, a private
      road's access line): nothing here reads it.

    Stricter than :func:`spot_clear`, whose centre may stand
    :data:`SPOT_LINE_FT` past a stretch's end; the relief at the top of a "T"
    is not taken."""
    from shapely.geometry import Point

    if mouth is None or mouth.is_empty or mouth.length <= 0:
        return None
    got = frontage_of(each, mouth)
    if got is None:
        return None
    lines, answer, needs = got[0], got[1], got[2]
    if answer != CLEAR:
        return False
    if needs is None or not lines:
        return False
    path = _path(lines)
    on = mouth.intersection(path.buffer(SPOT_LINE_FT, cap_style="flat"))
    if on.is_empty or on.length <= 0:
        return False
    want = min(width_ft, mouth.length) - SPAN_SLACK_FT
    if want <= 0:
        return False
    for piece in getattr(on, "geoms", [on]):
        stations = [path.project(Point(c)) for c in piece.coords]
        lo, hi = min(stations), max(stations)
        if hi - lo < want - 1e-6:
            continue
        # The drive's near edge ``x`` along the stretch: inside the mouth's
        # span, and clear of every station by its distance on its side.
        tries = {lo, hi - want}
        for need in needs:
            tries.update(edges_to_try(need, want))
        for x in sorted(tries):
            if x < lo - 1e-6 or x + want > hi + 1e-6:
                continue
            if all(clears(need, x, x + want) for need in needs):
                return True
    return False


def chain_answer(
    length: float,
    junctions: Sequence[tuple[Any, ...]],
    on: str,
    rules: SpacingRules,
) -> str:
    """One frontage chain of class ``on``, given its intersections as
    ``(station, cross half-width, cross class or None[, signalized,
    t_half])``: ``signalized`` True / False where a signal map settles a rule
    of two figures there (None: not settled, the larger passes and the
    smaller fails); ``t_half`` the half-width of the window at the top of a
    "T" a driveway may take in place of that intersection's separation
    (:func:`t_top_half`; None: no such window)."""
    if on in rules.frontage:
        return BLOCKED
    if on in rules.unread:
        return UNREAD
    applying = [r for r in rules.intersections if on in r.on]
    if not applying:
        return CLEAR
    width = min(PASS_APRON_FT, max(length - 2 * PASS_INSET_FT, 0.0))
    inset = PASS_INSET_FT if length >= PASS_APRON_FT + 2 * PASS_INSET_FT else 0.0
    if width <= 0:
        return UNREAD
    drive, drive_inset = width, inset
    if rules.drive is not None:
        drive, drive_inset = min(rules.drive.width_ft, length), 0.0
    passing = chain_needs(junctions, on, rules)
    failing: list[tuple[float, float]] = []
    for junction in junctions:
        station, cross = junction[0], junction[2]
        signalized = junction[3] if len(junction) > 3 else None
        for r in applying:
            fail_ft = r.fail_ft
            if r.fail_figure_ft is not None and signalized is not None:
                fail_ft = r.figure_ft if signalized else r.fail_figure_ft
            if cross is not None and cross in r.cross:
                failing.append((station, fail_ft))
    if not passing:
        return CLEAR
    # A distance to the drive's centre (``need``'s fourth item) is half the
    # drive less to its near side.
    events = [(need[1], need[2] - (drive / 2.0 if len(need) > 3 and need[3] else 0.0)) for need in passing]
    if _best_clearance_with_allowances(length, events, drive, inset=drive_inset) >= 0.0:
        return CLEAR
    # The top of a "T": the apron inside the window aligned with the opposing
    # street, that intersection's separation waived, every other one met.
    for k, junction in enumerate(junctions):
        t_half = junction[4] if len(junction) > 4 else None
        if t_half is None:
            continue
        lo = max(inset, junction[0] - t_half)
        hi = min(length - inset, junction[0] + t_half)
        if hi - lo < width:
            continue
        others = [(need[1] - lo, need[2]) for need in passing if need[0] != k]
        if _best_clearance_with_allowances(hi - lo, others, width) >= 0.0:
            return CLEAR
    # A driveway centreline anywhere on the frontage, measured to the cross
    # street's centreline: short of the figure everywhere is a miss whatever
    # the basis, since the basis distances are shorter still.
    if failing and _best_clearance_with_allowances(length, failing, 0.0) < 0.0:
        return BLOCKED
    return UNREAD


def read_lot(
    edges_json: str | Sequence[Sequence[object]],
    bearings: Sequence[float],
    network: StreetNetwork | None,
    cmap: ClassMap | None,
    rules: SpacingRules,
    half_widths: Mapping[str, float] | None = None,
    industrial: IndustrialReach | None = None,
    signals: SignalPoints | None = None,
    widths: Any | None = None,
    county_map: ClassMap | None = None,
    fabric: Fabric | None = None,
    ends: StreetEnds | None = None,
    each: list[FrontageAt] | None = None,
    classed: list[Classed] | None = None,
    houses: house_drives.Ground | None = None,
) -> tuple[str, str]:
    """``(answer, why)`` for one lot: :data:`CLEAR`, :data:`BLOCKED` or
    :data:`UNREAD`, and a short account per frontage. ``industrial`` says
    where streets may be industrial, for an entry that has such streets
    (every local reading unread where it is missing). ``signals`` are the
    entry's signal map (None: no signal settled); ``widths`` the snapshot's
    pavement widths (:class:`flats.geom.curbs.StreetEdges`; None: no "T"
    window is measured); ``county_map`` the map of the entry's
    ``county_roads`` county (None: every frontage unread there); ``fabric``
    the taxlot fabric a cross street's right-of-way is read off
    (:func:`fabric_half_width`; None: the width the row holds); ``ends``
    where the file's streets end and meet (:class:`StreetEnds`; None, or no
    ``fabric``: no frontage is read at a street's end). A frontage whose
    class no line beside it reads, facing a public street's dead end, takes
    the dead-end street's class and is spaced from the intersections in
    reach (:func:`end_reading`, :func:`end_answer`); only on an entry whose
    ``street_end`` quotes what its code measures from, or that holds no
    rule of its own beside its county roads (:attr:`SpacingRules.county_roads_only`). On an entry with
    ``county_roads`` such a frontage is unread wherever the dead-end street
    may be a county road (:func:`stem_on_county_road`): the county's rules
    at a street end are not read. ``each``, where given, takes every
    frontage on its own (:data:`FrontageAt`), in the lot's order, for a
    drive whose spot is known (:func:`spot_clear`); left empty where the lot
    answers before its frontages are read one by one. ``classed`` takes every
    frontage's class as read here (:mod:`flats.geom.corner_rank`). ``houses``
    is what an entry with ``house_drives`` reads its neighbours on (None: its
    barred frontages stay barred)."""
    chains = list(frontage_chains(edges_json, bearings))
    if not chains:
        return UNREAD, "no street frontage read"
    lot = _lot_ring(edges_json)
    given = tuple(chains)
    hows: list[set[str]] = [set() for _ in chains]
    # Every map rank each frontage's class was read off.
    ranked: list[list[int]] = [[] for _ in chains]
    classes = [chain_class(c, cmap, rules, lot, how, seen) for c, how, seen in zip(chains, hows, ranked)]
    # The frontages a line of which only the curve-aware reading, or the
    # divided-street one, gave a class.
    curved = {i for i, cls in enumerate(classes) if cls is not None and "curve" in hows[i]}
    divided = {i for i, cls in enumerate(classes) if cls is not None and "divided" in hows[i]}
    run_on = {i for i, cls in enumerate(classes) if cls is not None and "end_run" in hows[i]}
    reads_ends = (
        ends is not None and fabric is not None and network is not None and cmap is not None
        and (rules.street_end is not None or rules.county_roads_only)
    )

    def end_first(i: int) -> bool:
        """Whether the frontage, read before past a street's end, was read
        at a public dead end it faces (:func:`end_reading`): that reading
        stands, as it did."""
        return reads_ends and end_reading(chains[i], lot, network, ends, fabric, cmap, rules, industrial) is not None  # type: ignore[arg-type]

    for i in sorted(run_on):
        if end_first(i):
            classes[i] = None
            run_on.discard(i)
    # A frontage on a private road or drive, read as the entry's lowest
    # class and spaced as any (``private_class``; 2026-09-30-private-roads:
    # a private road is a street for where the parking goes). Read before
    # the industrial test, which then holds it where it may be industrial.
    private_read: set[int] = set()
    if rules.private_class is not None and None in classes:
        for i, (chain, cls) in enumerate(zip(chains, classes)):
            if cls is None and chain_private(chain, cmap) and (chain_private(chain, cmap, past_end=False) or not end_first(i)):
                classes[i] = rules.private_class.word
                private_read.add(i)
    # A frontage read past the street's end (by its class, or as a private
    # road): its drive is placed only on the part beside the street.
    # ``whole_of`` keeps each frontage so cut, whole: a drive drawn onto it
    # off the part is not cleared (:func:`span_clear`).
    whole_of: dict[int, tuple[tuple[float, float, float, float], ...]] = {}

    def lines_of(chain: Sequence[Edge]) -> tuple[tuple[float, float, float, float], ...]:
        return tuple((e.x1, e.y1, e.x2, e.y2) for e in chain)

    for i in sorted(run_on | private_read):
        cut = trim_end_runs(chains[i], cmap)
        if cut is not None and lines_of(cut) != lines_of(chains[i]) and (
            sum(e.length_ft for e in cut) < PASS_APRON_FT + 2 * PASS_INSET_FT - 1e-6
        ):
            # Too short a part beside the street for the apron and its insets,
            # as :func:`partial_reading` asks (rel25 read, 21E12CD04600: 15 ft).
            cut = None
        if cut is None:
            classes[i] = None
            run_on.discard(i)
            private_read.discard(i)
        else:
            if lines_of(cut) != lines_of(chains[i]):
                whole_of[i] = lines_of(chains[i])
            chains[i] = cut
    maybe_industrial: set[int] = set()
    if rules.industrial is not None:
        reach = industrial or NO_INDUSTRIAL_READ
        for i, (chain, cls) in enumerate(zip(chains, classes)):
            if cls is not None and cls not in rules.frontage and reach.may_be(
                network, frontage_lines(chain, network)
            ):
                classes[i] = None
                maybe_industrial.add(i)
    # A frontage on a private road or drive, where the code reaches only a
    # driveway cut into a public street (Portland PCC 17.28.110 B).
    private: set[int] = set()
    if rules.private_roads is not None and None in classes:
        private = {
            i for i, (chain, cls) in enumerate(zip(chains, classes))
            if cls is None and i not in maybe_industrial and chain_private(chain, cmap)
        }
    at_end: dict[int, EndReading] = {}
    if reads_ends and None in classes:
        for i, (chain, cls) in enumerate(zip(chains, classes)):
            if cls is not None or i in maybe_industrial or i in private:
                continue
            got_end = end_reading(chain, lot, network, ends, fabric, cmap, rules, industrial)
            if got_end is not None:
                classes[i] = got_end.cls
                at_end[i] = got_end
                ranked[i] = list(got_end.ranks)
    # A frontage only part of which a street runs beside (a lot line past a
    # street's end, a private drive stopping short): read on that stretch
    # alone, the driveway placed only there (FOLLOWUPS 297; PARTIAL_RULING).
    partial: dict[int, float] = {}
    if None in classes:
        chains = list(chains)
        for i, (chain, cls) in enumerate(zip(chains, classes)):
            if cls is not None or i in maybe_industrial or i in private:
                continue
            ranked[i] = []
            got_part = partial_reading(chain, cmap, rules, ranked[i])
            if got_part is None:
                continue
            stretch, part_cls, on_private = got_part
            if part_cls is None:
                # A private road beside part of the lot line, where no rule
                # reaches a drive off one (``private_roads``): the drive
                # stays on the stretch the road runs beside.
                private.add(i)
                partial[i] = sum(e.length_ft for e in chain)
                whole_of[i] = lines_of(chain)
                chains[i] = stretch
                continue
            if rules.industrial is not None and part_cls not in rules.frontage and (
                industrial or NO_INDUSTRIAL_READ
            ).may_be(network, frontage_lines(stretch, network)):
                maybe_industrial.add(i)
                continue
            partial[i] = sum(e.length_ft for e in chain)
            whole_of[i] = lines_of(chain)
            chains[i] = stretch
            classes[i] = part_cls
            if on_private:
                private_read.add(i)
    # A frontage still unread, turned from every centreline at a knuckle or a
    # street's end, where every street about it reads one class
    # (:mod:`flats.geom.one_class_around`). Spaced as one read along a curve:
    # a street meeting near it that is not placed holds it.
    around: set[int] = set()
    if None in classes and cmap is not None:
        for i, (chain, cls) in enumerate(zip(chains, classes)):
            if cls is not None or i in maybe_industrial or i in private:
                continue
            got_cls = around_class(chain, cmap, rules, lot)
            if got_cls is None:
                continue
            if rules.industrial is not None and got_cls not in rules.frontage and (
                industrial or NO_INDUSTRIAL_READ
            ).may_be(network, frontage_lines(chain, network)):
                maybe_industrial.add(i)
                continue
            classes[i] = got_cls
            around.add(i)
    # A frontage still unread beside streets joined end to end
    # (:func:`~flats.geom.block_corner.joint_ranks`), on an entry whose
    # distances the block's own outline answers: read there alone. Streets of
    # two classes are read only on a lot with no other frontage (which of a
    # lot's streets is the quieter is then not asked), at the larger of their
    # distances.
    jointed: set[int] = set()
    if None in classes and rules.block_corner is not None:
        for i, (chain, cls) in enumerate(zip(chains, classes)):
            if cls is not None or i in maybe_industrial or i in private:
                continue
            ranks = block_corner.joint_ranks(chain, cmap)
            words = {rules.class_of_rank(rank, spec_of(rules.map)) for rank in ranks}
            figures = {w: _block_figure(w, rules) for w in words if w is not None}
            if not words or None in words or None in figures.values() or (len(words) > 1 and len(chains) > 1):
                continue
            classes[i] = max(figures, key=lambda w: (figures[w], w))
            ranked[i] = sorted(ranks)
            jointed.add(i)
    if classed is not None:
        classed.extend(
            Classed(whole_of.get(i, lines_of(chain)), cls, i in private, i in maybe_industrial, i in private_read)
            for i, (chain, cls) in enumerate(zip(chains, classes))
        )
    if rules.applies is not None and rules.applies.when == "every_frontage_busy":
        if len(chains) < 2:
            return CLEAR, "one street frontage: the code's spacing does not reach the pod"
        part_note = "".join(
            f"; read on the {sum(e.length_ft for e in chains[i]):.0f} ft of a {partial[i]:.0f} ft frontage "
            f"a street runs beside ({PARTIAL_RULING})"
            for i in sorted(partial)
        )
        if any(c is not None and c not in rules.applies.busy for c in classes):
            if each is not None:
                each.extend(
                    (
                        lines_of(chain),
                        UNREAD if c is None else BLOCKED if c in rules.applies.busy else CLEAR,
                        (),
                        whole_of.get(i),
                    )
                    for i, (chain, c) in enumerate(zip(chains, classes))
                )
            if not any(
                c is not None and c not in rules.applies.busy
                for i, c in enumerate(classes) if i not in private_read
            ):
                return CLEAR, (
                    "a frontage is on a private road, not a collector or arterial "
                    f"({rules.private_class.ruling})"  # type: ignore[union-attr]
                    + part_note
                )
            return CLEAR, "a frontage is not a collector or arterial" + part_note
        if None in classes:
            return UNREAD, "a frontage's street class is not read"
        return BLOCKED, (
            "every frontage is a collector or arterial: " + ", ".join(sorted(set(classes)))  # type: ignore[arg-type]
            + part_note
        )
    answers: list[str] = []
    why: list[str] = []
    needs_of: list[list[tuple[Any, ...]] | None] = []
    county_rules = rules_for(rules.county_roads.rules_of) if rules.county_roads is not None else None
    for i, (chain, cls) in enumerate(zip(chains, classes)):
        needs: list[tuple[Any, ...]] | None = []
        every_spot: list[bool] = []
        if i in private:
            got, said = CLEAR, "private road or drive: no driveway cut into a public street"
            if i in partial:
                said = (
                    f"read on the {sum(e.length_ft for e in chain):.0f} ft of a {partial[i]:.0f} ft frontage "
                    f"a street runs beside ({PARTIAL_RULING}): {said}"
                )
        elif cls is None:
            got, said = UNREAD, ("may be an industrial street" if i in maybe_industrial else "street class not read")
        elif i in jointed:
            every = f"every one {cls}" if len(ranked[i]) == 1 else f"read by the busier, {cls}"
            got, said = UNREAD, f"streets joined end to end, {every}: intersections not read"
        elif i in at_end:
            got, said = end_answer(
                chain, at_end[i], network, ends, cmap, rules, half_widths, industrial, every_spot,  # type: ignore[arg-type]
            )
        else:
            got, said = _chain_reading(
                chain, cls, network, cmap, rules, half_widths, industrial, signals, widths, fabric, ends,
                needs=needs, curved=i in curved or i in around,
            )
            if got == BLOCKED and cls in rules.frontage and i not in around:
                asked = (
                    chain, given[i], cls, classes, rules,
                    lambda line: chain_class((line,), cmap, rules, lot),
                    lambda run, opened, kept: _chain_reading(
                        run, cls, network, cmap, opened, half_widths, industrial, signals, widths, fabric, ends,
                        needs=kept, curved=i in curved,
                    ),
                )
                proof = own_line.proved(*asked) or house_drives.proved(
                    *asked, houses, lot, network, fabric, ends.types if ends is not None else (),
                )
                if proof is not None:
                    if lines_of(proof.run) != lines_of(chain):
                        whole_of.setdefault(i, lines_of(chain))
                    chain = chains[i] = proof.run
                    got, needs, said = CLEAR, proof.needs, proof.said
            if i in curved:
                said = f"street read along a curve: {said}"
            if i in around:
                said = f"every street about it reads {cls}: {said}"
            if i in divided:
                said = f"divided street read off the line between its carriageways: {said}"
            if i in run_on:
                said = f"lot line running past the street's end read by that street: {said}"
            if i in private_read:
                said = f"private road or drive read as {cls} ({rules.private_class.ruling}): {said}"  # type: ignore[union-attr]
            if i in partial:
                part_ft = sum(e.length_ft for e in chain)
                said = (
                    f"read on the {part_ft:.0f} ft of a {partial[i]:.0f} ft frontage a street runs beside "
                    f"({PARTIAL_RULING}): {said}"
                )
        if got == UNREAD and cls is not None and rules.block_corner is not None:
            kept = _off_block(chain, cls, rules, network, fabric, mixed=len(set(ranked[i])) > 1)
            if kept is not None:
                got, needs = CLEAR, kept
                every_spot.append(True)
                said += "; clear of every corner of its own block, read off the block's lots"
        if rules.county_roads is not None:
            got, said = _with_county_road(
                chain, got, said, network, county_map, county_rules, half_widths, fabric, needs=needs
            )
            # A frontage read at a dead end whose street may be the county's:
            # the county's rules at a street end are not read (FOLLOWUPS 263).
            if i in at_end and got != BLOCKED and (
                county_map is None or stem_on_county_road(at_end[i], network, county_map)
            ):
                got, said = UNREAD, said + "; the dead-end street may be a county road"
        if i in at_end and each is not None:
            # At a dead end a drive's own spot is known to clear only where
            # every spot does, and only where the street's ground meets the
            # lot line (drive-spot-344).
            meets = open_stretch(chain, at_end[i].ends, lot, fabric) if every_spot and got == CLEAR else None
            cut = () if meets is None else _cut(chain, *meets)
            if not cut or (needs and lines_of(cut) != lines_of(chain)):
                needs = None
            elif lines_of(cut) != lines_of(chain):
                whole_of[i] = lines_of(chain)
                chains[i] = cut
        answers.append(got)
        why.append(said)
        needs_of.append(needs)
    text = "; ".join(why)

    def rank_of(i: int) -> int | None:
        """The frontage's street's rank, for which street a drive may use."""
        if classes[i] is None or i in private or i in private_read or i in maybe_industrial:
            return None

        def again(strict: ClassMap) -> list[int]:
            if i in at_end:
                got_end = end_reading(given[i], lot, network, ends, fabric, strict, rules, industrial)  # type: ignore[arg-type]
                return [] if got_end is None else list(got_end.ranks)
            seen: list[int] = []
            if i in partial:
                partial_reading(given[i], strict, rules, seen)
            else:
                chain_class(given[i], strict, rules, lot, None, seen)
            return seen

        quiet = rules.unlisted_default.rank if rules.unlisted_default is not None else None
        return agreed_rank(ranked[i], cmap, quiet, again)

    def told(kept: Sequence[int], *, held: bool = False) -> None:
        """Each frontage into ``each``: one the code gives no drive reads
        blocked, and every one unread where the whole lot is held."""
        if each is None:
            return
        for i, chain in enumerate(chains):
            answer = UNREAD if held else finals[i] if i in kept else BLOCKED
            found = needs_of[i]
            row = (lines_of(chain), answer, None if found is None else tuple(found), whole_of.get(i))
            rank = rank_of(i) if len(chains) > 1 else None
            each.append(row if rank is None else (*row, rank))  # type: ignore[arg-type]

    finals = list(answers)
    kept: Sequence[int] = range(len(chains))
    public = [i for i in range(len(chains)) if i not in private]
    if rules.lowest_only is not None and len(public) >= 2:
        # The lowest-classified street is chosen among the public frontages
        # (a private road has no TSP class); a private road's frontage needs
        # no driveway permit and stays open beside them.
        allowed = lowest_frontages([classes[i] for i in public], rules.lowest_only)
        if allowed is None and not private:
            told((), held=True)
            return UNREAD, text + "; lowest-classified frontage not read"
        keep = sorted(private) if allowed is None else sorted({public[k] for k in allowed} | private)
        answers = [answers[i] for i in keep]
        kept = keep
        text += (
            "; lowest-classified public frontage not read"
            if allowed is None
            else f"; driveway only on the lowest-classified frontage ({rules.lowest_only.cite})"
        )
    if CLEAR in answers and rules.corner_hold is not None and len(bearings) >= 2:
        # Two street directions: a corner (or a bend that may be one). The
        # code's controlled-intersection rule is not measured; held by ruling.
        told((), held=True)
        return UNREAD, text + f"; corner lot: {rules.corner_hold.cite} (ruling {rules.corner_hold.ruling})"
    told(kept)
    if CLEAR in answers:
        return CLEAR, text
    if all(a == BLOCKED for a in answers):
        return BLOCKED, text
    return UNREAD, text


def private_cross(others: Sequence[int], ends: StreetEnds | None) -> bool:
    """Whether every line meeting the frontage street at a junction is a
    private road or drive (RLIS 1700 / 1800,
    :data:`flats.geom.dedication.PRIVATE_TYPES`), by ``ends``' types. No
    types, an unknown type or any other street: False."""
    from flats.geom.dedication import PRIVATE_TYPES

    if ends is None or not ends.types or not others:
        return False
    for k in others:
        t = ends.types[k] if 0 <= k < len(ends.types) else None
        if t is None or int(t) not in PRIVATE_TYPES:
            return False
    return True


def private_cross_class(
    network: StreetNetwork,
    others: Sequence[int],
    rules: SpacingRules,
    ends: StreetEnds | None,
    industrial: IndustrialReach | None = None,
    on: str | None = None,
) -> str | None:
    """The class of a private road or drive meeting the frontage street
    (every line meeting there RLIS 1700 / 1800, :func:`private_cross`) whose
    legs no map reads: the entry's lowest class, the only class a street the
    map does not draw as a public one can take, as a frontage on one is read
    (``private_class``, rulings.yaml 2026-12-13-private-road-frontage-read-local);
    on Portland's entry (``private_roads``, no ``private_class``) the lowest of
    D.6's order. A corner by 2026-12-05-private-drive-is-a-corner, spaced
    from by that class's figure (rulings.yaml
    2026-12-19-private-drive-corner-read-lowest, coordinator call; lane
    drive-spacing-unread). None where the entry holds neither, a line there
    is public or untyped, or the drive may be an industrial street
    (Canby: every local reading there is held). With ``on``, the
    frontage's class: None too where the entry holds no figure for a drive
    on it from an intersection of that class, since the screen cannot tell
    a code that sets none from a figure not held, and the strictest class
    is kept. (Unincorporated Clackamas County was held so until its entry
    took Table 2-1's 25 ft from an existing roadway, FOLLOWUPS 303.)"""
    if not private_cross(others, ends):
        return None
    if rules.private_class is not None:
        word = rules.private_class.word
    elif rules.private_roads is not None and rules.lowest_only is not None and rules.lowest_only.order:
        word = min(rules.lowest_only.order, key=lambda w: rules.lowest_only.order[w])  # type: ignore[union-attr]
    else:
        return None
    if rules.industrial is not None and word not in rules.frontage and (industrial or NO_INDUSTRIAL_READ).may_be(
        network, others
    ):
        return None
    if on is not None and not any(on in r.on and word in r.cross for r in rules.intersections):
        return None
    return word


def curve_junctions_missed(
    chain: Sequence[Edge], network: StreetNetwork, found: Sequence[Any], reach: float
) -> bool:
    """Whether a street meeting lies within ``reach`` of a frontage read
    along a curve (:func:`curve_rank`) that the frontage's junctions
    (``found``, :func:`~flats.geom.durham_apron.chain_junctions`) leave
    out. Those are read off the centrelines running parallel beside the
    frontage, and round a bend the street runs on along a line that is not
    parallel: every centreline within :data:`~flats.geom.corridor.
    FRONT_REACH_FT` of the frontage is asked here for its meetings, and one
    not found holds the frontage unread rather than spaced without it."""
    if network.tree is None:
        return False
    from shapely.geometry import LineString

    chain_line = LineString([(chain[0].x1, chain[0].y1), *((e.x2, e.y2) for e in chain)])
    keys = [j.point for j in found]
    for raw in network.tree.query(chain_line, predicate="dwithin", distance=FRONT_REACH_FT):
        for points in network.meetings(int(raw)).values():
            for point in points:
                if point.distance(chain_line) > reach:
                    continue
                if not any(math.hypot(point.x - x, point.y - y) <= 1.0 for x, y in keys):
                    return True
    return False


def _chain_reading(
    chain: Sequence[Edge],
    cls: str,
    network: StreetNetwork | None,
    cmap: ClassMap | None,
    rules: SpacingRules,
    half_widths: Mapping[str, float] | None,
    industrial: IndustrialReach | None,
    signals: SignalPoints | None,
    widths: Any | None,
    fabric: Fabric | None = None,
    ends: StreetEnds | None = None,
    needs: list[tuple[Any, ...]] | None = None,
    curved: bool = False,
) -> tuple[str, str]:
    """``(answer, why)`` for one frontage chain whose street reads ``cls``;
    ``needs`` takes the distances a drive on it keeps (:func:`chain_needs`).
    ``curved``: the class was read along a curve (:func:`curve_rank`), and
    a street meeting near it that the junctions leave out holds it unread
    (:func:`curve_junctions_missed`).

    Each cross street's half right-of-way is the row's measured one where it
    holds the street's name, else the taxlot fabric's reading
    (:func:`fabric_half_width`), else :data:`PRIVATE_CROSS_HALF_FT` where
    every line meeting there is a private road or drive (``ends``' RLIS
    types; Steph 2026-12-07), else an alley's own measured one
    (:func:`~flats.geom.cross_alley.alley_half_width`), else the 40 ft default; then no more than the
    lot's own corner allows (:func:`lot_half_width`)."""
    if cls in rules.frontage:
        return BLOCKED, f"{cls}: driveways spaced from other driveways"
    if cls in rules.unread:
        return UNREAD, f"{cls}: the code's rule here is not measured"
    if not any(cls in r.on for r in rules.intersections):
        return CLEAR, f"{cls}: no spacing rule"
    if network is None:
        return UNREAD, f"{cls}: no street centrelines"
    length = sum(e.length_ft for e in chain)
    found = chain_junctions(
        chain,
        network,
        PASS_APRON_FT,
        rules.strictest_cross(cls) + CURB_RETURN_ALLOWANCE_FT,
        half_widths,
    )
    if found is None:
        return UNREAD, f"{cls}: intersections not read"
    if curved:
        largest_half = max((DEFAULT_CROSS_STREET_HALF_ROW_FT, *(half_widths or {}).values()))
        reach = FRONT_REACH_FT + rules.strictest_cross(cls) + CURB_RETURN_ALLOWANCE_FT + largest_half + PASS_APRON_FT
        if curve_junctions_missed(chain, network, found, reach):
            return UNREAD, f"{cls}: read along a curve, a street meeting near it not placed"
    junctions = []
    across = 0
    for j in found:
        if rules.across_t is not None and cross_from_across(chain, network, j.others, j.point):
            # The top of a "T" seen from the lot facing it: no corner of the
            # lot's, so not spaced from (Steph 2026-12-09).
            across += 1
            continue
        cross = cross_class(network, j.others, j.point, cmap, rules, industrial)
        if cross is None:
            cross = private_cross_class(network, j.others, rules, ends, industrial, on=cls)
        signalized = (
            signals.settle(j.point)
            if rules.signals is not None and signals is not None and cross is not None
            else None
        )
        t = rules.t_intersection
        t_half = (
            t_top_half(chain, j, network, widths)
            if t is not None and cls in t.on and cross is not None and cross in t.cross
            else None
        )
        half = j.half_width_ft
        if not any(street_key(network.names[k]) in (half_widths or {}) for k in j.others):
            measured = fabric_half_width(network, j.others, j.point, fabric)
            if measured is not None:
                half = measured
            elif private_cross(j.others, ends):
                half = min(half, PRIVATE_CROSS_HALF_FT)
            elif ends is not None:
                alley = alley_half_width(network, j.others, j.point, fabric, ends.types)
                if alley is not None:
                    half = min(half, alley)
        if cross_abuts_lot(chain, network, j.others, j.point):
            half = lot_half_width(chain, j.station, half)
        own = own_side_half(chain, j.station, j.point, fabric)
        if own is not None:
            half = min(half, own)
        junctions.append((j.station, half, cross, signalized, t_half))
    got = chain_answer(length, junctions, cls, rules)
    if needs is not None:
        needs.extend(tuple(need[1:]) for need in chain_needs(junctions, cls, rules))
    said = f"{cls}: {got} ({len(junctions)} intersection(s) in reach)"
    if across:
        said += f"; {across} street(s) meeting from across, no corner of the lot's (ruling {rules.across_t.ruling})"  # type: ignore[union-attr]
    return got, said


#: The stricter of two answers for one frontage: blocked over unread over clear.
_STRICTNESS = {CLEAR: 0, UNREAD: 1, BLOCKED: 2}


def on_county_road(chain: Sequence[Edge], county_map: ClassMap) -> bool:
    """True where a line of ``chain`` (off its rounded corners) has a line of
    the county's inventory map abreast at any sample point: its street is a
    county road (the map draws county roads only)."""
    from flats.geom.street_class import _beside_each, _samples

    corner = corner_pieces(chain)
    for k, e in enumerate(chain):
        if e.length_ft < MIN_READ_EDGE_FT or k in corner:
            continue
        got = _samples((e.x1, e.y1, e.x2, e.y2))
        if got is None:
            continue
        points, own = got
        if any(lines for _, lines in _beside_each(points, own, county_map)):
            return True
    return False


def stem_on_county_road(reading: EndReading, network: StreetNetwork | None, county_map: ClassMap) -> bool:
    """Whether the street a dead-end frontage is read by (``reading.stem``,
    back to its first intersection) may be a county road: a line of the
    county's map within :data:`~flats.geom.corridor.COINCIDE_FT` of it at any
    tenth along it (the lines meeting at its far end are caught too, on a
    short stem: a county road there reads True, the cautious side). True
    where the network is missing."""
    from flats.geom.corridor import COINCIDE_FT

    if network is None:
        return True
    for i in reading.stem:
        geom = network.geoms[i]
        for k in range(1, 10):
            point = geom.interpolate(k / 10, normalized=True)
            if any(county_map.lines.lines[j].distance(point) <= COINCIDE_FT for j in county_map.lines.near(point, COINCIDE_FT)):
                return True
    return False


def _with_county_road(
    chain: Sequence[Edge],
    got: str,
    said: str,
    network: StreetNetwork | None,
    county_map: ClassMap | None,
    county_rules: SpacingRules | None,
    half_widths: Mapping[str, float] | None,
    fabric: Fabric | None = None,
    needs: list[tuple[Any, ...]] | None = None,
) -> tuple[str, str]:
    """One frontage's city answer ``got`` made the stricter of it and the
    county's, where its street is a county road (:class:`CountyRoads`)."""
    if county_map is None or county_rules is None:
        return (BLOCKED if got == BLOCKED else UNREAD), said + "; county road map not read"
    if not on_county_road(chain, county_map):
        return got, said
    # The county class of the road itself, never the undrawn-street reading.
    cls = chain_class(chain, as_drawn(county_map), county_rules)
    if cls is None:
        return UNREAD, said + "; county road: class not read"
    c_got, c_said = _chain_reading(chain, cls, network, county_map, county_rules, half_widths, None, None, None, fabric, needs=needs)
    worse = c_got if _STRICTNESS[c_got] > _STRICTNESS[got] else got
    return worse, f"{said}; county road ({county_rules.layer}) {c_said}"


def t_top_half(chain: Sequence[Edge], junction: Any, network: StreetNetwork | None, widths: Any | None) -> float | None:
    """The half-width of the window, centred on ``junction``'s station, in
    which a driveway on ``chain`` sits at the top of a "T" aligned with the
    opposing street and out of the legal crosswalk; None where any part of
    that is not measured (then the relief is not taken).

    Read strictly (TRN-10.40 D.1, FOLLOWUPS 227):

    * the stem is the only street meeting there, and every bit of it within
      reach lies on the far side of the frontage street from the lot (a
      street running on to the lot's side is a crossing, and the lot is a
      corner, not the top of a "T");
    * the stem meets the frontage street within :data:`T_SQUARE_DEG` of
      square, and the frontage street runs on :data:`T_THROUGH_FT` both ways
      past it (else a bend or an end);
    * the stem's pavement width is recorded :data:`T_STEM_READ_FT` into it.
      The legal crosswalks across the frontage street lie in the
      prolongation of the stem's sidewalks, which stand outside its curbs, so
      an apron inside the stem's pavement prolonged is out of them. The
      window is half that width, less the most Metro's centreline strays
      from the pavement's middle (:data:`flats.geom.curbs.WIDTH_MARGIN_FT`).
    """
    if network is None or widths is None or network.tree is None or not junction.others:
        return None
    import shapely
    from shapely.geometry import Point

    from flats.geom.curbs import WIDTH_MARGIN_FT

    x0, y0 = chain[0].x1, chain[0].y1
    dx, dy = chain[-1].x2 - x0, chain[-1].y2 - y0
    norm = math.hypot(dx, dy)
    if norm < 1.0:
        return None
    ux, uy = dx / norm, dy / norm

    def off(x: float, y: float) -> float:
        return ux * (y - y0) - uy * (x - x0)

    jx, jy = junction.point
    oj = off(jx, jy)
    if abs(oj) < 1.0:
        return None
    side = 1.0 if oj > 0 else -1.0
    oj = abs(oj)
    here = Point(jx, jy)
    look = here.buffer(T_STEM_READ_FT + 20.0)
    stems: list[tuple[int, Any]] = []
    for idx in junction.others:
        line = network.geoms[idx]
        for x, y in shapely.get_coordinates(line.intersection(look)):
            if side * off(float(x), float(y)) < oj - T_SIDE_TOL_FT:
                return None
        at = line.project(here)
        for t in (at - T_STEM_READ_FT, at + T_STEM_READ_FT):
            if 0.0 <= t <= line.length:
                p = line.interpolate(t)
                if side * off(p.x, p.y) >= oj + T_STEM_READ_FT * math.cos(math.radians(T_SQUARE_DEG)):
                    stems.append((idx, p))
    if len(stems) != 1:
        return None
    chain_bearing = max(chain, key=lambda e: e.length_ft).bearing_deg
    for sign in (-1.0, 1.0):
        q = Point(jx + sign * T_THROUGH_FT * ux, jy + sign * T_THROUGH_FT * uy)
        through = False
        for raw in network.tree.query(q, predicate="dwithin", distance=2 * T_SIDE_TOL_FT):
            idx = int(raw)
            if idx in junction.others:
                continue
            b = _bearing(network.geoms[idx], q)
            if b is not None and bearing_delta(chain_bearing, b) <= _PARALLEL_TOL_DEG:
                through = True
                break
        if not through:
            return None
    idx, p = stems[0]
    width = float(widths.width_beside(np.asarray([[p.x, p.y]]), np.asarray([network.geoms[idx]], dtype=object))[0])
    if not math.isfinite(width):
        return None
    half = width / 2.0 - WIDTH_MARGIN_FT
    return half if half > 0.0 else None


@dataclass(frozen=True)
class StreetEnds:
    """Where the file's streets end and meet, indexed beside a
    :class:`~flats.geom.durham_apron.StreetNetwork` (the same lines, the same
    order), for reading a frontage at a street's dead end
    (driveway-street-end, 2026-12-05).

    ``ends``: line end points that no other line of any kind (alley, private
    road, drive, freeway) touches or passes within 1 ft of, on a public street (RLIS TYPE known and
    not in :data:`flats.geom.street_end.NOT_PUBLIC`, not an alley), with the
    network index of that line. ``nodes``: every point where two or more
    lines meet (an end on another line's middle included), with the lines
    meeting there; ``junctions`` are the nodes
    that are intersections (three or more lines, or two lines of different
    names: a public street running on as a private drive counts, the
    conservative reading)."""

    ends: tuple[tuple[float, float], ...]
    end_line: tuple[int, ...]
    end_tree: Any
    nodes: dict[tuple[int, int], tuple[int, ...]]
    junctions: tuple[tuple[float, float], ...]
    junction_lines: tuple[tuple[int, ...], ...]
    junction_tree: Any
    #: Each network line's RLIS TYPE (None where unknown), as built.
    types: tuple[float | int | None, ...] = ()

    @classmethod
    def build(
        cls,
        network: StreetNetwork,
        types: Sequence[float | int | None],
        alley: Sequence[bool],
    ) -> StreetEnds:
        import shapely

        from flats.geom.street_end import NOT_PUBLIC

        touching: dict[tuple[int, int], list[int]] = {}
        for i, g in enumerate(network.geoms):
            if g.geom_type != "LineString":
                parts = list(shapely.get_parts(g))
            else:
                parts = [g]
            for part in parts:
                c = part.coords
                for x, y in (c[0], c[-1]):
                    touching.setdefault((round(x), round(y)), []).append(i)
        # An end touching another line's middle (a "T" the file did not
        # node) is a meeting, not an end.
        if network.tree is not None:
            for key, lines in list(touching.items()):
                if len(lines) != 1:
                    continue
                at = shapely.Point(key)
                near = [
                    int(j) for j in network.tree.query(at, predicate="dwithin", distance=1.0)
                    if int(j) != lines[0]
                ]
                if near:
                    touching[key] = [lines[0], *near]
        ends: list[tuple[float, float]] = []
        end_line: list[int] = []
        junctions: list[tuple[float, float]] = []
        junction_lines: list[tuple[int, ...]] = []
        for key, lines in touching.items():
            if len(lines) == 1:
                i = lines[0]
                t = types[i] if i < len(types) else None
                known = t is not None and t == t
                if (
                    known
                    and int(t) not in NOT_PUBLIC  # type: ignore[arg-type]
                    and not (alley[i] if i < len(alley) else False)
                    and network.geoms[i].geom_type == "LineString"
                ):
                    ends.append((float(key[0]), float(key[1])))
                    end_line.append(i)
                continue
            distinct = set(lines)
            names = {street_key(network.names[i]) for i in distinct}
            if len(lines) >= 3 or len(distinct) == 1 or len(names) > 1 or "" in names:
                junctions.append((float(key[0]), float(key[1])))
                junction_lines.append(tuple(sorted(distinct)))
        end_tree = shapely.STRtree(shapely.points(ends)) if ends else None
        junction_tree = shapely.STRtree(shapely.points(junctions)) if junctions else None
        return cls(
            tuple(ends), tuple(end_line), end_tree,
            {k: tuple(v) for k, v in touching.items()},
            tuple(junctions), tuple(junction_lines), junction_tree,
            tuple(None if t is None or t != t else t for t in types),
        )


def load_street_ends(path: Path | None, network: StreetNetwork | None) -> StreetEnds | None:
    """:class:`StreetEnds` for the centrelines at ``path`` (quadfit s1's
    ``s1_streets.parquet``), aligned with ``network`` as
    :func:`~flats.geom.durham_apron.load_street_network` built it from the
    same file; None where the file holds no RLIS TYPE or alley flag (no way
    to tell a public street's end from a drive's: no frontage is read at an
    end)."""
    if path is None or network is None or not Path(path).is_file():
        return None
    import pyarrow.parquet as pq

    if not {"type", "alley", "wkb"} <= set(pq.read_schema(path).names):
        return None
    return kept.keep(
        "street_ends_met",
        lambda: _read_street_ends(Path(path), network),
        module=__name__,
        files={"streets": Path(path)},
        args=kept.content_of(network.array, network.names) if kept.where() else None,
    )


def _read_street_ends(path: Path, network: StreetNetwork) -> StreetEnds | None:
    import pandas as pd
    import shapely

    frame = pd.read_parquet(path, columns=["type", "alley", "wkb"])
    geoms = shapely.from_wkb(frame["wkb"].to_numpy())
    types = pd.to_numeric(frame["type"], errors="coerce").tolist()
    alleys = frame["alley"].fillna(False).astype(bool).tolist()
    kept_t: list[float | None] = []
    kept_a: list[bool] = []
    # The same lines StreetNetwork.build keeps, in the same order.
    for g, t, a in zip(geoms, types, alleys):
        if g is None or g.is_empty or g.geom_type not in ("LineString", "MultiLineString"):
            continue
        kept_t.append(t)
        kept_a.append(bool(a))
    if len(kept_t) != len(network.geoms):
        return None
    return StreetEnds.build(network, kept_t, kept_a)


@dataclass(frozen=True)
class EndReading:
    """A frontage read at a public street's dead end: the dead-end street's
    class (``cls``), the ends it faces, and the network lines of each dead
    end's street back to its first intersection (``stem``)."""

    cls: str
    ends: tuple[tuple[float, float], ...]
    stem: frozenset[int]
    #: The map rank of every line and dead-end street read.
    ranks: tuple[int, ...] = ()


def _lot_ring(edges_json: str | Sequence[Sequence[object]]) -> Any | None:
    """The lot as a polygon, from its edges in ring order; None where they
    do not close into one."""
    from shapely.geometry import Polygon

    raw = json.loads(edges_json) if isinstance(edges_json, str) else edges_json
    pts = [(float(r[0]), float(r[1])) for r in raw if len(r) >= 4]
    if len(pts) < 3:
        return None
    poly = Polygon(pts)
    if poly.is_empty or not poly.is_valid or poly.area <= 0:
        return None
    return poly


def _end_opens_onto(
    end: tuple[float, float], lines: Sequence[Any], lot: Any, fabric: Fabric
) -> bool:
    """Whether the straight run from ``end`` to the nearest point of each of
    ``lines`` crosses no lot (the subject's own included) for more than
    :data:`END_OPEN_CROSS_FT`: the end opens onto those lines over open
    ground (the street's own land). An end drawn inside the lot no deeper
    than that (a centreline run a foot or two past the lot line it ends
    on) is read as on the line; any deeper, the street is not plainly
    ending against the lot."""
    from shapely.geometry import LineString, Point
    from shapely.ops import nearest_points

    at = Point(end)
    if lot.contains(at) and lot.exterior.distance(at) > END_OPEN_CROSS_FT:
        return False
    for line in lines:
        foot = nearest_points(line, at)[0]
        run = LineString([end, (foot.x, foot.y)])
        if run.length <= 0.0:
            continue
        if run.intersection(lot).length > END_OPEN_CROSS_FT:
            return False
        for i in fabric.tree.query(run, predicate="intersects"):
            if run.intersection(fabric.polys[int(i)]).length > END_OPEN_CROSS_FT:
                return False
    return True


def _stem(ends: StreetEnds, network: StreetNetwork, k: int) -> tuple[Any, frozenset[int]] | None:
    """The dead-end street of end ``k``: its lines followed back from the
    end, through every point where it only runs on under the same name,
    to its first intersection or :data:`END_WALK_FT`, as one line drawn
    from the end and the network indices walked. None where the street
    ends again before it meets anything (an orphan the file does not
    connect) or a line is not a simple one."""
    from shapely.geometry import LineString

    x, y = ends.ends[k]
    idx = ends.end_line[k]
    coords: list[tuple[float, float]] = []
    walked: set[int] = set()
    here = (round(x), round(y))
    total = 0.0
    while True:
        g = network.geoms[idx]
        if g.geom_type != "LineString" or idx in walked:
            return None
        walked.add(idx)
        c = [(float(a), float(b)) for a, b, *_ in g.coords]
        if (round(c[0][0]), round(c[0][1])) != here:
            c.reverse()
        coords.extend(c if not coords else c[1:])
        total += float(g.length)
        here = (round(c[-1][0]), round(c[-1][1]))
        meeting = [i for i in ends.nodes.get(here, ()) if i != idx]
        if not meeting:
            return None  # ends again: not connected in the file
        if total >= END_WALK_FT:
            break
        if len(meeting) != 1:
            break
        nxt = meeting[0]
        if street_key(network.names[nxt]) != street_key(network.names[idx]) or not street_key(network.names[idx]):
            break
        idx = nxt
    return LineString(coords), frozenset(walked)


def _gap(ends: StreetEnds, network: StreetNetwork, k: int, fabric: Fabric) -> bool:
    """Whether end ``k`` faces another end of a street of the same name
    within :data:`END_GAP_FT` over open ground (no lot between them for more
    than :data:`END_OPEN_CROSS_FT`): the street runs on through a gap the
    file did not draw, and is not at its end."""
    from shapely.geometry import LineString, Point

    name = street_key(network.names[ends.end_line[k]])
    if not name or ends.end_tree is None:
        return False
    here = ends.ends[k]
    for raw in ends.end_tree.query(Point(here), predicate="dwithin", distance=END_GAP_FT):
        j = int(raw)
        if j == k or street_key(network.names[ends.end_line[j]]) != name:
            continue
        run = LineString([here, ends.ends[j]])
        crossed = sum(
            run.intersection(fabric.polys[int(i)]).length
            for i in fabric.tree.query(run, predicate="intersects")
        )
        if crossed <= END_OPEN_CROSS_FT:
            return True
    return False


def _beside_another(lines: Sequence[Edge], network: StreetNetwork, stem: frozenset[int]) -> bool:
    """Whether any of ``lines`` has a centreline other than the dead-end
    street's own (``stem``) running alongside it within reach, as
    :func:`frontage_lines` finds one: then the line may front that street
    (a highway whose class no map reads), and it is not read at the end."""
    from shapely.geometry import LineString

    if network.tree is None:
        return True
    for e in lines:
        line = LineString(((e.x1, e.y1), (e.x2, e.y2)))
        middle = line.interpolate(line.length / 2.0)
        for raw in network.tree.query(middle, predicate="dwithin", distance=FRONT_REACH_FT):
            idx = int(raw)
            if idx in stem:
                continue
            bearing = _bearing(network.geoms[idx], middle)
            if bearing is not None and bearing_delta(e.bearing_deg, bearing) <= _PARALLEL_TOL_DEG:
                return True
    return False


def _stem_rank(stem: Any, cmap: ClassMap) -> int | None:
    """The dead-end street's class rank, read as a cross street's is
    (:func:`cross_class`): on lines laid :data:`CROSS_OFFSET_FT` off it, both
    sides, from :data:`CROSS_FROM_FT` to :data:`CROSS_TO_FT` back from the
    end; the busier reading, None where either reads nothing.

    Where that first stretch reads nothing (a map drawn short of a
    cul-de-sac's bulb, or bending into it), the same reading is taken on the
    next stretches back, each as long, while one ends at least
    :data:`CROSS_FROM_FT` short of the stem's far end (its first
    intersection, whose cross street must not be read in its place). Every
    stretch read counts and the busiest is kept; None where none reads."""
    first = _stretch_rank(stem, CROSS_FROM_FT, CROSS_TO_FT, cmap)
    if first is not None:
        return first
    length = float(stem.length)
    step = CROSS_TO_FT - CROSS_FROM_FT
    got: list[int] = []
    start = CROSS_TO_FT
    while start + step <= length - CROSS_FROM_FT:
        rank = _stretch_rank(stem, start, start + step, cmap)
        if rank is not None:
            got.append(rank)
        start += step
    return max(got) if got else None


def _stretch_rank(stem: Any, start: float, stop: float, cmap: ClassMap) -> int | None:
    """One stretch of the dead-end street, ``start`` to ``stop`` back from
    its end, read on lines laid :data:`CROSS_OFFSET_FT` off it both sides:
    the busier reading, None where either reads nothing."""
    length = float(stem.length)
    if length < start + MIN_READ_EDGE_FT:
        return None
    pa = stem.interpolate(start)
    pb = stem.interpolate(min(stop, length))
    dx, dy = pb.x - pa.x, pb.y - pa.y
    run = math.hypot(dx, dy)
    if run < MIN_READ_EDGE_FT:
        return None
    ranks: list[int] = []
    for sign in (1.0, -1.0):
        nx, ny = -dy / run * CROSS_OFFSET_FT * sign, dx / run * CROSS_OFFSET_FT * sign
        rank = line_rank((pa.x + nx, pa.y + ny, pb.x + nx, pb.y + ny), cmap)
        if rank is None:
            return None
        ranks.append(rank)
    return max(ranks)


def end_reading(
    chain: Sequence[Edge],
    lot: Any,
    network: StreetNetwork,
    ends: StreetEnds,
    fabric: Fabric,
    cmap: ClassMap,
    rules: SpacingRules,
    industrial: IndustrialReach | None = None,
) -> EndReading | None:
    """A frontage no centreline runs beside, read at the public street's
    dead end it faces (driveway-street-end, 2026-12-05); None where it is
    not plainly at one, or the dead-end street's class is not read.

    The lines of ``chain`` that read no class (:func:`line_rank`) must all
    lie within :data:`END_SPAN_FT` of one end, one of them within
    :data:`END_NEAR_FT`, and that end must open onto each of them over open
    ground (:func:`_end_opens_onto`), and no other street may run
    alongside any of them (:func:`_beside_another`), and the end may not face
    another end of its own street over open ground (:func:`_gap`). The class is the dead-end street's
    own, read just back from the end (:func:`_stem_rank`); every end the
    frontage faces is read, with the frontage's other lines, and the
    busiest class kept. On a street that may
    be industrial (Canby) a reading neither collector nor arterial is
    not taken."""
    from shapely.geometry import LineString, MultiLineString, Point

    if ends.end_tree is None or lot is None:
        return None
    unread: list[Edge] = []
    ranks: list[int] = []
    for e in chain:
        if e.length_ft < MIN_READ_EDGE_FT:
            continue
        rank = line_rank((e.x1, e.y1, e.x2, e.y2), cmap)
        if rank is None:
            unread.append(e)
        else:
            ranks.append(rank)  # the rest of the frontage's own reading counts too
    if not unread:
        return None
    lines = [LineString(((e.x1, e.y1), (e.x2, e.y2))) for e in unread]
    whole = MultiLineString([list(g.coords) for g in lines])
    spec = spec_of(rules.map)
    faced: list[tuple[float, float]] = []
    stem_lines: set[int] = set()
    for raw in ends.end_tree.query(whole, predicate="dwithin", distance=END_NEAR_FT):
        k = int(raw)
        end = ends.ends[k]
        at = Point(end)
        if max(at.distance(Point(x, y)) for g in lines for x, y in g.coords) > END_SPAN_FT:
            continue
        if not _end_opens_onto(end, lines, lot, fabric):
            continue
        walked = _stem(ends, network, k)
        if walked is None:
            return None
        stem, idxs = walked
        if _beside_another(unread, network, idxs) or _gap(ends, network, k, fabric):
            return None
        rank = _stem_rank(stem, cmap)
        if rank is None:
            return None
        faced.append(end)
        stem_lines |= idxs
        ranks.append(rank)
    if not faced:
        return None
    got = rules.class_of_rank(max(ranks), spec)
    if got is None:
        return None
    if (
        rules.industrial is not None
        and got not in rules.frontage
        and (industrial or NO_INDUSTRIAL_READ).may_be(network, tuple(sorted(stem_lines)))
    ):
        return None
    return EndReading(got, tuple(faced), frozenset(stem_lines), tuple(ranks))


def end_answer(
    chain: Sequence[Edge],
    reading: EndReading,
    network: StreetNetwork,
    ends: StreetEnds,
    cmap: ClassMap | None,
    rules: SpacingRules,
    half_widths: Mapping[str, float] | None = None,
    industrial: IndustrialReach | None = None,
    every_spot: list[bool] | None = None,
) -> tuple[str, str]:
    """``(answer, why)`` for a frontage read at a street's dead end
    (:func:`end_reading`). ``every_spot`` takes a True where the whole
    frontage clears, not one apron on it alone (:func:`end_apron`).

    Every code held here measures its spacing from an intersecting street
    (its corner, right-of-way line, curb return or centreline; read city by
    city, driveway-street-end hand-off), never from a street's end, so a
    driveway at the end is spaced from the intersections within reach of
    the frontage. Each is taken at its straight-line distance to the nearest
    point of the frontage, shorter than any distance along the street, and
    must clear the rule's figure plus the cross street's half right-of-way
    by the basis and the frontage street's own half right-of-way (the
    largest the row holds, never under the 40 ft default; the curb return's
    35 ft on that basis): CLEAR where every one does. Every point where two
    lines of any kind meet is an intersection here (an alley, a private
    road, a drive, a change of name), its cross class read as
    :func:`cross_class` reads one and the strictest rule taken where it is
    not read; a line crossing the dead-end street without a node counts
    too. Anything short is UNREAD, never BLOCKED: the placement is not
    worked out."""
    import shapely
    from shapely.geometry import MultiLineString, Point

    cls = reading.cls
    if cls in rules.frontage:
        return UNREAD, f"{cls} at a street end: driveways spaced from other driveways"
    if cls in rules.unread:
        return UNREAD, f"{cls} at a street end: the code's rule here is not measured"
    applying = [r for r in rules.intersections if cls in r.on]
    if not applying:
        if every_spot is not None:
            every_spot.append(True)
        return CLEAR, f"{cls} at a street end: no spacing rule"
    if sum(e.length_ft for e in chain) <= 2 * PASS_INSET_FT:
        return UNREAD, f"{cls} at a street end: no room for an apron"  # as chain_answer
    half = max((DEFAULT_CROSS_STREET_HALF_ROW_FT, *(half_widths or {}).values()))
    front = MultiLineString([[(e.x1, e.y1), (e.x2, e.y2)] for e in chain])

    def need(cross: str | None) -> float:
        out = 0.0
        for r in applying:
            fig = 0.0
            if cross is None or cross in r.cross:
                fig = max(r.figure_ft, r.fail_ft)
            if r.unread_cross and (cross is None or cross in r.unread_cross):
                fig = max(fig, UNREAD_CROSS_REACH_FT)
            if fig > 0.0:
                out = max(out, fig + _allowance(r.basis, half) + half)
        return out

    reach = need(None)
    points: list[tuple[tuple[float, float], tuple[int, ...]]] = []
    if ends.junction_tree is not None:
        for raw in ends.junction_tree.query(front, predicate="dwithin", distance=reach):
            k = int(raw)
            points.append((ends.junctions[k], ends.junction_lines[k]))
    # A line crossing the dead-end street where the file draws no node.
    for idx in reading.stem:
        stem = network.geoms[idx]
        for raw in network.tree.query(stem, predicate="crosses"):
            other = int(raw)
            if other in reading.stem:
                continue
            for p in shapely.get_parts(shapely.intersection(stem, network.geoms[other])):
                if p.geom_type == "Point":
                    points.append(((float(p.x), float(p.y)), (other,)))
    nearest: float | None = None
    short: str | None = None
    held: list[tuple[Any, float]] = []
    for point, lines in points:
        others = [i for i in lines if i not in reading.stem]
        cross = cross_class(network, others, point, cmap, rules, industrial) if others else None
        d = float(Point(point).distance(front))
        held.append((Point(point), need(cross)))
        if d < need(cross) and short is None:
            short = (
                f"{cls} at a street end: an intersection {d:.0f} ft from the frontage, inside "
                f"{need(cross):.0f} ft"
            )
        nearest = d if nearest is None else min(nearest, d)
    if short is not None:
        at_end = [
            e.length_ft < MIN_READ_EDGE_FT
            or (cmap is not None and line_rank((e.x1, e.y1, e.x2, e.y2), cmap) is None)
            for e in chain
        ]
        at = end_apron(chain, held, at_end) if cmap is not None else None
        if at is None:
            return UNREAD, short
        return CLEAR, (
            f"{cls} at a street end: clear for an apron {at:.0f} ft along the frontage "
            f"(nearest intersection {nearest:.0f} ft from the frontage; {reach:.0f} ft needed at most)"
        )
    far = "no intersection" if nearest is None else f"nearest intersection {nearest:.0f} ft"
    if every_spot is not None:
        every_spot.append(True)
    return CLEAR, f"{cls} at a street end: clear ({far}; {reach:.0f} ft needed at most)"


#: Contiguous lines of a frontage meet within this (rounding in the edge
#: list); a gap wider and no apron is placed on it. Not a code figure.
APRON_JOIN_FT = 0.5
#: Apron placements are tried this far apart along a frontage at a street
#: end. Not a code figure.
APRON_STEP_FT = 1.0


def end_apron(
    chain: Sequence[Edge], held: Sequence[tuple[Any, float]], at_end: Sequence[bool] | None = None
) -> float | None:
    """Where on a frontage at a street end an apron clears every
    intersection (:func:`end_answer`): the station of its near edge, None
    where none does. ``at_end`` marks the frontage's lines an apron may sit
    on (those that read no class of their own, so face the street's end, and
    those too short to read); None, every line. A line beside a street the
    map classes is that street's frontage, and its driveway is that
    street's question (Portland's lowest-classified street among them), so
    no apron is placed on it here.

    The apron is placed as :func:`chain_answer` places one (:data:`PASS_APRON_FT`
    wide, cut to the frontage less :data:`PASS_INSET_FT` at each end where
    shorter, kept that far in from each end where it fits), at every
    :data:`APRON_STEP_FT` along the frontage, and every intersection must lie
    at least its figure (``held``: the point and the distance it needs) from
    every point of the apron, in a straight line, which is never longer than
    the distance along the street the codes measure. None also where the
    frontage's lines do not join end to end."""
    from shapely.geometry import LineString
    from shapely.ops import substring

    if not chain:
        return None
    for a, b in zip(chain, chain[1:]):
        if math.hypot(a.x2 - b.x1, a.y2 - b.y1) > APRON_JOIN_FT:
            return None
    line = LineString([(chain[0].x1, chain[0].y1), *((e.x2, e.y2) for e in chain)])
    length = float(line.length)
    width = min(PASS_APRON_FT, max(length - 2 * PASS_INSET_FT, 0.0))
    inset = PASS_INSET_FT if length >= PASS_APRON_FT + 2 * PASS_INSET_FT else 0.0
    if width <= 0:
        return None
    spans: list[list[float]] = []
    run = 0.0
    for k, e in enumerate(chain):
        nxt = run + math.hypot(e.x2 - e.x1, e.y2 - e.y1)
        if at_end is None or at_end[k]:
            if spans and abs(spans[-1][1] - run) < 1e-6:
                spans[-1][1] = nxt
            else:
                spans.append([run, nxt])
        run = nxt
    start = inset
    while start + width <= length - inset + 1e-6:
        if not any(a - 1e-6 <= start and start + width <= b + 1e-6 for a, b in spans):
            start += APRON_STEP_FT
            continue
        apron = substring(line, start, start + width)
        if all(float(apron.distance(p)) >= need for p, need in held):
            return start
        start += APRON_STEP_FT
    return None


def load_signals(sources: Path, spec: Signals | str) -> SignalPoints | None:
    """The signals of the snapshot's signal datasets (``spec``, or one key);
    None where the main one is missing (no intersection is then settled).
    A missing covered area or state signal map settles no corner it would
    have covered; missing state routes leave every corner unsettled but a
    signalized one."""
    from shapely import union_all
    from shapely.geometry import shape

    from flats.geom.street_class import _dataset_path
    from flats.ingest.delta import iter_features

    if isinstance(spec, str):
        spec = Signals(spec, "")
    manifest_path = sources / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}

    def shapes(key: str) -> list[Any] | None:
        path = _dataset_path(sources, manifest, key)
        if not key or not path.is_file():
            return None
        return [shape(f["geometry"]) for f in iter_features(path) if f.get("geometry")]

    points = shapes(spec.map)
    if points is None:
        return None
    loaded = {spec.map}
    for key in spec.also:
        more = shapes(key)
        if more is not None:
            points += more
            loaded.add(key)
    area = shapes(spec.covered) if spec.covered else None
    covered = union_all(area) if area else None
    routes: list[Any] | None = ()
    if spec.state_routes:
        routes = shapes(spec.state_routes)
    return SignalPoints.build(points, covered, routes, bool(spec.state_map) and spec.state_map in loaded)


def lowest_frontages(classes: Sequence[str | None], lowest: LowestOnly) -> list[int] | None:
    """The frontages (indices into ``classes``) a code that takes the
    driveway only from the lowest-classified street lets it use; None where
    that street is not known. A frontage whose class is unread, or a word
    ``order`` does not rank, may be the lowest unless a read frontage is
    already of the lowest rank there is (``order``'s least)."""
    ranks = [None if c is None else lowest.order.get(c) for c in classes]
    known = [r for r in ranks if r is not None]
    if not known:
        return None
    low = min(known)
    if None in ranks and low > min(lowest.order.values()):
        return None
    return [i for i, r in enumerate(ranks) if r == low]


def half_widths_of(row: Mapping[str, Any]) -> dict[str, float]:
    """The measured half-widths a bridge row holds, by street key (as the
    Durham apron reads them)."""
    from flats.geom.street_class import street_key

    out: dict[str, float] = {}
    try:
        width_rows = json.loads(row.get("road_widths_json") or "[]")
    except (TypeError, ValueError):
        return out
    for width_row in width_rows:
        if not isinstance(width_row, (list, tuple)) or len(width_row) < 7:
            continue
        try:
            half = abs(float(width_row[4]))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(half) or not isinstance(width_row[6], list):
            continue
        for name in width_row[6]:
            key = street_key(name)
            if key:
                out[key] = max(out.get(key, 0.0), half)
    return out


__all__ = [
    "BLOCKED",
    "CLEAR",
    "EndReading",
    "Fabric",
    "IndustrialReach",
    "StreetEnds",
    "end_answer",
    "end_reading",
    "load_street_ends",
    "IndustrialStreets",
    "SPACING_MAPS",
    "UNREAD",
    "SpacingRules",
    "ZoneBar",
    "ZoneRelief",
    "chain_answer",
    "LowestOnly",
    "SIGNAL_REACH_FT",
    "SignalPoints",
    "Signals",
    "TIntersection",
    "T_STEM_READ_FT",
    "UnlistedDefault",
    "load_signals",
    "t_top_half",
    "cross_from_across",
    "load_maps",
    "lowest_frontages",
    "industrial_polygons",
    "industrial_reach",
    "fabric_half_width",
    "load_fabric",
    "lot_half_width",
    "cross_abuts_lot",
    "load_rules",
    "missing",
    "read_lot",
    "rules_for",
]
