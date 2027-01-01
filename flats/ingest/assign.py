"""One answer for every lot in the county: the screen's where it measured, ``unknown`` with a reason where it did not.

The bridge (:mod:`flats.ingest.quadfit`) writes a row per lot x design for the
lots quadfit measured. The normalize stage (:mod:`flats.ingest.normalize`) lists
every lot in the snapshot. This stage joins the two into one run directory the
loader's ``export`` consumes, so the page can show all of the county and say,
for each lot it cannot colour, why:

* a lot the bridge screened keeps its rows, untouched;
* a lot with a **gate** from normalize (``JURISDICTION_NOT_ENCODED``,
  ``JURISDICTION_OFF``, ``OUTSIDE_UGB``, ``NO_ZONE``, ``ZONE_NOT_ENCODED``,
  ``ZONE_POCKET``, ``ZONE_UNENCODABLE``, ``ZONE_TO_READ``) gets one synthetic
  ``unknown`` row per design carrying that reason -- the same vocabulary the
  resolver uses when the screen itself finds a zone it cannot hold --
  except where ``flats/config/unscreened.yaml`` (:mod:`flats.ingest.unscreened`,
  Steph 2026-12-05) answers the gate: a lot **outside the growth boundary**
  (which beats city limits, measured or not) and a **Lake Oswego** lot are
  RED with their flag and bind, as screened and as signed, a measured one's
  rows set aside; a switched-off small city and an unencoded city stay
  ``unknown`` with a flag that says why;
* a lot with no gate in a zone whose rules FORBID the building
  (``quadplex_allowed: false``, settled -- no condition turns it true) gets
  the screen's own use-gate answer without a measurement: ``if_signed`` RED
  with ``USE_PROHIBITED`` (yellow where the zone lists a conditional-use path),
  and as screened whatever the resolution's trust allows -- ``unknown`` /
  ``RULE_UNVERIFIED`` until the zone's use line is signed, exactly as a
  measured lot in that zone reads. The screen returns RED at the use gate
  before it reads a setback (:func:`flats.score.screen.screen`), so a
  measurement would have changed nothing; and quadfit's filter drops these
  lots before measuring them for the same reason;
* a **pocket** lot (normalize's ``rules_layer``: another layer's zoning on
  this layer's map) goes through the same two lines under that layer -- its
  use gate, its layer id on the row -- and keeps its own jurisdiction; a
  pocket lot the bridge measured under another layer or zone than normalize
  reads has its rows set aside and reads as unmeasured
  (:func:`pocket_disagreements`, ``quadfit:pocket_zone_disagrees``);
* a lot on **institutional land** (:mod:`flats.ingest.institutional`: a
  school, park, hospital, utility, airport, rail line, mall... -- Steph
  2026-10-06, FOLLOWUPS 47) is RED with ``INSTITUTIONAL_USE`` whatever else
  it would have read, measured or not, gated or not: its rows are the
  reading's, not the screen's. Churches and charities are not in the
  reading and stay screened;
* a **cemetery** lot (:mod:`flats.ingest.cemetery`, FOLLOWUPS 347: OpenStreetMap,
  Metro's Cemetery class, the tax lot record's own words) is institutional
  land too, RED on the same terms and at the same share, read here against
  the lot table on every run. Where graves lie, or may, on less of the lot
  its answer stands but is held YELLOW (``CEMETERY_ON_LOT``);
* **shop ground** (:mod:`flats.ingest.retail_land`, FOLLOWUPS 543: OpenStreetMap's
  ``landuse=retail``) over half the lot or more holds its answer YELLOW
  (``RETAIL_LAND``) until a person has looked at what stands there; a **car
  business** is held (``GROUND_CLEANUP``), and a **small shop** is held
  (``SHOP_VALUE_IN_BUSINESS``) unless the county's values put the worth in the land
  or the building is mainly homes; a **car park** an office, church or homes next
  door use, and an office or church on the lot, are notes (``CAR_PARK_IN_USE``,
  ``BUILDING_IN_USE``);
* a GREEN the county codes as a **car trade**, or the state lists for **underground
  tanks**, is held (``GROUND_CLEANUP``, :mod:`flats.ingest.car_trade`, FOLLOWUPS 621)
  until a person has looked at it;
* a lot whose only way in is a **mapped alley no car can get through** is RED
  (:mod:`flats.ingest.blocked_alley`, ``ALLEY_BLOCKED``); one whose alley is only
  grass, or could not be seen, carries a note (``ALLEY_SURFACE``);
* a lot **made by a middle housing land division** may hold one home, so it is RED
  (:mod:`flats.ingest.middle_parcels`, FOLLOWUPS 670, ``ONE_HOME_PARCEL``); one whose plat is
  signed but not on record, or that no record says the kind of, is held YELLOW
  (``MIDDLE_PARCEL_UNREAD``);
* a **Portland lot whose only street nobody's crews keep up**, by the city's own
  map, is held YELLOW (:mod:`flats.ingest.maintained_street`, FOLLOWUPS 608,
  ``STREET_NOT_MAINTAINED``), and so is one whose street that map does not answer
  for (``STREET_UPKEEP_UNREAD``);
* a GREEN lot that works **only as four townhouses, each on its own new lot**, in a
  Portland business zone is asked the street line each new lot must have, off its drawn
  plan (:mod:`flats.ingest.unit_lots`, FOLLOWUPS 615): held YELLOW where one of the four
  has none (``NEW_LOT_NO_STREET_LINE``) or nothing measured it;
* a lot whose only street, or whose drive as drawn, is a **private road on a public
  body's, a school's or a utility's own land** (a park's entrance road) is held YELLOW
  (:mod:`flats.ingest.public_road`, FOLLOWUPS 619, ``ROAD_ON_PUBLIC_LAND``): the right
  to use it is not assumed there;
* a GREEN lot with a street of its own whose drive as drawn opens onto **another plat's
  private road** is held YELLOW (:mod:`flats.ingest.plat_road`, FOLLOWUPS 619,
  ``ROAD_OF_ANOTHER_PLAT``);
* a GREEN lot with a **building over the line** to the lot next door is held YELLOW
  until a person has looked (:mod:`flats.ingest.building_across`, FOLLOWUPS 632 and 669,
  ``BUILDING_ACROSS_UNREAD``); one home on two lots is a note;
* a GREEN lot in a block where the **county's lot map looks shifted** is held YELLOW until its
  plan has been checked on the true ground (:mod:`flats.ingest.map_shift`, FOLLOWUPS 662,
  ``MAP_SHIFT_UNREAD``); a lot that was read carries a note to get a survey;
* a GREEN lot whose drawn plan stands on **ground a neighbour drives over** is held YELLOW
  (:mod:`flats.ingest.way_beside`, FOLLOWUPS 642); a plan clear of it carries a note;
* a GREEN lot whose **fire truck comes by a street no record gives a width for** is asked
  the streets read on photos (:mod:`flats.ingest.street_width`, FOLLOWUPS 648): held YELLOW
  where the street, or the way to it, looks under 20 ft, is not settled or was never read
  (``STREET_WIDTH_NOT_PROVEN``); a GREEN or YELLOW lot whose only way in is surely under 20 ft
  is RED (``STREET_UNDER_20``, Steph 2026-12-31);
* a lot where **the fast split into four for-sale lots cannot be had**, by its own zone or by
  100 sq ft of it in another, is held YELLOW (:mod:`flats.ingest.fast_split`, FOLLOWUPS 614,
  ``FAST_SPLIT_UNAVAILABLE``, Steph 2026-12-31: Portland's commercial and mixed-use land is
  condo land from 2027-01-01);
* a **measured lot the county roll values at $0** in a block that is not new,
  or that the state values: held YELLOW, it may be common or utility land
  (``MAY_BE_COMMON_LAND``, :func:`flats.geom.roll.unsold_hold`);
* a lot whose RED the **owner of record** takes away
  (:mod:`flats.geom.owner_record`, FOLLOWUPS 397: our roll copy or an outline
  says public or common land, the region's newer record a private owner and a
  value) is not RED but screened; it and a lot the record says is not a
  private owner's to sell are held YELLOW by :mod:`flats.ingest.owner_holds`;
* a lot the **county tax roll** rules out (:mod:`flats.geom.roll`: public land
  by roll code, a tract or common parcel, open space, a parcel valued at $0
  -- Steph 2026-10-09, FOLLOWUPS 59, "All red") is RED with ``COUNTY_ROLL_RED``
  on the same terms: read here from the lot table, whatever the reading file
  holds, so the colour never depends on it. Churches and charities stay.
  Whether public land is bare reads the footprint map beside the roll
  (``occupancy``, the occupancy build; FOLLOWUPS 64 round 5): without it the
  roll's building area alone says built, the conservative answer;
* a lot with no gate that quadfit still did not measure gets ``NOT_MEASURED``
  plus the step of quadfit's structural filter that dropped it
  (``s3_dropped.csv``: ``sliver_area``, ``too_narrow_20ft``,
  ``zone_not_in_rules``, ...), or ``unknown`` when no step claims it.

**Church land** (``church``, :mod:`flats.ingest.church`, FOLLOWUPS 293) is
read and named in ``meta.json``, never answered: it changes no row and no
colour. The scan lists read it from there -- a church lot is never put on
hold (:mod:`flats.ingest.sleep`) -- and the Lots page filters on it.

A synthetic ``unknown`` row is ``unknown`` both as screened and ``if_signed``:
signing the rules changes nothing for a lot nobody measured. It carries no
fit, no stalls, no checks -- the loader stores exactly that, and the page
reads the reason from ``checks.reasons`` the way it reads the screen's.

Nothing here measures. The screen's rows pass through byte for byte; the
synthetic rows say "not answered, because" -- or, for a forbidden use, the
one answer the code gives without a tape measure. If the two universes
disagree -- a lot the bridge measured that the snapshot's lot table lacks --
normalize's ``excluded.csv.gz`` is asked first: a lot it names (a
condominium unit record, a right-of-way pseudo-lot, a stacked duplicate) is
not land whoever measured it, so its rows are dropped and counted by reason
in ``meta.json``; a lot it does not name is a real disagreement, reported by
count and kept (the loader takes its lot record from quadfit's stage file,
as it always has). The September copy's first assign found 2,001 of the
first kind and none of the second: quadfit's s1 keeps condominium units the
roll's property code names because its own condo test looks for stacked
geometry.

Outputs under ``--out``: ``lots.parquet`` (the bridge's columns), ``meta.json``
(the bridge's, plus ``snapshot_date``, ``normalized``, ``new_zones``, the
funnel and the counts by reason), ``summary.md``.

**The lot table has to be the one today's rules would write**: the command
line checks every lot's place, zone and gate first and stops when any differs
(:mod:`flats.ingest.lot_table`, FOLLOWUPS 356).

Runs on the analysis host::

    python -m flats.ingest.assign --normalized data/flats/normalized/2026-09-18 \\
        --bridge /root/bridge_sep --quadfit-dir data/quadfit_2026-09-18 --out /root/assign_sep
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterable

from flats.ingest.institutional import INSTITUTIONAL_USE, ROLL_RED
from flats.ingest.lot_table import require_current
from flats.ingest.normalize import GATES, EXCLUDED_COLUMNS

#: The reason on a lot that passed every gate and still has no measurement.
NOT_MEASURED = "NOT_MEASURED"
#: The screen's own word for a zone that forbids the building (``flats.score.screen``).
USE_PROHIBITED = "USE_PROHIBITED"
#: A lot too small or too narrow for the building, by arithmetic alone.
POD_CANNOT_FIT = "POD_CANNOT_FIT"
REASONS = (*GATES, NOT_MEASURED, USE_PROHIBITED, INSTITUTIONAL_USE, ROLL_RED, POD_CANNOT_FIT)
#: The reason a measured lot the roll values at $0 is held YELLOW on, and its
#: flag (:func:`flats.geom.roll.unsold_hold`, FOLLOWUPS 389).
MAY_BE_COMMON_LAND = "MAY_BE_COMMON_LAND"
COMMON_LAND_FLAG = "LOT-MAY-BE-COMMON-LAND"
#: The quadfit step named on a pocket lot whose measurement was set aside
#: because quadfit measured it under another layer or zone than normalize
#: reads (:func:`pocket_disagreements`).
POCKET_DISAGREES = "pocket_zone_disagrees"

#: quadfit's s3 drops a lot whose outline has no point 10 ft from every edge
#: (``NARROW_TEST_BUFFER_FT = -10``): no 20 ft circle fits. A rectangle whose
#: shorter side is at least this wide holds a circle of that diameter, so such
#: a lot cannot take it. Pinned to s3's own constant by a test.
QUADFIT_NARROW_TEST_FT = 20.0
#: The area on record and the outline's own area differ by rounding; a lot is
#: only called too small when it is under the footprint by more than this.
AREA_TOLERANCE = 0.98

#: ``(triage as screened, its reasons, if_signed, its reasons)`` for a lot in
#: a zone that forbids the building; what :func:`use_gate` answers.
UseGate = tuple[str, str, str, str]


class _Answered(tuple):
    """A use-gate answer that also carries the relief policy's outcome for
    the use there, so the row's bind can log the path. Compares as the
    plain four-tuple."""

    relief: Any = None
    #: The quote of the zone's ``quadplex_allowed`` value, for the bind's cite.
    quote: str | None = None

    def __new__(cls, answer: UseGate, relief: Any, quote: str | None = None) -> _Answered:
        made = super().__new__(cls, answer)
        made.relief = relief
        made.quote = quote
        return made

#: Columns a bridge row carries (``flats.ingest.quadfit.row_for``); a synthetic
#: row fills the same ones so the frame stays rectangular.
ROW_COLUMNS = (
    "TLID",
    "jurisdiction",
    "zone",
    "layer_id",
    "tier",
    "design",
    "rule_verdict",
    "triage",
    "if_signed",
    "reasons",
    "if_signed_reasons",
    "head",
    "dominant",
    "failing",
    "unchecked",
    "ask",
    "fits",
    "fit_slack_ft",
    "stalls_charged",
    "stalls_seated",
    "parking_band",
    "tight_fit",
    "warnings",
    "fit_column",
    "front_deg",
    "side_street_lane",
    "fit_best_depth_ft",
    "fit_required_ft",
    "fit_across_ft",
    "fit_court_shape",
    "fit_court_across_ft",
    "fit_angle_deg",
    "fit_orientation",
    "lot_sqft",
    "frontage_ft",
    "lot_width_ft",
    "lot_depth_ft",
    "observed",
    "assumed_leaning",
    "unknown_leaning",
    "angles",
    "step_deg",
    "envelope_sqft",
    "envelope_source",
    "drawing",
    "fire_route_ft",
    "steep_sqft",
    "steep_source",
    "steep_blocks",
    "steep_unconfirmed",
    "site_grade_pct",
    "site_grade_source",
    "colour",
    "flags",
    "binds",
    "margins",
    "room_width_ft",
    "room_depth_ft",
    "room_both_ft",
    "sidewalk_easement_ft",
    "forms",
    "foundation_cap",
    "flag_shape",
    # The screen's public sewer reading (flats.geom.sewer.ROW_*), for the lot page.
    "sewer_service",
    "sewer_service_main_ft",
    "sewer_service_why",
)

#: The flag type each gate raises on a lot the bridge never measured
#: (``flats/config/flags.yaml``, "lots the bridge never measured").
GATE_FLAG = {
    "JURISDICTION_NOT_ENCODED": "JURISDICTION-NOT-ENCODED",
    "JURISDICTION_OFF": "JURISDICTION-OFF",
    "OUTSIDE_UGB": "OUTSIDE-UGB",
    "NO_ZONE": "ZONE-MISSING",
    "ZONE_NOT_ENCODED": "ZONE-NOT-ENCODED",
    "ZONE_POCKET": "ZONE-POCKET",
    "ZONE_UNENCODABLE": "ZONE-UNENCODABLE",
    "ZONE_TO_READ": "ZONE-TO-READ",
    NOT_MEASURED: "LOT-NOT-MEASURED",
}


def _parts(lot: dict[str, Any]) -> dict[str, Any]:
    """What a synthetic row's flag keys are made of. A city no layer holds
    is named the way the loader names it (``juris_city:<name>``)."""
    city = str(lot.get("juris_city") or "").strip().lower()
    return {
        "jurisdiction": lot.get("rules_layer") or lot.get("jurisdiction") or (f"juris_city:{city}" if city else "(none)"),
        "zone": lot.get("zone") or "(none)",
        "lot": str(lot["tlid"]).rstrip(),
    }


def _plan(flags: list[Any], binds: list[Any], *, quotes: dict[str, str] | None = None) -> dict[str, Any]:
    """The flag plan's three columns for a synthetic row. Each reason is
    written with what it rests on (:mod:`flats.score.cites`), after the
    colour is taken from the reasons without it."""
    from flats.score import cites
    from flats.score import flags as flag_plan

    flag_plan.validate(flags)
    return {
        "colour": flag_plan.colour(binds, flags).value,
        "flags": flag_plan.dumps(cites.cited(flags)),
        "binds": flag_plan.dumps(cites.cited(binds, quotes=quotes)),
    }


def synthetic_row(lot: dict[str, Any], design: str, reason: str, step: str | None = None) -> dict[str, Any]:
    """The ``unknown`` row for one unmeasured lot x design."""
    reasons = reason if step is None else f"{reason},quadfit:{step}"
    return {
        **{c: None for c in ROW_COLUMNS},
        "TLID": lot["tlid"],
        "jurisdiction": lot.get("jurisdiction"),
        "zone": lot.get("zone"),
        # A pocket lot is screened under the layer whose zoning it carries.
        "layer_id": lot.get("rules_layer") or lot.get("jurisdiction"),
        "design": design,
        "triage": "unknown",
        "if_signed": "unknown",
        "reasons": reasons,
        "if_signed_reasons": reasons,
        "head": "",
        "failing": "",
        "unchecked": "",
        "fits": False,
        "lot_sqft": lot.get("area_sqft"),
        "observed": "{}",
        "assumed_leaning": "",
        "unknown_leaning": "",
        # A use-gate row (:func:`prohibited_row`) writes its own.
        **(_gate_plan(lot, reason) if reason in GATE_FLAG else {}),
    }


def _gate_plan(lot: dict[str, Any], reason: str) -> dict[str, Any]:
    """A gated lot's flag plan: the gate's own flag, or the ruling's answer
    where ``flats/config/unscreened.yaml`` gives one (Steph 2026-12-05) --
    its flag with the reason in words, and for a RED answer its bind and a
    red verdict both as screened and as signed."""
    from flats.ingest.unscreened import load as load_unscreened
    from flats.score import flags as flag_plan

    plan = load_unscreened().plan_for(lot, reason)
    if plan is None:
        return _plan([flag_plan.make(GATE_FLAG[reason], reason, _parts(lot))], [])
    flag = flag_plan.make(plan.flag, reason, _parts(lot), source=plan.source)
    if not plan.red:
        return _plan([flag], [])
    bind = flag_plan.Bind(str(plan.bind), None, None, None, source=plan.source)
    return {"triage": "red", "if_signed": "red", **_plan([flag], [bind])}


def _gate_flag(lot: dict[str, Any], reason: str) -> Any:
    from flats.score import flags as flag_plan

    return flag_plan.make(GATE_FLAG[reason], reason, _parts(lot))


def use_gate_for(rules: Any, relief: Any) -> Callable[[str, str], UseGate | None]:
    """The screen's use gate as a function of ``(layer_id, zone)``, memoised.

    Mirrors the two lines of :func:`flats.score.screen.screen` that decide it:
    ``quadplex_allowed`` resolved ``False`` with no lever that could turn it
    true (none at all, or every combination of them also ``False``) is a
    settled prohibition; RED unless the relief policy lists a
    conditional-use path for the use there, in which case yellow. As screened,
    the answer is the signed one only when the resolution is trusted; until
    the use line is signed it is ``unknown`` with the resolution's own reason,
    which is what every measured lot in the zone reads too.
    """
    from flats.rules.resolver import Verdict as RuleVerdict

    memo: dict[tuple[str, str], UseGate | None] = {}

    def _false_on_every_lever(layer_id: str, zone: str, use: Any) -> bool:
        # A prohibition whose every exception is also a prohibition is still
        # settled: Hillsboro SCR-OTC is false, and false again on a flag lot;
        # Sandy R-1 is false, and false on unit lots. Without this the lever
        # alone kept the gate silent and an unmeasured lot in a zone the city
        # forbids screened yellow, not red (the 2026-10-12 weekly: 1,104 lots).
        # A zone that encodes its own relief path is left to the screen.
        if getattr(use, "relief", ()) or len(use.levers) > 6:
            return False
        names = sorted(use.levers)
        for mask in range(1, 1 << len(names)):
            on = [n for i, n in enumerate(names) if mask >> i & 1]
            try:
                other = rules.resolve(layer_id, zone, on).values.get("quadplex_allowed")
            except Exception:
                return False
            if other is None or other.value is not False or getattr(other, "ambiguous", ()):
                return False
        return True

    def gate(layer_id: str, zone: str) -> UseGate | None:
        key = (layer_id, zone)
        if key in memo:
            return memo[key]
        answer: UseGate | None = None
        try:
            got = rules.resolve(layer_id, zone)
        except Exception:
            got = None
        if got is not None:
            use = got.values.get("quadplex_allowed")
            if use is not None and use.value is False and (not use.levers or _false_on_every_lever(layer_id, zone, use)):
                path = relief.for_use(layer_id)
                signed = "yellow" if path.available else "red"
                quote = getattr(getattr(use, "prov", None), "quote", None)
                if got.verdict is RuleVerdict.trusted:
                    answer = _Answered((signed, USE_PROHIBITED, signed, USE_PROHIBITED), path, quote)
                else:
                    answer = _Answered(("unknown", got.reason or "RULE_UNVERIFIED", signed, USE_PROHIBITED), path, quote)
        memo[key] = answer
        return answer

    return gate


def load_use_gate(bridge: Path | None = None) -> Callable[[str, str], UseGate | None]:
    """The use gate over the corpus as the bridge loads it (trust applied),
    under the law the bridge run applied -- its ``meta.json`` ``law_on`` --
    or today's when it names none. An adopted amendment that opens or shuts
    a zone moves this gate on its effective date, as it moves the bridge,
    and a bridge run the day before is assigned under the day before's law."""
    from datetime import date

    from flats.encode.load import load_trusted
    from flats.rules.loader import law_on
    from flats.score import relief as relief_mod

    on = None
    if bridge is not None and (bridge / "meta.json").is_file():
        pinned = json.loads((bridge / "meta.json").read_text(encoding="utf-8")).get("law_on")
        on = date.fromisoformat(pinned) if pinned else None
    rules = load_trusted(strict=False, on=on or law_on()).rules
    return use_gate_for(rules, relief_mod.load_policy())


def prohibited_row(lot: dict[str, Any], design: str, answer: UseGate) -> dict[str, Any]:
    """The row for one lot x design in a zone that forbids the building."""
    from flats.score import flags as flag_plan

    triage, reason, signed, signed_reason = answer
    row = synthetic_row(lot, design, reason)
    row.update({"triage": triage, "if_signed": signed, "if_signed_reasons": signed_reason})
    # The use gate is a bind whatever path the relief policy lists round it:
    # a conditional use is an approval, and none is accepted (Steph
    # 2026-10-02). The path is logged on the bind for the later review.
    path = getattr(answer, "relief", None)
    bind = flag_plan.Bind(
        "use",
        None,
        None,
        None,
        relief=getattr(path, "condition", None),
        relief_tier=getattr(getattr(path, "tier", None), "value", None),
        relief_confirmed=bool(getattr(path, "confirmed", False)),
    )
    quote = getattr(answer, "quote", None)
    row.update(_plan([], [bind], quotes={"quadplex_allowed": quote} if quote else None))
    return row


def _said_source(source: str) -> str:
    if source.startswith("osm:"):
        return f"OpenStreetMap {source[4:]}"
    if source.startswith("orca:"):
        return f"Metro ORCA ({source[5:]})"
    if source.startswith("usgs:"):
        return f"the United States Geological Survey's map ({source[5:]})"
    return source


def roll_row(lot: dict[str, Any], design: str, reading: dict[str, Any], rules: Any) -> dict[str, Any]:
    """The row for one lot x design the county tax roll rules out: RED as
    screened and as signed. The bind names the tier and the roll's own
    words (``reading['source']``)."""
    from flats.score import flags as flag_plan

    row = synthetic_row(lot, design, ROLL_RED)
    row.update({"triage": "red", "if_signed": "red"})
    why = str(reading["source"]).removeprefix("roll:")
    bind = flag_plan.Bind("roll_red", None, None, None, source=f"{rules.words(str(reading['category']))}, per the {why}")
    row.update(_plan([], [bind]))
    return row


def institutional_row(lot: dict[str, Any], design: str, reading: dict[str, Any], rules: Any) -> dict[str, Any]:
    """The row for one lot x design on institutional land: RED as screened
    and as signed -- no signature turns a school into a pod site. The bind
    says what the land is, how much of the lot it covers and which map
    says so; share and line are in percent."""
    from flats.score import flags as flag_plan

    row = synthetic_row(lot, design, INSTITUTIONAL_USE)
    row.update({"triage": "red", "if_signed": "red"})
    share = float(reading["share"])
    name = f" ({reading['name']})" if reading.get("name") else ""
    bind = flag_plan.Bind(
        "institutional_share",
        round(100 * share, 1),
        round(100 * rules.min_share, 1),
        None,
        source=(
            f"{rules.words(str(reading['category']))}{name}, {100 * share:.0f}% of the lot, "
            f"per {_said_source(str(reading['source']))}"
        ),
    )
    row.update(_plan([], [bind]))
    return row


def pod_proof(lot: dict[str, Any], step: str | None, design_key: str, catalog: Any) -> Any:
    """The bind that proves a lot cannot hold a design, or ``None``.

    Only arithmetic that holds whatever the zoning says: a lot smaller than
    the building's footprint cannot hold it, and neither can a lot with no
    20 ft circle in it when the building's shorter side is 20 ft or more.
    Anything short of that proof stays unmeasured -- a guess is never red.
    """
    from flats.score import flags as flag_plan

    try:
        design = catalog.get(design_key)
    except Exception:  # noqa: BLE001 -- a design the catalog cannot name has no proof
        return None
    fp = design.footprint
    area = lot.get("area_sqft")
    try:
        area = float(area) if area is not None else None
    except (TypeError, ValueError):
        area = None
    if area is not None and area == area and area < AREA_TOLERANCE * fp.area_sqft:
        return flag_plan.Bind(
            "pod_footprint_area",
            round(area),
            round(fp.area_sqft),
            None,
            source=f"the building's footprint is {fp.width_ft:g} x {fp.depth_ft:g} ft",
        )
    short = min(fp.width_ft, fp.depth_ft)
    if step == "too_narrow_20ft" and short >= QUADFIT_NARROW_TEST_FT:
        return flag_plan.Bind(
            "pod_width",
            None,
            round(short, 1),
            None,
            source=f"no {QUADFIT_NARROW_TEST_FT:g} ft circle fits inside the lot's outline",
        )
    return None


def proof_row(lot: dict[str, Any], design: str, step: str | None, bind: Any) -> dict[str, Any]:
    """RED as screened and as signed: no signature widens a lot."""
    row = synthetic_row(lot, design, POD_CANNOT_FIT, step)
    row.update({"triage": "red", "if_signed": "red"})
    row.update(_plan([], [bind]))
    return row


def pocket_disagreements(frame: Any, lot_rows: Iterable[dict[str, Any]], measured: set[str]) -> set[str]:
    """The measured pocket lots whose bridge rows screen under another layer
    or zone than normalize says the lot carries.

    A pocket lot is screened under the other layer's zoning: normalize reads
    which (``rules_layer``, ``zone``), and quadfit's s3 reads it again for the
    lot it measures (``s3_filter.pocket_rewrites`` / ``map_pocket_rewrites``)
    off the same map with the same rule. Where the two ever part -- a lot on
    the map-share line, read from two outlines of it -- the measurement
    answers a question about a zone the lot may not carry, so it is set
    aside and the lot answered as unmeasured (FOLLOWUPS 8(b)). A lot
    normalize left a pocket (``ZONE_POCKET``: no district read) that quadfit
    measured anyway is the same disagreement. Only pocket lots are compared.
    """
    want: dict[str, tuple[str | None, str | None]] = {}
    for row in lot_rows:
        tlid = str(row["tlid"]).rstrip()
        if tlid not in measured:
            continue
        if row.get("gate") == "ZONE_POCKET":
            want[tlid] = (None, None)
        elif row.get("rules_layer"):
            want[tlid] = (str(row["rules_layer"]), str(row.get("zone")))
    if not want:
        return set()
    out: set[str] = set()
    for tlid, layer_id, zone in zip(frame["TLID"], frame["layer_id"], frame["zone"]):
        key = str(tlid).rstrip()
        if key in want and want[key] != (layer_id, zone):
            out.add(key)
    return out


def read_dropped(path: Path | None) -> dict[str, str]:
    """quadfit's ``s3_dropped.csv`` as TLID -> step; empty when there is none."""
    if path is None or not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as fh:
        return {str(r["TLID"]).rstrip(): str(r["step"]) for r in csv.DictReader(fh)}


def read_excluded(path: Path | None) -> dict[str, tuple[str, str]]:
    """normalize's ``excluded.csv.gz`` as TLID -> (step, reason); empty when there is none."""
    if path is None or not path.is_file():
        return {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = set(EXCLUDED_COLUMNS) - set(reader.fieldnames or ())
        if missing:
            raise SystemExit(f"{path} lacks {sorted(missing)}")
        return {str(r["tlid"]).rstrip(): (str(r["step"]), str(r["reason"])) for r in reader}


def assign(
    normalized: Path,
    bridge: Path,
    out: Path,
    *,
    quadfit_dir: Path | None = None,
    snapshot_date: str | None = None,
    log: Callable[[str], None] | None = None,
    use_gate: Callable[[str, str], UseGate | None] | None = None,
    institutional: Path | None = None,
    occupancy: Path | None = None,
    church: Path | None = None,
    lot_map: Path | None = None,
    cemeteries: Path | None = None,
    retail_land: Path | None = None,
    shop_marks_dir: Path | None = None,
    car_trade: Path | None = None,
    fire_roads: Path | None = None,
) -> dict[str, Any]:
    """Join the bridge run to the normalized lot table; returns ``meta.json``'s content.

    ``use_gate`` answers for an unmeasured lot in a held zone whether that
    zone forbids the building (:func:`use_gate_for`); the command line passes
    :func:`load_use_gate`, the corpus as the bridge reads it. Without one, no
    lot is answered at the use gate -- the stage stays a pure join.
    ``institutional`` (or ``meta.json``'s, the file the bridge left out of
    the scan) is :mod:`flats.ingest.institutional`'s reading; every lot it
    holds under a TLID it holds whole is answered RED.
    ``occupancy`` is an occupancy build (scripts/flats_lot_occupancy.py
    build: ``occupancy.csv.gz`` or its directory): its footprint areas tell
    the roll's public-owner tier whether public land is built
    (:func:`flats.geom.roll.improved`). Without it, a public lot is built
    only where the roll measures a building area.
    ``lot_map`` is :mod:`flats.ingest.lot_map`'s reading of the newest county
    lot map: a GREEN lot that is gone from it, or has lost ground, is held
    YELLOW until it is measured again.
    ``cemeteries`` is :mod:`flats.ingest.cemetery`'s layer; the committed one
    ``flats/config/cemetery.yaml`` names is read when none is given.
    ``retail_land`` is :mod:`flats.ingest.retail_land`'s layer, on the same terms, and
    ``shop_marks_dir`` its marks'. ``car_trade`` is :mod:`flats.ingest.car_trade`'s, too.
    ``fire_roads`` is the scan's own ``fire_roads.parquet``; without it the one in the
    bridge folder or beside quadfit's tables (:func:`flats.ingest.street_width.fire_roads_file`).
    """
    import pandas as pd

    say = log or (lambda _m: None)
    started = time.monotonic()
    meta = json.loads((bridge / "meta.json").read_text(encoding="utf-8"))
    frame = pd.read_parquet(bridge / "lots.parquet")
    for c in ROW_COLUMNS:
        if c not in frame.columns:
            frame[c] = None
    frame = frame[list(ROW_COLUMNS)]
    designs = sorted(set(frame["design"]))
    measured = {str(t).rstrip() for t in frame["TLID"]}
    say(f"bridge: {len(frame):,} rows, {len(measured):,} lots, designs {designs}")

    # First: every later step reads these lots as the YELLOWs they are.
    from flats.ingest import frontage_neighbours
    from flats.ingest.holds import FRONTAGE_FLAG, FRONTAGE_REASON, FRONTAGE_WORDS, held, unsettled

    frame, frontage_red = unsettled(frame, frontage_neighbours.records(), frontage_neighbours.FACT)
    said = dict.fromkeys(frontage_neighbours.still_open() - set(frontage_red), FRONTAGE_WORDS)
    frame, noted_open = held(frame, said, FRONTAGE_FLAG, FRONTAGE_REASON)
    frontage_open = sorted({*frontage_red, *noted_open})
    say(
        f"Portland's 90 ft of street: {len(frontage_open):,} lots YELLOW, what counts as the site is not settled "
        f"({len(frontage_red):,} of them RED at an older scan)"
    )

    from flats.geom.roll import built_lots
    from flats.geom.roll import load_rules as roll_rules
    from flats.geom.roll import read as roll_read
    from flats.geom.roll import unsold_hold
    from flats.ingest.holds import held as hold_rows
    from flats.ingest.institutional import ROLL_COLUMNS

    columns = ["county", "tlid", "juris_city", "jurisdiction", "zone", "zone_raw", "area_sqft", "gate", "rules_layer", "inside_ugb"]
    columns += [c for c in ROLL_COLUMNS if c not in columns]
    columns.append("STATECLASS")  # retail_land: a house, or an apartment building with a shop in it
    # car_trade: the state's tank list goes by address.
    columns += [c for c in ("site_address", "site_city", "site_zip") if c not in columns]
    import pyarrow.parquet as pq

    present = set(pq.read_schema(normalized / "lots.parquet").names)
    lots = pd.read_parquet(normalized / "lots.parquet", columns=[c for c in columns if c in present])
    for c in ("rules_layer", "juris_city", "inside_ugb"):
        if c not in lots.columns:
            lots[c] = None
    lots = lots.astype(object).where(lots.notna(), None)
    lot_rows = lots.to_dict("records")
    by_tlid: dict[str, list[dict[str, Any]]] = {}
    for row in lot_rows:
        by_tlid.setdefault(str(row["tlid"]).rstrip(), []).append(row)
    collisions = sorted(t for t, rows in by_tlid.items() if len(rows) > 1)
    if any(t in measured for t in collisions):
        raise SystemExit(f"a TLID the bridge measured names lots in two counties: {[t for t in collisions if t in measured][:5]}")
    say(f"normalized: {len(lot_rows):,} lots ({len(collisions)} TLIDs shared across counties)")

    from flats.geom.institutional import load_rules as institutional_rules
    from flats.geom import owner_record
    from flats.ingest import hose_unread, owner_holds, reader_holds, recorded_area
    from flats.ingest.institutional import by_lot, lift, lifted

    institutional = institutional or (Path(meta["institutional"]) if meta.get("institutional") else None)
    inst = {k: v for k, v in by_lot(institutional).items() if v.get("whole_tlid")}
    # Cemeteries are read here too, and say what the land is before the roll does.
    from flats.geom.cemetery import CATEGORY as CEMETERY
    from flats.geom.cemetery import load_rules as cemetery_rules
    from flats.ingest import cemetery

    grave_rules = cemetery_rules()
    counties_of = {t: [str(r.get("county")) for r in rows] for t, rows in by_tlid.items()}
    graves, grave_holds = cemetery.split(
        cemetery.read_lots(lot_rows, cemetery.load(cemeteries, grave_rules), grave_rules), counties_of, inst
    )
    inst.update(graves)
    say(f"cemeteries: {len(graves):,} lots are one, {len(grave_holds):,} more may hold graves")
    # The county roll is read here, from the lot table, whatever the file holds.
    roll_rules_ = roll_rules()
    if occupancy is not None:
        from flats.geom.roll import FOOTPRINT_FIELD
        from flats.ingest.occupancy import read_footprints

        drawn = read_footprints(occupancy)
        for row in lot_rows:
            row[FOOTPRINT_FIELD] = drawn.get((str(row.get("county")), str(row["tlid"]).rstrip()))
        say(f"footprints: {len(drawn):,} lots read off {occupancy}")
    else:
        say("footprints: none given -- public land is built only where the roll measures a building area")
    built = built_lots(lot_rows, roll_rules_)
    # A RED the owner of record takes away (FOLLOWUPS 397): the lot is screened.
    owned = lifted(institutional)
    owner_rules = owner_record.load_rules()
    roll_hits: dict[tuple[str, str], dict[str, Any]] = {}
    for row in lot_rows:
        key = (str(row.get("county")), str(row["tlid"]).rstrip())
        if key not in inst and (got := roll_read(row, roll_rules_, built)) is not None:
            if (answer := lift(got["category"], *key)) is None:
                roll_hits[key] = got
            else:
                owned.setdefault(key, (answer, "the county roll"))
        # A school's or hospital's own campus, by owner of record (FOLLOWUPS 506).
        if key not in inst and key not in roll_hits and (campus := owner_record.campus(row, owner_rules)) is not None:
            roll_hits[key] = campus
    for key, got in roll_hits.items():
        shared = by_tlid[key[1]]
        if all((str(r.get("county")), key[1]) in inst or (str(r.get("county")), key[1]) in roll_hits for r in shared):
            inst[key] = got
    inst_tlids = {t for _c, t in inst}
    inst_rules = institutional_rules() if inst else None
    if inst_tlids & measured:
        frame = frame[~frame["TLID"].map(lambda t: str(t).rstrip() in inst_tlids)].reset_index(drop=True)
    inst_measured = len(inst_tlids & measured)
    measured -= inst_tlids
    if inst:
        say(f"institutional: {len(inst):,} lots answered RED ({inst_measured:,} of them had been scanned)")

    disagree = pocket_disagreements(frame, lot_rows, measured)
    if disagree:
        frame = frame[~frame["TLID"].map(lambda t: str(t).rstrip() in disagree)].reset_index(drop=True)
        measured -= disagree
        say(f"pockets: {len(disagree):,} measured lots set aside, quadfit read another zone than the lot table")

    # The growth boundary and Lake Oswego (Steph 2026-12-05) answer RED by
    # ruling, measured or not: a measurement there changes nothing, so the
    # bridge's rows are set aside the way an institutional lot's are. The
    # boundary is only believed where the lot table read it (some lot inside).
    from flats.ingest.unscreened import load as load_unscreened

    unscreened = load_unscreened()
    if not any(r.get("inside_ugb") for r in lot_rows):
        say("growth boundary: no lot reads inside it -- the boundary was not read; gates stay as written")
        for row in lot_rows:
            row["inside_ugb"] = None
    for row in lot_rows:
        row["gate"] = unscreened.gate_of(row)
    ruled = {
        t for t, rows in by_tlid.items()
        if all(unscreened.ruled_red(r) for r in rows) and t not in inst_tlids
    }
    ruled_measured = len(ruled & measured)
    if ruled_measured:
        frame = frame[~frame["TLID"].map(lambda t: str(t).rstrip() in ruled)].reset_index(drop=True)
        measured -= ruled
        say(f"ruled red: {ruled_measured:,} measured lots set aside (outside the growth boundary, or Lake Oswego)")

    dropped = read_dropped(quadfit_dir / "s3_dropped.csv" if quadfit_dir else None)
    summary = json.loads((normalized / "summary.json").read_text(encoding="utf-8")) if (normalized / "summary.json").is_file() else {}

    synthetic: list[dict[str, Any]] = []
    by_reason: Counter[str] = Counter()
    by_step: Counter[str] = Counter()
    prohibited_zones: Counter[str] = Counter()
    by_category: Counter[str] = Counter()
    by_proof: Counter[str] = Counter()
    from flats.designs.model import load_catalog

    catalog = load_catalog()
    for row in lot_rows:
        tlid = str(row["tlid"]).rstrip()
        reading = inst.get((str(row.get("county")), tlid))
        if reading is not None:
            by_category[str(reading["category"])] += 1
            if str(reading["category"]).startswith("roll_"):
                by_reason[ROLL_RED] += 1
                for design in designs:
                    synthetic.append(roll_row(row, design, reading, roll_rules_))
                continue
            by_reason[INSTITUTIONAL_USE] += 1
            for design in designs:
                synthetic.append(
                    institutional_row(row, design, reading, grave_rules if reading["category"] == CEMETERY else inst_rules)
                )
            continue
        if tlid in measured:
            continue
        reason = row.get("gate") or NOT_MEASURED
        if use_gate is not None and reason == NOT_MEASURED and row.get("jurisdiction") and row.get("zone"):
            rules_layer = str(row.get("rules_layer") or row["jurisdiction"])
            answer = use_gate(rules_layer, str(row["zone"]))
            if answer is not None:
                by_reason[USE_PROHIBITED] += 1
                prohibited_zones[f"{rules_layer}/{row['zone']}"] += 1
                for design in designs:
                    synthetic.append(prohibited_row(row, design, answer))
                continue
        step = (POCKET_DISAGREES if tlid in disagree else dropped.get(tlid, "unknown")) if reason == NOT_MEASURED else None
        if reason == NOT_MEASURED:
            proofs = {d: pod_proof(row, step, d, catalog) for d in designs}
            if any(proofs.values()):
                by_reason[POD_CANNOT_FIT] += 1
                by_proof[next(b.check for b in proofs.values() if b)] += 1
                for design in designs:
                    bind = proofs[design]
                    synthetic.append(
                        proof_row(row, design, step, bind)
                        if bind
                        else synthetic_row(row, design, reason, step)
                    )
                continue
        by_reason[reason] += 1
        if step is not None:
            by_step[step] += 1
        for design in designs:
            synthetic.append(synthetic_row(row, design, reason, step))
    normalized_tlids = set(by_tlid)
    excluded = read_excluded(normalized / "excluded.csv.gz")
    not_land = {t for t in measured - normalized_tlids if t in excluded}
    measured_but_excluded: Counter[str] = Counter(excluded[t][1] or excluded[t][0] for t in not_land)
    measured -= not_land
    if not_land:
        frame = frame[~frame["TLID"].map(lambda t: str(t).rstrip() in not_land)].reset_index(drop=True)
    measured_not_in_lots = sorted(measured - normalized_tlids)
    say(
        f"synthetic: {len(synthetic):,} rows for {sum(by_reason.values()):,} unmeasured lots; "
        f"{len(not_land):,} measured lots the lot table excluded as not land, dropped; "
        f"{len(measured_not_in_lots):,} measured lots not in the lot table, kept"
    )

    outline_held: dict[str, str] = {}
    lot_map_meta: dict[str, Any] = {}
    if lot_map is not None:
        from flats.ingest.lot_map import held as hold_outlines
        from flats.ingest.lot_map import read as read_lot_map

        changed, lot_map_meta = read_lot_map(lot_map)
        county_of = {t: str(rows[0].get("county")) for t, rows in by_tlid.items() if len(rows) == 1}
        frame, outline_held = hold_outlines(frame, changed, county_of, str(lot_map_meta.get("map_date")))
        say(f"newest lot map ({lot_map_meta.get('map_date')}): {len(outline_held):,} GREEN lots held, their outline has changed")
    else:
        say("newest lot map: NONE GIVEN -- no GREEN was checked against a lot map newer than the one it was measured on")

    # Portland's own map is ahead of the region's: the lots it has moved since.
    from flats.ingest import city_outline
    from flats.ingest.lot_map import held as hold_on_map

    city_moved, city_read = city_outline.load()
    city_moved = city_outline.still_old(city_moved, frame)
    frame, city_held = hold_on_map(
        frame, city_moved, {t: str(rows[0].get("county")) for t, rows in by_tlid.items() if len(rows) == 1}, city_read
    )
    say(f"the city's own lot map ({city_read}): {len(city_held):,} more GREEN lots held, their outline has changed")

    # Measured lots only: a lot no scan has measured is not GREEN, and once
    # it is measured this reads it on the same run.
    unsold = {
        t: why for row in lot_rows
        if (t := str(row["tlid"]).rstrip()) in measured and (why := unsold_hold(row, roll_rules_, built)) is not None
    }
    frame, unsold_held = hold_rows(frame, unsold, COMMON_LAND_FLAG, MAY_BE_COMMON_LAND)
    say(f"county roll: {len(unsold_held):,} lots valued at $0 held YELLOW, common or utility land perhaps")

    synthetic_frame = pd.DataFrame(synthetic, columns=list(ROW_COLUMNS))
    both = pd.concat([frame, synthetic_frame], ignore_index=True) if len(synthetic_frame) else frame
    both, graves_held = cemetery.held(both, grave_holds, _said_source)
    say(f"cemeteries: {len(graves_held):,} lots held YELLOW, graves on them or near")
    both, owner_held = owner_holds.hold(both, owner_holds.plan(lot_rows, owned, owner_rules))
    say(f"owner of record: {len(set(owned) - set(roll_hits)):,} lots' RED taken away; held YELLOW: "
        + ", ".join(f"{reason} {len(t):,}" for reason, t in owner_held.items()))

    # Before the shops' hold: this one asks only the GREENs, and a lot can need both.
    ground = recorded_area.plan(
        both, recorded_area.records(), recorded_area.load(), recorded_area.outlines_of(normalized),
        recorded_area.printed_areas(),
    )
    both, ground_held = recorded_area.held(both, ground)
    say(f"recorded area: {len(ground_held):,} GREEN lots held YELLOW, the plan needs ground the county does not record or print")

    from flats.ingest import retail_land as shops

    shop_rules = shops.load_rules()
    shop_ground, shop_marks = shops.load(retail_land, shop_rules), shops.load_marks(shop_rules, shop_marks_dir)
    both, shop_lots = shops.held(both, shops.read(lot_rows, shop_ground, shop_rules, shop_marks), shop_rules)
    say("shops: " + ", ".join(f"{k} {len(v):,}" for k, v in shop_lots.items()) + " (held YELLOW, bar the last four, which are notes)")

    both, reader_held = reader_holds.held(both, reader_holds.load())
    say(f"held by a reader: {len(reader_held):,} lots YELLOW until the item each names is settled")
    both, plans_held = reader_holds.held_plans(both, reader_holds.load_plans())
    say(f"a kind of plan held as a whole (reader_holds.yaml, plans): {len(plans_held):,} lots YELLOW")

    from flats.ingest import maintained_street
    from flats.ingest.window_check import LOTS as LOT_LINES

    lined = quadfit_dir is not None and (quadfit_dir / LOT_LINES).is_file()
    both, unkept = maintained_street.run(both, quadfit_dir if lined else None)
    say("street upkeep: " + ", ".join(f"{k} {len(v):,}" for k, v in unkept.items()) + " Portland lots held YELLOW"
        + ("" if lined else " -- NO QUADFIT LOT TABLE, so every GREEN there is"))

    from flats.ingest import public_road

    both, public_road_held, plat_road_held, road_read = public_road.run(both, quadfit_dir)
    say(f"roads on public land: {len(public_road_held):,} lots held YELLOW, their way in is a public body's or an institution's own road"
        + ("" if road_read else " -- NO STREET MAP OR TAX LOTS TO READ, so every lot on an assumed right is"))
    say(f"roads of another plat: {len(plat_road_held):,} GREEN lots held YELLOW, their drive as drawn opens onto a private road made for other homes")

    # After every hold above: it asks only what is still GREEN.
    from flats.ingest import car_trade as cars

    car_rules = cars.load_rules()
    both, cars_held = cars.held(both, lot_rows, cars.load(car_trade, car_rules), car_rules)
    say(f"car trades and fuel tanks: {len(cars_held):,} GREEN lots held YELLOW")

    from flats.ingest import car_cases

    both, past_cars = car_cases.run(both, car_cases.load())
    say(f"past car work in the city's records: {len(past_cars):,} lots carry a note, no colour")

    from flats.ingest import reader_notes

    both, reader_noted = reader_notes.run(both, reader_notes.load())
    say(f"a reader's note: {len(reader_noted):,} lots, no colour")

    from flats.ingest import map_shift

    shift_notes = map_shift.load()
    both, map_shifted = map_shift.run(both, shift_notes)
    both, shift_unread = map_shift.hold_unread(both, map_shift.load_blocks(), shift_notes)
    say(f"a shifted county map: {len(map_shifted):,} lots carry a note, no colour; "
        f"{len(shift_unread):,} GREEN lots held YELLOW until somebody has looked")

    from flats.ingest import building_across

    both, across_held, one_home_lots = building_across.run(both, building_across.load())
    say(f"a building over the line: {len(across_held):,} GREEN lots held YELLOW until somebody has looked; "
        f"{len(one_home_lots):,} say one home stands on two lots (a note)")

    from flats.ingest import way_beside

    both, way_held, way_noted = way_beside.run(both, way_beside.load())
    say(f"a neighbour's way along the edge: {len(way_held):,} GREEN lots held YELLOW, their plan stands on it; {len(way_noted):,} carry a note")

    from flats.ingest import blocked_alley

    both, alley_red = blocked_alley.red(both, blocked_alley.load())
    both, alley_noted = blocked_alley.noted(both, blocked_alley.load(part="notes"))
    say(f"blocked alley: {len(alley_red):,} lots turned RED, no car can get through the alley they must use; {len(alley_noted):,} carry a note on theirs")
    alley_unread = blocked_alley.unread(both, blocked_alley.seen())
    say(f"alleys nobody has read: {len(alley_unread):,} GREEN lots on one, to look at before they go live"
        + (f" (the first: {', '.join(alley_unread[:20])})" if alley_unread else ""))

    from flats.ingest import middle_parcels

    both, one_home_red, parcel_held = middle_parcels.run(both, middle_parcels.load())
    say(f"middle housing land divisions: {len(one_home_red):,} lots turned RED, the code allows one home on each; "
        f"{len(parcel_held):,} held YELLOW until their plat is known")

    # Last: no row leaves GREEN, or without a word, whose hose nobody measured.
    both, hose_held, hose_green = hose_unread.held(both)
    say(f"fire hose: {len(hose_held):,} YELLOW lots say it was not measured; {len(hose_green):,} of them were GREEN")

    # After every hold above: it asks only what is still GREEN.
    from flats.ingest import street_width

    both, street_held, off_map = street_width.run(
        both, quadfit_dir, *(Path(meta[k]) if meta.get(k) else None for k in ("roads", "curbs")),
        street_width.fire_roads_file(fire_roads, bridge, quadfit_dir),
    )
    say("street width: NOT CHECKED, switched off in street_width.yaml" if street_held is None
        else "street width: GREEN lots held YELLOW, their fire truck's street " + ", ".join(f"{k} {len(street_held[k]):,}" for k in street_width.HOLDS)
        + f"; RED, the only way in surely under 20 ft: {len(street_held[street_width.RED]):,} lots"
        + (f"; {off_map:,} stretches of the table lie on no street of the map" if off_map else ""))

    from datetime import date

    from flats.ingest import state_waiver, window_check
    from flats.rules.loader import law_on

    law_day = date.fromisoformat(meta["law_on"]) if meta.get("law_on") else law_on()
    places, waiver_rules = state_waiver.places_of(lot_rows), state_waiver.load_rules()

    # A plan GREEN only as four townhouses needs a street line for each new lot. Without
    # quadfit's lot table nothing measures it, and it is held (FOLLOWUPS 615).
    from flats.ingest import unit_lots

    lot_rules = unit_lots.load_rules()
    lot_lines = (window_check.street_table(quadfit_dir, need)
                 if (need := unit_lots.lots(both, lot_rules)) and quadfit_dir is not None and (quadfit_dir / window_check.LOTS).is_file()
                 else {})
    both, new_lots = unit_lots.run(both, lot_lines, lot_rules)
    say(f"new lots' street line: {len(new_lots[unit_lots.NO_LINE]):,} lots held YELLOW, their four townhouses would not each touch a street; "
        f"{len(new_lots[unit_lots.UNREAD]):,} more not measured; {len(new_lots['passed']):,} pass; "
        f"{len(new_lots['not_as_townhomes']):,} GREEN as an apartment building alone (no color changes)")

    # After every hold: it asks only what is still GREEN (FOLLOWUPS 187).
    windows: dict[str, Any] | None = None
    walks: dict[str, list[str]] | None = None
    if quadfit_dir is not None and (quadfit_dir / window_check.LOTS).is_file():
        green = {str(t).rstrip() for t in both.loc[both["colour"] == "green", "TLID"]}
        window_rules = window_check.load_rules()
        green_lines = window_check.street_table(quadfit_dir, green)
        both, windows = window_check.run(
            both, green_lines, window_rules, window_check.load_glass(),
            window_check.ground_at(meta.get("dem")), window_check.swap_at(meta.get("dem")), waiver_rules.windows,
            lambda row, doors, on: state_waiver.window_words(
                row, places.get(str(row["TLID"]).rstrip()), waiver_rules, law_day, doors, on),
        )
        say(f"windows: {len(windows['lots']):,} GREEN lots miss their place's window rule or were not judged "
            f"({window_rules.colour}; side-door plans {window_rules.side_door_only}); {len(windows['held']):,} held YELLOW "
            f"({', '.join(f'{k} {v:,}' for k, v in windows['held_by_place'].items()) or 'none'})")
        for why, lots_ in windows["not_judged"].items():
            say(f"windows: {len(lots_):,} not judged, {why}")

        # After the windows: a note on what is still GREEN (FOLLOWUPS 630).
        from flats.ingest import shared_walk

        if (steps := shared_walk.reader_at(meta.get("dem"))) is not None:
            both, walks = shared_walk.run(both, green_lines, steps, window_rules)
            say(f"raised walk: {len(walks['lots']):,} GREEN lots say their front doors share a narrow side yard (a note); "
                f"{len(walks['unread']):,} plans' steps were not read"
                + (f"; UNDER 3 FT FROM WALL TO LOT LINE, look before it goes live: {', '.join(walks['narrow'])}" if walks["narrow"] else ""))
        else:
            say("raised walk: NOT CHECKED -- no elevation models to read the steps from")
    else:
        # A street-end GREEN rests on this check alone, so one cannot go unasked.
        if "drawing" in both and (unasked := window_check.side_door_greens(both)):
            raise ValueError(
                f"{len(unasked):,} lots are GREEN only with home 1's door on the street end ({unasked[0]}, ...), and "
                f"their windows cannot be checked without quadfit's {window_check.LOTS}"
            )
        say("windows: NOT CHECKED -- no quadfit lot table to read the street lines from")

    from flats.ingest import county_drive

    both, drive_notes = county_drive.run(both, county_drive.load_rules())
    say(f"county drive width: {len(drive_notes):,} GREEN lots draw a drive narrower than the county's drawing for four homes (a note)")

    # After every other check, so those that ask only what is still GREEN have asked these
    # lots too and given their own reasons (FOLLOWUPS 614).
    from flats.ingest import fast_split

    def spelled() -> Any:
        from flats.rules.loader import load_rules

        return load_rules(strict=False, on=law_day)

    in_maps = quadfit_dir is not None and (quadfit_dir / fast_split.LOTS).is_file()
    both, unsplit = fast_split.run(both, fast_split.load_rules(), fast_split.zone_pieces(quadfit_dir, spelled) if in_maps else None)
    say(f"fast split: {len(unsplit.lots):,} lots held YELLOW where four for-sale lots cannot be made by the fast split; "
        f"{len(unsplit.partly):,} of them for part of the lot, {len(unsplit.unread):,} not read"
        + ("" if in_maps else "; lots in two zones NOT CHECKED -- no quadfit lot table"))

    # After everything that can turn a lot RED: a note on a RED, never a colour (FOLLOWUPS 557).
    both, waivers = state_waiver.run(both, places, waiver_rules, law_day)
    say(f"state waiver: {sum(map(len, waivers['lots'].values())):,} RED lots miss only a design rule the city must waive on request")

    church_lots = None
    if church is not None:
        from flats.ingest.church import keys as church_keys

        tagged = church_keys(church) or set()
        church_lots = sum(1 for row in lot_rows if (str(row.get("county")), str(row["tlid"]).rstrip()) in tagged)
        say(f"church land: {church_lots:,} lots tagged (a tag, never a colour) from {church}")

    out.mkdir(parents=True, exist_ok=True)
    both.to_parquet(out / "lots.parquet", index=False)

    result = {
        **meta,
        "caller": "flats.ingest.assign",
        "bridge_dir": str(bridge.resolve()),
        "snapshot_date": snapshot_date or summary.get("snapshot"),
        "normalized": str(normalized.resolve()),
        "quadfit_dir": str(quadfit_dir.resolve()) if quadfit_dir else None,
        "institutional": str(institutional) if institutional is not None else None,
        "occupancy": str(occupancy) if occupancy is not None else None,
        # Church land (FOLLOWUPS 293): a tag the scan lists read, never a colour.
        "church": str(church) if church is not None else None,
        "lot_map": str(lot_map) if lot_map is not None else None,
        "new_zones": summary.get("new_zones", {}),
        "ruled_zones": summary.get("ruled_zones", {}),
        "funnel": summary.get("funnel", []),
        "lots": len(normalized_tlids | measured),
        "rows": int(len(both)),
        "assign": {
            "measured": len(measured),
            "unmeasured": sum(by_reason.values()),
            "by_reason": dict(sorted(by_reason.items())),
            "not_measured_by_step": dict(sorted(by_step.items())),
            "prohibited_by_zone": dict(sorted(prohibited_zones.items())),
            "pod_cannot_fit_by_proof": dict(sorted(by_proof.items())),
            "institutional_by_category": dict(sorted((k, v) for k, v in by_category.items() if not k.startswith("roll_"))),
            "roll_by_tier": dict(sorted((k.removeprefix("roll_"), v) for k, v in by_category.items() if k.startswith("roll_"))),
            "institutional_were_scanned": inst_measured,
            "cemetery_held_lots": graves_held,
            "roll_held_lots": unsold_held,
            "owner_lifted_lots": sorted(key[1] for key in owned if key not in roll_hits),
            "owner_held_lots": owner_held,
            "retail_held_lots": shop_lots[shops.RETAIL_LAND],
            "shop_lots": {k: v for k, v in shop_lots.items() if k != shops.RETAIL_LAND},
            "frontage_90_unsettled_lots": frontage_open,
            "blocked_alley_lots": alley_red,
            "one_home_parcel_lots": one_home_red,
            "middle_parcel_held_lots": parcel_held,
            "alley_noted_lots": alley_noted,
            "alley_unread_lots": alley_unread,
            "county_drive_lots": drive_notes,
            "raised_walk": walks,
            "reader_held_lots": reader_held,
            "car_trade_held_lots": cars_held,
            "recorded_area_held_lots": ground_held,
            "street_upkeep_lots": unkept,
            "public_road_held_lots": public_road_held,
            "plat_road_held_lots": plat_road_held,
            "past_car_work_lots": past_cars,
            "map_shift_lots": map_shifted,
            "map_shift_unread_lots": shift_unread,
            "reader_note_lots": reader_noted,
            "building_across_held_lots": across_held,
            "one_home_two_lots": one_home_lots,
            "way_beside_held_lots": way_held,
            "way_beside_noted_lots": way_noted,
            "hose_unread_lots": len(hose_held),
            "hose_unread_were_green": hose_green,
            "street_width_held_lots": street_held,
            "new_lot_lines": new_lots,
            "fast_split_held": {"lots": unsplit.lots, "partly": unsplit.partly, "unread": unsplit.unread, "by_zone": unsplit.by_zone},
            "windows": windows,
            "state_waiver": waivers,
            "church_lots": church_lots,
            "ruled_red_were_scanned": ruled_measured,
            "lot_map_date": lot_map_meta.get("map_date"),
            "lot_map_held": dict(sorted(Counter(outline_held.values()).items())),
            "lot_map_held_lots": sorted(outline_held),
            "city_map_date": city_read,
            "city_map_held_lots": sorted(city_held),
            "pocket_zone_disagrees": len(disagree),
            "measured_not_in_lots": len(measured_not_in_lots),
            "measured_not_in_lots_examples": measured_not_in_lots[:20],
            "measured_but_excluded": dict(sorted(measured_but_excluded.items())),
            "tlids_shared_across_counties": len(collisions),
            "designs": designs,
            "seconds": round(time.monotonic() - started, 1),
        },
    }
    (out / "meta.json").write_text(json.dumps(result, indent=2, sort_keys=True, default=str), encoding="utf-8")
    (out / "summary.md").write_text("\n".join(describe(result)) + "\n", encoding="utf-8")
    say(f"wrote {len(both):,} rows for {result['lots']:,} lots to {out}")
    return result


def describe(meta: dict[str, Any]) -> list[str]:
    from flats.ingest.retail_land import NOTES as shop_notes

    a = meta["assign"]
    out = [f"# Every lot answered ({meta.get('snapshot_date') or 'undated'}): {meta['lots']:,} lots, {meta['rows']:,} rows", ""]
    out.append(f"- measured and screened: {a['measured']:,}")
    out.append(f"- not screened: {a['unmeasured']:,}")
    for reason, n in a["by_reason"].items():
        out.append(f"  - {reason}: {n:,}")
    if a["not_measured_by_step"]:
        out.append("  - NOT_MEASURED, by quadfit's step: " + ", ".join(f"{k} {v:,}" for k, v in a["not_measured_by_step"].items()))
    if a.get("prohibited_by_zone"):
        out.append(
            "  - USE_PROHIBITED, by zone (red at the use gate, no measurement needed): "
            + ", ".join(f"{k} {v:,}" for k, v in a["prohibited_by_zone"].items())
        )
    if a.get("pod_cannot_fit_by_proof"):
        out.append(
            "  - POD_CANNOT_FIT, by proof (red: under the footprint, or no 20 ft circle fits): "
            + ", ".join(f"{k} {v:,}" for k, v in a["pod_cannot_fit_by_proof"].items())
        )
    if a.get("institutional_by_category"):
        out.append(
            "  - INSTITUTIONAL_USE, by category (red, out of the scan): "
            + ", ".join(f"{k} {v:,}" for k, v in a["institutional_by_category"].items())
            + (f" -- {a['institutional_were_scanned']:,} of them were scanned anyway" if a.get("institutional_were_scanned") else "")
        )
    if a.get("cemetery_held_lots"):
        out.append(f"  - CEMETERY_ON_LOT (held YELLOW, graves on the lot or near): {len(a['cemetery_held_lots']):,}")
    if a.get("roll_held_lots"):
        out.append(f"  - MAY_BE_COMMON_LAND (held YELLOW, valued at $0 in a block that is not new, or by the state): {len(a['roll_held_lots']):,}")
    if a.get("owner_lifted_lots"):
        out.append(f"  - owner of record: {len(a['owner_lifted_lots']):,} lots' roll or outline RED taken away, and screened")
    for reason, lots in (a.get("owner_held_lots") or {}).items():
        if lots:
            out.append(f"  - {reason} (held YELLOW, by the owner of record): {len(lots):,}")
    if a.get("recorded_area_held_lots"):
        out.append(f"  - PLAN_NEEDS_UNPROVEN_GROUND (held YELLOW, drawn larger than the county records or prints): {len(a['recorded_area_held_lots']):,}")
    for reason in ("NEW_LOT_NO_STREET_LINE", "NEW_LOT_STREET_LINE_UNREAD"):
        if held_ := (a.get("new_lot_lines") or {}).get(reason):
            out.append(f"  - {reason} (held YELLOW, works only as townhouses on their own lots): {len(held_):,}")
    if a.get("retail_held_lots"):
        out.append(f"  - RETAIL_LAND (held YELLOW, on ground the map draws as shops): {len(a['retail_held_lots']):,}")
    for reason, lots in (a.get("shop_lots") or {}).items():
        if lots:
            how = "a note" if reason in shop_notes else "held YELLOW"
            out.append(f"  - {reason} ({how}, shops and car businesses): {len(lots):,}")
    if a.get("blocked_alley_lots"):
        out.append(f"  - ALLEY_BLOCKED (RED, no car can get through the alley): {len(a['blocked_alley_lots']):,}")
    if a.get("one_home_parcel_lots"):
        out.append(f"  - ONE_HOME_PARCEL (RED, a middle housing land division made the lot and it may hold one home): {len(a['one_home_parcel_lots']):,}")
    if a.get("middle_parcel_held_lots"):
        out.append(f"  - MIDDLE_PARCEL_UNREAD (held YELLOW, a plat since 2022 that may allow one home a lot): {len(a['middle_parcel_held_lots']):,}")
    if (a.get("street_width_held_lots") or {}).get("red"):
        out.append(f"  - STREET_UNDER_20 (RED, the fire truck's only way in is surely under 20 ft): {len(a['street_width_held_lots']['red']):,}")
    if a.get("alley_noted_lots"):
        out.append(f"  - ALLEY_SURFACE (a note, the alley is not paved or could not be seen): {len(a['alley_noted_lots']):,}")
    if a.get("alley_unread_lots"):
        out.append(f"  - ALLEY NOT READ (GREEN, look before it goes live; all are in alley_unread_lots): {len(a['alley_unread_lots']):,}")
    if a.get("county_drive_lots"):
        out.append(f"  - COUNTY_DRIVE_WIDTH (a note, Clackamas County's drawing for four homes): {len(a['county_drive_lots']):,}")
    if walks := a.get("raised_walk"):
        out.append(f"  - RAISED_WALK (a note, front doors on a narrow side yard): {len(walks['lots']):,}; steps not read: {len(walks['unread']):,}"
                   + (f"; YARD UNDER 3 FT, look before it goes live: {len(walks['narrow']):,}" if walks["narrow"] else ""))
    if a.get("reader_held_lots"):
        out.append(f"  - READER_HOLD (held YELLOW, a person read the plan): {len(a['reader_held_lots']):,}")
    for reason, lots in (a.get("street_upkeep_lots") or {}).items():
        out.append(f"  - {reason} (held YELLOW, Portland allows a fourplex only on a maintained street): {len(lots):,}")
    if a.get("public_road_held_lots"):
        out.append(f"  - ROAD_ON_PUBLIC_LAND (held YELLOW, the way in is a public body's or an institution's own road): {len(a['public_road_held_lots']):,}")
    if a.get("plat_road_held_lots"):
        out.append(f"  - ROAD_OF_ANOTHER_PLAT (held YELLOW, the drive as drawn opens onto a private road made for other homes): {len(a['plat_road_held_lots']):,}")
    if a.get("building_across_held_lots"):
        out.append(f"  - BUILDING_ACROSS_UNREAD (held YELLOW, a building over the line to the lot next door, nobody has looked): {len(a['building_across_held_lots']):,}")
    if a.get("map_shift_unread_lots"):
        out.append(f"  - MAP_SHIFT_UNREAD (held YELLOW, the county's map of the block looks shifted and nobody has looked): {len(a['map_shift_unread_lots']):,}")
    if a.get("one_home_two_lots"):
        out.append(f"  - ONE_HOME_TWO_LOTS (a note, one home stands on two lots): {len(a['one_home_two_lots']):,}")
    if a.get("car_trade_held_lots"):
        out.append(f"  - GROUND_CLEANUP (held YELLOW, a car trade or fuel tank on a county or state list, or seen): {len(a['car_trade_held_lots']):,}")
    if (a.get("fast_split_held") or {}).get("lots"):
        held = a["fast_split_held"]
        out.append(
            f"  - FAST_SPLIT_UNAVAILABLE (held YELLOW, four for-sale lots cannot be made by the fast split): {len(held['lots']):,}"
            f" ({len(held['partly']):,} for part of the lot, {len(held['unread']):,} not read)"
        )
    if a.get("state_waiver"):
        out.append(
            "- RED only on a roof, porch or wall-offset rule the city must waive on request (a note, still RED): "
            + (", ".join(f"{k} {len(v):,}" for k, v in a["state_waiver"]["lots"].items()) or "none")
        )
    if a.get("roll_by_tier"):
        out.append(
            "  - COUNTY_ROLL_RED, by tier (red, out of the scan): "
            + ", ".join(f"{k} {v:,}" for k, v in a["roll_by_tier"].items())
        )
    if a.get("measured_but_excluded"):
        out.append(
            f"- measured by quadfit but not land by the snapshot's reading (dropped): {sum(a['measured_but_excluded'].values()):,} -- "
            + ", ".join(f"{k} {v:,}" for k, v in a["measured_but_excluded"].items())
        )
    if "lot_map_date" in a:
        out.append(
            f"- GREEN lots held on the newest county lot map ({a['lot_map_date']}): "
            + (", ".join(f"{k} {v:,}" for k, v in a["lot_map_held"].items()) or "none")
            if a["lot_map_date"]
            else "- GREEN lots NOT checked against a newer county lot map (no --lot-map given)"
        )
    if a.get("city_map_held_lots"):
        out.append(f"- GREEN lots held on Portland's own lot map ({a['city_map_date']}): {len(a['city_map_held_lots']):,}")
    if a["measured_not_in_lots"]:
        out.append(f"- measured but not in the snapshot's lot table (kept from quadfit's record): {a['measured_not_in_lots']:,}")
    if meta.get("new_zones"):
        out.append("")
        out.append("Zone codes nobody has ruled on -- new since the map was last read:")
        for layer_id, codes in meta["new_zones"].items():
            out.append(f"- {layer_id}: " + ", ".join(f"{c} ({n:,})" for c, n in codes.items()))
    if meta.get("ruled_zones"):
        out.append("")
        out.append("Zone codes ruled:")
        for layer_id, by_outcome in meta["ruled_zones"].items():
            for outcome, codes in by_outcome.items():
                out.append(f"- {layer_id} {outcome}: " + ", ".join(f"{c} ({n:,})" for c, n in codes.items()))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--normalized", type=Path, required=True, help="the normalize stage's output directory")
    ap.add_argument("--bridge", type=Path, required=True, help="the bridge run directory (lots.parquet + meta.json)")
    ap.add_argument("--out", type=Path, required=True, help="run directory to write for the loader's export")
    ap.add_argument("--quadfit-dir", type=Path, default=None, help="quadfit data tree, for s3_dropped.csv")
    ap.add_argument("--snapshot-date", default=None, help="YYYY-MM-DD (default: the normalized summary's)")
    ap.add_argument(
        "--institutional",
        type=Path,
        default=None,
        help="flats.ingest.institutional's reading (default: the one the bridge's meta.json names)",
    )
    ap.add_argument(
        "--occupancy",
        type=Path,
        default=None,
        help="an occupancy build (occupancy.csv.gz or its directory), whose footprints tell whether public land is built",
    )
    ap.add_argument(
        "--church",
        type=Path,
        default=None,
        help="flats.ingest.church's reading: church land, a tag the scan lists read (FOLLOWUPS 293), never a colour",
    )
    ap.add_argument(
        "--lot-map",
        type=Path,
        default=None,
        help="flats.ingest.lot_map's reading of the newest county lot map: a GREEN lot gone from it or cut "
        "since it was measured is held YELLOW (FOLLOWUPS 332)",
    )
    ap.add_argument(
        "--cemeteries",
        type=Path,
        default=None,
        help="flats.ingest.cemetery's layer (default: the committed one flats/config/cemetery.yaml names)",
    )
    ap.add_argument(
        "--retail-land",
        type=Path,
        default=None,
        help="flats.ingest.retail_land's layer (default: the committed one flats/config/retail_land.yaml names)",
    )
    ap.add_argument(
        "--fire-roads",
        type=Path,
        default=None,
        help="the scan's fire_roads.parquet (default: the one in the bridge folder, or beside quadfit's tables)",
    )
    args = ap.parse_args(argv)
    # Before anything is read: a table older than the rules answers "city not
    # encoded" for a city we hold (FOLLOWUPS 356).
    checked = require_current(args.normalized)
    print(f"lot table current: {checked:,} lots read as today's rules read them", flush=True)
    meta = assign(
        args.normalized,
        args.bridge,
        args.out,
        quadfit_dir=args.quadfit_dir,
        snapshot_date=args.snapshot_date,
        log=lambda m: print(m, flush=True),
        use_gate=load_use_gate(args.bridge),
        institutional=args.institutional,
        occupancy=args.occupancy,
        church=args.church,
        lot_map=args.lot_map,
        cemeteries=args.cemeteries,
        retail_land=args.retail_land,
        fire_roads=args.fire_roads,
    )
    print()
    for line in describe(meta):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
