"""Portland's own case records about cars, on a list of lots, for a reader (FOLLOWUPS 621, 638).

A house lot where cars were repaired, sold, taken apart or stored may have oil in its soil, and
nothing on a photo or in the county's roll says so. The city's permit and case layer does: complaints
back to 2000, each with a line of text. This reads every complaint the layer holds (about 170,000, five
minutes), finds each lot's by its number and by its address (the city often files a case under an older
number), and lists the lines that speak of cars. Building permits are not asked: the county's own use
code names a car shop (``flats/config/car_trade.yaml``).

``strong`` marks a line that names work, sales, parts, scrap, towing or three vehicles and more; a lot
with three disabled-vehicle cases is strong too. ``work`` counts the strong lines that say work, trade or
parts: read those lots first. The rest is one car on a lawn. It lists lots to READ
and decides nothing: a reader puts a lot in ``flats/config/retail_land.yaml`` (held) or
``flats/config/car_cases.csv`` (a note). A lot either file names already is marked ``known``.

    python scripts/flats_city_cases.py <lots.csv: tlid, address> --out <hits.csv> [--keep <complaints.jsonl>]

Run over EVERY new GREEN of a release, Portland only: no other city or county here publishes its
complaints. ``--keep`` keeps them for a second run the same day. A line may name a person: neither file
goes into the repository.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CASES = "https://www.portlandmaps.com/arcgis/rest/services/Public/BDS_Permit/MapServer/22/query"
FIELDS = "OBJECTID,STATEIDKEY,APPLICATION,YEAR,STATUS,HOUSE,DIRECTION,PROPSTREET,PERMIT,TYPE,WORK_DESCRIPTION,DESCRIPTION"
WAYS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW"}
BESIDE = {"WI/", "E/", "W/", "N/", "S/"}
#: The kinds of record that hold a complaint or a use: noise, zoning, junk, housing, disabled vehicles, land use.
COMPLAINTS = ("CC", "NC", "DV", "NU", "HS", "ZP", "LU", "PR", "EA")
PAGE = 2000
CAR = re.compile(
    r"AUTO\b|AUTOS|AUTOMO|\bCARS?\b|VEH|TRUCK|MOTOR|ENGINE|\bOILS?\b|SCRAP|\bTOW|SALVAG|WRECK|MECHANIC|BOAT|\bTIRE|TRANSM|TRAILER|"
    r"GAS STA|SERVICE STA|UNDERGROUND|BODY SHOP|PAINT BOOTH|\bRVS?\b|METAL|DISMANT|\bPARTS\b", re.I)
_THING = r"\b(AUTO(MOBILE|MOTIVE)?|CAR|TRUCK|VEH\w*|MOTOR\w*|ENGINE|TRANS\w*|BOAT|CAMPER|RV|TRAILER)S?"
STRONG = re.compile(
    _THING + r"[ /,-]*(AND \w+ |& \w+ )?(REP|PART|SALE|BUS|DISM|WORK|SHOP|BODY|PAINT|LOT\b|STOR|RESALE)|"
    r"(REPAIR|FIX|SALE|SELL|RESALE|PAINT|DISMANT|DETAIL|STOR|WORK)\w*( ON| OF)?( \w+){0,2} " + _THING + r"\b|"
    + _THING + r" FOR SALE|\b(MECHANIC|DISMANT|DISSAS|DISASS|TORN DOWN|TEARING DOWN|TAK\w+ APART|IN PIECES|TOW |TOW-|TOWING|SCRAP(?! ?(WOOD|LUMBER))|SALVAGE|WRECK|JUNK ?YARD|DEALER|"
    r"BODY SHOP|PAINT BOOTH|SPRAY PAINT|CHOP SHOP|GAS STATION|SERVICE STATION|UNDERGROUND|RAC(E|ING) CAR|METAL GRIND\w*)|"
    r"\b(MULT\w*|SEVERAL|NUMEROUS|MANY|LOTS OF|[3-9]|[1-9]\d|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN|DOZEN\w*)\+?( OR MORE| PLUS)?( \w+| \w+-\w+){0,3} "
    + _THING + r"\b|(?<!ENGINE )\bPARTS\b(?! OF)|MOTOR OIL|OIL (SPILL|LEAK|DUMP)", re.I)
#: Of the strong lines, those that say work, trade or parts: read these lots first.
WORK = re.compile(
    r"(AUTO|CAR|TRUCK|VEH\w*|MOTOR\w*|ENGINE|BOAT|TIRE)\w*[ /-]*(AND \w+ )?(REP|SALE|BUS|DISM|SHOP|BODY|PAINT|WORK)|"
    r"(REPAIR|FIXING|SELL|DISMANT|DETAIL|WORKING ON|PARTING)\w*( \w+){0,3} (AUTO|CAR|VEH|TRUCK|MOTOR|ENGINE|BOAT)|TOWING|TOW TRUCK|TOW YARD|"
    r"WRECKING|JUNK ?YARD|SALVAGE|CHOP SHOP|BODY SHOP|MECHANIC(?!AL)|(AUTO|CAR|ENGINE|VEHICLE|MOTORCYCLE) PARTS|SCRAP (METAL|YARD) (BUS|REC)|DEALER", re.I)
MANY = 3


def key(tlid: str) -> tuple[str, str]:
    """A lot's number, however the city or the region spaces it."""
    return tlid[:8].strip(), re.sub(r"\D", "", tlid[8:]).lstrip("0")


def street(address: str) -> tuple[str, str, str] | None:
    """(number, direction, street name) as the city files them, or None for an address with no number."""
    words = re.sub(r" UNIT.*", "", str(address or "").upper()).split()
    if not words or not (number := re.match(r"\d+", words[0])):
        return None
    name = [w for w in words[1:] if w not in WAYS and w not in BESIDE]
    if not name:
        return None
    return number[0], next((w for w in words[1:] if w in WAYS), ""), " ".join(name[:-1] if len(name) > 1 else name)


def said(record: Mapping[str, Any]) -> tuple[str, bool] | None:
    """What one record says of cars, and whether it is strong; None where it says nothing."""
    kind = str(record["APPLICATION"] or "")[-2:]
    text = " ".join(f"{record['DESCRIPTION'] or ''} # {record['WORK_DESCRIPTION'] or ''}".split()).strip(" #")
    whole = f"{text} {record['TYPE'] or ''}"
    if kind == "LU" and "Land Division" in text:
        return None
    if kind not in COMPLAINTS or (kind != "DV" and not CAR.search(whole)):
        return None
    return text, bool(STRONG.search(whole)) and "NO PARTS" not in whole.upper()


def hits(lots: Mapping[str, str], records: Iterable[Mapping[str, Any]], known: Mapping[str, str]) -> list[dict[str, Any]]:
    """One row per lot with a word of cars on record, the strong ones first."""
    by_id = {key(t): t for t in lots}
    by_street: dict[tuple[str, str, str], list[str]] = {}
    for t, a in lots.items():
        if where := street(a):
            by_street.setdefault(where, []).append(t)
    found: dict[str, dict[str, Mapping[str, Any]]] = {}
    for r in records:
        at = {by_id.get(key(str(r["STATEIDKEY"] or "")))} - {None}
        at.update(by_street.get((str(r["HOUSE"] or "").strip().lstrip("0"), str(r["DIRECTION"] or ""), str(r["PROPSTREET"] or "").strip()), ()))
        for t in at:
            found.setdefault(t, {})[str(r["APPLICATION"])] = r
    out = []
    for t, of in found.items():
        lines, strong, work, disabled = [], 0, 0, 0
        for r in sorted(of.values(), key=lambda r: str(r["YEAR"] or "")):
            if not (got := said(r)):
                continue
            disabled += str(r["APPLICATION"])[-2:] == "DV"
            strong += got[1]
            work += got[1] and bool(WORK.search(got[0]))
            lines.append(f"{r['APPLICATION']}{'*' if got[1] else ''} {r['STATUS'] or ''}: {got[0][:300]}")
        if lines:
            out.append({"tlid": t, "address": lots[t], "strong": "yes" if strong or disabled >= MANY else "", "work": work or "", "cases": len(lines), "known": known.get(t.rstrip(), ""), "says": " | ".join(lines)})
    return sorted(out, key=lambda r: (not r["work"], not r["strong"], r["tlid"]))


def read_known() -> dict[str, str]:
    """Lots a reader has settled for cars already: TLID -> the file that names it."""
    import yaml

    config = ROOT / "flats" / "config"
    out = {r["tlid"].rstrip(): "note" for r in csv.DictReader((config / "car_cases.csv").open(encoding="utf-8", newline=""))}
    land = yaml.safe_load((config / "retail_land.yaml").read_text(encoding="utf-8"))

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "tlid" in node and "kind" in node:
                out[str(node["tlid"]).rstrip()] = str(node["kind"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(land)
    return out


def page(kind: str, after: int) -> list[dict[str, Any]]:
    """The next complaints of one kind, past the one numbered ``after``."""
    data = urllib.parse.urlencode({
        "f": "json", "returnGeometry": "false", "where": f"APPLICATION LIKE '%-{kind}' AND OBJECTID>{after}", "outFields": FIELDS,
        "orderByFields": "OBJECTID", "resultRecordCount": PAGE,
    }).encode()
    for tried in range(1, 6):
        try:
            with urllib.request.urlopen(urllib.request.Request(CASES, data=data, headers={"User-Agent": "land-screen/1.0"}), timeout=120) as r:  # noqa: S310 (fixed https URL)
                got = json.load(r)
        except OSError as e:
            if getattr(e, "code", 0) in (401, 403, 429):
                raise SystemExit("the city's map service refused") from e
            got = {}
        except ValueError:
            got = {}
        if "features" in got:
            time.sleep(0.5)
            return [f["attributes"] for f in got["features"]]
        time.sleep(4 * tried)
    raise SystemExit("the city's map service did not answer")


def complaints() -> Iterable[dict[str, Any]]:
    for kind in COMPLAINTS:
        after = -1
        while rows := page(kind, after):
            yield from rows
            after = rows[-1]["OBJECTID"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("lots", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    rows = list(csv.DictReader(args.lots.open(encoding="utf-8-sig", newline="")))
    lots = {r["tlid"]: r.get("address") or "" for r in rows if r.get("place", "portland").split("/")[-1] == "portland"}
    if args.keep and args.keep.exists():
        records = [json.loads(x) for x in args.keep.open(encoding="utf-8")]
    else:
        records = list(complaints())
        if args.keep:
            args.keep.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    found = hits(lots, records, read_known())
    with args.out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, ["tlid", "address", "strong", "work", "known", "cases", "says"], lineterminator="\n")
        w.writeheader()
        w.writerows(found)
    print(f"{len(lots):,} Portland lots asked ({len(rows) - len(lots):,} elsewhere left out), {len(records):,} complaints read; "
          f"{len(found):,} speak of cars, {sum(bool(r['strong']) for r in found):,} strongly, {sum(bool(r['strong']) and not r['known'] for r in found):,} of those not settled yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
