# 4. Four places the screen and the county map disagree (bridge sample run 2026-09-17, left alone on purpose).

4. [Claude] [scan: YES] **Four places the screen and the county map disagree, found by the
   bridge's sample run (2026-09-17) and left alone on purpose.** Each its own change.

DONE and live (main, run 124): side court 15ffab9e + 3 ft front rule cef95109; alley as aisle
caad6f3f (item 3); corner fronts ca52f76a with b440fc67 and f171c994; private drives dbc2cc40
(RULED 2026-09-30). Struck 2026-11-09 (flats/leftovers-a): (c) and (d) need no FLATS change (the
screen is the stricter or truer reading: z overlay IS screened, sewer is observed, the 180-angle
sweep is deliberate; a quadfit-side decision if anyone wants the map to agree); (e)(iv)/(v) never
changed a colour. `steep_slope` struck 2026-09-27.

CLOSED 2026-12-05 (flats/court-shape-4a, read-only sizing on run 142's splice
`/root/bridge_spliced_rel16` against `data/quadfit_rel16/s6s_lots.parquet`):
(a) the court's shape. The L was built 2026-11-30 (622dc1676, 780f4224c,
    8a4f781c4; 174 lots stand on an L in run 142). The other two shapes need
    no build:
    - the turned court (row along the lot, aisle running on from the lane) is
      never shallower than the row across: with the standard car and the
      three-point rule its far stall at the dead end is unusable at 41 ft and
      still at 47 ft behind the wall (gap 5 + 4 x 9 + 6 ft spare aisle), the
      depth the row across already reaches. It can only lose depth, so it
      can turn no lot green. (Experiment: turning.Court with stalls along the
      aisle, flats.fit.turning.usable, stall 3; 445 s and 658 s.)
    - the two-row count and the "FLATS seats fewer/more than quadfit" gap
      move only the seat count beside the colour, never the colour (Steph
      2026-09-18 "4 is enough", rulings.yaml 2026-09-18-four-stalls-enough;
      more parking is not a goal, 2026-09-19).
    What is left is not shape: 392 lots quadfit seats 4+ on pod80x25 are RED
    in FLATS on the fit alone with the building strip standing. quadfit's
    court there is the same row across, ~38 ft deep, standing ~46 ft behind
    the wall; FLATS finds only ~15 ft of envelope behind its strip (needs ~40).
    The difference is where the ground behind the building is (envelope /
    placement), a new item for the coordinator. Lot list on 137:
    `/root/court_shape_4a_392.csv`.
(e)(ii) built 9f202278d (flats/geom/corner.py, test_corner.py).
(e)(iii) built f412078fd + 3098177af (court_end_checked, test_court_end.py).

STILL OPEN: none of (a)-(e).
Wilsonville 4.001(157)(2) / MCC 39.2000 pathway corners: HUMAN_TODO 24.
