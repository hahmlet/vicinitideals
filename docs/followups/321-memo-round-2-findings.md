# 321. Real-OM round 2 (12-21): engine findings to verify and fix

**Status:** OPEN 12-21. Five real OMs (027 Driftwood Terrace Milwaukie, 094 Rivercrest Sheridan,
020 Churchill Village Eugene, 001 Roseland Portland, 086 Pembrook Salem) built through both agency
bond templates with the scratch memo runner (specs and reports in the session scratchpad
`memos/round2/`, not committed; OMs in data/om_corpus, never committed). In-place income and NOI
matched every OM. Findings, as the round-2 agent classified them (not yet verified):

- **P1 (engine, overstates NOI and loan size):** Eugene: the bond template's "no property tax"
  setting removes the tax from month 1 for all years although the Eugene exemption analysis says
  the exemption is NOT applied (109 units qualify only after rent cuts the cash flow never makes:
  2BR $1,507 -> $1,410, 3BR $1,700 -> $1,628, $108,123 a year). NOI ~$108k/yr high, ~$1.3M of
  extra senior bonds at 1.25x. The residential-rental tax check passes on notional set-aside units.
- **P2 (engine):** Portland: the program-end warning says "The program runs to June 2033: after that
  the model charges full property tax and lifts the rent caps", but the cash flow has no tax line in
  any year (~$57k/yr missing after 2033 and from the exit NOI).
- **S1 (engine?):** a loan payment is charged in the closing month (month 0, no income): the
  Operating Reserve held is short by exactly that payment, and year 1 pairs 11 months of NOI with 12
  payments (year-1 DSCR 1.45 vs 1.62 in year 2, in all five deals).
- **S2 (engine):** the hold runs 121 operating months; the sale month carries operations and a
  payment; a variable-rate deal buys a second 5-year rate cap at month 120 for one month
  (Driftwood 2 x $32,950, $17,848 back; Churchill second cap $174,300).
- **S3 (engine?):** total project cost includes the sale-month selling costs and leaves out the
  operating reserve deposit (Driftwood $5,285,433.53 vs uses $5,234,036); cap rate on cost low.
- **S4 (unsure, small):** month 1 already grown by one month of 3% (NOI ~0.25% above in-place).
- **S5 (unsure):** the operating reserve's "debt service" basis uses senior bond interest only,
  not the yearly fees or the taxable loan (Churchill $71,344/mo vs $87,880 paid).
- **S7 (template/wording):** outside Portland/Eugene (Milwaukie, Sheridan, Salem) the
  residential-rental tax check fails with the cryptic note "Not shown for: <name>."; a six-month tax
  escrow is raised and handed back at month 12 although no exemption is expected.
- **S8 (cosmetic):** a cash flow line is labelled "Debt Service (Stage 1A placeholder)".
- S6 (template, expected): default exit cap 5% is below going-in caps.
