"""Lot width and lot depth, each measured the way the code asking for it defines it.

s4 measures *frontage*: the run of boundary that touches a street, summed over
every street-facing edge. That is not a width and it is not a depth, and the
distance between those three things is where this module lives.

Thirteen jurisdictions in this corpus state a minimum lot width, a minimum lot
depth, or both. Their glossaries were read end to end before a line of this was
written, because a measurement built before the definitions are read is one
city's definition applied to another city's rule. What came back is **six width
forms and three depth forms** -- fewer than thirteen, far more than one -- plus
a second axis nobody would guess from the standards themselves: *which edge is
the front*, which several cities answer differently and two of them hand to the
applicant.

The two axes are independent, so they are separate here. A city names a front
rule and a measure; an orientation is a candidate front; a measurement is a
measure taken in the frame that front defines.

Width forms
-----------

``side_midpoints``
    "The perpendicular distance measured between the midpoints of the two
    principal opposite side lot lines and generally at approximately right
    angles to the lot depth." Oregon City OCMC 17.04.700, Happy Valley MC
    16.12, Portland 33.930.100.B (every zone but the single-dwelling ones),
    and the second of West Linn's two width rows.

    On a corner lot the "side lot lines" are read from the chosen front --
    the longer street edge becomes a side, as Happy Valley's glossary says
    outright -- rather than from s4's ``S`` class, which on a corner lot is
    empty. Until 2026-09-11 that emptiness was refusing every corner lot in
    Oregon City, 2,724 of them, for want of a line the city had already named.

``midway_front_rear``
    "The horizontal distance between the side lot lines, measured at right
    angles to the lot depth **at a point midway between the front and rear lot
    lines**." Multnomah unincorporated 39.2000, Fairview 19.13, Troutdale
    1.020, Wood Village 720.030 -- four cities sharing one sentence.

    It is a near neighbour of ``side_midpoints`` and it is not the same line.
    That form joins the midpoints of the two sides, which on a lot with one
    long side and one short one is a skewed chord; this one is square to the
    depth axis at the halfway mark. They agree on a rectangle and part company
    on exactly the parcels a width rule is written for.

``center_parallel``
    "Parallel to the front lot line, at the center of the lot." Tualatin TDC
    31.060. Its second half -- "or, in the case of a corner lot, the horizontal
    distance between the front lot line and a side lot line" -- is a different
    measurement on a different pair of lines, so corner lots are refused rather
    than measured wrong.

``building_line``
    "The horizontal distance between side lot lines measured **at the Building
    line**." Milwaukie MMC 19.200. At the setback, not at the kerb, which on
    anything that tapers toward the road is the difference between a refusal
    and a pass.

    Gresham too, and it is worth saying why, because Gresham's glossary reads
    like ``side_midpoints``: 3.0100 defines *Lot Width* as "the perpendicular
    distance measured between the mid-points of the two principal opposite
    side lot lines". But every table that states the standard -- 4.0130 E,
    4.1130 and Springwater's 4.1508 D -- heads the row **"Width at building
    line"**, and 3.0100 defines *Building Line* as "a line parallel to the
    front lot line and passing through the most forward point or plane of a
    building". The table is the more specific statement about where THIS
    standard is taken, so it governs; on a vacant lot the most forward legal
    building line is the front setback, which is the same line Milwaukie
    measures at. The two forms agree on a rectangle and differ on a wedge,
    where the table's line sits nearer the street and is the stricter of the
    two -- the conservative direction.

``mean_width``
    "The **mean** horizontal distance between the side lot lines of a lot
    measured within the lot boundaries." Wilsonville 4.planning. Not a line at
    all -- an average of every line.

``front_line``
    The width AT the front lot line: West Linn's first width row, "Minimum lot
    width at front lot line" (CDC 08.070 and every residential chapter), with
    lot width defined in CDC 02.030 as "the horizontal distance between side
    lot lines, measured at right angles to the lot depth". It is
    ``building_line`` with no setback -- the row the lot meets at the street,
    not its frontage, which on a skewed front is the longer of the two. Taken
    only as a second width (``extra_width_measures``, FOLLOWUPS 234): West
    Linn's own column carries its average row.

``setback_lines_mean``
    "The average width of a lot when measured at the front and rear setback
    lines for a principal use." Canby CMC 16.04.380. The mean of the width at
    the front setback line and the width at the rear setback line, each read
    across the lot square to the depth axis; refused without both setbacks.

``setback_rectangle``
    Portland 33.930.100.A, single-dwelling zones, and the only one of the six
    that is not a distance: "lot width is measured by placing a rectangle along
    the minimum front building setback line ... minimum depth of 40 feet, or
    extend to the rear property line, whichever is less. The rectangle must fit
    entirely within the lot." It is a fit test, so what is returned is the
    widest rectangle that fits -- a number the zone's standard can still be
    compared against, obtained the way the city obtains it.

``band_least`` and ``band_most``
    Not one line but the two ends of every line a code leaves open. Cornelius
    CMC 18.195.120: "the horizontal distance between the side lot lines,
    ordinarily measured parallel to the front lot line" -- parallel to the
    front, and nowhere said along the depth. Washington County NMU and CCMU
    print an "average lot width" (85 ft) that CDC 106 never defines, and an
    average of widths cannot be less than the least of them nor more than
    the most. So the lot is cut by lines parallel to the front, from the top
    of the front lot line (and any corner arc beside it) up, every line whose
    two ends both stand on side lot lines counts, and the narrowest and the
    widest are kept. FLATS passes the
    row only where the narrowest clears it and fails it only where the widest
    misses; between the two the answer is the reading's, and the lot is held
    (holds-lotdims, 2026-12-05). Refused where the lot has no rear lot line
    opposite the front (a triangle), since the band then has no end.

Depth forms
-----------

``midpoints``
    "From the mid-point of the front lot line to the mid-point of the opposite,
    usually the rear, lot line." Oregon City, Gresham, Happy Valley, Portland
    33.930.103.

``average``
    "The **average** horizontal distance between the front lot line and the
    rear lot line." Milwaukie MMC 19.200, West Linn CDC 02.030, Wilsonville
    ("mean average ... measured within the lot boundaries"), and Fairview and
    Wood Village, whose term is *"Lot depth, average"* and whose wording -- "the
    average distance from the **narrowest frontage** to the lot line opposite"
    -- also settles their front rule.

``mid_width``
    "The horizontal distance measured midway between the front and rear lot
    lines. In the case of a corner lot, the depth shall be the length of its
    longest side lot line." Troutdale 1.020. One line up the middle, with an
    explicit corner override that is a different measurement again.

Front lot line rules
--------------------

``narrowest``
    The shortest street-facing run is the front. Oregon City ("for corner lots,
    the front lot line is that with the narrowest frontage"), Portland ("the
    shortest of the lot lines that abut a street"), West Linn ("the shortest
    lot line along a street"), Wilsonville ("the shortest lot line along a
    tract with a pathway, street, or private drive"), Fairview and Wood Village
    (by their depth definition, "from the narrowest frontage"), and Happy
    Valley, whose front-lot-line entry offers the applicant the choice but
    whose side-lot-line entry states flatly that "on a corner lot, the longer
    lot line that abuts a street is a side lot line". Those two sentences are
    in tension; ``narrowest`` is the subset of the applicant's options, so it
    is the reading that cannot be more generous than the city allows.

    Wilsonville states the rule twice and only one of them is this. Item 121
    opens "for purposes of the solar access regulations" and is scoped to them;
    item 161 is the general definition. Taking the first would be the
    catalogued **wrong scope** shape.

``applicant_choice``
    Every street-facing direction is a candidate and the lot conforms if any
    one of them satisfies the standards. Milwaukie ("the street on which the
    existing or contemplated development will face"), Troutdale ("front lot
    lines on corner lots may face either street"), Portland where two street
    lot lines tie -- and Gresham, which describes :func:`pick` outright:

        "For a corner lot where there is no existing building, the front lot
        line is determined by the orientation necessary to achieve minimum
        required lot depth. If lot depth may be met in both directions, then
        the applicant may determine which lot line is the front lot line."

``every``
    The city names a front for some purposes and not for this one, or names
    every street a front, and the measurement is defined from "the" front:
    Tualatin TDC 31.060's corner-lot width ("the horizontal distance between
    the front lot line and a side lot line") and Sherwood SZCDC 16.10.020
    ("there shall be as many front lines as there are street frontages",
    the same corner-lot width sentence). A lot with one street-facing
    direction is measured as usual. A corner lot is not given a front: it is
    measured facing every street, :func:`pick` returns nothing, and
    :func:`bounds` carries the least and the most of each dimension across
    the fronts, so FLATS passes it only where it conforms facing every
    street and fails it only where it fails facing every one (holds-lotdims,
    2026-12-05).

``None``
    The city does not say. The measurement is then taken only on a lot with one
    street-facing direction, where the question cannot arise, and a corner lot
    is refused. A city that states no rule must not be handed one.

This is the catalogued **applicant's choice** false-positive shape arriving as
a measurement rule rather than a reading one, and it is why this module returns
*every* orientation rather than a number. Width and depth have to be satisfied
by **one** front, not by the best front for each: a lot that is wide enough
facing north and deep enough facing east conforms to neither standard. Taking
the maximum of each independently would be an amnesty, and it is the specific
error :func:`pick` exists to prevent.

The refusals
------------

Every function returns ``None`` for "I could not take this measurement", and a
``None`` is a lot held for review. That is the shape of the whole module: it
converts *unmeasured* into *measured* where it honestly can, and leaves the
rest where it was. A dimension this module invents is worse than one it
declines, because a declined lot goes in front of a person and an invented one
can go green.

Two cities are deliberately not served. **Lake Oswego** states a width and
declares no definitions chapter, and is switched off in this screen anyway.
**West Linn**'s first width row is headed "Minimum lot width AT FRONT LOT
LINE", so its number is the street edge s4 already measures and nothing here
may touch it; only its *average* row is measured here.

One zone is not served either. Tualatin's RML table (TDC 41.220) heads its
row "Minimum AVERAGE lot width", and 31.060 defines that as "the sum of the
length of the front lot line and the rear lot line divided by 2" -- a seventh
form, on two lines neither ``center_parallel`` nor anything else here draws.
RML has no mapped lots, so no form was built for it; its standard is left
unset in rules.yaml with the reason beside it.

Odd-shaped lots
---------------

Steph 2026-12-06 (rulings.yaml 2026-12-06-odd-lot-width-measured, "Build
it"): the lots s4 used to leave tier C for their shape -- L-shaped, notched,
curved fronts -- and whose back and side lines the screen now labels itself
(`s4_edges.screen_labels`, ``lines_by``) are measured too, by the SAME
city definition every other lot is (the forms above), with ``odd=True``.
Each form is taken only where its words still name one line on the shape;
where they do not, the lot is left unmeasured (held), never measured by a
guess:

* a line across the lot (every ``_row`` form, the band, ``center_parallel``)
  must cut the lot in ONE piece, and both its ends must stand on side lot
  lines seen from this front (:func:`_sides_facing`): "the horizontal
  distance between the side lot lines" names no single distance where the
  line crosses the lot twice or ends on a front or rear line;
* ``side_midpoints`` needs exactly two principal side lot lines, not the
  best pair of three;
* ``midpoints`` depth needs one rear lot line: the lines opposite the front
  must lie on one line (within the simplify tolerance), not a stepped back;
* ``average`` and ``mid_width`` depth count a column only where it ends on a
  line opposite the front; a column ending on a notch's side refuses it.

A flag lot -- s4's pole, or a lot narrower at its street lines than behind
them and narrower there than the zone's minimum lot width and 30 ft -- is
not measured: the codes measure a flag lot's width on its flag portion
(Portland 33.110 note [5], ``or/multnomah/portland/33.110.txt#L404``; Tigard
18.40.080, ``or/washington/tigard/tdc.18.40.measurements.txt#L220``, by a
figure) or put its front lot line on the
flag (Milwaukie, Beaverton, Oregon City, Gladstone, Multnomah), and finding
the flag portion's lines is a person's reading. ``s4_edges.measure_tier``
decides that.

Checked against a second implementation
---------------------------------------

Run on 2026-09-11 over the 6,931 Milwaukie parcels in ``s4_lots.parquet``,
against ``/root/milw_dims.py`` on LXC 137 -- an implementation of the same two
MMC 19.200 sentences, written the day before this module existed and sharing no
code with it.

``building_line`` **width agreed on 4,178 of 4,212 single-front parcels within
1 ft, median 0.03 ft.** Two readings of one sentence, arriving at the same line.

``average`` depth agreed to a median of **0.004 ft on 3,132 parcels** and then
parted company on 1,080, and the disagreement is worth more than the agreement
because it found a bug -- in the other one, twice:

* **971 parcels, this module reading higher by ~1/41 of the depth.** The other
  implementation samples 41 columns across the front lot line and counts the
  degenerate one at the far corner -- where the cut touches a single point --
  as a *zero-depth* sample. One zero in a mean of forty-one: 199.98 ft against
  195.11, 202.82 against 197.88. :func:`_column` returns ``None`` there
  instead, which is why. Pinned by
  ``test_a_lot_line_a_thousandth_of_a_foot_out_of_square_is_still_100_ft_deep``.
* **A rounded frame, worth 2.387 ft of median error.** The other implementation
  buckets street-facing edges to 5 degrees and then rotates the lot by the
  *bucket*, up to 2.50 degrees off the real bearing. Re-run on the true bearing
  its median disagreement with this module fell from 2.387 ft to 0.004 ft,
  which is what identifies the frame as the cause rather than the arithmetic.

The 109 still apart by over 5 ft are flag lots and parcels whose body is not
attached to their own frontage, where this module measures only the piece
standing on the front lot line and the other measures to the far side of the
parcel. That is the conservative direction and it is deliberate.

On Milwaukie's own standards the two methods do not deliver the same verdict:
291 R-MD parcels fail ``min_lot_depth_ft`` here against the reference's 411,
and 264 of the 291 fail facing *every* street they touch.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass

#: Two side lines are "opposite" if the segment joining their midpoints stays
#: inside the parcel. A wedge's sides converge and are nowhere near parallel,
#: which is the whole reason this measurement exists, so parallelism cannot be
#: the test. Containment can: on an L-shaped lot the join between the midpoints
#: of two sides that do not face each other leaves the polygon.
_INSIDE_TOL_FT = 0.5

#: How far a lot line s4 hands over can stand off the parcel's true boundary.
#: s4 simplifies each ring at ``simplify_tolerance_ft`` (``common.Defaults``,
#: 1.5 ft) before it cuts edges, so a side lot line with a two-foot jog half
#: way along arrives as one straight edge whose midpoint is a foot outside the
#: lot. Tested at half a foot, the join of two such midpoints "left the
#: parcel" and a 55 by 179 ft Portland rectangle went unmeasured
#: (holds-lotdims, 2026-12-05). Containment is tested at this tolerance and
#: the width is then read on the parcel itself, never on the simplified line.
_EDGE_TOL_FT = 1.5

#: A side line shorter than this against its opposite number is a chamfered
#: corner or a jog, not a principal side lot line.
_PRINCIPAL_RATIO = 0.40

#: How far the chord is thrown before being clipped to the parcel.
_CHORD_REACH = 4.0

#: Street-facing edges within this many degrees of each other are one front.
#: A surveyed frontage on a curve is a chain of short segments a fraction of a
#: degree apart, and calling each of them a separate candidate front would turn
#: one decision into forty identical ones.
_FRONT_BUCKET_DEG = 5.0

#: How many lines an averaged measurement is taken from. The forms that say
#: "average" or "mean" do not say over what, so they are sampled evenly across
#: the run being averaged. 41 puts a sample every 2.5% of the span, which on a
#: 60 ft frontage is every 18 inches.
_SAMPLES = 41

#: Portland's rectangle is 40 ft deep "or extend to the rear property line,
#: whichever is less" (33.930.100.A).
_PORTLAND_RECT_DEPTH_FT = 40.0

#: How far off parallel a lot line can be and still be "the opposite" one. A
#: rear lot line faces the front; a side lot line does not, and on a corner lot
#: the difference is the whole measurement. The same 30 degrees s4 uses to
#: class an edge ``R``, so a lot with one street reads the same here as there.
_OPPOSITE_TOL_DEG = 30.0

#: Street-facing lot line shorter than this, sitting between two other
#: street-facing runs that turn a corner between them, is the clipped corner
#: of a corner lot -- the chamfer or the surveyed arc where two rights-of-way
#: meet -- and not a front lot line. Fairview 19.165 asks a corner radius of
#: "not less than 20 feet" at an arterial and Wilsonville 4.237 "not less
#: than ten feet" anywhere; a 25 ft radius quarter-circle is 39 ft of lot
#: line, so the cap sits above it and under the narrowest real front any
#: city here allows (Portland R5 asks 36 ft of width). Gresham measures its
#: street frontage "from the corner radius end point to the property corner"
#: (4.0130 note 10), which is the same reading.
_CLIP_MAX_FT = 45.0

#: The band forms (:func:`band_widths_ft`) throw a line across the lot at
#: least this often, so a neck in a side lot line taller than this is seen.
#: Two feet is close to s4's 1.5 ft simplify tolerance, finer than which the
#: polygon cannot tell anyway.
_BAND_STEP_FT = 2.0

#: Fewer lines than this standing on side lot lines at both ends is not a
#: band but a sliver, and the lot is left unmeasured.
_BAND_MIN_ROWS = 5

#: The narrowest lot any city here has on the ground: Portland's 25 ft
#: plats. A street-facing run at least this long may be a front; nothing
#: shorter is one on its own.
_NARROWEST_FRONT_FT = 25.0

#: Where the street ends inside the chain -- the lot's second street lies
#: past the 50 ft the edge classifier looks, so the arc has a street-facing
#: run on one side only -- nothing local tells a 33 ft chord from the 33 ft
#: front of a narrow corner lot with a street down its side, and a single
#: chord that long is left. Under this it is dropped: a 12.7 ft radius is
#: 20 ft of quarter-circle, and it sits under :data:`_NARROWEST_FRONT_FT`.
_END_CLIP_MAX_FT = 20.0

#: Two street-facing runs meet on a curve rather than at a corner when the
#: turn between them is gentle and the arc it implies is wide: radius = chord
#: / (2 sin(turn / 2)), on the shorter of the two edges meeting there, which
#: for chords surveyed on a circle is the circle's radius. Corner arcs are
#: surveyed at 10 to 25 ft radii (the two citations above); the lot line
#: around a cul-de-sac bulb is 38 to 55 ft (a West Linn bulb lot read at 38
#: to 50 across its four chords); a curving street is wider still. Measured
#: on every pair of adjacent street-facing edges in both counties on
#: 2026-09-12: joints turning 5 to 12 degrees imply a median radius of 130
#: to 280 ft, joints turning 20 to 45 degrees imply 14 to 31.
_CURVE_MIN_RADIUS_FT = 30.0

#: How far, end to end, one curved front lot line may turn before it is two.
#: A corner is 90. Summed joint by joint, not read off the two end bearings:
#: bearings here are modulo 180 and a difference between two of them is at
#: most 90, so a front wrapped 128 degrees round a lot read as 52 and passed.
#: Two West Linn lots on the outside of a hairpin had their whole street
#: line, seven and eight chords, joined into one 190 and 217 ft "front" that
#: way, and lost both their width and their depth to it.
_CURVE_MAX_SWEEP_DEG = 75.0

#: A cul-de-sac bulb, as its lot line reads. The turnaround is laid out at a
#: 40 to 55 ft right-of-way radius and the lot line sits on it, so the chords
#: of a bulb lot's front lie on a circle of that size: 45 to 58 ft on the 38
#: Happy Valley bulb lots the prototype read on 2026-09-15, one at 70; 41 to
#: 61 ft between the tenth and ninetieth percentile of the 8,280 it found
#: across both counties. A corner arc is the other way round -- the lot inside the
#: circle -- and 8 to 27 ft; a bend in a street is 100 ft and more. The
#: floor is the curve floor above, for the same reason.
_BULB_MIN_RADIUS_FT = _CURVE_MIN_RADIUS_FT
_BULB_MAX_RADIUS_FT = 80.0

#: How far the vertices of a bulb's chords may sit off the one circle fitted
#: through them. Chords surveyed on an arc fit to a hundredth of a foot;
#: three chords that merely happen to turn the same way do not.
_BULB_FIT_TOL_FT = 1.5

#: The longest step in one street's lot line that still leaves one front lot
#: line (jog-front, coordinator call 2026-12-06-jogged-front-one-line). Every
#: code in reach names the front lot line per STREET -- "the lot line
#: abutting a street" on an interior lot, and on a corner lot the shortest
#: of the lines on its streets: Portland 33.910 and Happy Valley 16.12 take
#: "a lot line, or segment of a lot line, that abuts a street"; West Linn
#: 02.030 "the lot line(s) common to the lot and a street"; Hillsboro
#: 12.01.500 "interior lots have 1 front lot line; corner lots have 2";
#: Multnomah 39.2000 frontage is the lot "on one side of a street between two
#: intersecting streets". Two pieces of one street's line joined by a step
#: are that one line, not a corner lot's two. The cap is where the corpus
#: stops being steps: of the regular lots in the rel16 s4 with a street run
#: between two parallel street runs running the same way, 1,114 steps are 1
#: to 10 ft (the ROW dedication and survey offsets, with a bump at 9-10 ft),
#: then 22 at 11 ft and a thin tail spiking at plat dimensions (20, 25, 30
#: ft): a whole lot's frontage notched out, not a step. Under s4's 1.5 ft
#: simplify tolerance there is no step to see.
_JOG_MAX_FT = 10.0

_EPS = 1e-6

WIDTH_MEASURES = frozenset({
    "side_midpoints", "midway_front_rear", "center_parallel",
    "building_line", "mean_width", "setback_rectangle",
    "front_line", "setback_lines_mean",
    "band_least", "band_most",
})

DEPTH_MEASURES = frozenset({"midpoints", "average", "mid_width"})

FRONT_RULES = frozenset({"narrowest", "applicant_choice", "every"})

#: A dimension is only taken on a lot whose shape the screen trusts. Tier C is
#: the irregular/flag pile, where "the two principal opposite side lot lines"
#: is a phrase without a referent, and tier D has no street to measure from.
MEASURABLE_TIERS = frozenset({"A", "B"})


@dataclass(frozen=True)
class Orientation:
    """One candidate front lot line, and what the lot measures facing it.

    ``front_ft`` is the length of *that* front -- one street's worth -- and is
    deliberately not s4's ``frontage_ft``, which sums every street-facing edge
    on the parcel and is therefore a number no single line is.
    """

    bearing: float
    front_ft: float
    width_ft: float | None
    depth_ft: float | None
    #: Widths under the city's OTHER measures (``extra_width_measures``), taken
    #: facing the same front, as ``(measure, width)`` pairs. A second width row
    #: on the same lot is a second line on the ground (West Linn's front line
    #: beside its average, Wilsonville's mean beside its building line), and
    #: it is read on the front the first one was judged on.
    extra: tuple[tuple[str, float | None], ...] = ()
    #: A front stepped in its street line (:func:`_front_runs` ``jogs``): the
    #: least and the most the width and the depth read with the front lot
    #: line put on each of its pieces' lines in turn, widened by the step on
    #: both sides, as ``((w_lo, w_hi) | None, (d_lo, d_hi) | None)``; None
    #: per axis where any reading failed. :func:`dimensions` keeps a reading
    #: only where its standard sits outside the range. None on every other
    #: front.
    jog: tuple | None = None


# --- the frame ---------------------------------------------------------------


def _length(e) -> float:
    return math.hypot(e[2] - e[0], e[3] - e[1])


def _midpoint(e) -> tuple[float, float]:
    return ((e[0] + e[2]) / 2.0, (e[1] + e[3]) / 2.0)


def _bearing(e) -> float:
    return math.degrees(math.atan2(e[3] - e[1], e[2] - e[0])) % 180.0


def _offset(b: float, base: float) -> float:
    """How far bearing ``b`` is from ``base``, signed, in (-90, 90].

    Bearings are taken modulo 180, so 179 degrees and 1 degree are two degrees
    apart and not 178. Every comparison and every average in this module goes
    through here for that reason.
    """
    return ((b - base + 90.0) % 180.0) - 90.0


def front_groups(edges, jogs: bool = True) -> list[tuple[float, list]]:
    """The distinct street-facing runs of this lot's boundary, longest first.
    (:func:`_front_runs` with the steps it joined left off.)"""
    return _front_runs(edges, jogs)[0]


def _front_runs(edges, jogs: bool = True) -> tuple[list[tuple[float, list]], frozenset]:
    """The distinct street-facing runs of this lot's boundary, longest first,
    and the lot lines (``tuple(e[:4])``) that are steps joined into one
    (``jogs``; empty where none was, or ``jogs`` is False).

    Each run is one candidate front lot line. They are found by walking the
    boundary in order and breaking where the street stops or the boundary
    turns, rather than by bucketing every street-facing segment by bearing,
    because the two answers differ on exactly the parcel this has to get right.

    A frontage on a curve is surveyed as a chain of short near-collinear
    pieces. Bucketing splits that chain the moment its total sweep exceeds the
    tolerance, handing back three or four candidate fronts where the city sees
    one -- and then "the front lot line is the narrowest" picks a ten-foot
    surveyor's segment and measures the whole lot square to it. Oregon City
    settles this in the text: "when the lot line abutting a street is curved,
    the front lot line follows the curve" (OCMC 17.04.490). A run does.

    A run is built in two steps. Pieces within :data:`_FRONT_BUCKET_DEG` of
    each other are one run outright. Then two runs that meet on a curve --
    turning no more than :data:`_OPPOSITE_TOL_DEG`, on an arc at least
    :data:`_CURVE_MIN_RADIUS_FT` wide, and not sweeping more than
    :data:`_CURVE_MAX_SWEEP_DEG` end to end once joined -- are joined too. A
    Fairview lot on a bend surveyed as five chords eleven to thirteen degrees
    apart is one front under that and five under the bucket alone; the bucket
    alone gave it a 13 ft front and a 20 ft depth on a 73,000 sq ft parcel.
    The radius is what keeps the corner out of it: a corner arc is drawn at
    ten to twenty-five feet, a bend in a street at a hundred or more.

    A corner, by contrast, turns through something near a right angle in one
    step, which breaks the run and gives the two fronts a corner lot has.

    And the corner itself is not a third one. Where two streets meet the lot
    line is usually clipped -- a chamfer, or an arc surveyed as a few short
    chords -- and each piece of that clip is a street-facing run in its own
    right, turning too sharply to join either neighbour. Under "the front lot
    line is the shortest lot line abutting a street" a ten-foot chamfer won
    against both streets on 3,995 lots the day the rule went live, and the
    whole parcel was then measured square to a line nobody would build to.
    So a chain of short runs between two street-facing runs that turn a
    corner between them is dropped from the candidates. Its length still
    counts in s4's frontage sum; it is only not a front. The two runs that
    bound the chain are the nearest on each side that are a street line in
    their own right: not short (:data:`_CLIP_MAX_FT`), or the run the
    street ends on when that is long enough to be a front by itself
    (:data:`_NARROWEST_FRONT_FT`), so a 35 ft front on a narrow corner lot
    bounds the arc beside it rather than being swallowed into it, while the
    22 ft second chord of a bent front does not, and stays in the chain
    with the first. Where the street ends inside the chain, so that it has
    a bounding run on one side only, the chain hangs from the nearest run
    toward it that could be a front by itself, not from the nearest long
    one: a Wilsonville lot with a 70 ft front, a 44 ft second front and a
    3 ft stub past that read the stub and the second front as one 47 ft
    chain off the 70, over the cap, and kept the stub as a front. Of the
    3,588 clean-shape lots on 2026-09-15 with a street-facing run under 20
    ft beside one of 45 or more, 217 were that shape, and 118 more were the
    same stub beside a front of 25 to 45 ft. Between two long runs the chain is
    the corner whatever its radius (Gresham 4.0130 note 10 measures frontage
    "from the corner radius end point"); between a long run and a short
    street, it is a clip only if it is short all told and not smooth at
    every joint, because a chain that is smooth from end to end and ends at
    a side lot line is the frontage of a lot on a cul-de-sac bulb, and that
    is a front.

    A corner arc at the end of the street -- a Portland lot with an 86 ft
    front, a 13 ft chord turning fifty degrees, then the side lot line,
    because its second street lies past the 50 ft the edge classifier looks
    -- has a bounding run on one side only, and nothing local tells a 33 ft
    chord there from the 33 ft front of a narrow corner lot with a street
    down its side. So off the end of a run that could be a front
    (:data:`_NARROWEST_FRONT_FT`) a chain that turns away and is not smooth
    is dropped when it is under :data:`_END_CLIP_MAX_FT` all told; or, up to
    :data:`_CLIP_MAX_FT`, when it is two or more chords on a circle tighter
    than any street bend (:data:`_CURVE_MIN_RADIUS_FT`), turning the same
    way at every joint and meeting the side lot line at a tangent as a
    corner arc does and a second street never does -- a Wilsonville lot
    read its 79 ft front as 7 ft on the 7 and 19 ft chords of a 24 ft
    radius. A 25 ft front, one chord, is never in reach of either.

    Nor is the last 50 ft of a side lot line a front. The edge classifier
    marks a lot line street-facing for lying within reach of a street, and
    the end of a side lot line where it meets the street qualifies; what
    gives it away is that it continues straight into a lot line that is not
    street-facing, and turns a corner into one that is. A Portland lot with
    a 62 ft front read its 30 ft of side line as the front and measured 200
    ft of width across it. Such an edge is dropped before the runs are
    built, unless the lot has no other street-facing edge.

    Clips are taken before the curves are joined, because the joint where a
    straight street meets its own corner arc turns half a chord's step and
    reads as an arc twice as wide as the corner really is; and taken again
    after, because a front surveyed as four chords of 12 ft is short in
    every piece and long as a run, and the corner beside it is only a clip
    once the run is one thing. The two passes alternate until nothing moves.
    The turn matters too: a 20 ft by 766 ft strip in Oregon City with a
    street along both long sides has a 20 ft end between two street-facing
    runs, and that end is its front, not a clip. Where every run on the lot
    would go that way nothing is dropped, because a lot has to have a front
    and a sliver made of clips is a shape for tier C, not for this.

    And a step in one street's line is not a front either (``jogs``,
    jog-front, coordinator call 2026-12-06-jogged-front-one-line). Two street
    runs travelling the same way (within :data:`_OPPOSITE_TOL_DEG`), joined
    by street-facing runs no longer than :data:`_JOG_MAX_FT` all told and
    each longer than that join, are one street's lot line stepped by a
    dedication or a survey offset: an 8 ft step between a 70 ft and a 140 ft
    piece of one Portland street made the step the "narrowest front" and the
    lot 303 ft wide (regular-width-faults). The pieces and the step become
    one run, whose bearing is the pieces' alone. The steps along one run may
    not wander more than the cap from its first piece's line all told (a
    staircase is a diagonal street, not a step), nor its pieces sweep more
    than :data:`_CURVE_MAX_SWEEP_DEG`. Odd-shaped lots (``jogs`` False) keep
    their own guard. :func:`orientations` reads a stepped front on both its
    pieces' lines and keeps a reading only where the step cannot change it
    (:func:`dimensions`).
    """
    n = len(edges)
    is_front = [
        bool(len(e) > 4 and e[4] == "F" and _length(e) > _EPS) for e in edges
    ]
    if not any(is_front):
        return [], frozenset()
    steps: set[int] = set()
    # The last 50 ft of a side lot line: straight on from a lot line that is
    # not street-facing, and turning a corner into one that is.
    tails = [
        i for i in range(n) if is_front[i] and any(
            not is_front[nb]
            and _length(edges[nb]) > _EPS
            and abs(_offset(_bearing(edges[nb]), _bearing(edges[i]))) <= _FRONT_BUCKET_DEG
            and is_front[other]
            and abs(_offset(_bearing(edges[other]), _bearing(edges[i]))) > _OPPOSITE_TOL_DEG
            for nb, other in (((i - 1) % n, (i + 1) % n), ((i + 1) % n, (i - 1) % n))
        )
    ]
    if len(tails) < sum(is_front):
        for i in tails:
            is_front[i] = False
    runs: list[list[int]] = []
    prev_i = None
    for i, e in enumerate(edges):
        if not is_front[i]:
            prev_i = None
            continue
        if (
            runs
            and prev_i == i - 1
            and abs(_offset(_bearing(e), _bearing(edges[prev_i]))) <= _FRONT_BUCKET_DEG
        ):
            runs[-1].append(i)
        else:
            runs.append([i])
        prev_i = i
    # The boundary is a ring, so a run can straddle the start of the list.
    if (
        len(runs) > 1
        and is_front[0]
        and is_front[n - 1]
        and abs(_offset(_bearing(edges[0]), _bearing(edges[n - 1])))
        <= _FRONT_BUCKET_DEG
    ):
        runs[0] = runs[-1] + runs[0]
        runs.pop()

    def _run_len(idx: list[int]) -> float:
        return sum(_length(edges[i]) for i in idx)

    def _contiguous(a: list[int], b: list[int]) -> bool:
        return b[0] == (a[-1] + 1) % n

    def _on_a_curve(a: list[int], b: list[int]) -> bool:
        """Runs ``a`` then ``b``, consecutive on the ring, meet on a curve."""
        ea, eb = edges[a[-1]], edges[b[0]]
        turn = abs(_offset(_bearing(eb), _bearing(ea)))
        if turn > _OPPOSITE_TOL_DEG:
            return False
        radius = min(_length(ea), _length(eb)) / (2.0 * math.sin(math.radians(turn) / 2.0))
        if radius < _CURVE_MIN_RADIUS_FT:
            return False
        # A step joined into either run turns twice and says nothing of the
        # street's sweep (`_join_step`).
        joined = [i for i in a + b if i not in steps]
        sweep = abs(sum(
            _offset(_bearing(edges[j]), _bearing(edges[i]))
            for i, j in zip(joined, joined[1:])
        ))
        return sweep <= _CURVE_MAX_SWEEP_DEG

    def _bounding(k: int, step: int) -> int | None:
        """The nearest run from ``runs[k]`` in direction ``step`` that is a
        street line a clip can hang from: one that is not short, or the run
        the street ends on when that is long enough to be a front by itself.
        None if the street ends at ``runs[k]``, or on something shorter."""
        j = k
        while True:
            j2 = (j + step) % len(runs)
            a, b = (runs[j], runs[j2]) if step > 0 else (runs[j2], runs[j])
            if j2 == k or not _contiguous(a, b):
                return None if j == k or _run_len(runs[j]) < _NARROWEST_FRONT_FT else j
            j = j2
            if _run_len(runs[j]) >= _CLIP_MAX_FT:
                return j

    def _tight_arc(path: list[int], step: int) -> bool:
        """``path`` is an anchor run and the chain off its end, in ring
        order. True when the chain is chords of a corner arc: turning the
        same way at every joint from the anchor on, on a circle under
        _CURVE_MIN_RADIUS_FT at every joint inside the chain (the anchor's
        own joint is left out, because a straight line meeting its arc turns
        half a chord's step and reads twice as wide), and meeting whatever
        lot line follows at a tangent."""
        joints = [(edges[runs[x][-1]], edges[runs[y][0]]) for x, y in zip(path, path[1:])]
        turns = [_offset(_bearing(eb), _bearing(ea)) for ea, eb in joints]
        if len({t > 0 for t in turns}) > 1 or any(abs(t) < _EPS for t in turns):
            return False
        anchor_joint = 0 if step > 0 else len(joints) - 1
        for q, ((ea, eb), t) in enumerate(zip(joints, turns)):
            if q == anchor_joint:
                continue
            radius = min(_length(ea), _length(eb)) / (2.0 * math.sin(math.radians(abs(t)) / 2.0))
            if radius >= _CURVE_MIN_RADIUS_FT:
                return False
        fi = runs[path[-1]][-1] if step > 0 else runs[path[0]][0]
        beyond = edges[(fi + step) % n]
        return abs(_offset(_bearing(beyond), _bearing(edges[fi]))) <= _OPPOSITE_TOL_DEG

    def _is_clip(k: int) -> bool:
        if _run_len(runs[k]) >= _CLIP_MAX_FT:
            return False
        before, after = _bounding(k, -1), _bounding(k, +1)
        if before == after:
            return False
        if before is not None and after is not None:
            chain, j = [], (before + 1) % len(runs)
            while j != after:
                chain.append(j)
                j = (j + 1) % len(runs)
            # Two streets meeting turn a corner. Two street-facing runs that
            # are parallel to each other are the long sides of a strip with a
            # street on three sides, and the short end between them is its
            # front.
            turn = abs(_offset(_mean_bearing(runs[after]), _mean_bearing(runs[before])))
            if turn <= _OPPOSITE_TOL_DEG:
                return False
            if _run_len(runs[before]) >= _CLIP_MAX_FT and _run_len(runs[after]) >= _CLIP_MAX_FT:
                return True
            if sum(_run_len(runs[j]) for j in chain) >= _CLIP_MAX_FT:
                return False
            # A chain that is smooth at every joint and reaches the end of
            # the street is a bend in one street, not the corner of two: the
            # lot line round a cul-de-sac bulb.
            path = [before, *chain, after]
            return not all(_on_a_curve(runs[x], runs[y]) for x, y in zip(path, path[1:]))
        # The street ends inside the chain. Off the end of a run that could
        # be a front, a chain that turns away from it and is not smooth
        # where it does is the corner arc of a lot whose second street was
        # not found: outright when it is shorter than any front, and up to
        # the clip cap when it is chords of a tight arc that runs tangent
        # into the side lot line.
        anchor, step = (before, +1) if before is not None else (after, -1)
        if _run_len(runs[anchor]) < _NARROWEST_FRONT_FT:
            return False
        # The chain hangs from the nearest run toward it that could be a
        # front by itself, not from the nearest long one: a 44 ft second
        # front between the long front and a 3 ft stub is a front, and the
        # stub is a stub off its end, not 47 ft of chain off the 70.
        j = k
        while (j2 := (j - step) % len(runs)) != anchor:
            if _run_len(runs[j2]) >= _NARROWEST_FRONT_FT:
                anchor = j2
                break
            j = j2
        chain, j = [], anchor
        while True:
            j2 = (j + step) % len(runs)
            a, b = (runs[j], runs[j2]) if step > 0 else (runs[j2], runs[j])
            if j2 == anchor or not _contiguous(a, b):
                break
            chain.append(j2)
            j = j2
        total = sum(_run_len(runs[j]) for j in chain)
        if total >= _CLIP_MAX_FT:
            return False
        turn = abs(_offset(
            _mean_bearing([i for j in chain for i in runs[j]]), _mean_bearing(runs[anchor])
        ))
        if turn <= _OPPOSITE_TOL_DEG:
            return False
        path = [anchor, *chain] if step > 0 else [*reversed(chain), anchor]
        if all(_on_a_curve(runs[x], runs[y]) for x, y in zip(path, path[1:])):
            return False
        if total < _END_CLIP_MAX_FT:
            return True
        return len(chain) >= 2 and _tight_arc(path, step)

    def _mean_bearing(idx: list[int]) -> float:
        # A step joined into the run says nothing of the street's direction.
        members = [edges[i] for i in idx if i not in steps] or [edges[i] for i in idx]
        total = sum(_length(e) for e in members)
        base = _bearing(members[0])
        return (base + sum(_length(e) * _offset(_bearing(e), base) for e in members) / total) % 180.0

    # Clips out, then curves joined, and again until nothing moves: the
    # joint where a straight street meets its corner arc turns only half a
    # chord's step and reads as an arc twice as wide as the corner really
    # is, so the clips go first; and a run that is short in every piece is
    # long once joined, and only then bounds the corner beside it.
    def _wander(idx: list[int], marked: set[int]) -> float:
        """How far the steps in ``idx`` carry its pieces off the first
        piece's line, end to end of the band they span."""
        cum = lo = hi = 0.0
        ref = None
        for i in idx:
            e = edges[i]
            dx, dy = e[2] - e[0], e[3] - e[1]
            if i in marked:
                if ref is not None:
                    cum += ref[0] * dy - ref[1] * dx
                    lo, hi = min(lo, cum), max(hi, cum)
                continue
            ln = math.hypot(dx, dy)
            if ln > _EPS:
                ref = (dx / ln, dy / ln)
        return hi - lo

    def _link(k: int, step: int) -> tuple[list[int], int] | None:
        """From ``runs[k]`` in direction ``step``: the step runs and the
        street piece past them (see the docstring), or None."""
        L = len(runs)
        chain: list[int] = []
        j = k
        while True:
            j2 = (j + step) % L
            if j2 == k:
                return None
            x, y = (runs[j], runs[j2]) if step > 0 else (runs[j2], runs[j])
            if not _contiguous(x, y):
                return None
            step_len = sum(_run_len(runs[c]) for c in chain)
            if chain and step_len <= _JOG_MAX_FT:
                ea = edges[runs[k][-1] if step > 0 else runs[k][0]]
                eb = edges[runs[j2][0] if step > 0 else runs[j2][-1]]
                # A step turns off the street line, where a chord of a
                # curve turns along it (no more than `_on_a_curve` joins).
                off = all(
                    abs(_offset(_bearing(edges[i]), _bearing(ref))) > _OPPOSITE_TOL_DEG
                    for c in chain for i in runs[c] for ref in (ea, eb)
                )
                if (
                    off
                    and _run_len(runs[k]) > step_len
                    and _run_len(runs[j2]) > step_len
                    and _turned(_directed([ea]), _directed([eb])) <= _OPPOSITE_TOL_DEG
                ):
                    return chain, j2
            if step_len + _run_len(runs[j2]) > _JOG_MAX_FT:
                return None
            chain.append(j2)
            j = j2

    def _join_step() -> bool:
        """Join one step (see the docstring); True if one was."""
        L = len(runs)
        for s0 in range(L):
            got = _link(s0, +1)
            if got is None:
                continue
            chain, b = got
            # The whole stepped line this step is part of, both ways: a
            # staircase wanders off its first piece's line step by step.
            seq, marked = [s0, *chain, b], steps | {i for c in chain for i in runs[c]}
            for end, way in ((s0, -1), (b, +1)):
                k = end
                while (more := _link(k, way)) is not None and more[1] not in seq:
                    marked |= {i for c in more[0] for i in runs[c]}
                    seq = [more[1], *more[0], *seq] if way < 0 else [*seq, *more[0], more[1]]
                    k = more[1]
            if _wander([i for r in seq for i in runs[r]], marked) > _JOG_MAX_FT:
                continue
            here = steps | {i for c in chain for i in runs[c]}
            joined = runs[s0] + [i for c in chain for i in runs[c]] + runs[b]
            pieces = [i for i in joined if i not in here]
            sweep = abs(sum(
                _offset(_bearing(edges[q]), _bearing(edges[p]))
                for p, q in zip(pieces, pieces[1:])
            ))
            if sweep > _CURVE_MAX_SWEEP_DEG:
                continue
            steps.update(here)
            gone = {(s0 + t) % L for t in range(1, len(chain) + 2)}
            runs[:] = [joined if k == s0 else runs[k] for k in range(L) if k not in gone]
            return True
        return False

    moved = True
    while moved:
        moved = False
        while jogs and len(runs) > 2 and _join_step():
            moved = True
        kept = [runs[k] for k in range(len(runs)) if not _is_clip(k)]
        if kept and len(kept) < len(runs):
            runs = kept
            moved = True
        joined_one = True
        while joined_one and len(runs) > 1:
            joined_one = False
            for k in range(len(runs)):
                a, b = runs[k], runs[(k + 1) % len(runs)]
                if a is b or not _contiguous(a, b) or not _on_a_curve(a, b):
                    continue
                if k + 1 < len(runs):
                    runs[k] = a + b
                    del runs[k + 1]
                else:
                    runs[0] = a + b
                    del runs[k]
                joined_one = moved = True
                break

    groups = [(_mean_bearing(idx), [edges[i] for i in idx]) for idx in runs]
    kept_steps = {i for idx in runs for i in idx} & steps
    return sorted(
        groups, key=lambda g: sum(_length(e) for e in g[1]), reverse=True
    ), frozenset(tuple(edges[i][:4]) for i in kept_steps)


def _turn(a, b) -> float:
    """The signed change of heading from edge ``a`` to edge ``b``, in (-180, 180].

    Full headings, not the modulo-180 bearings the rest of this module works
    in: which WAY a joint turns is the whole question here.
    """
    ha = math.degrees(math.atan2(a[3] - a[1], a[2] - a[0]))
    hb = math.degrees(math.atan2(b[3] - b[1], b[2] - b[0]))
    return (hb - ha + 180.0) % 360.0 - 180.0


def _fit_circle(pts) -> tuple[float, float, float, float] | None:
    """The least-squares circle through ``pts``: ``(cx, cy, r, rms)``.

    Kasa's fit -- linear in ``(x^2 + y^2) = 2 cx x + 2 cy y + c`` -- solved
    by elimination on its three normal equations. Collinear points have no
    circle and return None.

    Fitted about the points' own mean, not the origin. The normal equations
    carry x^3 and x^4, and at Oregon state-plane coordinates -- seven
    million feet east -- those are 1e20 and 1e27 against a right-hand side
    that differs in its last few digits: the elimination returned a negative
    radius squared, hence None, for every lot in both counties, and the
    first county-wide run of the bulb reading on 2026-09-15 flagged nothing.
    Fifty feet from a local origin the same arithmetic recovers the circle
    to 1e-12 ft, and that is what the unit tests, drawn about (0, 0), had
    been proving.
    """
    x0 = sum(x for x, _ in pts) / len(pts)
    y0 = sum(y for _, y in pts) / len(pts)
    sx = sy = sxx = syy = sxy = sz = sxz = syz = 0.0
    for x, y in pts:
        x -= x0
        y -= y0
        z = x * x + y * y
        sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y  # noqa: E702
        sz += z; sxz += x * z; syz += y * z  # noqa: E702
    n = float(len(pts))
    m = [[sxx, sxy, sx, sxz], [sxy, syy, sy, syz], [sx, sy, n, sz]]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < _EPS:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(3):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [v - f * w for v, w in zip(m[r], m[col])]
    a, b, c = (m[r][3] / m[r][r] for r in range(3))
    cx, cy = a / 2.0, b / 2.0
    r2 = c + cx * cx + cy * cy
    if r2 <= 0.0:
        return None
    r = math.sqrt(r2)
    cx += x0
    cy += y0
    rms = math.sqrt(sum((math.hypot(x - cx, y - cy) - r) ** 2 for x, y in pts) / n)
    return cx, cy, r, rms


def bulb_circles(edges) -> list[tuple[float, float, float]]:
    """The circles this lot's street-facing chords lie on where they read as
    the outer radius of a cul-de-sac bulb: ``(cx, cy, r)`` for each.

    Happy Valley MC 16.12 defines a cul-de-sac lot as one that "has a front
    lot line contiguous with the outer radius of a curve", and a cul-de-sac
    as "a street having one end open to traffic and the other end
    permanently terminated and provided with a vehicular turnaround". Its
    district tables then ask a lot "fronting on cul-de-sac" 35 ft of street
    where they ask any other lot 50 (R-5 to R-10), and 50 to 70 against 60
    to 100 (R-15 to R-40); Wilsonville 4.124 Table 2 note F and 4.127 Table
    8A note J reduce PDR-3, PDR-4 and RN to 24 ft "when the lot fronts a
    cul-de-sac". The row is looser, so a reading of it can only loosen, and
    a lot this is not sure of keeps the interior number.

    What is read here is the first half of the definition, the curve: two or
    more street-facing chords in ring order, every joint of which turns
    toward the street -- the lot lies OUTSIDE the circle, which is what
    "outer radius" means, and what tells a bulb from a corner arc, where the
    lot lies inside -- on a radius, read joint by joint as :func:`front_groups`
    reads it, between :data:`_BULB_MIN_RADIUS_FT` and
    :data:`_BULB_MAX_RADIUS_FT`, and whose vertices then sit on one circle
    to within :data:`_BULB_FIT_TOL_FT`. The longest such run inside each
    chain of street-facing edges, not the whole chain: a bulb lot whose
    frontage continues round a corner arc onto the stem has both, and the
    corner's chords end the run without disqualifying it. The other half of
    the definition, the turnaround, is s4's to read off the street file --
    a street ends inside the circle -- because a knuckle in a winding
    street is surveyed at the same radius and turns the same way, and only
    the dead end tells them apart.

    Measured on both counties on 2026-09-15, in the run that shipped:
    11,594 lots carry such an arc, 8,251 of them with a street ending
    inside it, 319 in Happy Valley and 361 in Wilsonville. (The prototype
    it was written from, fitting its circles with a least-squares solver
    rather than the elimination here, read 11,684 / 8,280 / 321 / 363: the
    same lots to within a few at the fit tolerance.) Of the 81 Happy Valley
    lots then red on frontage with a frontage between the bulb row and the
    interior row, 38 were on a bulb by the prototype's reading. The other
    43 were 22 straight fronts, 10 bends of 100 to 300 ft radius, 6 corner
    arcs, and 5 arcs of bulb radius with no street ending within 230 ft of
    their centre; every one keeps the interior number.
    """
    n = len(edges)
    is_front = [
        bool(len(e) > 4 and e[4] == "F" and _length(e) > _EPS) for e in edges
    ]
    if n < 2 or not any(is_front):
        return []
    # Which way round the ring runs: the boundary of a counter-clockwise
    # ring turns left into the lot at a convex vertex, so a joint that turns
    # RIGHT there is bending away from the lot, toward the street.
    orient = 1.0 if sum(e[0] * e[3] - e[2] * e[1] for e in edges) > 0.0 else -1.0
    # Chains of street-facing edges in ring order, wrapping past the end.
    if all(is_front):
        chains = [list(range(n))]
    else:
        start = next(i for i in range(n) if not is_front[i])
        chains, run = [], []
        for q in range(1, n + 1):
            i = (start + q) % n
            if is_front[i]:
                run.append(i)
            elif run:
                chains.append(run)
                run = []
        if run:
            chains.append(run)
    out = []
    for chain in chains:
        es = [edges[i] for i in chain]
        # Each joint: toward the street, on a bulb's radius.
        good = []
        for a, b in zip(es, es[1:]):
            t = _turn(a, b) * orient
            if t >= -_EPS:
                good.append(False)
                continue
            radius = min(_length(a), _length(b)) / (2.0 * math.sin(math.radians(-t) / 2.0))
            good.append(_BULB_MIN_RADIUS_FT <= radius <= _BULB_MAX_RADIUS_FT)
        # The longest run of consecutive good joints, then its circle.
        best, i = None, 0
        while i < len(good):
            if not good[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(good) and good[j + 1]:
                j += 1
            if best is None or j - i > best[1] - best[0]:
                best = (i, j)
            i = j + 1
        if best is None:
            continue
        arc = es[best[0]:best[1] + 2]
        pts = [(e[0], e[1]) for e in arc] + [(arc[-1][2], arc[-1][3])]
        fit = _fit_circle(pts)
        if fit is None:
            continue
        cx, cy, r, rms = fit
        if rms <= _BULB_FIT_TOL_FT and _BULB_MIN_RADIUS_FT <= r <= _BULB_MAX_RADIUS_FT:
            out.append((cx, cy, r))
    return out


def bulb_front(edges, groups=None) -> tuple[float, float, float] | None:
    """The cul-de-sac bulb circle this lot's WHOLE frontage lies on, as
    ``(cx, cy, r)``, or None: a lot with a candidate front off the circle,
    or with no bulb arc at all.

    A lot on a bulb is not a corner lot. TDC 31.060 defines one as "a lot
    abutting two intersecting streets other than an alley", and a
    turnaround is the end of one street. But its front lot line is surveyed
    as a chain of chords a dozen or more degrees apart, and s4's bearing
    clustering reads that chain as two bearings on 74 of Tualatin's 81 bulb
    lots (2026-09-15), which under :func:`center_parallel_width_ft` is the
    corner-lot refusal. So the question is asked of the shape instead: is
    every candidate front (:func:`front_groups`) on one circle that
    :func:`bulb_circles` reads as a bulb's, to the same tolerance the fit
    itself is held to? Where it is, the lot has one front lot line, the
    arc, however many runs or bearings it was read as; and whether the
    chain was joined into one run or split by the sweep cap does not enter
    into it, because the cap guards a mean line and nothing here is put on
    one.

    Where it is not, nothing is collapsed and the lot is measured, or
    refused, exactly as before. Counted on Tualatin's 81 bulb lots
    (2026-09-16): 43 measured here, 6 refused by tier C, and 32 with a
    front run off the circle, of two shapes. Nineteen have that run
    SEPARATED from the arc by side lines -- a straight street edge across
    the back or side of the lot, TDC's double frontage lot, two fronts --
    and are refused as the corner rule always refused them. Thirteen have
    it CONTIGUOUS with the arc: lots at the throat of the bulb, the arc
    running on round the corner arc onto the stem's straight front, 10 to
    125 ft of straight on 34 to 76 ft of arc. One street, but a front line
    that is partly the arc and partly not, and "parallel to the front lot
    line" on a bent line is not a direction 31.060 states: the arc's chord
    and the chord across the whole front's ends read those thirteen 75 to
    138 ft wide, 1 to 38 ft apart, none within reach of the 50 and every
    one bound on layout or pod fit first. No threshold was set to pick a
    reading for them -- it could be tested against nothing -- and they
    stay unmeasured, as they were under the interior row.

    The other half of the cul-de-sac reading -- a street ending inside the
    circle, which s4 reads off the street file -- is not needed for this.
    The dead end tells a turnaround from a knuckle in a winding street so
    the looser BULB ROW is applied only where the code's condition holds;
    which row applies is s7's question. Whether the lot has one front or
    two is settled by the arc alone: a lot outside a circle of that radius
    lies on a bend in one street, bulb or knuckle, and 17 Tualatin lots on
    such a knuckle are measured the same way and held to the interior 50.
    """
    if groups is None:
        groups = front_groups(edges)
    if not groups:
        return None
    pts = [
        (x, y)
        for _, members in groups for e in members
        for x, y in ((e[0], e[1]), (e[2], e[3]))
    ]
    for cx, cy, r in bulb_circles(edges):
        if all(abs(math.hypot(x - cx, y - cy) - r) <= _BULB_FIT_TOL_FT for x, y in pts):
            return cx, cy, r
    return None


def _centre(geom):
    """The centre of the lot: its centroid, or, where the centroid falls on
    ground the lot does not own, a point inside it."""
    centre = geom.centroid
    return centre if geom.covers(centre) else geom.representative_point()


def _bulb_chord(groups) -> float | None:
    """The bearing of a bulb lot's front lot line, for measuring "parallel
    to" it: the chord across the arc's ends, which on an arc of under a
    half turn joins the two front vertices farthest apart. It is what a
    surveyor draws for a curved front, and it is the bearing s4 already
    stores for a bulb lot whose chords cluster to one -- their
    length-weighted mean -- so a lot measured before this reading is
    measured the same after it. The tangent at the lot centre's angle was
    tried first and agrees on a wedge whose sides run out from the arc, but
    on a lot leaning to one side of its bulb it parts from the chord by
    twenty degrees and is the tangent at a point of the circle the lot's
    front does not reach; on nine Tualatin lots it moved a settled number
    by up to 19 ft. None on fewer than two vertices.
    """
    pts = [
        (x, y)
        for _, members in groups for e in members
        for x, y in ((e[0], e[1]), (e[2], e[3]))
    ]
    best = None
    for i, (ax, ay) in enumerate(pts):
        for bx, by in pts[i + 1:]:
            d = math.hypot(bx - ax, by - ay)
            if d > _EPS and (best is None or d > best[0]):
                best = (d, ax, ay, bx, by)
    if best is None:
        return None
    return _bearing(best[1:])


@dataclass(frozen=True)
class _Frame:
    """The lot seen from one candidate front: that line on y=``fy``, body above.

    ``origin`` and ``angle`` are carried so that other edges of the same parcel
    can be brought into the same frame afterwards. That is not housekeeping --
    it is what lets the depth forms ask whether a lot line classified ``R`` is
    actually *opposite this front*, which on a corner lot it is not.
    """

    rg: object
    fy: float
    fx0: float
    fx1: float
    origin: object
    angle: float
    #: How far the front lot line itself stands above ``fy`` at its highest.
    #: Zero for a straight front. A front that is a chain of chords -- a
    #: curve, or a street that wobbles a degree or two between survey pins --
    #: is put on its mean line, and its chords sit a few feet either side of
    #: it. A column of the lot "stands on the front lot line" as far up as the
    #: front lot line itself goes.
    rise: float = 0.0


def _frame(geom, members, bearing_deg) -> "_Frame | None":
    """Rotate the lot so this front lot line is horizontal and the body is above it.

    Every form but ``side_midpoints`` and ``center_parallel`` is stated as a
    distance along, or across, the axis running from the front lot line to the
    rear one. Putting that axis on y once means each of them is two lines of
    geometry instead of its own trigonometry, and means they are all wrong in
    the same way if the frame is wrong -- which a test can pin.
    """
    from shapely import affinity
    from shapely.geometry import MultiLineString

    origin = geom.centroid
    segs = MultiLineString([[(e[0], e[1]), (e[2], e[3])] for e in members])
    for turn in (0.0, 180.0):
        angle = -bearing_deg + turn
        rg = affinity.rotate(geom, angle, origin=origin)
        rf = affinity.rotate(segs, angle, origin=origin)
        total = sum(p.length for p in rf.geoms)
        if total <= _EPS:
            return None
        fy = sum(
            p.length * ((p.coords[0][1] + p.coords[-1][1]) / 2.0) for p in rf.geoms
        ) / total
        if rg.centroid.y > fy:
            xs = [c[0] for p in rf.geoms for c in p.coords]
            rise = max(c[1] for p in rf.geoms for c in p.coords) - fy
            return _Frame(rg, fy, min(xs), max(xs), origin, angle, max(rise, 0.0))
    return None


def _in_frame(edges, frame: _Frame) -> list[tuple[float, float, float, float]]:
    """The same lot lines, seen from the same front."""
    from shapely import affinity
    from shapely.geometry import MultiLineString

    if not edges:
        return []
    segs = affinity.rotate(
        MultiLineString([[(e[0], e[1]), (e[2], e[3])] for e in edges]),
        frame.angle,
        origin=frame.origin,
    )
    return [
        (p.coords[0][0], p.coords[0][1], p.coords[-1][0], p.coords[-1][1])
        for p in segs.geoms
    ]


def _row_intervals(rg, y) -> list[tuple[float, float]]:
    """Where the lot is, along the line at height ``y``."""
    import shapely
    from shapely.geometry import LineString

    minx, miny, maxx, maxy = rg.bounds
    if y < miny - _EPS or y > maxy + _EPS:
        return []
    line = LineString([(minx - 1.0, y), (maxx + 1.0, y)])
    out = []
    for p in shapely.get_parts(shapely.intersection(rg, line)):
        if p.length > _EPS:
            xs = [c[0] for c in p.coords]
            out.append((min(xs), max(xs)))
    return sorted(out)


def _row(rg, y) -> float | None:
    """The lot's width at height ``y`` -- the longest single piece.

    Longest rather than summed, and this is the same rule ``center_parallel``
    already applies for the same reason: a lot that wraps around a neighbour is
    re-entered by the line further along, and that second piece is somebody
    else's width.
    """
    parts = _row_intervals(rg, y)
    return max((b - a for a, b in parts), default=None)


def _column(rg, x, fy, rise: float = 0.0) -> float | None:
    """How deep the lot runs at ``x``, measured back from the front lot line.

    The piece taken is the one standing on the front line. A lot with a body
    detached from its frontage in this column has no depth here, and returns
    ``None`` so the sample is skipped rather than counted as zero.

    ``rise`` is how far the front lot line stands above its own mean line
    (:attr:`_Frame.rise`). A front surveyed as three chords that wobble two
    degrees between pins is put on one line, and at the middle of the lot
    that line can pass a few feet *below* the chord that is there, so the
    lot in that column starts above the line and, on a half-foot tolerance,
    stood on nothing. Troutdale's depth is one column up the middle, and 288
    of its lots lost their depth that way the day fronts were joined. The
    depth is still taken from the mean line; only the test of what stands on
    it reaches as high as the front itself does.
    """
    import shapely
    from shapely.geometry import LineString

    minx, miny, maxx, maxy = rg.bounds
    if x < minx - _EPS or x > maxx + _EPS:
        return None
    line = LineString([(x, miny - 1.0), (x, maxy + 1.0)])
    for p in shapely.get_parts(shapely.intersection(rg, line)):
        if p.length <= _EPS:
            continue
        ys = [c[1] for c in p.coords]
        lo, hi = min(ys), max(ys)
        if lo <= fy + rise + _INSIDE_TOL_FT <= hi:
            return hi - fy
    return None


def _one_row(rg, side_lines, y) -> float | None:
    """An odd-shaped lot's width at height ``y`` (``odd=True``): the line
    must cut the lot in one piece, and both its ends must stand on a side lot
    line (``side_lines``, in the frame), else ``None``."""
    import shapely
    from shapely.geometry import Point

    parts = _row_intervals(rg, y)
    if len(parts) != 1:
        return None
    x0, x1 = parts[0]
    for x in (x0, x1):
        pt = Point(x, y)
        if not any(shapely.distance(pt, ln) <= _EDGE_TOL_FT for ln in side_lines):
            return None
    return x1 - x0


def _samples(lo: float, hi: float) -> list[float]:
    if hi - lo <= _EPS:
        return [lo]
    step = (hi - lo) / (_SAMPLES - 1)
    return [lo + i * step for i in range(_SAMPLES)]


# --- width forms -------------------------------------------------------------


def _sides_facing(edges, members, frame: _Frame, odd: bool = False) -> list:
    """The side lot lines of a lot seen from one front.

    s4 classes an edge ``S`` only when it is off-parallel to EVERY street the
    lot touches, so a corner lot -- two streets at right angles, every other
    edge parallel to one of them -- has no ``S`` edges at all, and the
    midpoints form was refusing every corner lot in the city. But once a
    front is chosen the city has already said which edges are the sides:
    Happy Valley's glossary puts it flatly, "on a corner lot, the longer lot
    line that abuts a street is a side lot line", and Oregon City's and
    Portland's side lot line is any line that is neither front nor rear. So
    from a given front, a side is any edge that is not that front and not
    opposite it -- the same 30-degree test s4 uses for ``R``, taken in this
    front's frame rather than against every street at once. On a lot with one
    street the two readings are the same set of edges.

    On an odd-shaped lot (``odd``) the screen has labelled the lines (Steph
    2026-12-05, "the screen decides"): a line it labelled rear is a rear lot
    line, not a side, however it is tilted to this front.
    """
    chosen = {tuple(e[:4]) for e in members}
    out = []
    for raw, e in zip(edges, _in_frame(edges, frame)):
        if tuple(raw[:4]) in chosen or _length(raw) <= _EPS:
            continue
        if odd and len(raw) > 4 and raw[4] == "R":
            continue
        tilt = abs(math.degrees(math.atan2(e[3] - e[1], e[2] - e[0]))) % 180.0
        if min(tilt, 180.0 - tilt) <= _OPPOSITE_TOL_DEG:
            continue
        out.append(raw)
    return out


def side_midpoints_width_ft(geom, edges, front=None, odd: bool = False) -> float | None:
    """Oregon City: the distance between the midpoints of the two principal
    opposite side lot lines.

    "Principal" is read as the longest, and "opposite" as facing each other
    across the parcel rather than as parallel -- the lots this measurement is
    for are the ones whose sides converge. The pair is the longest two side
    lines whose join stays inside the lot; a lot offering no such pair is not
    measured.

    ``front`` is ``(members, frame)`` for the front lot line the lot is being
    judged from. With it, the side lot lines are read relative to that front
    (:func:`_sides_facing`), which is what lets a corner lot be measured;
    without it, they are the edges s4 classed ``S``, which on a corner lot is
    none.
    """
    import shapely
    from shapely.geometry import LineString

    if geom is None or geom.is_empty:
        return None
    if front is None:
        candidates = [e for e in edges if len(e) > 4 and e[4] == "S"]
    else:
        candidates = _sides_facing(edges, front[0], front[1], odd=odd)
    sides = sorted(candidates, key=_length, reverse=True)
    if len(sides) < 2:
        return None
    longest = _length(sides[0])
    # Only the principal sides are candidates, and among those the longest pair
    # that actually faces each other. Pairs are few -- a lot with more than a
    # handful of side lines is tier C and never reaches here.
    principal = [e for e in sides[:6] if _length(e) >= _PRINCIPAL_RATIO * longest]
    # An odd-shaped lot (``odd``): "the two principal opposite side lot
    # lines" name a pair only where there are two; of three, which two is a
    # guess.
    if odd and len([e for e in sides if _length(e) >= _PRINCIPAL_RATIO * longest]) != 2:
        return None

    def best_pair(tol_ft: float):
        inside = geom.buffer(tol_ft)
        best = None
        for i in range(len(principal)):
            for j in range(i + 1, len(principal)):
                a, b = _midpoint(principal[i]), _midpoint(principal[j])
                join = LineString([a, b])
                if join.length <= 0 or not shapely.covers(inside, join):
                    continue
                # What is measured is the part of the join on the parcel
                # itself, so a midpoint standing off the true line (the sides
                # are SIMPLIFIED, :data:`_EDGE_TOL_FT`) can only shorten it.
                on = shapely.intersection(geom, join).length
                if on <= _EPS:
                    continue
                if odd and front is not None:
                    # Oregon City's width is "generally at approximately
                    # right angles to" the depth (17.04.700): on an odd lot
                    # whose side midpoints stand far apart along it, the join
                    # runs down the lot, not across. A join more than
                    # `_OPPOSITE_TOL_DEG` off the front is no width; a nearer
                    # one counts only its run across the lot.
                    (x1, y1, x2, y2), = _in_frame([[a[0], a[1], b[0], b[1]]], front[1])
                    tilt = math.degrees(math.atan2(abs(y2 - y1), abs(x2 - x1)))
                    if tilt > _OPPOSITE_TOL_DEG:
                        continue
                    on *= math.cos(math.radians(tilt))
                weight = _length(principal[i]) + _length(principal[j])
                if best is None or weight > best[0]:
                    best = (weight, on)
        return best

    # The tight tolerance first, so a lot measured before keeps its pair; the
    # simplify tolerance only where no pair stands within half a foot (a
    # Portland 55 by 179 ft lot whose simplified side jogs a foot off its
    # true line went unmeasured; holds-lotdims, 2026-12-05).
    best = best_pair(_INSIDE_TOL_FT)
    if best is None and _EDGE_TOL_FT > _INSIDE_TOL_FT:
        best = best_pair(_EDGE_TOL_FT)
    return None if best is None else round(best[1], 2)


def center_parallel_width_ft(geom, front_bearings, odd: bool = False) -> float | None:
    """Tualatin: the distance between the side lot lines, measured parallel to
    the front lot line, at the center of the lot.

    The chord is thrown through the centre of the parcel along the street's
    bearing and clipped to it, and what is returned is the piece of it the
    centre stands on -- not the total clipped length, because on a lot that
    wraps around a neighbour the chord can re-enter further along and that
    second piece is somebody else's width.

    Two bearings are a corner lot, refused: 31.060 measures one "between
    the front lot line and a side lot line", a different pair of lines on
    a different axis. A lot on a cul-de-sac bulb also arrives with two
    bearings and is not a corner lot; :func:`orientations` reads that
    shape first (:func:`bulb_front`) and calls this with the one bearing
    of the chord across the arc's ends.
    """
    import shapely
    from shapely.geometry import LineString, Point

    if geom is None or geom.is_empty or not front_bearings:
        return None
    # A corner lot measures something else entirely under this definition.
    if len(front_bearings) > 1:
        return None
    centre = _centre(geom)
    x0, y0, x1, y1 = geom.bounds
    reach = _CHORD_REACH * max(math.hypot(x1 - x0, y1 - y0), 1.0)
    theta = math.radians(float(front_bearings[0]))
    dx, dy = math.cos(theta) * reach, math.sin(theta) * reach
    chord = LineString(
        [(centre.x - dx, centre.y - dy), (centre.x + dx, centre.y + dy)]
    )
    clipped = shapely.intersection(geom, chord)
    if clipped.is_empty:
        return None
    here = Point(centre.x, centre.y)
    on = [
        p for p in shapely.get_parts(clipped)
        if p.length > 0 and p.distance(here) <= _INSIDE_TOL_FT
    ]
    # Exactly one piece of the chord contains the centre, and that piece is the
    # width. The clipped chord's total length is not: on a lot that wraps a
    # neighbour it crosses the neighbour's ground and comes back, and the sum
    # of the two arms is a number no line on the parcel is that long.
    if len(on) != 1:
        return None
    # An odd-shaped lot: the line at the centre must cross the lot once.
    if odd and len([p for p in shapely.get_parts(clipped) if p.length > _EPS]) != 1:
        return None
    return round(on[0].length, 2)


def midway_front_rear_width_ft(rg, fy, row=None) -> float | None:
    """Troutdale, Fairview, Wood Village, Multnomah unincorporated: the width
    at right angles to the depth axis, halfway between front and rear.

    ``row`` replaces :func:`_row` (``odd=True``: :func:`_one_row`), here and
    in every form below that reads a line across the lot."""
    row = row or (lambda y: _row(rg, y))
    _, _, _, maxy = rg.bounds
    w = row((fy + maxy) / 2.0)
    return None if w is None else round(w, 2)


def building_line_width_ft(rg, fy, setback_ft, front_span_ft: float | None = None,
                           row=None) -> float | None:
    """Milwaukie: the width at the building line, which is the front setback.

    Without a setback there is no building line, so the measurement is refused
    rather than quietly taken at the kerb -- the kerb is the line this whole
    module exists because the screen was using.
    """
    if setback_ft is None:
        return None
    # A zone with no front setback builds to the front lot line, and a line
    # drawn ON the lot's own boundary cuts it in a point or nothing at all: a
    # 52 by 99 ft Hillsboro SCR-V rectangle went unmeasured that way. Read it
    # where :func:`front_line_width_ft` does, half a foot inside -- but never
    # wider than the front lot line runs (``front_span_ft``, across the
    # frame): half a foot in, a corner arc or chamfer beside the front already
    # widens the lot (a Milwaukie NMU corner read 85.2 ft on an 82 ft front),
    # and the building line here IS the front lot line.
    if float(setback_ft) <= 0.0:
        w = front_line_width_ft(rg, fy, row)
        if w is not None and front_span_ft is not None:
            w = round(min(w, float(front_span_ft)), 2)
        return w
    w = (row or (lambda y: _row(rg, y)))(fy + float(setback_ft))
    return None if w is None else round(w, 2)


def mean_width_ft(rg, fy, row=None) -> float | None:
    """Wilsonville: the mean horizontal distance between the side lot lines.

    With ``row`` (an odd-shaped lot) every line inside the lot must be read,
    half a foot in from the front and the top: one that crosses the lot
    twice or ends off a side line refuses the mean, since dropping it would
    average a different lot."""
    _, _, _, maxy = rg.bounds
    if row is not None:
        widths = []
        for y in _samples(fy + _INSIDE_TOL_FT, maxy - _INSIDE_TOL_FT):
            if not _row_intervals(rg, y):
                continue
            w = row(y)
            if w is None:
                return None
            widths.append(w)
        return round(sum(widths) / len(widths), 2) if widths else None
    widths = [w for y in _samples(fy, maxy) if (w := _row(rg, y)) is not None]
    if not widths:
        return None
    return round(sum(widths) / len(widths), 2)


def front_line_width_ft(rg, fy, row=None, rise: float = 0.0,
                        span: float | None = None) -> float | None:
    """West Linn's first row: the width at the front lot line itself.

    Read half a foot inside the lot, because the line ON the front lot line is
    the lot's own boundary and cuts it in a point or a sliver.

    A front lot line that is not straight -- a curve surveyed as chords, a
    cul-de-sac bulb, a bend -- stands above its own mean line by ``rise``
    (the frame's). Half a foot above the mean the reading line then crosses
    the front lot line itself, and the lot there is the gaps between the
    curve and the side lot lines: a West Linn bulb lot with a 50 ft curved
    front read 13 ft wide, and three more lots on curves 17 ft, against the
    35 ft row (reds-recheck, FOLLOWUPS 194). "The horizontal distance between
    side lot lines" (CDC 02.030) at a curved front lot line is taken half a
    foot behind the whole of that line instead, where the reading line runs
    from side lot line to side lot line, and never wider than the front lot
    line runs across the lot (``span``, the frame's ``fx1 - fx0``: the
    distance between the points where the side lot lines meet it). Behind a
    bulb the side lot lines have spread apart, so the cap is what answers
    there; on a lot narrowing behind its front the line itself does.
    A straight front (``rise`` no more than the half foot) reads as before.
    """
    _, _, _, maxy = rg.bounds
    read = row or (lambda y: _row(rg, y))
    if rise > _INSIDE_TOL_FT and span is not None:
        w = read(min(fy + rise + _INSIDE_TOL_FT, (fy + maxy) / 2.0))
        return None if w is None else round(min(w, float(span)), 2)
    w = read(min(fy + 0.5, (fy + maxy) / 2.0))
    return None if w is None else round(w, 2)


def setback_lines_mean_width_ft(rg, fy, front_setback_ft, rear_setback_ft, row=None) -> float | None:
    """Canby: the mean of the widths at the front and the rear setback lines."""
    if front_setback_ft is None or rear_setback_ft is None:
        return None
    _, _, _, maxy = rg.bounds
    front_y = fy + float(front_setback_ft)
    rear_y = maxy - float(rear_setback_ft)
    if rear_y <= front_y:
        return None
    row = row or (lambda y: _row(rg, y))
    a, b = row(front_y), row(rear_y)
    if a is None or b is None:
        return None
    return round((a + b) / 2.0, 2)


def setback_rectangle_width_ft(rg, fy, setback_ft) -> float | None:
    """Portland, single-dwelling zones: the widest rectangle that fits.

    33.930.100.A places a rectangle on the minimum front building setback line,
    40 ft deep or to the rear property line, whichever is less, and requires it
    to fit entirely within the lot. So the answer is not a distance across the
    parcel but the largest width that clears -- which is what a zone's minimum
    lot width is being compared against, and is never larger than the chord at
    the setback line would be.

    The band is sampled and the x-intervals intersected across the samples,
    which is the same thing as asking where the rectangle could stand.
    """
    if setback_ft is None:
        return None
    _, _, _, maxy = rg.bounds
    y0 = fy + float(setback_ft)
    if y0 > maxy - _EPS:
        return None
    y1 = min(y0 + _PORTLAND_RECT_DEPTH_FT, maxy)
    common: list[tuple[float, float]] | None = None
    for y in _samples(y0, y1):
        rows = _row_intervals(rg, y)
        if not rows:
            return None
        if common is None:
            common = rows
            continue
        merged = []
        for a, b in common:
            for c, d in rows:
                lo, hi = max(a, c), min(b, d)
                if hi - lo > _EPS:
                    merged.append((lo, hi))
        if not merged:
            return None
        common = merged
    if not common:
        return None
    return round(max(b - a for a, b in common), 2)


def _front_top(edges, members, frame: _Frame) -> float:
    """How high the chosen front lot line reaches, with any corner arc beside it.

    A corner lot's front meets the side street through a chamfer or an arc --
    street-facing lines each shorter than :data:`_CLIP_MAX_FT` -- and a line
    across the lot below the top of that arc ends on the street, not on a side
    lot line. Walked outward from the front's own ends along street-facing
    lines that short; a long street line (the side street itself) stops it.
    """
    top = frame.fy + frame.rise
    chosen = {tuple(e[:4]) for e in members}
    ends = [(e[0], e[1]) for e in members] + [(e[2], e[3]) for e in members]
    clips = [
        e for e in edges
        if len(e) > 4 and e[4] == "F" and tuple(e[:4]) not in chosen
        and _length(e) < _CLIP_MAX_FT
    ]
    seen: set[int] = set()
    grew = True
    while grew:
        grew = False
        for i, e in enumerate(clips):
            if i in seen:
                continue
            a, b = (e[0], e[1]), (e[2], e[3])
            if any(math.hypot(a[0] - x, a[1] - y) <= _INSIDE_TOL_FT
                   or math.hypot(b[0] - x, b[1] - y) <= _INSIDE_TOL_FT for x, y in ends):
                seen.add(i)
                ends += [a, b]
                grew = True
    for i in seen:
        (x1, y1, x2, y2), = _in_frame([clips[i]], frame)
        top = max(top, y1, y2)
    return top


def band_widths_ft(edges, members, frame: _Frame, odd: bool = False) -> tuple[float, float] | None:
    """The narrowest and the widest line across the lot between its side lot
    lines, each parallel to the front lot line (``band_least``, ``band_most``).

    Lines are thrown across the lot every :data:`_BAND_STEP_FT` or less, from
    the top of the front lot line and any corner arc beside it
    (:func:`_front_top`) to the top of the lot, and a line counts only where
    BOTH its ends stand on side lot lines (:func:`_sides_facing`, less any
    street-facing clip): a line that ends on the front, on the rear, or on a
    jog in the rear (a Washington County CCMU lot whose 17.6 ft rear jog sits
    50 ft short of its rear lot line) is not a distance between side lot
    lines. A line the lot breaks into pieces counts its longest piece, as
    :func:`_row` does. ``None`` where the lot has no rear lot line opposite the
    front (a triangle), or fewer than :data:`_BAND_MIN_ROWS` lines count.
    """
    import shapely
    from shapely.geometry import LineString, Point

    if not _opposite(edges, frame, members):
        return None
    sides = [
        e for e in _sides_facing(edges, members, frame, odd=odd)
        if not (len(e) > 4 and e[4] == "F" and _length(e) < _CLIP_MAX_FT)
    ]
    if len(sides) < 2:
        return None
    side_lines = [LineString([(x1, y1), (x2, y2)]) for x1, y1, x2, y2 in _in_frame(sides, frame)]
    lo = _front_top(edges, members, frame) + _INSIDE_TOL_FT
    hi = frame.rg.bounds[3] - _INSIDE_TOL_FT
    if hi <= lo:
        return None
    n = max(_SAMPLES, int(math.ceil((hi - lo) / _BAND_STEP_FT)) + 1)
    step = (hi - lo) / (n - 1)

    def on_side(x: float, y: float) -> bool:
        pt = Point(x, y)
        return any(shapely.distance(pt, ln) <= _INSIDE_TOL_FT for ln in side_lines)

    widths = []
    for i in range(n):
        y = lo + i * step
        parts = _row_intervals(frame.rg, y)
        if not parts:
            continue
        # An odd-shaped lot: a line crossing it twice has no one width, and
        # leaving it out could leave out the narrowest.
        if odd and len(parts) > 1:
            return None
        x0, x1 = max(parts, key=lambda ab: ab[1] - ab[0])
        if on_side(x0, y) and on_side(x1, y):
            widths.append(x1 - x0)
    if len(widths) < _BAND_MIN_ROWS:
        return None
    return round(min(widths), 2), round(max(widths), 2)


# --- depth forms -------------------------------------------------------------


def _opposite(edges, frame: _Frame, front=None) -> list:
    """The lot lines opposite this front, as ``(edge, in_frame)`` pairs: beyond
    the lot's midline from the front, within :data:`_OPPOSITE_TOL_DEG` of
    parallel to it, and not the front itself (:func:`midpoints_depth_ft`)."""
    chosen = {tuple(e[:4]) for e in (front or ())}
    rears = [
        e for e in edges if tuple(e[:4]) not in chosen and _length(e) > _EPS
    ]
    if not rears:
        return []
    far_side = frame.fy + max(_INSIDE_TOL_FT, (frame.rg.bounds[3] - frame.fy) / 2.0)
    out = []
    for raw, e in zip(rears, _in_frame(rears, frame)):
        run = math.hypot(e[2] - e[0], e[3] - e[1])
        if run <= _EPS:
            continue
        tilt = abs(math.degrees(math.atan2(e[3] - e[1], e[2] - e[0]))) % 180.0
        if min(tilt, 180.0 - tilt) > _OPPOSITE_TOL_DEG:
            continue
        if (e[1] + e[3]) / 2.0 <= far_side:
            continue
        out.append((raw, e))
    return out



def midpoints_depth_ft(edges, frame: _Frame, front=None, odd: bool = False) -> float | None:
    """Oregon City, Gresham, Happy Valley, Portland: mid-point of the front lot
    line to mid-point of the rear lot line.

    The rear lot line is whichever lot line is *opposite this front* -- beyond
    it, within 30 degrees of parallel to it, and not the front itself. That is
    the definition in every city that has one: Portland 33.910 "a lot line
    that is opposite a front lot line", Gresham 3.0100 and Oregon City
    17.04.1000 "opposite to and more distant from the front lot line". It is
    a property of the pair, front and rear, and not a label on the edge.

    Until 2026-09-11 it was read from s4's ``R`` class instead, which is the
    same set of edges on a lot with one street and a different one on every
    lot with two: s4 classes against every street the parcel touches, so on a
    corner lot the line opposite the side street is ``R`` and the line
    opposite the front is ``F`` if a second street or an alley runs behind
    it, or simply if the parcel is narrow enough for its rear line to sit
    within the street threshold of the side street -- and 8,505 corner lots
    had no depth at all. The one thing the label was guarding against -- the
    diagonal, measured from a front to the rear of the *other* front -- is
    what the parallel test refuses, so it is the parallel test that stays.
    ``front`` is the chosen front's members and is never its own rear.

    "Opposite" also means on the far side. A frontage that curves is a run
    of short street-facing lines each turning a few degrees from the last,
    and every one of them but the chosen run is parallel enough to pass the
    30-degree test and sits a foot or two beyond the chosen run's line.
    Averaged in with the true rear they dragged the "rear midpoint" up to the
    street on 13,904 lots the first time this ran without the ``R`` label,
    and a 239 ft lot came out 1.78 ft deep. So a candidate has to lie in the
    far half of the lot as seen from this front -- beyond the midline between
    the front lot line and the lot's furthest extent -- which is where a rear
    lot line is and where a bend in the front is not. The same test retires
    a jog in a side line near the street that the ``R`` label used to admit
    (a West Linn lot read 0.91 ft deep through one of those).

    Where no edge qualifies the measurement is refused rather than
    substituted with the far boundary, because "the opposite, usually the
    rear, lot line" names a line and a lot with none is held for a person.
    """
    opposite = [
        (math.hypot(e[2] - e[0], e[3] - e[1]), (e[0] + e[2]) / 2.0, (e[1] + e[3]) / 2.0)
        for _, e in _opposite(edges, frame, front)
    ]
    if not opposite:
        return None
    # An odd-shaped lot: "the rear lot line" is one line; a stepped back (two
    # lines opposite at different depths) names no one midpoint.
    if odd:
        ys = [my for _, _, my in opposite]
        if max(ys) - min(ys) > 2.0 * _EDGE_TOL_FT:
            return None
    total = sum(r for r, _, _ in opposite)
    rx = sum(r * mx for r, mx, _ in opposite) / total
    ry = sum(r * my for r, _, my in opposite) / total
    return round(math.hypot(rx - (frame.fx0 + frame.fx1) / 2.0, ry - frame.fy), 2)


def average_depth_ft(rg, fy, fx0, fx1, rise: float = 0.0, ends=None) -> float | None:
    """Milwaukie, West Linn, Wilsonville, Fairview, Wood Village: the average
    horizontal distance between the front lot line and the rear lot line.

    Averaged across the run of the front lot line, which is what "between the
    front lot line and the rear lot line" is a distance from. Columns where the
    lot does not stand on the front line are skipped, not counted as zero.
    """
    depths = []
    for x in _samples(fx0, fx1):
        d = _column(rg, x, fy, rise)
        if d is None:
            continue
        # An odd-shaped lot (``ends``): every column must end on a line
        # opposite the front, or the average is of something else.
        if ends is not None and not ends(x, fy + d):
            return None
        depths.append(d)
    if not depths:
        return None
    return round(sum(depths) / len(depths), 2)


def mid_width_depth_ft(rg, fy, fx0, fx1, rise: float = 0.0, ends=None) -> float | None:
    """Troutdale: the depth taken up the middle of the lot."""
    x = (fx0 + fx1) / 2.0
    d = _column(rg, x, fy, rise)
    if d is not None and ends is not None and not ends(x, fy + d):
        return None
    return None if d is None else round(d, 2)


# --- the two axes, put together ----------------------------------------------


def _odd_building_line(frame: _Frame, members, setback_ft: float, row) -> float | None:
    """The building line of an odd-shaped lot whose front is curved or
    broken: the setback can be read from any point of the front lot line
    (Tigard's curved-front width is taken "at the minimum front setback point
    perpendicular from the midpoint of the front lot line",
    ``or/washington/tigard/tdc.18.30.definitions.txt#L1293``), so the lot is
    read across every line from the setback off the front's nearest point to
    the setback off its farthest, and the narrowest is its width. Where the
    front bows deeper than the setback, no straight line is "at" the setback
    line all along it: a line off the nearest point cuts the front itself, and
    one behind the deepest point stands back of the building line elsewhere,
    where a lot widening behind reads wider than it is. That lot is not
    measured. Any line in the range that crosses the lot twice or ends off a
    side line refuses it too."""
    ys = [y for e in _in_frame(members, frame) for y in (e[1], e[3])]
    if max(ys) - min(ys) > setback_ft:
        return None
    hi = max(ys) + setback_ft
    lo = min(max(min(ys) + setback_ft, max(ys) + _INSIDE_TOL_FT), hi)
    heights = [lo] if hi - lo <= _INSIDE_TOL_FT else [lo + (hi - lo) * i / 8.0 for i in range(9)]
    widths = []
    for y in heights:
        w = row(y)
        if w is None:
            return None
        widths.append(w)
    return round(min(widths), 2)


def _odd_readers(edges, members, frame: _Frame):
    """For an odd-shaped lot seen from one front: the line-across reader
    (:func:`_one_row` on this front's side lot lines) and the test that a
    depth column ends on a line opposite the front (:func:`_opposite`)."""
    import shapely
    from shapely.geometry import LineString, Point

    sides = [LineString([(a, b), (c, d)]) for a, b, c, d in
             _in_frame(_sides_facing(edges, members, frame, odd=True), frame)]
    rears = [LineString([(e[0], e[1]), (e[2], e[3])]) for _, e in _opposite(edges, frame, members)]

    def row(y: float) -> float | None:
        return _one_row(frame.rg, sides, y)

    def ends(x: float, y: float) -> bool:
        pt = Point(x, y)
        return any(shapely.distance(pt, ln) <= _EDGE_TOL_FT for ln in rears)

    return row, ends


def orientations(
    geom,
    edges,
    front_bearings,
    tier: str,
    *,
    width_measure: str | None = None,
    depth_measure: str | None = None,
    front_setback_ft: float | None = None,
    rear_setback_ft: float | None = None,
    extra_width_measures: tuple[str, ...] = (),
    odd: bool = False,
) -> tuple[Orientation, ...]:
    """Every front this lot could be built to face, and what it measures facing it.

    Returns an empty tuple where nothing could be measured -- an unmeasured lot,
    not a failing one. ``odd`` is an odd-shaped lot the screen labelled (the
    module docstring's "Odd-shaped lots"): each form is taken only where it
    names one line on the shape.
    """
    if geom is None or geom.is_empty or tier not in MEASURABLE_TIERS:
        return ()
    for m in (width_measure, *extra_width_measures):
        if m is not None and m not in WIDTH_MEASURES:
            raise ValueError(f"unknown lot width measure: {m!r}")
    if depth_measure is not None and depth_measure not in DEPTH_MEASURES:
        raise ValueError(f"unknown lot depth measure: {depth_measure!r}")
    if width_measure is None and depth_measure is None and not extra_width_measures:
        return ()

    out: list[Orientation] = []
    groups, steps = _front_runs(edges, jogs=not odd)
    # Under Tualatin's form a lot whose whole frontage is the arc of a
    # cul-de-sac bulb has one front lot line, the arc, whatever s4's
    # clustering or the sweep cap made of it, and its width is taken
    # through the centre of the lot parallel to the chord across the arc's
    # ends (`bulb_front`, `_bulb_chord`). The other forms are framed on a
    # mean line, where a bulb arc is already one run under the sweep cap
    # or two fronts over it, and are left.
    arc_bearing = None
    if width_measure == "center_parallel" and groups:
        if bulb_front(edges, groups) is not None:
            arc_bearing = _bulb_chord(groups)
    if arc_bearing is not None:
        groups = [(arc_bearing, [e for _, members in groups for e in members])]
    # Under a front rule a corner lot is measured facing each street, so the
    # centre line is drawn parallel to THIS street (`every`, Tualatin's corner
    # lots); with no rule `pick` refuses the corner whatever this measures. A
    # lot s4 saw two streets on and this module one front keeps s4's bearings,
    # and is refused as before.
    # A front stepped in one street's line is one street's front: s4's second
    # bearing is the step's, and the centre line runs parallel to THIS front.
    one_each = arc_bearing is not None or len(groups) > 1 or bool(steps)

    def read(f, members, bearing):
        """(width, depth, extra) with the front lot line framed as ``f``."""
        d = None
        band: list = []
        row = ends = None
        if odd:
            row, ends = _odd_readers(edges, members, f)

        def across(measure, f=f, members=members, bearing=bearing, band=band, row=row) -> float | None:
            if measure == "side_midpoints":
                return side_midpoints_width_ft(geom, edges, front=(members, f), odd=odd)
            if measure == "center_parallel":
                return center_parallel_width_ft(
                    geom, [bearing] if one_each else front_bearings, odd=odd
                )
            if measure in ("band_least", "band_most"):
                if not band:
                    band.append(band_widths_ft(edges, members, f, odd=odd))
                got = band[0]
                return None if got is None else got[0 if measure == "band_least" else 1]
            if measure == "midway_front_rear":
                return midway_front_rear_width_ft(f.rg, f.fy, row)
            if measure == "building_line":
                if odd and front_setback_ft is not None and float(front_setback_ft) > 0:
                    return _odd_building_line(f, members, float(front_setback_ft), row)
                return building_line_width_ft(f.rg, f.fy, front_setback_ft, f.fx1 - f.fx0, row)
            if measure == "mean_width":
                return mean_width_ft(f.rg, f.fy, row)
            if measure == "setback_rectangle":
                return setback_rectangle_width_ft(f.rg, f.fy, front_setback_ft)
            if measure == "front_line":
                return front_line_width_ft(f.rg, f.fy, row, f.rise, f.fx1 - f.fx0)
            if measure == "setback_lines_mean":
                return setback_lines_mean_width_ft(
                    f.rg, f.fy, front_setback_ft, rear_setback_ft, row
                )
            return None

        w = across(width_measure)
        extra = tuple((m, across(m)) for m in extra_width_measures)

        if depth_measure == "midpoints":
            d = midpoints_depth_ft(edges, f, members, odd=odd)
        elif depth_measure == "average":
            d = average_depth_ft(f.rg, f.fy, f.fx0, f.fx1, f.rise, ends)
        elif depth_measure == "mid_width":
            d = mid_width_depth_ft(f.rg, f.fy, f.fx0, f.fx1, f.rise, ends)
        return w, d, extra

    for bearing, members in groups:
        f = _frame(geom, members, bearing)
        if f is None:
            continue
        w, d, extra = read(f, members, bearing)
        jog = None
        stepped = [e for e in members if tuple(e[:4]) in steps]
        if stepped:
            # Every code here measures from "the front lot line", and a
            # stepped one stands on two lines: read the lot from each
            # piece's line in turn (and from the mean line the reading
            # above took), widen the spread by the step itself -- the
            # midpoint of the line, the building line off each piece and
            # the side lines' lean all move by no more than it -- and let
            # `dimensions` keep a reading only where no placement of the
            # front could turn its verdict.
            pieces = [e for e in members if tuple(e[:4]) not in steps]
            ys = [(y0 + y1) / 2.0 for _, y0, _, y1 in _in_frame(pieces, f)]
            lo_y, hi_y = min(ys), max(ys)
            top = f.fy + f.rise
            got = [(w, d)]
            for fy in (lo_y, hi_y):
                g = dataclasses.replace(f, fy=fy, rise=max(top - fy, 0.0))
                got.append(read(g, members, bearing)[:2])
            pad = hi_y - lo_y

            def spread(vals, pad=pad):
                if any(v is None for v in vals):
                    return None
                return (round(min(vals) - pad, 2), round(max(vals) + pad, 2))

            jog = (spread([g[0] for g in got]), spread([g[1] for g in got]))
            # A second width row is judged in FLATS against a figure this
            # module is not given, so on a stepped front it is not taken.
            extra = tuple((m, None) for m, _ in extra)
        if w is None and d is None and all(v is None for _, v in extra):
            continue
        out.append(
            Orientation(
                bearing=round(bearing, 2),
                front_ft=round(sum(_length(e) for e in members), 2),
                width_ft=w,
                depth_ft=d,
                extra=extra,
                jog=jog,
            )
        )
    return tuple(out)


def pick(
    orients: tuple[Orientation, ...],
    front_rule: str | None,
    *,
    min_width_ft: float | None = None,
    min_depth_ft: float | None = None,
) -> Orientation | None:
    """The one orientation this lot is judged on.

    Where the city states no rule, ``None``, the measurement is taken only on a
    lot with a single street-facing direction -- where the question does not
    arise. A corner lot is refused rather than assigned a front by this module,
    because on a corner lot the choice of front is the difference between a
    depth of 40 ft and a depth of 100 ft and nobody here is entitled to make it.

    Under ``narrowest`` the city has already chosen and the standards have no
    say: the front is the shortest street-facing run, and whatever it measures
    is the answer.

    Under ``applicant_choice`` the applicant chooses, so the lot conforms if
    **one** front satisfies **both** standards -- and that is why the standards
    are arguments here rather than something applied afterwards to a pair of
    scalars. Taking the widest orientation and the deepest orientation
    separately would pass a lot that is wide facing north and deep facing east
    and conforming facing neither. Where no orientation satisfies both, the one
    that comes closest is returned, so the reported numbers are a pair the lot
    actually has rather than two numbers from two different buildings.
    """
    if not orients:
        return None
    if front_rule is None or front_rule == "every":
        # `every`: a corner lot is judged on every front at once, which no one
        # orientation can carry; :func:`bounds` does.
        if front_rule is not None and front_rule not in FRONT_RULES:
            raise ValueError(f"unknown front lot line rule: {front_rule!r}")
        return orients[0] if len(orients) == 1 else None
    if front_rule not in FRONT_RULES:
        raise ValueError(f"unknown front lot line rule: {front_rule!r}")
    if front_rule == "narrowest":
        return min(orients, key=lambda o: (o.front_ft, o.bearing))

    def _slack(o: Orientation) -> float:
        ratios = []
        if min_width_ft:
            ratios.append(
                -1.0 if o.width_ft is None else o.width_ft / float(min_width_ft)
            )
        if min_depth_ft:
            ratios.append(
                -1.0 if o.depth_ft is None else o.depth_ft / float(min_depth_ft)
            )
        # No standard to rank against: fall back to the most generous pair, so
        # a reported number is still one building's.
        if not ratios:
            return (o.width_ft or 0.0) + (o.depth_ft or 0.0)
        return min(ratios)

    return max(orients, key=lambda o: (_slack(o), o.width_ft or 0.0))


def bounds(orients: tuple[Orientation, ...]) -> dict[str, list[float]]:
    """The least and the most of each dimension across every front (``every``).

    ``{"width": [least, most], "depth": [least, most]}``, each present only
    where EVERY front measured it -- a front this module could not measure
    could be the one the code means, and a bound that skips it is no bound.
    Empty for a lot with fewer than two fronts, where :func:`pick` already
    answers. The pairing of width and depth is given up on purpose: a lot
    whose least width and least depth both clear conforms facing every street,
    and one whose most width misses fails facing every street, which are the
    only two answers a corner lot with no named front can be given.
    """
    out: dict[str, list[float]] = {}
    if len(orients) < 2:
        return out
    for axis, key in ((0, "width"), (1, "depth")):
        # A stepped front (``Orientation.jog``) counts as its whole range.
        got = [
            (o.jog[axis] if o.jog is not None
             else None if v is None else (v, v))
            for o, v in zip(orients, [o.width_ft if axis == 0 else o.depth_ft for o in orients])
        ]
        if all(g is not None for g in got):
            out[key] = [min(g[0] for g in got), max(g[1] for g in got)]
    return out


def dimension_bounds(
    geom,
    edges,
    front_bearings,
    tier: str,
    *,
    width_measure: str | None = None,
    depth_measure: str | None = None,
    front_rule: str | None = None,
    front_setback_ft: float | None = None,
    rear_setback_ft: float | None = None,
    extra_width_measures: tuple[str, ...] = (),
    min_width_ft: float | None = None,
    min_depth_ft: float | None = None,
    odd: bool = False,
) -> dict[str, list[float]]:
    """:func:`bounds` for one lot, on the terms :func:`dimensions` takes; empty
    unless the city's front rule is ``every``. The standards are accepted and
    unused, so s4 can hand both functions the same terms."""
    if front_rule != "every":
        return {}
    groups = front_groups(edges, jogs=not odd)
    # A bulb lot has one front, the arc (:func:`orientations`): pick answers.
    if width_measure == "center_parallel" and groups and bulb_front(edges, groups) is not None:
        return {}
    orients = orientations(
        geom, edges, front_bearings, tier,
        width_measure=width_measure,
        depth_measure=depth_measure,
        front_setback_ft=front_setback_ft,
        rear_setback_ft=rear_setback_ft,
        extra_width_measures=tuple(extra_width_measures),
        odd=odd,
    )
    # A front this module could not frame or measure at all drops out of
    # `orientations`; it may be the front the code means, so no bound.
    if len(orients) != len(groups):
        return {}
    return bounds(orients)


def _directed(m) -> float:
    """A street run's direction of travel round the ring, 0-360 degrees,
    length-weighted (``_bearing`` is modulo 180 and cannot tell a run from
    the one opposite it)."""
    x = sum(_length(e) * math.cos(math.atan2(e[3] - e[1], e[2] - e[0])) for e in m)
    y = sum(_length(e) * math.sin(math.atan2(e[3] - e[1], e[2] - e[0])) for e in m)
    return math.degrees(math.atan2(y, x)) % 360.0


def _turned(a: float, b: float) -> float:
    """How far two directions of travel differ, 0 (same way) to 180."""
    return abs((a - b + 180.0) % 360.0 - 180.0)


def not_a_front(geom, edges, groups, bearing, members) -> str | None:
    """Why the street run ``members`` (one of ``groups``, at ``bearing``) of
    a regular lot may be no front lot line, or ``None`` where it may be one.

    The "narrowest" and "applicant's choice" rules choose among the lot's
    street runs, and the line across the lot is then drawn parallel to the
    run chosen. A run that is no front lot line, chosen, runs that line down
    the lot: on odd-shaped lots a Tigard 3 ft jog read as the front gave a
    width of 651 ft and a Gresham 21 ft corner chord one of 837 ft
    (rulings-1205-shapes), and the same runs reach regular lots.
    :func:`front_groups` already drops the clipped corner between two long
    streets; of what it keeps, a run on a lot with another street run is
    refused here as

    * ``"short"``: under :data:`_NARROWEST_FRONT_FT`, this module's floor for
      a front by itself, less s4's simplify tolerance (:data:`_EDGE_TOL_FT`)
      so a surveyed 24.95 ft plat front is not refused for its rounding --
      save the whole end of a strip between two parallel streets, which
      ``front_groups`` keeps as a front for the same reason;
    * ``"not the whole side"``: up to :data:`_CLIP_MAX_FT`, where the lot
      :data:`_EDGE_TOL_FT` behind the run is more than half as wide again as
      the run itself. A front lot line is the lot's whole side on its
      street; a jog, the end of a side line or one piece of a broken street
      line has lot on either side of it, and a lot widening behind a real
      narrow front widens by inches, not by half, in a foot and a half;
    * ``"jog"``: up to :data:`_CLIP_MAX_FT`, its two neighbouring street runs
      round the ring carry on the same way (within :data:`_OPPOSITE_TOL_DEG`):
      a step in one street line, not a second street;
    * ``"chord"``: up to :data:`_CLIP_MAX_FT`, between two street runs that
      turn a corner (60 to 120 degrees) and diagonal (30 to 60) to both: the
      corner arc or chamfer ``front_groups`` keeps where one of the streets
      is shorter than a clip.

    The 25 to 45 ft end of a narrow corner lot and the back street of a
    through lot are none of these and stay fronts. Coordinator call
    2026-12-06-regular-lot-width-faults.
    """
    if len(groups) < 2:
        return None
    long = sum(_length(e) for e in members)
    if long > _CLIP_MAX_FT:
        return None
    n = len(edges)
    at = {tuple(e[:4]): i for i, e in enumerate(edges)}
    runs = [{at[tuple(e[:4])] for e in m if tuple(e[:4]) in at} for _, m in groups]
    mine = {at[tuple(e[:4])] for e in members if tuple(e[:4]) in at}
    before = after = None
    if mine:
        start = next((i for i in mine if (i - 1) % n not in mine), min(mine))
        end = next((i for i in mine if (i + 1) % n not in mine), max(mine))

        def beside(i):
            for (_, m), idx in zip(groups, runs):
                if idx != mine and i in idx:
                    return m
            return None

        before, after = beside((start - 1) % n), beside((end + 1) % n)
    turn = None if before is None or after is None else _turned(_directed(before), _directed(after))
    f = _frame(geom, members, bearing)
    behind = None if f is None else _row(f.rg, f.fy + f.rise + _EDGE_TOL_FT)
    whole = behind is None or behind <= 1.5 * long
    if long < _NARROWEST_FRONT_FT - _EDGE_TOL_FT:
        # The end of a strip between two parallel streets is its front
        # (`front_groups` keeps it for the same reason): a 20 by 766 ft
        # Oregon City lot.
        if whole and turn is not None and turn >= 180.0 - _OPPOSITE_TOL_DEG:
            return None
        return "short"
    if not whole:
        return "not the whole side"
    if turn is None:
        return None
    if turn <= _OPPOSITE_TOL_DEG:
        return "jog"
    if 60.0 <= turn <= 120.0 and all(
        30.0 <= _turned(_directed(members), _directed(m)) <= 60.0 for m in (before, after)
    ):
        return "chord"
    return None


def _steady(o: Orientation, min_width_ft: float | None, min_depth_ft: float | None) -> Orientation:
    """A stepped front's width and depth, kept only where the step cannot
    change the verdict: its standard lies outside ``Orientation.jog``'s range
    (every placement clears it, or every placement misses it). With no
    standard to judge, there is no verdict to protect, and nothing to show
    a person that the step did not move -- not taken."""
    if o.jog is None:
        return o

    def keep(v, rng, need):
        if v is None or rng is None or not need:
            return None
        lo, hi = rng
        return v if lo >= float(need) or hi < float(need) else None

    return dataclasses.replace(
        o,
        width_ft=keep(o.width_ft, o.jog[0], min_width_ft),
        depth_ft=keep(o.depth_ft, o.jog[1], min_depth_ft),
    )


def dimensions(
    geom,
    edges,
    front_bearings,
    tier: str,
    *,
    width_measure: str | None = None,
    depth_measure: str | None = None,
    front_rule: str | None = None,
    front_setback_ft: float | None = None,
    rear_setback_ft: float | None = None,
    extra_width_measures: tuple[str, ...] = (),
    min_width_ft: float | None = None,
    min_depth_ft: float | None = None,
    odd: bool = False,
) -> Orientation | None:
    """This lot's width and depth, as the city that asks for them defines them.

    ``None`` is "not measured", which is a lot held for review, and is the
    answer wherever the shape declines, the city states no definition, or the
    tier is one this screen does not trust to carry the phrase "side lot line".

    On an odd-shaped lot (``odd``) a front this module could not measure at
    all drops out of :func:`orientations`, and `pick` must not choose among
    the rest as if it were not there: under ``narrowest`` the dropped front
    may be the shortest, the one the code names; with no rule a lot with two
    fronts is a corner lot whichever of them was measured. Either way the lot
    is not measured. Under ``applicant_choice`` a dropped front only takes a
    choice away, so the rest still answer. And under ``narrowest`` a lot with
    more than one front whose shortest run is no longer than a corner clip
    (`_CLIP_MAX_FT`) is not measured either: that run may be a clip or a jog
    in the line, not the front lot line, and the line across the lot drawn
    parallel to it runs down the lot (a Tigard lot's 3 ft jog read as its
    front gave a width of 651 ft). Under ``applicant_choice`` such a run is
    no choice the applicant has (a Gresham lot "chose" a 21 ft corner chord
    and was 837 ft wide), so it is set aside; a lot with no other front is
    not measured.

    A regular lot (``odd`` False) takes the same three guards
    (regular-width-faults, coordinator call
    2026-12-06-regular-lot-width-faults): a dropped front under
    ``narrowest`` or with no rule leaves it unmeasured as above, and the
    short-run guard is :func:`not_a_front` rather than the 45 ft cap, which
    on a regular lot would refuse every narrow corner lot's real 25 to 45 ft
    front. Under ``narrowest`` a shortest run that is no front leaves the
    lot unmeasured -- never re-picked from the longer runs, since the run
    refused may yet be the front the code names and the longer one reads
    wider; under ``applicant_choice`` such a run is set aside, which only
    ever takes a choice away.

    A regular lot whose street line steps (two pieces of one street joined
    by a step of at most `_JOG_MAX_FT`, see :func:`_front_runs`; coordinator
    call 2026-12-06-jogged-front-one-line) is read with that line as ONE
    front, so the pieces are no longer separate (and refused) runs. Where the
    front sits along the step is not stated, so its readings carry the range
    from the front on either piece's line, widened by the step
    (`Orientation.jog`), and `_steady` keeps a reading only when that whole
    range falls on one side of the city's minimum; otherwise the figure is
    not measured.
    """
    orients = orientations(
        geom, edges, front_bearings, tier,
        width_measure=width_measure,
        depth_measure=depth_measure,
        front_setback_ft=front_setback_ft,
        rear_setback_ft=rear_setback_ft,
        extra_width_measures=tuple(extra_width_measures),
        odd=odd,
    )
    # A stepped front's readings stand only where the step cannot turn them
    # (`Orientation.jog`).
    orients = tuple(_steady(o, min_width_ft, min_depth_ft) for o in orients)
    groups = (
        front_groups(edges, jogs=not odd)
        if orients and front_rule in (None, "narrowest", "applicant_choice") else []
    )
    bulb = bool(width_measure == "center_parallel" and groups and bulb_front(edges, groups) is not None)
    if orients and front_rule in (None, "narrowest") and not bulb:
        if front_rule == "narrowest" and len(groups) > 1:
            b0, m0 = min(groups, key=lambda g: (sum(_length(e) for e in g[1]), g[0]))
            if odd:
                if sum(_length(e) for e in m0) <= _CLIP_MAX_FT:
                    return None
            elif not_a_front(geom, edges, groups, b0, m0):
                return None
        if len(orients) < len(groups):
            if front_rule is None:
                return None
            # A dropped front no longer than the one picked (a tie goes by
            # bearing, so an equal one may be the one the code names).
            got = pick(orients, front_rule)
            seen = [(o.bearing, o.front_ft) for o in orients]
            for b, m in groups:
                key = (round(b, 2), round(sum(_length(e) for e in m), 2))
                if key in seen:
                    seen.remove(key)
                elif key[1] <= got.front_ft + 0.01:
                    return None
    if orients and front_rule == "applicant_choice" and len(groups) > 1:
        if odd:
            orients = tuple(o for o in orients if o.front_ft > _CLIP_MAX_FT)
        else:
            refused = [
                (round(b, 2), round(sum(_length(e) for e in m), 2))
                for b, m in groups if not_a_front(geom, edges, groups, b, m)
            ]
            orients = tuple(o for o in orients if (o.bearing, o.front_ft) not in refused)
        if not orients:
            return None
    return pick(orients, front_rule, min_width_ft=min_width_ft, min_depth_ft=min_depth_ft)


def width_ft(measure: str | None, geom, edges, front_bearings, tier: str):
    """The lot's width under one city's definition, or ``None`` if unmeasured.

    A convenience for tests and one-off probes, no longer on the pipeline's
    path: s4 takes width and depth in one :func:`dimensions` call per lot,
    with the zone's setback and standards to hand, because the two have to be
    satisfied by one front and this signature cannot say which. The forms that
    need a setback -- Milwaukie's and Gresham's building line, Portland's
    rectangle -- are refused here for that reason, and a corner lot under
    ``side_midpoints`` is refused too, because with no front rule there is no
    front to read the sides from.
    """
    if not measure or tier not in MEASURABLE_TIERS:
        return None
    if measure not in WIDTH_MEASURES:
        raise ValueError(f"unknown lot width measure: {measure!r}")
    if measure == "side_midpoints":
        return side_midpoints_width_ft(geom, edges)
    if measure == "center_parallel":
        return center_parallel_width_ft(geom, front_bearings)
    o = dimensions(
        geom, edges, front_bearings, tier,
        width_measure=measure, front_rule="narrowest",
    )
    return None if o is None else o.width_ft
