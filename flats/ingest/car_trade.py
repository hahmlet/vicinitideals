"""Lots the county or the state lists as a car trade or a fuel station (FOLLOWUPS 621).

Steph ruled that a car business and a former gas station do not go GREEN, for the
risk that the ground needs cleaning up (rulings.yaml
2026-12-27-car-business-stays-yellow, 2026-12-27-former-gas-station-yellow).
:mod:`flats.ingest.retail_land` finds them on OpenStreetMap, which marks few of them.
Two public lists name more, and a GREEN on either of them that nobody has looked at
is held YELLOW here:

* **the county's use code** on the region's public tax lot layer (``car_codes.parquet``):
  car dealer, service center, shop or garage, gas station, store with gas, car wash,
  lube center, truck service. Multnomah County only; the other two counties publish a
  broad class and no use.
* **the state's underground tank list** (``tanks.parquet``): DEQ's facility list and
  its map of tank sites, by address. A site whose record gives no street address is
  matched by the outline its point falls in; any other point is not used, because the
  state draws many of them on the wrong block. It names gas stations and garages, and also
  offices and fire stations that kept a tank, so a match is a reason to look and not an answer.

A row under ``looked:`` of ``flats/config/car_trade.yaml`` settles the lot either way. An
answer about the shop on a lot (``retail_land.yaml``) does not: a bicycle shop
stands on what was a full car lot in 2012. Look at old aerials as well as new ones.
No name of a facility, an owner or a contact is kept: the lists are matched on number,
street and place, and the state's own facility number leads back to the rest.

    python -m flats.ingest.car_trade --out data/flats/car_trade/<date>

then point ``layer`` of ``flats/config/car_trade.yaml`` at the new directory.

**Where it is read.** By :mod:`flats.ingest.assign`, after every other hold and of the lots
still GREEN, so no scan is needed. It never lifts a colour.
The downloads are untrusted data: parsed as CSV and JSON and matched, never run.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from flats.geom.historic_lists import Address, _overlap, parse_address
from flats.ingest.holds import held as hold_rows
from flats.ingest.retail_land import CLEANUP, FLAGS

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "flats" / "config" / "car_trade.yaml"

CODES, TANKS, META = "car_codes.parquet", "tanks.parquet", "car_trade.json"
CODE_COLUMNS = ("county", "tlid", "code", "use")
TANK_COLUMNS = ("facility", "address", "city", "zip", "tanks", "home", "x", "y")

COUNTY_URL = "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0"
LIST_URL = "https://www.oregon.gov/deq/FilterDocs/USTFacilitiesZip.csv"
SITES_URL = "https://arcgis.deq.state.or.us/arcgis/rest/services/WQ/DrinkingWaterProtectionPCS/MapServer/18"
SITE_COUNTIES = ("MULTNOMAH", "WASHINGTON", "CLACKAMAS")
USER_AGENT = "land-screen/1.0"

#: The county's use codes that are a car trade, and what each is called here.
CAR_CODES: Mapping[str, str] = {
    "AC": "a car wash", "AD": "a car dealership", "AG": "a gas station", "AL": "an oil-change shop",
    "AS": "a car service center", "GS": "a shop or garage", "SAG": "a store with a gas station", "ZE": "a truck service shop",
}
#: The zip codes of the three counties, by their first three digits.
ZIPS = ("970", "971", "972")
#: A tank listed for a home: heating oil, not a trade. Read off the facility's name at
#: the pull, which is then dropped.
HOME = re.compile(r"\b(RESIDENCE|RESIDENTIAL|HOMEOWNER|HOME ?OWNER|HEATING OIL TANK)\b")
SORRY = "may have been a car business or fuel station; look before buying"

#: Portland streets renamed since the state's list began, each under one spelling.
_RENAMED = (
    (re.compile(r"\b(MARTIN LUTHER KING|M ?L ?K(ING)?)\b( JR\b)?( (BLVD|AVE)\b)?"), "MLK"),
    (re.compile(r"(?<=\b[NS]E )UNION AVE\b"), "MLK"),
    (re.compile(r"\bCESAR( E)? CHAVEZ\b( (BLVD|AVE)\b)?"), "39 AVE"),
    (re.compile(r"(?:(?<=\bN )|(?<=\bNE ))PORTLAND BLVD\b"), "ROSA PARKS WAY"),
)
#: What follows an address and is no part of it: "- 82ND & COOPER", "& DIVISION", "(NEARBY)".
_TAIL = re.compile(r"^(\d+(?:-\d+)?\s+[^&(]*?[A-Z][^&(]*?)\s*(?: - |&|\().*$")
_UNIT_LETTER = re.compile(r"^(\d+)(?:[A-Z]\b| 1/2\b)")
_SIDE = re.compile(r"\b(WI|[NSEW]|NE|NW|SE|SW)/\s*")
_SPLIT = re.compile(r"\b([NS]) ([EW])\b(?= \S+ \S)")
_ORDINAL = re.compile(r"\b(\d+)(ST|ND|RD|TH)\b")
_LONG = {"NORTHEAST": "NE", "NORTHWEST": "NW", "SOUTHEAST": "SE", "SOUTHWEST": "SW", "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W", "AV": "AVE"}


def plain(text: object) -> str:
    """An address with one spelling for each street: the county's "1836 WI/ NE 82ND AVE"
    is land beside 1836 NE 82nd, and SE 39th is SE Cesar Chavez."""
    said = re.sub(r"[.,]", " ", str(text or "").upper().replace("M.L.", "ML"))
    said = _SIDE.sub("", said)
    said = _TAIL.sub(r"\1", _UNIT_LETTER.sub(r"\1", said.strip()))
    said = " ".join(_LONG.get(w, w) for w in said.split())
    for old, now in _RENAMED:
        said = old.sub(now, said)
    return _ORDINAL.sub(r"\1", _SPLIT.sub(r"\1\2", said))


def address_of(text: object) -> Address | None:
    """``text`` in parts, or None where it names no one address."""
    return parse_address(plain(text))


def same_place(a: Address, b: Address) -> bool:
    """Whether two addresses are one: a direction or a street type that one of them
    leaves out is no disagreement (the state writes "8707 SE 92ND")."""
    return (
        a.street == b.street
        and _overlap(a, b)
        and (a.direction == b.direction or not (a.direction and b.direction))
        and (a.suffix == b.suffix or not (a.suffix and b.suffix))
    )


@dataclass(frozen=True)
class Tank:
    facility: str
    address: Address | None
    city: str
    zip: str
    tanks: int
    home: bool
    where: Any  # a point in the lot table's CRS, or None


@dataclass(frozen=True)
class Lists:
    """The two committed lists."""

    codes: Mapping[tuple[str, str], str]  # (county, tlid) -> the county's use code
    tanks: tuple[Tank, ...]


@dataclass(frozen=True)
class Rules:
    layer: str
    #: ``(county, tlid)`` -> (whether it was or may have been a car trade, what was seen).
    looked: Mapping[tuple[str, str], tuple[bool, str]]


def load_rules(path: Path = CONFIG) -> Rules:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    looked: dict[tuple[str, str], tuple[bool, str]] = {}
    for row in doc.get("looked") or ():
        key = (str(row["county"]), str(row["tlid"]).rstrip())
        saw = str(row.get("saw") or "").strip()
        if key in looked or not isinstance(row.get("cars"), bool) or not saw:
            raise ValueError(f"{path.name}: {key} is listed twice, or does not say cars: true or false and what was seen")
        looked[key] = (row["cars"], saw)
    return Rules(str(doc["layer"]), looked)


# --- the pull -------------------------------------------------------------------


def codes_of(features: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The county's car trades, of the tax lot layer's attributes."""
    out = {}
    for f in features:
        a = f["attributes"]
        code, tlid = str(a.get("PROP_CODE") or "").strip(), str(a.get("TLID") or "").rstrip()
        if code in CAR_CODES and tlid:
            out[tlid, code] = {"county": "multnomah", "tlid": tlid, "code": code, "use": str(a.get("PRPCD_DESC") or "").strip()}
    return [out[k] for k in sorted(out)]


def listed_of(text: str) -> tuple[list[dict[str, Any]], str, int]:
    """The state's facility list: its rows in the three counties' zip codes, the date it
    says it was made, and how many of those rows give no street address (kept: the state's
    map may say where they are)."""
    lines = list(csv.reader(io.StringIO(text)))
    as_of = next((m[1] for r in lines[:5] if (m := re.search(r"as of (.+\d{4})", " ".join(r)))), "")
    head = next(i for i, r in enumerate(lines) if r and r[0].strip() == "ID")
    at = {name.strip(): i for i, name in enumerate(lines[head])}
    out, lost = [], 0
    for r in lines[head + 1:]:
        if len(r) < len(at) or not r[at["ZIP"]].strip().startswith(ZIPS):
            continue
        lost += address_of(r[at["ADDRESS"]]) is None
        count = r[at["# ALL Tank"]].strip()
        out.append({
            "facility": r[at["ID"]].strip(), "address": plain(r[at["ADDRESS"]]), "city": r[at["CITY"]].strip().upper(),
            "zip": r[at["ZIP"]].strip()[:5], "tanks": int(count) if count.isdigit() else 0,
            "home": bool(HOME.search(r[at["FACILITY NAME"]].upper())), "x": None, "y": None,
        })
    return out, as_of, lost


def sites_of(features: Iterable[Mapping[str, Any]], to_feet: Any) -> dict[str, tuple[str, float, float]]:
    """The address of a tank site and where the state puts it, by its facility number. The
    layer answers with no shape, so the point is its own latitude and longitude."""
    import shapely

    out = {}
    for f in features:
        a = f["attributes"]
        if a.get("Site_ID") and a.get("Latitude") and a.get("Longitude"):
            at = to_feet(shapely.Point(float(a["Longitude"]), float(a["Latitude"])))
            out[str(a["Site_ID"])] = (plain(a.get("Address")), round(at.x, 1), round(at.y, 1))
    return out


def _pages(client: Any, url: str, where: str, fields: str, **more: Any) -> list[dict[str, Any]]:
    """Every row a map layer answers with, page by page."""
    out: list[dict[str, Any]] = []
    while True:
        asked = {"where": where, "outFields": fields, "returnGeometry": "false", "resultOffset": len(out), "orderByFields": "OBJECTID", "f": "json", **more}
        resp = client.get(f"{url}/query", params=asked)
        resp.raise_for_status()
        body = resp.json()
        if "features" not in body:
            raise SystemExit(f"{url}: {str(body)[:200]}")
        out += body["features"]
        if not body["features"] or not body.get("exceededTransferLimit"):
            return out


def pull(out: Path) -> dict[str, Any]:
    """Both lists and where they came from. An empty one is a failed pull."""
    import httpx
    import pandas as pd

    from flats.ingest import overpass
    from flats.ingest.cemetery import SRID

    with httpx.Client(timeout=120, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        wanted = ",".join(f"'{c}'" for c in CAR_CODES)
        codes = codes_of(_pages(client, COUNTY_URL, f"PROP_CODE IN ({wanted})", "TLID,PROP_CODE,PRPCD_DESC"))
        resp = client.get(LIST_URL)
        resp.raise_for_status()
        listed, as_of, lost = listed_of(resp.content.decode("latin-1"))
        counties = ",".join(f"'{c}'" for c in SITE_COUNTIES)
        sites = sites_of(_pages(client, SITES_URL, f"UPPER(County) IN ({counties})", "Site_ID,Address,Latitude,Longitude"), overpass.reprojector(SRID))
    if not codes or not listed or not sites:
        raise SystemExit(f"car trades {len(codes)}, tanks {len(listed)}, tank sites {len(sites)}: a pull failed, nothing written")
    known = {r["facility"] for r in listed}
    for r in listed:
        _, r["x"], r["y"] = sites.get(r["facility"], ("", None, None))
    listed += [
        {"facility": k, "address": said, "city": "", "zip": "", "tanks": 0, "home": False, "x": x, "y": y}
        for k, (said, x, y) in sorted(sites.items()) if k not in known
    ]
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(codes, columns=list(CODE_COLUMNS)).to_parquet(out / CODES, index=False, compression="zstd")
    pd.DataFrame(listed, columns=list(TANK_COLUMNS)).sort_values("facility").to_parquet(out / TANKS, index=False, compression="zstd")
    meta = {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "srid": SRID,
        "car_codes": {"label": "Tax lots Multnomah County codes as a car trade", "url": COUNTY_URL, "kept": len(codes), "codes": dict(CAR_CODES)},
        "tanks": {
            "label": "Oregon DEQ Underground Storage Tank Facility List", "url": LIST_URL, "as_of": as_of, "kept": len(known),
            "no_street_address": lost, "left_out": "facility names, phone numbers and permittees",
        },
        "tank_sites": {"label": "Oregon DEQ, Underground Storage Tanks (located sites)", "url": SITES_URL, "kept": len(sites)},
    }
    (out / META).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


# --- the answer -----------------------------------------------------------------


def load(path: Path | None = None, rules: Rules | None = None) -> Lists:
    """The committed lists. A missing one stops the run: without it a garage reads as
    any other lot."""
    import pandas as pd
    import shapely

    path = path or ROOT / (rules or load_rules()).layer

    for name in (CODES, TANKS):
        if not (path / name).is_file():
            raise SystemExit(f"{path / name} is missing: no lot was checked for a car trade or a fuel station")
    codes = pd.read_parquet(path / CODES)
    tanks = pd.read_parquet(path / TANKS)
    return Lists(
        {(str(c), str(t).rstrip()): str(code) for c, t, code in zip(codes["county"], codes["tlid"], codes["code"], strict=True)},
        tuple(
            Tank(str(r.facility), parse_address(r.address), str(r.city), str(r.zip), int(r.tanks), bool(r.home),
                 None if r.x != r.x or r.x is None else shapely.Point(r.x, r.y))
            for r in tanks.itertuples(index=False)
        ),
    )


def _here(lot: Mapping[str, Any], at: Address, tank: Tank) -> bool:
    """The same address in the same place: Main Street is in every town. A record or a
    lot that gives no zip code matches on the address."""
    if tank.address is None or not same_place(at, tank.address):
        return False
    zip_, city = str(lot.get("site_zip") or "").strip()[:5], str(lot.get("site_city") or "").strip().upper()
    return not zip_ or not tank.zip or zip_ == tank.zip or (bool(city) and city == tank.city)


def read(lots: Iterable[Mapping[str, Any]], lists: Lists) -> dict[tuple[str, str], str]:
    """Every lot (``county``, ``tlid``, ``wkb``, ``site_address``, ``site_city``,
    ``site_zip``, ``STATECLASS``) on either list, and what the list says of it."""
    import shapely

    by_street: dict[str, list[Tank]] = {}
    for t in lists.tanks:
        if t.address is not None:
            by_street.setdefault(t.address.street, []).append(t)
    located = [t for t in lists.tanks if t.where is not None and t.address is None]
    rows = [r for r in lots if r.get("wkb") is not None]
    inside: dict[int, list[Tank]] = {}
    if rows and located:
        shapes = shapely.from_wkb([bytes(r["wkb"]) for r in rows])
        for lot, at in zip(*shapely.STRtree([t.where for t in located]).query(shapes, predicate="intersects"), strict=True):
            inside.setdefault(int(lot), []).append(located[int(at)])
    out: dict[tuple[str, str], str] = {}
    for i, row in enumerate(rows):
        key = (str(row.get("county")), str(row["tlid"]).rstrip())
        said = []
        if code := lists.codes.get(key):
            said.append(f"the county lists it as {CAR_CODES[code]}")
        at = address_of(row.get("site_address"))
        tanks = {t.facility: t for t in inside.get(i, ())}
        if at is not None:
            tanks |= {t.facility: t for t in by_street.get(at.street, ()) if _here(row, at, t)}
        if str(row.get("STATECLASS") or "").strip().startswith("1"):
            tanks = {k: t for k, t in tanks.items() if not t.home}
        if tanks:
            said.append("the state's list of underground tanks names it" + f" (facility {', '.join(sorted(tanks))})")
        if said:
            out[key] = f"{SORRY}: {' and '.join(said)}, and nobody has looked at it"
    return out


def held(
    frame: Any, lots: Iterable[Mapping[str, Any]], lists: Lists, rules: Rules
) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every GREEN lot a person saw a car trade on, or that is on
    a list and nobody has looked at, held YELLOW; and those lots."""
    green = {str(t).rstrip() for t in frame.loc[frame["colour"] == "green", "TLID"]} if len(frame) else set()
    asked = [r for r in lots if str(r["tlid"]).rstrip() in green]
    said = read(asked, lists)
    for key in {(str(r.get("county")), str(r["tlid"]).rstrip()) for r in asked} & rules.looked.keys():
        cars, saw = rules.looked[key]
        said.pop(key, None)
        if cars:
            said[key] = f"a car business or fuel station stands here, or may have: {saw}"
    return hold_rows(frame, {tlid: words for (_, tlid), words in said.items()}, FLAGS[CLEANUP], CLEANUP)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--out", type=Path, required=True, help="data/flats/car_trade/<date>")
    print(json.dumps(pull(ap.parse_args(argv).out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
