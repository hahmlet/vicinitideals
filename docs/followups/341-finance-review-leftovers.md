# 341 — Finance review leftovers (12-23)

[Claude] Three small finance items from the 12-23 release review and fixes; no Steph decision needed.

1. **Reserve earnings cap uses the wrong loans' yield** (review, plausible): `_reserve_earnings_yield_cap` (app/engines/cashflow.py, near the reserve-earnings code from 629e99772) falls back to every loan's yield when no tax-exempt loan has a yield yet, not only when no loan is marked tax-exempt as its docstring says. A tax-exempt loan whose loan-cost summary is missing would be capped by the taxable loans' yield. Prove with a test, then fix.
2. **Multi-property asset management fee mismatch** (review, plausible): the levered series takes each property's own fee percent (underwriting_rollup.py `am_fee_pct` per project) but the waterfall (waterfall.py ~186-191) applies the first property's percent to every row. Prove with a two-property test with different percents; make both use per-property.
3. **Lease-up reserve warning on stacked construction deals** (bond-drawsched, 6b326a7da): the draw-schedule panel may show a red reserve warning during lease-up because it counts the operating reserve as money spent (bank balance reads $0 against a floor, e.g. $167,963 on the new-construction bond template). Pre-existing, hidden before by the inflated draws; Calculate's results are unaffected. Make the panel treat the reserve as held cash.
4. (trivial) `scripts/om_county_facts_backfill.py` needs `PYTHONPATH=/app` in the api container; make it self-locating like other scripts.
