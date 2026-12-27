# 404. On a deal with several properties, a source sized as a share of total cost is sized off one property's cost

**Tags:** [Claude] [finance]

**Status:** NEW 12-26.

Found while fixing 403 (ec4e26b77, live 12-26). app/engines/waterfall.py line ~190 calls
`_resolve_total_project_cost(deal_model.operational_outputs, cash_flows)`; `operational_outputs` is the
scenario's one-row (uselist=False) link, so on a deal with several properties it is whichever
property's results row loads first. `_resolve_commitment` uses that figure for any capital source with
`pct_of_total_cost` (line ~1444). Every other reader of the link outside the engine was moved to
app/services/deal_figures.py in 403. Fix: total the properties' total_project_cost (as
`rollup_summary` does) or the cash-flow fallback across properties; engine unit test in tests/engines/
with a two-property deal and a %-of-cost source. Check the eager-load at ~1144 and the stale docstring
at ~1185. Then the one-row link has no reader left and can be retired. Engine change: its own commit.
Finance work: only when Steph names it.
