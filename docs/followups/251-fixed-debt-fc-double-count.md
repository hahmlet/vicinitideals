# 251. Possible double count of a pre-sized loan's finance costs in the gap-fill

[Claude] -- finance; found 2026-12-08 while building FOLLOWUPS 250 A. NOT confirmed by a test yet.

**What.** In `_auto_size_debt_modules` (app/engines/cashflow.py, the "Total Finance
Costs (one row per DEBT CapitalModule)" block), `total_uses` starts as the sum of all
non-balance-only Use lines -- which on a 2nd+ compute already includes each loan's
auto "{label} — Total Finance Costs" row. For AUTO-sized modules the loop subtracts
that row back out before folding the % into the divisor. For a PRE-SIZED (fixed,
amount > 0, not auto) debt module it does not subtract, then adds `P × pct` again
("Fixed modules re-add the correct amount below from known principal"). Reading the
code, the fixed loan's finance cost is counted twice in `total_uses`, so the auto
gap-fill loan would be oversized by that amount (a Sources surplus) whenever a deal
has both a pre-sized debt and an auto-sized debt on the multi-debt path.

**Next step.** Write the integration test first (seed a fixed debt with amount > 0 +
an auto perm, debt_types=["permanent_debt"], compute twice, assert Sources = Uses and
the perm amount is stable between passes). Only fix if it fails: subtract the prior
auto-FC row for fixed modules too. The OID rows added in 250 A already subtract for
both (see `_is_oid_row`).
