# Viciniti Deals: what it needs to model Freddie Mac tax-exempt bond deals

Dec 17, 2026 · @Stephen Ketch

## Purpose and ground rules

Viciniti Deals can already rebuild an unrated 501(c)(3) bond quote (the DBC Finance CDCO run) to the dollar. To model a Freddie Mac credit-enhanced bond deal it needs about a dozen additions, mostly around how Freddie sizes and charges for the senior bonds and how the junior bonds get paid. This document is the outline. The agent that builds it works out the detail, checking each rule against the Freddie bible before coding it.

Scope:

- Freddie Mac Bond Credit Enhancement (BCE, Guide Ch. 28/28A) of qualified 501(c)(3) bonds, with a taxable piece. Acquisition deals first, then new construction or conversion through a forward commitment.
- Not 4% LIHTC or volume-cap bonds.
- Fannie Mae M.TEB should be able to reuse the same settings later, as a second lender program.

Ground rules for the build, carried over from Stephen’s direction on the DBC work (followup 250 in the Viciniti Deals repo):

- Build it generically. No deal-specific code, no CDCO-only types.
- Enhance existing pieces before adding new ones. Most of what Freddie needs is a setting on a loan, a reserve or a waterfall tier that already exists.
- Every new setting defaults to today’s behaviour, so no existing deal moves.
- Freddie’s numbers (fees, floors, ratios) are editable settings, never hard-coded. Many are not public and will come from the lender.
- Freddie publications govern Freddie questions and tax law governs tax questions, the same authority model as the Freddie bible. Conflicts get flagged, not resolved in code.
- Stephen’s standing modeling rulings still hold: property tax is carried at $0 for now in the deal models, and dates are adjustable.

## What Viciniti Deals already does

Viciniti Deals (viciniti.deals, repo hahmlet/vicinitideals) is Stephen’s self-hosted FastAPI + HTMX underwriting app. A deal has scenarios built from Uses, Sources (capital modules), income streams, expense lines and waterfall tiers. A pure-Python engine runs a monthly cash flow and exports to Excel. The December 2026 bond work (followup 250, slices A to G, all live) added most generic bond mechanics.

| Area | What exists today | Where it is documented |
| --- | --- | --- |
| Loan sizing | Gap-fill, DSCR-capped, and the lesser of gap, LTV and DSCR. Coverage can be tested in every loan year. Par rounds down to $5,000 | FINANCIAL\_MODEL 2.4, 2.7, 2.8, 2.8.1 |
| Bond payments | Separate interest and principal calendars, level or custom principal schedules, issue price below par (OID) | 2.12 |
| Linked issues | Several loans paid as one issue (Series A tax-exempt plus Series B taxable), payoff order | 2.14 |
| Reserves | Debt service reserve sized by months, largest annual payment, the tax-exempt lesser-of test, or a fixed amount. Interest reserve, operating reserve, capex reserve, reserve earnings | 2.12, 3 |
| Junior debt | Lien order and loans paid from a share of leftover cash, with unpaid interest building up | 2.13 |
| Tax-exempt limits | Percent caps on what a loan may fund (the 2% costs-of-issuance rule) | 2.15 |
| Bond cost | Arbitrage yield, TIC, all-in TIC, NIC, average life, duration | 2.16 |
| Property tax | Portland NPLTE affordable-unit selection with the RAMP water and sewer credit, per-deal toggle | 5.4 |
| Other | Multi-project deals with shared sources, bridge-to-perm refinance, balloon tracking, construction draws, equity waterfall and IRR | 2.9, 2.10, 7 |

What it does not have, from a quick search of the code: no Freddie or Fannie concepts, no annual fee charged on a loan balance, no replacement reserve deposit, no tax escrow, no mandatory tender, no rate cap, and no combined loan-to-value test across senior and junior debt. Validation today is the DBC quote rebuilt as one deal (tests/engines/test\_dbc\_rebuild.py).

## How a Freddie bond deal is shaped

In the four Freddie-enhanced 501(c)(3) deals found (2025 to 2026), Freddie stands behind only the senior bonds. Everything below the senior is paid from surplus cash under a separate indenture. Viciniti Deals has to model both halves: Freddie’s sizing of the senior, and the cash waterfall that feeds the juniors.

*Diagram: Freddie backs only the senior bonds; juniors wait for surplus cash (Freddie 501(c)(3) bond deal · closing stack and yearly payment order)*

The unrated DBC structure Viciniti Deals already rebuilds is one bond issue sized by the market. The Freddie structure adds a lender’s underwriting on top of the senior, plus a junior layer with its own rules.

## What Viciniti Deals needs, by area

Twelve areas, roughly in order of importance. Each says what to add, the Freddie or tax rule behind it, and the existing piece to extend. Section references (Guide 28.1(f) and so on) point to the Freddie Seller/Servicer Guide as summarized in the freddie-ce-bible folder of the fundingoregon repo.

### 1. Lender program settings

- **Needs:** a saved, editable lender program (org level) that a loan picks, holding Freddie’s terms: minimum coverage, maximum LTV, sizing rate add-ons, fee rates, underwriting floors, IO period, amortization, commitment term. Seed programs: Freddie BCE 501(c)(3) acquisition, Freddie Non-LIHTC Forward, Freddie NOAH Preservation (taxable, no bonds). Fannie M.TEB later.
- **Why:** every Freddie number below is a lender term that changes by deal and quote. Keeping them in one place lets a deal swap Freddie for Fannie or a bank in one click.
- **Builds on:** the org-level rule sets built for the Portland NPLTE work (followup 273) and the per-loan `source` settings.

### 2. Lender-underwritten NOI (a second NOI)

- **Needs:** an underwriting NOI per loan, computed from the pro forma NOI with the lender’s adjustments, used only for sizing. The cash flow keeps using the pro forma NOI. Adjustments to support: vacancy floor (Guide 19.2(a)(2): at least 5%), management fee floor, replacement reserve deducted per unit per year, in-place or T-12 income for acquisitions, and property tax at the full assessed amount unless the abatement qualifies under Guide 8.19.
- **Why:** Freddie sizes on its own NOI, not the sponsor’s. On the CDCO deals this gap moves the senior loan by millions.
- **Builds on:** the affordable-unit overlay pattern (5.4) and the debt-free NOI projection in 2.8.1. Show a side-by-side bridge from pro forma NOI to underwriting NOI.

### 3. Freddie senior sizing

- **Needs:** size the senior to the lesser of (a) coverage at the minimum DCR (1.25x in the non-LIHTC BCE term sheet), (b) LTV on value, and (c) the gap. Value is the lesser of appraised value and total acquisition cost (Guide 10.18). The coverage test uses a sizing rate (bond rate plus all annual Freddie and bond fees) and the amortizing payment even during an IO period. For 501(c)(3) bonds there is no cap-rate or value adjustment (28.1(f)). Allow a typed appraised value to override cap-rate value.
- **Why:** these are the tests the Freddie lender will run. Today’s sizer uses the coupon rate and cap-rate value only.
- **Builds on:** `dual_constraint` sizing and the every-year coverage test (2.8, 2.8.1).

### 4. Annual fees charged on the loan balance

- **Needs:** a fee type attached to a loan, as a percent of outstanding principal (or of original par), on the loan’s payment calendar: Freddie credit enhancement fee, servicing fee, trustee fee, issuer annual fee, rebate analyst. Each fee says whether it counts in coverage (Freddie counts its own fees) and where it sits in the waterfall.
- **Why:** Freddie fee rates are not in the official statements. The only public data point is about 0.67% a year combined guaranty plus servicing (NYC HDC, 2024). The fees decide coverage, so the senior cannot be sized without them.
- **Builds on:** loan payment calendars (2.12) and the loan cost summary (2.16), which should report an all-in rate including these fees.

### 5. Bond term shape: Freddie commitment shorter than the bonds

- **Needs:** senior bonds that are interest-only for about 7 to 7.5 years and then pay a light sinking fund on a 30 to 35-year schedule, with Freddie’s commitment ending at year 10 (or 10 to 30). At the end of the commitment the bonds face a mandatory tender: model it as a balloon with a refinance test (can the property refinance the balance at full taxes and a stressed rate?).
- **Why:** all four Freddie 501(c)(3) precedents use a 10-year commitment, either a 10-year bond or a long bond with a year-10 mandatory tender.
- **Builds on:** balloon tracking and refinance events (2.9, 2.10, 6.5). The refinance test is a new output.

### 6. Taxable piece and the 25% limit

- **Needs:** a small taxable Freddie conventional loan from the servicer (or a taxable bond series) that pays the costs tax-exempt money cannot pay. Check that the taxable share of the combination stays at or under 25% (28.1(e)).
- **Why:** every precedent has one. It carries financing costs over the 2% limit and any other bad costs.
- **Builds on:** linked issues (2.14), source-use eligibility routing (2.11) and percent caps (2.15).

### 7. Junior bonds under a separate indenture

- **Needs:** junior Class A bonds (secured, subordinate) paid from 75% of surplus cash, with their own one-year debt service reserve and an operating reserve. Junior Class B bonds (unsecured) issued in kind to a sponsor affiliate for purchase rights, with no cash proceeds, accruing until paid. A surplus-cash definition that matches the senior documents: cash left after senior debt service, Freddie fees, replacement reserve and required deposits. Freddie’s subordinate debt rules (28.2(e)) as checks: hard or soft, subordination, and combined LTV up to 100% for nonprofit or governmental hard sub debt.
- **Why:** this is where the precedent deals put 33 to 41% of total bonds, and where OCCI’s possible role as an aggregator junior lender would sit.
- **Builds on:** loans paid from leftover cash with a share percent (2.13), reserve settings (3), and the waterfall tiers.

### 8. Freddie escrows and reserves

- **Needs:** a replacement reserve deposit per unit per month, below NOI and ahead of surplus cash, with an initial deposit for repairs. A tax escrow for a property tax exemption that is pending at closing: funded at close (precedents held 3 to 8 months of taxes, $50k to $1.0M), released when the exemption arrives, with a partial prepayment if it is not obtained within 12 months. Insurance escrow and a repair or completion escrow as optional lines.
- **Why:** all four Freddie precedents closed with the exemption still pending and covered it with a funded tax escrow. Freddie also deducts replacement reserves when it sizes.
- **Builds on:** the reserve framework (section 3 of FINANCIAL\_MODEL) and the NPLTE exemption start dates (5.4).

### 9. Sponsor fees in the bond structure

- **Needs:** a cash closing fee paid from sources (precedents: 1.6 to 2.0% of total sources), an annual administration fee paid after junior Class A from surplus cash and growing 3% a year (precedents: $55k to $275k), and property management as an operating expense. Flag fees paid to the borrower’s own affiliate as related-party items for bond counsel.
- **Why:** Stephen’s question on every deal is what the sponsor earns at close and each year.
- **Builds on:** developer fee and its caps per source, the asset management fee, and waterfall tiers. Known gap to fix along the way: the waterfall takes the asset management fee before debt tiers and the levered series does not.

### 10. Forward commitment and construction

- **Needs:** bonds that stay outstanding while the credit enhancer changes. During construction a bank letter of credit backs the bonds (LC fee); at conversion Freddie replaces it (Freddie fees from then on). Conversion conditions: completion, about 90% occupancy, coverage at the Freddie test, and a paydown of the bonds if NOI falls short. Non-LIHTC Forward terms: unfunded, up to 48 months, 1.25x, 80% LTV.
- **Why:** the Tower conversion and P4 new construction cannot go into Freddie on day one.
- **Builds on:** phases, construction draws and the bridge-to-perm refinance (2.10). The new piece is one loan with an enhancer change at a milestone instead of two loans.

### 11. Several properties in one bond issue

- **Needs:** one senior issue sized as the sum of each property’s own Freddie test, with a property able to join later (for example after conversion). Junior bonds pooled across properties.
- **Why:** the CDCO Bond 1 deal combines four or five buildings with different timing and tax status.
- **Builds on:** the multi-project engine and shared sources.

### 12. Tax-exempt checks and variable rate (lower priority)

- **Needs:** flags, not hard stops, for the 501(c)(3) rules bond counsel tests: the 2% costs-of-issuance cap (exists), the 95% good-use test, the 142(d) set-aside used to meet 145(d) for residential rental, reserve size limits (exist), and an arbitrage yield cap on reserve earnings (not built in slice G). Variable-rate bonds with a required interest rate cap: index plus spread, cap purchase cost, and a cap replacement escrow.
- **Why:** the precedents are fixed rate, so variable rate can wait. The tax checks keep a model from showing a structure counsel will reject.
- **Builds on:** fund caps (2.15), loan cost (2.16), the affordable overlay for set-aside units. Rules are summarized in freddie-ce-bible/04-501c3-tax-rules.md.

## Outputs to add

- **Freddie sizing summary:** pro forma NOI to underwriting NOI bridge, the loan each test allows (DCR, LTV, gap), which one binds, and the sizing rate used.
- **Bond sources and uses:** par, OID or premium, costs of issuance against the 2% cap, reserves and escrows, taxable share against the 25% cap.
- **Bond structure table:** senior, taxable, junior Class A and Class B, with amounts, rates, terms and share of total.
- **Coverage table by year:** senior only and all debt, the binding year in bold.
- **Surplus cash waterfall:** senior debt service and fees, replacement reserve, junior Class A, admin fee, Class B, sponsor.
- **10-year illustration** in the format of the official statements, plus the year-10 refinance test.
- **Sponsor earnings:** cash at close and each year, by source.

## Numbers that are not public

Build these as editable inputs with placeholder defaults and a visible “placeholder” marker until a Freddie lender confirms them. The open lender questions are logged in freddie-ce-bible/08-flags.md.

- Freddie credit enhancement and servicing fee rates (placeholder about 0.67% a year combined).
- Management fee floor and replacement reserve per unit.
- The sizing-rate stress, if any, above the bond rate.
- Whether Freddie gives any credit for a pending or annually renewed exemption (Guide 8.19 leaves it to Freddie’s discretion).
- BCE loan documents, which are not public and come through Freddie’s counsel.

## How to check the build

1. **Precedent rebuild:** rebuild one of the four Freddie 501(c)(3) official statements as a deal (4252 Crenshaw, Evergreen Heights, Elliot Baymeadows, or Paddock Club and Fairways). Match the bond amounts, the senior share (59 to 67% of total bonds), the IO period and sinking fund, the tax escrow, and the surplus cash split. Details are in freddie-ce-bible/10-official-statements.md.
2. **CDCO deal:** rebuild the working structure in freddie-ce-bible/11-cdco-v6-financing-sketch.md (senior about $9.5M on the Alcoves, Tower forward about $4.35M, junior about $4.0M) and the v6 plus P4 case in 12-cdco-v6-plus-p4.md.
3. **No regressions:** the DBC rebuild test and every existing engine test stay green, and existing deals recompute unchanged.

## Suggested build order

One slice per branch, the same way followup 250 was built:

1. Lender program settings and the underwriting NOI (areas 1 and 2).
2. Annual fees on the loan balance (area 4).
3. Freddie senior sizing (area 3).
4. Replacement reserve and tax escrow (area 8).
5. Junior Class A and B, surplus cash definition, admin fee tier (areas 7 and 9).
6. Taxable piece and the 25% check (area 6).
7. Commitment term, mandatory tender and refinance test (area 5).
8. Outputs and the precedent rebuild.
9. Forward commitment with the enhancer change, and pooled properties (areas 10 and 11).
10. Tax-exempt flags and variable rate (area 12).

## Sources

- Viciniti Deals repo (hahmlet/vicinitideals): docs/PROJECT\_OVERVIEW.md, docs/FINANCIAL\_MODEL.md sections 2 to 5, docs/followups/250-bond-mechanics-gaps.md, docs/followups/273-affordable-units-tax-exemption.md.
- Freddie bible (hahmlet/fundingoregon, folder freddie-ce-bible/, copy in the project files): 01-products.md, 02-bce-rules.md, 04-501c3-tax-rules.md, 05-template-structure.md, 06-precedents.md, 08-flags.md, 10-official-statements.md, 11-cdco-v6-financing-sketch.md, 12-cdco-v6-plus-p4.md.
