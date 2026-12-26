# 403. The deal page's models table and the portfolio pages show one property's figures on a deal with several properties

**Tags:** [Claude] [finance]

**Status:** NEW 12-26.

Found while fixing 400 (deals list, commit 66c91ef94, live 12-26). The deals list now uses
`_deal_figures_by_scenario()` in app/api/routers/ui_deals_pipeline.py (combined levered IRR via
`rollup_irr`, summed NOI / equity / profit). The deal page's models table (`/deals/{id}`) and the
portfolio pages still read the scenario's one-row results link, so on a deal with several
properties they show whichever property's row comes first (NOI, IRR, equity). Fix the same way,
reusing that helper; integration test in tests/api/ with a two-property deal; extend the E2E.
Finance work: only when Steph names it.
