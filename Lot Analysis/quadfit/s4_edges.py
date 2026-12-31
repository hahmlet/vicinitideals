"""s4 — classify each eligible lot's edges as front / rear / side and assign a
geometry-confidence tier.

Method: simplify the lot's exterior ring (merges collinear vertices), then for
each remaining edge measure distance from its midpoint to the nearest street
centerline. Edges within street_threshold_ft are frontage. Rear = non-front
edges roughly parallel (±30° mod 180) to a front bearing; sides = the rest.

Edge classes:
  F  street frontage -- within the threshold of a street centerline, and
     only along the stretch the street really abuts: with the taxlot
     fabric given, a street line is cut where a neighbour's private lot
     stands across it instead, and that stretch is a side line
     (`_street_touch`, FOLLOWUPS 172), another owner's strip a foot wide
     included (`_strip_mid`, FOLLOWUPS 331). Also F: the stretch of a line a
     public street ENDS on (FOLLOWUPS 247, lane dead-end-frontage). A dead
     end that meets a long line off its middle, or stops a few feet short
     of it, is past the midpoint test, and the open-way rays run beside a
     street that ends on the line instead of crossing it. So each public
     dead end within the threshold (`public_dead_ends`: no drive, private
     road, unimproved or unknown-type line) is taken to the lot line
     nearest it, unless that line runs beside the street's last 20 ft
     (`PARALLEL_TOL_DEG`); the straight path to its foot must cross no
     neighbour, no river or rail; and the line is F only along the street
     land that reaches it there (`_street_end_span`: the fabric gap or
     right-of-way polygon around the foot, at least `STREET_ACROSS_MIN_FT`
     wide and no more than `STREET_END_HALF_ROW_FT` either side of the
     foot), the rest of it a side line. A line only a private drive made
     F takes the public street the same way, and a line on a road too
     wide for the midpoint test takes it by the open-way rays; both come
     back marked ``public_way`` and `street_kinds` writes them to
     ``street_kind_json`` as ``street``, not a drive. The cul-de-sac reading below is unchanged.
  A  alley -- within the threshold of an alley and of no street, AND with
     the alley actually across it (`_alley_width`: the gap between this
     lot and the first private lot beyond, with the alley's centreline
     inside that gap; the right-of-way polygon, where the taxlot file
     draws one, is looked through, and where the land beyond is public
     as far as the ray reaches -- I-5, the St. Johns rail cut -- the
     centreline's offset stands in, doubled). An edge that abuts a
     neighbour's lot
     with the centreline running behind THAT lot is not on the alley
     however near the centreline runs -- 937 such edges, 82 of them under
     a green, before 2026-09-13. Not frontage, not a candidate front lot
     line, set back as a rear lot line by s5, and not a street the site
     plan faces. Only produced in cities whose code says an alley is not a
     street (`JurisdictionRules.alley_is_street` is False); where it says
     the opposite the alley is read as any other street and classes F. A
     lot whose only street-facing line is an alley keeps it as F in every
     city -- see the same field for why. The width of the gap is written
     to `alley_width_ft` (the narrowest, where a lot has more than one
     alley edge), and the site plan asks the city's back-out room of it.
     How much of each A edge the alley really runs along -- three rays of
     five class it, so a stub along 40 % of the line is enough -- is
     written to `alley_cover_json` (`_alley_cover`, one ray every 5 ft).
  R  rear -- not a street, roughly parallel to a front bearing
  S  side -- the rest

Three more columns ride with the classes. `alley_width_ft` is described
above. `neighbour_zones_json` says what zone lies across each lot line that
is not a street lot line (`neighbour_zones`): five points along the edge,
two feet out of the lot -- past the simplification tolerance, inside
whatever is across -- looked up in the whole taxlot fabric with s2's
jurisdiction and zone on every polygon, this lot and anything stacked on
it excluded, the right-of-way polygons not counted as neighbours. An alley
edge is sampled across the alley (its measured width plus the two feet),
so the lot on the far side of the alley is what an alley line abuts. Per
edge: every (jurisdiction, zone) seen across it, how many of the five
points stood on a split-zone neighbour (its majority zone says nothing
about the shared line), and how many found no zoned private land at all
(a park, water, rail, the edge of the map, a lot in a city the rules do
not cover). Street edges are null: what is across them is the street. The
FLATS screen reads this into `abuts_residential_zone`,
`abuts_lower_density_zone` and `abuts_nonresidential_zone` against each
city's own list of which zones are which (`flats/geom/neighbour.py`); s5
and s7 do not read it. `park_across_json` is the same five points per
non-street line looked up in Metro's ORCA layer (`park_across`, raw key
`rlis_orca`): per edge, every ORCA unit type a point stood in and how many
of the five stood in none. It is null on every lot when the raw file is
absent -- a layer nobody loaded is not a lot with no park beside it -- and
FLATS reads it into `abuts_park` against a layer's own list of which unit
types its code calls a park (`flats/geom/park.py`). `street_across_json` is
the other half of the fabric reading: per STREET edge, the zone of the first
private lot a ray square to the edge enters beyond the right-of-way
(`street_across`), null on every other edge; FLATS reads it per line against
Portland's list for 33.130.215.B.1.b (`flats/geom/neighbour.py`). `fronts_cul_de_sac` says whether the front lot line lies on the outer
radius of a cul-de-sac bulb -- its chords on a circle of a turnaround's
radius, turning toward the street, with a street centreline ending inside
that circle (`lotdims.bulb_circles`, `dead_ends`, `fronts_cul_de_sac`).
Happy Valley's district tables and Wilsonville's PDR-3, PDR-4 and RN ask such
a lot less street frontage than an interior lot, and s7 applies that row only
where this column is True; a lot not proven on a bulb is held to the interior
number.

Tiers:
  A  clean, near-convex, one street frontage direction
  B  corner (2+ distinct frontage directions) — both bearings kept for fit
  C  irregular / flag / concave — s5 uses the conservative uniform envelope.
     `tier_why` says which: a concave outline, a flag lot's pole, or more
     boundary segments than `MAX_EDGES_REGULAR` that do not read as that
     many lot lines (`read_as_lines`: a curve digitised as many chords, or a
     small jog, is one line; the lot keeps A or B only where its lines and
     its segments are classed alike). Empty on every other tier.
  D  landlocked (no street within threshold) — excluded from headline stats

RLIS taxlots hold MOST of the right-of-way as polygons of their own
(Multnomah's `-STR` lots, one per quarter-section; Clackamas's `ROADS`; s3
drops them) and draw the rest as nothing -- a gap in the fabric, which is
how some 180 of Portland's alleys come (the first alley run demoted every
one of them). Either way a private lot line genuinely abuts the ROW's edge and
centerline distance is a reliable frontage proxy. That was an assertion until 2026-09-01;
`audit_landlocked.py` measured it. Of 7,499 tier-D lots, **6,947
(92.6%) have another taxlot standing between them and the nearest street** --
reached over a neighbour's land, which is not frontage any code in the corpus
would accept. The other 552 have an open right-of-way in the gap and are the
error this test makes: mostly lots on very wide arterials, 252 of them within
60 ft. Raising the threshold to collect them would buy 552 at the cost of
calling a street 93 ft away, across somebody's front garden, frontage for the
other 6,947. If it is ever worth closing, the audit's test is the way -- front
the lot when nothing private is in the gap, whatever its width.

It was worth closing (FOLLOWUPS 201 item 5, 2026-11-18): the same miss on a
lot that HAS a street makes a corner lot a one-street lot, and every check of
the missed street never runs. 1S117CA01500 (15970 SW Farmington Rd, Washington
County R-9) fronts SW 160th Ave (127 ft) and Farmington Rd (263 ft); the
Farmington line's midpoint is 59.8 ft from the centreline, so it read as a
side line and the busy-road driveway spacing check never ran -- a false GREEN.
170 GREEN lots of run 128 had such a line. So an edge the 50 ft test misses
is a street edge when the right-of-way is open across it (`_open_way`): of
five rays cast square out of it, three cross a public street centreline
(not an alley, a private road or a drive) within `WIDE_ROAD_RAY_FT` before
they enter any private taxlot or a river, rail or water polygon. The
threshold is unchanged, so a street across a neighbour's front garden is
still not frontage. The test runs only on a lot the midpoint test already
put on a street or alley: it adds a missed second street, which moves a lot
toward YELLOW or RED. A tier-D lot on an open right-of-way stays D (and
RED); recovering those moves lots toward GREEN and is its own change.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL_DIR))

from common import DATA_DIR, NOT_A_TAXLOT_RE, load_geojson_features, load_rules, read_stage, write_stage
from lotdims import _front_runs, bulb_circles, dimension_bounds, dimensions

PARALLEL_TOL_DEG = 30.0
BEARING_CLUSTER_TOL_DEG = 20.0
CONVEXITY_IRREGULAR = 0.80
MAX_EDGES_REGULAR = 10
POLE_TEST_BUFFER_FT = -7.5  # flag-lot pole thinner than 15 ft collapses

# The outline read as a person reads it (`read_as_lines`, holds-outlines
# 2026-12-05). `MAX_EDGES_REGULAR` counts boundary SEGMENTS, and a curve the
# county digitised as twenty chords, or a fence-line jog of two feet, is
# twenty segments, or three, where a person sees one lot line. A lot tier C
# only for that count -- near-convex, no pole -- is read again as lot lines,
# and keeps tier A or B only where that reading and the segment-by-segment
# one say the same thing about every line (see `read_as_lines`).
#: Douglas-Peucker tolerance for the lines a person sees: a jog or a wobble
#: this small is part of the line it sits on (twice the 1.5 ft simplify).
READ_TOL_FT = 3.0
#: Two lines meeting at less than this turn are one line with a bend.
READ_STRAIGHT_DEG = 12.0
#: A run shorter than this between two turns the same way, each under
#: `ROUND_CORNER_MAX_TURN_DEG`, is a rounded or cut-off corner, not a line.
ROUND_CORNER_FT = 30.0
ROUND_CORNER_MAX_TURN_DEG = 75.0
#: A line within this of the `PARALLEL_TOL_DEG` cut-off is too close to
#: call rear or side, and the lot stays tier C.
READ_MARGIN_DEG = 5.0
#: The street directions the lines give must match the segments' to this.
FRONT_AGREE_DEG = 10.0

# The screen labels an odd-shaped lot's rear and side lines itself (Steph
# 2026-12-05, rulings.yaml 2026-12-05-odd-shapes-screen-decides: "Screen
# decides"; lane rulings-1205-shapes). Each place's own definition of the
# rear and side lot lines, and which reading it takes, is in
# flats/config/lot_lines.yaml (`screen_labels`).
LOT_LINES_PATH = TOOL_DIR.parents[1] / "flats" / "config" / "lot_lines.yaml"
#: A line whose chord is within this of a street direction faces the street
#: and is labelled a rear line: the `PARALLEL_TOL_DEG` cut-off plus the
#: `READ_MARGIN_DEG` band that used to leave a line "too close to call".
#: The rear is the larger yard everywhere `screen_labels` labels (a zone
#: whose side setback exceeds its rear is held instead).
LABEL_REAR_DEG = PARALLEL_TOL_DEG + READ_MARGIN_DEG
#: The codes' imaginary rear lot line of an irregular or triangular lot: "a
#: line 10 feet in length within the lot parallel to and at a maximum
#: distance from the front lot line" (e.g. Gladstone 17.06.295, Milwaukie
#: 19.201, Beaverton 90; flats/config/lot_lines.yaml ``imaginary``).
IMAGINARY_REAR_FT = 10.0
#: The readings `screen_labels` knows (flats/config/lot_lines.yaml).
LABEL_MODES = frozenset({"imaginary", "nearly_opposite", "opposite", "fallback", "held"})

# The alley's width, measured across the gap in the taxlot fabric (see
# `_alley_width`).
ALLEY_RAY_FT = 80.0        # how far past the edge the far side is looked for
ALLEY_WIDTH_MIN_FT = 8.0   # narrower than this is a sliver, or no gap at all
ALLEY_WIDTH_MAX_FT = 40.0  # wider than this is a ray down the alley, not across
ALLEY_CL_TOL_FT = 3.0      # the centreline may sit this far past the far side
ALLEY_CL_ALONG_FT = 50.0   # ... and this far along the alley from the ray
ALLEY_SAMPLES = (0.1, 0.3, 0.5, 0.7, 0.9)   # where along the edge a ray is cast
ALLEY_SAMPLES_MIN_HIT = 3  # at least this many of the five must find the alley
# How much of an alley edge the alley really runs along (`_alley_cover`):
# the same ray, cast every `ALLEY_COVER_STEP_FT` from `ALLEY_COVER_INSET_FT`
# in from each end. Five rays decide whether a line is on the alley; three of
# them are enough, so a stub along 40 % of a line classes the whole line A.
ALLEY_COVER_STEP_FT = 5.0
ALLEY_COVER_INSET_FT = 2.5
#: How far past a non-street edge the neighbour is sampled, in feet: beyond
#: `simplify_tolerance_ft` (1.5), so the point is out of this lot's true
#: polygon whichever way the simplification cut, and inside a neighbour
#: that is at least that deep. The inside point, the same distance in,
#: names this lot and anything stacked on it so neither is its own
#: neighbour. Sampled at `ALLEY_SAMPLES` along the edge.
NEIGHBOUR_OFFSET_FT = 2.0
#: A lot line on a road too wide for the 50 ft midpoint test (`_open_way`):
#: how far square out of the line its rays look for the centreline. The
#: widest right-of-way a lot line was found on in run 128 is I-84's, its
#: centreline 137-149 ft beyond the rear lines of the R7 lots along NE
#: Fargo and Klickitat; Farmington Rd's is 60 ft out.
WIDE_ROAD_RAY_FT = 150.0
#: A private taxlot the ray runs into for less than this is a corner clip or
#: a sliver of fabric overlap, not land standing between the line and the
#: road (`audit_landlocked.CROSSING_MIN_FT`).
WIDE_ROAD_CROSS_MIN_FT = 5.0
#: Taxlot-file polygons that are not private land and not road either: a
#: river, a rail line, water. A ray that crosses one before the centreline
#: reaches a street on the far side of it, not one the lot abuts.
WIDE_ROAD_BARRIER_RE = r"(?:-RIV|-RR|WATER)$"
#: How far out of a STREET edge the lot across the street is looked for
#: (`street_across`). A ray from each of the five `ALLEY_SAMPLES` points,
#: square to the edge, runs over the right-of-way (public polygons and gaps
#: in the fabric are looked through) to the first private lot it enters.
#: Portland's widest ordinary arterial right-of-way is under a hundred feet;
#: past this reach the ray is crossing a freeway or running down a street
#: that tees into this one, and it finds nobody across. The reach is the
#: corridor reader's (`flats.geom.corridor.CORRIDOR_REACH_FT`).
STREET_ACROSS_RAY_FT = 150.0
#: A first private lot nearer than this to a street edge is not across any
#: street -- no right-of-way that narrow carries traffic (an alley is 8 to
#: 40 ft and is classed apart) -- so the ray names the neighbour beside a
#: line s4 may have misread, and the point counts as unresolved (``near``).
STREET_ACROSS_MIN_FT = 15.0
#: The taxlot file's own error: a strip platted 15 ft wide measures 14.99 as
#: often as 15.01 (1N2E33CA -06501, FOLLOWUPS 572), so public ground is asked
#: for `STREET_ACROSS_MIN_FT` less this.
TAXLOT_OFF_FT = 0.5
#: Two private polygons entered within this of each other along one ray are
#: the same place (a lot and a condominium stacked on it, a sliver of fabric
#: overlap): all of them are what the ray found.
STREET_ACROSS_TIE_FT = 1.0
#: Public ground beside a lot line no street was read on (`_open_ground`,
#: FOLLOWUPS 520): a run shorter than `STREET_ACROSS_MIN_FT`, or open less
#: deep than that before private land, is no street's land, unless the county
#: draws it as street (`STREET_PARCEL_MIN_FT`). A public street's centreline is
#: looked for this far off the run ...
OPEN_GROUND_REACH_FT = 80.0
#: ... and no farther round from square out of the line than this (its cosine,
#: 60 degrees): past it the street found is the one at the line's own corner.
OPEN_GROUND_ROUND_COS = 0.5
#: A centreline this near square out (37 degrees) is the street whose land it
#: is; one farther round, or none, leaves the ground public with no built
#: street seen on it.
OPEN_GROUND_SQUARE_COS = 0.8
#: A public centreline drawn this far into the ground open beside the run is a
#: built street that ends there, though none runs square out of the line
#: (`_enters`, FOLLOWUPS 534: 1S4E19BB -06700, SE 33rd).
GROUND_ENTERED_MIN_FT = 5.0
#: Ground the county draws as street land (a right-of-way polygon, not a gap
#: between two lots) is public however narrow: alleys and walkways of 6 to 15 ft
#: run the whole of 61 GREEN lots' side or rear lines (FOLLOWUPS 572). This deep
#: is enough of it, a 6 ft walkway less `TAXLOT_OFF_FT`.
STREET_PARCEL_MIN_FT = 5.5
#: ... and so short a run of it, on a lot with no public street but this one: its
#: street lines are all a private lane's, and the piece is its front line
#: (1N2E34BA -07300: 9 ft on 107th Pl). On any other lot a run under
#: `STREET_ACROSS_MIN_FT` is the lot's own street at the corner, or a corner the
#: street behind touches.
STREET_PARCEL_RUN_FT = 3.0
#: What public ground is when it is no street of its own (`Ground`,
#: `_what_ground`, FOLLOWUPS 534). A run no longer than this whose one end is
#: on a street line of the lot, the ground ending with the run at the other, is
#: a jog in that street's own line (the longest of the 36 read by hand on
#: 2026-12-25 is 42.9 ft) ...
JOG_RUN_MAX_FT = 45.0
#: ... the ground looked at past the run's far end this deep out of the line.
JOG_DEPTH_FT = 50.0
#: Ground no farther from the street's centreline than the lot's own street line
#: is, or the jog's far end where the next lot's frontage begins, and this much,
#: is that street's land, where somebody's land or more of it lies behind.
JOG_ROW_FT = 5.0
#: A strip between two rows of lots no wider than this is an alley or a
#: walkway: Cornelius' mid-block alleys measure 20.0 ft, Portland's 15 to 16.
#: The half foot is the taxlot file's own error.
ALLEY_STRIP_MAX_FT = 20.5
#: ... unless it lines up with a named street: one running the strip's way, its
#: centreline within `IN_LINE_OFF_FT` of the strip's own middle and no more than
#: `IN_LINE_REACH_FT` from its end. Then it may be half of that street, and
#: nothing here says it is not. A railroad's or a trail's strip is asked the
#: same farther out (1N1W12BD -05800: a track in N Bradford St's own land, the
#: next drawn piece of the street 1,576 ft along).
IN_LINE_OFF_FT = 30.0
IN_LINE_REACH_FT = 1500.0
RAIL_LINE_REACH_FT = 2000.0
IN_LINE_TOL_DEG = 7.0
#: Lots whose rail strip lines up with a street and was read by hand as the
#: railroad's all the same (``is`` ``rail``), or whose track runs in what may
#: be a street's own right-of-way (``is`` ``unbuilt``): ``tlid,is,why``. Also
#: ``unbuilt``: a strip as narrow as an alley that the city records as a street
#: or a public footpath, so no alley (FOLLOWUPS 572; Portland's street is a
#: right-of-way for cars, feet or bicycles, 33.910.030.txt#L998). ``piece``: a
#: lot whose street line takes in a run of street land too short to be asked
#: about by rule (`STREET_PARCEL_RUN_FT`). ``path``: every run of such ground
#: beside the lot is a public footpath by the city's own street map, so its use
#: is known: no car's way in, whatever else the city's code makes of it
#: (rulings.yaml ``2026-12-28-footpath-is-nothing``).
GROUND_READ_PATH = TOOL_DIR.parents[1] / "flats" / "config" / "ground_read.csv"
#: Metro RLIS "Outdoor Recreation and Conservation Areas", the FLATS acquire
#: key and so the raw file's name (`flats/config/pipeline.yaml` rlis_orca).
ORCA_KEY = "rlis_orca"
#: The attribute that says what kind of open land a unit is -- Park, Natural
#: Area, Home Owners Association, Other, School Land, Cemetery, Golf Course
#: (LAND/orca.shp.xml). Recorded raw; which of them a code calls a park is
#: the code's question, answered in the FLATS layer.
ORCA_KIND_FIELD = "UNITTYPE"
#: RLIS STREETS TYPE codes for ways that are not public streets: 1700 a
#: private road (named: Treehill Dr, Metolius Loop), 1800 an unnamed drive
#: (a school's loop, a park's service road). Read off the file 2026-09-29;
#: Metro's feature service publishes no domain for TYPE. See `street_kinds`.
DRIVE_TYPES = frozenset({1700, 1800})
#: RLIS STREETS TYPE 1110: a freeway's own carriageway (read off the file
#: 2026-11-19: I5 393 segments, I205 327, I84 226, SUNSET 178, I405 112,
#: HWY 217 107, HWY 30 15, FREMONT 10, MARQUAM 4).
FREEWAY_TYPE = 1110
#: RLIS STREETS TYPE codes a street end is not read from (`public_dead_ends`):
#: 2000 unimproved, unmaintained local access, and 8224 "unknown type" -- the
#: line is no confirmed public street. FLATS' ``street_end.NOT_PUBLIC`` holds
#: the same two beside the alley and drive codes.
UNCONFIRMED_TYPES = frozenset({2000, 8224})
#: The 1110 names Portland's Title 33 means by "the interstate freeways and
#: the Sunset Highway" (33.910.030 Street): the interstates, the Sunset, and
#: the two bridges that carry I-405 and I-5. HWY 217 and the US 30 stub are
#: freeways the sentence does not name, so they class ``limited``.
INTERSTATE_NAMES = frozenset({"I5", "I84", "I205", "I405", "SUNSET", "FREMONT", "MARQUAM"})
#: TYPE 1120-1123: a freeway's ramps (FTYPE ``RAMP`` on 1,259 of 1,264).
FREEWAY_RAMP_TYPES = frozenset({1120, 1121, 1122, 1123})
#: TYPE 1221-1223: the ramps of a highway (1200). Metro's Streets metadata
#: (Metro Data Resource Center, metadata date 2018-10-23, the TYPE domain):
#: "On ramp or slip road linkage used to enter a 1200 (highway)", and the
#: exit and on/off forms. The OSM wiki's copy of the older table reads 1221
#: "Local street to freeway/highway on ramp": a ramp of either, so the
#: file cannot say it is no interstate ramp. Always ``limited``.
HIGHWAY_RAMP_TYPES = frozenset({1221, 1222, 1223})
#: TYPE 1321, 1421, 1471, 1521: slip roads of the ordinary street grid, the
#: same metadata: 1321 "Primary arterial linkage. Ramp/slip road used to
#: enter or exit a 1300 (primary arterial)"; 1421 "Arterial ramp or slip
#: road linkage used to enter or exit a 1400 (arterial)"; 1471 "Tertiary
#: ramp or slip road linkage used to enter or exit a 1450 (tertiary
#: street)"; 1521 "Ramp or slip road used to enter or exit a residential
#: street". No freeway's ramp is typed so (those are 1120-1123). Read
#: ``connector`` (`limited_kind`): FLATS decides by each place's code
#: whether one is a street (Portland 33.910.030 excludes only the
#: interstates and the Sunset and their ramps; FOLLOWUPS 215 F2).
CONNECTOR_TYPES = frozenset({1321, 1421, 1471, 1521})
#: The ramps of highways, arterials, collectors and local streets (FTYPE
#: ``RAMP``): bridge approaches, slip ramps. A segment of these types the
#: file calls ST, WAY or BLVD is an ordinary street and stays one.
OTHER_RAMP_TYPES = HIGHWAY_RAMP_TYPES | CONNECTOR_TYPES
#: Words of a `CONNECTOR_TYPES` segment's name (RLIS names a ramp for the two
#: roads it joins, "FOSTER RD-WOODSTOCK BLVD") that keep it ``limited``: a
#: freeway's name (an interstate's, "FWY", the Sunset Highway's), which the
#: TYPE says it is not and the name says it touches; or a bridge ("BRG":
#: MORRISON BRG-BELMONT ST), whose approach may stand in the air above the
#: lot line, and no file here says which.
CONNECTOR_HELD_WORDS = frozenset({"I5", "I84", "I205", "I405", "FWY", "BRG"})
#: `street_kinds` values for a street edge whose only way is one nobody can
#: drive onto from a lot, or reach across (`_open_way_kind`, release 10
#: move read 2026-11-19): ``connector`` -- a slip road of the ordinary grid
#: (`CONNECTOR_TYPES`), a street wherever the code's own word for street
#: takes it in (FLATS reads it as ``limited`` elsewhere); ``freeway`` -- an
#: interstate, the Sunset, or a freeway ramp; ``limited`` -- another freeway
#: (HWY 217, the US 30 stub), a highway's ramp, a slip road named for a
#: freeway or a bridge; ``rail`` -- a railroad lies between the line and its
#: street. Listed weakest reading first: where two apply the later is kept,
#: and a ``connector`` with a ``freeway`` is ``limited`` (`_stricter`).
LIMITED_KINDS = ("connector", "freeway", "limited", "rail")
#: The FLATS acquire key of the OpenStreetMap extract that carries the
#: railways (`flats/config/pipeline.yaml` osm_land_use), and so the raw
#: file's name. Only ``railway=rail`` outside a tunnel is a barrier: light
#: rail runs down the middle of streets a lot does front (Interstate Ave,
#: E Burnside), between the lot line and the street's own centreline.
RAIL_KEY = "osm_land_use"
#: A private polygon carrying a drive is the drive's own tract when nothing
#: is built on it: the assessor's building value is at most this. A mobile
#: home park ($12,780), a school or an office campus is somebody's land.
DRIVE_TRACT_MAX_BLDGVAL = 5000.0
#: ... and when it is a strip no wider than this. A vacant lot next door is
#: unbuilt too, and a driveway easement across it is not the private street
#: Portland, Happy Valley and Milwaukie count ("in a tract"); a tract with a
#: turnaround bulb wider than this reads as other land and is screened both
#: ways, the conservative side.
DRIVE_TRACT_MAX_WIDTH_FT = 40.0
#: Where along a street edge the street really is (`_street_touch`,
#: FOLLOWUPS 172): one point this often along the edge, `NEIGHBOUR_OFFSET_FT`
#: out of the lot. A point on a neighbour's private land is a stretch of the
#: line that abuts that neighbour, not the street.
STREET_TOUCH_STEP_FT = 1.0
#: A neighbour stretch shorter than this is a corner's geometry or a sliver
#: of fabric overlap (a point near the end of a street line can stand on the
#: lot next door where the corner is not square), and the line is read whole.
STREET_TOUCH_MIN_NEIGHBOUR_FT = 3.0
#: A street stretch shorter than this between or beside neighbour stretches
#: is a point that fell in a gap between two neighbours' polygons, not a
#: street: it joins the neighbour stretch.
STREET_TOUCH_MIN_STREET_FT = 2.0
#: Another owner's parcel thinner than `NEIGHBOUR_OFFSET_FT` between a street
#: line and the street (`_strip_mid`, FOLLOWUPS 331): how much of the two feet
#: outside the lot it must cover to be a parcel there and not two outlines
#: drawn a hair apart.
STRIP_MIN_FT = 0.25
#: A neighbour's lot whose corner tapers to nothing along the street line lies
#: "between" too for the few feet before its point (1,283 lots of the
#: 2026-10-01 stage counted that way, half of them losing 9 ft or less: that
#: is how finely two plats are drawn against each other). So a parcel this
#: wide or wider across its middle (twice its area over its outline) counts
#: only where it lies along `STRIP_ARM_MIN_FT` of the line or more: an arm of
#: it, not its corner. The parcels in the way are fewest at 4 to 5 ft wide:
#: strips below, neighbours above.
STRIP_WIDE_FT = 5.0
STRIP_ARM_MIN_FT = 25.0
#: A strip that tapers to a point is in the way to its tip: next to points it
#: is counted at, it counts wherever it covers this much of the path (1S4E18BC
#: -00400's drawn drive crossed the last 5.6 ft of Gresham's Tract D, under
#: `STRIP_MIN_FT` thick there). The map writes a hundredth of a foot; below
#: this two outlines only touch.
STRIP_TIP_FT = 0.02
#: Which such strips a city holds as street, which stay looked through:
#: ``tlid,reading,...`` with ``reading`` ``street`` (`load_street_strips`).
STREET_STRIPS_PATH = TOOL_DIR.parents[1] / "flats" / "config" / "street_strips.csv"


def bearing_deg(x1: float, y1: float, x2: float, y2: float) -> float:
    """Edge bearing in [0, 180)."""
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0


def bearing_delta(a: float, b: float) -> float:
    """Smallest angular difference mod 180."""
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def cluster_bearings(bearings_lengths: list[tuple[float, float]]) -> list[float]:
    """Greedy length-weighted clustering of bearings (mod 180).

    Returns cluster centers sorted by total member length (desc).
    """
    clusters: list[list[float]] = []  # [center, total_len]
    for b, ln in sorted(bearings_lengths, key=lambda t: -t[1]):
        for c in clusters:
            if bearing_delta(b, c[0]) <= BEARING_CLUSTER_TOL_DEG:
                # length-weighted running center (small-angle ok at this tol)
                w = c[1] + ln
                delta = b - c[0]
                if delta > 90:
                    delta -= 180
                elif delta < -90:
                    delta += 180
                c[0] = (c[0] + delta * ln / w) % 180.0
                c[1] = w
                break
        else:
            clusters.append([b, ln])
    clusters.sort(key=lambda c: -c[1])
    return [c[0] for c in clusters]


def shape_odd(geom, n_edges: int) -> bool:
    """Whether the lot is odd-shaped by the tier tests that do not turn on
    its streets: a concave outline, a flag lot's pole, or more boundary
    segments than a regular lot has (`classify_lot`'s tier C tests)."""
    import shapely

    hull_area = geom.convex_hull.area
    if hull_area <= 0 or geom.area / hull_area < CONVEXITY_IRREGULAR or n_edges > MAX_EDGES_REGULAR:
        return True
    shrunk = geom.buffer(POLE_TEST_BUFFER_FT)
    parts = shapely.get_parts(shrunk) if not shrunk.is_empty else []
    return len(parts) > 1 and max((p.area for p in parts), default=0) < 0.8 * sum(p.area for p in parts)


def joined_steps(lines: list, street: list) -> frozenset[int]:
    """Which street lot lines are a step in ONE street's line, not a second
    street (geometry-leftovers 2026-12-09; coordinator call
    2026-12-06-jogged-front-one-line).

    ``lines`` holds each lot line's ``(x1, y1, x2, y2, ...)`` in ring order
    and ``street`` whether it faces a street. The step is read exactly as
    `lotdims._front_runs` joins it for the widths: two street pieces running
    the same way, joined by street-facing lines no longer than
    `lotdims._JOG_MAX_FT` (10 ft) all told, each piece longer than the step,
    and the stepped line wandering no more than that. Such a step faces the
    street it steps, so it stays a street line; it only gives the lot no
    second street direction. Counted as one, its bearing made the lot a
    corner lot (tier B) and every lot line parallel to the step a REAR line:
    1N129BD14700, a 55 x 103 ft R-5 lot with a 2.5 ft step in its front,
    read both long side lines as rear lines (435 tier B lots in the
    2026-12-02 s4, the second street only a step)."""
    marked = [[e[0], e[1], e[2], e[3], "F" if f else "S"] for e, f in zip(lines, street)]
    if sum(street) < 3:
        return frozenset()
    _runs, steps = _front_runs(marked, True)
    return frozenset(i for i, m in enumerate(marked) if street[i] and tuple(m[:4]) in steps)


def _turn_deg(a: float) -> float:
    """A direction change folded into [-180, 180)."""
    return (a + 180.0) % 360.0 - 180.0


def _direction_deg(p, q) -> float:
    return math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))


def _dp_keep(pts: list, tol: float) -> list[int]:
    """The indices of an open polyline Douglas-Peucker keeps at ``tol``."""
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        (x1, y1), (x2, y2) = pts[a], pts[b]
        span = math.hypot(x2 - x1, y2 - y1)
        best, at = -1.0, None
        for i in range(a + 1, b):
            x, y = pts[i]
            d = (abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / span
                 if span > 0 else math.hypot(x - x1, y - y1))
            if d > best:
                best, at = d, i
        if best > tol:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return sorted(keep)


def _beside_street(classed: list) -> list[bool]:
    """Which ``S`` edges are the neighbour stretch `_street_touch` cut off a
    street line: collinear with, and touching, an ``F`` edge next to it."""
    n = len(classed)
    out = []
    for i, e in enumerate(classed):
        hit = False
        if e[4] == "S":
            b = bearing_deg(*e[:4])
            for j in ((i - 1) % n, (i + 1) % n):
                o = classed[j]
                if o[4] != "F" or bearing_delta(b, bearing_deg(*o[:4])) > 0.01:
                    continue
                if (math.hypot(o[2] - e[0], o[3] - e[1]) < 0.05
                        or math.hypot(o[0] - e[2], o[1] - e[3]) < 0.05):
                    hit = True
        out.append(hit)
    return out


def _person_lines(classed: list) -> tuple[list[int], list[bool], list[int]] | str:
    """The ring of ``classed`` read as the lot lines a person sees
    (`read_as_lines`), or why it cannot be: ``(kept, rounded, lines)`` --
    the vertex indices the reading keeps (run ``j`` goes from ``kept[j]`` to
    ``kept[j + 1]``), which runs are a rounded or cut-off corner, and the
    runs that are lines. Simplified at `READ_TOL_FT`, bends under
    `READ_STRAIGHT_DEG` straightened, a run under `ROUND_CORNER_FT` between
    two turns the same way a corner."""
    n = len(classed)
    if n < 3:
        return "fewer than three lot lines"
    pts = [(float(e[0]), float(e[1])) for e in classed]
    # Douglas-Peucker holds its two ends fixed; start the ring at the vertex
    # farthest from the vertices' mean, which is a corner of any outline.
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    s0 = max(range(n), key=lambda i: (pts[i][0] - cx) ** 2 + (pts[i][1] - cy) ** 2)
    order = [(s0 + k) % n for k in range(n)] + [s0]
    kept = [order[i] for i in _dp_keep([pts[i] for i in order], READ_TOL_FT)][:-1]
    straightened = True
    while straightened and len(kept) > 3:
        straightened = False
        for j in range(len(kept)):
            a, b, c = pts[kept[j - 1]], pts[kept[j]], pts[kept[(j + 1) % len(kept)]]
            if abs(_turn_deg(_direction_deg(b, c) - _direction_deg(a, b))) < READ_STRAIGHT_DEG:
                kept.pop(j)
                straightened = True
                break
    k = len(kept)
    if k < 3:
        return "fewer than three lot lines"
    turns = [
        _turn_deg(_direction_deg(pts[kept[j]], pts[kept[(j + 1) % k]])
                  - _direction_deg(pts[kept[j - 1]], pts[kept[j]]))
        for j in range(k)
    ]
    run_len = [math.dist(pts[kept[j]], pts[kept[(j + 1) % k]]) for j in range(k)]
    rounded = [
        run_len[j] < ROUND_CORNER_FT
        and turns[j] * turns[(j + 1) % k] > 0
        and abs(turns[j]) < ROUND_CORNER_MAX_TURN_DEG
        and abs(turns[(j + 1) % k]) < ROUND_CORNER_MAX_TURN_DEG
        for j in range(k)
    ]
    lines = [j for j in range(k) if not rounded[j]]
    if len(lines) < 3:
        return "fewer than three lot lines once its corners are read"
    return kept, rounded, lines


def _under(kept: list[int], j: int, n: int) -> list[int]:
    """The segments of a ring of ``n`` that run ``j`` of `_person_lines` covers."""
    out, q = [], kept[j]
    stop = kept[(j + 1) % len(kept)]
    while q != stop:
        out.append(q)
        q = (q + 1) % n
    return out


def read_as_lines(classed: list, beside: list | None = None,
                  fronts: list | None = None) -> tuple[bool, str, int | None]:
    """Read one lot's classed edges as the lot lines a person sees, and say
    whether the segment-by-segment classes stand on that reading.

    ``classed`` is `classify_lot`'s ``edges`` (``[x1, y1, x2, y2, cls]`` in
    ring order), ``beside`` which ``S`` edges are a street line's neighbour
    stretch (None: found by `_beside_street`), ``fronts`` the street
    bearings the segments gave (None: clustered here from the ``F`` edges).
    Returns ``(reads, why, lines)``.

    The person's outline: the ring simplified at `READ_TOL_FT` (a jog or a
    wobble that small is part of its line), bends under `READ_STRAIGHT_DEG`
    straightened, and a run under `ROUND_CORNER_FT` between two turns the
    same way taken as a rounded or cut-off corner -- the curb return of a
    corner lot is a corner, not two more lot lines. The lot reads when:

    - it has three to `MAX_EDGES_REGULAR` lines -- the count tier A and B
      already allow, now of lines rather than segments;
    - the street directions from the lines' chords (weighted by the street
      frontage on each line) are the segments' own: the same count of one
      or more than one, and each of the first two within `FRONT_AGREE_DEG`
      of one the segments give, both ways;
    - every line with an ordinary (not street, alley or street-neighbour)
      segment is plainly rear or plainly side -- its chord more than
      `READ_MARGIN_DEG` from the `PARALLEL_TOL_DEG` cut-off -- and every
      such segment on it already carries that class;
    - a lot with side lines has a rear line or an alley too (else the
      strips would set no rear setback anywhere).

    Nothing is reclassed: a lot reads only where the classes the segments
    were given are the classes its lines take. Edges on a rounded corner
    keep theirs. A lot that does not read stays tier C, and ``why`` says
    which test it failed.
    """
    n = len(classed)
    if n < 3:
        return False, "fewer than three lot lines", None
    if beside is None:
        beside = _beside_street(classed)
    status = [
        e[4] if e[4] in ("F", "A") else ("B" if b else "O")
        for e, b in zip(classed, beside)
    ]
    seg_len = [math.hypot(e[2] - e[0], e[3] - e[1]) for e in classed]
    if fronts is None:
        fronts = cluster_bearings(
            [(bearing_deg(*e[:4]), ln) for e, ln in zip(classed, seg_len) if e[4] == "F"]
        )
    if not fronts:
        return False, "no street line", None
    got = _person_lines(classed)
    if isinstance(got, str):
        return False, got, None
    kept, rounded, lines = got
    k = len(kept)
    pts = [(float(e[0]), float(e[1])) for e in classed]
    if len(lines) > MAX_EDGES_REGULAR:
        return False, f"{len(lines)} lot lines, more than {MAX_EDGES_REGULAR}", len(lines)

    def under(j: int) -> list[int]:
        return _under(kept, j, n)

    chord = {j: bearing_deg(*pts[kept[j]], *pts[kept[(j + 1) % k]]) for j in lines}
    weighted = []
    for j in lines:
        street = sum(seg_len[q] for q in under(j) if status[q] == "F")
        if street > 0:
            weighted.append((chord[j], street))
    if not weighted:
        return False, "its street lines are all on rounded corners", len(lines)
    mine = cluster_bearings(weighted)
    if (len(mine) >= 2) != (len(fronts) >= 2) or any(
        not any(bearing_delta(a, b) <= FRONT_AGREE_DEG for b in other)
        for these, other in ((mine[:2], fronts), (fronts[:2], mine))
        for a in these
    ):
        return False, "its lines face the streets differently from its segments", len(lines)
    wants = set()
    for j in lines:
        ordinary = [q for q in under(j) if status[q] == "O"]
        if not ordinary:
            continue
        off = min(bearing_delta(chord[j], fb) for fb in mine)
        if abs(off - PARALLEL_TOL_DEG) < READ_MARGIN_DEG:
            return False, "a lot line too close to call rear or side", len(lines)
        want = "R" if off <= PARALLEL_TOL_DEG else "S"
        if any(classed[q][4] != want for q in ordinary):
            return False, "its segments class a lot line differently from the line", len(lines)
        wants.add(want)
    # A person reads a rear on a lot that has side lines: the line facing
    # away from the street. When every non-street line reads as a side (a
    # skewed back, a through lot) and no alley closes the back, the strips
    # would carry no rear setback at all -- keep it whole-lot (tier C).
    if "S" in wants and "R" not in wants and "A" not in status:
        return False, "no rear lot line", len(lines)
    return True, f"read as {len(lines)} lot lines", len(lines)


def load_lot_lines(path: Path | None = None) -> dict:
    """flats/config/lot_lines.yaml as ``{"default": mode, "jurisdictions":
    {name: {"mode": ..., "why": ...}}}``; an unknown mode is an error."""
    import yaml

    raw = yaml.safe_load((path or LOT_LINES_PATH).read_text(encoding="utf-8")) or {}
    default = raw.get("default", "fallback")
    places = {}
    for name, entry in (raw.get("jurisdictions") or {}).items():
        mode = (entry or {}).get("mode", default)
        if mode not in LABEL_MODES:
            raise ValueError(f"lot_lines.yaml: {name}: unknown mode {mode!r}")
        places[name] = {"mode": mode, "why": (entry or {}).get("why", "")}
    if default not in LABEL_MODES:
        raise ValueError(f"lot_lines.yaml: unknown default mode {default!r}")
    return {"default": default, "jurisdictions": places}


def lot_lines_for(table: dict, jurisdiction: str) -> dict:
    """One place's entry of `load_lot_lines`, the default where it has none."""
    return table["jurisdictions"].get(jurisdiction) or {"mode": table["default"], "why": ""}


def side_over_rear(rule) -> bool:
    """Whether a zone's side setback is larger than its rear one: there the
    rear is not the stricter label, and `screen_labels` holds the lot."""
    if rule is None:
        return False
    side = getattr(rule, "setback_side_ft", None)
    rear = getattr(rule, "setback_rear_ft", None)
    return side is not None and rear is not None and float(side) > float(rear)


def imaginary_rear_lines(geom, classed: list, fronts: list) -> list:
    """The codes' imaginary rear lot line, one per street direction: a line
    parallel to the front and at the greatest distance from it at which the
    lot is at least `IMAGINARY_REAR_FT` across. Returned at its full run
    across the lot at that depth (``[x1, y1, x2, y2]``), which only stands
    nearer the building than ten feet of it would. Empty where one cannot be
    drawn. The same construction as FLATS's Gresham court test
    (``flats.ingest.quadfit._imaginary_rear_line``)."""
    import shapely
    from shapely.geometry import LineString

    if geom is None or geom.is_empty:
        return []
    front = [e for e in classed if e[4] == "F"]
    if not front or not fronts:
        return []
    ring = shapely.get_coordinates(geom)
    lo, hi = ring.min(axis=0), ring.max(axis=0)
    reach = math.hypot(float(hi[0] - lo[0]), float(hi[1] - lo[1])) + 1.0
    centre = geom.centroid
    out = []
    for fb in fronts[:2]:
        t = math.radians(float(fb))
        ux, uy = math.cos(t), math.sin(t)
        nx, ny = -uy, ux
        mine = [e for e in front
                if bearing_delta(bearing_deg(*e[:4]), fb) <= BEARING_CLUSTER_TOL_DEG] or front
        lens = [math.hypot(e[2] - e[0], e[3] - e[1]) for e in mine]
        total = sum(lens) or 1.0
        across = sum(ln * ((e[0] + e[2]) / 2 * nx + (e[1] + e[3]) / 2 * ny)
                     for e, ln in zip(mine, lens)) / total
        if centre.x * nx + centre.y * ny < across:
            nx, ny, across = -nx, -ny, -across
        deepest = float((ring[:, 0] * nx + ring[:, 1] * ny).max())
        along = centre.x * ux + centre.y * uy

        def chord(at: float, ux=ux, uy=uy, nx=nx, ny=ny, along=along):
            bx, by = at * nx + along * ux, at * ny + along * uy
            ruler = LineString(((bx - reach * ux, by - reach * uy), (bx + reach * ux, by + reach * uy)))
            cut = ruler.intersection(geom)
            pieces = [q for q in getattr(cut, "geoms", (cut,))
                      if q.geom_type == "LineString" and q.length >= IMAGINARY_REAR_FT]
            return max(pieces, key=lambda q: q.length) if pieces else None

        at = deepest - 0.5
        while at > across and chord(at) is None:
            at -= 0.5
        found = chord(at)
        if found is None:
            return []
        high = at + 0.5
        for _ in range(8):
            middle = (at + high) / 2
            got = chord(middle)
            if got is None:
                high = middle
            else:
                at, found = middle, got
        (x1, y1), (x2, y2) = list(found.coords)[0], list(found.coords)[-1]
        out.append([round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)])
    return out


#: How near a street line, in feet, a part of the lot counts as "at the
#: street", and how much wider than that part the lot may be elsewhere before
#: it reads as a flag lot (FLATS's own flag-shape reading, flats/geom/flag_lot.py
#: `widest_at_street`, reach 10 ft).
FLAG_REACH_FT = 10.0
FLAG_WIDER_FT = 1.0


def wider_behind(geom, classed: list) -> bool:
    """Whether the lot is wider somewhere behind its street lines than it is
    at them -- a flag lot, or any lot whose access narrows to the street. The
    widest disc that fits in the lot against the widest that fits with its
    edge within `FLAG_REACH_FT` of a street line. `screen_labels` keeps such a
    lot on the largest yard all round, since codes put a flag lot's front lot
    line on a line of the flag itself (lot_lines.yaml)."""
    import shapely
    from shapely.geometry import LineString

    if geom is None or geom.is_empty:
        return False
    street = [LineString([(e[0], e[1]), (e[2], e[3])]) for e in classed if e[4] == "F"]
    if not street:
        return False
    widest = 2.0 * float(shapely.maximum_inscribed_circle(geom, 0.25).length)
    front = shapely.union_all(street)

    def reaches(width: float) -> bool:
        core = geom.buffer(-width / 2.0)
        return not core.is_empty and core.distance(front) - width / 2.0 <= FLAG_REACH_FT

    target = widest - FLAG_WIDER_FT
    return target > 0 and not reaches(target)


def _front_run_bearings(classed: list, least_ft: float = 10.0) -> list[float]:
    """The bearing of the chord across each unbroken run of street (F)
    segments, from its first point to its last, where that chord is at least
    ``least_ft`` long: the direction a curved or broken front runs as a whole,
    which its segments' own bearings do not give."""
    n = len(classed)
    street = [e[4] == "F" for e in classed]
    if not any(street) or all(street):
        return []
    start = next(i for i in range(n) if street[i] and not street[i - 1])
    out: list[float] = []
    i = start
    for _ in range(n):
        if street[i] and not street[i - 1]:
            j = i
            while street[(j + 1) % n]:
                j = (j + 1) % n
            x1, y1 = classed[i][0], classed[i][1]
            x2, y2 = classed[j][2], classed[j][3]
            if math.hypot(x2 - x1, y2 - y1) >= least_ft:
                out.append(bearing_deg(x1, y1, x2, y2))
        i = (i + 1) % n
    return out


#: A lot whose street part is narrower than this (and than the zone's minimum
#: lot width) while it widens behind is read as a flag lot and not measured:
#: FLATS's flag-shape reading takes a pole to be no wider than 30 ft
#: (flats/geom/flag_lot.py ``pole_max_ft``), and Portland's flag lot is one
#: whose pole "at any point is less than the minimum lot width for the zone"
#: (33.910.030.txt#L503-L507).
FLAG_POLE_MAX_FT = 30.0


def street_width_ft(geom, classed: list, most: float) -> float:
    """The widest disc (at most ``most`` across) that fits in the lot with
    its edge within `FLAG_REACH_FT` of a street line, to 0.1 ft; 0 where none."""
    import shapely
    from shapely.geometry import LineString

    street = [LineString([(e[0], e[1]), (e[2], e[3])]) for e in classed if e[4] == "F"]
    if geom is None or geom.is_empty or not street:
        return 0.0
    front = shapely.union_all(street)

    def reaches(width: float) -> bool:
        core = geom.buffer(-width / 2.0)
        return not core.is_empty and core.distance(front) - width / 2.0 <= FLAG_REACH_FT

    if reaches(most):
        return most
    lo, hi = 0.0, most
    if not reaches(min(1.0, most)):
        return 0.0
    while hi - lo > 0.1:
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if reaches(mid) else (lo, mid)
    return lo


def measure_tier(r: dict, geom, min_width_ft: float | None) -> tuple[str, bool]:
    """The tier `lotdims.dimensions` measures this lot at, and whether it is
    an odd-shaped lot the screen labelled (``odd``: Steph 2026-12-06,
    rulings.yaml 2026-12-06-odd-lot-width-measured).

    A lot s4 classed plainly keeps its tier. A labelled lot on per-line
    yards (A/B) is measured as odd. A labelled lot kept on the largest yard
    all round (tier C, `wider_behind`) is measured as odd only where its
    street part is at least `FLAG_POLE_MAX_FT` and the zone's minimum lot
    width across -- no flag lot by either reading; a pole (s4's, or a narrower
    street part) is not measured, since the codes measure a flag lot on its
    flag portion. Anything else: tier C, unmeasured."""
    if not r.get("lines_by"):
        return r["tier"], False
    if r["tier"] in ("A", "B"):
        return r["tier"], True
    if r.get("pole"):
        return "C", False
    need = max(FLAG_POLE_MAX_FT, float(min_width_ft or 0.0))
    if street_width_ft(geom, r["edges"], need) < need:
        return "C", False
    return ("B" if len(r.get("front_bearings") or []) >= 2 else "A"), True


def screen_labels(r: dict, mode: str, *, geom=None, side_over: bool = False,
                  held_why: str = "") -> dict:
    """`classify_lot`'s record for a lot it left tier C for its shape, its
    rear and side lines labelled by the screen (Steph 2026-12-05, rulings.yaml
    2026-12-05-odd-shapes-screen-decides) in the reading ``mode`` of the
    lot's place (flats/config/lot_lines.yaml). Any other record comes back
    as it went in.

    The lot is read as the lines a person sees (`_person_lines`). Street,
    alley and street-neighbour segments keep their class; every ordinary
    segment takes its line's label: rear where the line's chord is within
    `LABEL_REAR_DEG` of a street direction, else side. Where no line faces
    a street and no alley closes the back, ``nearly_opposite`` and
    ``opposite`` make every line touching no street line a rear line (none:
    the triangle), and ``opposite`` draws the imaginary rear line too, as
    ``imaginary`` and ``fallback`` always do (`imaginary_rear_lines`,
    returned as ``rear_lines``). A flag lot (s4's pole or `wider_behind`) keeps tier C -- the largest yard
    on every line, which holds every code's reading of a flag lot's front
    line -- and every other labelled lot takes A or B by its street
    directions. ``lines_by`` says which reading labelled it and why the lot
    was irregular; ``lines_mode`` and ``irregular_why`` let
    `without_streets` label its second readings the same way.

    A lot stays tier C, held, with the reason added to ``tier_why``: in a
    ``held`` place (``held_why``), in a zone whose side setback is larger
    than its rear (``side_over``), and where the lines or the imaginary rear
    line cannot be read.
    """
    if r.get("tier") != "C" or not r.get("edges"):
        return r
    base = r.get("tier_why", "")

    def hold(why: str) -> dict:
        return {**r, "tier_why": f"{base}; {why}" if base else why}

    if mode == "held":
        return hold(held_why or "the code sets these lot lines by a means not held as text")
    if side_over:
        return hold("the zone's side setback is larger than its rear, so a line in doubt "
                    "has no stricter label")
    classed = r["edges"]
    beside = r.get("beside")
    if beside is None or len(beside) != len(classed):
        beside = _beside_street(classed)
    status = [
        e[4] if e[4] in ("F", "A") else ("B" if b else "O")
        for e, b in zip(classed, beside)
    ]
    fronts = list(r.get("front_bearings") or [])
    if not fronts:
        seg = [(bearing_deg(*e[:4]), math.hypot(e[2] - e[0], e[3] - e[1]))
               for e in classed if e[4] == "F"]
        fronts = cluster_bearings(seg)
    if not fronts:
        return hold("no street line to label the others from")
    # A line faces a street where it runs with a street direction, or with
    # the chord of a whole run of street line (a curved front's ends): only
    # ever more rear lines, never fewer.
    facing = fronts + _front_run_bearings(classed)
    got = _person_lines(classed)
    if isinstance(got, str):
        return hold(got)
    kept, rounded, lines = got
    n, k = len(classed), len(kept)
    pts = [(float(e[0]), float(e[1])) for e in classed]
    under = {j: _under(kept, j, n) for j in range(k)}
    on_street = {j: any(status[q] == "F" for q in under[j]) for j in range(k)}
    label: dict[int, str] = {}
    for j in lines:
        if not any(status[q] == "O" for q in under[j]):
            continue
        chord = bearing_deg(*pts[kept[j]], *pts[kept[(j + 1) % k]])
        off = min(bearing_delta(chord, fb) for fb in facing)
        label[j] = "R" if off <= LABEL_REAR_DEG else "S"

    def touches_street(j: int) -> bool:
        for step in (-1, 1):
            q = (j + step) % k
            while q != j:
                if on_street[q]:
                    return True
                if not rounded[q]:
                    break
                q = (q + step) % k
        return False

    imaginary = mode in ("imaginary", "fallback")
    if "R" not in label.values() and "A" not in status and mode in ("nearly_opposite", "opposite"):
        for j in [j for j in label if not touches_street(j)]:
            label[j] = "R"
        if mode == "opposite":
            imaginary = True

    def beside_label(j: int, step: int) -> str | None:
        q = (j + step) % k
        while q != j and rounded[q]:
            q = (q + step) % k
        return label.get(q)

    edges = [list(e) for e in classed]
    for j in range(k):
        if rounded[j]:
            near = {beside_label(j, -1), beside_label(j, 1)}
            cls = "R" if "R" in near else "S"
        elif j in label:
            cls = label[j]
        else:
            continue
        for q in under[j]:
            if status[q] == "O":
                edges[q][4] = cls
    from shapely.geometry import Polygon

    shape = geom
    if shape is None:
        shape = Polygon(pts)
        if not shape.is_valid:
            shape = shape.buffer(0)
    rear_lines: list = []
    if imaginary:
        rear_lines = imaginary_rear_lines(shape, edges, fronts)
        if not rear_lines:
            return hold("its imaginary rear lot line cannot be drawn")
    pole = bool(r.get("pole")) or wider_behind(shape, classed)
    tier = "C" if pole else ("B" if len(fronts) >= 2 else "A")
    out = {
        **r,
        "tier": tier,
        "tier_why": base if tier == "C" else "",
        "edges": edges,
        "lines_by": f"{mode}: {base}" if base else mode,
        "lines_mode": mode,
        "irregular_why": base,
        "rear_lines": rear_lines,
    }
    if pole:
        out["lines_by"] += " (flag lot: the largest yard on every line)"
    return out


def _alley_width(x1: float, y1: float, x2: float, y2: float, outward: float,
                 lot_tree, lot_geoms, lot_private, alley_tree, alley_geoms,
                 ) -> float | None:
    """The width of the alley across one lot edge, in feet, or None where
    no alley is across it.

    The alley is the gap in the taxlot fabric: a ray cast outward from the
    edge runs until it enters the first PRIVATE lot beyond (any row of the
    file but the right-of-way, river, rail and water -- `NOT_A_TAXLOT_RE`
    -- and not this lot itself, nor anything stacked on it), and that
    distance is the alley's width, PROVIDED it is an alley's (between
    `ALLEY_WIDTH_MIN_FT` and `ALLEY_WIDTH_MAX_FT`) and the alley's
    centreline runs in the gap: across the ray, or, within
    `ALLEY_CL_ALONG_FT` of it along the gap, past the ray's end -- RLIS
    draws a platted alley's centreline shorter than its right-of-way, and
    the 2026-09-13 run that wanted the crossing itself demoted 170 lots
    on a 16 ft strip whose centreline stopped 26 to 38 ft short of them,
    52 of them greens. The file draws most alleys as a `-STR` polygon and
    some as nothing at all; the ray looks through both, so the two
    measure alike, and the 179 Portland alleys drawn as nothing
    (neighbour 12-20 ft out, centreline 5-10) are alleys. An edge with a
    neighbour's lot directly across it and the centreline behind that lot
    measures a gap of zero, which is no alley's width, and is not on the
    alley; nor is the lot line an alley easement runs along, nor a public
    strip under `ALLEY_WIDTH_MIN_FT` (Portland holds 4 to 7 ft strips
    with an alley centreline down them; no car backs into one).

    Where the ray finds no private land at all -- the alley runs along
    I-5, or the St. Johns rail cut, and the right-of-way beyond is public
    for a hundred feet (89 lots on the third 2026-09-13 run, 69 of them
    greens) -- the fabric has no far side to measure to, and the
    centreline stands in for it: the width is twice its offset, provided
    the lot line itself is on public land (the ray starts in a
    right-of-way polygon) and a centreline crosses the ray.

    Rays go out from five points along the edge, not one, because at a T
    the midpoint's ray can run down the alley's length into the street
    beyond (145 such chords over 40 ft on the 2026-09-13 probe of 11,733
    lots; anything past `ALLEY_WIDTH_MAX_FT` is that, not a width, and the
    other four rays are the measurement); the width is the NARROWEST, and
    an edge is on the alley only where at least `ALLEY_SAMPLES_MIN_HIT` of
    the five find it, so the lot at an alley's dead end, whose rear line
    touches it for fourteen feet of fifty, does not park four cars in the
    neighbour's yard. `outward` is +1 or -1 and turns the edge's
    right-hand normal to point out of the lot. Three of five says the line
    is on the alley, not how much of it: that stretch is `_alley_cover`.
    """
    ln = math.hypot(x2 - x1, y2 - y1)
    widths = []
    for t in ALLEY_SAMPLES:
        far = _alley_ray(x1, y1, x2, y2, t * ln, outward, lot_tree, lot_geoms,
                         lot_private, alley_tree, alley_geoms)
        if far is not None:
            widths.append(far)
    if len(widths) < ALLEY_SAMPLES_MIN_HIT:
        return None
    return round(min(widths), 1)


def _alley_ray(x1: float, y1: float, x2: float, y2: float, at_ft: float,
               outward: float, lot_tree, lot_geoms, lot_private, alley_tree,
               alley_geoms) -> float | None:
    """One ray of `_alley_width`: cast out of the lot from ``at_ft`` along
    the edge (from its first point), the alley's width there, or None where
    no alley is across the edge at that point."""
    from shapely.geometry import LineString, Point, Polygon

    ln = math.hypot(x2 - x1, y2 - y1)
    ex, ey = (x2 - x1) / ln, (y2 - y1) / ln       # along the edge
    nx, ny = outward * ey, -outward * ex           # out of the lot
    px, py = x1 + at_ft * ex, y1 + at_ft * ey
    p = Point(px, py)
    inside = Point(px - 0.5 * nx, py - 0.5 * ny)    # half a foot into this lot
    outside = Point(px + 0.5 * nx, py + 0.5 * ny)   # ... and half a foot out of it
    ray = LineString([(px, py), (px + ALLEY_RAY_FT * nx, py + ALLEY_RAY_FT * ny)])
    # The far side: where private land begins again along the ray.
    far, on_public = None, False
    for j in lot_tree.query(ray):
        g = lot_geoms[j]
        if not lot_private[j]:
            on_public = on_public or g.intersects(outside)
            continue
        if g.intersects(inside) or not ray.intersects(g):
            continue
        d = ray.intersection(g).distance(p)
        far = d if far is None else min(far, d)
    if far is None and on_public:
        # Public land as far as the ray reaches (a freeway, a rail
        # cut): the centreline's crossing is the alley's middle.
        d_cl = None
        for j in alley_tree.query(ray):
            xx = ray.intersection(alley_geoms[j])
            if not xx.is_empty:
                d = xx.distance(p)
                d_cl = d if d_cl is None else min(d_cl, d)
        far = None if d_cl is None else 2.0 * d_cl
    if far is None or not ALLEY_WIDTH_MIN_FT <= round(far, 1) <= ALLEY_WIDTH_MAX_FT:
        return None
    # The centreline must run in the gap, or the gap is not this alley:
    # the band is the gap's depth (a foot into the lot, the tolerance
    # past the far side) for `ALLEY_CL_ALONG_FT` either way along it.
    a, b = ALLEY_CL_ALONG_FT, far + ALLEY_CL_TOL_FT
    band = Polygon([(px - a * ex - nx, py - a * ey - ny),
                    (px + a * ex - nx, py + a * ey - ny),
                    (px + a * ex + b * nx, py + a * ey + b * ny),
                    (px - a * ex + b * nx, py - a * ey + b * ny)])
    if not any(band.intersects(alley_geoms[j]) for j in alley_tree.query(band)):
        return None
    return far


def _alley_cover(x1: float, y1: float, x2: float, y2: float, outward: float,
                 lot_tree, lot_geoms, lot_private, alley_tree, alley_geoms,
                 ) -> str:
    """Where along an alley edge the alley really runs: one character per
    ray, ``1`` where it finds the alley and ``0`` where not, in order from
    the edge's first point.

    `_alley_width` decides an edge is ON the alley when three of its five
    rays find it, and that is the right test for "does this line abut an
    alley"; it is not a measurement of how much of the line does. An alley
    that runs along half of a side line and dead-ends there -- or turns away
    behind the neighbour -- finds three of five and classes the whole line
    A. The FLATS court, which parks along a side alley and backs out into
    it, needs the alley where the court stands, so the stretch is measured
    here with the same ray every `ALLEY_COVER_STEP_FT`, the first and last
    `ALLEY_COVER_INSET_FT` in from the corners (a ray on the corner itself
    stands on the neighbour's line). An edge too short for two rays gets
    one, at its middle.
    """
    ln = math.hypot(x2 - x1, y2 - y1)
    span = ln - 2 * ALLEY_COVER_INSET_FT
    if span <= 0:
        stations = [ln / 2]
    else:
        n = max(1, math.ceil(span / ALLEY_COVER_STEP_FT))
        stations = [ALLEY_COVER_INSET_FT + span * i / n for i in range(n + 1)]
    return "".join(
        "0" if _alley_ray(x1, y1, x2, y2, at, outward, lot_tree, lot_geoms,
                          lot_private, alley_tree, alley_geoms) is None else "1"
        for at in stations
    )


def load_street_strips(path: Path | None = None) -> frozenset[str]:
    """The TLIDs of the strips the record says are street land
    (`STREET_STRIPS_PATH`, ``reading`` = ``street``): dedicated right-of-way
    or street drawn as a tax lot. Every other private strip is a parcel."""
    import csv

    with (path or STREET_STRIPS_PATH).open(encoding="utf-8", newline="") as fh:
        return frozenset(r["tlid"].rstrip() for r in csv.DictReader(fh) if r["reading"] == "street")


def _thin(g) -> bool:
    """Whether a parcel is a strip, not a lot or a road's tract: under
    `STRIP_WIDE_FT` wide across its middle (twice its area over its
    outline)."""
    return 2 * g.area < STRIP_WIDE_FT * g.length


def _strip_mid(outs, ins, lot_tree, lot_geoms, lot_private, is_road,
               step: float | None = None) -> dict[int, float]:
    """The points of a street line with another owner's parcel between the
    lot and the point `NEIGHBOUR_OFFSET_FT` out, by index into ``outs``: how
    far past the point `NEIGHBOUR_OFFSET_FT` inside (``ins``) that parcel's
    middle is, in feet (FOLLOWUPS 331).

    1N1E15AC -07700 (6805 N Williams Ave, Portland R5) read as a corner on
    Williams and Dekum; 1N1E15AC -07800, Multnomah County tax title, 0.4 to
    1.2 ft wide, lies along its whole Dekum side, and the two-foot point
    stepped over it. So the straight path from ``ins`` to ``outs`` is
    followed: a private polygon that does not hold the inside point (this
    lot, anything stacked on it) and carries no street of its own
    (``is_road``) is between where it covers `STRIP_MIN_FT` of the path past
    the ground this lot or a stacked polygon holds. Two outlines drawn a hair
    over each other cover less, and with ``step`` (the points' spacing) a
    neighbour's tapering corner does not count (`STRIP_WIDE_FT`), and a
    strip that does (`_thin`) counts on to where it ends (`STRIP_TIP_FT`):
    ``outs`` is then in order along the line. A neighbour of full width does
    not: what runs on past its corner is two outlines drawn a hair apart
    (1N336AA10000 would lose 18 ft of its street to one).
    """
    import shapely

    paths = shapely.linestrings([[(a.x, a.y), (b.x, b.y)] for a, b in zip(ins, outs)])
    pp, gg = lot_tree.query(paths, predicate="intersects")
    pi, gi = lot_tree.query(ins, predicate="within")
    own: dict[int, list] = {}
    for p, j in zip(pi.tolist(), gi.tolist()):
        own.setdefault(p, []).append(j)
    between: dict[int, dict[int, float]] = {}
    tips: dict[int, dict[int, float]] = {}
    for p, j in zip(pp.tolist(), gg.tolist()):
        if p not in own or not lot_private[j] or j in own[p] or is_road(j):
            continue
        over = shapely.intersection(paths[p], lot_geoms[j])
        for k in own[p]:
            over = shapely.difference(over, lot_geoms[k])
        if over.length < STRIP_TIP_FT:
            continue
        into = between if over.length >= STRIP_MIN_FT else tips
        into.setdefault(j, {})[p] = shapely.distance(over.centroid, ins[p])
    found: dict[int, float] = {}
    for j, at in between.items():
        g = lot_geoms[j]
        thin = step is not None and _thin(g)
        if step is not None and len(at) * step < STRIP_ARM_MIN_FT and not thin:
            continue
        if thin:
            thinner = tips.get(j, {})
            for way in (1, -1):
                for p in sorted(at, reverse=way < 0):
                    while (p := p + way) in thinner:
                        at[p] = thinner.pop(p)
        for p, mid in at.items():
            found[p] = max(found.get(p, 0.0), mid)
    return found


def _street_touch(x1: float, y1: float, x2: float, y2: float, outward: float,
                  lot_tree, lot_geoms, lot_private, ways) -> list[tuple[float, float, bool]]:
    """Which stretches of one street (``F``) edge the street really abuts
    (FOLLOWUPS 172): ``(start_ft, end_ft, on_street)`` runs in order from
    the edge's first point, covering the whole edge.

    `classify_lot` makes a line a street line when its MIDPOINT is within the
    threshold of a centreline, and a centreline that ends near a line -- a
    street stub, the end of a right-of-way -- makes the whole line a street
    line though most of it abuts the lot next door. 1N2E35DC -09200 (13214
    SE Ankeny Ct, Portland R5): the 30.7 ft west line read as a side street
    and fed the court, and 6.3 ft of it touches the end of SE Ash St; the
    other 24.4 ft borders 13143 SE Ash St, and the drawn drive crossed into
    that lot. So a point every `STREET_TOUCH_STEP_FT` along the edge, two
    feet out (past the simplification tolerance, as `neighbour_zones`
    samples), is looked up in the fabric: on a private polygon that is not
    this lot nor stacked on it (that polygon also holds the point two feet
    in) and that no street or alley centreline in ``ways`` crosses (a
    private road's own tract carries its street; a strip a side street's
    centreline runs onto does not, `_thin`: 1S2E12CC -00908, the City of
    Portland's 3 ft plug at a side street's end) the line abuts a
    neighbour there; anywhere else -- a right-of-way polygon, a gap in the
    fabric, a road tract -- it abuts the street. Runs too short to be what
    they say (`STREET_TOUCH_MIN_NEIGHBOUR_FT`, `STREET_TOUCH_MIN_STREET_FT`)
    join the run beside them, so a line with no real neighbour stretch
    comes back as one street run and is left exactly as it was.

    A parcel thinner than the two feet lies between the lot and the point
    and is found on the way to it (`_strip_mid`, FOLLOWUPS 331).
    """
    import shapely

    ln = math.hypot(x2 - x1, y2 - y1)
    n = max(1, round(ln / STREET_TOUCH_STEP_FT))
    ex, ey = (x2 - x1) / ln, (y2 - y1) / ln
    nx, ny = outward * ey, -outward * ex
    at = [(k + 0.5) * ln / n for k in range(n)]
    d = NEIGHBOUR_OFFSET_FT
    outs = shapely.points([(x1 + t * ex + d * nx, y1 + t * ey + d * ny) for t in at])
    ins = shapely.points([(x1 + t * ex - d * nx, y1 + t * ey - d * ny) for t in at])
    po, go = lot_tree.query(outs, predicate="within")
    pi, gi = lot_tree.query(ins, predicate="within")
    own = set(zip(pi.tolist(), gi.tolist()))
    road: dict[int, bool] = {}

    def is_road(j: int) -> bool:
        if j not in road:
            road[j] = not _thin(lot_geoms[j]) and any(
                tree is not None and len(tree.query(lot_geoms[j], predicate="intersects"))
                for tree in ways
            )
        return road[j]

    street = [True] * n
    for p, j in zip(po.tolist(), go.tolist()):
        if not lot_private[j] or (p, j) in own or not street[p]:
            continue
        if not is_road(j):
            street[p] = False
    # Only the points no neighbour holds yet: the arm that counts is the one
    # past where the neighbour stands two feet deep.
    still = [p for p in range(n) if street[p]]
    if still:
        for k in _strip_mid(outs[still], ins[still], lot_tree, lot_geoms, lot_private, is_road, step=ln / n):
            street[still[k]] = False
    step = ln / n

    def runs() -> list[list]:
        out: list[list] = []
        for k, s in enumerate(street):
            if out and out[-1][2] == s:
                out[-1][1] = k + 1
            else:
                out.append([k, k + 1, s])
        return out

    # The short neighbour stretches go first, so a gap point inside a
    # neighbour stretch cannot split it before the stretch is weighed.
    for floor, kind in ((STREET_TOUCH_MIN_NEIGHBOUR_FT, False), (STREET_TOUCH_MIN_STREET_FT, True)):
        rs = runs()
        if len(rs) == 1:
            break
        for a, b, s in rs:
            if s is kind and (b - a) * step < floor:
                street[a:b] = [not kind] * (b - a)
    return [(a * step, b * step, s) for a, b, s in runs()]


def _open_way(x1: float, y1: float, x2: float, y2: float, outward: float,
              lot_tree, lot_geoms, lot_private, lot_barrier, way_tree, way_geoms) -> bool:
    """Whether a public street lies across this edge with nothing private
    between -- a lot line on a road too wide for the midpoint test.

    Five rays (`ALLEY_SAMPLES` along the edge) cast square out of the lot,
    `WIDE_ROAD_RAY_FT` long. A ray finds the street when it crosses one of
    ``way_geoms`` (public street centrelines: no alley, private road or
    drive) nearer than the first private taxlot it runs into for more than
    `WIDE_ROAD_CROSS_MIN_FT` and nearer than any polygon ``lot_barrier``
    marks (river, rail, water). The polygon holding the point
    `NEIGHBOUR_OFFSET_FT` inside the line -- this lot, and anything stacked
    on it -- is not in the way. Three rays of five (`ALLEY_SAMPLES_MIN_HIT`)
    make the edge a street edge; `_street_touch` then cuts it where a
    neighbour stands across it, as it does every street edge.
    """
    from shapely.geometry import LineString, Point

    ln = math.hypot(x2 - x1, y2 - y1)
    ex, ey = (x2 - x1) / ln, (y2 - y1) / ln
    nx, ny = outward * ey, -outward * ex
    found = 0
    for k, s in enumerate(ALLEY_SAMPLES):
        px, py = x1 + s * ln * ex, y1 + s * ln * ey
        p = Point(px, py)
        inside = Point(px - NEIGHBOUR_OFFSET_FT * nx, py - NEIGHBOUR_OFFSET_FT * ny)
        ray = LineString([(px, py), (px + WIDE_ROAD_RAY_FT * nx, py + WIDE_ROAD_RAY_FT * ny)])
        street = math.inf
        for j in way_tree.query(ray):
            x = ray.intersection(way_geoms[j])
            if not x.is_empty:
                street = min(street, x.distance(p))
        if street < math.inf:
            for j in lot_tree.query(ray):
                g = lot_geoms[j]
                if g.contains(inside):
                    continue
                x = ray.intersection(g)
                if x.is_empty:
                    continue
                if lot_barrier is not None and lot_barrier[j]:
                    blocked = True
                else:
                    blocked = lot_private[j] and x.length > WIDE_ROAD_CROSS_MIN_FT
                if blocked and x.distance(p) <= street:
                    street = math.inf
                    break
        found += street < math.inf
        if found >= ALLEY_SAMPLES_MIN_HIT or found + len(ALLEY_SAMPLES) - k - 1 < ALLEY_SAMPLES_MIN_HIT:
            break
    return found >= ALLEY_SAMPLES_MIN_HIT


def limited_kind(type_code: int, ftype: object = None, name: object = None) -> str | None:
    """Which of `LIMITED_KINDS` one RLIS STREETS segment is, or None for a
    way a lot can front: ``freeway`` -- an interstate or the Sunset (TYPE
    1110 under one of `INTERSTATE_NAMES`) or a freeway ramp (1120-1123,
    FTYPE ``RAMP``); ``connector`` -- a slip road of the ordinary grid
    (`CONNECTOR_TYPES`, FTYPE ``RAMP``) whose name holds none of
    `CONNECTOR_HELD_WORDS`; ``limited`` -- any other 1110 or 1120-1123
    segment, a highway's ramp, and a slip road named for a freeway or a
    bridge or not named at all. ``ftype`` None is a file without the
    column: the ramp types are then ramps whatever they are called.
    """
    ftype = None if ftype is None or ftype != ftype else str(ftype).strip().upper()
    named = "" if name is None or name != name else str(name).strip().upper()
    if type_code == FREEWAY_TYPE:
        return "freeway" if named in INTERSTATE_NAMES else "limited"
    if type_code in FREEWAY_RAMP_TYPES:
        return "freeway" if ftype in (None, "RAMP") else "limited"
    if type_code in OTHER_RAMP_TYPES:
        if ftype not in (None, "RAMP"):
            return None
        if type_code not in CONNECTOR_TYPES or not named:
            return "limited"
        words = set(named.replace("-", " ").split())
        if words & CONNECTOR_HELD_WORDS or {"SUNSET", "HWY"} <= words:
            return "limited"
        return "connector"
    return None


def _stricter(a: str | None, b: str | None) -> str | None:
    """The later of two `LIMITED_KINDS` (None is no kind at all). A slip
    road and a freeway together are neither: ``limited``, the reading
    screened both ways everywhere."""
    if a is None or b is None:
        return a if b is None else b
    if {a, b} == {"connector", "freeway"}:
        return "limited"
    return a if LIMITED_KINDS.index(a) >= LIMITED_KINDS.index(b) else b


def _open_way_kind(x1: float, y1: float, x2: float, y2: float, outward: float,
                   lot_tree, lot_geoms, lot_private, lot_barrier, way_tree, way_geoms,
                   way_limited=None, rail_tree=None, rail_geoms=None) -> str | None:
    """`_open_way`, and what the way across the edge is.

    The rays are `_open_way`'s. A ray finds a STREET when the nearest
    centreline it crosses that is not a freeway or ramp (``way_limited``,
    parallel to ``way_geoms``: `limited_kind` of each) lies nearer than
    every freeway or ramp centreline, every railroad (``rail_geoms``) and
    everything `_open_way` stops at. Three such rays: ``street``.

    Fewer, but three that `_open_way` passes (it counts a freeway's
    centreline as a street's and knows no railroad the taxlot file does not
    draw): the edge is one `_open_way` calls a street edge and no code
    does, and the answer is why -- the strictest of what stopped its rays
    (`LIMITED_KINDS`): the freeway or ramp crossed first or alone, or
    ``rail``. None where `_open_way` itself finds no way.

    With no ``way_limited`` and no rails the answer is ``street`` or None,
    `_open_way` exactly.
    """
    from shapely.geometry import LineString, Point

    ln = math.hypot(x2 - x1, y2 - y1)
    ex, ey = (x2 - x1) / ln, (y2 - y1) / ln
    nx, ny = outward * ey, -outward * ex
    clean = loose = 0
    why: str | None = None
    for k, s in enumerate(ALLEY_SAMPLES):
        px, py = x1 + s * ln * ex, y1 + s * ln * ey
        p = Point(px, py)
        inside = Point(px - NEIGHBOUR_OFFSET_FT * nx, py - NEIGHBOUR_OFFSET_FT * ny)
        ray = LineString([(px, py), (px + WIDE_ROAD_RAY_FT * nx, py + WIDE_ROAD_RAY_FT * ny)])
        plain = limited = math.inf
        kind: str | None = None
        for j in way_tree.query(ray):
            x = ray.intersection(way_geoms[j])
            if x.is_empty:
                continue
            d = x.distance(p)
            got = None if way_limited is None else way_limited[j]
            if got is None:
                plain = min(plain, d)
            elif d < limited or (d == limited and _stricter(kind, got) == got):
                limited, kind = d, got
        way = min(plain, limited)
        if way < math.inf:
            block = math.inf
            for j in lot_tree.query(ray):
                g = lot_geoms[j]
                if g.contains(inside):
                    continue
                x = ray.intersection(g)
                if x.is_empty:
                    continue
                if lot_barrier is not None and lot_barrier[j]:
                    blocked = True
                else:
                    blocked = lot_private[j] and x.length > WIDE_ROAD_CROSS_MIN_FT
                if blocked:
                    block = min(block, x.distance(p))
            if block > way:
                loose += 1
                rail = math.inf
                if rail_tree is not None and plain < math.inf:
                    for j in rail_tree.query(ray):
                        x = ray.intersection(rail_geoms[j])
                        if not x.is_empty:
                            rail = min(rail, x.distance(p))
                if limited <= plain:
                    why = _stricter(why, kind)
                elif rail <= plain:
                    why = _stricter(why, "rail")
                elif block > plain:
                    clean += 1
        left = len(ALLEY_SAMPLES) - k - 1
        if clean >= ALLEY_SAMPLES_MIN_HIT or loose + left < ALLEY_SAMPLES_MIN_HIT:
            break
    if clean >= ALLEY_SAMPLES_MIN_HIT:
        return "street"
    if loose >= ALLEY_SAMPLES_MIN_HIT:
        return why
    return None


#: Two lot lines lie equally near a street's dead end when their distances to
#: it differ by less than this: the corner vertex they share
#: (`street_end_spans`).
STREET_END_TIE_FT = 0.5


#: How far back along a street from its dead end its last bearing is read
#: (`public_dead_ends`): far enough that a short last vertex pair, a jog at
#: the bulb, does not turn it.
STREET_END_BEARING_FT = 20.0
#: How far along a lot line either side of a dead end's foot the street's
#: end is taken to reach (`_street_end_span`): half a 60 ft right-of-way,
#: the widest local street the cities print. The fabric gap around the foot
#: can run on far past the street (an unmapped strip, a widening), and a
#: frontage read off that gap would be longer than the street that ends
#: there; capped, a frontage minimum is never met by land the street does
#: not reach.
STREET_END_HALF_ROW_FT = 30.0


def public_dead_ends(way_geoms, way_limited=None) -> tuple[list, list]:
    """Where the public streets a lot can front end, and the bearing of each
    one's last `STREET_END_BEARING_FT` (`street_end_spans`): `dead_ends`'
    test -- an endpoint exactly one segment touches -- on the public
    centrelines (no alley, private road, drive, unimproved or unknown-type
    line: the caller passes only those, `UNCONFIRMED_TYPES`), less any end a
    freeway's or a ramp's centreline touches (a street running onto a ramp
    has not ended). A public street that runs on as a private road, a drive
    or an unconfirmed line has ended: its right-of-way stops where that line
    begins."""
    from collections import Counter

    import shapely
    from shapely.geometry import Point
    from shapely.strtree import STRtree

    seen: Counter = Counter()
    bearing: dict = {}
    for g in way_geoms:
        if g is None or g.is_empty:
            continue
        for part in (shapely.get_parts(g) if g.geom_type != "LineString" else [g]):
            c = part.coords
            back = min(STREET_END_BEARING_FT, part.length)
            for key, far in (
                ((round(c[0][0]), round(c[0][1])), part.interpolate(back)),
                ((round(c[-1][0]), round(c[-1][1])), part.interpolate(part.length - back)),
            ):
                seen[key] += 1
                bearing[key] = bearing_deg(far.x, far.y, key[0], key[1])
    keys = [k for k, v in seen.items() if v == 1]
    if way_limited is not None:
        limited = [g for g, k in zip(way_geoms, way_limited) if k is not None]
        if limited:
            tree = STRtree(limited)
            keys = [k for k in keys
                    if not len(tree.query(Point(k), predicate="dwithin", distance=1.0))]
    return [Point(k) for k in keys], [bearing[k] for k in keys]


class _Closed:
    """``lot_private`` with the river, rail and water polygons closed too:
    `_street_touch` reads a public polygon as the street, and a street's
    end does not open onto a river (`street_end_spans`)."""

    def __init__(self, private, barrier) -> None:
        self.private, self.barrier = private, barrier

    def __getitem__(self, j: int) -> bool:
        return bool(self.private[j]) or (self.barrier is not None and bool(self.barrier[j]))


def _street_end_span(x1: float, y1: float, x2: float, y2: float, outward: float, end,
                     lot_tree, lot_geoms, lot_private, lot_barrier, ways) -> tuple[float, float] | None:
    """The stretch of one lot line a public street's dead end ``end`` opens
    onto, as ``(start_ft, end_ft)`` from the line's first point, or None.

    The foot of the end on the line must be reached over open ground (the
    straight run from the end to it enters no private taxlot for more than
    `WIDE_ROAD_CROSS_MIN_FT`, and no river, rail or water polygon -- the
    `_open_way` test, drawn from the street's end instead of from the line),
    and the stretch is the run of the line around that foot with the street
    across it (`_street_touch`: no neighbour's private land, no river two
    feet out; ``ways`` the public centrelines alone, so a private road's
    tract is the neighbour it is and not the public street's land), no more
    than `STREET_END_HALF_ROW_FT` either side of the foot. A run narrower
    than `STREET_ACROSS_MIN_FT` -- no right-of-way
    that narrow carries traffic -- is a lot corner the street's land brushes,
    or a gap between two neighbours, and is no street's end.
    """
    from shapely.geometry import LineString, Point

    ln = math.hypot(x2 - x1, y2 - y1)
    line = LineString([(x1, y1), (x2, y2)])
    t = line.project(end)
    foot = line.interpolate(t)
    ex, ey = (x2 - x1) / ln, (y2 - y1) / ln
    nx, ny = outward * ey, -outward * ex
    inside = Point(foot.x - NEIGHBOUR_OFFSET_FT * nx, foot.y - NEIGHBOUR_OFFSET_FT * ny)
    if end.distance(foot) > 0:
        path = LineString([(end.x, end.y), (foot.x, foot.y)])
        for j in lot_tree.query(path):
            g = lot_geoms[j]
            if g.contains(inside):
                continue
            x = path.intersection(g)
            if x.is_empty:
                continue
            if lot_barrier is not None and lot_barrier[j]:
                return None
            if lot_private[j] and x.length > WIDE_ROAD_CROSS_MIN_FT:
                return None
    runs = _street_touch(x1, y1, x2, y2, outward, lot_tree, lot_geoms,
                         _Closed(lot_private, lot_barrier), ways)
    for a, b, on_street in runs:
        if a - STREET_TOUCH_STEP_FT <= t <= b + STREET_TOUCH_STEP_FT and on_street:
            a, b = max(a, t - STREET_END_HALF_ROW_FT), min(b, t + STREET_END_HALF_ROW_FT)
            return (a, b) if b - a >= STREET_ACROSS_MIN_FT else None
    return None


class _PastStrips(_Closed):
    """`_Closed`, and a strip (`_thin`) open: the street may lie behind it
    (`_open_ground`)."""

    def __init__(self, private, barrier, geoms) -> None:
        super().__init__(private, barrier)
        self.geoms = geoms

    def __getitem__(self, j: int) -> bool:
        return super().__getitem__(j) and not _thin(self.geoms[j])


class Ground:
    """What tells public ground that is no unbuilt street from ground that may
    be one (FOLLOWUPS 534): ``owned``, the pieces of private parcels the lot
    file does not hold (`lost_parts`); ``tracks``, the railroads and light rail;
    ``open_land``, Metro's parks, trails and other conservation land;
    ``streets``, the named streets' centrelines (`IN_LINE_REACH_FT`); ``rail``,
    the lots `GROUND_READ_PATH` reads as the railroad's, ``street`` the ones it
    leaves a street's, ``piece`` the ones it reads a short run of street land
    beside, ``path`` the ones it reads a public footpath beside; ``names``, the street name on each of the ground centrelines
    `_open_ground` is given."""

    def __init__(self, owned=(), tracks=(), open_land=(), streets=(), rail=frozenset(), names=(),
                 street=frozenset(), piece=frozenset(), path=frozenset()) -> None:
        from shapely.strtree import STRtree

        self.owned, self.tracks, self.open_land, self.streets = (
            (list(g), STRtree(list(g))) for g in (owned, tracks, open_land, streets)
        )
        self.rail, self.names, self.street, self.piece, self.path = rail, names, street, piece, path

    def same_street(self, i: int, j: int) -> bool:
        """Whether two ground centrelines carry one street's name."""
        a, b = (str(self.names[k] or "").strip() for k in (i, j)) if len(self.names) else ("", "")
        return bool(a) and a == b

    def in_line(self, x: float, y: float, ex: float, ey: float, half: float,
                reach: float = IN_LINE_REACH_FT) -> bool:
        """Whether a named street within ``reach`` lines up with the strip
        ``half`` long either way from ``(x, y)`` along ``(ex, ey)``."""
        from shapely.geometry import Point

        geoms, tree = self.streets
        most = math.sin(math.radians(IN_LINE_TOL_DEG))
        for j in tree.query(Point(x, y), predicate="dwithin", distance=reach + half):
            coords = list(geoms[j].coords)
            for (ax, ay), (bx, by) in zip(coords[:-1], coords[1:]):
                ln = math.hypot(bx - ax, by - ay)
                if ln < 1.0 or abs((bx - ax) * ey - (by - ay) * ex) > most * ln:
                    continue
                near = min((math.hypot(px - x, py - y), px, py) for px, py in ((ax, ay), (bx, by)))
                if abs((near[1] - x) * ey - (near[2] - y) * ex) <= IN_LINE_OFF_FT:
                    return True
        return False


def lost_parts(path: Path) -> list:
    """The pieces of private parcels the lot file leaves out: s1 keeps the
    largest polygon of a parcel drawn as several, and the rest then read as
    ground nobody owns (32E08AD00400: 32E08AD00100's second piece; a power
    company's corridor, a golf course and a school's field the same way)."""
    import re

    import shapely
    from shapely.geometry import shape

    out = []
    for f in load_geojson_features(path):
        g = f.get("geometry") or {}
        tlid = str((f.get("properties") or {}).get("TLID") or "")
        if g.get("type") != "MultiPolygon" or not tlid.strip() or re.search(NOT_A_TAXLOT_RE, tlid):
            continue
        parts = [p for p in shapely.get_parts(shapely.make_valid(shape(g))) if p.geom_type == "Polygon" and p.area > 0]
        if len(parts) > 1:
            big = max(range(len(parts)), key=lambda i: parts[i].area)
            out.extend(p for i, p in enumerate(parts) if i != big)
    return out


def load_ground(raw: Path, streets, names=(), read: Path | None = None) -> Ground:
    """`Ground` from the raw files of the run and the named ``streets``. A file
    that is absent tells nothing apart: its ground stays what it was."""
    import csv

    from shapely.geometry import shape

    lots, osm, orca = (raw / f"{k}.geojson" for k in ("taxlots", RAIL_KEY, ORCA_KEY))
    with (read or GROUND_READ_PATH).open(encoding="utf-8", newline="") as fh:
        by_hand = {r["tlid"].rstrip(): r["is"] for r in csv.DictReader(fh)}
    rail, street, piece, path = (frozenset(t for t, k in by_hand.items() if k == want)
                                 for want in ("rail", "unbuilt", "piece", "path"))
    tracks = load_rail(osm, ("rail", "light_rail"))
    land = [shape(f["geometry"]) for f in load_geojson_features(orca) if f.get("geometry")] if orca.exists() else []
    return Ground(lost_parts(lots) if lots.exists() else (), () if tracks is None else tracks, land, streets, rail, names,
                  street, piece, path)


def _is_jog(a: float, b: float, at, depths: list, private, own: tuple[bool, bool], in_row=None) -> bool:
    """Whether the run ``a`` to ``b`` is a jog in the street line it meets
    (`JOG_RUN_MAX_FT`): somebody's land lies past its far end as deep out of
    the line as the ground beside it is open (`JOG_DEPTH_FT` at most), so the
    ground goes nowhere but along that street. Beyond `STREET_ACROSS_MIN_FT`
    what lies there may be the street's own land too (``in_row(p)``,
    `JOG_ROW_FT`: 1S104BD01200, Murray Blvd at a slant). Arguments as
    `_what_ground`."""
    if b - a > JOG_RUN_MAX_FT or own[0] == own[1]:
        return False
    past = b + NEIGHBOUR_OFFSET_FT * 2 if own[0] else a - NEIGHBOUR_OFFSET_FT * 2
    deep = min(JOG_DEPTH_FT, max(depths))
    steps = max(2, int(deep // 5))
    for i in range(steps):
        d = NEIGHBOUR_OFFSET_FT + i * (deep - 2 * NEIGHBOUR_OFFSET_FT) / (steps - 1)
        p = at(past, d)
        if not private(p) and (d <= STREET_ACROSS_MIN_FT or in_row is None or not in_row(p)):
            return False
    return True


def _track_in(a: float, b: float, at, depths: list, known: Ground) -> bool:
    """Whether a railroad runs along in the ground open beside the run.
    Arguments as `_what_ground`."""
    from shapely.geometry import LineString

    _geoms, tree = known.tracks
    rays = [LineString([at(a + s * (b - a), 0.0), at(a + s * (b - a), min(d, OPEN_GROUND_REACH_FT))])
            for s, d in zip(ALLEY_SAMPLES, depths)]
    return sum(bool(len(tree.query(r, predicate="intersects"))) for r in rays) >= ALLEY_SAMPLES_MIN_HIT


def _enters(a: float, b: float, at, depths: list, ground_tree, ground_geoms) -> bool:
    """Whether a public street's centreline is drawn into the ground open
    beside the run (`GROUND_ENTERED_MIN_FT`), as deep as its middle ray went.
    Arguments as `_what_ground`."""
    from shapely.geometry import Polygon

    deep = min(sorted(depths)[len(depths) // 2], OPEN_GROUND_REACH_FT)
    room = Polygon([at(a, 0.0), at(b, 0.0), at(b, deep), at(a, deep)])
    return any(room.intersection(ground_geoms[j]).length >= GROUND_ENTERED_MIN_FT
               for j in ground_tree.query(room, predicate="intersects"))


def _what_ground(a: float, b: float, at, along: tuple[float, float],
                 depths: list, private, known: Ground, own: tuple[bool, bool], tlid: str,
                 in_row=None) -> str | None:
    """What the public ground beside the run ``a`` to ``b`` of a lot line is
    where no built street is seen on it: ``unbuilt``, a street's land for all
    the records say; ``jog``, more of the street the lot already fronts;
    ``alley``, a strip of an alley's or a walkway's width (`ALLEY_STRIP_MAX_FT`);
    ``either``, such a strip that lines up with a named street or widens at one
    end, so an alley or a street's part, the records silent on which (FOLLOWUPS
    572);
    None, a railroad's or a trail's land, no street and no way in.

    ``at(t, d)`` is the point ``t`` along the line and ``d`` out of it,
    ``depths`` how far out the ground is open at each of `ALLEY_SAMPLES`,
    ``private(p)`` whether ``p`` is on somebody's land, ``own`` whether the
    run's start and end are on a street line of the lot."""
    ln = b - a
    if _is_jog(a, b, at, depths, private, own, in_row):
        return "jog"
    least, most = min(depths), max(depths)
    wide = min(sorted(depths)[len(depths) // 2], OPEN_GROUND_REACH_FT)
    mid = at((a + b) / 2, wide / 2)
    lined = known.in_line(mid.x, mid.y, *along, ln / 2)
    if most <= ALLEY_STRIP_MAX_FT and most - least <= 2.0 and ln >= 2 * most:
        return "unbuilt" if tlid.rstrip() in known.street else "either" if lined else "alley"
    # Even but at one end, where it widens into the street it opens on: the next
    # lot's alley is this one's too (1S2E04BA -00500 beside -00400).
    if (wide <= ALLEY_STRIP_MAX_FT and ln >= 2 * wide and tlid.rstrip() not in known.street
            and sum(abs(d - wide) <= 1.0 for d in depths) >= len(depths) - 1):
        return "either"
    lined = known.in_line(mid.x, mid.y, *along, ln / 2, RAIL_LINE_REACH_FT)
    if not lined and _track_in(a, b, at, depths, known):
        return "unbuilt" if tlid.rstrip() in known.street else None
    _geoms, tree = known.open_land
    if not lined and sum(bool(len(tree.query(at(a + s * ln, 2 * NEIGHBOUR_OFFSET_FT), predicate="intersects")))
                         for s in ALLEY_SAMPLES) >= ALLEY_SAMPLES_MIN_HIT:
        return None
    return "unbuilt"


def _open_ground(x1: float, y1: float, x2: float, y2: float, outward: float,
                 lot_tree, lot_geoms, lot_private, lot_barrier,
                 ground_tree, ground_geoms, known: Ground | None = None,
                 own: tuple = (None, None), tlid: str = "",
                 lane_only: bool = False) -> list[tuple[float, float, str]]:
    """The stretches of one lot line that no street was read on and that lie
    on public ground all the same, as ``(start_ft, end_ft, kind)``
    (FOLLOWUPS 520).

    The midpoint test asks how near a centreline is to the line's middle, the
    open-way rays how many of five cross one, and a street's end which line it
    meets nearest. A street beside part of a long line (1S2E17BA -12400: SE
    Raymond St along 200 of 507 ft), a turning circle (1S211AB07900: 210th
    Ave) and a street whose centreline is drawn on into the lot pass all
    three by. So the line is walked as `_street_touch` walks a street line,
    and a run of `STREET_ACROSS_MIN_FT` or more with no private land, river or
    railroad for that depth square out of it (the middle one of five rays) is
    a street's. Less depth will do on ground the county draws as street
    (`STREET_PARCEL_MIN_FT`), and there a shorter run too where every street
    line of the lot is a private lane's (``lane_only``, `STREET_PARCEL_RUN_FT`)
    or a person read the piece (`GROUND_READ_PATH`):

    * ``street`` -- a public street's centreline (``ground_geoms``: no alley,
      drive, ramp or unconfirmed line) is within `OPEN_GROUND_REACH_FT` of the
      run, about square out of it (`OPEN_GROUND_SQUARE_COS`), nothing private
      between;
    * ``unbuilt`` -- none is: public ground with no built street seen on it.
      With ``known`` it is ``street`` too where one is drawn into the ground
      (`_enters`), and is asked what else it may be (`_what_ground`):
      ``jog``, ``alley`` or ``either``, or a railroad's or trail's and no run
      at all;
    * ``path`` -- any of these but a jog, on a lot `GROUND_READ_PATH` reads a
      public footpath beside.
      ``own`` holds the lot's street line that meets this line's start and the
      one at its end, each or None. The street seen from a jog is often the
      very one it steps (1S2E11AC -01300: SE 136th): that is a jog too.

    * ``strip`` -- any of these where another owner's strip (`_thin`) lies
      between the line and the ground on most of the run (`STRIP_MIN_FT` of
      the two feet outside it, as `_strip_mid`; FOLLOWUPS 591). The lot does
      not touch that street (rulings.yaml
      2026-12-23-strip-between-lot-and-street), and is read with the line and
      without it. 1S2E15AB -01600: a 3 ft lot of the city's across the whole
      end of SE 116th. 1S2E14CA -00200: the same at the end of 131st Ave.
    """
    from shapely.geometry import LineString, Point
    from shapely.ops import nearest_points

    ln = math.hypot(x2 - x1, y2 - y1)
    short = lane_only or (known is not None and tlid.rstrip() in known.piece)
    least_run = STREET_PARCEL_RUN_FT if short else STREET_ACROSS_MIN_FT
    if ln < least_run:
        return []
    ex, ey = (x2 - x1) / ln, (y2 - y1) / ln
    nx, ny = outward * ey, -outward * ex
    closed = _PastStrips(lot_private, lot_barrier, lot_geoms)
    out: list[tuple[float, float, str]] = []
    for a, b, on in _street_touch(x1, y1, x2, y2, outward, lot_tree, lot_geoms, closed, (ground_tree,)):
        if not on or b - a < least_run:
            continue
        depths, best, strip, drawn = [], None, 0, 0
        for s in ALLEY_SAMPLES:
            at = a + s * (b - a)
            p = Point(x1 + at * ex, y1 + at * ey)
            inside = Point(p.x - NEIGHBOUR_OFFSET_FT * nx, p.y - NEIGHBOUR_OFFSET_FT * ny)

            def stopped(path) -> float:
                """How far along ``path`` the first private land it crosses,
                or river or railroad, stands."""
                least = math.inf
                for j in lot_tree.query(path):
                    g = lot_geoms[j]
                    if not (lot_private[j] or (lot_barrier is not None and lot_barrier[j])) or g.contains(inside):
                        continue
                    x = path.intersection(g)
                    if x.is_empty or (lot_private[j] and x.length <= WIDE_ROAD_CROSS_MIN_FT):
                        continue
                    least = min(least, x.distance(p))
                if known is not None:
                    geoms, tree = known.owned
                    for j in tree.query(path, predicate="intersects"):
                        x = path.intersection(geoms[j])
                        if x.length > WIDE_ROAD_CROSS_MIN_FT:
                            least = min(least, x.distance(p))
                return least

            depths.append(stopped(LineString([p, (p.x + OPEN_GROUND_REACH_FT * nx, p.y + OPEN_GROUND_REACH_FT * ny)])))
            out_2ft = Point(p.x + NEIGHBOUR_OFFSET_FT * nx, p.y + NEIGHBOUR_OFFSET_FT * ny)
            off = LineString([inside, out_2ft])
            strip += any(lot_private[j] and _thin(lot_geoms[j]) and not lot_geoms[j].contains(inside)
                         and off.intersection(lot_geoms[j]).length >= STRIP_MIN_FT
                         for j in lot_tree.query(off, predicate="intersects"))
            drawn += any(not lot_private[j] and (lot_barrier is None or not lot_barrier[j])
                         for j in lot_tree.query(out_2ft, predicate="within"))
            for j in ground_tree.query(p, predicate="dwithin", distance=OPEN_GROUND_REACH_FT):
                q = nearest_points(p, ground_geoms[j])[1]
                d = p.distance(q)
                square = 1.0 if d < 1.0 else ((q.x - p.x) * nx + (q.y - p.y) * ny) / d
                if square < OPEN_GROUND_ROUND_COS or (best is not None and best[0] <= d):
                    continue
                if d < 1.0 or stopped(LineString([p, q])) == math.inf:
                    best = (d, square, int(j))
        parcel = drawn >= ALLEY_SAMPLES_MIN_HIT
        if b - a < STREET_ACROSS_MIN_FT and not parcel:
            continue
        if sorted(depths)[len(depths) // 2] < (STREET_PARCEL_MIN_FT if parcel
                                               else STREET_ACROSS_MIN_FT - TAXLOT_OFF_FT):
            continue
        kind = "street" if best is not None and best[1] >= OPEN_GROUND_SQUARE_COS else "unbuilt"
        if known is not None:
            def private(p) -> bool:
                return any(lot_private[j] for j in lot_tree.query(p, predicate="within")) or bool(
                    len(known.owned[1].query(p, predicate="within")))

            def at_ft(t: float, d: float):
                return Point(x1 + t * ex + d * nx, y1 + t * ey + d * ny)

            meets = (own[0] if a <= STREET_TOUCH_STEP_FT else None,
                     own[1] if b >= ln - STREET_TOUCH_STEP_FT else None)
            line, row = meets[0] or meets[1], None
            if line is not None:
                mid = Point((line[0] + line[2]) / 2, (line[1] + line[3]) / 2)
                way = ground_geoms[int(ground_tree.nearest(mid))]
                far = at_ft(b, 0.0) if meets[0] is not None else at_ft(a, 0.0)
                row = max(way.distance(mid), way.distance(far)) + JOG_ROW_FT

            def in_row(p) -> bool:
                """Whether ``p`` is on the lot's own street's land, and that
                land does not run on away from the street there."""
                if row is None or not 0.0 < (off := way.distance(p)) <= row:
                    return False
                n, k = nearest_points(way, p)[0], STREET_ACROSS_MIN_FT / off
                back = Point(p.x + (p.x - n.x) * k, p.y + (p.y - n.y) * k)
                return way.distance(back) <= row or private(back)

            if tlid.rstrip() in known.rail and _track_in(a, b, at_ft, depths, known):
                continue  # read by hand, whatever street is seen past the track
            if kind == "unbuilt":
                kind = _what_ground(a, b, at_ft, (ex, ey), depths, private, known,
                                    (meets[0] is not None, meets[1] is not None), tlid, in_row)
                if kind in ("unbuilt", "either") and _enters(a, b, at_ft, depths, ground_tree, ground_geoms):
                    kind = "street"
            elif line is not None and _is_jog(a, b, at_ft, depths, private,
                                              (meets[0] is not None, meets[1] is not None), in_row):
                if known.same_street(int(ground_tree.nearest(mid)), best[2]):
                    kind = "jog"
            if tlid.rstrip() in known.path and kind != "jog":
                kind = "path"
            if kind is None:
                continue
        out.append((a, b, "strip" if strip >= ALLEY_SAMPLES_MIN_HIT else kind))
    return out


def _strip_width(piece, outward: float, lot_tree, lot_geoms, lot_private) -> float:
    """How wide the strip beside ``piece`` is across its middle, the lots of
    the file alone."""
    from shapely.geometry import LineString, Point

    x1, y1, x2, y2, ln = piece[:5]
    x, y = (x1 + x2) / 2, (y1 + y2) / 2
    nx, ny = outward * (y2 - y1) / ln, -outward * (x2 - x1) / ln
    p = Point(x, y)
    ray = LineString([(x + nx, y + ny), (x + OPEN_GROUND_REACH_FT * nx, y + OPEN_GROUND_REACH_FT * ny)])
    return round(min((ray.intersection(lot_geoms[j]).distance(p) for j in lot_tree.query(ray, predicate="intersects")
                      if lot_private[j]), default=ALLEY_STRIP_MAX_FT), 1)


def _split_at(parts: list, span: tuple[float, float], keep_outside: bool) -> list:
    """`_street_touch` runs ``parts`` cut again at ``span``'s ends, as
    ``(start_ft, end_ft, on_street, public)``: a run inside the span is the
    public street's (``public`` where it is on the street at all); outside
    it a run keeps what it was where ``keep_outside`` (the line was already
    a street line by its midpoint), else it is the side line beside the
    street's end. Pieces under half a foot join the piece before."""
    a, b = span
    out: list[list] = []
    for t0, t1, s in parts:
        for c0, c1, inside in ((t0, min(t1, a), False), (max(t0, a), min(t1, b), True),
                               (max(t0, b), t1, False)):
            if c1 - c0 <= 0:
                continue
            on = s if (inside or keep_outside) else False
            piece = [c0, c1, on, inside and on]
            if out and (c1 - c0 < STREET_TOUCH_STEP_FT / 2 or out[-1][2:] == piece[2:]):
                out[-1][1] = c1
            else:
                out.append(piece)
    return [tuple(p) for p in out]


def load_rail(path: Path, kinds: tuple[str, ...] = ("rail",)):
    """The railroads of the OpenStreetMap extract (`RAIL_KEY`) as an array
    of lines in the working CRS, or None when the raw file is absent.
    ``railway=rail`` only, and not in a tunnel: light rail and streetcars
    run in streets, and a line underground is in nobody's way. `load_ground`
    asks for both ``kinds``: a strip of ground beside no built street with
    light rail along it is the light rail's."""
    import numpy as np
    from shapely.geometry import shape

    if not path.exists():
        return None
    lines = []
    for f in load_geojson_features(path):
        p = f.get("properties") or {}
        g = f.get("geometry")
        if p.get("railway") not in kinds or not g or p.get("tunnel") not in (None, "", "no"):
            continue
        if g.get("type") not in ("LineString", "MultiLineString"):
            continue
        geom = shape(g)
        if not geom.is_empty:
            lines.append(geom)
    return np.array(lines, dtype=object)


def dead_ends(street_geoms) -> list:
    """Where the streets end: every centreline endpoint, snapped to the foot,
    that exactly one segment touches, as shapely Points.

    The second half of Happy Valley's definition of a cul-de-sac -- "the
    other end permanently terminated and provided with a vehicular
    turnaround" (HVMC 16.12) -- read off the street file. The centreline of
    a cul-de-sac runs into the bulb and stops; the centreline through a
    knuckle keeps going. Alleys are not passed in: an alley's dead end is
    not a street's. Of the 20,808 dead ends in the two counties' non-alley
    centrelines on 2026-09-15, 7 lie within 5 ft of another node and 13
    on the body of another line -- a gap in the network, not an end -- so
    the file is clean enough to read this way without snapping further.
    """
    from collections import Counter

    import shapely
    from shapely.geometry import Point

    seen: Counter = Counter()
    for g in street_geoms:
        if g is None or g.is_empty:
            continue
        parts = shapely.get_parts(g) if g.geom_type != "LineString" else [g]
        for part in parts:
            c = part.coords
            seen[(round(c[0][0]), round(c[0][1]))] += 1
            seen[(round(c[-1][0]), round(c[-1][1]))] += 1
    return [Point(k) for k, v in seen.items() if v == 1]


def fronts_cul_de_sac(edges, dead_tree, dead_points) -> bool:
    """Whether this lot's front lot line lies on the outer radius of a
    cul-de-sac bulb: a chain of its street-facing chords reads as such a
    circle (`lotdims.bulb_circles`) AND a street ends inside that circle.

    Both halves are required. The circle alone is a knuckle in a winding
    street as often as a bulb -- 3,343 of the 11,594 lots with such an arc
    in the run that shipped on 2026-09-15 had no street ending within it
    (the prototype, on 11,684, found the nearest a median 281 ft away) --
    and the dead end alone is every lot along a stub street. Where the two
    agree, the street ends inside the very circle the lot line is surveyed
    on, which is a turnaround by construction: 8,251 lots, and on the
    prototype's 8,280 the dead end sat within 10 ft of the fitted centre on
    3,635 and within 30 ft on 6,537, the rest being centrelines drawn to
    the throat of the bulb rather than its middle.

    False where nothing is known, which is the conservative side: the
    cul-de-sac frontage row is looser than the interior one, so a lot not
    proven to be on a bulb is held to the interior number.
    """
    if dead_tree is None or not dead_points:
        return False
    from shapely.geometry import Point

    for cx, cy, r in bulb_circles(edges):
        centre = Point(cx, cy)
        k = dead_tree.nearest(centre)
        if k is not None and centre.distance(dead_points[k]) <= r:
            return True
    return False


def classify_lot(geom, street_tree, street_geoms, threshold_ft: float,
                 simplify_tol: float, *, alley_tree=None, alley_geoms=None,
                 lot_tree=None, lot_geoms=None, lot_private=None,
                 way_tree=None, way_geoms=None, lot_barrier=None,
                 street_limited=None, street_plain=None, way_limited=None,
                 rail_tree=None, rail_geoms=None, end_tree=None, end_points=None,
                 end_bearings=None, ground_tree=None, ground_geoms=None,
                 unbuilt: bool = False, known: Ground | None = None, tlid: str = "") -> dict:
    """Classify one lot polygon. Returns dict of edge/tier attributes.

    ``alley_tree``/``alley_geoms`` hold the alley centerlines separately from
    the streets. An edge near an alley and near no street classes ``A``; an
    edge near both is a street edge, because the street is the one the code
    cares about. Pass neither and every segment given is a street, which is
    how the two cities whose code says an alley is a street are run.

    ``lot_tree``/``lot_geoms``/``lot_private`` hold every polygon of the
    taxlot file (s1, not s3: the neighbours and the right-of-way included)
    and which of them are private land. Given, an ``A`` edge must have the
    alley actually across it (`_alley_width`) or it is not an alley edge at
    all -- it is whatever the bearing test makes of it -- and the narrowest
    alley across the lot's alley edges is returned as ``alley_width_ft``.
    Not given, the centreline alone decides, as it did until 2026-09-13,
    and the width is None.

    ``way_tree``/``way_geoms`` hold the public street centrelines (no alley,
    private road or drive) and ``lot_barrier`` which fabric polygons are a
    river, rail or water. Given with the fabric, an edge the midpoint test
    misses and no alley claims is a street edge when the right-of-way is open
    across it to one of those centrelines (`_open_way`): a lot line on a road
    too wide for the 50 ft test. On a lot the midpoint test found
    landlocked only a plain public street counts (``street``): a freeway's,
    a ramp's or a railroad's way leaves it tier D (FOLLOWUPS 201 open 2,
    2026-12-05). Not given, the midpoint test alone decides, as it did until
    2026-11-18.

    ``street_limited``/``street_plain`` (parallel to ``street_geoms``) and
    ``way_limited`` (parallel to ``way_geoms``) say which centrelines are a
    freeway's or a ramp's (`limited_kind`) and which are ways a lot can
    front (not those, not a drive); ``rail_tree``/``rail_geoms`` hold the
    railroads. Given, each street edge is asked what its way is
    (``way_kinds``, parallel to ``edges``): None for a street, else one of
    `LIMITED_KINDS` -- the only centrelines within the threshold are a
    freeway's or a ramp's and no street is open across the line, or the
    open-way test passed only by counting a freeway or by crossing a
    railroad (`_open_way_kind`). Such an edge stays ``F`` here: whether it
    is a street lot line is the code's question, and FLATS reads the lot
    without it as well (`limited_readings`). Not given, ``way_kinds`` is
    None on every edge.

    ``end_tree``/``end_points`` hold where the public streets end
    (`public_dead_ends`) and ``end_bearings`` (parallel) the bearing of each
    street's last stretch. Given with the fabric, a public street whose end
    lies within the threshold of the lot and meets it over open ground makes
    the stretch of line it opens onto a street line (`_street_end_span`,
    dead-end-frontage 2026-12-05): the midpoint test misses a street end
    that meets a long line off its middle, and the open-way rays, cast
    square out of the line, run alongside a street that ends on it and never
    cross it. The same end meeting a line only a private road or drive made
    a street line makes that stretch the public street's. And such a line
    with the right-of-way open across it to a public street too wide for the
    midpoint test (`_open_way_kind`) is the public street's along its
    length. Those stretches come back marked ``public_way`` (parallel to
    ``edges``), and `street_kinds` reads them as a public street whatever
    drive runs nearer.

    ``ground_tree``/``ground_geoms`` hold the public streets' centrelines that
    are no ramp's and no unconfirmed line's. Given with the fabric, a line of
    a lot on some street, that no test above gave a street or an alley, is a
    street line where a street's land lies along it (`_open_ground`,
    FOLLOWUPS 520), marked ``public_way``; ``open_ground`` (parallel to
    ``edges``) says ``street`` or ``unbuilt`` there. Ground with no built
    street seen on it is read so only with ``unbuilt``: whether it is a street
    is the code's question, and FLATS screens such a lot both ways
    (`flats.ingest.missed_streets`). With ``known`` (and ``tlid``, the lot's
    own) ground that is no street of its own is told apart (`_what_ground`,
    FOLLOWUPS 534): a ``jog`` is a street line that gives the lot no second
    street, an ``alley`` an alley line no drive is known to run on, and a
    railroad's or trail's strip leaves the line as it was.
    """
    import shapely
    from shapely.geometry import LineString, Point

    simplified = geom.simplify(simplify_tol, preserve_topology=True)
    ring = list(simplified.exterior.coords)
    # The edge's right-hand normal points out of a counter-clockwise ring
    # and into a clockwise one; `_alley_width` casts its rays outward.
    outward = 1.0 if shapely.is_ccw(simplified.exterior) else -1.0
    edges = []  # (x1, y1, x2, y2, length, bearing)
    for (x1, y1), (x2, y2) in zip(ring[:-1], ring[1:]):
        ln = math.hypot(x2 - x1, y2 - y1)
        if ln < 1.0:
            continue
        edges.append((x1, y1, x2, y2, ln, bearing_deg(x1, y1, x2, y2)))
    none = {"tier": "D", "tier_why": "", "edges": [], "front_bearings": [], "frontage_ft": 0.0,
            "alley_width_ft": None, "alley_edges_demoted": 0,
            "neighbour_samples": [], "street_rays": [], "alley_cover": []}
    if not edges:
        return none

    # Frontage test: midpoint distance to nearest street centerline, and
    # failing that to the nearest alley -- which, where the taxlot fabric
    # is given, must then actually lie across the edge.
    front_flags = []
    alley_flags = []
    alley_widths = []
    dists = []
    way_kinds: list = []
    demoted = 0
    for x1, y1, x2, y2, ln, _b in edges:
        mid = Point((x1 + x2) / 2, (y1 + y2) / 2)
        nearest_idx = street_tree.nearest(mid)
        dist = mid.distance(street_geoms[nearest_idx])
        is_front = dist <= threshold_ft
        front_flags.append(is_front)
        # A street edge by the midpoint test whose only centrelines within
        # reach are a freeway's or a ramp's (with or without a drive beside
        # them): no way a lot fronts made it one.
        kind = None
        if is_front and street_limited is not None and street_plain is not None                 and not street_plain[nearest_idx]:
            near = [int(k) for k in street_tree.query(mid, predicate="dwithin", distance=threshold_ft)]
            if not any(street_plain[k] for k in near):
                for k in near:
                    kind = _stricter(kind, street_limited[k])
                if kind is not None and len({street_limited[k] for k in near}) > 1:
                    kind = _stricter(kind, "limited")  # a drive or another kind beside it
        way_kinds.append(kind)
        is_alley = False
        width = None
        if not is_front and alley_tree is not None and len(alley_geoms):
            a_idx = alley_tree.nearest(mid)
            is_alley = mid.distance(alley_geoms[a_idx]) <= threshold_ft
            if is_alley and lot_tree is not None:
                width = _alley_width(x1, y1, x2, y2, outward, lot_tree, lot_geoms,
                                     lot_private, alley_tree, alley_geoms)
                if width is None:
                    is_alley = False
                    demoted += 1
        dists.append(dist)
        alley_flags.append(is_alley)
        alley_widths.append(width)

    # A road too wide for the midpoint test (FOLLOWUPS 201 item 5): an edge
    # no street or alley claimed is a street edge where the right-of-way is
    # open across it to a public street. On a lot the midpoint test already
    # put on a public way it adds the corner's second street, the through
    # lot's other one. On a lot it found landlocked (FOLLOWUPS 201 open 2,
    # 2026-12-05) only a plain public street counts: a freeway's, a ramp's
    # or a drive's way across the open ground leaves the lot tier D, so a
    # lot with no street but a limited way is never given one.
    if way_tree is not None and lot_tree is not None:
        on_way = any(front_flags) or any(alley_flags)
        for k, ((x1, y1, x2, y2, ln, _b), dist) in enumerate(zip(edges, dists)):
            if front_flags[k] or alley_flags[k] or dist > WIDE_ROAD_RAY_FT + ln / 2:
                continue
            got = _open_way_kind(x1, y1, x2, y2, outward, lot_tree, lot_geoms,
                                 lot_private, lot_barrier, way_tree, way_geoms,
                                 way_limited, rail_tree, rail_geoms)
            if not on_way and got != "street":
                continue
            front_flags[k] = got is not None
            way_kinds[k] = None if got == "street" else got
    # A midpoint street edge only a freeway or ramp made (above) is a
    # street's after all where the right-of-way is open across it to one --
    # the foot of a ramp, where its centreline ends short of the street's.
    if way_tree is not None and lot_tree is not None and way_limited is not None:
        for k, (x1, y1, x2, y2, _ln, _b) in enumerate(edges):
            if way_kinds[k] is None or not front_flags[k] or dists[k] > threshold_ft:
                continue
            got = _open_way_kind(x1, y1, x2, y2, outward, lot_tree, lot_geoms,
                                 lot_private, lot_barrier, way_tree, way_geoms,
                                 way_limited, rail_tree, rail_geoms)
            way_kinds[k] = None if got == "street" else _stricter(way_kinds[k], got)

    # A public street's end that meets the lot (dead-end-frontage,
    # 2026-12-05). The midpoint test misses an end that meets a long line
    # off its middle (1S2E08DB -01100: SE 77th Ave ends on the north line's
    # east 25 ft, 62 ft from its midpoint), and the open-way rays run
    # alongside such a street and never cross it. Each public dead end
    # within the threshold of the lot is followed to its foot on the lot's
    # nearest line (both lines at a shared corner); a nearest line the
    # midpoint test already gave a public street is left to `_street_touch`,
    # which cuts it where the street is, and an alley line to the alley. Where the end reaches the foot over open ground,
    # the run of the line around the foot with the street across it is a
    # street line (`_street_end_span`). A line only a private road or drive
    # made a street line takes the public street's span the same way, and
    # takes the whole open way when a public street too wide for the
    # midpoint test lies open across it (`_open_way_kind`): the drive nearer
    # the line does not hide the street.
    public: dict[int, tuple[float, float]] = {}
    if lot_tree is not None and (end_tree is not None or way_tree is not None):
        drive_only = [False] * len(edges)
        if street_plain is not None:
            for k, (x1, y1, x2, y2, _ln, _b) in enumerate(edges):
                if not front_flags[k] or way_kinds[k] is not None or dists[k] > threshold_ft:
                    continue
                mid = Point((x1 + x2) / 2, (y1 + y2) / 2)
                near = street_tree.query(mid, predicate="dwithin", distance=threshold_ft)
                drive_only[k] = not any(street_plain[int(j)] for j in near)
        if way_tree is not None:
            for k, (x1, y1, x2, y2, ln, _b) in enumerate(edges):
                if not drive_only[k]:
                    continue
                got = _open_way_kind(x1, y1, x2, y2, outward, lot_tree, lot_geoms,
                                     lot_private, lot_barrier, way_tree, way_geoms,
                                     way_limited, rail_tree, rail_geoms)
                if got == "street":
                    public[k] = (0.0, ln)
        if end_tree is not None and end_points:
            lines = [LineString([(e[0], e[1]), (e[2], e[3])]) for e in edges]
            deep = geom.buffer(-NEIGHBOUR_OFFSET_FT)
            for i in end_tree.query(geom, predicate="dwithin", distance=threshold_ft):
                end = end_points[int(i)]
                if deep.contains(end):
                    continue  # a centreline drawn into the lot is no street the lot abuts
                ds = [line.distance(end) for line in lines]
                least = min(ds)
                nearest = [k for k, d in enumerate(ds) if d <= least + STREET_END_TIE_FT]
                along = end_bearings[int(i)] if end_bearings is not None else None
                for k in nearest:
                    if (front_flags[k] and not drive_only[k]) or alley_flags[k]:
                        continue  # the street's already (`_street_touch` cuts it), or the alley's
                    if along is not None and bearing_delta(edges[k][5], along) <= PARALLEL_TOL_DEG:
                        continue  # a line running beside the street's end, not one it meets
                    x1, y1, x2, y2, ln, _b = edges[k]
                    span = _street_end_span(x1, y1, x2, y2, outward, end, lot_tree, lot_geoms,
                                            lot_private, lot_barrier, (way_tree,))
                    if span is None:
                        continue
                    a, b = public.get(k, span)
                    public[k] = (min(a, span[0]), max(b, span[1]))
    first_front = list(front_flags)
    for k in public:
        front_flags[k] = True
        way_kinds[k] = None

    # A lot with an alley and no street: the alley is its frontage, as it
    # was before alleys were told apart. Demoting it would make the lot
    # landlocked, which a lot on a public way is not.
    if not any(front_flags) and any(alley_flags):
        front_flags, alley_flags = alley_flags, [False] * len(edges)
        way_kinds = [None] * len(edges)

    # A street line is a street line only where the street is (FOLLOWUPS
    # 172, `_street_touch`): with the fabric in hand each one is cut where it
    # stops abutting the street and starts abutting a neighbour, and the
    # neighbour stretch is an ordinary lot line -- a side, whatever its
    # bearing: it is neither the front nor the line opposite it (Portland
    # 33.910 "Lot line, side": "any lot line which is not a front or rear lot
    # line"). The frontage, the street bearings, the street's rays and the
    # neighbour samples below are all read off the cut edges. A line the
    # street runs the whole of is left exactly as it was.
    # No street line of a public street: a private lane is all that was read
    # (`_open_ground`).
    lane_only = (street_plain is not None and lot_tree is not None and any(front_flags)
                 and (end_tree is not None or way_tree is not None)
                 and all(drive_only[k] and k not in public for k, f in enumerate(front_flags) if f))
    beside = [False] * len(edges)
    public_way = [False] * len(edges)
    open_ground: list = [None] * len(edges)
    if lot_tree is not None and any(front_flags):
        ways = (street_tree, alley_tree)
        cut, cut_front, cut_alley, cut_width, cut_beside, cut_kind = [], [], [], [], [], []
        cut_public = []
        for k, (e, is_front, is_alley, width, kind) in enumerate(zip(
            edges, front_flags, alley_flags, alley_widths, way_kinds
        )):
            x1, y1, x2, y2, ln, b = e
            parts = (
                _street_touch(x1, y1, x2, y2, outward, lot_tree, lot_geoms, lot_private, ways)
                if is_front else [(0.0, ln, True)]
            )
            parts = (
                _split_at(parts, public[k], keep_outside=first_front[k]) if k in public
                else [(t0, t1, s, False) for t0, t1, s in parts]
            )
            if len(parts) == 1:
                cut.append(e)
                cut_front.append(is_front and parts[0][2])
                cut_alley.append(is_alley)
                cut_width.append(width)
                cut_beside.append(is_front and not parts[0][2])
                cut_kind.append(None if parts[0][3] else kind)
                cut_public.append(parts[0][3])
                continue
            for t0, t1, on_street, pub in parts:
                px1, py1 = x1 + (x2 - x1) * t0 / ln, y1 + (y2 - y1) * t0 / ln
                px2, py2 = x1 + (x2 - x1) * t1 / ln, y1 + (y2 - y1) * t1 / ln
                cut.append((px1, py1, px2, py2, t1 - t0, b))
                cut_front.append(on_street)
                cut_alley.append(False)
                cut_width.append(None)
                cut_beside.append(not on_street)
                cut_kind.append(None if pub else kind)
                cut_public.append(pub)
        edges, front_flags, alley_flags, alley_widths, beside = (
            cut, cut_front, cut_alley, cut_width, cut_beside
        )
        way_kinds = cut_kind
        public_way = cut_public
        open_ground = [None] * len(edges)

    # Public ground along a line, or the part of one, that no street was found
    # on above (FOLLOWUPS 520).
    if ground_tree is not None and lot_tree is not None and any(front_flags):
        pieces = []
        n = len(edges)
        for k, (e, is_front, is_alley, width, is_beside, kind, is_public) in enumerate(zip(
            edges, front_flags, alley_flags, alley_widths, beside, way_kinds, public_way
        )):
            x1, y1, x2, y2, ln, b = e
            got = [] if is_front or is_alley else [
                g for g in _open_ground(x1, y1, x2, y2, outward, lot_tree, lot_geoms, lot_private,
                                        lot_barrier, ground_tree, ground_geoms, known,
                                        tuple(edges[i][:4] if front_flags[i] else None
                                              for i in ((k - 1) % n, (k + 1) % n)), tlid, lane_only)
                if unbuilt or g[2] == "street"
            ]
            if not got:
                pieces.append((e, is_front, is_alley, width, is_beside, kind, is_public, None))
                continue
            at = 0.0
            for t0, t1, what in [*got, (ln, ln, None)]:
                for c0, c1, on in ((at, t0, None), (t0, t1, what)):
                    if c1 - c0 < (STREET_TOUCH_STEP_FT / 2 if on is None else 0.5):
                        continue
                    piece = (x1 + (x2 - x1) * c0 / ln, y1 + (y2 - y1) * c0 / ln,
                             x1 + (x2 - x1) * c1 / ln, y1 + (y2 - y1) * c1 / ln, c1 - c0, b)
                    street, alley = on not in (None, "alley"), on == "alley"
                    wide = _strip_width(piece, outward, lot_tree, lot_geoms, lot_private) if alley else None
                    pieces.append((piece, street, alley, wide, on is None, "path" if on == "path" else None, street, on))
                at = t1
        edges, front_flags, alley_flags, alley_widths, beside, way_kinds, public_way, open_ground = (
            list(got) for got in zip(*pieces)
        )

    if not any(front_flags):
        return {**none, "alley_edges_demoted": demoted}
    alley_width = min((w for w, a in zip(alley_widths, alley_flags) if a and w is not None),
                      default=None)

    # A step in one street's line (`joined_steps`) is no second street
    # direction, on a lot regular by shape (odd shapes keep today's reading,
    # as the widths do).
    steps = frozenset() if shape_odd(geom, len(edges)) else joined_steps(edges, front_flags)
    steps |= {i for i, what in enumerate(open_ground) if what == "jog"}
    front_bearings = cluster_bearings(
        [(e[5], e[4]) for i, (e, f) in enumerate(zip(edges, front_flags)) if f and i not in steps]
    )
    frontage_ft = sum(e[4] for e, f in zip(edges, front_flags) if f)

    # Edge classes.
    classed = []
    for (x1, y1, x2, y2, ln, b), is_front, is_alley, is_beside in zip(
        edges, front_flags, alley_flags, beside
    ):
        if is_front:
            cls = "F"
        elif is_alley:
            cls = "A"
        elif is_beside:
            cls = "S"
        elif any(bearing_delta(b, fb) <= PARALLEL_TOL_DEG for fb in front_bearings):
            cls = "R"
        else:
            cls = "S"
        classed.append([round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2), cls])

    # How much of each alley edge the alley runs along (`_alley_cover`);
    # None on every other edge, and on every edge where the fabric was not
    # given -- nothing measured it, which is not the same as no alley. A strip
    # read as an alley (`_what_ground`) with no centreline in it reads 0 all
    # along: a line with an alley's yard, and no way in for a car.
    if alley_tree is None:
        from shapely.strtree import STRtree

        alley_tree, alley_geoms = STRtree([]), []
    cover = [
        _alley_cover(c[0], c[1], c[2], c[3], outward, lot_tree, lot_geoms,
                     lot_private, alley_tree, alley_geoms)
        if c[4] == "A" and lot_tree is not None else None
        for c in classed
    ]

    # Where the neighbour across each non-street edge is looked for: five
    # points along the edge, `NEIGHBOUR_OFFSET_FT` out of the lot (across
    # the alley, for an alley edge) and the same distance in. Resolved
    # against the fabric in one pass by `neighbour_zones`, not here, so the
    # lookup is one bulk query rather than a million small ones.
    samples = []
    for (x1, y1, x2, y2, ln, _b), c, width, is_beside in zip(edges, classed, alley_widths, beside):
        if c[4] == "F":
            samples.append(None)
            continue
        ex, ey = (x2 - x1) / ln, (y2 - y1) / ln
        nx, ny = outward * ey, -outward * ex
        reach = [NEIGHBOUR_OFFSET_FT + (width if c[4] == "A" and width else 0.0)] * len(ALLEY_SAMPLES)
        if is_beside:
            # What is across a strip's line is the strip, not the street behind it.
            at = [(x1 + t * (x2 - x1), y1 + t * (y2 - y1)) for t in ALLEY_SAMPLES]
            d = NEIGHBOUR_OFFSET_FT
            mids = _strip_mid(
                shapely.points([(x + d * nx, y + d * ny) for x, y in at]),
                shapely.points([(x - d * nx, y - d * ny) for x, y in at]),
                lot_tree, lot_geoms, lot_private, lambda _j: False,
            )
            reach = [mids[i] - d if i in mids else r for i, r in enumerate(reach)]
        samples.append([
            (
                round(x1 + t * (x2 - x1) + r * nx, 2),
                round(y1 + t * (y2 - y1) + r * ny, 2),
                round(x1 + t * (x2 - x1) - NEIGHBOUR_OFFSET_FT * nx, 2),
                round(y1 + t * (y2 - y1) - NEIGHBOUR_OFFSET_FT * ny, 2),
            )
            for t, r in zip(ALLEY_SAMPLES, reach)
        ])

    # Where the lot ACROSS each street edge is looked for (`street_across`):
    # the same five points along the edge, each with the outward normal its
    # ray runs along. None on every edge that is not a street edge.
    street_rays = []
    for (x1, y1, x2, y2, ln, _b), c in zip(edges, classed):
        if c[4] != "F":
            street_rays.append(None)
            continue
        ex, ey = (x2 - x1) / ln, (y2 - y1) / ln
        nx, ny = outward * ey, -outward * ex
        street_rays.append([
            (round(x1 + t * (x2 - x1), 2), round(y1 + t * (y2 - y1), 2),
             round(nx, 6), round(ny, 6))
            for t in ALLEY_SAMPLES
        ])

    # Tier.
    hull_area = geom.convex_hull.area
    convexity = geom.area / hull_area if hull_area > 0 else 0.0
    shrunk = geom.buffer(POLE_TEST_BUFFER_FT)
    parts = shapely.get_parts(shrunk) if not shrunk.is_empty else []
    pole_like = len(parts) > 1 and max((p.area for p in parts), default=0) < 0.8 * sum(
        p.area for p in parts
    )
    # Why a lot is tier C, in words a reviewer reads off the GEOM-UNREADABLE
    # flag. A lot C only for its segment count is read again as lot lines
    # (`read_as_lines`) and keeps A or B where that reading stands.
    why = []
    if convexity < CONVEXITY_IRREGULAR:
        why.append(f"concave outline (area {convexity:.2f} of its convex hull)")
    if pole_like:
        why.append("a flag lot's pole")
    if len(edges) > MAX_EDGES_REGULAR:
        if why:
            why.append(f"{len(edges)} boundary segments")
        else:
            reads, line_why, _lines = read_as_lines(classed, beside, front_bearings)
            if not reads:
                why.append(f"{len(edges)} boundary segments: {line_why}")
    irregular = bool(why)
    if irregular:
        tier = "C"
    elif len(front_bearings) >= 2:
        tier = "B"
    else:
        tier = "A"

    return {
        "tier": tier,
        "tier_why": "; ".join(why),
        "edges": classed,
        "front_bearings": [round(b, 2) for b in front_bearings[:2]],
        "frontage_ft": round(frontage_ft, 1),
        "alley_width_ft": alley_width,
        "alley_edges_demoted": demoted,
        "neighbour_samples": samples,
        "street_rays": street_rays,
        "alley_cover": cover,
        "way_kinds": [k if c[4] == "F" else None for k, c in zip(way_kinds, classed)],
        "open_ground": open_ground,
        "public_way": [True if p and c[4] == "F" else None for p, c in zip(public_way, classed)],
        # For `screen_labels`: whether the lot is a flag lot, and which S
        # edges are a street line's neighbour stretch.
        "pole": bool(pole_like),
        "beside": list(beside),
    }


def neighbour_zones(results: list, lot_tree, lot_geoms, lot_private,
                    fabric_juris, fabric_zone, fabric_split) -> list:
    """What zone lies across each non-street edge of every lot, from the fabric.

    ``results`` are `classify_lot` records in lot order; the ``fabric_*``
    arrays run parallel to ``lot_geoms`` and carry s2's jurisdiction, raw
    zone code and split-zone flag for EVERY polygon in the taxlot file.
    Returns, per lot, a list parallel to its ``edges``: ``None`` for a
    street edge, else ``{"z": [[jurisdiction, zone], ...], "split": n,
    "none": m}`` -- every distinct (jurisdiction, zone) a sample point found
    across the edge on a private, zoned, single-zone polygon; how many of
    the five points stood on a split-zone neighbour instead (its majority
    zone is not the zone at this line); how many found no such polygon at
    all. A point inside a polygon that also holds the matching inside
    point is on this lot or a lot stacked on it, and is nobody's neighbour.

    Every zone seen is kept rather than the majority: a rear line that is
    residential for two of five points abuts a residential zone, and the
    reader on the FLATS side is the one that knows which way that cuts.
    """
    import numpy as np
    import pandas as pd
    import shapely

    pt_lot, pt_edge, ox, oy, ix, iy = [], [], [], [], [], []
    for li, r in enumerate(results):
        for ei, samp in enumerate(r["neighbour_samples"]):
            if samp is None:
                continue
            for a, b, c, d in samp:
                pt_lot.append(li)
                pt_edge.append(ei)
                ox.append(a)
                oy.append(b)
                ix.append(c)
                iy.append(d)
    per_edge = len(ALLEY_SAMPLES)
    out = [[None] * len(r["edges"]) for r in results]
    for li, r in enumerate(results):
        for ei, samp in enumerate(r["neighbour_samples"]):
            if samp is not None:
                out[li][ei] = {"z": [], "split": 0, "none": per_edge}
    if not pt_lot:
        return out
    pt_lot = np.asarray(pt_lot)
    pt_edge = np.asarray(pt_edge)
    n_poly = len(lot_geoms)
    po, go = lot_tree.query(shapely.points(np.c_[ox, oy]), predicate="within")
    pi, gi = lot_tree.query(shapely.points(np.c_[ix, iy]), predicate="within")
    self_keys = pi.astype(np.int64) * n_poly + gi
    keys = po.astype(np.int64) * n_poly + go
    keep = ~np.isin(keys, self_keys) & np.asarray(lot_private, dtype=bool)[go]
    po, go = po[keep], go[keep]
    if not len(po):
        return out
    frame = pd.DataFrame({
        "pt": po,
        "lot": pt_lot[po],
        "edge": pt_edge[po],
        "j": np.asarray(fabric_juris, dtype=object)[go],
        "z": np.asarray(fabric_zone, dtype=object)[go],
        "s": np.asarray(fabric_split, dtype=bool)[go],
    })
    frame["ok"] = frame["j"].notna() & frame["z"].notna() & ~frame["s"]
    # A point is resolved when any polygon under it is zoned and whole;
    # otherwise it stood on a split-zone or unzoned private lot.
    by_pt = frame.groupby("pt", sort=False).agg(lot=("lot", "first"), edge=("edge", "first"), ok=("ok", "any"))
    counts = by_pt.groupby(["lot", "edge"], sort=False)["ok"].agg(resolved="sum", seen="size")
    zones: dict = {}
    whole = (frame[frame["ok"]]
             .drop_duplicates(["lot", "edge", "j", "z"])
             .sort_values(["lot", "edge", "j", "z"]))
    for li, ei, j, z in zip(whole["lot"], whole["edge"], whole["j"], whole["z"]):
        zones.setdefault((int(li), int(ei)), []).append([str(j), str(z)])
    for (li, ei), resolved, seen in zip(counts.index, counts["resolved"], counts["seen"]):
        resolved = int(resolved)
        split = int(seen) - resolved
        out[int(li)][int(ei)] = {
            "z": zones.get((int(li), int(ei)), []),
            "split": split,
            "none": per_edge - resolved - split,
        }
    return out


def street_across(results: list, lot_tree, lot_geoms, lot_private,
                  fabric_juris, fabric_zone, fabric_split) -> list:
    """What zone lies ACROSS THE STREET from each street edge of every lot.

    Portland's commercial zones set a street setback by the zone on the far
    side of the street (33.130.215.B.1.b: 5 ft "from a street lot line
    facing an RF through RM2 or RMP zone"), which `neighbour_zones` cannot
    read: it samples two feet out, and two feet out of a street lot line is
    the street. Here each of the five `ALLEY_SAMPLES` points of a street
    edge casts a ray square to the edge, out of the lot, for
    `STREET_ACROSS_RAY_FT`; the right-of-way polygons and the gaps in the
    fabric are looked through, and the first PRIVATE polygon the ray enters
    -- not this lot, nor anything stacked on it (a polygon holding the
    point two feet inside the edge) -- is the lot across the street. Every
    polygon entered within `STREET_ACROSS_TIE_FT` of that first one counts
    with it, and the ray is read only when every one of them is zoned and
    single-zone (an unzoned condominium stacked on a zoned lot leaves the
    ray split: the tight side). One bulk query for the county.

    Returns, per lot, a list parallel to its ``edges``: ``None`` for an edge
    that is not a street edge, else ``{"z": [[jurisdiction, zone], ...],
    "split": n, "none": m, "near": k}`` -- every distinct (jurisdiction,
    zone) a ray found across on a private, zoned, single-zone polygon; how
    many of the five rays found only a split-zone or unzoned lot; how many
    found no private land within reach (a freeway, a river, a street
    running away from this one at a tee, the edge of the map); and how many
    found one nearer than `STREET_ACROSS_MIN_FT`, which is no street's
    width and is not read as across anything. What the zone means is the
    reader's question: FLATS asks the lot's own layer
    (`flats/geom/neighbour.py` ``street_lines_clear``) and treats every
    unresolved ray as the tight answer.
    """
    import numpy as np
    import pandas as pd
    import shapely

    per_edge = len(ALLEY_SAMPLES)
    out = [[None] * len(r["edges"]) for r in results]
    r_lot, r_edge, px, py, nx, ny = [], [], [], [], [], []
    for li, r in enumerate(results):
        for ei, rays in enumerate(r.get("street_rays") or ()):
            if rays is None:
                continue
            out[li][ei] = {"z": [], "split": 0, "none": per_edge, "near": 0}
            for a, b, c, d in rays:
                r_lot.append(li)
                r_edge.append(ei)
                px.append(a)
                py.append(b)
                nx.append(c)
                ny.append(d)
    if not r_lot:
        return out
    r_lot = np.asarray(r_lot)
    r_edge = np.asarray(r_edge)
    px, py, nx, ny = (np.asarray(v, dtype=float) for v in (px, py, nx, ny))
    origins = shapely.points(np.c_[px, py])
    inside = shapely.points(np.c_[px - NEIGHBOUR_OFFSET_FT * nx, py - NEIGHBOUR_OFFSET_FT * ny])
    ends = np.c_[px + STREET_ACROSS_RAY_FT * nx, py + STREET_ACROSS_RAY_FT * ny]
    rays = shapely.linestrings(np.stack([np.c_[px, py], ends], axis=1))
    ri, gi = lot_tree.query(rays, predicate="intersects")
    private = np.asarray(lot_private, dtype=bool)
    keep = private[gi]
    ri, gi = ri[keep], gi[keep]
    n_poly = len(lot_geoms)
    si, sg = lot_tree.query(inside, predicate="within")
    self_keys = si.astype(np.int64) * n_poly + sg
    keep = ~np.isin(ri.astype(np.int64) * n_poly + gi, self_keys)
    ri, gi = ri[keep], gi[keep]
    if not len(ri):
        return out
    geoms = np.asarray(lot_geoms, dtype=object)
    dist = shapely.distance(origins[ri], shapely.intersection(rays[ri], geoms[gi]))
    frame = pd.DataFrame({"ray": ri, "poly": gi, "d": dist})
    frame = frame[np.isfinite(frame["d"])]
    if frame.empty:
        return out
    frame["first"] = frame.groupby("ray")["d"].transform("min")
    frame = frame[frame["d"] <= frame["first"] + STREET_ACROSS_TIE_FT].copy()
    polys = frame["poly"].to_numpy()
    frame["j"] = np.asarray(fabric_juris, dtype=object)[polys]
    frame["z"] = np.asarray(fabric_zone, dtype=object)[polys]
    frame["s"] = np.asarray(fabric_split, dtype=bool)[polys]
    frame["ok"] = frame["j"].notna() & frame["z"].notna() & ~frame["s"]
    frame["near"] = frame["first"] < STREET_ACROSS_MIN_FT
    frame["lot"] = r_lot[frame["ray"].to_numpy()]
    frame["edge"] = r_edge[frame["ray"].to_numpy()]
    by_ray = frame.groupby("ray", sort=False).agg(
        lot=("lot", "first"), edge=("edge", "first"), ok=("ok", "all"), near=("near", "first"))
    zones: dict = {}
    whole = (frame[frame["ok"] & ~frame["near"]]
             .drop_duplicates(["lot", "edge", "j", "z"])
             .sort_values(["lot", "edge", "j", "z"]))
    for li, ei, j, z in zip(whole["lot"], whole["edge"], whole["j"], whole["z"]):
        zones.setdefault((int(li), int(ei)), []).append([str(j), str(z)])
    by_ray["resolved"] = by_ray["ok"] & ~by_ray["near"]
    by_ray["split"] = ~by_ray["ok"] & ~by_ray["near"]
    counts = by_ray.groupby(["lot", "edge"], sort=False)[["resolved", "split", "near"]].sum()
    for (li, ei), resolved, split, near in zip(
        counts.index, counts["resolved"], counts["split"], counts["near"]
    ):
        resolved, split, near = int(resolved), int(split), int(near)
        out[int(li)][int(ei)] = {
            "z": zones.get((int(li), int(ei)), []),
            "split": split,
            "none": per_edge - resolved - split - near,
            "near": near,
        }
    return out


def load_orca(path: Path):
    """ORCA's units as (valid geometries, unit types), or None when the raw
    file is absent. A unit with no geometry or no type is dropped: a point in
    it could say nothing about which kind of land it is."""
    import numpy as np
    import shapely
    from shapely.geometry import shape

    if not path.exists():
        return None
    geoms, kinds = [], []
    for f in load_geojson_features(path):
        g = f.get("geometry")
        kind = str((f.get("properties") or {}).get(ORCA_KIND_FIELD) or "").strip()
        if not g or not kind:
            continue
        try:
            geom = shapely.make_valid(shape(g))
        except Exception:  # a degenerate ring in the regional file
            continue
        if geom.is_empty:
            continue
        geoms.append(geom)
        kinds.append(kind)
    return np.array(geoms, dtype=object), np.array(kinds, dtype=object)


def park_across(results: list, orca_geoms, orca_kinds) -> list:
    """What ORCA land lies across each non-street edge of every lot.

    The points are `neighbour_zones`'s own -- five along the edge, two feet
    out, across the alley on an alley edge -- looked up in ORCA's unit
    polygons in one bulk query. Returns, per lot, a list parallel to its
    ``edges``: ``None`` for a street edge (what is across a street lot line
    is the street), else ``{"k": [unit types], "none": n}`` -- every distinct
    UNITTYPE a point stood in, and how many of the five stood in no ORCA
    unit at all. No point is excluded as this lot's own: the point is
    outside the lot, so ORCA land under it is ORCA land beside the line.

    Every type seen is kept rather than a vote: a rear line that is park for
    one point in five abuts a park, and whether a Natural Area is a park is
    the code's question, not this stage's.
    """
    import numpy as np
    import shapely
    from shapely.strtree import STRtree

    pt_lot, pt_edge, ox, oy = [], [], [], []
    per_edge = len(ALLEY_SAMPLES)
    out = [[None] * len(r["edges"]) for r in results]
    for li, r in enumerate(results):
        for ei, samp in enumerate(r["neighbour_samples"]):
            if samp is None:
                continue
            out[li][ei] = {"k": [], "none": per_edge}
            for a, b, _c, _d in samp:
                pt_lot.append(li)
                pt_edge.append(ei)
                ox.append(a)
                oy.append(b)
    if not pt_lot or not len(orca_geoms):
        return out
    tree = STRtree(orca_geoms)
    pi, gi = tree.query(shapely.points(np.c_[ox, oy]), predicate="within")
    pt_lot = np.asarray(pt_lot)
    pt_edge = np.asarray(pt_edge)
    kinds: dict[tuple[int, int], set] = {}
    hit: dict[tuple[int, int], set] = {}
    for p, g in zip(pi, gi):
        key = (int(pt_lot[p]), int(pt_edge[p]))
        kinds.setdefault(key, set()).add(str(orca_kinds[g]))
        hit.setdefault(key, set()).add(int(p))
    for (li, ei), found in kinds.items():
        out[li][ei] = {"k": sorted(found), "none": per_edge - len(hit[(li, ei)])}
    return out


def _drive_kind(x1: float, y1: float, x2: float, y2: float, lot_geom, lot_tlid: str,
                street_tree, street_geoms, street_types, threshold_ft: float,
                lot_tree, lot_geoms, lot_private, lot_built, fabric_tlid,
                lot_tract=None) -> str:
    """What makes one street (``F``) edge a street edge. See `street_kinds`."""
    from shapely.geometry import Point

    mid = Point((x1 + x2) / 2, (y1 + y2) / 2)
    near = [int(k) for k in street_tree.query(mid, predicate="dwithin", distance=threshold_ft)]
    drives = [k for k in near if street_types[k] in DRIVE_TYPES]
    if not drives or len(drives) < len(near):
        # A public way within reach, or no centreline of either kind (a lot
        # fronted by its alley alone, or the whole file where the code says
        # an alley is a street): the drive question does not arise.
        return "street"
    k = min(drives, key=lambda k: mid.distance(street_geoms[k]))
    line = street_geoms[k]
    at = line.interpolate(line.project(mid))
    if lot_geom.buffer(0.5).contains(at):
        return "drive_on_lot"
    dx, dy = at.x - mid.x, at.y - mid.y
    d = math.hypot(dx, dy)
    if d < NEIGHBOUR_OFFSET_FT:
        return "drive"  # the centreline runs along the line itself

    def private_at(pt) -> set[int]:
        return {
            int(j) for j in lot_tree.query(pt, predicate="intersects")
            if lot_private[j] and fabric_tlid[j] != lot_tlid
        }

    holding = private_at(at)
    if not holding:
        return "drive"  # in a gap in the fabric or a right-of-way polygon
    first = private_at(Point(mid.x + dx / d * NEIGHBOUR_OFFSET_FT, mid.y + dy / d * NEIGHBOUR_OFFSET_FT))
    if first and not (first & holding):
        return "drive_off_lot"  # another lot stands between the line and the drive
    if all(
        lot_built[j] <= DRIVE_TRACT_MAX_BLDGVAL
        and (
            lot_geoms[j].buffer(-DRIVE_TRACT_MAX_WIDTH_FT / 2).is_empty
            # Wider somewhere (a turnaround bulb, a common area the road
            # runs through) but a tract by the county roll (`RollTracts`).
            or (lot_tract is not None and lot_tract[j])
        )
        for j in holding
    ):
        return "drive"  # an unbuilt strip or roll tract the line abuts carries it: its tract
    return "drive_off_lot"  # the drive of a built parcel next door


class RollTracts:
    """Which fabric polygons the county roll calls a tract or common parcel,
    by FLATS's own roll test (:mod:`flats.geom.roll`, rulings 2026-10-09
    tracts-and-zero-value-red and its two spares): land, building, total and
    assessed value all exactly $0 AND either a tract parcel number (8xxxx,
    9xxxx, TR, NONTL: ``tract``) or no real street address (``no_address``)
    -- the latter spared, as the roll spares it, where at least
    ``built_lots`` other lots on the same tax map page within
    ``built_within_ft`` were built since ``built_since`` (a lot platted
    this year looks exactly like this). A $0 parcel WITH an address is not
    a tract (2026-10-09-zero-value-with-address-screened). Indexed like the
    fabric; each answer is worked out on first use."""

    def __init__(self, fabric, lot_geoms) -> None:
        import numpy as np
        import pandas as pd
        from shapely.strtree import STRtree

        from flats.geom import roll

        self._roll = roll
        tier = roll.load_rules().tier("no_address")
        self._since = tier.built_since
        self._lots = tier.built_lots
        self._within = tier.built_within_ft
        self._cols = {
            c: fabric[c].to_numpy(dtype=object)
            for c in ("TLID", "COUNTY", "SITEADDR", *roll.VALUE_FIELDS)
        }
        self._geoms = lot_geoms
        years = pd.to_numeric(fabric["YEARBUILT"], errors="coerce").to_numpy(dtype=float)
        self._built = (
            np.flatnonzero((years >= self._since) & (years <= 2100))
            if self._since is not None else np.array([], dtype=int)
        )
        self._built_tree = STRtree(lot_geoms[self._built]) if len(self._built) else None
        self._memo: dict[int, bool] = {}

    def _row(self, i: int) -> dict:
        return {c: v[i] for c, v in self._cols.items()}

    def _block(self, i: int) -> tuple[str, str]:
        return self._roll.block({"county": self._cols["COUNTY"][i], "TLID": self._cols["TLID"][i]})

    def __getitem__(self, j: int) -> bool:
        j = int(j)
        if j not in self._memo:
            self._memo[j] = self._tract(j)
        return self._memo[j]

    def _tract(self, j: int) -> bool:
        roll, r = self._roll, self._row(j)
        if not roll.zero_value(r):
            return False
        if roll.tract_number(str(r.get("TLID") or "").rstrip()):
            return True
        if roll.real_address({"site_address": r.get("SITEADDR")}):
            return False
        if self._built_tree is None:
            return True
        page = self._block(j)
        near = 0
        for k in self._built_tree.query(self._geoms[j], predicate="dwithin", distance=self._within):
            i = int(self._built[k])
            if i != j and self._block(i) == page:
                near += 1
        return near < self._lots


def street_kinds(results: list, lot_geoms_s3, lot_tlids, ways, threshold_ft: float,
                 lot_tree, lot_geoms, lot_private, lot_built, fabric_tlid,
                 lot_tract=None) -> list:
    """What kind of way makes each street edge a street edge.

    `classify_lot` classes an edge ``F`` when its midpoint is within
    `street_threshold_ft` of ANY non-alley centreline in RLIS STREETS, and the
    file carries two kinds of line no code calls a public street: TYPE 1700
    (a private road -- Dunbar Ln, Treehill Dr, Metolius Loop) and TYPE 1800
    (unnamed drives: a school's bus loop, a park's service road, a mobile
    home park's aisles). Wilsonville (4.001(157), (161), (242)) and Wood
    Village (720.030 STREET, "a public or private right-of-way") count a
    private drive the lot abuts as a street; no code in the corpus counts a
    drive running across somebody ELSE's parcel, or inside the lot itself
    (Wilsonville: "a private drive bounded on two sides by a single lot
    shall not be considered"). Measured 2026-09-29 on the 137 stage files:
    of 5,614 Wilsonville lots with edges, 552 have a street edge only a
    drive makes -- 435 with such a drive on a tract or in a gap, 217 with
    one on other land, 26 of those with no other frontage at all; Wood
    Village 55 / 25 / 39 / 4 of 623.

    Returns, per lot, a list parallel to its ``edges``: ``None`` on every
    edge that is not ``F``, else

    * ``street`` -- a public way (any TYPE but 1700/1800) is within reach,
      or `classify_lot` found the public street's end opening onto the
      stretch, or its right-of-way open across it (``public_way``,
      dead-end-frontage 2026-12-05);
    * ``drive`` -- only a drive, and it runs in a gap in the fabric, on a
      right-of-way polygon, along the line itself, or on an unbuilt private
      polygon the line abuts (an HOA tract: building value at most
      `DRIVE_TRACT_MAX_BLDGVAL`);
    * ``drive_on_lot`` -- only a drive, and it runs inside this lot;
    * ``drive_off_lot`` -- only a drive, and it runs on a built parcel next
      door or behind another lot.

    A polygon wider than `DRIVE_TRACT_MAX_WIDTH_FT` is still the drive's
    tract where the county roll calls it a tract or common parcel
    (``lot_tract``, `RollTracts`: the same test FLATS's roll reading rules
    such a parcel out by, Steph 2026-10-09): a private road tract with a
    turnaround bulb, or an HOA common area the road runs through
    (access-street-400, 2026-12-05: 174 lots held only because their road's
    tract is wide somewhere). ``None``: the roll was not read, the width
    alone decides, as before.

    The last two are street edges by the file and by no code: the line
    abuts a neighbour (or nothing), and s4's front, corner and access all
    rest on it. FLATS reads them as an unconfirmed street
    (`flats.ingest.quadfit`).

    ``ways`` is, per lot, the ``(tree, geoms, types)`` its edges were
    classified against -- the whole file where the code says an alley is a
    street, the file less its alleys elsewhere -- or None for every lot where
    s1 was written before TYPE was carried: nothing measured it, and the
    column is None.
    """
    out = []
    for r, geom, tlid, way in zip(results, lot_geoms_s3, lot_tlids, ways):
        if way is None:
            out.append(None)
            continue
        street_tree, street_geoms, street_types = way
        public = r.get("public_way") or [None] * len(r["edges"])
        out.append([
            None if e[4] != "F"
            else "street" if p
            else _drive_kind(e[0], e[1], e[2], e[3], geom, tlid, street_tree, street_geoms,
                             street_types, threshold_ft, lot_tree, lot_geoms, lot_private,
                             lot_built, fabric_tlid, lot_tract)
            for e, p in zip(r["edges"], public)
        ])
    return out


#: `street_kinds` values for a street edge no code calls a street: the drive
#: runs through the lot itself, or across someone else's built parcel.
DOUBTFUL_KINDS = frozenset({"drive_on_lot", "drive_off_lot"})
#: Every street edge only a private road or unnamed drive makes one.
DRIVE_KINDS = DOUBTFUL_KINDS | {"drive"}


def without_streets(r: dict, drop: set[int]) -> dict:
    """`classify_lot`'s record for the same lot with the street edges at
    ``drop`` read as ordinary lot lines -- what s4 would have written had
    those centrelines not been in the file.

    The dropped lines class by position like any other (``R`` running with
    a street that is left, ``S`` otherwise), and so do the lot's other
    non-street, non-alley lines, since which of them is the rear turns on
    which streets are left. Alley lines keep their class, width and cover;
    where no street is left and an alley is, the alley is the frontage, as
    `classify_lot` makes it. No street and no alley left: tier ``D``. The
    shape tests do not move (an irregular lot stays ``C``); ``A`` against
    ``B`` is the count of street directions left. A dropped line gets the
    neighbour sample points every non-street line gets, so the zone and
    the park across it are read like any other line's.
    """
    edges = r["edges"]
    if not edges or not drop:
        return r
    # The ring's orientation from its own vertices, for the samples' outward
    # side: the right-hand normal points out of a counter-clockwise ring.
    area2 = sum(e[0] * e[3] - e[2] * e[1] for e in edges)
    outward = 1.0 if area2 > 0 else -1.0
    front = [e[4] == "F" and i not in drop for i, e in enumerate(edges)]
    alley = [e[4] == "A" for e in edges]
    if not any(front) and any(alley):
        front, alley = alley, [False] * len(edges)
    if not any(front):
        return {"tier": "D", "tier_why": "", "edges": [], "front_bearings": [], "frontage_ft": 0.0,
                "alley_width_ft": None, "alley_edges_demoted": r.get("alley_edges_demoted", 0),
                "neighbour_samples": [], "alley_cover": []}
    lengths = [math.hypot(e[2] - e[0], e[3] - e[1]) for e in edges]
    bearings = [bearing_deg(e[0], e[1], e[2], e[3]) for e in edges]
    regular = r["tier"] != "C" and not r.get("lines_mode") and len(edges) <= MAX_EDGES_REGULAR
    steps = joined_steps(edges, front) if regular else frozenset()
    fronts = cluster_bearings(
        [(b, ln) for i, (b, ln, f) in enumerate(zip(bearings, lengths, front)) if f and i not in steps]
    )
    classed, samples = [], []
    for i, (e, ln, b, f, a) in enumerate(zip(edges, lengths, bearings, front, alley)):
        if f:
            cls = "F"
        elif a:
            cls = "A"
        elif any(bearing_delta(b, fb) <= PARALLEL_TOL_DEG for fb in fronts):
            cls = "R"
        else:
            cls = "S"
        classed.append([e[0], e[1], e[2], e[3], cls])
        old = r["neighbour_samples"][i] if i < len(r["neighbour_samples"]) else None
        if cls == "F":
            samples.append(None)
        elif old is not None:
            samples.append(old)
        else:
            x1, y1, x2, y2 = e[:4]
            ex, ey = (x2 - x1) / ln, (y2 - y1) / ln
            nx, ny = outward * ey, -outward * ex
            samples.append([
                (
                    round(x1 + t * (x2 - x1) + NEIGHBOUR_OFFSET_FT * nx, 2),
                    round(y1 + t * (y2 - y1) + NEIGHBOUR_OFFSET_FT * ny, 2),
                    round(x1 + t * (x2 - x1) - NEIGHBOUR_OFFSET_FT * nx, 2),
                    round(y1 + t * (y2 - y1) - NEIGHBOUR_OFFSET_FT * ny, 2),
                )
                for t in ALLEY_SAMPLES
            ])
    cover = [c if cls[4] == "A" else None
             for c, cls in zip(r.get("alley_cover") or [None] * len(edges), classed)]
    labelled = r.get("lines_mode")
    tier = "C" if r["tier"] == "C" or labelled else ("B" if len(fronts) >= 2 else "A")
    why = (r.get("irregular_why", "") if labelled else r.get("tier_why", "")) if tier == "C" else ""
    if tier != "C" and len(classed) > MAX_EDGES_REGULAR:
        # A lot `read_as_lines` let out of tier C is read again on the
        # classes the streets that are left give it.
        reads, line_why, _lines = read_as_lines(classed, None, fronts)
        if not reads:
            tier, why = "C", f"{len(classed)} boundary segments: {line_why}"
    out = {
        "tier": tier,
        "tier_why": why,
        "edges": classed,
        "front_bearings": [round(b, 2) for b in fronts[:2]],
        "frontage_ft": round(sum(ln for ln, f in zip(lengths, front) if f), 1),
        "alley_width_ft": r["alley_width_ft"] if any(c[4] == "A" for c in classed) else None,
        "alley_edges_demoted": r.get("alley_edges_demoted", 0),
        "neighbour_samples": samples,
        "alley_cover": cover,
    }
    if labelled:
        # A lot the screen labelled (`screen_labels`) is labelled again on
        # the streets that are left, by the same reading.
        out = screen_labels({**out, "pole": r.get("pole", False)}, labelled)
    return out


#: `street_kinds`' word for a line only a private lane makes a street, laid on
#: afterwards (`with_streets`; flats.ingest.lane_streets).
LANE_KIND = "lane"


def with_streets(r: dict, add: set[int], *, geom=None) -> dict:
    """`classify_lot`'s record for the same lot with the ordinary lines at
    ``add`` read as street lines: a private lane runs beside them that the
    place's code calls a street and the street file does not hold (FOLLOWUPS 644).

    `without_streets` the other way round: the lot's other ordinary lines
    class again by the street directions there are now, alley lines keep
    theirs, an irregular lot stays ``C``, and one the screen labelled is
    labelled again by the same reading. A lot with no street line at all is
    left as it is: a lane is no way in.
    """
    edges = r["edges"]
    add = {i for i in add if edges and edges[i][4] not in ("F", "A")}
    if not add or not any(e[4] == "F" for e in edges):
        return r
    front = [e[4] == "F" or i in add for i, e in enumerate(edges)]
    lengths = [math.hypot(e[2] - e[0], e[3] - e[1]) for e in edges]
    bearings = [bearing_deg(*e[:4]) for e in edges]
    regular = r["tier"] != "C" and not r.get("lines_mode") and len(edges) <= MAX_EDGES_REGULAR
    steps = joined_steps(edges, front) if regular else frozenset()
    fronts = cluster_bearings(
        [(b, ln) for i, (b, ln, f) in enumerate(zip(bearings, lengths, front)) if f and i not in steps]
    )
    classed = [
        [*e[:4], "F" if f else "A" if e[4] == "A"
         else "R" if any(bearing_delta(b, fb) <= PARALLEL_TOL_DEG for fb in fronts) else "S"]
        for e, b, f in zip(edges, bearings, front)
    ]
    labelled = r.get("lines_mode")
    tier = "C" if r["tier"] == "C" or labelled else ("B" if len(fronts) >= 2 else "A")
    why = (r.get("irregular_why", "") if labelled else r.get("tier_why", "")) if tier == "C" else ""
    if tier != "C" and len(classed) > MAX_EDGES_REGULAR:
        reads, line_why, _lines = read_as_lines(classed, None, fronts)
        if not reads:
            tier, why = "C", f"{len(classed)} boundary segments: {line_why}"
    out = {
        **r,
        "tier": tier,
        "tier_why": why,
        "lines_by": "",
        "rear_lines": None,
        "edges": classed,
        "front_bearings": [round(b, 2) for b in fronts[:2]],
        "frontage_ft": round(sum(ln for ln, f in zip(lengths, front) if f), 1),
    }
    out.pop("beside", None)
    if labelled:
        out = screen_labels(out, labelled, geom=geom)
        if out["tier"] != "C" and r["tier"] == "C":
            # Kept on the largest yard all round before (a flag lot): still.
            out = {**out, "tier": "C", "tier_why": r.get("irregular_why", ""), "lines_by": r["lines_by"]}
    return out


def _stored(row: dict, alt: dict | None = None) -> dict:
    """`classify_lot`'s record off a row of s4_lots, or off one of its
    second readings (``alt``, of ``sans_drive_json``)."""
    if alt is None:
        alt = {
            "tier": row["tier"], "tier_why": row["tier_why"], "lines_by": row["lines_by"],
            "edges": json.loads(row["edges_json"] or "[]"),
            "front_bearings": json.loads(row["front_bearings_json"] or "[]"), "lot_width_ft": row["lot_width_ft"],
        }
    mode, _, why = str(alt.get("lines_by") or "").partition(": ")
    why = why.removesuffix(" (flag lot: the largest yard on every line)")
    got = {k: alt.get(k) for k in ("tier", "edges", "front_bearings")}
    return {**got, "tier_why": alt.get("tier_why") or "", "lines_by": alt.get("lines_by") or "",
            # A labelled lot nobody measured is a flag lot by s4's own test (`measure_tier`).
            **({"lines_mode": mode, "irregular_why": why,
                "pole": alt["tier"] == "C" and not (alt.get("lot_width_ft") or 0) > 0} if mode else {})}


def _dims(r: dict, geom, j, zone, area) -> tuple[float | None, float | None, str | None]:
    """Lot width, depth and second widths of one reading, as `main` takes them."""
    if r["tier"] == "D" or j is None or not (j.lot_width_measure or j.lot_depth_measure or j.extra_width_measures):
        return None, None, None
    terms = _dimension_terms(j, j.rule_for(zone), area)
    tier, odd = measure_tier(r, geom, terms["min_width_ft"])
    o = dimensions(geom, r["edges"], r["front_bearings"], tier, odd=odd, **terms)
    every = None if o is not None else dimension_bounds(
        geom, r["edges"], r["front_bearings"], tier, odd=odd, **terms)
    return (None, None, _extra_json(o, j, every)) if o is None else (o.width_ft, o.depth_ft, _extra_json(o, j, every))


def laned_row(row: dict, add: set[int], geom, j) -> dict:
    """The street columns of a stored s4 row with its lines at ``add`` read as
    a private lane's (`with_streets`), in every reading it holds. No street file and no
    fabric is read: what lies across the lane is what lay across the line, and
    whether the lot is on a cul-de-sac's bulb is what it was."""
    area = None if row["area_sqft"] is None else float(row["area_sqft"])
    r = with_streets(_stored(row), add, geom=geom)
    turned = {i for i in add if r["edges"] and r["edges"][i][4] == "F"}
    if not turned:
        return {}

    def parallel(raw, value=None):
        """A column parallel to the edges, the lane's lines given ``value``."""
        got = raw if isinstance(raw, list) else json.loads(raw or "null")
        if not isinstance(got, list) or len(got) != len(r["edges"]):
            return got
        return [value(i) if callable(value) else value if i in turned else x for i, x in enumerate(got)]

    was = json.loads(row["neighbour_zones_json"] or "[]")
    far = json.loads(row["street_across_json"] or "[]")

    def across(i):
        if i not in turned:
            return far[i]
        z = was[i] if i < len(was) else None
        if z is not None and z["split"] == 0 and z["none"] == 0:
            return {"z": z["z"], "split": 0, "none": 0, "near": 0}
        return {"z": [], "split": len(ALLEY_SAMPLES), "none": 0, "near": 0}

    width, depth, more = _dims(r, geom, j, row["zone_raw"], area)
    sans = json.loads(row["sans_drive_json"] or "null")
    for key, alt in (sans or {}).items():
        got = with_streets(_stored(row, alt), add, geom=geom)
        if not got["edges"] or not any(got["edges"][i][4] == "F" for i in turned if i < len(got["edges"])):
            continue
        w, d, m = _dims(got, geom, j, row["zone_raw"], area)
        sans[key] = {
            **alt, "tier": got["tier"], "tier_why": got["tier_why"], "lines_by": got["lines_by"],
            "rear_lines": got.get("rear_lines") or None, "edges": got["edges"], "front_bearings": got["front_bearings"],
            "frontage_ft": got["frontage_ft"], "lot_width_ft": w, "lot_depth_ft": d, "lot_widths_json": m,
            "neighbour_zones": parallel(alt.get("neighbour_zones")), "park_across": parallel(alt.get("park_across")),
        }
    kinds = parallel(row["street_kind_json"], LANE_KIND)
    if kinds is None:
        kinds = [LANE_KIND if i in turned else "street" if e[4] == "F" else None for i, e in enumerate(r["edges"])]
    return {
        "tier": r["tier"], "tier_why": r["tier_why"], "lines_by": r["lines_by"],
        "rear_lines_json": json.dumps(r["rear_lines"]) if r.get("rear_lines") else None,
        "frontage_ft": r["frontage_ft"], "lot_width_ft": width, "lot_depth_ft": depth, "lot_widths_json": more,
        "edges_json": json.dumps(r["edges"]), "front_bearings_json": json.dumps(r["front_bearings"]),
        "neighbour_zones_json": json.dumps(parallel(row["neighbour_zones_json"])),
        "park_across_json": None if row["park_across_json"] is None else json.dumps(parallel(row["park_across_json"])),
        "street_across_json": json.dumps(parallel(far, across)),
        "street_kind_json": json.dumps(kinds), "sans_drive_json": None if sans is None else json.dumps(sans),
    }


def write_laned(s4: Path, lanes: Path, out: Path) -> int:
    """`laned_row` of every lot ``lanes`` names (one ``{tlid, add}`` a line), off the
    stage file ``s4`` alone, which is not touched."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    import shapely

    rules = load_rules()
    want = {x["tlid"]: set(x["add"]) for x in map(json.loads, lanes.read_text(encoding="utf-8").splitlines())}
    names = pa.array(sorted(want))
    frames = []
    file = pq.ParquetFile(s4)
    for batch in file.iter_batches(5000):
        batch = batch.filter(pc.is_in(batch["TLID"], value_set=names))
        rows = batch.to_pylist()
        for row in rows:
            row.update(laned_row(row, want[row["TLID"]], shapely.from_wkb(row["wkb"]), rules.jurisdictions.get(row["jurisdiction"])))
            row.pop("wkb")
        frames += rows
    schema = pa.schema([f for f in file.schema_arrow if f.name != "wkb"])
    pq.write_table(pa.Table.from_pylist(frames, schema=schema), out)
    print(f"s4: {len(frames):,} of {len(want):,} lots read with a private lane a street, to {out}")
    return len(frames)


def with_way_kinds(kinds: list, results: list) -> list:
    """`street_kinds` with `classify_lot`'s ``way_kinds`` laid over it: a
    street edge `_drive_kind` calls ``street`` (a public way within reach,
    or none at all) takes the `LIMITED_KINDS` value `classify_lot` gave it,
    or ``path`` (a public footpath, `_open_ground`), where it gave one. A lot with no kinds measured stays None."""
    out = []
    for k, r in zip(kinds, results):
        way = r.get("way_kinds") if k is not None else None
        if not way or len(way) != len(k):
            out.append(k)
            continue
        out.append([w if x == "street" and w else x for x, w in zip(k, way)])
    return out


def limited_readings(results: list, kinds: list, readings: list) -> list:
    """``readings`` (`drive_readings`) with one more per lot that has a
    street edge of `LIMITED_KINDS`: ``limited`` -- the lot without those
    edges (`without_streets`), what s4 wrote before it looked across wide
    roads and what Portland's Title 33 says of a freeway (33.910.030: a
    street "does not include ... the interstate freeways and the Sunset
    Highway including their ramps"). FLATS chooses between the readings by
    each place's code (`flats.ingest.quadfit.limited_reading`)."""
    out = []
    for r, k, got in zip(results, kinds, readings):
        drop = {i for i, x in enumerate(k or ()) if x in LIMITED_KINDS}
        if not drop:
            out.append(got)
            continue
        out.append({**(got or {}), "limited": without_streets(r, drop)})
    return out


def drive_readings(results: list, kinds: list) -> list:
    """Per lot, the second readings a drive calls for, keyed by what was
    dropped: ``doubtful`` -- the street edges only a drive on other land
    makes (`DOUBTFUL_KINDS`), which no code calls streets -- and
    ``drives`` -- every street edge only a private road or drive makes,
    for the cities whose code says a private drive is not a street or says
    nothing. ``drives`` is left out where it drops the same edges as
    ``doubtful``; a lot with no drive edge, or no kinds measured, is None.
    Each reading is a `classify_lot` record (`without_streets`), measured
    on by the caller like the first.
    """
    out = []
    for r, k in zip(results, kinds):
        if not k:
            out.append(None)
            continue
        doubtful = {i for i, x in enumerate(k) if x in DOUBTFUL_KINDS}
        drives = {i for i, x in enumerate(k) if x in DRIVE_KINDS}
        if not drives:
            out.append(None)
            continue
        got = {}
        if doubtful:
            got["doubtful"] = without_streets(r, doubtful)
        if drives != doubtful:
            got["drives"] = without_streets(r, drives)
        out.append(got)
    return out


def _dimension_terms(j, rule, area_sqft) -> dict:
    """What :func:`lotdims.dimensions` needs of one city and one zone."""
    return dict(
        width_measure=j.lot_width_measure,
        depth_measure=j.lot_depth_measure,
        front_rule=j.front_lot_line_rule,
        front_setback_ft=None if rule is None else rule.effective_setback_front_ft(area_sqft),
        rear_setback_ft=None if rule is None else rule.banded("setback_rear_ft", area_sqft),
        extra_width_measures=tuple(j.extra_width_measures),
        min_width_ft=None if rule is None else rule.banded("min_lot_width_ft", area_sqft),
        min_depth_ft=None if rule is None else rule.min_lot_depth_ft,
    )


def _extra_json(o, j, every: dict | None = None) -> str | None:
    """The second widths, as `lot_widths_json`; None where the city takes none.

    ``every`` is :func:`lotdims.dimension_bounds` for a city whose front rule
    is ``every``: on a corner lot no one front is measured, and the least and
    the most of the width and the depth across its fronts go in as
    ``every_width`` and ``every_depth`` ([least, most]) for FLATS to judge
    (holds-lotdims, 2026-12-05).
    """
    out: dict = {}
    if j.extra_width_measures:
        got = {} if o is None else {m: v for m, v in o.extra}
        out = {m: got.get(m) for m in j.extra_width_measures}
    for key, pair in (every or {}).items():
        out[f"every_{key}"] = pair
    return json.dumps(out) if out else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tlids", type=Path, default=None,
                    help="read only the lots this file lists (one TLID a line, spelled as the file "
                         "spells it), for a correction of those lots alone (FOLLOWUPS 331)")
    ap.add_argument("--out", type=Path, default=None, help="with --tlids: the parquet to write")
    ap.add_argument("--unbuilt", action="store_true",
                    help="with --tlids: public ground with no built street on it is a street line too, for "
                         "flats.ingest.missed_streets (FOLLOWUPS 520)")
    ap.add_argument("--s4", type=Path, default=None, help="with --lanes: the stage file to read")
    ap.add_argument("--lanes", type=Path, default=None,
                    help="read the listed lots of --s4 again with their lines beside a private lane as street "
                         "lines, to --out (flats.ingest.lane_streets, FOLLOWUPS 644); nothing else is read")
    args = ap.parse_args()
    if args.lanes is not None:
        if args.s4 is None or args.out is None or args.tlids is not None:
            ap.error("--lanes goes with --s4 and --out alone")
        write_laned(args.s4, args.lanes, args.out)
        return
    if (args.tlids is None) != (args.out is None):
        ap.error("--tlids and --out go together: a part of the county never replaces the stage file")
    if args.unbuilt and args.tlids is None:
        ap.error("--unbuilt reads listed lots only: the stage file leaves that ground to missed_streets")

    import numpy as np
    from shapely.strtree import STRtree

    rules = load_rules()
    lots = read_stage("s3_lots")
    if args.tlids is not None:
        want = {t for t in args.tlids.read_text(encoding="utf-8").splitlines() if t.strip()}
        lots = lots[lots["TLID"].isin(want)].reset_index(drop=True)
        print(f"s4: {len(lots):,} of {len(want):,} listed lots")
    streets = read_stage("s1_streets")
    # Alleys are told apart from streets (s1 flags them from RLIS TYPE 1600)
    # and classified against separately, except in the cities whose code
    # says an alley is a street, which are run against the whole file.
    if "alley" not in streets.columns:
        raise SystemExit(
            "s1_streets has no 'alley' column -- re-run s1_normalize.py --only streets"
        )
    is_alley = streets["alley"].fillna(False).astype(bool).to_numpy()
    all_geoms = np.array(list(streets["geom"]), dtype=object)
    # RLIS TYPE per segment, for `street_kinds`; an s1 written before TYPE
    # was carried leaves that column unmeasured rather than guessed.
    all_types = (
        streets["type"].fillna(-1).astype(int).to_numpy()
        if "type" in streets.columns else None
    )
    street_geoms = all_geoms[~is_alley]
    alley_geoms = all_geoms[is_alley]
    tree_all = STRtree(all_geoms)
    tree_streets = STRtree(street_geoms)
    tree_alleys = STRtree(alley_geoms) if len(alley_geoms) else None
    # Where the streets end, for the cul-de-sac test below. Streets only:
    # an alley's dead end is not a turnaround, in either kind of city.
    dead_points = dead_ends(street_geoms)
    tree_dead = STRtree(dead_points) if dead_points else None
    # The whole taxlot fabric -- every neighbour, and the right-of-way
    # polygons s3 dropped -- read out of s2 (s1's polygons with the
    # jurisdiction and zone s2 gave each one) so an alley edge can be asked
    # whether the alley actually lies across it, and how wide it is, and
    # every non-street edge what zone lies across it.
    s2 = read_stage("s2_lots", columns=[
        "TLID", "wkb", "jurisdiction", "zone_raw", "split_zone", "BLDGVAL",
        # The roll's own tract test (`RollTracts`, for `street_kinds`).
        "COUNTY", "SITEADDR", "LANDVAL", "TOTALVAL", "ASSESSVAL", "YEARBUILT",
    ])
    lot_geoms = np.array(list(s2["geom"]), dtype=object)
    lot_tract = RollTracts(s2, lot_geoms)
    lot_private = ~s2["TLID"].astype(str).str.contains(NOT_A_TAXLOT_RE, regex=True).to_numpy()
    # Street land the county draws as a tax lot of its own is street.
    lot_private &= ~s2["TLID"].astype(str).str.rstrip().isin(load_street_strips()).to_numpy()
    fabric_tlid = s2["TLID"].astype(str).to_numpy(dtype=object)
    lot_built = s2["BLDGVAL"].fillna(0.0).astype(float).to_numpy()
    fabric_juris = s2["jurisdiction"].astype(object).where(s2["jurisdiction"].notna(), None).to_numpy(dtype=object)
    fabric_zone = s2["zone_raw"].astype(object).where(s2["zone_raw"].notna(), None).to_numpy(dtype=object)
    fabric_split = s2["split_zone"].fillna(False).astype(bool).to_numpy()
    lot_barrier = s2["TLID"].astype(str).str.contains(WIDE_ROAD_BARRIER_RE, regex=True).to_numpy()
    del s2
    tree_lots = STRtree(lot_geoms)
    # The public streets a lot line on a too-wide road is looked across to
    # (`_open_way`): no alley, no private road, no drive. Without TYPE in
    # s1 a drive cannot be told from a street, and the test is not run.
    if all_types is not None:
        is_way = ~is_alley & ~np.isin(all_types, list(DRIVE_TYPES))
        way_geoms = all_geoms[is_way]
        tree_ways = STRtree(way_geoms)
        # Which centrelines are a freeway's or a ramp's (`limited_kind`), and
        # which are ways a lot can front. A lot line whose only way is one of
        # the first, or that reaches its street only across one or across a
        # railroad, is marked for FLATS (`classify_lot` ``way_kinds``).
        _ftype = list(streets["ftype"]) if "ftype" in streets.columns else [None] * len(streets)
        _name = list(streets["name"]) if "name" in streets.columns else [None] * len(streets)
        all_limited = np.array(
            [limited_kind(int(t), f, n) for t, f, n in zip(all_types, _ftype, _name)], dtype=object
        )
        all_plain = np.array(
            [k is None and int(t) not in DRIVE_TYPES for k, t in zip(all_limited, all_types)]
        )
        way_limited = all_limited[is_way]
        # Where the public streets end, for a street end that meets a lot
        # line off its middle (`public_dead_ends`, `_street_end_span`).
        is_public = is_way & ~np.isin(all_types, list(UNCONFIRMED_TYPES))
        end_points, end_bearings = public_dead_ends(all_geoms[is_public],
                                                    all_limited[is_public])
        tree_end = STRtree(end_points) if end_points else None
        ground_geoms = all_geoms[is_public & np.array([k is None for k in all_limited])]
        tree_ground = STRtree(ground_geoms)
        # Read only with --unbuilt: nothing else asks what such ground is.
        known = None
        if args.unbuilt:
            named = np.array([bool(str(n or "").strip()) for n in _name])
            known = load_ground(DATA_DIR / "raw", all_geoms[is_public & named],
                                np.array(_name, dtype=object)[is_public & np.array([k is None for k in all_limited])])
            print(f"s4: {len(known.owned[0]):,} parcel pieces the lot file leaves out, "
                  f"{len(known.tracks[0]):,} tracks, {len(known.open_land[0]):,} open land units")
        print(f"s4: {len(end_points):,} public street ends")
        rail_geoms = load_rail(DATA_DIR / "raw" / f"{RAIL_KEY}.geojson")
        if rail_geoms is None:
            print(f"s4: raw/{RAIL_KEY}.geojson absent -- a railroad between a lot line and "
                  f"its street is not read")
        tree_rail = STRtree(rail_geoms) if rail_geoms is not None and len(rail_geoms) else None
        print(f"s4: {int(sum(k is not None for k in all_limited)):,} freeway and ramp segments, "
              f"{0 if rail_geoms is None else len(rail_geoms):,} railroad lines")
    else:
        way_geoms, tree_ways = None, None
        all_limited = all_plain = way_limited = rail_geoms = tree_rail = None
        end_points, end_bearings, tree_end = [], None, None
        ground_geoms = tree_ground = known = None
    thr = rules.defaults.street_threshold_ft
    tol = rules.defaults.simplify_tolerance_ft
    alley_is_street = {
        name: j.alley_is_street for name, j in rules.jurisdictions.items()
    }

    print(
        f"s4: classifying {len(lots):,} lots against {len(street_geoms):,} street "
        f"segments and {len(alley_geoms):,} alley segments; the alley edges are "
        f"measured against {int(lot_private.sum()):,} private lots, looking through "
        f"{int((~lot_private).sum()):,} right-of-way polygons"
    )
    results = []
    for n, (geom, juris, tlid) in enumerate(zip(lots["geom"], lots["jurisdiction"], lots["TLID"].astype(str))):
        if alley_is_street.get(juris, False):
            # No alley is told apart here, but the street lines are still
            # cut where they stop abutting the street (`_street_touch`).
            results.append(classify_lot(
                geom, tree_all, all_geoms, thr, tol,
                lot_tree=tree_lots, lot_geoms=lot_geoms, lot_private=lot_private,
                way_tree=tree_ways, way_geoms=way_geoms, lot_barrier=lot_barrier,
                street_limited=all_limited, street_plain=all_plain, way_limited=way_limited,
                rail_tree=tree_rail, rail_geoms=rail_geoms,
                end_tree=tree_end, end_points=end_points, end_bearings=end_bearings,
                ground_tree=tree_ground, ground_geoms=ground_geoms, unbuilt=args.unbuilt,
                known=known, tlid=tlid,
            ))
        else:
            results.append(classify_lot(
                geom, tree_streets, street_geoms, thr, tol,
                alley_tree=tree_alleys, alley_geoms=alley_geoms,
                lot_tree=tree_lots, lot_geoms=lot_geoms, lot_private=lot_private,
                way_tree=tree_ways, way_geoms=way_geoms, lot_barrier=lot_barrier,
                street_limited=None if all_limited is None else all_limited[~is_alley],
                street_plain=None if all_plain is None else all_plain[~is_alley],
                way_limited=way_limited, rail_tree=tree_rail, rail_geoms=rail_geoms,
                end_tree=tree_end, end_points=end_points, end_bearings=end_bearings,
                ground_tree=tree_ground, ground_geoms=ground_geoms, unbuilt=args.unbuilt,
                known=known, tlid=tlid,
            ))
        if n and n % 20000 == 0:
            print(f"  {n:,}/{len(lots):,}")

    # The odd-shaped lots the screen labels itself (Steph 2026-12-05,
    # rulings.yaml 2026-12-05-odd-shapes-screen-decides): each place's own
    # reading of its rear and side lot lines (flats/config/lot_lines.yaml).
    lot_lines = load_lot_lines()
    for n, (geom, juris, zraw) in enumerate(zip(lots["geom"], lots["jurisdiction"], lots["zone_raw"])):
        r = results[n]
        if r["tier"] != "C":
            continue
        place = lot_lines_for(lot_lines, juris)
        j = rules.jurisdictions.get(juris)
        rule = j.rule_for(zraw) if j is not None else None
        results[n] = screen_labels(r, place["mode"], geom=geom, side_over=side_over_rear(rule),
                                   held_why=place["why"])
    from collections import Counter as _LCounter

    _labelled = _LCounter(r["lines_mode"] for r in results if r.get("lines_mode"))
    print("s4 odd-shaped lots labelled by the screen: "
          + (", ".join(f"{m} {v:,}" for m, v in sorted(_labelled.items())) or "none")
          + f"; still tier C: {sum(1 for r in results if r['tier'] == 'C' and not r.get('lines_mode')):,}")

    lots["tier"] = [r["tier"] for r in results]
    # Which reading labelled an odd-shaped lot's lines (`screen_labels`),
    # carried onto FLATS's GEOM-LINES-BY-RULE flag; empty where s4's own
    # classes stand. And the imaginary rear lot lines the envelope also
    # takes the rear setback from, where that reading draws them.
    lots["lines_by"] = [r.get("lines_by", "") for r in results]
    lots["rear_lines_json"] = [json.dumps(r["rear_lines"]) if r.get("rear_lines") else None
                               for r in results]
    # Why a tier-C lot is C (`classify_lot`), carried onto FLATS's
    # GEOM-UNREADABLE flag; empty on every other tier.
    lots["tier_why"] = [r.get("tier_why", "") for r in results]
    lots["edges_json"] = [json.dumps(r["edges"]) for r in results]
    lots["front_bearings_json"] = [json.dumps(r["front_bearings"]) for r in results]
    lots["frontage_ft"] = [r["frontage_ft"] for r in results]
    # Parallel to edges_json: per alley edge, a ray every few feet along it
    # that found the alley (1) or did not (0); null on every other edge.
    lots["alley_cover_json"] = [json.dumps(r["alley_cover"]) for r in results]

    # Parallel to edges_json: ``street``, ``unbuilt``, ``path``, ``strip`` or ``jog`` on a line only
    # the public ground along it made a street line, ``alley`` on one it made
    # an alley line (`_open_ground`, `_what_ground`).
    lots["open_ground_json"] = [json.dumps(r.get("open_ground") or [None] * len(r["edges"])) for r in results]

    # What kind of way makes each street edge one: a public street, a
    # private drive the line abuts, or a drive on other land that no code
    # calls a street (`street_kinds`).
    if all_types is None:
        print("s4 street kinds: s1_streets has no 'type' column -- street_kind_json left null")
        ways = [None] * len(results)
    else:
        by_street = (tree_streets, street_geoms, all_types[~is_alley])
        by_all = (tree_all, all_geoms, all_types)
        ways = [by_all if alley_is_street.get(j, False) else by_street for j in lots["jurisdiction"]]
    kinds = street_kinds(results, lots["geom"], lots["TLID"].astype(str), ways, thr,
                         tree_lots, lot_geoms, lot_private, lot_built, fabric_tlid,
                         lot_tract)
    kinds = with_way_kinds(kinds, results)
    lots["street_kind_json"] = [None if k is None else json.dumps(k) for k in kinds]
    if all_types is not None:
        from collections import Counter as _KCounter

        _k = _KCounter(x for k in kinds if k for x in k if x)
        _off = lots.assign(_o=[bool(k) and any(x in ("drive_on_lot", "drive_off_lot") for x in k) for k in kinds])
        per = _off.groupby("jurisdiction")["_o"].sum()
        print(f"s4 street kinds: street edges {dict(_k)}; lots with a street edge only a drive "
              f"on other land makes: " + ", ".join(f"{j} {int(v):,}" for j, v in per[per > 0].items()))

    # What zone lies across each lot line that is not a street lot line,
    # from the fabric with s2's zones on it. One bulk query for the county.
    print("s4: reading the zone across every non-street edge ...")
    across = neighbour_zones(results, tree_lots, lot_geoms, lot_private,
                             fabric_juris, fabric_zone, fabric_split)
    lots["neighbour_zones_json"] = [json.dumps(a) for a in across]
    _asked = sum(1 for a in across if any(e is not None for e in a))
    _whole = sum(1 for a in across if any(e is not None for e in a)
                 and all(e is None or (e["split"] == 0 and e["none"] == 0) for e in a))
    _edges = sum(1 for a in across for e in a if e is not None)
    _blank = sum(1 for a in across for e in a if e is not None and not e["z"])
    _mixed = sum(1 for a in across for e in a if e is not None and len(e["z"]) > 1)
    print(f"s4 neighbour zones: {_asked:,} lots with a non-street edge, every edge "
          f"resolved on {_whole:,}; {_edges:,} edges, {_blank:,} with no zoned "
          f"neighbour at all, {_mixed:,} with more than one zone across them")

    # What zone lies across the street from every street edge -- the far
    # side of the right-of-way, from the same fabric (`street_across`).
    print("s4: reading the zone across the street from every street edge ...")
    streets_across = street_across(results, tree_lots, lot_geoms, lot_private,
                                   fabric_juris, fabric_zone, fabric_split)
    lots["street_across_json"] = [json.dumps(a) for a in streets_across]
    _f = [e for a in streets_across for e in a if e is not None]
    _fw = sum(1 for e in _f if e["split"] == 0 and e["none"] == 0 and e["near"] == 0)
    print(f"s4 street across: {len(_f):,} street edges, every ray resolved on {_fw:,}; "
          f"{sum(1 for e in _f if not e['z']):,} with no zoned lot across at all, "
          f"{sum(1 for e in _f if e['near']):,} with a lot nearer than "
          f"{STREET_ACROSS_MIN_FT:.0f} ft")

    # What ORCA land lies across the same lines, where the snapshot carries
    # the layer. Absent, the column is null on every lot and FLATS leaves
    # `abuts_park` unasked: a layer nobody loaded grades as nothing, not as
    # "no park here".
    orca = load_orca(DATA_DIR / "raw" / f"{ORCA_KEY}.geojson")
    if orca is None:
        print(f"s4 park across: raw/{ORCA_KEY}.geojson absent -- park_across_json left null")
        lots["park_across_json"] = None
    else:
        parks = park_across(results, *orca)
        lots["park_across_json"] = [json.dumps(a) for a in parks]
        from collections import Counter as _Counter

        _kinds = _Counter(k for a in parks for e in a if e is not None for k in e["k"])
        _park_lots = sum(1 for a in parks if any(e is not None and "Park" in e["k"] for e in a))
        print(f"s4 park across: {len(orca[0]):,} ORCA units; edges by unit type across "
              f"them: {dict(_kinds)}; {_park_lots:,} lots with a Park unit across a line")
    # The alley's width, and the edges that were near an alley's centreline
    # with no alley across them. Printed per city so a city whose alleys
    # the file draws strangely would show as one that lost every alley.
    lots["alley_width_ft"] = [
        float("nan") if r["alley_width_ft"] is None else r["alley_width_ft"]
        for r in results
    ]
    _w = lots["alley_width_ft"].to_numpy(dtype=float)
    _dem = np.array([r["alley_edges_demoted"] for r in results])
    if np.isfinite(_w).any():
        print(f"s4 alley width measured on {int(np.isfinite(_w).sum()):,} lots: "
              f"p10 {np.nanpercentile(_w, 10):.0f}, p50 {np.nanpercentile(_w, 50):.0f}, "
              f"p90 {np.nanpercentile(_w, 90):.0f} ft; under 20 ft on "
              f"{int((_w < 20).sum()):,}")
    if _dem.any():
        per = (lots.assign(_d=_dem).groupby("jurisdiction")["_d"]
               .agg(["sum", lambda s: int((s > 0).sum())]))
        print("s4 alley edges demoted (near a centreline, no alley across the edge): "
              + ", ".join(f"{j} {int(r['sum']):,} on {int(r.iloc[1]):,} lots"
                          for j, r in per[per["sum"] > 0].iterrows()))

    # Whether the front lot line lies on a cul-de-sac bulb: the chords on a
    # circle of a turnaround's radius, turning toward the street, with a
    # street ending inside the circle. Happy Valley's district tables and
    # Wilsonville's PDR-3, PDR-4 and RN ask such a lot less street frontage
    # than an interior lot (`ZoneRule.min_frontage_cul_de_sac_ft`), and s7
    # applies that row only where this is True. Taken in every city, so the
    # count means the same thing everywhere; it switches nothing where the
    # zone states no such row.
    lots["fronts_cul_de_sac"] = [
        fronts_cul_de_sac(r["edges"], tree_dead, dead_points) for r in results
    ]
    _cds = lots["fronts_cul_de_sac"].to_numpy(dtype=bool)
    if _cds.any():
        per = lots.assign(_c=_cds).groupby("jurisdiction")["_c"].sum()
        print(f"s4 lots fronting a cul-de-sac bulb: {int(_cds.sum()):,} "
              f"({len(dead_points):,} street ends): "
              + ", ".join(f"{j} {int(v):,}" for j, v in per[per > 0].items()))

    # Lot WIDTH and lot DEPTH, where a city's code defines them -- two
    # different lines on the same parcel from the frontage measured above, and
    # from each other. Taken here because this is where the edges are
    # classified; NaN where the city defines no measure, or where the shape
    # declines to be measured. `lotdims.py` carries the definitions, the
    # citations and the refusals.
    #
    # One call per lot, not one per axis, and that is the point. Where the
    # city lets the applicant choose the front lot line, the lot conforms if
    # ONE front satisfies BOTH standards -- a corner lot that is wide enough
    # facing north and deep enough facing east conforms to neither -- so the
    # zone's width and depth floors go in with the geometry and `pick` chooses
    # a single front against both. The front setback goes in too, because two
    # of the six width forms are taken at the building line rather than the
    # kerb, and both are banded by lot area in the zones that state them.
    #
    # Until 2026-09-11 the width was taken in its own pass with no standard
    # and no setback, which refused Milwaukie's and Gresham's form outright
    # and, under `applicant_choice`, reported the most generous depth rather
    # than the depth of the front the lot would actually be built to face.
    #
    # A city whose code prints a SECOND width row on another line
    # (`extra_width_measures`: West Linn's front lot line beside its average,
    # Wilsonville's mean beside its building line, FOLLOWUPS 234) has that
    # width taken too, facing the same front, into `lot_widths_json`
    # ({measure: feet}). FLATS's bridge says which of its rows each line
    # answers; a width nobody took holds the lot there, never passes it.
    widths, depths, more = [], [], []
    for juris, zraw, area, geom, r in zip(
        lots["jurisdiction"], lots["zone_raw"], lots["area_sqft"],
        lots["geom"], results,
    ):
        j = rules.jurisdictions.get(juris)
        if j is None or not (j.lot_width_measure or j.lot_depth_measure or j.extra_width_measures):
            widths.append(float("nan"))
            depths.append(float("nan"))
            more.append(None)
            continue
        rule = j.rule_for(zraw)
        a = None if area is None else float(area)
        terms = _dimension_terms(j, rule, a)
        # A lot the screen labelled is measured by the same definition, as
        # an odd shape (Steph 2026-12-06, `measure_tier`, lotdims "Odd-shaped
        # lots"): each form only where it names one line; a flag lot not.
        tier, odd = measure_tier(r, geom, terms["min_width_ft"])
        o = dimensions(geom, r["edges"], r["front_bearings"], tier, odd=odd, **terms)
        every = None if o is not None else dimension_bounds(
            geom, r["edges"], r["front_bearings"], tier, odd=odd, **terms
        )
        widths.append(
            float("nan") if o is None or o.width_ft is None else o.width_ft
        )
        depths.append(
            float("nan") if o is None or o.depth_ft is None else o.depth_ft
        )
        more.append(_extra_json(o, j, every))
    lots["lot_width_ft"] = widths
    lots["lot_depth_ft"] = depths
    lots["lot_widths_json"] = more
    measured = int(np.isfinite(np.array(widths, dtype=float)).sum())
    print(f"s4 lot width measured on {measured:,} lots")
    deep = int(np.isfinite(np.array(depths, dtype=float)).sum())
    print(f"s4 lot depth measured on {deep:,} lots")

    # The same lot read without the street edges only a drive makes: FLATS
    # screens it both ways where the drive's standing is in doubt and keeps
    # the worse answer (`drive_readings`). Measured here, on the same terms
    # as the first reading -- the zone and the park across every line, the
    # bulb, the width and depth against the fronts that are left.
    readings = limited_readings(results, kinds, drive_readings(results, kinds))
    _lim = lots.assign(_l=[bool(g) and "limited" in g for g in readings]).groupby("jurisdiction")["_l"].sum()
    print("s4 lots with a street edge only a freeway, a ramp or a way across a railroad makes: "
          + (", ".join(f"{j} {int(v):,}" for j, v in _lim[_lim > 0].items()) or "none"))
    flat = [(li, key, alt) for li, got in enumerate(readings) if got for key, alt in got.items()]
    sans: list = [None] * len(results)
    if flat:
        alts = [alt for _li, _key, alt in flat]
        alt_across = neighbour_zones(alts, tree_lots, lot_geoms, lot_private,
                                     fabric_juris, fabric_zone, fabric_split)
        alt_parks = park_across(alts, *orca) if orca is not None else [None] * len(alts)
        geoms = list(lots["geom"])
        juris_l, zone_l, area_l = (list(lots[c]) for c in ("jurisdiction", "zone_raw", "area_sqft"))
        for (li, key, alt), zacross, parks in zip(flat, alt_across, alt_parks):
            w = d = None
            j = rules.jurisdictions.get(juris_l[li])
            widths_more = None
            if alt["tier"] != "D" and j is not None and (
                j.lot_width_measure or j.lot_depth_measure or j.extra_width_measures
            ):
                rule = j.rule_for(zone_l[li])
                a = None if area_l[li] is None else float(area_l[li])
                terms = _dimension_terms(j, rule, a)
                tier, odd = measure_tier(alt, geoms[li], terms["min_width_ft"])
                o = dimensions(geoms[li], alt["edges"], alt["front_bearings"], tier,
                               odd=odd, **terms)
                if o is not None:
                    w, d = o.width_ft, o.depth_ft
                every = None if o is not None else dimension_bounds(
                    geoms[li], alt["edges"], alt["front_bearings"], tier, odd=odd, **terms
                )
                widths_more = _extra_json(o, j, every)
            if sans[li] is None:
                sans[li] = {}
            sans[li][key] = {
                "tier": alt["tier"],
                "tier_why": alt.get("tier_why", ""),
                "lines_by": alt.get("lines_by", ""),
                "rear_lines": alt.get("rear_lines") or None,
                "edges": alt["edges"],
                "front_bearings": alt["front_bearings"],
                "frontage_ft": alt["frontage_ft"],
                "alley_cover": alt["alley_cover"],
                "alley_width_ft": alt["alley_width_ft"],
                "lot_width_ft": w,
                "lot_depth_ft": d,
                "lot_widths_json": widths_more,
                "fronts_cul_de_sac": bool(fronts_cul_de_sac(alt["edges"], tree_dead, dead_points))
                if alt["edges"] else False,
                "neighbour_zones": zacross,
                "park_across": parks,
            }
    lots["sans_drive_json"] = [None if s is None else json.dumps(s) for s in sans]
    if flat:
        _sd = lots.assign(_s=[s is not None for s in sans]).groupby("jurisdiction")["_s"].sum()
        print("s4 second readings without drive streets: "
              + ", ".join(f"{j} {int(v):,}" for j, v in _sd[_sd > 0].items()))

    from collections import Counter

    print("s4 tier distribution:", dict(Counter(lots["tier"])))
    with_alley = sum(1 for r in results if any(e[4] == "A" for e in r["edges"]))
    print(f"s4 lots with an alley edge (class A): {with_alley:,}")
    if args.out is not None:
        lots.drop(columns=["geom"]).to_parquet(args.out, index=False)
        print(f"s4: wrote {len(lots):,} lots to {args.out}; s4_lots untouched")
        return
    write_stage(lots, "s4_lots")
    print("s4 done.")


if __name__ == "__main__":
    main()
