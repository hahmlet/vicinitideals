"""Court shapes and stall counts: FLATS's screen against quadfit's site plan.

FOLLOWUPS 4(a). Read-only: two parquet reads and a join, ~10 s on LXC 137.
Writes nothing; prints the tables. Run where both files live:

    .venv/bin/python scripts/flats_court_compare.py \\
        --flats /root/bridge_spliced_pdxflood/lots.parquet \\
        --s6s data/quadfit_rel8/s6s_lots.parquet

Only lots where quadfit drew the SAME building FLATS screens are compared
(``--building``, default pod80x25): s6s keeps whichever building it seated,
and a plan for the 56 x 36 pod says nothing about the 80 x 25 one.

What it prints:

1. FLATS's colour against quadfit's plan method, on the lots quadfit drew.
2. The lots quadfit drew and FLATS did not pass, by the check that headed
   the FLATS answer; for those headed by the fit, why the fit failed:
   - ``no window`` -- no window as wide as the building and its lane (or
     its court) at any depth: the building itself, in the orientation the
     code allows, is the miss, not the court's shape;
   - ``court short`` -- the building's strip fits and the court behind it
     does not reach.
3. The seats FLATS reports beside the colour against quadfit's
   ``stalls_provided``, on the lots both pass.
"""

from __future__ import annotations

import argparse

import pandas as pd
import pyarrow.parquet as pq

FLATS_COLS = [
    "TLID",
    "jurisdiction",
    "zone",
    "colour",
    "head",
    "failing",
    "fit_orientation",
    "fit_across_ft",
    "fit_best_depth_ft",
    "fit_required_ft",
    "fit_slack_ft",
    "stalls_charged",
    "stalls_seated",
    "side_street_lane",
]
S6S_COLS = ["TLID", "building_name", "layout_method", "stalls_provided"]


def compare(flats: pd.DataFrame, s6s: pd.DataFrame, building: str) -> None:
    m = flats.merge(s6s, on="TLID")
    drawn = m[m.building_name == building]
    print(f"lots joined {len(m):,}; quadfit drew {building} on {len(drawn):,}")
    print(pd.crosstab(drawn.colour, drawn.layout_method, margins=True).T.to_string())

    missed = drawn[drawn.colour != "green"]
    print(f"\nquadfit drew it, FLATS not green: {len(missed):,}; head of the FLATS answer")
    print(missed["head"].value_counts(dropna=False).head(15).to_string())

    fit = missed[missed["head"] == "fit_ft"].copy()
    fit["why"] = (fit.fit_best_depth_ft >= fit.fit_required_ft).map(
        {True: "court short", False: "no window"}
    )
    fit["below_floor"] = fit.stalls_provided < fit.stalls_charged
    print(f"\nheaded by the fit: {len(fit):,}")
    print(pd.crosstab([fit.why, fit.fit_orientation], fit.layout_method, margins=True).to_string())
    print("\n... of which quadfit seats fewer than FLATS's floor:", int(fit.below_floor.sum()))

    both = drawn[drawn.colour == "green"]
    print(f"\nboth pass: {len(both):,}; FLATS seats (rows) x quadfit stalls_provided (cols)")
    print(pd.crosstab(both.stalls_seated, both.stalls_provided, margins=True).to_string())
    fewer = both[both.stalls_seated < both.stalls_provided]
    more = both[both.stalls_seated > both.stalls_provided]
    print(f"FLATS fewer {len(fewer):,}, FLATS more {len(more):,}")
    print("\nFLATS more, by quadfit method and FLATS lane:")
    print(pd.crosstab(more.layout_method, more.side_street_lane).to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--flats", required=True, help="a bridge run's lots.parquet")
    ap.add_argument("--s6s", required=True, help="quadfit's s6s_lots.parquet")
    ap.add_argument("--building", default="pod80x25")
    args = ap.parse_args()
    pd.set_option("display.width", 250)
    flats = pq.read_table(args.flats, columns=FLATS_COLS).to_pandas()
    s6s = pq.read_table(args.s6s, columns=S6S_COLS).to_pandas()
    compare(flats, s6s, args.building)


if __name__ == "__main__":
    main()
