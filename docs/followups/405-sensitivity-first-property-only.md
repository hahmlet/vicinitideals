# 405. Sensitivity runs on a deal with several properties flex and report only the first property

**Tags:** [Claude] [finance]

**Status:** NEW 12-27, Someday. Production has 0 rows in `sensitivities` (checked 12-27), and 5 deals have
more than one property.

Found while fixing 404 (32d077660, live 12-27). app/tasks/scenario.py: `_apply_scenario_override` changes
the oldest property's inputs, and `_load_operational_outputs` (~line 442) reads the oldest property's
results row, so on a multi-property deal a sensitivity sweep moves one property and reports one
property's IRR / cost / NOI. Likely fix: flex the variable on every property and report deal-level
figures from app/services/deal_figures.py (combined IRR via rollup_irr). Decide with Steph only if
sensitivity starts being used. After 404 nothing in app/ reads the one-row `Scenario.operational_outputs`
link; it can be retired in the same pass.
