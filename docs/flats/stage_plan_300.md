# Stage plan for the FLATS screening core (300, option 2)

> The order of steps and the migration order are updated for rel29 in [stage_plan_300b.md](stage_plan_300b.md) (2026-12-23).

Line numbers are `flats/ingest/quadfit.py` on `origin/flats/rel27` (3151958a0) unless a file is named. I read code only and ran no lots.

**Main points**
- The whole break-up does not fit in 01-11 to 01-18. A smaller part does: explicit search settings, separated stages, and FINAL in report-only mode.
- Run the sweep at the **start** of the freeze on the old code, then again on the new code. One sweep at the end cannot prove "nothing changed", because the sleeping lots' stored answers come from older releases.
- FINAL alone would not have caught 298 A. It would have caught 302 and 313 only under the conditions in section 2.
- quadfit.py is now 19,155 lines, with 5,097 added since 12-07.

## 1. How one lot is screened today

`_work_chunk` (18335) calls `lot_from_row`, `with_steep`, `screen_lot`, then `row_for`. Outside tests, only `_work_chunk` calls `screen_lot`; `scripts/flats_foundation.py:176,977` also calls `lot_from_row`. (Search: `git grep -nE '\b(screen_lot|lot_from_row|_work_chunk|row_for|with_steep)\b *\('`, tests excluded.)

"Re-runs" names the level the pass runs again. *cv* means contextvar.

| # | Pass (nested, outermost first) | Line | Reads / changes | Re-runs |
|---|---|---|---|---|
| 1 | `lot_from_row` | 3480 | row, layers; builds `lot.second` | itself (3508–3536) |
| 2 | `with_steep` | 16587 | terrain; steep ground | – |
| 3 | `screen_lot` | 10267 | – | – |
| 4 | `court_setback_settled`, `_settled_once`, `spot_redrawn` | 10558, 10442, 10511 | cv `_COURT_SETBACK`, `_FRONT_TAKEN` | all of 5–28, hold off, then on, then per other front |
| 5 | `two_rows_checked` | 11455 | design rows | 6–28 |
| 6 | `turned_checked` | turned.py:115 | cv `_ONLY` | 13 as a trial, then 7–28 |
| 7 | `_screen_lot_full`: `road_range_checked`, `street_side_drive_checked` | 10615, 11096, 11058 | cv `_NARROW`, `_STREET_SIDE_NO_DRIVE` | 8–28 |
| 8 | `strip_held_checked` | 10690 | lot marks, `_Waived` rules | 7–28 |
| 9 | `_screen_lot_whole` | 10755 | cv `_STRIP_ALTERNATES` | 10–28 |
| 10 | `_screen_lot_whole_once`: `alley_next_checked`, L court and `l_court_next`, `parallel_court_checked` | 10863, 7169, 11190, 11318 | cv `_ALLEY_*`, `_SIDE_COURT_SHORT`, `_L_*`; `ParallelRules` | 11–28 |
| 11 | `foundation_checked`, `_foundation_one` | 12840, 13051 | cv `_STEP_ROWS`, `_STREET_ENTRANCE_*`; `design.reserving`; `spare` | 13–28 per stair room; again with `strip_placing_off` and `door_spot.placing_off` |
| 12 | `passing_plan.passing_spot` | passing_plan.py:221 | cv `_PASS` | 13–28, up to 3 readings |
| 13 | `_screen_lot_plain`: `narrow_lane_checked` | 11552, 11637 | `_NarrowLane` rules | 14–28 |
| 14 | `_screen_lot_forms`: `side_door_checked` | 11576, 11731 | cv `_DOORS_TO_THE_SIDE`; writes `_SIDE_COURT_SHORT` | 13–28 |
| 15 | `townhouse_checked` | 10202 | design plat | 16–28 |
| 16 | `_screen_plat`: `easement_checked`, `depth_checked`, `lot.second`, `_worse`/`_better` | 12022, 12125, 11909, 9706, 9836 | `_Eased` rules, lot facts | 17–28 per reading |
| 17 | `_screen_lot_once`: resolve rules; loop over fronts, rears, through plans, side yards, envelopes | 12217 | cv `_FRONT_TAKEN`; rules | – |
| 18 | `_screen_on`, `_screen_aisle`: fit, court, `screen()` | 6960, 7275 | cv `_ALLEY_HELD`; facts measured then re-judged | `screen()` several times (7391–7489) |
| 19 | `screen()`: `_checks`, `_account` | screen.py:5406, 2753, 7110 | cv `_L_*`, doors | – |
| 20 | `drawing_for`, `court_turned`, `front_max_checked` | 12562–12574 | `drawing` | drawing search |
| 21 | `fire_checked`, `slope_checked`, `flatter_checked` | 12576–12584 | roads, terrain; may move the plan | fire and slope per spot; `slope_checked` reruns 17 fit-only |
| 22 | `door_spot` (two), `spot_checked`, `driveway_lot_line_placed`, `strip_drive_placed`, `wall_openings`, `porch` | 12591–12634 | may each move the plan; module lists `_STRIP_PLACED`, `_STRIP_READ` (13694) | `screen()`, fire, slope per spot |
| 23 | `moved_checked`, `side_max_checked`, `drive_setback_checked` | 12638–12644 | re-measures the moved plan | – |
| 24 | coarse-steep retry | 12645 | lot without the steep ground | 17–28 |
| 25 | `_bounded` | 12656 | unknown facts yes/no, up to 3 facts | 17–28 per combination |
| 26 | `strip_drive_checked`, `strip_waived`, `stalls_assigned` | 12667–12677 | `_Waived` rules, lot marks | 17–28 |
| 27 | About 36 end checks, from `rear_court_checked` to `marks_checked` | 12678–12748 | most only lower the colour; nine sites ask only a GREEN plan (`_shown_green`) | `single_house_checked` (12741) reruns 17–28 |
| 28 | `screened_on`, rank and back-street holds | 12754–12764 | – | – |
| 29 | `planner_tie_noted`; `row_for` | 10405; 18018 | note; the row | – |

**Three structural facts**
- 20 contextvars carry state: 11 in quadfit.py, 3 in screen.py, 6 in other modules.
- The end checks (27) run inside every search. After them, passes 4–16 can still choose a different plan.
- **The drive shown can differ from the drive checked.** `shown_drawing` (13641) swaps in the strip's routed drive when the row is written. `drive_spot_checked` (8699) reads the unrouted one. I have not counted affected lots; 319 should.

## 2. Proposed stages

Nine stages, one module each, with imports running one way only.

```python
SearchSpec(court_hold, front, orientation, alley_held, l_withheld, step_rows, doors_side,
           strip_mode, lane, row_width, room, placing_off)   # replaces the contextvars
Reading(id, lot, rule_transforms, combine)  # combine: worse | better | only_if_better
Try(spec, reading, trigger, plan, verdict, kept, why)
```

| Stage | In → out | Moves there | Cache key (each also includes the stage's own code digest) |
|---|---|---|---|
| 1 FACTS | row → `LotReading` | `lot_from_row`, `observed_facts`, `with_steep` | row digest, layers, terrain |
| 2 READINGS | `LotReading`, rules → `Reading[]` with resolved rules | drive, easement, depth, unknown-fact and strip readings; `_Eased`, `_Waived`, `_Raised`, `_NarrowLane`, `ParallelRules` | FACTS output, **resolved values** for the zone |
| 3 GROUND | `Reading`, front → `Ground` | `envelope_for`, `sight_cut`, angles | in memory, per lot |
| 4 PLACE | `Ground`, `SearchSpec` → `Plan[]` | fit, `drawing_for`, `stood_elsewhere` | in memory |
| 5 MEASURE | `Plan`, roads, terrain → `Measured` | measuring halves of fire, slope, steps, shares, spacing | in memory |
| 6 JUDGE | `Measured`, rules → `Verdict` | `score/screen.py`, unchanged | in memory |
| 7 SEARCH | `Reading[]` → `Searched(best per reading, Try[])` | passes 4–16 as an ordered list of tries | READINGS output, config used, roads, terrain, step |
| 8 FINAL | `Searched`, **shown** plan → `FinalReport` | pass 27, foundation cap, holds | SEARCH output, FINAL config |
| 9 RECORD | `FinalReport` → row | `row_for`, citations | FINAL output |

**What the cache buys.** Only FACTS, READINGS, SEARCH, FINAL and RECORD go to disk. A change to a FINAL check or a citation then skips the search. A change to PLACE, MEASURE or JUDGE still re-runs SEARCH. During migration the searches still consult the end checks, so those checks count as SEARCH code until that is untangled.

**FINAL's rules**
- It checks the drawing exactly as `shown_drawing` writes it, once, after all searches.
- It checks under every reading that must hold. For a `worse` pair, that means the shown plan under both readings, plus each reading's own kept plan.
- It can only lower a colour.
- Each check declares its evidence: `drawn`, `lot_fact`, or `exists_somewhere`. GREEN may not rest on `exists_somewhere`.
- A test fails if any check lacks a declaration.

**Would it have caught them?**
- **313: yes, given the evidence rule.** Spacing was `exists_somewhere`, so those lots would have held YELLOW. A FINAL stage without that rule would have missed it. `driveway_lot_line_checked` (9486) may have the same gap: its docstring accepts a lane "drawn or slid away".
- **302: yes.** 32E04DC01100's reading without Ira Ln would have met the six-step cap. It also closes 302 (b), where the cap runs only on the reading `_worse` kept. The follow-up says that reaches about 30,000 lots.
- **298 A: no.** Those were wrong REDs: a valid YELLOW was never tried because the side-door swap hid the fit miss. The `Try` list fixes this instead. Triggers read the recorded street-facing miss, not the displayed answer, and FINAL reports any RED where an applicable try never ran.

## 3. Place-specific branches that could be config

I parsed both files and counted top-level units holding a place name, docstrings excluded: **30** (25 in quadfit.py, 5 in screen.py, 0 in paper.py).

- **18 are plain tables or sets**, movable as they are:
  - Ten source-column and width tables (426–652).
  - `STRIP_BY_LINE`, `WIDENING_LAYER`, `SHARED_COURT_LAYER`, `ONE_STREET_NAMED_LAYERS`, `BACK_LOT_CODES`, `PLANNER_TIE_PLACES`.
  - screen.py's `ZONE_FLAGS` and `_PRIVATE_DRIVE_CAP_JURISDICTIONS`.
- **12 are logic**; the method stays in code and the choice of place becomes config:
  - Durham's driveway apron (6), which is one rule.
  - Habitat releases (2).
  - Sandy, Gresham and Troutdale rear courts (3).
  - A Portland lever (1).

Not in the 30: checks tied to a named place without a literal (springwater, Hollywood, levee, pocket city), and about 150 place-literal lines in `flats/geom`, citations included. I did not classify those.

## 4. Migration order

**The proof.** Compare every `row_for` column, not only colour moves. rel21b's control had 2,284 rows differing only in `foundation_cap`, which a colour fingerprint misses. Use one frozen `rows.parquet` and no answer cache.

**The panel, about 2,000 lots**
- Every lot named in 298, 302, 310, 313 and the rel21b–rel25 reads.
- Lots chosen from trace records so every pass above runs at least once.
- A sample by place and colour.
- At rel22's average of about 5 s of work per lot, that is roughly 3 work-hours. Green and yellow lots run slower.

| Step | Change | Proof |
|---|---|---|
| 0 | Compare tool, panel, old-against-old run | Panel twice, zero differences |
| 1 | Replace contextvars with `SearchSpec`, one per commit | Panel |
| 2 | List the end checks as data; same order, same place | Panel; same check sequence per lot |
| 3 | Split off FACTS and RECORD | FACTS: compare `QuadfitLot` for all lots, no screening. RECORD: panel |
| 4 | Move JUDGE, GROUND, PLACE, MEASURE into modules | Panel |
| 5 | FINAL in report-only mode, separate output file | Rows identical; its findings are read separately |
| 6 | Full proof sweep, `FLATS_TRACE=1` | Every column, every lot, against the 01-11 baseline |
| 7 | Cache FACTS, READINGS, RECORD | Cached against uncached on the panel, then a scoped scan |
| 8 | Passes 4–16 become the `Try` list, one per change | Panel plus every lot whose trace ran that pass |
| 9 | FINAL takes effect | **Not identical by design**: own scan, own read |
| 10 | Cache SEARCH and FINAL; then place config | As step 7; compare resolved values for all zones |

Step 6 must be traced. Reach names code by file and function, so moved functions look new and force full scans until trace records are rebuilt.

**Before the freeze begins**
1. rel26, rel27 and 318 are read and either live or dropped, leaving one base commit.
2. **310 is explained.** One control lot in 6,080 got a different answer from the same code. At that rate about 27 of 167,000 awake lots would flap, with wide uncertainty, and "identical" cannot be shown.
3. 319's list of checks is done. It is the first draft of the evidence declarations.
4. The compare tool and panel exist and pass old-against-old.
5. No quadfit.py or screen.py branch is open.

**What new lanes should avoid from now on**
- New contextvars or module-level lists.
- New `_screen_lot_*` re-entries.
- New `from flats.ingest import quadfit as q` imports inside functions (seven modules already do this).
- New place names in code.
- Checks that prove a spot exists without testing the drawing.
- Choosing a next try from the displayed answer.

## 5. Risks, unknowns and what fits

**Riskiest first**
1. **Order dependence.** `_ALLEY_TAKEN`, `_SIDE_COURT_SHORT`, `_L_TAKEN` and `_STREET_ENTRANCE_USED` pass results back up through nested searches. Do these last in step 1.
2. **Tests that patch names.** 52 test files patch quadfit or screen names; `drawing_for` alone is patched 19 times. Moving a function can leave a patch doing nothing while the test still passes.
3. **Object identity.** `_STRIP_READ` and `s.drawing is placed` (15503) depend on the same object, so copying or serialising changes behaviour.
4. **A few very slow lots.** One lot once took 16 hours; it could hold up either sweep.

**What I am unsure of**
- The cause of 310.
- How often FINAL will fire.
- The share of scan time each stage takes. Measure this before building the SEARCH cache.
- Sweep length: rel22's awake scan took 18.0 hours for about 167,000 lots, and sleeping lots were about 42% of scan time. That suggests roughly 31 hours per sweep; I found no measured figure.

**What fits in 01-11 to 01-18**

Two sweeps take about 62 of 168 pool hours. Step 6 must start by about 01-16 to leave time for one fix and a re-run.

- **Should fit:** the baseline sweep and steps 1–3, with 0 done beforehand.
- **Likely:** step 5, and JUDGE and GROUND from step 4.
- **Will not fit:** PLACE and MEASURE from step 4 if step 1 runs late, and steps 7–10.

**Cut in this order:** place config, splitting screen.py's 1,026-line `_checks`, the PLACE/MEASURE move, then the `Try` list. Do not cut the baseline sweep, `SearchSpec` or report-only FINAL.

**Consequences for the owner**
- The per-lot cache arrives after 01-18 in two parts. The first is small; the large saving waits for steps 8 and 10.
- 298 A's kind of bug stays possible until step 8, so new search features should stay frozen until then. Other work can resume after step 6.

### Critical Files for Implementation
- C:/Users/Steph/Repos/vicinitideals/flats/ingest/quadfit.py
- C:/Users/Steph/Repos/vicinitideals/flats/score/screen.py
- C:/Users/Steph/Repos/vicinitideals/flats/ingest/batch.py
- C:/Users/Steph/Repos/vicinitideals/flats/ingest/passing_plan.py
- C:/Users/Steph/Repos/vicinitideals/flats/ingest/reach.py
