# January clean-up, second plan: one search loop (FOLLOWUPS 300)

## For Steph

When the screen checks a lot, it draws a plan and tests it. If the plan fails, it tries another: the building turned round, moved along the lot, a different parking shape, the townhouse version. We added most of these second tries one at a time, each to fix a real wrong answer. There are now about thirty. Each has its own rules for when to start, where to look, and when to accept what it finds.

That causes three problems:

- **Good plans get missed.** One search moves the building, a later check fails it there, and nobody goes back. We have fixed that same fault several times this month, in a different search each time.
- **Some safety checks run only on plans found by certain searches.** One of them, measuring every wall that faces the street, already points to 22 green lots that look wrong.
- **Every new fix is slower and riskier than the last.**

The clean-up replaces the separate searches with one: try a plan, test it all the way to the end, keep the better one, go on to the next.

**It will not all fit in the January week.** I suggest:

1. **January 11 to 18:** put the searches into one list without changing any lot's answer, and prove that on the test lots and then on every lot.
2. **After January 18:** merge the ones that do the same job. This will change some answers, mostly for the better, so each merge gets its own scan and its own reading, like any release.

The trade-off: no new search features during the week, in exchange for easier and safer fixes afterwards. Nothing here needs a decision from you.

---

## For the coordinator

Read on `origin/flats/rel29` at 6af2125e. Line numbers are `flats/ingest/quadfit.py` unless a file is named. 338 (`cap-stair-338`) and 371 (`move-return-371`) are read from their branches and are not merged. This replaces sections 1 and 4 of [stage_plan_300.md](stage_plan_300.md) where they differ; its stages, evidence rule and place config still stand.

**Main points**
- The first plan put the search loop last (step 8). It should come first, because that is where the growth is: quadfit.py went from 19,155 to 21,624 lines since rel27, and context variables from 20 to 23.
- Do it in two parts. **Part A** puts every search in one list and one loop, same order, same triggers, same acceptance: no answer changes. **Part B** merges them: answers change by design.
- Part A's outer half fits the week. Its inner half and all of Part B do not.
- Before any merge, the safety tests that only certain searches ask must be asked of every plan (section 3). Dropping them in a merge would make false GREENs.

### 1. The real order today

Outermost first. "Re-runs" names the level that is screened again.

| Level | Step | Line | Re-runs |
|---|---|---|---|
| **S** `screen_lot` | `townhouse_end_checked` (369) | 11229 | all of F, as townhouses |
| **F** `_finished` 11320 | 1. `drive_holds_kept` (373) around `court_setback_settled` | 9248, 11742 | G with the hold off; `spot_redrawn`; G with it on; then each other front |
| | 2. `drive_elsewhere.replaced` (318, 344, 355) | drive_elsewhere.py:420 | **F**, up to 4 ways |
| | 3. the same function with `all_holds.SEARCH` (325, 357) | all_holds.py:275 | **F**, up to 5 ways |
| | 4. `steps_elsewhere.opened` (338, coming) | branch | **F**, more ways |
| | 5. `front_max_held`, `planner_tie_noted` | 16785, 11584 | - |
| | 6. `each_reading.checked` (302b), GREEN only | each_reading.py:345 | **F**, once or twice per other reading |
| | 7. `stream_checked` (349) | 11126 | - |
| **G** inside F | `two_rows_checked` > `spared` > `turned_checked` > `court_spot_checked` | 12689, 6252, turned.py:129, court_spot.py:346 | H each; `turned` asks P first |
| **H** `_screen_lot_full` 11801 | `road_range_checked`, `street_side_drive_checked` | 12328, 12290 | W |
| | `strip_held_checked` | 11895 | H, up to 3 times |
| **W** `_screen_lot_whole` 11972 | `strip_alternates_off` second look | 11972 | W |
| | P + K, then `alley_next`, L court, `l_court_next` (4), parallel court | 12096, 7502, 12422, 12550 | P + K each |
| **K** `foundation_checked` 14184 | step rows read up to 4 ways; stair rooms (3 passes, 6 other fixes, near, slid) | 14466 | P per room |
| | `passing_plan.passing_spot`, `pdx_behind.placed` | passing_plan.py:268, pdx_behind.py:236 | P, up to 3 readings |
| | go-back looks: strip off, gap waits, door off, hose allowed, flatter off (370; 371 adds front-max and hose) | 14365-14443 | P + the rows and rooms again |
| **P** `_screen_lot_plain` 12786 | `narrow_lane_checked` > `side_door_checked` > `townhouse_checked` > `_screen_plat` | 12871, 12965, 11139, 13256 | P, forms or plat |
| | `_screen_plat`: easement (2 yards), depth, the lot's second reading | 13359, 13143 | O each |
| **O** `_screen_lot_once` 13451 | fit each front, rear and envelope reading; pick one; draw it | 13451 | - |
| | **18 movers**, in this order: `court_turned`, `front_max_checked`, `fire_checked`, `flatter_checked`, `front_max_placed`, `all_holds`, `doors_placed`, `court_end_placed`, `court_yard_placed`, `passing_plan`, `drive_elsewhere`, `pdx_behind`, `driveway_lot_line_placed`, `strip_drive_placed`, `frontage_placed`, `paving_placed`, `wall_openings_checked`, `porch_checked` | 13832-13936 | `restood` per spot |
| | re-measure (`moved_checked`, `kept_checked`, side maximum, drive setback) | 13943-13951 | - |
| | coarse-steep retry, `_bounded`, `strip_waived` (2), `stalls_assigned`, `single_house_checked` | 13956-14055 | O |
| | 42 end checks, `rear_court_checked` to `marks_checked` | 13985-14062 | - |

**The nesting is the cost.** Levels multiply: a townhouse form, inside a drive way, inside a doubtful-drive reading, inside a court-setback pass, inside a turned pass, each with its own stair rooms. A lot with a doubtful drive can be given 9 ways, up to 27 finished screens, before `each_reading` and the townhouse form. `Searches` (fit/searches.py) already hides much of this by answering repeated questions once per lot; that is why it is bearable.

### 2. How often each re-run fires

From trace records: 3,900 lots on rel27d (c54442ec) and 963 on rel29 (df7c4851). Both lists were picked to cover odd cases, so these are **not** county rates. "Kept" means kept at that point, not in the final answer. A dash means that search did not exist yet, or I could not read it from the trace.

| Search | rel27d asked / kept | rel29 asked / kept |
|---|---|---|
| Townhouse form (`townhouse_checked`) | 3,125 / 180 | 882 / 55 |
| Side doors | 1,287 / 415 | 362 / 207 |
| Stair rooms (`_foundation_one`) | 1,583 / - | 568 / - |
| Second look with whole yards (rows "none") | 809 / - | 421 / - |
| Turned round, first pass | 489 / 88 | 191 / 30 |
| L court | 332 / 71 | 41 / 15 |
| Parallel court | 323 / 52 | 37 / 8 |
| Two rows | 246 / 10 | 8 / 0 |
| Stalls assigned | 124 / 11 | 31 / 4 |
| Doors placed, court end placed | 200, 542 / - | 117, 154 / - |
| Passing spot | - | 71 / 8 |
| Go back: gap waits | - | 75 / - |
| Go back: door or hose | 31 / - | 31 / - |
| Go back: strip off | 12 / - | 4 / - |
| Drive elsewhere and all holds together | - | 39 / 27 |
| Court-setback, hold on | 47 / - | 42 / - |
| Spot redrawn | 17 / 1 | 19 / 0 |
| Other front named (court-setback) | 9 / 1 | 4 / 0 |
| Court spot | - | 7 / 4 |
| Behind the building (Gateway) | - | 1 / 1 |
| Street side without a drive; single-house yards; judged step rows | not counted | 0 each |

- The stair rooms and the second look at the yards fire most among the expensive ones, and each re-runs P.
- Several searches almost never win. That is not proof they can go: each was built for named lots. It does mean the panel hardly tests them.

### 3. The same job done in different ways

**A. "Stand the plan somewhere else."** 13 call sites of `stood_elsewhere`, plus four that list their own spots: `flatter`, `cap_layouts`, `pdx_behind` and the fire retry. Each asks only its own question of a spot, with its own cap: 4 spots screened for flatter ground, 6 by default, 20 for all holds, 6 behind the building; doors read at 24, 40, 60 or 80 spots. `all_holds` (325) is already the merged version: every spot question at once. It just runs only on YELLOW lots, after the others.

**B. "Go back to the plan I left."** Eight versions of one idea: a step changed the plan, a later check failed it, so screen again without the step. They are strip off, gap waits, door off, hose allowed, flatter off (370), `strip_alternates_off`, `drive_holds_kept` (373) and `spared`. 371 folds front-max and hose into 370's as `moved_plan`: one marker (`moved_by`) and one second look. **That is the pattern to extend.** It stops being needed at all once every plan is judged to the end before it is dropped.

**C. "Which way round, which street."** Other fronts are tried in `court_setback_settled`, `drive_elsewhere._ways` and `all_holds.ways`. Turning the building is in `turned_checked`, `all_holds.ways` and `fire_checked`. The lane's other flank is in `drive_elsewhere.mirrored`, called by two searches. No search tries every combination.

**D. "Read the lot both ways, keep the worse."** The doubtful private drive is handled four times: `_screen_plat` (lot.second), `passing_spot` (three readings), `drive_elsewhere._readings`, and `each_reading`. `_bounded`, `depth_checked`, `easement_checked` and `single_house_checked` are the same shape, and `each_reading` asks most of them again at the end.

**E. "Is the new plan better?"** I count over 20 acceptance tests. Most are one of three rules with small differences:
1. GREEN outright and nothing newly held: `passes_outright`, `gap_passes`, `drive_elsewhere.passes`, `all_holds.passes`, `pdx_behind.passes`, `spot_redraw_kept`, `court_spot.opens`.
2. Strictly better colour: `turned_kept`, `l_court_kept`, `parallel_court_kept`, `two_rows_kept`, `better_of`, `beside`, `_assigned_beats`.
3. No worse in anything: `flatter._no_worse`, `_still_passes`, `_no_worse_but_front`, `strip_alternate_kept`.

**F. End checks kept in two lists.** `_end_read` (11454) repeats by hand 23 of the 42 end checks, to pass over bad spots early. The full screen still asks all of them, so a missing one costs a lost spot, not a false GREEN. But nothing keeps the two lists in step.

**Safety tests that live inside a search.** These are the danger in any merge:

| Test | Asked only of | What it guards |
|---|---|---|
| `all_holds.walls_near` | plans from all holds | every street-facing wall within the front maximum. 374 finds 22 suspect GREENs elsewhere, about 18 clear |
| `turned.approach_held` | turned plans and court-spot plans | the ground the way in paves |
| `court_spot.sound` | court-spot and all-holds plans | the court clear of the whole front yard, and the drive's ground |
| `drive_elsewhere.clear_of_side` | mirrored plans | the lane on the lot and off the side line |
| `pdx_behind.ground_left` | Gateway plans | landscaping and open space left |

Either a test is right for every plan, and then plans that skip it may be false GREENs, or it is needed only because of how that search moves a plan. Each needs that answer before its search is merged.

### 4. The loop

```python
Spec(form, front, way_round, flank, court, lane, doors_side, strip, stair_room, step_rows, searches_off)
Try(name, applies(best, ledger), specs(best), ceiling, keep)

best = judge(lot, FIRST)
for t in TRIES:                       # one ordered list, data not code
    if not t.applies(best, ledger): continue
    for spec in t.specs(best):
        got = judge(lot, spec)        # place, measure, every check, the step cap, every reading
        ledger.add(t.name, spec, got.colour, got.holds)
        best = t.keep(best, got)
```

- `judge` has no search inside it except where the building stands, and one list of spot questions, cheapest first.
- `Spec` replaces the 23 context variables and the marks on the lot (`drive_try`, `flatter_ground`, `strip_drawn`...). It is also the memory key: the same spec is never judged twice on a lot.
- `ceiling` keeps today's limits in one visible place: side doors, road range, waived strip and `drive_holds_kept` may never give better than YELLOW.
- `applies` reads the recorded misses, never the displayed colour alone. This is what 298 A needed.
- The ledger is written beside the answers, like the trace. It is new proof: two versions must make the **same tries in the same order**, not just reach the same answer.

### 5. Order of work

Every step in Part A must leave all columns identical. One proof of the 2,000-lot panel is two pool turns of about 10 minutes, plus the queue.

**Before 01-11**
1. 338 and 371 merged or dropped, and the rel29 line live. Every search added after that changes this plan.
2. The panel rebuilt from a trace of the freeze commit, then `panel_proof.py X X`. No proof has been run on rel29 code yet.
3. More panel lots for the searches (section 6).

**Part A: same answers**

| Step | Change | Size | The panel must show |
|---|---|---|---|
| A1 | The ledger, recording only | small | columns identical; it becomes the baseline for A2-A6 |
| A2 | `Spec` in place of the 12 context variables in quadfit.py, one per commit; the 11 elsewhere after | medium | columns and ledger identical; two lots where each setting is on |
| A3 | The end checks as one list, used by the chain and by `_end_read` with its own subset named | small | same checks in the same order per lot |
| A4 | Level F as a `TRIES` list: townhouse end, drive holds, drive, all holds, steps, readings | medium | ledger identical; each try asked twice and kept twice |
| A5 | Levels G, H and W the same way | medium | as A4 |
| A6 | Level K: rooms, rows, passing spot, the go-back looks | **large** | as A4, on many stair-room lots |
| A7 | The five safety tests asked of every GREEN, **report only**, separate file | small | columns identical; the findings are read separately |
| A8 | Full traced sweep against the freeze commit | pool time | every column, every lot |

**Part B: answers change, one release each**

| Step | Merge | Expected direction | Read |
|---|---|---|---|
| B1 | A7's tests take effect | GREEN down | every fall |
| B2 | Judge to the end before dropping a plan; the eight go-back looks go | up | every new GREEN |
| B3 | One spot search asking all questions, on RED and YELLOW alike; the one-question movers go | up, a few down | every new GREEN, a sample of moved drawings |
| B4 | Fronts, way round and flank tried in one place, in every combination the code allows | up | every new GREEN |
| B5 | Readings asked once, inside `judge` | mostly down | every fall |
| B6 | The acceptance tests cut to the three rules | either | every move |

B1 must come before B3 and B4. B2 before B3, or the go-back looks will hide what B3 does.

**How much smaller?** Sixteen search modules hold about 5,600 lines (side_drive.py, 647 more, is geometry and stays), with more in quadfit.py. My guess is that Part B removes a third to a half. Part A removes little: it moves code. Nobody has measured this.

### 6. What the panel must prove, and does not yet

- **Rare searches.** Take two lots where each search is asked **and kept**, from the lanes' declared lists. Short today: two rows, spot redrawn, other front, behind the building, court spot, next L court, street side without a drive, single-house yards, judged step rows, and everything in 338 and 371.
- **Limits.** Changing the strip routes from 4 to 3 moved nothing on 1,906 lots, nor on 20 lots that run that step. Running a step is not the same as depending on it. For each cap in section 3A, find a lot where the cap decides the answer, or say in the hand-off that none is known.
- **Slow lots.** The panel leaves out lots over 160 s, and those are the ones with the deepest nesting. Only A8 covers them.
- **Tests that patch names.** 63 test files patch names on quadfit or screen. A moved function can leave a patch doing nothing while the test still passes. For each move, check that its tests fail when the function is broken.

### 7. Risks, worst first

1. **A safety test lost in a merge: a false GREEN.** Section 3's table is the checklist. No search is deleted until each of its tests is a check on every plan or is shown unnecessary in writing.
2. **Order.** Later movers can undo what earlier ones fixed, and some results pass upward through shared variables (`_ALLEY_TAKEN`, `_SIDE_COURT_SHORT`, `_L_TAKEN`, `_STREET_ENTRANCE_USED`). Part A must keep the order exactly, odd or not.
3. **"Same object" tests.** `_STRIP_READ` and others compare objects, not values. Copying a plan into a new record can change the answer. The panel should catch it; the cause will be hard to see.
4. **Time.** B3 and B4 try more plans. The lanes measured about 19 processor-hours for 369, 6 for 357 and 4 for 325 on a full scan of about 400. B2 and the memory by `Spec` should give time back, but that is unmeasured. Time B2 on the panel before starting B3.
5. **New lanes during the week.** One new search on a branch cut before A4 has to be rewritten, not merged.

### 8. What fits between 01-11 and 01-18

The first plan put a full sweep at roughly 31 pool hours, an estimate, and rel29 has added work since. A8 should therefore start by 01-16 to leave room for one fix and a re-run.

- **Should fit:** A1, A2 for quadfit.py's 12 variables, A3, A7, A8.
- **Likely:** A4. It has the clearest edges, and most of its searches are already separate modules.
- **Only if A4 is done by about 01-14:** A5.
- **Will not fit:** A6, the 11 context variables outside quadfit.py, and all of Part B. Also the first plan's per-lot cache and place config.

**Cut in this order:** A5, A4, A3. Do not cut A1, A7 or A8: the ledger and the sweep are what make later merges provable, and A7 is the step most likely to find wrong GREENs live today.

**If the week goes badly,** stopping after any step is safe, since each leaves a working screen with the same answers.

### 9. Not checked

- I read the code and the trace; I ran no lot for this plan. Sizes and the "fits" list are judgement, not measurement.
- Section 2's lists are picked lots, and rel29 has moved since that trace (df7c4851 to 6af2125e).
- 338 and 371 may change before they merge.
- I did not read `score/screen.py`'s own passes again, nor count how many live GREENs skip each safety test. A7 does that.
