# Known issues and open items

Agent-facing list of accepted limitations and deferred fixes. Human-action
items live in [HUMAN_TODO.md](HUMAN_TODO.md).

1. **X-Forwarded-For shows `192.168.1.1`**: UniFi SNAT on port forwards. The
   rate limiter buckets on the proxy IP (global). The per-email limit still
   works. Accepted as-is.

2. **Organization management**: no org creation UI or invite flow yet. The
   first registered user auto-creates "Default Organization".

3. **`docs/FINANCIAL_MODEL.md`** needs an update for per-loan
   `_loan_pre_op_months`, trigger-chain requirements, and the
   `_PERIOD_TYPE_RANK` windowing logic.

4. **Listing jurisdiction data inaccurate**: scraped `city` values from listing
   sources (Crexi/LoopNet) often use the metro name instead of the actual
   jurisdiction (e.g. Gresham listings tagged "Portland"). Fix: add a
   `jurisdiction` column to `scraped_listings`, backfill via nearest-parcel
   lookup using lat/lng against parcels with known jurisdictions, update the
   scraper pipeline to assign jurisdiction on ingest.

5. **Concurrent `compute_cash_flows` on one scenario is a race, and only the
   slider path is guarded.** The engine clears a scenario's cash flows, line
   items, draw events and outputs and writes them again, so two computes of the
   same scenario running together interleave four delete-then-insert passes.
   The first symptom is a unique violation on
   `uq_operational_outputs_scenario_project`. `POST /models/{id}/sliders` now
   takes a transaction-scoped advisory lock (`_compute_lock_key`) because a
   fast slider drag is the one path known to fire twice in a second; found
   2026-09-04 by the concurrency test in `tests/api/test_gap_adjustment_sliders.py`
   once it was given a session per request. The same pattern is unguarded at
   `models.py:722`, `models.py:918` and `app/tasks/scenario.py:321`. Left alone
   deliberately — the money-model side is not open for opportunistic fixes.

6. **`tests/e2e/test_underwriting_flow.py::test_compute_on_underwriting_clears_stale_dots`
   failed once in CI on a commit that touched no `app/` code** (9522942d,
   2026-09-19, "Staleness dots should be cleared after compute", 1 dot
   left; run 35471990317). The same test passed on the next two commits
   (417d66da, fcea6d57) with identical `app/`, so it is read as a timing
   flake in the finance stack's E2E, not a regression. Finance is off
   limits to FLATS work; if it fails again on a commit that does not touch
   `app/`, the E2E runbook (`docs/Troubleshooting/e2e-failed-test.md`)
   applies -- assert on a value the old DOM cannot have, not on a count
   that the compute may not have repainted yet. Second occurrence
   2026-09-27 on 442ad207 (a FLATS lot-page fix; no finance code), run
   36334441978 -- passed on a rerun of the failed job. Two flakes in eight
   days: worth the runbook fix next time finance work is in hand. Third
   2026-10-10 on 7f68b122 (FLATS splice code only), run 38024169788; the
   next commit's full gate (6a494d23, same `app/`) passed. Third
   2026-10-06 on 972caa17 (FLATS street class; no `app/` code), run
   37417471605 [new_construction] -- passed on a rerun of the failed job.
   Third occurrence 2026-10-05 on 6b924963 (FLATS street class; no
   finance code), run 37300130719 -- passed on a rerun of the failed job.

7. **`tests/e2e/test_phase_b_debt.py::test_phase_b_debt[chromium-ir_12mo]`
   failed once in CI on a commit that touched only `Lot Analysis/` and
   docs** (d4b9a442, 2026-09-20, "Balance check failed: P=451613 !=
   base=600000 + amt=31612.9 (construction module persisted
   ltv_pct=70.0)"; run 35481057327). The test's own history is timing
   (9bab86df "pin carry-math loan LTV via API to decouple from wizard
   timing"), and nothing in the commit reaches `app/`. Read as the second
   finance-E2E flake on a FLATS-only commit (see 6); it is confirmed a
   flake when the next commit's CI passes with identical `app/`, and a
   real finance item for a finance agent if it fails twice in a row.
   **Confirmed a flake 2026-09-20:** d5181f1a (identical `app/`) passed the
   full gate, run 35489425771. Third time 2026-10-02, the `ci_12mo` case
   (P=452728, same ltv_pct=70.0 message) on 77c99822 -- a FLATS normalize
   rule and quadfit common, no `app/` -- run 36985525615; the next commit
   with identical `app/` (d8d4a439) passed the full gate.

8. **FLATS net land area: areas deliberately left unmeasured.** The shipped
   net-area work (d8d4a439, 995f0007; 183 values) measures the lot's net area
   where the code subtracts something countable. These deductions are not
   measured, so the lot keeps the cautious answer (`may_less` / `assumed_none`,
   never a false GREEN). No work is owed; each is a data task if it is ever wanted.
   - **Floodplain area.** Only a yes/no reaches FLATS. quadfit holds
     `ovl_<key>_sqft` overlay areas, but they are not bridged into FLATS.
   - **Resource-overlay area.** quadfit holds it for Happy Valley, Milwaukie,
     Hillsboro and Beaverton (Metro proxy). Nothing is held for Cornelius.
   - **Landslide-area slopes.** Declined (ruling `2026-10-05-landslide-slopes-declined`).
   - **Gresham 3.0100** has two lists; its maximum density outside the LDR group
     is gross by the code's own words, so those lots stay `may_less`.
   - **Tigard** MU-CBD's 25 and 50 per acre are not stated as net in 18.650, so
     no net reading (no false GREEN). Tigard's FAR is net, but no FAR is encoded.
   - **Floors and county maxima stay gross** by 300-2.8's own words.
   Rulings on the rest: `2026-10-02-existing-lot-dedicates-nothing`,
   `2026-10-02-minimum-density-a-flag`, `2026-10-02-beaverton-common-driveway`
   (register: `flats/config/rulings.yaml`).
