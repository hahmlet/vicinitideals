"""List the side neighbour that takes away Portland's 90 ft frontage exception.

**Not the list the screen reads**: that one was read lot by lot (:mod:`flats.ingest.
frontage_neighbours`), and this script takes one-house lots for one home where they
may hold more (FOLLOWUPS 605), so it will not write over it. Give it quadfit's stage 4 lots, which carry each lot's classed lines,
its zone, its area and the county roll's land use, and the lots to ask: those
whose screen left ``FACT-PDX-SITE-FRONTAGE-NEIGHBOUR-EXCEPTION`` open, one TLID
a line. Run it whenever a new lot map or roll is taken in::

    python scripts/flats_frontage_neighbours.py --s4 s4_lots.parquet \\
        --tlids open.txt --out neighbours.csv
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pyarrow.parquet as pq
import shapely

from flats.ingest.frontage_neighbours import RECORDS, SQFT_PER_HOME, Neighbour

#: A neighbour lies on the lot's side line where it follows it this far, feet,
#: within this distance of it: two mapped lines of one boundary part by inches.
SHARED_FT, APART_FT = 8.0, 1.5
#: The roll's land use for bare land and for one house.
HOMES = {"VAC": 0, "SFR": 1}
COLUMNS = ["TLID", "zone", "area_sqft", "LANDUSE", "BLDGSQFT", "wkb", "edges_json"]


def found(lots, tlids: list[str]) -> dict[str, Neighbour]:
    """Each asked lot's plainest failing side neighbour, where it has one."""
    ground = shapely.from_wkb(lots["wkb"].values)
    tree = shapely.STRtree(ground)
    at = {t: i for i, t in enumerate(lots["TLID"])}
    out: dict[str, Neighbour] = {}
    for tlid in tlids:
        i = at.get(tlid)
        sides = [] if i is None else [e for e in json.loads(lots["edges_json"][i] or "[]") if e[4] == "S"]
        if not sides:
            continue
        side = shapely.union_all([shapely.LineString([e[:2], e[2:4]]) for e in sides])
        failing = []
        for j in tree.query(side.buffer(2 * APART_FT)):
            homes = HOMES.get(lots["LANDUSE"][j])
            if j == i or homes is None or (homes == 0 and (lots["BLDGSQFT"][j] or 0) > 0):
                continue
            if ground[j].buffer(APART_FT).intersection(side).length < SHARED_FT:
                continue
            near = Neighbour(lots["TLID"][j], lots["zone"][j], round(lots["area_sqft"][j]), homes)
            if near.fails:
                failing.append(near)
        if failing:
            out[tlid] = max(failing, key=lambda n: (n.minimum, n.tlid))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--s4", type=Path, required=True)
    ap.add_argument("--tlids", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.out.resolve() == RECORDS:
        ap.error(f"{RECORDS.name} was read lot by lot; write somewhere else")
    lots = pq.read_table(
        args.s4, columns=COLUMNS,
        filters=[("jurisdiction", "==", "portland"), ("zone", "in", list(SQFT_PER_HOME))],
    ).to_pandas()
    asked = [t.rstrip("\r\n") for t in args.tlids.read_text(encoding="utf-8").splitlines() if t.strip()]
    got = found(lots, asked)
    with args.out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["tlid", "neighbour", "zone", "sqft", "homes"])
        for tlid, n in sorted(got.items()):
            w.writerow([tlid, n.tlid, n.zone, round(n.sqft), n.homes])
    print(f"{len(asked)} asked, {len(got)} with a side neighbour that fails")


if __name__ == "__main__":
    main()
