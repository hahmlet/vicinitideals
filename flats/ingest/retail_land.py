"""Shops, car businesses and the ground they stand on (FOLLOWUPS 543).

Steph ruled malls and shopping centres RED (rulings.yaml
2026-10-06-institutional-land-red). The institutional pull asks OpenStreetMap for
``shop=mall`` alone, and most of the county's centres, strips and stores are drawn
there only as ``landuse=retail``: a GREEN stood on the car park of Garden Home
Marketplace. A centre OpenStreetMap names is RED by name
(``flats/config/roll_red.yaml``, ``shopping_centre``). Every other lot at least
half on such ground is held YELLOW here, whatever it measured, because a car
park a working shop needs is not an empty lot and the map does not say which is
which. ``flats/config/retail_land.yaml`` says what each lot a person looked at
is; a lot nobody has looked at is held as unread.

**A small strip or a single shop** is judged on value (Steph, 2026-12-27: "if the
value of the acquisition is in the land and not the business then yes"). It keeps
what it measured, with a note that a working shop has to be bought out, where the
county values the land at least as high as the building and the building is not a
large one; it is held where it does not, or where the values are not known
(:func:`value_answer`). **A car business** is held: "no due to environmental
remediation risk". A dry cleaner carries the same risk and is held with them (our
reading of her reason, not her words), and so is a food shop on what was a gas station.

**A car park in use, and a building that is not a shop** (the coordinator's reading,
2026-12-27). A working shop's car park is held. One that serves an office, a church or
homes next door keeps what it measured with a note, and so does a lot an office or a
church stands on: Steph counts a parking lot as vacant land, and existing buildings
stay green.

Most shops stand on ground the map does not draw as shop ground, so the shops and
car businesses OpenStreetMap marks are held too (``shop_marks.parquet``), and a lot
still GREEN with such a mark on it answers the same two questions. A house with a
mark on it is a business run from home, not a shop.

    python -m flats.ingest.retail_land --out data/flats/retail_land/<date>

then point ``layer`` and ``marks`` of ``flats/config/retail_land.yaml`` at the new directory.
The download is untrusted data: parsed as JSON and matched, never run.

**Where it is read.** By :mod:`flats.ingest.assign`, against the lot table, on
every run, so no scan is needed and a lot that turns GREEN next month is asked too.
It never lifts a colour.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from flats.ingest.holds import held as hold_rows
from flats.ingest.window_check import noted

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "flats" / "config" / "retail_land.yaml"
LAYER = "retail_land.parquet"
META = "retail_land.json"
COLUMNS = ("source", "name", "wkb")
MARKS = "shop_marks.parquet"
MARK_COLUMNS = ("source", "name", "tags", "wkb")

#: The reason a held lot carries, and its flag (``flats/config/flags.yaml``).
RETAIL_LAND = "RETAIL_LAND"
FLAG = "RETAIL-LAND"
CLEANUP = "GROUND_CLEANUP"
SHOP_VALUE = "SHOP_VALUE_IN_BUSINESS"
SHOP_BUYOUT = "SHOP_BUYOUT"
SHOP_HOMES = "SHOP_BELOW_HOMES"
CAR_PARK = "CAR_PARK_IN_USE"
BUILDING = "BUILDING_IN_USE"
#: reason -> flag.
FLAGS = {
    RETAIL_LAND: FLAG, CLEANUP: "GROUND-CLEANUP", SHOP_VALUE: "SHOP-VALUE", SHOP_BUYOUT: "SHOP-BUYOUT", SHOP_HOMES: "SHOP-BELOW-HOMES",
    CAR_PARK: "CAR-PARK-IN-USE", BUILDING: "BUILDING-IN-USE",
}
#: The notes: they never move a colour.
NOTES = (SHOP_BUYOUT, SHOP_HOMES, CAR_PARK, BUILDING)
#: What a kind does to a lot: held; keeps what it measured; held for ground that
#: may need cleaning up; judged on its land value; keeps what it measured, and says
#: that the building next door parks on it, or what works in the building on it.
HOLD, CLEAR, DIRTY, VALUE = "hold", "clear", "cleanup", "land_value"
PARK_NOTE, BUILDING_NOTE = "car_park_note", "building_note"
ANSWERS = (HOLD, CLEAR, DIRTY, VALUE, PARK_NOTE, BUILDING_NOTE)
#: What a lot nobody has looked at is.
UNREAD = "unread"

SELECTORS = 'nwr["landuse"="retail"]({bbox});'
FIELDS = ("name", "landuse")
#: Places the map marks as an amenity rather than a shop, and which are one here.
AMENITIES = (
    "restaurant", "fast_food", "cafe", "bar", "pub", "biergarten", "ice_cream", "food_court", "nightclub", "cinema",
    "bank", "pharmacy", "marketplace", "fuel", "car_wash", "car_rental", "vehicle_inspection",
)
MARK_SELECTORS = f'''nwr["shop"]({{bbox}});
nwr["amenity"~"^({"|".join(AMENITIES)})$"]({{bbox}});'''
MARK_FIELDS = ("name", "shop", "amenity")
#: A shop that is closed or is not one.
NO_SHOP = {"vacant", "no", "disused", "closed"}
#: A shop drawn as an outline counts for a lot holding half of it, or a quarter
#: covered by it: an outline that only grazes the line is the next lot's shop.
MARK_IN_LOT, LOT_IN_MARK = 0.5, 0.25
LICENCE = "Open Database License 1.0, (c) OpenStreetMap contributors"


@dataclass(frozen=True)
class Kind:
    """What stands on the ground, and what that does to the lot."""

    answer: str
    words: str


@dataclass(frozen=True)
class Value:
    """When the value is in the land and not the business."""

    min_land_share: float  # of land and building together
    max_building_sqft: float


@dataclass(frozen=True)
class Rules:
    min_share: float
    layer: str
    kinds: Mapping[str, Kind]
    #: ``(county, tlid)`` -> (kind, what the reader saw there).
    looked: Mapping[tuple[str, str], tuple[str, str]]
    value: Value
    marks: str
    cleanup_tags: frozenset[str]
    #: The county class of a building that is mainly homes: its first digit.
    homes_class: str
    #: A shop's car park -> the other lots of the same shop, bought with it.
    joined: Mapping[tuple[str, str], tuple[str, ...]]


@dataclass(frozen=True)
class Reading:
    kind: str
    share: float
    said: str
    #: The reason it carries (:data:`FLAGS`), or None where it is cleared.
    reason: str | None
    #: Read off the map's marks alone: asked of a GREEN row only.
    marked: bool = False


@dataclass(frozen=True)
class Mark:
    """One shop or business on the map."""

    where: Any
    name: str | None
    dirty: bool  # a car business or a dry cleaner: the ground may need cleaning up


def load_rules(path: Path = CONFIG) -> Rules:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    share = float(doc["min_share"])
    if not 0 < share <= 1:
        raise ValueError(f"{path.name}: min_share {share} is not a share")
    value = Value(float(doc["land_value"]["min_land_share"]), float(doc["land_value"]["max_building_sqft"]))
    if not 0.5 <= value.min_land_share <= 1 or value.max_building_sqft <= 0:
        raise ValueError(f"{path.name}: {value} does not ask that the land be worth at least the building")
    kinds = {k: Kind(v["answer"], str(v["words"]).strip()) for k, v in doc["kinds"].items()}
    if bad := sorted(k for k, v in kinds.items() if v.answer not in ANSWERS or not v.words):
        raise ValueError(f"{path.name}: {bad} need an answer ({', '.join(ANSWERS)}) and words")
    if kinds[UNREAD].answer != HOLD:
        raise ValueError(f"{path.name}: a lot nobody has looked at is held")
    homes = str(doc["homes_class"])
    if len(homes) != 1 or not homes.isdigit():
        raise ValueError(f"{path.name}: homes_class {homes!r} is not the first digit of a county class")
    looked: dict[tuple[str, str], tuple[str, str]] = {}
    joined: dict[tuple[str, str], tuple[str, ...]] = {}
    for row in doc.get("looked") or ():
        key = (str(row["county"]), str(row["tlid"]).rstrip())
        if key in looked or row["kind"] not in kinds or row["kind"] == UNREAD:
            raise ValueError(f"{path.name}: {key} is listed twice or as no known kind")
        looked[key] = (row["kind"], str(row.get("saw") or "").strip())
        if kinds[row["kind"]].answer in (CLEAR, PARK_NOTE, BUILDING_NOTE) and not looked[key][1]:
            raise ValueError(f"{path.name}: {key} is cleared without saying what was seen")
        if "with" in row:
            joined[key] = tuple(str(t).rstrip() for t in row["with"])
            if not joined[key] or key[1] in joined[key] or kinds[row["kind"]].answer != VALUE:
                raise ValueError(f"{path.name}: {key} names no other lot of its shop, or is not judged on value")
    return Rules(share, str(doc["layer"]), kinds, looked, value, str(doc["marks"]), frozenset(doc["cleanup_tags"]), homes, joined)


# --- the pull -------------------------------------------------------------------


def rows_of(features: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The layer's rows, of GeoJSON features in the lot table's CRS."""
    import shapely
    from shapely.geometry import shape

    out = []
    for f in features:
        props = f.get("properties") or {}
        if not f.get("geometry") or props.get("landuse") != "retail":
            continue
        geom = shapely.make_valid(shapely.set_precision(shapely.make_valid(shape(f["geometry"])), 0.01))
        if geom.area > 0:  # not a lone point, nor an open line round nothing
            out.append({"source": f"osm:{props.get('osm')}", "name": props.get("name"), "wkb": shapely.to_wkb(geom)})
    return out


def marks_of(features: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The marks' rows, their tags as the map has them (``shop=bakery``)."""
    import shapely
    from shapely.geometry import shape

    out = []
    for f in features:
        props = f.get("properties") or {}
        tags = [
            f"{k}={v.strip()}"
            for k in ("shop", "amenity")
            for v in str(props.get(k) or "").split(";")
            if v.strip() and (v.strip() not in NO_SHOP if k == "shop" else v.strip() in AMENITIES)
        ]
        if not f.get("geometry") or not tags:
            continue
        geom = shapely.make_valid(shapely.set_precision(shape(f["geometry"]), 0.01))
        if not geom.is_empty:
            row = {"source": f"osm:{props.get('osm')}", "name": props.get("name"), "tags": ";".join(tags)}
            out.append({**row, "wkb": shapely.to_wkb(geom)})
    return out


def fetch(selectors: str = SELECTORS, fields: Sequence[str] = FIELDS) -> list[dict[str, Any]]:
    """The features the map answers with, in the lot table's CRS."""
    import httpx

    from flats.ingest import overpass
    from flats.ingest.cemetery import BBOX_4326, BUSY, BUSY_WAITS_S, OSM_URL, SRID, USER_AGENT

    with httpx.Client(timeout=300, headers={"User-Agent": USER_AGENT}) as client:
        for wait in (*BUSY_WAITS_S, None):
            resp = client.post(OSM_URL, data={"data": overpass.compose(selectors, BBOX_4326)})
            if resp.status_code not in BUSY or wait is None:
                break
            time.sleep(wait)
    resp.raise_for_status()
    answer = resp.json()
    overpass.check(answer)
    return list(overpass.features(answer["elements"], fields, overpass.reprojector(SRID)))


def write(
    rows: Sequence[Mapping[str, Any]], out: Path, *, fetched_at: str, layer: str = LAYER, columns: Sequence[str] = COLUMNS,
    label: str = "OpenStreetMap landuse=retail",
) -> dict[str, Any]:
    """The layer and its provenance. An empty pull is a failed one."""
    import pandas as pd

    from flats.ingest.cemetery import BBOX_4326, OSM_URL, SRID

    if not rows:
        raise SystemExit(f"nothing read for {layer}: the pull failed, nothing written")
    frame = pd.DataFrame(list(rows), columns=list(columns)).drop_duplicates("source").sort_values("source")
    out.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out / layer, index=False, compression="zstd")
    meta = {
        "label": label,
        "url": OSM_URL,
        "licence": LICENCE,
        "fetched_at": fetched_at,
        "srid": SRID,
        "bbox_4326": list(BBOX_4326),
        "kept": len(frame),
    }
    (out / Path(layer).with_suffix(".json")).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


# --- the answer -----------------------------------------------------------------


def load(path: Path | None = None, rules: Rules | None = None) -> list[tuple[Any, str, str | None]]:
    """The committed layer as ``(ground, source, name)``. A missing one stops the
    run: without it a shop's car park reads as an empty lot."""
    import pandas as pd
    import shapely

    path = path or ROOT / (rules or load_rules()).layer
    if not (path / LAYER).is_file():
        raise SystemExit(f"{path / LAYER} is missing: no lot was checked for a shop's ground")
    frame = pd.read_parquet(path / LAYER)
    frame = frame.astype(object).where(frame.notna(), None)
    return [(shapely.from_wkb(bytes(r["wkb"])), str(r["source"]), r["name"]) for r in frame.to_dict("records")]


def load_marks(rules: Rules, path: Path | None = None) -> list[Mark]:
    """The committed marks. A missing file stops the run, as a missing layer does."""
    import pandas as pd
    import shapely

    file = (path or ROOT / rules.marks) / MARKS
    if not file.is_file():
        raise SystemExit(f"{file} is missing: no lot was checked for a shop or a car business on it")
    frame = pd.read_parquet(file)
    frame = frame.astype(object).where(frame.notna(), None)
    return [
        Mark(shapely.from_wkb(bytes(r["wkb"])), r["name"], bool(rules.cleanup_tags & set(str(r["tags"]).split(";"))))
        for r in frame.to_dict("records")
    ]


def _number(value: Any) -> float | None:
    """A roll number, or None where the roll holds none (a blank, NaN)."""
    try:
        got = float(value)
    except (TypeError, ValueError):
        return None
    return got if got == got else None


def value_answer(lots: Sequence[Mapping[str, Any] | None], rules: Rules) -> tuple[bool, str]:
    """Whether the county puts the value of ``lots`` (one shop: the lot asked about
    first, then any it is bought with) in the land, and how the figures read.
    A value or a size the county does not hold is a no."""
    from flats.geom.roll import FOOTPRINT_FIELD

    land = built = size = 0.0
    for lot in lots:
        if lot is None:
            return False, "another lot of the shop is not on the county's roll"
        worth, building = _number(lot.get("LANDVAL")), _number(lot.get("BLDGVAL"))
        sizes = [n for n in (_number(lot.get("BLDGSQFT")), _number(lot.get(FOOTPRINT_FIELD))) if n is not None]
        if not worth or building is None:
            return False, "the county's roll holds no land or building value for it"
        stands = max(sizes, default=0.0)
        if (stands and not building) or (building and not sizes):
            return False, "the county's roll does not value or measure the building on it"
        land, built, size = land + worth, built + building, size + stands
    figures = f"the county values the land at ${land:,.0f} and the building at ${built:,.0f}"
    if not size and len(lots) == 1:
        return False, f"{figures}; no building stands on it, and the shop its car park or carts belong to is not known"
    if land < rules.value.min_land_share * (land + built):
        return False, figures
    if size > rules.value.max_building_sqft:
        return False, f"{figures}, but the building is {size:,.0f} sq ft, a large business"
    return True, figures


def mostly_homes(lot: Mapping[str, Any], rules: Rules) -> bool:
    """An apartment building with a shop in it: the county classes the lot as
    multi-family and values a building on it. Not the small shop Steph was asked about,
    and existing buildings stay green (2026-10-14)."""
    return str(lot.get("STATECLASS") or "").strip().startswith(rules.homes_class) and (_number(lot.get("BLDGVAL")) or 0) > 0


def _marks_on(shapes: Any, marks: Sequence[Mark]) -> dict[int, list[Mark]]:
    """Which lot (by position) each mark stands on."""
    import shapely

    out: dict[int, list[Mark]] = {}
    if not len(shapes) or not marks:
        return out
    for lot, at in zip(*shapely.STRtree([m.where for m in marks]).query(shapes, predicate="intersects"), strict=True):
        mark = marks[int(at)]
        if mark.where.area > 0:
            on = shapes[int(lot)].intersection(mark.where).area
            if on < MARK_IN_LOT * mark.where.area and on < LOT_IN_MARK * shapes[int(lot)].area:
                continue
        out.setdefault(int(lot), []).append(mark)
    return out


def read(
    lots: Iterable[Mapping[str, Any]],
    layer: Sequence[tuple[Any, str, str | None]],
    rules: Rules,
    marks: Sequence[Mark] = (),
) -> dict[tuple[str, str], Reading]:
    """Every lot of the table (``county``, ``tlid``, ``wkb``, the roll's values) at
    least ``min_share`` on retail ground, every lot looked at by name, and every lot
    with a shop or car business marked on it."""
    import shapely

    tree = shapely.STRtree([g for g, _, _ in layer])
    rows = [r for r in lots if r.get("wkb") is not None]
    shapes = shapely.make_valid(shapely.from_wkb([bytes(r["wkb"]) for r in rows]))
    near: dict[int, list[int]] = {}
    if rows and layer:
        for lot, ground in zip(*tree.query(shapes, predicate="intersects"), strict=True):
            near.setdefault(int(lot), []).append(int(ground))
    marked = _marks_on(shapes, marks)
    wanted = {(county, t) for (county, _), others in rules.joined.items() for t in others}
    beside = {k: r for r in rows if (k := (str(r.get("county")), str(r["tlid"]).rstrip())) in wanted}
    out: dict[tuple[str, str], Reading] = {}
    for i, row in enumerate(rows):
        key = (str(row.get("county")), str(row["tlid"]).rstrip())
        kind, saw = rules.looked.get(key, (UNREAD, ""))
        at, here = near.get(i, []), marked.get(i, [])
        # Two outlines over the same ground count once.
        share = shapes[i].intersection(shapely.union_all([layer[j][0] for j in at])).area / shapes[i].area if at else 0.0
        if kind == UNREAD and share < rules.min_share:
            if here and (got := _of_marks(row, share, here, rules)):
                out[key] = got
            continue
        name = next((layer[j][2] for j in at if layer[j][2]), None)
        said = f"{rules.kinds[kind].words}{f': {saw}' if saw else ''}"
        if share:
            said += f" (OpenStreetMap draws {share:.0%} of the lot as shop ground{f', {name}' if name else ''})"
        answer = rules.kinds[kind].answer
        reason = {HOLD: RETAIL_LAND, CLEAR: None, DIRTY: CLEANUP, PARK_NOTE: CAR_PARK, BUILDING_NOTE: BUILDING}.get(answer)
        dirty = sorted({m.name or "one with no name" for m in here if m.dirty})
        if answer in (PARK_NOTE, BUILDING_NOTE) and dirty:
            reason, said = CLEANUP, f"{said}; the map marks a car business or dry cleaner on it: {', '.join(dirty)}"
        if answer == VALUE:
            if dirty:
                reason, said = CLEANUP, f"{said}; the map marks a car business or dry cleaner on it: {', '.join(dirty)}"
            elif mostly_homes(row, rules):
                reason, said = SHOP_HOMES, f"{said}; the county classes the lot as apartments"
            else:
                yes, figures = value_answer([row, *(beside.get((key[0], t)) for t in rules.joined.get(key, ()))], rules)
                whole = ", its other lots counted with it" if key in rules.joined else ""
                reason, said = SHOP_BUYOUT if yes else SHOP_VALUE, f"{said}; {figures}{whole}"
        out[key] = Reading(kind, share, said, reason)
    return out


def _of_marks(row: Mapping[str, Any], share: float, here: Sequence[Mark], rules: Rules) -> Reading | None:
    """What the map's marks alone say of a lot nobody has looked at."""
    dirty = [m for m in here if m.dirty]
    names = ", ".join(sorted({m.name for m in dirty or here if m.name})[:4]) or "one with no name"
    if dirty:
        return Reading("car_business", share, f"the map marks a car business or dry cleaner on this lot: {names}", CLEANUP, True)
    if str(row.get("STATECLASS") or "").startswith("1"):
        return None  # a house: a business run from home
    said = f"the map marks a shop or other business open to customers on this lot: {names}"
    if mostly_homes(row, rules):
        return Reading("one_shop", share, f"{said}; the county classes the lot as apartments", SHOP_HOMES, True)
    yes, figures = value_answer([row], rules)
    said = f"{said}; {figures}"
    return Reading("one_shop", share, said, SHOP_BUYOUT if yes else SHOP_VALUE, True)


def held(frame: Any, readings: Mapping[tuple[str, str], Reading], rules: Rules) -> tuple[Any, dict[str, list[str]]]:
    """The assign ``frame`` with every such lot that is not RED held YELLOW, bar the
    ones cleared, and a note on each lot whose reading is one (``NOTES``); and the lots under each reason.
    A lot read off a mark alone is asked only while it is GREEN: a YELLOW one meets
    the question on the day its other reasons go."""
    green = {str(t).rstrip() for t in frame.loc[frame["colour"] == "green", "TLID"]} if len(frame) else set()
    asked = {k[1]: r for k, r in readings.items() if r.reason and (not r.marked or k[1] in green)}
    out: dict[str, list[str]] = {}
    for reason in (RETAIL_LAND, CLEANUP, SHOP_VALUE):
        holds = {t: r.said for t, r in asked.items() if r.reason == reason}
        frame, out[reason] = hold_rows(frame, holds, FLAGS[reason], reason)
    notes = {
        i: (asked[t].reason, asked[t].said)
        for i, t in frame["TLID"].map(lambda t: str(t).rstrip()).items()
        if frame.at[i, "colour"] != "red" and t in asked and asked[t].reason in NOTES
    } if len(frame) else {}
    for reason in NOTES:
        own = {i: n for i, n in notes.items() if n[0] == reason}
        out[reason] = sorted({str(frame.at[i, "TLID"]).rstrip() for i in own})
        frame = noted(frame, own, FLAGS[reason])
    return frame, out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--out", type=Path, required=True, help="data/flats/retail_land/<date>")
    args = ap.parse_args(argv)
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(json.dumps(write(rows_of(fetch()), args.out, fetched_at=fetched_at)))
    marks = marks_of(fetch(MARK_SELECTORS, MARK_FIELDS))
    print(json.dumps(write(marks, args.out, fetched_at=fetched_at, layer=MARKS, columns=MARK_COLUMNS,
                           label="OpenStreetMap shops, and amenities open to customers")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
