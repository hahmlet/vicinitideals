"""One-shot port of quadfit's flat rules table into the FLATS hierarchy.

Quadfit stored one ``(jurisdiction, zone)`` table with a single citation per zone
row covering every number in it. FLATS wants a state → county → city tree with
provenance on each value. The two are close enough that the port is mechanical,
with three deliberate differences:

**Everything lands as ``draft``.** Quadfit marked 73 of 96 rows ``verified``, but
that verification was against a coarser standard — one citation for eight numbers
drawn from four different tables. None of it inherits trust here. The original
confidence is preserved in the zone notes so the review queue can be ordered
sensibly: rows quadfit called verified are quick confirmations, rows it flagged
``needs_verification`` are real work.

**Zone-level ``cite_default`` carries the citation.** Each quadfit row had one
source for all its values, which is exactly what ``cite_default`` inheritance
expresses. Values that turn out to come from a different table get their own
citation during verification.

**Jurisdiction-level ``orientation_constraint`` is not ported.** Quadfit set it
per jurisdiction and justified it only in a YAML comment, so there is no citation
to attach and inventing one would defeat the point. It is recorded in the layer
notes as unported work. Zone-level overrides do port — those sit inside a zone
row and inherit its citation.

Run::

    python -m flats.encode.port_quadfit --write
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
QUADFIT_RULES = REPO_ROOT / "Lot Analysis" / "quadfit" / "config" / "rules.yaml"
OUT_ROOT = REPO_ROOT / "flats" / "config" / "jurisdictions"

#: Which county each quadfit jurisdiction sits in. Cities that straddle county
#: lines (Tualatin, Wilsonville, Lake Oswego) are filed under the county holding
#: the bulk of their residential land.
COUNTY: dict[str, str] = {
    "portland": "multnomah",
    "gresham": "multnomah",
    "troutdale": "multnomah",
    "fairview": "multnomah",
    "wood_village": "multnomah",
    "maywood_park": "multnomah",
    "multnomah_unincorporated": "multnomah",
    "lake_oswego": "clackamas",
    "happy_valley": "clackamas",
    "milwaukie": "clackamas",
    "oregon_city": "clackamas",
    "gladstone": "clackamas",
    "canby": "clackamas",
    "sandy": "clackamas",
    "estacada": "clackamas",
    "molalla": "clackamas",
    "west_linn": "clackamas",
    "tualatin": "clackamas",
    "wilsonville": "clackamas",
    "rivergrove": "clackamas",
    "johnson_city": "clackamas",
    "clackamas_unincorporated": "clackamas",
    # Washington County, 2026-09-30. These went the OTHER way: the corpus was
    # read first and `Lot Analysis/quadfit/port_from_flats.py` wrote the
    # rules.yaml rows from it, so :func:`port` skips them (see
    # FLATS_FIRST). Listed here because every reader that joins quadfit
    # output to the corpus goes through :func:`layer_id_for`.
    "washington_unincorporated": "washington",
    "hillsboro": "washington",
    "beaverton": "washington",
    "sherwood": "washington",
    "king_city": "washington",
    "durham": "washington",
    "tigard": "washington",
    "cornelius": "washington",
    "forest_grove": "washington",
}

#: Counties whose rules.yaml rows are DERIVED from the corpus rather than the
#: other way round. Porting them back would overwrite the corpus with its own
#: summary -- every citation, variant and quote replaced by one number.
FLATS_FIRST: frozenset[str] = frozenset({"washington"})

#: quadfit column -> FLATS field. Anything not listed is carried into notes.
FIELD_MAP: dict[str, str] = {
    "quadplex_allowed": "quadplex_allowed",
    "setback_front_ft": "setback_front_ft",
    "setback_side_ft": "setback_side_ft",
    "setback_rear_ft": "setback_rear_ft",
    "setback_street_side_ft": "setback_street_side_ft",
    "min_lot_sqft": "min_lot_sqft",
    "coverage_curve": "coverage_curve",
    "coverage_pct": "max_coverage_pct",
    "max_coverage_pct": "max_coverage_pct",
    "max_far": "max_far",
    "max_height_ft": "max_height_ft",
    "min_frontage_ft": "min_frontage_ft",
    # Added 2026-09-02 with the column itself. Mirrored rather than backported:
    # the corpus read the figure and rules.yaml now carries the same number, so
    # the port maps it 1:1 and the mirror audit can check the two agree.
    "min_density_du_per_acre": "min_density_du_per_acre",
    # Added 2026-09-11, the same way and for the same reason. The corpus held
    # a minimum lot depth for 35 zones in 8 cities and quadfit had no column
    # for it, so the standard was encoded, cited, mirrored and never asked;
    # the column was added to rules.yaml from the corpus's own values via the
    # mirror audit, `like:` chains and all. It maps 1:1 and the mirror audit
    # checks the two agree. This test is how that arrived: the port is the
    # only thing that notices a quadfit column nobody routed anywhere.
    "min_lot_depth_ft": "min_lot_depth_ft",
    # Added 2026-09-11, later the same day, by the same route: the corpus held
    # a minimum lot width for 67 zones in 12 cities and quadfit had one slot
    # for it, `min_frontage_ft`, which s7 judges against the street edge. Now
    # the width has its own column and the frontage column means one thing.
    # Maps 1:1 for every city but West Linn, whose `min_lot_width_ft` is the
    # SECOND width row its tables print -- "Average minimum lot width", the
    # corpus's `min_average_lot_width_ft` -- because its first row is the
    # street edge and already travels as `min_frontage_ft`. The mirror audit's
    # REMAPPED table compares that one city on the right field; this port is a
    # one-shot that ran in August and is kept as the check that no quadfit
    # column goes unrouted, so the 1:1 here is a route, not a reading.
    "min_lot_width_ft": "min_lot_width_ft",
    # Zone-level orientation carries the zone's own citation, so it ports. Only
    # the jurisdiction-level default is unciteable — see the layer notes.
    "orientation_constraint": "orientation_constraint",
}

#: Keys that travel the OTHER WAY and so are not data loss when this port
#: ignores them. Everything else in quadfit's table is an original number that
#: has to reach a FLATS field or it is silently dropped -- which is what
#: `unported` counts. The step-back planes are the exception: the corpus read
#: them off the page first, and rules.yaml grew a `step_back_rear` /
#: `step_back_side` key on 2026-09-02 only so the pipeline could DERIVE the
#: setback a 26-foot building owes from the plane the code states, instead of
#: standing at a printed figure that assumes a shorter house. Porting them back
#: would be a round trip: the corpus already holds them, with the citation they
#: came from.
#:
#: `lot_size_bands` is the second, and it arrived the same way. Wilsonville
#: 4.113(.02) prints its setbacks as two lists -- "For lots over 10,000 square
#: feet" and "For lots not exceeding 10,000 square feet" -- and Milwaukie's
#: Table 19.302-1 and Gresham's MDR-24 density floor band the same way. The
#: corpus reads those bands off the page as `variants` carrying a `band:`, one
#: quote apiece; rules.yaml grew a flat `{field: [[threshold, value]]}` mirror
#: of them so the pipeline could apply the right column to a lot whose area it
#: knows. All 27 rows of that mirror are held here -- 24 until 2026-09-11,
#: when Milwaukie R-MD's lot width joined as the first band that TIGHTENS
#: with lot size, 30 / 50 / 60 ft, and 27 from the same evening, when R-MD's
#: street frontage joined as the first band that is not monotonic at all,
#: 35 / 30 / 35 / 35 -- which
#: `test_a_backported_band_has_to_already_be_here` walks and asserts.
#:
#: One difference is deliberate and runs the safe way: quadfit takes the
#: larger-lot column at exactly the threshold, where the code -- and so the
#: corpus -- puts a 10,000 sq ft lot in the "not exceeding" list. At that one
#: lot size quadfit asks for the bigger setback and the smaller coverage, which
#: is conservative. It is a rounding convention, not a reading, and the corpus
#: is the one that matches the sentence.
#:
#: `setback_alley_ft` is the third, from 2026-09-12, and it is the same story
#: with one field's name changed. PCC 33.110.220.D.9 -- "No side, rear, or
#: garage entrance setback is required from a lot line abutting an alley" --
#: was read by the reading queue on 2026-09-07 and is held on every Portland
#: R and RM zone as an `exempt: true` variant `when: [abuts_alley]` on
#: `setback_garage_entrance_ft`, quoting the sentence. rules.yaml grew a flat
#: zero for the same zones only so that s5 could cut the building envelope to
#: the alley line instead of a rear setback short of it. The port cannot route
#: a number into a variant, and the corpus is the one holding the sentence
#: with its citation, so the key is held here and
#: `test_the_alley_setback_has_to_already_be_here` walks every zone that
#: states it. The REAR half of the sentence joined on 2026-09-13 as an
#: `exempt: true` variant `when: [alley_at_rear]` on `setback_rear_ft` -- the
#: fact that names the line, filled from quadfit's measured alley edges by
#: `flats.geom.alley` -- because keyed to the lot-level `abuts_alley` it would
#: open the rear yard of a lot whose alley runs down its side. The SIDE half
#: joined on 2026-09-15 on a field of its own, `setback_alley_side_ft` -- the
#: side setback on the one side line abutting an alley -- as a plain
#: `exempt: true`: `setback_side_ft` is one number for both side lines and an
#: exemption on it would have waived the far side yard too, the false-GREEN
#: direction, and a per-line field needs no switch because the envelope
#: reads it for the alley edge alone. So one quadfit zero is three corpus
#: entries, one per clause of the sentence, and the proof test walks all
#: three.
#:
#: `min_frontage_cul_de_sac_ft` is the fourth, from 2026-09-15, and it is the
#: alley story again on a different row. Happy Valley's district tables print
#: "Lots fronting on cul-de-sac" above "All other lots" (35 against 50 in R-5
#: to R-10, 50 to 70 against 60 to 100 in R-15 to R-40) and Wilsonville's
#: Table 2 note F and Table 8A note J reduce PDR-3, PDR-4 and RN to 24. The
#: corpus read every one of those rows first and refused them in a comment,
#: for the one reason a looser row should be refused: nothing measured the
#: fact. quadfit's s4 measures it now (`fronts_cul_de_sac`: the front chords
#: on one circle of a turnaround's radius, turning toward the street, with a
#: street ending inside it), rules.yaml grew the column so s7 could apply the
#: row on the lots it measured, and the corpus holds the same number as a
#: `fronts_cul_de_sac` variant on `min_frontage_ft`, filled by
#: `flats.geom.culdesac`. The port cannot route a number into a variant, so
#: the key is held here and `test_the_cul_de_sac_frontage_has_to_already_be_here`
#: walks every zone that states it, both ways.
#:
#: `min_lot_width_cul_de_sac_ft` is the fifth, from 2026-09-15 evening, and
#: it is the same relief on a different line. Tualatin's Tables 40.220 and
#: 41.220 say of the quadplex row's 50 ft of lot WIDTH -- measured at the
#: centre of the lot, TDC 31.060, not along the street -- "May be reduced to
#: 30 feet if on a cul-de-sac." The corpus holds it as a `fronts_cul_de_sac`
#: variant on `min_lot_width_ft` in both zones; rules.yaml states the column
#: on RL alone, because RML's width is an average the quadfit measurement does
#: not take and a bulb row cannot stand under an interior row that is not
#: there. `test_the_cul_de_sac_width_has_to_already_be_here` walks it both
#: ways and names RML as the one zone held in the corpus and not the mirror.
BACKPORTED: frozenset[str] = frozenset(
    {"step_back_rear", "step_back_side", "lot_size_bands", "setback_alley_ft",
     "min_frontage_cul_de_sac_ft", "min_lot_width_cul_de_sac_ft"}
)

#: Where the corpus holds a backported key that is not a step-back plane or a
#: band, by the SHAPE of the quadfit value: the proof test looks here. A
#: `setback_alley_ft` of zero is Portland's waiver, and the corpus holds it
#: as the `abuts_alley` exemption on the garage entrance (a lot-level fact
#: is the right key for a garage: the entrance is wherever the alley is),
#: since 2026-09-13 as the `alley_at_rear` exemption on the rear setback,
#: and since 2026-09-15 as a plain exemption on `setback_alley_side_ft`,
#: the field that is the alley-side line (:data:`ZERO_ALSO_HELD_ON`). A
#: non-zero one is Gresham's "Rear With Alley" column, and the
#: corpus holds it as an `alley_at_rear` variant on `setback_rear_ft`
#: carrying the same number -- switched by `alley_at_rear` ALONE, because a
#: variant also keyed to `unit_lots` is the townhouse row and quadfit draws
#: the one-lot plat. A `min_frontage_cul_de_sac_ft` is Happy Valley's "Lots
#: fronting on cul-de-sac" row or Wilsonville's note F / note J, and the
#: corpus holds it as a `fronts_cul_de_sac` variant on `min_frontage_ft` --
#: again switched by the fact ALONE, because the `[unit_lots,
#: fronts_cul_de_sac]` pair beside it is the townhome row spelled out so a
#: townhome pod on a bulb does not tie. A `min_lot_width_cul_de_sac_ft` is
#: Tualatin's "may be reduced to 30 feet if on a cul-de-sac" on the lot
#: WIDTH row, held the same way on `min_lot_width_ft`.
HELD_AS_VARIANT: dict[str, dict[str, tuple[str, str]]] = {
    "setback_alley_ft": {
        "zero": ("setback_garage_entrance_ft", "abuts_alley"),
        "number": ("setback_rear_ft", "alley_at_rear"),
    },
    "min_frontage_cul_de_sac_ft": {
        "number": ("min_frontage_ft", "fronts_cul_de_sac"),
    },
    "min_lot_width_cul_de_sac_ft": {
        "number": ("min_lot_width_ft", "fronts_cul_de_sac"),
    },
}

#: The side half of Portland's alley zero is not a variant at all but a field
#: that names the line -- the side setback on the one side lot line abutting
#: an alley -- held as `exempt: true` on every zone that holds the other two
#: halves. A quadfit zone stating `setback_alley_ft: 0` has to hold this too.
ZERO_ALSO_HELD_ON: dict[str, str] = {"setback_alley_ft": "setback_alley_side_ft"}

#: Retrieval dates from the quadfit header. Clackamas was compiled later.
RETRIEVED = {"multnomah": "2026-07-24", "clackamas": "2026-07-28", "washington": "2026-09-28"}

STATE_LAYER = """\
# Oregon statewide preemption layer.
#
# Values here apply to every jurisdiction below unless a more specific layer
# overrides them — except where marked `preempts: true`, which a local standard
# may not exceed. Everything is `draft` until confirmed against the adopted rule
# text; nothing in this file has been verified.
label: Oregon
kind: state
notes: >-
  HB 2001 / OAR 660-046 middle-housing mandate. ORS 197A.400 (renumbered from
  ORS 197.307(4), operative 2025-07-01) requires local governments to apply only
  clear and objective standards to housing development, which is what makes this
  screen tractable at all.
defaults:
  parking_min_per_unit:
    value: 1.0
    preempts: true
    cite: "OAR 660-046-0220"
    url: "https://oregon.public.law/rules/oar_660-046-0220"
    retrieved: 2026-08-12
    status: draft
"""


def layer_id_for(jurisdiction: str) -> str:
    """quadfit jurisdiction name -> FLATS layer id.

    The bridge between the old flat namespace and the hierarchy, used by the
    port itself and by anything joining legacy pipeline output to the new rules.
    """
    county = COUNTY.get(jurisdiction)
    if county is None:
        raise KeyError(f"no county mapping for jurisdiction {jurisdiction!r}")
    stem = "_unincorporated" if jurisdiction.endswith("_unincorporated") else jurisdiction.replace("_", "-")
    return f"or/{county}/{stem}"


def load_quadfit() -> dict[str, Any]:
    return yaml.safe_load(QUADFIT_RULES.read_text(encoding="utf-8"))


def port_zone(row: dict[str, Any], retrieved: str) -> tuple[dict[str, Any], list[str]]:
    """One quadfit zone row -> one FLATS zone block."""
    out: dict[str, Any] = {}
    unported: list[str] = []

    src, url = row.get("source"), row.get("source_url")
    if src and url:
        out["cite_default"] = {"cite": src, "url": url, "retrieved": retrieved}

    for key, value in row.items():
        # `corpus_amendment` names the corpus block a FLATS-first row was
        # written from (Portland CI1, RICAP 11); it is provenance, not a standard.
        if key in ("zone", "source", "source_url", "confidence", "notes", "corpus_amendment"):
            continue
        if key in BACKPORTED:
            continue
        mapped = FIELD_MAP.get(key)
        if mapped is None:
            unported.append(f"{key}={value!r}")
            continue
        out[mapped] = value

    # Preserve quadfit's own confidence so the review queue can be ordered:
    # `verified` rows are confirmations, `needs_verification` rows are real work.
    note_parts = [f"quadfit confidence: {row.get('confidence', 'unknown')}"]
    if row.get("notes"):
        note_parts.append(str(row["notes"]))
    if unported:
        note_parts.append("UNPORTED from quadfit: " + "; ".join(unported))
    out["notes"] = " | ".join(note_parts)
    return out, unported


def port(write: bool) -> dict[str, Any]:
    cfg = load_quadfit()
    stats: Counter[str] = Counter()
    unported_all: list[str] = []
    files: dict[Path, str] = {}

    files[OUT_ROOT / "or" / "_state.yaml"] = STATE_LAYER

    for jname, jdata in (cfg.get("jurisdictions") or {}).items():
        county = COUNTY.get(jname)
        if county is None:
            raise SystemExit(f"no county mapping for jurisdiction {jname!r} — add it to COUNTY")
        if county in FLATS_FIRST:
            continue
        retrieved = RETRIEVED[county]

        is_uninc = jname.endswith("_unincorporated")
        path = OUT_ROOT / Path(layer_id_for(jname) + ".yaml")

        zones: dict[str, Any] = {}
        for row in jdata.get("zones") or []:
            block, unported = port_zone(row, retrieved)
            zones[str(row["zone"])] = block
            stats["zones"] += 1
            stats[f"confidence_{row.get('confidence', 'unknown')}"] += 1
            unported_all.extend(f"{jname}:{row['zone']}: {u}" for u in unported)

        notes = [
            "Ported from quadfit rules.yaml. Every value is `draft` — quadfit's "
            "verification was against a coarser standard (one citation per row) "
            "and does not carry over."
        ]
        if jdata.get("orientation_constraint"):
            notes.append(
                f"UNPORTED: orientation_constraint={jdata['orientation_constraint']!r}. "
                f"quadfit justified this in a YAML comment with no citation; it needs "
                f"its own encoding rather than invented provenance."
            )

        layer: dict[str, Any] = {
            "label": jname.replace("_", " ").title(),
            "kind": "unincorporated" if is_uninc else "city",
            "eligible": bool(jdata.get("eligible", True)),
            "notes": " ".join(notes),
            "ingest": {
                # GEOID is joined from the TIGER places layer at ingest and never
                # hand-typed; the slug is what humans navigate by.
                "geoid": None,
                "juris_city_codes": jdata.get("juris_city_codes") or [],
                "zoning_layer": jdata.get("zoning_layer"),
                "zone_field": jdata.get("zone_field"),
                "strip_lowercase_suffix": bool(jdata.get("strip_lowercase_suffix", False)),
            },
            "zones": zones,
        }
        files[path] = yaml.safe_dump(layer, sort_keys=False, allow_unicode=True, width=100)
        stats["layers"] += 1
        stats[f"county_{county}"] += 1
        if not layer["eligible"]:
            stats["ineligible"] += 1

    if write:
        for path, body in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")

    return {"stats": dict(stats), "unported": unported_all, "files": sorted(map(str, files))}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true", help="Write files (otherwise dry run).")
    args = ap.parse_args()

    result = port(args.write)
    stats = result["stats"]
    print(f"{'WROTE' if args.write else 'DRY RUN'} — {stats.get('layers')} layers, {stats.get('zones')} zones")
    for key in sorted(stats):
        if key.startswith(("confidence_", "county_")) or key == "ineligible":
            print(f"  {key}: {stats[key]}")
    if result["unported"]:
        print(f"\n{len(result['unported'])} unported field(s):")
        for u in result["unported"][:20]:
            print(f"  {u}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
