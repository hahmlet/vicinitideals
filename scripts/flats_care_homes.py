"""Find the GREENs where a licensed care home works, before a release (FOLLOWUPS 651).

Steph ruled such a lot YELLOW (rulings.yaml, 2026-12-31-institution-at-work-on-the-lot-yellow). This
reads the state's own lists, matches every GREEN of an assigned table by its address, in all three
counties, and prints the lots ``flats/config/institution_holds.csv`` does not hold. ``--write`` adds
them there, group ``care_sites``: the address's kind and beds only. No name of a person or a home is
written anywhere.

The list: the state's long-term care licences (adult foster homes for older people and people with
physical disabilities, residential care, assisted living, nursing homes), with the download button its
page offers anyone: https://ltclicensing.oregon.gov/Providers

What it does not cover: homes for people with developmental disabilities, mental health treatment homes
and foster homes, residential programs for substance use, and children's foster homes. The state's
directory of substance use services (a PDF) is public and gives addresses; it is not read here yet. For
the others we found no public list with addresses.

A licence belongs to the lot whose own address it is (:func:`place`). ``same``: number, direction,
street name, street kind and ZIP code or city all agree, or the one thing missing on one side fits
only one address of the roll. ``look``: something does not agree, or the licence shows 0 beds, and
it is held too, saying so, until a person settles it: one that is not on the lot goes in ``--clear``. An
open licence that fits no address of the roll is listed in ``--unplaced``.

    python scripts/flats_care_homes.py <assigned lots.parquet> <normalized lots.parquet>
        [--list state.csv --dated 2027-01-01] [--out found.csv] [--unplaced unplaced.csv]
        [--clear LICENCE ...] [--write]

Without ``--list`` it downloads today's. Under a minute and 1 GB. Ends 1 while a GREEN is not held.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
HOLDS = ROOT / "flats" / "config" / "institution_holds.csv"
PAGE = "https://ltclicensing.oregon.gov/Providers"
COUNTIES = ("multnomah", "washington", "clackamas")
KINDS = {"AFH": "adult foster home", "RCF": "residential care home", "ALF": "assisted living home", "NF": "nursing home"}
WAYS = {"NORTHEAST": "NE", "NORTHWEST": "NW", "SOUTHEAST": "SE", "SOUTHWEST": "SW", "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}
WAYS |= {w: w for w in WAYS.values()}
STREETS = {
    "ST": "ST STREET", "AVE": "AVE AVENUE AV", "RD": "RD ROAD", "DR": "DR DRIVE", "CT": "CT COURT", "LN": "LN LANE", "WAY": "WAY WY",
    "PL": "PL PLACE", "TER": "TER TERRACE TERR", "LOOP": "LOOP LP", "BLVD": "BLVD BOULEVARD BL", "CIR": "CIR CIRCLE", "PKWY": "PKWY PARKWAY PKY",
    "HWY": "HWY HIGHWAY", "TRL": "TRL TRAIL", "SQ": "SQ SQUARE", "ALY": "ALY ALLEY", "PATH": "PATH", "RUN": "RUN", "CRES": "CRES CRESCENT",
}
STREETS = {word: kind for kind, words in STREETS.items() for word in words.split()}
WORDS = {"SAINT": "ST", "MOUNT": "MT", "HIGHWAY": "HWY", "FIRST": "1", "SECOND": "2", "THIRD": "3", "FOURTH": "4", "FIFTH": "5", "SIXTH": "6", "SEVENTH": "7",
         "EIGHTH": "8", "NINTH": "9", "TENTH": "10"}


@dataclass(frozen=True)
class Address:
    numbers: tuple[int, ...]
    way: str
    name: str
    kind: str


def read(text: str) -> Address | None:
    """A street address in parts, or None for a post office box or one with no number."""
    said = re.sub(r"[.'’#]", "", str(text or "").upper().split(",")[0])
    if re.search(r"\bP\s*O\s*BOX\b|\bPMB\b", said):
        return None
    said = re.sub(r"\b(NE|NW|SE|SW|N|S|E|W)(\d)", r"\1 \2", said)
    said = re.sub(r"\b(NORTH|SOUTH) (EAST|WEST)\b", r"\1\2", re.sub(r"\b([NS]) ([EW])\b", r"\1\2", said))
    said = re.sub(r"\b(?:UNIT|APT|STE|SUITE|BLDG|SPC|SPACE)\b.*", "", said)
    got = re.match(r"\s*(\d+)\s*(?:[-/&]\s*(\d+))?\s*(?:-?[A-Z]\b(?<![NSEW]))?\s+(.*)", said)
    if not got:
        return None
    first, last, words = int(got[1]), got[2], re.sub(r"[^A-Z0-9]+", " ", got[3]).split()
    numbers = (first, int(got[1][: -len(last)] + last)) if last and len(last) <= len(got[1]) else (first,)
    way = ""
    if len(words) > 1 and words[0] in WAYS:
        way = WAYS[words.pop(0)]
    elif len(words) > 2 and words[-1] in WAYS and words[-2] in STREETS:
        way = WAYS[words.pop()]
    kind, name = "", list(words)
    for i in range(len(words) - 1, 0, -1):  # the last street word is the kind: CREEK COURT WAY is a WAY
        if words[i] in STREETS:
            kind, name = STREETS[words[i]], words[:i] if words[i] != "HWY" and words[i] != "HIGHWAY" or i == len(words) - 1 else words
            break
    name = [WORDS.get(w, w) if i == 0 or not w.isdigit() else w for i, w in enumerate(name)]
    joined = "".join(re.sub(r"^(\d+)(?:ST|ND|RD|TH)$", r"\1", w) for w in name)
    return Address(numbers, way, joined, kind) if joined else None


def near(a: str, b: str) -> bool:
    """One letter wrong, missing or added. Never for a numbered street: 151st is not 152nd."""
    if a == b:
        return True
    if min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1 or any(c.isdigit() for c in a + b):
        return False
    i = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    return a[i + 1 :] == b[i + 1 :] or a[i:] == b[i + 1 :] or a[i + 1 :] == b[i:]


def town(text: str) -> str:
    return re.sub(r"[^A-Z]", "", str(text or "").upper())


class Roll:
    """Every lot of the county rolls, found by house number."""

    def __init__(self, lots: Iterable[Mapping[str, Any]]) -> None:
        self.by_number: dict[int, list[tuple[Address, Mapping[str, Any]]]] = defaultdict(list)
        for lot in lots:
            if at := read(lot["site_address"]):
                for n in at.numbers:
                    self.by_number[n].append((at, lot))

    def place(self, home: Mapping[str, str]) -> tuple[str, str, list[Mapping[str, Any]]]:
        """(verdict, what does not agree, the lots) of a licence. Its exact address wins: a lot that only
        resembles it is never named while the roll holds the address itself."""
        at = read(home["address"])
        if not at:
            return "", "no street address", []
        fits: list[tuple[int, str, Address, Mapping[str, Any]]] = []
        for n in at.numbers:
            for to, lot in self.by_number.get(n, ()):
                if not near(at.name, to.name):
                    continue
                zips, cities = (home["zip"][:5], str(lot["site_zip"] or "")[:5]), (town(home["city"]), town(lot["site_city"]))
                if zips[0] != zips[1] and cities[0] != cities[1]:
                    continue
                wrong = [w for w, x, y in (("direction", at.way, to.way), ("street kind", at.kind, to.kind)) if x and y and x != y]
                wrong += ["spelling"] if at.name != to.name else []
                # a city has one street of a name to a direction; where only the city agrees, all of the street must
                blank = [w for w, x, y in (("direction", at.way, to.way), ("street kind", at.kind, to.kind)) if bool(x) != bool(y)]
                if zips[0] and zips[0] != zips[1] and (wrong or blank):
                    continue
                fits.append((2 if wrong else 1 if blank else 0, " and ".join(wrong or blank), to, lot))
        if not fits:
            return "", "no such address on the roll", []
        best = min(f[0] for f in fits)
        kept = [f for f in fits if f[0] == best]
        streets = {(f[2].way, f[2].name, f[2].kind) for f in kept}
        lots = list({f[3]["tlid"]: f[3] for f in kept}.values())
        if best == 0 or best == 1 and len(streets) == 1:
            return "same", "", lots
        return "look", kept[0][1] + (" missing" if best == 1 else " differs"), lots


def homes_of(text: str) -> list[dict[str, str]]:
    """The open licences of the three counties in the state's csv. Names, phones and mails are dropped here."""
    out = []
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        if r["Status"].strip().lower() == "open" and r["County"].strip().lower() in COUNTIES:
            out.append({"licence": r["ID"].strip(), "kind": r["Type"].strip(), "address": r["Address"].strip(), "city": r["City"].strip(),
                        "zip": r["Zip"].strip(), "beds": r["Licensed beds"].strip()})
    return out


def download() -> str:
    import httpx

    with httpx.Client(timeout=120, follow_redirects=True) as web:
        page = web.get(PAGE, params={"Filters": "None"})
        page.raise_for_status()
        form = page.text[page.text.index('action="/Providers/Export"') :]
        asked = dict(re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', form[: form.index("</form>")]))
        got = web.post(f"{PAGE}/Export", data=asked | {"type": "csv"})
        got.raise_for_status()
    if '"Licensed beds"' not in got.text[:400]:
        raise SystemExit("the state's list did not come as the csv it was")
    return got.text


def why(home: Mapping[str, str], dated: str, shared: int = 1, differs: str = "") -> str:
    beds = home["beds"]
    size = f", {beds} beds" if beds not in ("", "0", "1") else ", 1 bed" if beds == "1" else ""
    day = date.fromisoformat(dated)
    when = f"{day.day} {day:%B %Y}"
    what = f"{'an' if KINDS[home['kind']][0] in 'aeiou' else 'a'} {KINDS[home['kind']]}"
    said = f"The state's list of {when} has {what} at this address ({home['address'].split(',')[0].strip()}{size}, licence open)"
    if beds == "0":
        said += ". The list shows no beds for it, so it may not be working yet, or any more"
    elif differs:
        said += f". The county's address is not quite the same ({differs}), and nobody has checked it"
    if shared > 1:
        said += f". {shared} lots share the address, and we could not tell which one it stands on"
    return said + ". Find out whether the lot can be bought and its use ended before counting on it"


def find(homes: Iterable[Mapping[str, str]], roll: Roll, green: set[str], clear: Iterable[str] = ()) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The GREENs a licence stands on, and the licences that no lot of the roll answers to."""
    found, unplaced, settled = [], [], set(clear)
    for home in homes:
        verdict, differs, lots = roll.place(home)
        if not lots:
            unplaced.append({**home, "why": differs})
            continue
        if home["beds"] == "0" and verdict == "same":
            verdict, differs = "look", "0 beds"
        for lot in lots:
            if str(lot["tlid"]).rstrip() in green and home["licence"] not in settled:
                found.append({"tlid": lot["tlid"], "county": lot["county"], "address": lot["site_address"], "city": lot["site_city"],
                              "verdict": verdict, "differs": differs, "lots": len(lots), **{f"state_{k}": home[k] for k in home}})
    return found, unplaced


def held(path: Path = HOLDS) -> set[str]:
    with path.open(encoding="utf-8", newline="") as src:
        return {r["tlid"].rstrip() for r in csv.DictReader(line for line in src if not line.startswith("#"))}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("assigned", type=Path)
    ap.add_argument("normalized", type=Path)
    ap.add_argument("--list", type=Path, help="the state's csv, downloaded earlier; give its day with --dated")
    ap.add_argument("--dated", default=date.today().isoformat())
    ap.add_argument("--out", type=Path)
    ap.add_argument("--unplaced", type=Path)
    ap.add_argument("--clear", nargs="*", default=[], help="licences a person settled as not on the lot")
    ap.add_argument("--write", action="store_true", help="add the lots found to institution_holds.csv")
    args = ap.parse_args(argv)
    import pandas as pd

    lots = pd.read_parquet(args.assigned, columns=["TLID", "colour"])
    green = set(lots.loc[lots["colour"] == "green", "TLID"].astype(str).str.rstrip())
    roll = Roll(pd.read_parquet(args.normalized, columns=["county", "tlid", "site_address", "site_city", "site_zip"]).to_dict("records"))
    homes = homes_of(args.list.read_text(encoding="utf-8-sig") if args.list else download())
    found, unplaced = find(homes, roll, green, args.clear)
    have = held()
    for path, rows in ((args.out, found), (args.unplaced, unplaced)):
        if path:
            with path.open("w", encoding="utf-8", newline="") as out:
                w = csv.DictWriter(out, list(rows[0]) if rows else ["tlid"], lineterminator="\n")
                w.writeheader()
                w.writerows(rows)
    new = [r for r in found if str(r["tlid"]).rstrip() not in have]
    print(f"{len(homes)} open homes in the three counties, {len(unplaced)} at no address of the roll; {len(green)} GREEN, "
          f"{len({r['tlid'] for r in found})} with a home, {len({r['tlid'] for r in new})} of them not held")
    for r in new:
        print(f"  {r['verdict']:4} {r['tlid']!r} {r['address']}, {r['city']} | {r['state_kind']} {r['state_address']}, {r['state_city']} {r['state_zip']} "
              f"beds {r['state_beds'] or '?'} {r['differs']}{' | %d lots' % r['lots'] if r['lots'] > 1 else ''}")
    if args.write:
        done: set[str] = set()
        with HOLDS.open("a", encoding="utf-8", newline="") as out:
            w = csv.writer(out, lineterminator="\n")
            for r in new:
                if r["tlid"] not in done:
                    done.add(r["tlid"])
                    home = {k.removeprefix("state_"): v for k, v in r.items() if k.startswith("state_")}
                    w.writerow([r["tlid"], "care_sites", why(home, args.dated, r["lots"], r["differs"]), args.dated])
        print(f"{len(done)} written to {HOLDS.name}; assign again")
        new = [r for r in new if r["tlid"] not in done]
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
