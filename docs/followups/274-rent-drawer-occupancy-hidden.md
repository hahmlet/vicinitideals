# 274. Rent line drawer hides Occupancy for per-unit rent

[Copilot] -- found 2026-12-14 while writing the affordable-units E2E (FOLLOWUPS 273).

**What.** In app/templates/partials/model_builder_line_form.html (income stream form, ~L578-612) the `stabilized_occupancy_pct` input lives inside `#rev-flat-row`, which is hidden unless "Fixed Monthly (Flat)" is chosen. A per-unit rent line (the usual case) therefore shows no Occupancy field; its occupancy can only be set by the default (95) or other routes. The E2E helper `add_income_stream` (tests/e2e/seed.py) force-fills the hidden input, and on prod that run stored the rent as 160095 (rent "1600" + occupancy "95") -- check whether the browser typed into the wrong field or the handler concatenated.

**Change.** Move the Occupancy % field into a row that shows for both per-unit and flat streams (keep its name and default). Fix `add_income_stream` if needed so it fills visible inputs.

**Must not change.** The stream save handler's field names; existing streams' values.

**Test.** An E2E (tests/e2e) that adds a per-unit rent line with occupancy 90 through the drawer and reads back 90 and the typed rent; the existing builder E2Es stay green.
