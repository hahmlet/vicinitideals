# 644. Oregon City: a lane shared by two or more homes is not counted as a side street

Found 2026-12-30 (rel42 batch 8 part S). `side_lanes.jsonl` covers almost no Oregon City lots, because `window_rules.yaml` gives the city no window rule. A shared lane along a side line then never makes the lot a corner lot, though the city's file says private drives are streets.

- Wrong green: 160 Barker Rd (32E06BB03001), building 8.6 ft from the lane, corner side yard 10 ft (Table 17.08.040). Hold asked for rel42.
- 25 of the 191 live Oregon City greens have a mapped drive or side-by-side strips along a side or rear line; being read (`../vicinitideals-worktrees/rel42.reading/lanes-oc-644.csv`). List made by /root/rel42S8/rd4.py on 137.
- To do: read lanes for every city whose code counts private drives as streets, window rule or not; check which other cities have the gap.
- A drive serving one home is no street (Steph).

Aside: Glenview Ct, no address (32E08DB04401) shows $16,618 a home and is a real empty lot, but the county value looks far too low (636).
