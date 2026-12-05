"""Every lot in a county-map snapshot, with what the screen knows before measuring.

The bridge (:mod:`flats.ingest.quadfit`) screens the lots quadfit measured --
the 289,845 that survived its structural filter -- and nothing else. The county
holds 453,000. The ones that never reached a measurement are not nothing: a
lot whose zone the rules do not hold, a lot in a city that is switched off, a
lot outside the growth boundary, a lot too small to measure. Each of those is
an answer the page owes ("we do not know, and here is why"), and a refresh that
brings a new zone code into the county has to be able to say so instead of
dropping the lot on the floor the way quadfit's s3 does (C4 in the refresh plan).

This stage builds the lot table from the snapshot's taxlot file, one row per
``(county, tlid)``:

* **jurisdiction** -- the FLATS layer id, from RLIS ``JURIS_CITY`` through each
  layer's ``ingest.juris_city_codes``; the two unincorporated layers share the
  blank code and the county letter decides. A city with no layer is
  ``None`` (Molalla, Barlow -- outside the encoded map).
* **zone** -- the majority-area join against the layer's zoning dataset from
  the same snapshot (:meth:`flats.ingest.sources.Pipeline.for_layer`), the
  code normalised the way the layer's ingest hints say (whitespace; Portland's
  lowercase suffix), and then kept only when the layer's rules hold it -- as a
  zone block, or through an ``alias`` ruling (``MURm2`` screens as ``MURM2``).
  ``zone_raw`` always keeps what the map said. A code the rules lack is one of
  two things: ruled (``layer.zone_rulings`` -- another jurisdiction's pocket,
  an unholdable district, a chapter not encoded yet; counted in
  ``ruled_zones`` by outcome) or NEW -- neither a zone nor a ruling, counted in
  ``new_zones.json`` by layer, the one list the refresh gate flags. A zone
  where the building is forbidden is a zone block (``quadplex_allowed:
  false``), so it is held, and the assign stage answers RED for it.
* **gate** -- why the screen cannot answer for this lot without a measurement
  it does not have, or ``None`` when nothing here stands in the way:
  ``JURISDICTION_NOT_ENCODED``, ``JURISDICTION_OFF`` (a layer with
  ``eligible: false`` or switched off in the registry -- Lake Oswego, HUMAN_TODO
  16), ``OUTSIDE_UGB`` (beyond the Metro boundary, which beats city limits
  except in the cities outside the Metro district that keep their own --
  ``flats/config/unscreened.yaml`` ``own_ugb``; Steph 2026-12-05), ``NO_ZONE`` (no zoning polygon covers
  the lot), ``ZONE_NOT_ENCODED`` (a code never ruled on), ``ZONE_POCKET``,
  ``ZONE_UNENCODABLE``, ``ZONE_TO_READ`` (a ruled code, by its outcome). The
  assign stage turns a gate into an ``unknown`` result with that reason.
* **pocket** -- a code ruled ``pocket`` is another layer's zoning carried on
  this layer's map (county zoning inside a city line, a city's code on the
  county's fabric). The lot keeps its jurisdiction and is screened under the
  other layer: ``rules_layer`` names it and ``zone`` is its block there --
  the ruling's ``zone``, the map's own spelling, or, for a label that names no
  district (Troutdale's ``NSA``), the other layer's zoning map read for the
  lot. The other layer's gates apply (switched off, outside the boundary). A
  pocket the other layer holds no block for stays ``ZONE_POCKET``; both are
  counted in the summary's ``pockets``.
* **assessor** -- the RLIS roll values (land, building, total, assessed, year
  built, building sqft, last sale, property code, state class, land use) as
  columns, adopted on every refresh -- Steph's "updated information we need to
  adopt as well".
* **condo** -- :func:`flats.normalize.condo.check_condo`; ``excluded`` rows
  (air parcels) are dropped and counted, ``suspect`` kept and marked.

What is dropped, and counted in ``funnel.json``: features with no usable
polygon; the right-of-way and water pseudo-lots (``NOT_A_TAXLOT_RE``); a
``(county, tlid)`` the file carries twice (the larger polygon stays); condo
air parcels; and condo stacks -- units platted on one identical footprint
collapse to one representative with ``stack_count``, the way quadfit's s1
does, so the two lot universes agree on what a lot is. Every dropped record
that has a ``(county, tlid)`` is also named in ``excluded.csv.gz`` with its
step and reason, so a later stage that meets the TLID again (quadfit's s1
measured 2,001 condominium unit records the September table lacked -- its
own condo test looks for stacked geometry, not the roll's property code)
can tell "not land" from "missing".

Outputs under ``--out``: ``lots.parquet`` (a ``wkb`` column carries the full
valid geometry, every part), ``excluded.csv.gz``, ``funnel.json``,
``new_zones.json``, ``summary.json``, ``summary.md``.

Runs on the analysis host (shapely, pyarrow, pandas)::

    python -m flats.ingest.normalize --snapshot 2026-09-18
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from flats.ingest.acquire import SNAPSHOTS, read_manifest, snapshot_dir
from flats.ingest.delta import COUNTY_NAMES, DEFAULT_COUNTIES, iter_features
from flats.ingest.sources import Pipeline, Provides, load_pipeline
from flats.normalize.condo import CondoVerdict, check_condo
from flats.rules.loader import load_rules
from flats.rules.model import POCKET_ZONE_FROM_MAP, Layer, ZoneRuling

#: The right-of-way and the water, which RLIS holds as polygons of their own
#: (Multnomah ``-STR`` / ``-RIV`` / ``-RR``, Clackamas ``ROADS`` / ``WATER``,
#: Washington ``ROW`` -- 2,467 of them were screened as lots until
#: 2026-10-02, three of them GREEN). quadfit's ``common.NOT_A_TAXLOT_RE``,
#: verbatim; a divergence here would make the two lot universes disagree on
#: what a lot is.
NOT_A_TAXLOT_RE = re.compile(r"(?:-STR|-RIV|-RR|ROADS|WATER|ROW)$")

#: ``excluded.csv.gz``: one row per record the lot table dropped by name.
EXCLUDED_COLUMNS = ("county", "tlid", "step", "reason", "area_sqft", "prop_code")

#: RLIS roll attributes carried as columns and adopted on every refresh.
ASSESSOR_FIELDS = (
    "LANDVAL",
    "BLDGVAL",
    "TOTALVAL",
    "ASSESSVAL",
    "YEARBUILT",
    "BLDGSQFT",
    "SALEDATE",
    "SALEPRICE",
    "PROP_CODE",
    "STATECLASS",
    "LANDUSE",
    "TAXCODE",
)

#: Below this share of the lot's area under its majority zone, the lot is
#: split-zoned (quadfit's ``s2_assign.SPLIT_ZONE_THRESHOLD``).
SPLIT_ZONE_THRESHOLD = 0.9

#: The share of a pocket lot the other layer's zoning map has to cover with
#: one code before that code is the lot's (:func:`normalize` step 5b).
POCKET_MAP_SHARE = 0.5

#: Why a lot cannot be screened without a measurement it does not have.
GATES = (
    "JURISDICTION_NOT_ENCODED",
    "JURISDICTION_OFF",
    "OUTSIDE_UGB",
    "NO_ZONE",
    "ZONE_NOT_ENCODED",
    "ZONE_POCKET",
    "ZONE_UNENCODABLE",
    "ZONE_TO_READ",
)
#: The gate a ruled zone code lands on, by the ruling's outcome. ``alias`` is
#: absent on purpose: an alias resolves to a held zone and gates nothing.
RULED_GATES = {"pocket": "ZONE_POCKET", "unencodable": "ZONE_UNENCODABLE", "to_read": "ZONE_TO_READ"}

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "data" / "flats" / "normalized"

LOT_COLUMNS = (
    "county",
    "tlid",
    "juris_city",
    "jurisdiction",
    "site_address",
    "site_city",
    "site_zip",
    "area_sqft",
    "part_count",
    "stack_count",
    "condo_verdict",
    "condo_reason",
    "zone_raw",
    "zone",
    "rules_layer",
    "zone_frac",
    "split_zone",
    "inside_ugb",
    "gate",
    *ASSESSOR_FIELDS,
    "wkb",
)


# --- jurisdiction ------------------------------------------------------------


@dataclass(frozen=True)
class Jurisdictions:
    """RLIS ``JURIS_CITY`` (+ county letter) -> FLATS layer id, from the layers' ingest hints."""

    by_code: dict[str, tuple[str, ...]]

    @classmethod
    def from_layers(cls, layers: dict[str, Layer]) -> Jurisdictions:
        by_code: dict[str, list[str]] = defaultdict(list)
        for layer_id, layer in sorted(layers.items()):
            if layer.kind in ("state", "county"):
                continue
            for code in layer.ingest.get("juris_city_codes") or ():
                by_code[str(code).strip().upper()].append(layer_id)
        return cls({k: tuple(v) for k, v in by_code.items()})

    def layer_for(self, juris_city: Any, county: str | None) -> str | None:
        """The layer whose codes hold ``juris_city``; the county picks between two that share one."""
        code = str(juris_city or "").strip().upper()
        found = self.by_code.get(code, ())
        if len(found) == 1:
            return found[0]
        if not found:
            return None
        for layer_id in found:
            if county and layer_id.startswith(f"or/{county}/"):
                return layer_id
        return None


# --- zone ---------------------------------------------------------------------


def normalize_zone(raw: Any, *, strip_lowercase_suffix: bool = False) -> str | None:
    """The zone code as the rules spell it: whitespace off, Portland's lowercase suffix off."""
    if raw is None:
        return None
    code = str(raw).strip()
    if not code:
        return None
    if strip_lowercase_suffix:
        stripped = code.rstrip("abcdefghijklmnopqrstuvwxyz")
        if stripped:
            code = stripped
    return code


def zone_for(layer: Layer | None, zone_raw: Any) -> tuple[str | None, str | None]:
    """``(normalised code, zone)`` -- ``zone`` is the block the layer screens the
    code under (itself, or what an alias ruling names), None when it holds none."""
    if layer is None:
        return normalize_zone(zone_raw), None
    code = normalize_zone(zone_raw, strip_lowercase_suffix=bool(layer.ingest.get("strip_lowercase_suffix")))
    if code is None:
        return None, None
    return code, layer.holds(code)


def ruling_for(layer: Layer | None, code: str | None) -> str | None:
    """The outcome of the layer's ruling on a map code the rules do not hold as a
    zone -- ``pocket``, ``unencodable``, ``to_read`` -- or None when nothing was ruled."""
    if layer is None or code is None:
        return None
    ruling = layer.zone_rulings.get(code)
    return None if ruling is None or ruling.outcome == "alias" else ruling.outcome


def pocket_of(layer: Layer | None, code: str | None) -> ZoneRuling | None:
    """The layer's ``pocket`` ruling on a map code, or None."""
    if layer is None or code is None:
        return None
    ruling = layer.zone_rulings.get(code)
    return ruling if ruling is not None and ruling.outcome == "pocket" else None


def pocket_zone(
    ruling: ZoneRuling, code: str, layers: dict[str, Layer], map_raw: Any = None
) -> tuple[Layer | None, str | None]:
    """``(the other layer, its block)`` a pocket lot screens under; the block is
    None when that layer holds none for the code (or its map read nothing)."""
    other = layers.get(ruling.of or "")
    if other is None:
        return None, None
    wanted = ruling.pocket_code(code)
    if wanted is None:
        wanted = normalize_zone(map_raw, strip_lowercase_suffix=bool(other.ingest.get("strip_lowercase_suffix")))
    return other, (other.holds(wanted) if wanted else None)


def pocket_read_by_hand(ruling: ZoneRuling | None, row: dict[str, Any]) -> str | None:
    """The district a pocket ruling's ``lots`` reads for this lot, or None --
    used only where the other layer's own map reads nothing (step 5b)."""
    return ruling.read_by_hand(row["tlid"]) if ruling is not None else None


def assign_majority_zone(lot_geoms: list, zone_geoms: list, zone_codes: list) -> tuple[list, list]:
    """Vectorised majority-area zone join; ``(zone_raw, zone_frac)`` aligned with ``lot_geoms``.

    quadfit's ``s2_assign.assign_majority_zone``, verbatim in effect: the zone
    whose polygons cover the most of the lot wins, ``zone_frac`` is that
    share of the lot's area.
    """
    import numpy as np
    import shapely
    from shapely.strtree import STRtree

    zone_out: list[str | None] = [None] * len(lot_geoms)
    frac_out: list[float | None] = [None] * len(lot_geoms)
    if not lot_geoms or not zone_geoms:
        return zone_out, frac_out
    lots = np.array(lot_geoms, dtype=object)
    zones = np.array(zone_geoms, dtype=object)
    tree = STRtree(zones)
    li, zi = tree.query(lots, predicate="intersects")
    inter_area = shapely.area(shapely.intersection(lots[li], zones[zi]))
    best: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for lot_idx, zone_idx, a in zip(li, zi, inter_area):
        if a > 0:
            best[int(lot_idx)][zone_codes[int(zone_idx)]] += float(a)
    lot_areas = shapely.area(lots)
    for lot_idx, zmap in best.items():
        code, area = max(zmap.items(), key=lambda kv: kv[1])
        zone_out[lot_idx] = code
        frac_out[lot_idx] = min(1.0, area / lot_areas[lot_idx]) if lot_areas[lot_idx] else None
    return zone_out, frac_out


def load_zoning(path: Path, zone_field: str) -> tuple[list, list[str]]:
    """A zoning dataset's polygons and codes, valid and in the working CRS."""
    import shapely
    from shapely.geometry import shape

    geoms: list = []
    codes: list[str] = []
    for feature in iter_features(path):
        raw = feature.get("geometry")
        if not raw:
            continue
        try:
            geom = shape(raw)
        except Exception:
            continue
        if geom.is_empty:
            continue
        if not geom.is_valid:
            geom = shapely.make_valid(geom)
        props = feature.get("properties") or {}
        geoms.append(geom)
        codes.append(str(props.get(zone_field) if props.get(zone_field) is not None else ""))
    return geoms, codes


def gate_for(
    layer: Layer | None,
    *,
    on: bool,
    inside_ugb: bool,
    zone_raw: str | None,
    zone: str | None,
    ruling: str | None = None,
    ugb_governs: bool | None = None,
) -> str | None:
    """Why the screen cannot answer for this lot, or None.

    ``ruling`` is :func:`ruling_for`'s answer for the map's code: a ruled code
    gates on its outcome, a code nobody ruled on gates ``ZONE_NOT_ENCODED``.

    ``ugb_governs`` says whether the growth boundary read for ``inside_ugb``
    is this lot's own (:meth:`flats.ingest.unscreened.Unscreened.ugb_governs`:
    Metro's, everywhere but the cities outside the Metro district). Where it
    governs, outside it comes first and beats city limits, a switched-off
    city and an unencoded one alike (Steph 2026-12-05: "red with a flag for
    outside UGB, period"). ``None`` keeps the rule from before that ruling:
    only unincorporated county land is called outside.
    """
    if ugb_governs is not None and ugb_governs and not inside_ugb:
        return "OUTSIDE_UGB"
    if layer is None:
        return "JURISDICTION_NOT_ENCODED"
    if not layer.eligible or not on:
        return "JURISDICTION_OFF"
    if ugb_governs is None and layer.kind == "unincorporated" and not inside_ugb:
        return "OUTSIDE_UGB"
    if zone_raw is None:
        return "NO_ZONE"
    if zone is None:
        return RULED_GATES.get(ruling or "", "ZONE_NOT_ENCODED")
    return None


# --- the stage ------------------------------------------------------------------


def _clean_polygon(raw: dict[str, Any] | None) -> tuple[Any | None, float, int]:
    """(valid multi/polygon of every part, area, part count); None when degenerate."""
    import shapely
    from shapely import get_parts
    from shapely.geometry import MultiPolygon, shape

    if not raw:
        return None, 0.0, 0
    try:
        geom = shape(raw)
    except Exception:
        return None, 0.0, 0
    if geom.is_empty:
        return None, 0.0, 0
    if not geom.is_valid:
        geom = shapely.make_valid(geom)
    parts = [p for p in get_parts(geom) if p.geom_type == "Polygon" and p.area > 0]
    if not parts:
        return None, 0.0, 0
    whole = parts[0] if len(parts) == 1 else MultiPolygon(parts)
    return whole, float(sum(p.area for p in parts)), len(parts)


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize(
    snapshot: Path,
    out: Path,
    *,
    layers: dict[str, Layer] | None = None,
    pipeline: Pipeline | None = None,
    counties: Iterable[str] = DEFAULT_COUNTIES,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Build the lot table for one snapshot; returns the summary written beside it."""
    import numpy as np
    import pandas as pd
    import shapely
    from shapely.strtree import STRtree

    say = log or (lambda _msg: None)
    started = time.monotonic()
    layers = layers or load_rules()
    pipeline = pipeline or load_pipeline()
    manifest = read_manifest(snapshot)
    jurisdictions = Jurisdictions.from_layers(layers)
    wanted = set(counties)

    def dataset_file(key: str) -> Path:
        entry = (manifest.get("datasets") or {}).get(key) or {}
        return snapshot / str(entry.get("file") or f"{key}.geojson")

    taxlots = next((d for d in pipeline.datasets.values() if d.provides is Provides.lots), None)
    if taxlots is None:
        raise SystemExit("the registry has no dataset that provides lots")
    path = dataset_file(taxlots.key)
    if not path.is_file():
        raise SystemExit(f"{path} is not in the snapshot")

    # 1. Every feature, cleaned; pseudo-lots and duplicates out.
    funnel: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    ledger: list[dict[str, Any]] = []

    def drop(county: str, tlid: str, step: str, reason: str | None, area: float | None, prop_code: Any) -> None:
        ledger.append(
            {
                "county": county,
                "tlid": tlid,
                "step": step,
                "reason": reason or "",
                "area_sqft": round(area, 1) if area is not None else "",
                "prop_code": _text(prop_code) or "",
            }
        )

    for feature in iter_features(path):
        counts["features"] += 1
        props = feature.get("properties") or {}
        letter = str(props.get("COUNTY") or "").strip().upper()
        county = COUNTY_NAMES.get(letter, letter.lower())
        if county not in wanted:
            counts["other_county"] += 1
            continue
        tlid = str(props.get("TLID") or "").rstrip()
        if not tlid:
            counts["no_tlid"] += 1
            continue
        if NOT_A_TAXLOT_RE.search(tlid):
            counts["not_a_taxlot"] += 1
            drop(county, tlid, "not_a_taxlot", None, None, props.get("PROP_CODE"))
            continue
        geom, area, parts = _clean_polygon(feature.get("geometry"))
        if geom is None:
            counts["no_geometry"] += 1
            drop(county, tlid, "no_geometry", None, None, props.get("PROP_CODE"))
            continue
        key = (county, tlid)
        if key in rows:
            counts["duplicate_tlid"] += 1
            if rows[key]["area_sqft"] >= area:
                drop(county, tlid, "duplicate_tlid", "smaller copy", area, props.get("PROP_CODE"))
                continue
            drop(county, tlid, "duplicate_tlid", "smaller copy", rows[key]["area_sqft"], rows[key].get("PROP_CODE"))
        row: dict[str, Any] = {
            "county": county,
            "tlid": tlid,
            "juris_city": _text(props.get("JURIS_CITY")),
            "site_address": _text(props.get("SITEADDR")),
            "site_city": _text(props.get("SITECITY")),
            "site_zip": _text(props.get("SITEZIP")),
            "area_sqft": area,
            "part_count": parts,
            "geom": geom,
            "COUNTY": letter,
        }
        for f in ASSESSOR_FIELDS:
            row[f] = props.get(f)
        rows[key] = row
    say(f"{counts['features']:,} features read in {time.monotonic() - started:.0f}s; {len(rows):,} lots kept")
    funnel.append({"step": "features", "count": counts["features"]})
    for step in ("other_county", "no_tlid", "not_a_taxlot", "no_geometry", "duplicate_tlid"):
        funnel.append({"step": step, "dropped": counts[step]})

    # 2. Condo: air parcels out, suspects marked; stacks collapsed to one.
    lots = list(rows.values())
    kept: list[dict[str, Any]] = []
    excluded: Counter[str] = Counter()
    for row in lots:
        verdict = check_condo({"area_sqft": row["area_sqft"], "BLDGSQFT": row["BLDGSQFT"], "PROP_CODE": row["PROP_CODE"], "COUNTY": row["COUNTY"]})
        row["condo_verdict"] = verdict.verdict.value
        row["condo_reason"] = verdict.reason or None
        if verdict.verdict is CondoVerdict.excluded:
            excluded[verdict.reason] += 1
            drop(row["county"], row["tlid"], "condo_excluded", verdict.reason, row["area_sqft"], row["PROP_CODE"])
            continue
        kept.append(row)
    funnel.append({"step": "condo_excluded", "dropped": len(lots) - len(kept), "reasons": dict(sorted(excluded.items()))})
    lots = kept
    stacks: dict[tuple[str, float, float, int], list[dict[str, Any]]] = defaultdict(list)
    for row in lots:
        c = row["geom"].centroid
        stacks[(row["county"], round(c.x, 1), round(c.y, 1), round(row["area_sqft"]))].append(row)
    kept = []
    for members in stacks.values():
        members.sort(key=lambda r: r["tlid"])
        members[0]["stack_count"] = len(members)
        kept.append(members[0])
        for other in members[1:]:
            drop(other["county"], other["tlid"], "condo_stack", f"stacked on {members[0]['tlid']}", other["area_sqft"], other["PROP_CODE"])
    funnel.append({"step": "condo_stack", "dropped": len(lots) - len(kept)})
    lots = sorted(kept, key=lambda r: (r["county"], r["tlid"]))
    say(f"{len(lots):,} lots after condo ({len(rows) - len(lots):,} out)")

    # 3. Jurisdiction.
    for row in lots:
        row["jurisdiction"] = jurisdictions.layer_for(row["juris_city"], row["county"])
    unmapped: Counter[str] = Counter(str(r["juris_city"] or "<blank>") for r in lots if r["jurisdiction"] is None)
    funnel.append({"step": "jurisdiction_unmapped", "count": sum(unmapped.values()), "juris_city": dict(unmapped.most_common())})

    # 4. Zone, one zoning dataset at a time, for every layer that has one.
    for row in lots:
        row["zone_raw"] = None
        row["zone_frac"] = None
    by_layer: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in lots:
        if row["jurisdiction"] is not None:
            by_layer[row["jurisdiction"]].append(row)
    zoning_used: dict[str, str] = {}
    for layer_id, members in sorted(by_layer.items()):
        datasets = pipeline.for_layer(layer_id, Provides.zoning)
        if not datasets:
            say(f"{layer_id}: no zoning dataset in the registry; {len(members):,} lots stay unzoned")
            continue
        ds = datasets[0]
        zpath = dataset_file(ds.key)
        if not zpath.is_file():
            raise SystemExit(f"{layer_id}: zoning dataset {ds.key} is not in the snapshot ({zpath})")
        if not ds.zone_field:
            raise SystemExit(f"{ds.key}: a zoning dataset needs a zone_field")
        zgeoms, zcodes = load_zoning(zpath, ds.zone_field)
        zone_raw, zone_frac = assign_majority_zone([r["geom"] for r in members], zgeoms, zcodes)
        for row, zr, zf in zip(members, zone_raw, zone_frac):
            row["zone_raw"] = _text(zr)
            row["zone_frac"] = zf
        zoning_used[layer_id] = ds.key
        say(f"{layer_id}: {len(members):,} lots against {len(zgeoms):,} {ds.key} polygons")

    # 5. Inside the growth boundary.
    boundary = next((d for d in pipeline.datasets.values() if d.provides is Provides.boundary), None)
    inside = np.zeros(len(lots), dtype=bool)
    if boundary is not None and lots:
        ugb_geoms, _ = load_zoning(dataset_file(boundary.key), "OBJECTID")
        if ugb_geoms:
            tree = STRtree(np.array(ugb_geoms, dtype=object))
            reps = shapely.point_on_surface(np.array([r["geom"] for r in lots], dtype=object))
            li, _ = tree.query(reps, predicate="within")
            inside[li] = True
    for row, flag in zip(lots, inside):
        row["inside_ugb"] = bool(flag)
    # The boundary beats city limits only when it was read: without it every
    # lot reads outside, and only the county's own land is gated, as before.
    from flats.ingest.unscreened import load as load_unscreened

    unscreened = load_unscreened()
    boundary_read = bool(inside.any())
    if not boundary_read:
        say("growth boundary: not read -- only unincorporated land is gated outside it")

    # 5b. A pocket whose label names no district: the other layer's map says,
    # and where it prints nothing on the lot, the ruling's by-hand reading of
    # another map does (``ZoneRuling.lots``).
    from_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_hand: dict[int, ZoneRuling] = {}
    for row in lots:
        layer = layers.get(row["jurisdiction"]) if row["jurisdiction"] else None
        code, zone = zone_for(layer, row["zone_raw"])
        ruling = pocket_of(layer, code) if zone is None else None
        if ruling is not None and ruling.zone == POCKET_ZONE_FROM_MAP and ruling.of:
            from_map[ruling.of].append(row)
            if ruling.lots:
                by_hand[id(row)] = ruling
    for other_id, members in sorted(from_map.items()):
        datasets = pipeline.for_layer(other_id, Provides.zoning)
        zpath = dataset_file(datasets[0].key) if datasets else None
        if zpath is None or not zpath.is_file() or not datasets[0].zone_field:
            say(f"{other_id}: no zoning map to read {len(members):,} pocket lots against")
            for row in members:
                row["pocket_raw"] = pocket_read_by_hand(by_hand.get(id(row)), row)
            continue
        zgeoms, zcodes = load_zoning(zpath, datasets[0].zone_field)
        read, share = assign_majority_zone([r["geom"] for r in members], zgeoms, zcodes)
        for row, zr, zf in zip(members, read, share):
            # The label says the lot is the other layer's; a code that covers
            # less than half of it is the neighbour's polygon reaching across
            # a misaligned line (Oregon City's R-8 on a "County" lot), not
            # the other layer's district.
            row["pocket_raw"] = _text(zr) if zf is not None and zf >= POCKET_MAP_SHARE else None
            if row["pocket_raw"] is None:
                row["pocket_raw"] = pocket_read_by_hand(by_hand.get(id(row)), row)
        say(f"{other_id}: {len(members):,} pocket lots read against its own map ({datasets[0].key})")

    # 6. The zone the rules hold, the gate, the new codes and the ruled ones.
    new_zones: dict[str, Counter[str]] = defaultdict(Counter)
    ruled_zones: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    gates: Counter[str] = Counter()
    pockets: dict[str, Counter[str]] = defaultdict(Counter)
    for row in lots:
        layer = layers.get(row["jurisdiction"]) if row["jurisdiction"] else None
        code, zone = zone_for(layer, row["zone_raw"])
        by_hand = layer.lot_zones.get(row["tlid"]) if layer is not None else None
        if by_hand is not None:
            zone = by_hand.zone
        ruling = ruling_for(layer, code) if zone is None else None
        row["zone"] = zone
        row["rules_layer"] = None
        row["split_zone"] = bool(row["zone_frac"] is not None and row["zone_frac"] < SPLIT_ZONE_THRESHOLD)
        row["gate"] = gate_for(
            layer,
            on=bool(row["jurisdiction"] and pipeline.enabled(row["jurisdiction"])),
            inside_ugb=row["inside_ugb"],
            zone_raw=row["zone_raw"],
            zone=zone,
            ruling=ruling,
            ugb_governs=unscreened.ugb_governs(row["juris_city"]) if boundary_read else None,
        )
        pocket = pocket_of(layer, code) if row["gate"] == "ZONE_POCKET" else None
        if pocket is not None:
            other, held = pocket_zone(pocket, code, layers, row.get("pocket_raw"))
            pockets[row["jurisdiction"]][f"{code} -> {pocket.of} {held or '(none held)'}"] += 1
            if other is not None and held is not None:
                row["zone"] = held
                row["rules_layer"] = pocket.of
                row["gate"] = gate_for(
                    other,
                    on=pipeline.enabled(pocket.of),
                    inside_ugb=row["inside_ugb"],
                    zone_raw=row["zone_raw"],
                    zone=held,
                    ugb_governs=unscreened.ugb_governs(row["juris_city"]) if boundary_read else None,
                )
                ruling = None
        if row["gate"] == "ZONE_NOT_ENCODED" and code is not None:
            new_zones[row["jurisdiction"]][code] += 1
        elif ruling is not None and row["gate"] in RULED_GATES.values():
            ruled_zones[row["jurisdiction"]][ruling][code] += 1
        gates[row["gate"] or "screenable"] += 1
        row.setdefault("stack_count", 1)

    # 7. Write.
    out.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(
        [{**{c: r.get(c) for c in LOT_COLUMNS if c != "wkb"}, "wkb": shapely.to_wkb(r["geom"])} for r in lots],
        columns=list(LOT_COLUMNS),
    )
    for f in ("area_sqft", "zone_frac"):
        frame[f] = frame[f].astype("float64")
    frame.to_parquet(out / "lots.parquet", index=False)
    with gzip.open(out / "excluded.csv.gz", "wt", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(EXCLUDED_COLUMNS))
        w.writeheader()
        w.writerows(sorted(ledger, key=lambda r: (r["county"], r["tlid"], r["step"])))
    by_county = Counter(r["county"] for r in lots)
    by_layer_counts = Counter(str(r["jurisdiction"]) for r in lots)
    summary = {
        "snapshot": snapshot.name,
        "taxlots": taxlots.key,
        "taxlots_sha256": ((manifest.get("datasets") or {}).get(taxlots.key) or {}).get("sha256"),
        "lots": len(lots),
        "by_county": dict(sorted(by_county.items())),
        "by_jurisdiction": dict(sorted(by_layer_counts.items())),
        "by_gate": dict(sorted(gates.items())),
        "condo": {"suspect": sum(1 for r in lots if r["condo_verdict"] == "suspect"), "excluded": dict(sorted(excluded.items()))},
        "split_zone": sum(1 for r in lots if r["split_zone"]),
        "zoning": zoning_used,
        "new_zones": {k: dict(sorted(v.items())) for k, v in sorted(new_zones.items())},
        "ruled_zones": {
            k: {o: dict(sorted(c.items())) for o, c in sorted(v.items())} for k, v in sorted(ruled_zones.items())
        },
        "pockets": {k: dict(sorted(v.items())) for k, v in sorted(pockets.items())},
        "funnel": funnel,
        "seconds": round(time.monotonic() - started, 1),
    }
    (out / "funnel.json").write_text(json.dumps(funnel, indent=2), encoding="utf-8")
    (out / "new_zones.json").write_text(json.dumps(summary["new_zones"], indent=2, sort_keys=True), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    (out / "summary.md").write_text("\n".join(describe(summary)) + "\n", encoding="utf-8")
    say(f"wrote {len(lots):,} lots to {out} in {summary['seconds']}s")
    return summary


def describe(summary: dict[str, Any]) -> list[str]:
    """The summary in plain English, one line per fact."""
    out = [f"# County map {summary['snapshot']}: {summary['lots']:,} lots", ""]
    out.append("Of the taxlot file's features:")
    for step in summary["funnel"]:
        if "count" in step and step["step"] == "features":
            out.append(f"- {step['count']:,} features")
        elif "dropped" in step and step["dropped"]:
            extra = ""
            if step.get("reasons"):
                extra = " (" + ", ".join(f"{k} {v:,}" for k, v in step["reasons"].items()) + ")"
            out.append(f"- {step['dropped']:,} out: {step['step'].replace('_', ' ')}{extra}")
    out.append("")
    out.append("By county: " + ", ".join(f"{k} {v:,}" for k, v in summary["by_county"].items()))
    out.append("")
    out.append("Can the screen answer?")
    for gate, n in summary["by_gate"].items():
        out.append(f"- {gate}: {n:,}")
    unmapped = next((s for s in summary["funnel"] if s["step"] == "jurisdiction_unmapped"), None)
    if unmapped and unmapped.get("juris_city"):
        out.append("")
        out.append("Cities with no encoded layer: " + ", ".join(f"{k} {v:,}" for k, v in unmapped["juris_city"].items()))
    if summary["new_zones"]:
        out.append("")
        out.append("Zone codes on the map nobody has ruled on -- new since the map was last read:")
        for layer_id, codes in summary["new_zones"].items():
            out.append(f"- {layer_id}: " + ", ".join(f"{c} ({n:,})" for c, n in codes.items()))
    else:
        out.append("")
        out.append("Every zone code on the map is one the rules hold or have ruled on.")
    if summary.get("ruled_zones"):
        out.append("")
        out.append("Zone codes ruled (not zones of this layer's code, or ones the model cannot hold):")
        for layer_id, by_outcome in summary["ruled_zones"].items():
            for outcome, codes in by_outcome.items():
                out.append(f"- {layer_id} {outcome}: " + ", ".join(f"{c} ({n:,})" for c, n in codes.items()))
    if summary.get("pockets"):
        out.append("")
        out.append("Pockets -- another layer's zoning on this map, screened under that layer:")
        for layer_id, codes in summary["pockets"].items():
            out.append(f"- {layer_id}: " + ", ".join(f"{c} ({n:,})" for c, n in codes.items()))
    out.append("")
    out.append(f"Split-zoned lots: {summary['split_zone']:,}; condo suspects kept: {summary['condo']['suspect']:,}.")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--snapshot", required=True, help="YYYY-MM-DD under data/flats/sources")
    ap.add_argument("--root", type=Path, default=SNAPSHOTS, help="where snapshots live")
    ap.add_argument("--out", type=Path, default=None, help="output directory (default: data/flats/normalized/<snapshot>)")
    ap.add_argument("--county", action="append", default=None, help="limit to a county (repeatable)")
    args = ap.parse_args(argv)
    snapshot = snapshot_dir(args.snapshot, args.root)
    if not snapshot.is_dir():
        raise SystemExit(f"no snapshot at {snapshot}")
    out = args.out or DEFAULT_OUT / args.snapshot
    summary = normalize(snapshot, out, counties=args.county or DEFAULT_COUNTIES, log=lambda m: print(m, flush=True))
    print()
    for line in describe(summary):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
