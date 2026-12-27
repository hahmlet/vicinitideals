# Vicinitideals Financial Model — Math, Assumptions, and Justification

**Purpose.** This document is the source of truth for every formula the cashflow and waterfall engines use. If someone asks "what is this math based on?", the answer lives here. Each section gives:

1. The variable-form formula (as it appears in code)
2. A plain-English translation using CRE conventions
3. Why we chose that formulation over alternatives
4. The specific file/line reference in the codebase

**Scope.** Sources, Uses, Revenue, OpEx, Reserves, Period Cash Flow, Debt Service, Waterfall, Profit Metrics (IRR/MOIC/Cash-on-Cash). The schema is defined in `app/models/*.py`; the math lives in `app/engines/cashflow.py` and `app/engines/waterfall.py`.

**Formula-driven in the Excel export (2026-05-22, plan
[investor-excel-formula-conversion.md](feature-plans/investor-excel-formula-conversion.md)).**
The investor workbook ships these cells as live Excel formulas
referencing the Assumptions / Cash Flow / Pro Forma cells instead of
engine-computed scalars — an LP edit propagates on workbook recalc:

- Sources & Uses: Project Total Uses, Category Subtotals, Total Uses,
  Total Sources, Sources Gap, Implied Equity Required.
- Cover: Total Uses and Total Sources headline values (cross-sheet
  references to S&U totals).
- Underwriting Pro Forma: Effective Gross Income, NOI (sum/diff of
  same-sheet rows).
- Underwriting Cash Flow: Levered Cash Flow, Unlevered Cash Flow,
  DSCR (annual), Cumulative Cash Flow.
- Investor Returns: Return ($) per CapitalModule, Combined Levered
  IRR (scenario) — `=IFERROR(XIRR(r_uw_cf_monthly_levered,r_uw_cf_monthly_dates),<engine>)`
  (monthly, like the site; Steph 2026-12-21, Appendix F.1.1).
- Debt Schedule: Loan Summary Annual P&I for `pi` carry-type rows
  (`PMT(rate/12, amort*12, -principal) * 12`).

Everything else — NOI per year, OpEx, Debt Service, Equity Multiple,
sensitivity grid, waterfall tier accruals — stays engine-computed for
now. The remaining conversion work is enumerated in the plan doc
under "Out of plan-scope but follow-up candidates."

**Conventions used throughout.**
- `TPC` = Total Project Cost (all non-exit, non-balance-only Use lines)
- `P` = principal of a sized loan
- `f_c` = construction interest factor (fraction of principal consumed by construction-period interest)
- `f_m` = monthly P&I payment factor (standard amortization)
- `L` = lease_up_months
- `R` = operation_reserve_months
- `N` = number of months in a loan's active phase (for carry calculations)
- `NOI` = Net Operating Income (annual unless specified)
- `DS` = Debt Service
- `EGI` = Effective Gross Income (gross revenue − vacancy loss)
- `DSCR` = NOI / DS

**Tagged metric headers — audience tagging convention.** Headers throughout this
doc follow one of two shapes:

1. **Tagged metric header.** A `##` or `###` header that ends with a bracketed
   audience list, e.g. `### DSCR [investor, lender, app]`. These are
   machine-parsed by [`app/exporters/_doc_validator.py`](../app/exporters/_doc_validator.py)
   and drive the **Glossary** sheet of the investor Excel export — so any
   metric tagged `investor` automatically surfaces in the workbook the LP
   receives. Body convention: `**Definition.**`, `**Calculation.**` (often a
   code block), `**Engine source.**`, `**Notes / edge cases.**` paragraphs.
2. **Untagged structural header.** A `##` or `###` header without brackets
   (most of the existing section/sub-section headers in this doc, e.g.
   `## 2. Sources / Debt Sizing`). These describe processes or methodology
   and are **not** treated as metrics. The validator skips them.

**Audience tags** (one or more, comma-separated):

- `investor` — appears in the LP-facing Investor Excel export
- `lender` — lender-facing metric (DSCR, LTV, debt yield, balloon, prepay)
- `app` — surfaces in the web UI (status pills, tooltips, KPI cards, modals)
- `internal` — engine implementation detail; never user-facing

Most metrics will be `[investor, lender, app]` (the LP package + the lender
package + the app UI all want it). LP-only metrics drop `lender` (e.g. promote,
catchup); lender-only metrics drop `investor` (e.g. debt yield, balloon).
Process headers (auto-sizing internals, fix-point iteration, refi math)
deliberately carry no tag.

### Multi-project engine (Phase 2, merged 2026-04-21) — math unchanged per project

Migrations `0048` (junction + anchors), `0050` (`project_id` on cashflow output tables), and `0051` (UNIQUE swap) let one Scenario compute N Projects' cashflows independently. The engine loops per project; each project reads its own UseLines, IncomeStreams, OpEx, OperationalInputs, Milestones, and a junction-filtered view of CapitalModules. Output rows (CashFlow, CashFlowLineItem, OperationalOutputs) carry `project_id`. The `app/engines/underwriting_rollup.py` module aggregates across projects for Scenario-level display.

**None of the formulas in this document changed.** Every per-project computation runs the same math as pre-Phase-2: same TPC, same auto-sizing, same carry types, same DSCR convergence, same XIRR, same waterfall. Validated byte-identical against 5 baseline prod scenarios (`tests/phase2_baseline/*.json`).

### Shared Sources — independent sizing, grouped display

A **shared Source** is one `CapitalModule` (one contract identity — one lender, one rate, one carry_type, one exit vehicle) attached to multiple Projects via `capital_module_projects` junction rows. Product decision (2026-04-21): each project sizes its own share against its own numbers. No cross-project constraint pooling.

**Per-project amount read path (Phase 2c1, 2026-04-22):** the engine now reads `junction.amount` per project rather than the scenario-aggregate `module.source.amount`. `_per_project_capital_modules` overlays the junction's amount and `auto_size` flag onto the in-memory module at load time. `_sync_junction_amounts_after_compute` writes the auto-sized amount back to the active project's junction row after auto-sizing completes, so the Coverage modal reflects the computed amount on the next render. Single-project scenarios are byte-identical because the Phase 1 backfill made `junction.amount == module.source.amount`; the overlay early-returns on the match check.

- **Per-project sizing**: Project A's share of Source-1 is sized on A's DSCR / LTV / gap-fill against A's uses. Project B's share is sized on B's. Total principal on the loan = Σ per-project principals.
- **Per-project carry / IR / CI**: each project's `Interest Reserve` / `Capitalized Construction Interest` / `Acquisition Interest` UseLine is sized on that project's own uses × carry factor, where the carry factor's `N` comes from the module's active window (which in turn is bounded by the exit vehicle). Since a shared Source has one exit vehicle, `N` is the same across covering projects.
- **Draw cadence**: at the engine's month-level resolution, joint cadence (one requisition on the 1st) and independent cadence (each project draws on its own schedule) produce identical numbers, because the cadence factor `(N+1)/2` (interest_reserve) or `N` (capitalized_interest) is calendar-month-integer-based. Day-level divergence (Project A draws on day 1, Project B draws on day 15 and pays 2 extra weeks of carry) is not representable at month resolution. Phase 2f joint-cadence code is deferred until day-level modeling lands.
- **Underwriting-level DSCR / LTV on a shared Source**: informational notification only. No feedback into sizing.
- **Rollup display**: `rollup_sources` returns one row per CapitalModule with `total_principal = Σ junction.amount`, `covered_project_ids`, and `is_shared: bool`. The UI draws a "covers: P1, P2" chip on shared rows.

**Per-project DSCR and IRR are computed from each project's own cashflow rows.** The cashflow engine writes per-project `OperationalOutputs.dscr` (NOI ÷ annual DS using junction-overlaid principal) and per-project unlevered IRR during its per-project loop. The waterfall engine's `_apply_levered_metrics` recomputes DSCR + levered IRR for the **default project only** (`outputs.project_id = oldest project`); for non-default projects the cashflow engine's values are authoritative. **The waterfall engine does not overwrite `cash_flow.debt_service`, `net_cash_flow`, or `cumulative_cash_flow` for any deal** (single- or multi-project). The cashflow engine is the sole writer of those columns. `_apply_levered_metrics` reads `net_cash_flow` to build `levered_cashflows` for XIRR, then recomputes DSCR using the cashflow engine's `debt_service` values. This applies uniformly — `WaterfallResult.cash_distributed` for the `debt_service` tier is a residual NCF allocation (what's left after DS is already deducted), not the PMT obligation.

**Synthetic Owner Equity is per-project.** `_ensure_equity_and_tiers` walks every project on the scenario, joins through `capital_module_projects` to find which projects already have an equity module attached, and creates a synthetic `Owner Equity` (common_equity, $0, residual interest) for each project that lacks one — with a junction row tying the synthetic to that specific project. The default for new equity is per-project, not shared; users opt into sharing via the Add Project drawer's share-source checkbox. Single-project scenarios are unchanged: if the lone project has no equity, one is created and attached.

### Underwriting rollup CF display — NOI-focused (Phase 3a)

The Underwriting tab's Combined Cashflow table shows only **NOI / Debt Service / Net CF** — no Revenue, EGI, or OpEx columns. Reason: only these three fields sum meaningfully when projects are in different income modes.

| Field | NOI-mode contribution | Rev/OpEx-mode contribution | Summable across modes? |
|---|---|---|---|
| NOI | stabilized NOI input | revenue − opex | ✅ always |
| Debt Service | ✅ | ✅ | ✅ always |
| Net CF | ✅ | ✅ | ✅ always |
| Revenue / EGI | == NOI (by construction) | revenue − vacancy | ⚠️ inflates combined total for mixed |
| OpEx | $0 (no breakout) | actual opex | ⚠️ under-reports combined total for mixed |

Today `income_mode` is a scenario-level setting (one value per Scenario, applied to every Project). The "mixed mode across projects" case is not yet possible in prod — but the NOI-focused rollup is the right design regardless, because:

- All-NOI scenarios: showing Revenue/OpEx $0 alongside NOI is just noise.
- All-Rev/OpEx scenarios: the detail is still available per-project on the Cashflow module panel; the Underwriting tab is a lender-summary view, not a line-level projection.
- Mixed scenarios (future, when `income_mode` might become per-project): NOI / DS / Net CF are the only columns that stay honest.

The per-project Cashflow module panel shows a purple "Mode: NOI" chip in its header when that scenario is in NOI mode, so operators looking for missing Revenue/OpEx rows see the reason immediately.

### Cross-project compute order

`app/engines/anchor_resolver.py` orders projects via Kahn topological sort over `project_anchors` rows (anchored project runs after its parent). Cycles raise `AnchorCycleError`. Zero-anchor scenarios fall through to `sorted(created_at)` — byte-identical to pre-Phase-2 ordering.

### Anchor-driven date resolution (Phase 2d1, 2026-04-23)

`resolve_project_start_dates(scenario, session) -> dict[project_id, date]` walks the anchor chain in topological order. For each anchored project:

1. Look up the pivot: `anchor_milestone_id` on the parent project (or the parent's earliest milestone by `sequence_order` if `anchor_milestone_id` is null).
2. Compute pivot's end date via the standard `Milestone.computed_end()` resolver.
3. `child.start = pivot.end + offset_months + offset_days`. Month arithmetic clamps to the target month's last day (so Jan 31 + 1 mo = Feb 28/29) before adding `offset_days`.

`compute_cash_flows` calls the resolver before the per-project loop and passes each project's resolved date as `project_start_override` into `_compute_project_cashflow`. The inner function computes `delta = override − min(milestone_dates.values())` and shifts every phase-key date by `delta` — internal phase chain timing is preserved; only the whole project slides. For zero-anchor scenarios the resolver returns `{}`, no override is applied, and math is byte-identical to the pre-2d1 engine.

Cycle detection runs both at read time (`ordered_projects` Kahn pass) and at write time (POST `/ui/models/{id}/anchors`) before the row is committed, so a user can never create a P1→P2→P1 loop.

---

---

## 1. Uses / Total Project Cost (TPC)

### Total Project Cost (TPC) [investor, lender, app]

**Definition.** Sum of every capital outflow required to acquire, build, lease
up, and stabilize a project — every Use line that is not exit-phase and not
a balance-only label.

**Calculation.**
```
TPC = Σ UseLine.amount
        where ul.phase != "exit"
          and ul.label not in _BALANCE_ONLY_LABELS
```

**Engine source.** `compute_cash_flows` (`app/engines/cashflow.py`) computes
TPC during the per-project loop and writes it to
`OperationalOutputs.total_project_cost`. `_calculate_total_project_cost`
sums the capital-event outflows outside the exit phase: what the sale costs
(selling costs, a prepayment penalty paid at the sale) comes out of the sale
proceeds and is not a project cost (FOLLOWUPS 324 ruling 3, Steph 12-22;
before, the engine counted the selling costs, $167,734 on Driftwood Terrace,
and return on cost read low). The underwriting rollup
(`app/engines/underwriting_rollup.py`) sums it across projects for scenario
display.

**Excel formula (Phase 4 KPI-tail conversion, 2026-05-25).** The
Underwriting Summary "Total Project Cost" cell is now
`=IFERROR(s_su_uses_total - s_su_balance_only_total, <engine_fallback>)`.
A new "Balance-Only Subtotal" row on the S&U sheet (named range
`s_su_balance_only_total`) sums every Use-line row whose label is in
the engine's `_BALANCE_ONLY_LABELS` set (Operating Reserve, Lease-Up
Reserve, Capitalized Construction Interest, Construction Interest
Reserve, Capitalized Pre-Development Interest, Capitalized Acquisition
Interest, Interest Reserve, Pre-Development Interest Reserve,
Acquisition Interest Reserve, Construction DS Reserve). Subtracting
this from `s_su_uses_total` matches the engine's
`_calculate_total_project_cost`, which excludes the same set from
capital_event outflows. LP edits to any Use-line amount (or to
`s_operating_reserve_months` for the derived Operating Reserve row)
ripple to TPC without re-running the engine.

**Notes / edge cases.** TPC excludes Operating Reserve, Lease-Up Reserve, and
capitalized-interest stubs because those are derived from the principal we
are sizing — including them would double-count loan-funded items as costs the
loan needs to cover. See **Total Uses** for the all-inclusive sum used on the
visible S&U panel and the equity stack. See §1.1 below for the full prose
treatment.

### Total Uses [investor, lender, app]

**Definition.** Sum of every non-exit Use line including reserves and
capitalized-interest stubs. The number that matches the line items the user
sees on the Sources & Uses panel.

**Calculation.**
```
total_uses = Σ UseLine.amount where ul.phase != "exit"
```

**Engine source.** `compute_cash_flows` (`app/engines/cashflow.py`) computes
this and the rollup exposes it as `rollup_summary["total_uses"]`. The
Underwriting KPI strip displays it as the headline "Total Uses" tile (with
TPC as a sub-label).

**Excel formula (Phase 4 tail).** The "Total Uses" cell on Underwriting
Summary is written as `=s_su_uses_total`, the per-row SUM total on the
Sources & Uses sheet. An LP edit to any Use line on S&U ripples through
to this KPI without re-running the engine. The Python value is retained
only as the named range's address; Excel resolves the formula at file
open. Semantic equivalence is exact — both sides compute
`Σ UseLine.amount where phase != "exit"`.

**Notes / edge cases.** Total Uses ≥ TPC. The delta is the sum of balance-only
labels (Operating Reserve, Lease-Up Reserve, capitalized-interest reserves).
The equity stack ultimately has to fund those out of pocket, which is why
`equity_required` and Sources Gap both key off Total Uses, not TPC.

### Total Sources [investor, lender, app]

**Definition.** Sum of all funded capital source commitments — debt principal (junction-scoped amounts) plus committed equity. The counter-side of Total Uses in the Sources & Uses panel.

**Calculation.**
```
total_sources = Σ CapitalModule junction-scoped amounts (or module.source.amount when no junctions)
               + implied_equity (Uses − explicit Sources, when > $1)
```

**Engine source.** `_compute_sources_gap` in `app/exporters/investor_export.py`.

### Equity Required [investor, app]

**Definition.** Per-project target equity check at close — what the equity
stack has to bring after debt is sized. Writes to
`OperationalOutputs.equity_required`.

**Calculation.**
```
equity_required = max(0, total_uses_per_project − Σ debt_module_principal_via_junction)
```

**Engine source.** `compute_cash_flows` writes per-project values via the
junction-overlay path. The waterfall engine's in-place rewrite of
`equity_required` is **skipped for multi-project scenarios** so the per-project
numbers stay honest. See §1.0 for the full reconciliation.

**Excel formula (Phase 4 KPI-tail conversion, 2026-05-24).** The
Underwriting Summary "Equity Required" cell is now
`=IFERROR(MAX(0, s_su_uses_total - s_su_debt_sources_total), <engine_fallback>)`.
Both operands resolve to S&U named cells whose own formulas chain back
to Assumptions Block C debt principals (`s_<slug>_principal`) and the
per-project Use lines. LP edits to either side ripple to the hero KPI
without re-running the engine. A new "Debt Sources Subtotal" row on
the S&U sheet (named range `s_su_debt_sources_total`) sums only the
debt source rows — excluding the implied-equity gap row — so the
denominator matches the engine's definition.

**Notes / edge cases.** Does *not* subtract committed equity in the Owner
Equity / Preferred Equity modules — that role belongs to **Sources Gap**.
Equity Required is the *raise target*; Sources Gap is the *remaining shortfall*.

### Sources Gap [investor, app]

**Definition.** Scenario-wide remaining funding shortfall after both debt
sizing and the user's committed equity entries. Shrinks toward zero as the
user fills in equity modules.

**Calculation.**
```
sources_gap = Σ total_uses_across_projects
            − Σ junction_scoped_sources (debt + committed equity)
```

**Engine source.** Computed by the Underwriting KPI strip
(`app/templates/partials/underwriting/view.html`) from rollup totals.

**Notes / edge cases.** When committed equity = 0, Sources Gap == Σ Equity
Required. The two diverge once the user starts entering equity commitments.

### 1.0 Two Uses totals — TPC vs. Total Uses

The engine carries two distinct "uses" totals because they answer different questions.

| Number | What it sums | Used for | Excludes |
|---|---|---|---|
| **TPC** (`total_project_cost`) | UseLines that aren't exit-phase **and** aren't `_BALANCE_ONLY_LABELS` | Auto-sizing math, cap rate on cost, debt yield | Operating Reserve, Lease-Up Reserve, Capitalized Construction Interest, Interest Reserve labels |
| **Total Uses** | UseLines that aren't exit-phase | Sources/Uses panel display, **`equity_required`**, Sources Gap | exit-phase only |

The reserves and capitalized-interest stubs are excluded from TPC so the gap-fill solve doesn't double-count loan-funded items as costs the loan needs to cover. They are *included* in Total Uses because the user expects the panel total to match the visible line items, and the equity stack ultimately has to fund Operating Reserve / Lease-Up Reserve out of pocket.

**`equity_required` (per-project, written by `compute_cash_flows`)** = `max(0, Total Uses − Σ debt module principal via junction)`. This is the *target equity check* for the project: what the equity stack has to bring at close after debt is sized. It does not subtract committed equity in the Owner Equity / Preferred Equity modules — that's the role of **Sources Gap**.

**`Sources Gap` (Underwriting KPI strip)** = `Σ Total Uses across projects − Σ junction-scoped Sources (debt + committed equity)`. This shrinks toward zero as the user enters equity commitments into the Owner Equity modules. When committed equity = 0, Sources Gap == Σ Equity Required.

The two numbers reconcile when no equity is yet committed; they diverge once the user starts filling in the equity stack. Equity Required is the *raise target*; Sources Gap is the *remaining shortfall*.

### 1.1 What TPC is

TPC is the sum of every capital outflow required to acquire, build, lease up, and stabilize the project. It is **not** the sum of "hard costs" in the CRE sense — it includes every cost line except sale proceeds and derived/balance-only entries.

**Code (cashflow.py, `total_uses` computation around line 691):**
```python
total_uses = ZERO
for ul in use_lines:
    phase_str = str(getattr(ul.phase, "value", ul.phase))
    if phase_str == "exit":
        continue
    if getattr(ul, "label", "") in _BALANCE_ONLY_LABELS:
        continue
    total_uses += _to_decimal(ul.amount)
```

**Plain English.** Sum every Use line across every phase of the deal, **except**:
- Anything in the `exit` phase (those are sale-related costs subtracted from proceeds, not uses)
- Anything whose label is "balance-only" (see 1.2)

### 1.2 Balance-only Use line exclusions

These labels are excluded from the TPC sum because they are derived from debt sizing itself — including them would double-count the same dollars:

```python
_BALANCE_ONLY_LABELS = {
    "Operating Reserve",
    "Capitalized Construction Interest",
    "Construction Interest Reserve",          # legacy label (pre-rename)
    "Capitalized Pre-Development Interest",
    "Capitalized Acquisition Interest",
    "Interest Reserve",                       # construction IR (new)
    "Pre-Development Interest Reserve",
    "Acquisition Interest Reserve",
    "Lease-Up Reserve",
}
```

**Why.** These are all solved algebraically after debt sizing:
- **Operating Reserve**: `max(OpEx_monthly, DS_monthly) × reserve_months` — depends on the principal we are trying to compute.
- **Interest Reserve / Capitalized Interest**: depends on the principal via `IR = P × rate × months_factor`.
- **Lease-Up Reserve**: depends on perm principal via `(P × pmt_factor × L) − income_offset`.

If these were added to TPC before sizing, we would be asking the lender to cover its own interest bucket with its own principal — a circular double-count.

### 1.3 Phase-based Use line sums (for bridge loan sizing)

In Phase B multi-debt deals, each bridge loan is sized to the costs in its phase:

```python
def _phase_cost_sum(phase_set: set) -> Decimal:
    return sum(
        (_to_decimal(ul.amount)
         for ul in use_lines
         if str(getattr(ul.phase, "value", ul.phase) or "") in phase_set
         and getattr(ul, "label", "") not in _BALANCE_ONLY_LABELS
         and getattr(ul, "label", "") not in _cc_labels),
        ZERO,
    )

pre_dev_costs  = _phase_cost_sum({"pre_construction"})
acq_costs      = _phase_cost_sum({"acquisition", "other"})
constr_costs   = _phase_cost_sum({"construction", "renovation", "conversion"})
```

**Plain English.** The pre-development loan covers costs in the `pre_construction` phase; the acquisition loan covers `acquisition` phase costs (entitlement fees, diligence, purchase price for some deals); the construction loan covers hard-construction costs during `construction` / `renovation` / `conversion` phases.

**Why the `_cc_labels` exclusion?** Closing costs (origination fees, legal, title, appraisal, Phase I ESA) auto-fire at the loan's `active_phase_start`. If we sized the construction loan to include its own origination fee, the fee would grow the loan, which would grow the fee, which would grow the loan — a circular reference. Instead, closing costs are financed by the permanent debt gap-fill, never by the bridge loan being closed. See §2.5.

### 1.4 Auto Developer Fee (Use line, computed)

Every new deal seeds a `UseLine` flagged `is_auto_dev_fee=True`. The `amount` is recomputed every engine pass by `app/engines/dev_fee.py::recompute_auto_dev_fee` from a per-deal-type % times a basis. Users edit the % in the Use drawer; the $ field is read-only.

**Per-deal-type defaults** (org-overridable, then user-overridable when org allows — see [docs/DATA_MODEL.md] for the resolver chain):

| Deal type | Default % | Basis | Phase | Timing |
|---|---|---|---|---|
| acquisition | 5.0 | `purchase_price` | acquisition | first_day |
| value_add | 12.0 | `tpc_excl_self` | construction | spread |
| conversion | 12.0 | `tpc_excl_self` | construction | spread |
| new_construction | 12.0 | `tpc_excl_self` | construction | spread |

**Basis math**:

- `purchase_price` → `pct × OperationalInputs.purchase_price` (falls back to summing acquisition-phase Use lines if `inputs.purchase_price` is null/zero)
- `tpc_excl_self` → `pct × Σ(other UseLine.amount, excluding the auto Dev Fee row itself)`

**Compute order**: dev-fee recompute runs *immediately before* `_auto_size_debt_modules`, so debt sizing reads the updated Uses total. Without this ordering, a value-add or new-construction deal would size its loans against a stale Uses total that excluded the dev fee.

**Disabling for one deal**: set `dev_fee_pct` to 0 in the Use drawer. The auto Dev Fee Use line cannot be hard-deleted (delete endpoints return 403); zero-pct is the contract. Per-deal-type defaults at the org/user level can also be set to 0 to disable for all new deals of a type.

### 1.5 Auto Finance Cost write-back (Use line, computed)

After sizing each loan, the engine writes or updates a `UseLine` named `"{loan label} — Total Finance Costs"` (`is_auto_finance_cost=True`) with the actual computed total financing cost for that module. This is a write-back to the S&U table so the user can see exactly what the engine charged.

**Wizard stub cleanup (2026-06-22):** When a deal is created from the Deal Setup Wizard, the wizard pre-seeds `$0` UseLines for each closing-cost item per loan (e.g. `"Raymond James Bond — Appraisal"`, `"Raymond James Bond — Lender Legal"`). These stubs become stale once the engine computes and writes the real TFC row. During TFC write-back, the engine now deletes any stub rows that match all of:
- `is_auto_finance_cost=False` (user-visible, not engine-owned)
- `amount == 0` (never edited by user)
- label starts with `"{loan label} — "` (belongs to this loan)
- label is not the TFC row itself (`!= "{loan label} — Total Finance Costs"`)

This means the first compute run produces a clean S&U — only the real TFC row remains per loan. If a user has edited any stub (non-zero amount), it is preserved.

---

## 2. Sources / Debt Sizing

### 2.1 Two paths: Legacy and Phase B (multi-debt)

**Legacy** (kept for deals predating the multi-debt rewrite):
- `OperationalInputs.debt_structure` ∈ {`perm_only`, `construction_and_perm`, `construction_to_perm`}
- Single construction + permanent loan pair
- Untouched by any Phase B logic

**Phase B multi-debt** (all new deals):
- `OperationalInputs.debt_types`: ordered list like `["pre_development_loan", "acquisition_loan", "construction_loan", "permanent_debt"]`
- Bridge loans sized independently to phase costs, then removed from the gap-fill pool
- Permanent debt gap-fills to TPC

**Template seeding (2026-06-22):** When a deal is created from a Scenario Template, `app/exporters/template_apply.py` seeds `OperationalInputs.debt_types` from the template's `operational_inputs.debt_types` field. It also seeds `debt_terms` (source vehicle IDs per funder type) via a merge that preserves any existing values. This ensures the Deal Setup Wizard pre-populates the correct loan types and source vehicles for the selected template.

The Phase B path is gated by `if debt_types_list:` in `_auto_size_debt_modules()`.

### 2.2 Carry types (pre-operation interest treatment)

There are **four** economically distinct ways a loan can handle interest before operations begin. Each produces a different principal for the same base cost, and each shows up differently on the S&U.

| Carry type | Periodic DS? | Balance at takeout | Default sizing factor |
|---|---|---|---|
| `io_only` (True IO) | Yes — cash paid monthly | Flat (= base cost) | `f_io = 0` |
| `interest_reserve` | No — pre-funded pool | Base cost only | `f_io = rate/12 × (N+1)/2` |
| `capitalized_interest` | No — PIK accrual | Base + accrued interest | `f_io = (1+rate/1200)^N − 1` |
| `pi` | Yes — amortized | Decreasing | N/A (standard amort) |

**Why four, not three?** Industry references (Argus, REFM, FDIC handbook) consistently separate True IO from Interest Reserve. Our engine formerly conflated them; Phase 1 of the carry-type rewrite (April 2026) split them to match practice.

**The average-draw factor for Interest Reserve.** Industry convention often cites "50% of the commitment" as the IR factor. That is the large-N limit of a precise formula we can compute exactly because we model monthly draws:

> For `N` evenly spaced monthly draws, the average outstanding balance over the construction period is `(N+1)/(2N)` of the full commitment. Multiplied by the monthly rate, the interest-consumption fraction is `rate/12 × (N+1)/2`.

For `N = 12`, that is `rate/12 × 6.5 = 0.5417 × rate`. Compared to the naive 50% heuristic, the exact factor is 8% larger — material on short construction timelines.

**Day-precise interest (Phase H, May 2026).** The statistical `(N+1)/2` and `N` factors above are used for the sizing solve (principal calculation). Monthly cashflow line items use `period_interest_months()` from `app/engines/interest.py`, which applies actual day-count conventions (`actual_360` default) for precise period-by-period interest accrual. The sizing factors remain the same algebraically; only the period-level cash flows gain day-count precision.

**The full-balance factor for Capitalized Interest.** Capitalized interest (PIK) accrues on the full commitment from day one — there is no "average draw", because the lender imputes full balance. The factor is `(1+rate/1200)^N − 1` (compound monthly accrual; June 2026). Prior versions used `rate/12 × N` (simple interest), which underestimates carry by ~3–4% on 12-month windows and more on longer windows. `draw_type` does not affect CI sizing — compound full-balance accrual applies unconditionally.

**Override: `source.draw_type` decouples carry type from draw schedule (May 2026).** The defaults above assume the conventional pairing — Interest Reserve goes with construction-style monthly draws (`(N+1)/2`); Capitalized Interest goes with a fully-drawn balance (`N`). Real products break this pairing: a tax-exempt bond carrying an Interest Reserve is *fully drawn* into escrow at close, so interest accrues on the full balance even though the carry type is IR.

The optional `CapitalModule.source.draw_type` field overrides the default factor:

| `draw_type` | Effect on `f_io` | Typical product |
|---|---|---|
| `"fully_drawn"` | `rate/12 × N` (full balance for whole period) | Bond, term note, perm loan with proceeds in escrow |
| `"draw_down"` | `rate/12 × (N+1)/2` (average balance over linear draws) | Construction loan, mini-perm |
| `null` (default) | Carry-type convention: IR → draw_down, CI → fully_drawn | Backward-compatible default |

Both the principal solve and the Interest Reserve Use line writer (`app/engines/cashflow.py`, perm path around line 3130) read `draw_type` and apply the same factor — required for `Sources = Uses`. The mapping helper `_draw_schedule_for(carry_type, draw_type)` returns the `"lump"` (fully_drawn) or `"linear"` (draw_down) argument passed to `period_interest_months()`.

For perm-only structures (no separate construction loan in the stack), the perm path substitutes `fully_drawn` when `draw_type` is null rather than the IR carry-type convention — perm proceeds are fully drawn at close in practice. Legacy modules without `draw_type` set continue to behave as before.

**Code (cashflow.py, construction loan branch around line 958):**
```python
elif _ft == "construction_loan":
    _r = Decimal(str(_cr or 0))
    _cl_ct = _carry_type_for_phase(_carry, is_construction=True)
    _n = _loan_pre_op_months(_m)   # per-loan active-window months (see §2.8)
    if _cl_ct == "interest_reserve":
        _io_f = (_r / HUNDRED / Decimal("12")
                 * (Decimal(_n + 1) / Decimal("2"))
                 ) if (_r > ZERO and _n > 0) else ZERO
    elif _cl_ct == "capitalized_interest":
        # compound: _io_f = factor-1 → _div = 2-factor → principal = funded/(2-factor)
        _io_f = (ONE + _r / Decimal("1200")) ** _n - ONE
    else:  # io_only
        _io_f = ZERO
    _div = ONE - _io_f
    _principal = _q(constr_costs / _div) if (_div > ZERO and constr_costs > ZERO) else constr_costs
```

> **April 2026 change:** `constr_months_total` was replaced by `_loan_pre_op_months(_m)` which computes month count within each loan's `[active_phase_start, active_phase_end)` window. See §2.8 for details.

**Derivation of the principal solve.** For IR/IO where `interest = P × f_io` (linear in P):
> `P = base_costs + P × f_io` → `P = base_costs / (1 − f_io)`

For CI where `interest = P × (F−1)` with `F = (1+r/1200)^N` (also linear in P):
> `P = base_costs + P × (F−1)` → `P × (2−F) = base_costs` → `P = base_costs / (2−F)`

In both cases `_div = 1 − f_io` so the same `_principal = funded / _div` line produces the right answer when `f_io` is set correctly for each carry type. CI sets `f_io = F−1` so that `_div = 2−F`.

This is self-consistent: the interest amount `P − base_costs = P × f_io / (1 − f_io) × (1 − f_io) / 1 = base × f_io / (1 − f_io)`.

### 2.3 Bridge loan sizing (per funder type)

#### Pre-development loan
**Formula.** `P_predev = pre_dev_costs / (1 − f_io)` where `f_io` uses pre_dev_months and pre_dev_rate.

**Plain English.** Size the pre-dev loan to cover pre-construction costs (entitlements, design, diligence) plus whatever pre-opening interest its carry type produces.

#### Acquisition loan
**Formula.** `P_acq = acq_costs × LTV / 100`

**Plain English.** Size to a loan-to-value percent of acquisition-phase costs. Default LTV = 70% unless overridden via `CapitalModule.source.ltv_pct` on the acquisition-loan module.

**Why LTV and not gap-fill?** Acquisition loans are sized on the appraised value of what is being acquired, not on the residual capital stack. LTV is the standard industry input.

#### Construction loan
**Formula.** `P_constr = constr_costs / (1 − f_io)` — same shape as pre-dev, with construction months and construction rate.

#### Bridge (generic)
No auto-sizing; whatever amount is on the module is used as-is. Bridge loans are often sized deal-by-deal on collateral value, so we leave it to the user.

**Why are bridges "removed" from the gap-fill pool?** After sizing, each bridge module is excluded from `auto_modules` (`auto_modules = [x for x in auto_modules if x is not _m]`). Only the permanent debt (or equity) gap-fills the remaining hole. Without this, the perm would shrink by whatever the bridge covered, breaking the Sources = Uses invariant.

### 2.4 Permanent debt — gap-fill solve

This is the core debt sizing formula. It is a closed-form solve for the principal that lands cash-at-stabilization exactly on the operating reserve target.

#### Derivation

Let:
- `P` = perm principal (what we're solving for)
- `TPC` = total uses (after bridge interest costs + perm flat closing costs have been added)
- `fixed` = fixed (non-auto-sized) sources (equity, grants, etc.)
- `I_lu` = lease-up income offset (see §2.6 below)
- `f_c` = constr_io_factor — 0 in Phase B multi-debt (the construction loan handles its own IO); nonzero only in the legacy single-loan path
- `f_m` = pmt_factor = `i·(1+i)^n / ((1+i)^n − 1)`, where `i = rate/12/100`, `n = amort_years × 12`
- `L` = lease_up_months
- `R` = operation_reserve_months

The gap-fill invariant is: **perm principal + fixed sources = TPC + construction IO + lease-up DS shortfall + operating reserve**.

**Two or more gap-fill loans** (FOLLOWUPS 315). The loans size in stack order, and `fixed` for each one includes the gap-fill loans already sized ahead of it in the same pass (`_earlier_gap_fillers`). The first fills what it can (all of the gap, unless its DSCR or LTV test binds); the next fills only what is left, often nothing. Before, `fixed` skipped every auto-sized source, so each loan filled the whole gap and sources came out at twice the uses. Under every reserve rule the next loan also funds an earlier held-back loan's reserve share and finance costs (§3 Operating Reserve, FOLLOWUPS 250 leftover 5 for the bond-style rules, FOLLOWUPS 324 ruling 7 for `months`).

Writing each term as a fraction of `P`:
> `P + fixed = TPC + P·f_c + (P·f_m·L − I_lu·L) + P·f_m·R`
> `P − P·f_c − P·f_m·(L + R) = TPC − fixed − I_lu·L`
> `P·(1 − f_c − f_m·(L + R)) = TPC − fixed − I_lu·L`
> `P = (TPC − fixed − I_lu·L) / (1 − f_c − f_m·(L + R))`

#### Code (cashflow.py, gap-fill solve in `_auto_size_debt_modules`)
```python
divisor = ONE - constr_io_factor
_m_cc = _cc_data.get(id(module))
if _m_cc and _m_cc["pct"] > ZERO:
    divisor -= _m_cc["pct"]                 # perm closing-cost % (see §2.5)

# effective_uses = TPC − fixed − lease_up_income_offset
effective_uses = total_uses - fixed - lease_up_income_offset

ds_divisor = divisor - pmt_factor * Decimal(reserve_months + lease_up_months)
if ds_divisor > ZERO:
    principal = _q(effective_uses / ds_divisor)
```

**Plain English.** Solve for the perm loan amount that:
1. Covers every non-exit Use line
2. Covers the construction IO carry (if the loan is bearing it — legacy only)
3. Covers its own closing-cost origination fee (via the divisor adjustment)
4. Covers the debt-service shortfall during lease-up (net of the 1/3 phantom NOI — see §2.6)
5. Leaves exactly `reserve_months × DS` in the bank at first stabilized month

If any of those terms is zero (no construction phase, no lease-up, etc.) the formula collapses gracefully — that term drops out.

**What if `ds_divisor ≤ 0`?** That means the principal requirement, reserves, and lease-up carry exceed the amortization budget — i.e., the deal can't support the requested reserve structure. The engine falls back to an opex-based reserve without lease-up adjustment (cashflow.py:1126).

#### Rate + amort precedence — must match what cashflow pays

The sizer's `rate_pct` and `amort_years` are resolved by `_op_phase_rate_and_amort(carry, src)` (cashflow.py) with this precedence:

1. **`carry.schedule[]` first IO/PI phase** — the same value `_period_ds_from_schedule_phase` uses to charge operating debt service month-over-month. Authoritative for any loan using the modern schedule format.
2. **`carry.phases[name='operation']`** — legacy phased-carry format (deprecated, still supported).
3. **`source.interest_rate_pct` / `source.amort_term_years`** — flat / legacy fallback.
4. **`carry.io_rate_pct` / 30y** — final fallbacks for the oldest deal records.

**Why it matters.** The sizer solves for the principal that hits the DSCR / gap-fill target *at a specific rate*. Cashflow then pays debt service at whatever rate the schedule says. If the two disagree, sized DSCR ≠ realised DSCR and the Operating Reserve UseLine writes a value different from what the sizer assumed, leaving a residual Sources gap.

The Operating Reserve write-back at `actual_reserve = max(opex_monthly, ds_monthly) × reserve_months` uses the same helper so the sized-vs-paid invariant holds end-to-end.

**Concrete example of the bug class (fixed May 2026).** Deal with `source.interest_rate_pct = 6.0` and `carry.schedule[PI].rate_pct = 5.5`, DSCR floor 1.15, dual-constraint mode. Pre-fix: sizer hit DSCR 1.15 at 6.0%, cashflow paid at 5.5% (~5.6% smaller payment), realised DSCR landed at `1.15 × pmt(6%)/pmt(5.5%) ≈ 1.214`. Post-fix: sizer uses 5.5% directly, realised DSCR ≈ 1.15.

**Amort-term side of the same invariant (fixed July 2026).** `_period_ds_from_schedule_phase` — the function that charges month-over-month DS for schedule-format loans — resolves the PI amortization term with the same precedence: `phase.amort_term_years → source.amort_term_years → 30y`. The builder stores the loan-level amort term on `source`, and PI schedule phases typically carry no per-phase override. Pre-fix the schedule path skipped the `source` fallback and amortized every override-less PI phase over the 30y default while the sizer used the source term — a 35y/5.5% $52.075M bond was paid as 30y ($295,676/mo instead of $279,658/mo, ~$192k/yr overstated DS), reporting DSCR 1.14 instead of 1.22. Regression tests: `test_scheduled_pi_falls_back_to_source_amort_term`, `test_period_ds_schedule_phase_amort_overrides_source` (tests/engines/test_cashflow.py).

### 2.5 Closing costs (Phase B only)

#### Defaults

Market-backed, April 2026 (sources: commloan.com, financelobby.com, aegisenvironmentalinc.com, mrrate.com):

```python
_DEFAULT_LOAN_COSTS = {
    "construction_loan": [
        {"label": "Origination Fee",       "pct_of_principal": Decimal("1.0")},
        {"label": "Lender Legal",          "flat": Decimal("5000")},
        {"label": "Title / Survey",        "flat": Decimal("3500")},
        {"label": "Environmental Phase I", "flat": Decimal("2500")},
    ],
    "permanent_debt": [
        {"label": "Origination Fee",       "pct_of_principal": Decimal("0.5")},
        {"label": "Lender Legal",          "flat": Decimal("5000")},
        {"label": "Appraisal",             "flat": Decimal("3500")},
        {"label": "Title",                 "flat": Decimal("2500")},
    ],
    "pre_development_loan": [
        {"label": "Origination Fee",       "pct_of_principal": Decimal("1.5")},
        {"label": "Lender Legal",          "flat": Decimal("3000")},
    ],
    "acquisition_loan": [
        {"label": "Origination Fee",       "pct_of_principal": Decimal("1.0")},
        {"label": "Lender Legal",          "flat": Decimal("5000")},
        {"label": "Title / Survey",        "flat": Decimal("3500")},
    ],
    "bridge": [
        {"label": "Origination Fee",       "pct_of_principal": Decimal("1.5")},
        {"label": "Lender Legal",          "flat": Decimal("3000")},
    ],
    "bond": [
        {"label": "Bond Issuance Fee",     "pct_of_principal": Decimal("1.0")},
        {"label": "Bond Counsel Legal",    "flat": Decimal("15000")},
    ],
}
```

**Why these specific numbers?**

| Cost | Range in market | Our default | Source |
|---|---|---|---|
| Construction orig | 0.5–2% (banks 0.5–1%, private 1–2%) | 1.0% | commloan, mrrate |
| Perm orig (agency/bank) | 0.25–1.0% | 0.5% | financelobby |
| Pre-dev / bridge orig | 1.5–3% | 1.5% (low end) | hurstlending, thecreditpeople |
| Lender legal | $3k–$15k (CMBS higher) | $5k (construction/perm); $3k (pre-dev/bridge) | rochfordlawyers, financelobby |
| ALTA survey + title | $2.5k–$10k combined | $3.5k | fastercapital |
| Appraisal (commercial) | $3k–$5k+ | $3.5k | loanbase |
| Phase I ESA | $2k–$5k | $2.5k (median) | aegisenvironmental, geoforward |
| Bond counsel | $10k–$25k | $15k | specialized muni convention |

These are **starting points**. Users can override any cost line in the S&U table and the engine will respect the override.

#### How flat vs. % costs are handled differently

**Flat costs** are known before sizing — they get added to `total_uses` directly:

```python
# (cashflow.py around line 995)
for _cc_obj in _cc_data.values():
    _cc_ref = _cc_obj["module"]
    if id(_cc_ref) in _auto_mod_ids:
        total_uses += _cc_obj["flat"]    # perm flat: add to TPC before gap-fill
    else:
        _cc_br_p = Decimal(str((_cc_ref.source or {}).get("amount") or 0))
        total_uses += _cc_obj["flat"]
        total_uses += _q(_cc_br_p * _cc_obj["pct"])   # bridge: principal known, add now
```

**Percent-of-principal costs** for the perm loan are the tricky case. The origination fee is `P × 0.5%`, but `P` is what we're solving for. We fold the % into the divisor:

> **Naive (wrong):** `P = TPC / divisor`, then origination fee = `P × 0.5%`. But then TPC should have grown by that fee, and P should have grown to cover it. Iterative, never converges in one pass.
>
> **Algebraic (correct):** `P × (1 − 0.5%) = TPC`, so `P = TPC / 0.995`. One pass, exact.

That is what the line `divisor -= _m_cc["pct"]` does — it extends the gap-fill divisor by the perm origination percent. The result is that on the first compute run, `Sources = Uses` holds exactly, not approximately.

**Verified April 2026**: all three Phase B regression tests pass with `Gap = $0` on first compute.

#### The `_cc_labels` exclusion from `_phase_cost_sum`

Closing cost Use lines live at `active_phase_start` of their loan. A construction loan's origination fee lives in `pre_construction`, because that's when the loan closes. But `pre_construction` is also the phase that sizes the pre-dev loan. Without an exclusion, the pre-dev loan would grow to cover the construction loan's origination fee — wrong.

We pre-compute the full set of closing-cost labels before calling `_phase_cost_sum`:

```python
_cc_labels: set[str] = set()
for _pre_cm in capital_modules:
    _pre_ft = str(getattr(_pre_cm, "funder_type", "") or "").replace("FunderType.", "")
    if _pre_ft not in _DEFAULT_LOAN_COSTS or not (_pre_cm.source or {}).get("auto_size"):
        continue
    _pre_cm_lbl = getattr(_pre_cm, "label", "") or _pre_ft.replace("_", " ").title()
    for _pre_cost in _DEFAULT_LOAN_COSTS[_pre_ft]:
        _cc_labels.add(f"{_pre_cm_lbl} — {_pre_cost['label']}")
```

`_phase_cost_sum` skips anything in this set. Closing costs are still in TPC (through the `_cc_data` additions after bridge sizing), so the permanent loan still covers them. They simply don't inflate the bridge loans.

#### User override sentinel

- `amount == 0` (or the Use line doesn't exist) → engine computes from the default table and writes the line
- `amount > 0` → user override — engine leaves it alone and counts it through normal `total_uses`

Users can adjust any closing cost in the S&U table directly. If their actual deal has a 2% origination fee on a construction loan, they change the dollar amount and the engine respects it on the next compute.

### 2.6 The lease-up income offset — why `1/3`, not `1/2`

During lease-up, the perm loan is accruing debt service but income is ramping. The gap-fill formula must decide how much lease-up income to credit against the debt burden. Naive linear accounting would use 50% (half of stabilized, since occupancy ramps 0→100% linearly). That is wrong.

**Why 50% overstates lease-up income.** Operating costs don't scale linearly with occupancy — fixed costs (salaries, insurance, property tax) persist from day one. Variable costs (utilities, maintenance) do scale. A reasonable model is opex ramping from 50% → 100% over lease-up, while revenue ramps 0% → 100%.

**Derivation, assuming 60/40 revenue/opex split at stabilization:**

Let `R` = stabilized revenue, `E` = stabilized opex, `NOI_stab = R − E`. Assume `R = 0.6 × gross`, `E = 0.4 × gross`. Revenue ramps linearly `0 → R`, opex ramps linearly `0.5E → E`.

> Avg revenue over lease-up = 0.5 × R
> Avg opex over lease-up = 0.75 × E
> Avg NOI during lease-up = 0.5R − 0.75E
> Avg NOI as a fraction of stabilized NOI = (0.5R − 0.75E) / (R − E)

With `R = 833k, E = 333k, NOI_stab = 500k`:
> (0.5 × 833 − 0.75 × 333) / 500 = (417 − 250) / 500 = 167 / 500 = **1/3**

**Month-by-month check** (`L = 9`):

| Month | Rev% | OpEx% | Revenue | OpEx | NOI |
|---|---|---|---|---|---|
| 1 | 0% | 50% | $0 | $13,889 | −$13,889 |
| 2 | 13% | 56% | $8,681 | $15,625 | −$6,944 |
| 3 | 25% | 63% | $17,361 | $17,361 | $0 |
| 4 | 38% | 69% | $26,042 | $19,097 | $6,944 |
| 5 | 50% | 75% | $34,722 | $20,833 | $13,889 |
| 6 | 63% | 81% | $43,403 | $22,569 | $20,833 |
| 7 | 75% | 88% | $52,083 | $24,306 | $27,778 |
| 8 | 88% | 94% | $60,764 | $26,042 | $34,722 |
| 9 | 100% | 100% | $69,444 | $27,778 | $41,667 |

Total NOI over 9 months = $125,000. Monthly avg = $13,889 = **33.3%** of stabilized $41,667. ✓

**Impact.** Using 50% instead of 33.3% would overstate lease-up income by 17 percentage points × 9 months × $41,667/month ≈ $63k. That is cash the deal would not actually generate. By the time the model told you so, you'd be 9 months into lease-up with a shortfall.

**Code (`_LEASE_UP_INCOME_FACTOR` constant):**
```python
_LEASE_UP_INCOME_FACTOR = Decimal("1") / Decimal("3")
noi_monthly_est = noi_annual / Decimal("12") if noi_annual > ZERO else ZERO
lease_up_income_offset = _q(noi_monthly_est * _LEASE_UP_INCOME_FACTOR * Decimal(lease_up_months))
```

### 2.7 DSCR-capped mode

Some deals use a different sizing mode: size the loan to the **minimum DSCR** required by the lender, not to the gap. This is selected via `OperationalInputs.debt_sizing_mode = "dscr_capped"`.

**Logic:**
1. Compute the gap-fill principal `P_gap` using §2.4.
2. Compute the resulting DSCR at stabilization: `DSCR_gap = NOI / (P_gap × pmt_factor × 12)`.
3. If `DSCR_gap ≥ module.source.dscr_min` (fallback `1.25`): use `P_gap` (the lender's minimum doesn't bind).
4. Otherwise: cap the principal so DSCR exactly equals the minimum. This is solved iteratively by `newton_solve.solve_principal_for_dscr()` (Newton-Raphson with bisection fallback) because amortizing loans produce a non-linear relationship between principal and debt service:
   > `DS_target = NOI / DSCR_min / 12`
   > `P_capped` = Newton-Raphson root of `DS(P) − DS_target = 0`

   The closed-form `P_capped = DS_target × PV_annuity_factor` (where `PV_annuity_factor = (1 − (1+i)^(-n)) / i`) is the starting guess and exact solution for standard amortizing loans; Newton-Raphson generalises this for IO-period and day-count variations.

This shows the user a **real funding gap** in the S&U table (Uses > Sources) rather than silently levering up past what the lender would actually fund.

### 2.8 Dual-constraint mode (MIN of LTV, DSCR, gap-fill)

Industry-standard loan sizing: the lender computes both LTV-based and DSCR-based maximums and funds the smaller. Selected via `debt_sizing_mode = "dual_constraint"`.

**Where each input lives (post 2026-04-29 refactor, alembic 0060).** `debt_sizing_mode` lives on `OperationalInputs` (deal-level). **DSCR floor** is per-loan: `CapitalModule.source.dscr_min` for permanent-debt modules. Engine reads inside the per-module sizing loop; falls back to `PLACEHOLDER_DSCR = 1.25` if unset. **LTV** is also per-loan: `CapitalModule.source.ltv_pct`. There is no `OperationalInputs.dscr_minimum` and no `inputs.ltv_maximum_pct` column — any code reading those names is a bug or pre-refactor stale. The wizard's `inputs.debt_terms.{funder_type}.{ltv_pct,dscr_min,hold_term_years,rate_pct,amort_years}` JSON is **wizard staging only**; engine reads `CapitalModule.source` directly. Default LTV when absent is funder-type-specific (typically 70% for acquisition, 75% for perm).

**Logic:**
1. Compute the gap-fill principal `P_gap` using §2.4 (with closing-cost divisor fold-in).
2. Compute LTV-based principal:
   > `property_value = NOI_annual / cap_rate`
   > `P_ltv = property_value × LTV%`

   The cap rate defaults to the going-in cap (`exit_cap_rate_pct`) but can be overridden via `source.refi_cap_rate_pct` on the CapitalModule.
3. Compute DSCR-based principal:
   > `DS_target = NOI_annual / DSCR_min / 12`
   > `P_dscr = DS_target × PV_annuity_factor`
4. Final principal: `P = MIN(P_gap, P_ltv, P_dscr)`
5. The `binding_constraint` is tagged on the source (`"ltv"`, `"dscr"`, or `"gap_fill"`) for UI transparency.

**Why three-way MIN?** `P_gap` acts as a ceiling: no point funding more than the project actually needs. `P_ltv` and `P_dscr` are lender constraints. The binding one determines what the lender will actually write.

### 2.8.1 Coverage tested every loan year, par rounding, coverage exclusions (Dec 2026, FOLLOWUPS 250 C)

All three are per-loan keys on `CapitalModule.source`, apply in both `dscr_capped` and `dual_constraint`, and default to the old behaviour when absent.

**`dscr_test`** — `"stabilized"` (default) tests DSCR once, against stabilized NOI (§2.7/§2.8). `"every_year"` tests every loan year in a window instead — the way a bond underwriter's coverage table works:

1. A debt-free NOI projection is run once per compute (`_project_noi_by_period`: the same `_compute_period` pass, with no loans), giving NOI by month.
2. Loan year *y* = 12 months counted from the loan's start month (its funding/dated date). `NOI_y` = that year's projected NOI; only full years inside the projection count.
3. `d_y` = debt service per $1 of principal in loan year *y*, read from the loan's own payment schedule (§2.12; for default terms, the legacy synthesised schedule). Bond payments count as the monthly set-asides, so lumpy coupon months do not distort a year.
4. For each tested year: `P_y = max(0, NOI_y / DSCR_min − fixed_other_DS) / d_y`. Years with `d_y = 0` are skipped.
5. `P_dscr = min over tested years of P_y`; the year that gives the minimum is written to `source.dscr_binding_year`. If no full tested year falls inside the projection, the stabilized-year test is used instead.

Window: `source.dscr_test_from_year` (default 1) to `source.dscr_test_to_year` (default: last loan year). Starting at year 2 or later leaves early years out of the test — e.g. when a capitalised-interest fund or a reserve carries them. In `dscr_capped`, `P = min(P_gap, P_dscr)`; in `dual_constraint` this `P_dscr` replaces the stabilized one in the three-way MIN.

After the compute, `source.coverage_by_year` holds one row per loan year — `{year, noi, debt_service, dscr, tested}` — shown under the loan's Payments block in the line-item drawer, with the binding year in bold.

**`par_round_to`** — after sizing, the principal is rounded **down** to a multiple of this amount (e.g. 5,000 for bond denominations). Rounding down never breaks the coverage minimum. Applies only when the engine sizes the loan.

**`counts_in_coverage`** — `false` leaves this loan's debt service out of the *other* loans' coverage test (`_sum_fixed_debt_ds_annual` skips it). Use for a junior loan, e.g. a seller note paid from surplus cash, that the senior lender does not count. Default `true`.

### 2.9 Balloon balance tracking

Remaining loan balance at any point in time, handling IO-then-amortizing transitions:

```
if months_elapsed <= io_months:
    balance = principal                         # still in IO period
else:
    n_amort = months_elapsed − io_months
    factor = (1 + r)^n_amort
    balance = principal × factor − pmt × (factor − 1) / r
```

Where `pmt = _monthly_pmt(principal, rate, amort_years)` and `r = rate / 12`.

Used by: refi proceeds calculation (§2.10), prepay penalty at exit (§6.4).

**A loan repaid before the deal ends (Dec 2026).** The operating payment is
a level constant applied to every operating month; it knows nothing of loan
months. A loan whose paydown ends before the deal's last month (a 15-year
loan in a 20-year hold: last paying-down phase start + amortization × 12 <
the loan's months in the deal, `cashflow._paid_off_before_the_end`) used to
go on being charged that payment after its balance was zero. Such a loan is
now laid out month by month (`_paid_schedule`, the layout §2.12 uses), where
payments and yearly fees stop when it is repaid. A loan still owed at the
sale is untouched. Tests: `tests/engines/test_loan_repaid_before_the_deal_ends.py`.

### 2.10 Cash-out refinance (bridge → perm takeout)

**Exit Vehicle is the only input that defines when a loan ends.**

Each Capital Module's `exit_terms.vehicle` declares how its balance is resolved.  The previously user-editable `active_phase_end` field is deprecated — the engine derives the active-end rank from the vehicle at compute time via `_resolve_active_end_rank(module, all_modules)` (in [app/engines/cashflow.py](app/engines/cashflow.py)), with a matching helper `_resolve_waterfall_end_index` in [app/engines/waterfall.py](app/engines/waterfall.py).  The DB column still exists (transition-period rollback safety) but the POST handler writes a derived value on save.

| Vehicle value | Meaning | Refi event? | Derived end-rank |
|---|---|---|---|
| `"maturity"` | Balloon paid at amort term end | No | 99 (perpetuity through exit) |
| `"sale"` | Balloon paid from divestment proceeds | No (handled in exit period) | 6 (exit / divestment) |
| `<module_uuid>` | Another Capital Module absorbs the balance at the handoff point | **Yes** — §2.10 math below | Retirer's `active_phase_start` rank |

**Funder-type classification.** Exit Vehicle applies only to funder types that have a real ending (loans with maturity/refi/sale semantics):

`_EXIT_VEHICLE_APPLIES` = `{permanent_debt, senior_debt, mezzanine_debt, bridge, construction_loan, acquisition_loan, pre_development_loan, soft_loan, bond, owner_loan}`.

All other funder types (preferred_equity, common_equity, owner_investment, grant, tax_credit, other) are perpetuity-like — the waterfall distributes them at exit. **These sources are excluded from the draw schedule engine** (`_run_draw_schedule` filters to debt modules only); equity and grant capital is the cashflow engine's residual, not a sequential draw-schedule layer.  `owner_loan` is promoted to full debt treatment (accrues interest, gets a debt-service line, uses Exit Vehicle).  The UI hides Exit Vehicle + draw cadence for non-exit-vehicle types.

The engine computes pairings in a generic pre-pass. For every module `B`, `_resolve_vehicle(B, all_modules)` reads `B.exit_terms.vehicle` and returns the literal or the retiring module.

**Explicit user picks are honoured regardless of overlap.** If `B.exit_terms.vehicle` is set to another module's UUID and that module exists, the engine uses it — even when the retirer's active window doesn't literally overlap `B.end_rank`. Adjacent-vs-overlapping distinctions are brittle (a new loan often closes the same day the old one matures), so the engine trusts the user's pick and lets the §2.10 refi math handle the handoff.

Default selection (when `vehicle` is unset or points at a missing module):

1. Among eligible retirers (modules whose active window `[start_rank, end_rank)` covers `B.end_rank`), prefer those where `R.start_rank == B.end_rank` (enter exactly at handoff). Tie-break by lowest `stack_position`, then alphabetical label.
2. Else if `B.end_rank >= 6` (exit/divestment): `"sale"`.
3. Else: `"maturity"`.

For each `(B, R)` pair the engine tags `B.source.is_bridge = True`, removes `B` from the gap-fill pool (so only the retirer sizes to TPC), and writes `R.source.construction_retirement = B.amount`. This generalises the legacy `debt_structure == "construction_and_perm"` specialisation — that path now flows through the generic detector and produces identical results.

**Refi cash flow.** When a perm loan has `construction_retirement` set on its source, the engine computes net refi proceeds at the first period of the perm's `active_phase_start`:

```
net_refi = perm_amount
         − bridge_balloon_balance
         − prepay_penalty
         − perm_financing_costs
```

**Components:**
- `bridge_balloon_balance`: computed via §2.9 at the takeover month
- `prepay_penalty`: `bridge_balloon × source.prepay_penalty_pct` (see §6.4)
- `perm_financing_costs`: sum of `_DEFAULT_LOAN_COSTS` for the perm funder type

**Cash flow injection:**
- Positive `net_refi` → "Refi — Net Proceeds to Equity" (inflow)
- Negative `net_refi` → "Refi — Equity Call (Shortfall)" (outflow)
- Bridge payoff, prepay penalty, and financing costs are each separate line items

**Perm sizing at stabilized NOI.** The perm's `dual_constraint` or `dscr_capped` sizing uses the engine's projected stabilized NOI (from income streams with escalation), not the going-in NOI. The cap rate for LTV defaults to the going-in cap but can be overridden via `source.refi_cap_rate_pct`. This is self-consistent: the only "invented" number is the deal's own NOI projection, which flows from the same income/expense assumptions used for every other metric.

### 2.11 Source-Use eligibility routing (Phase H, May 2026)

By default every capital source (CapitalModule) may fund any use line — the engine allocates draws from the full stack. Two optional whitelists restrict routing:

- **`capital_modules.eligible_use_tags` (`varchar[]`)** — if non-empty, this source may only fund use lines whose `cost_category` matches one of the listed tags.
- **`use_lines.eligible_module_ids` (`UUID[]`)** — if non-empty, this use may only be funded by the listed module IDs.

Both whitelists default to empty (permissive). The `app/engines/source_routing.py` module implements `eligible_sources_for_use()` and `route_use_to_sources()`. When no whitelist applies, the routing falls back to the legacy stack-position allocation unchanged.

**Precedence** (per `eligible_sources_for_use()`):

1. **Use-level wins outright.** If `use_lines.eligible_module_ids` is non-empty, only the listed module IDs are eligible for that use — the modules' `eligible_use_tags` are not consulted at all.
2. **Module-level tags apply otherwise.** If the use has no ID whitelist and the module's `eligible_use_tags` is non-empty, the module is eligible only when the use's `cost_category` matches one of the tags. A use with no `cost_category` is treated permissively (all tagged modules eligible).
3. **Both empty = permissive.** Every source may fund every use.

Two guards: `float_earnings` modules are always excluded (they are side-effect outputs, never Use funders — see Appendix I), and the function never returns an empty list — if nothing matches, it falls back to the full module list. Routing order is `stack_position` ascending, module id as tiebreak (`route_use_to_sources()`).

#### 2.11.1 Capped-consumption grants (May 2026)

Grants and other fixed-amount sources (grant, forgivable_loan, tax_credit) behave as **capped consumption** when per-Use eligibility is configured:

- **`source.maximum` (JSONB key, Decimal)** — user-entered cap. Set when at least one Use references the source via `eligible_module_ids`.
- **`source.amount`** — engine-computed each compute pass when `maximum` is set. Equals `min(maximum, sum of eligible Use remaining buckets)`.

Resolution lives in [`app/engines/grant_caps.py`](../app/engines/grant_caps.py) — `resolve_grant_caps()` runs once at the top of `compute_cash_flows`, BEFORE `_auto_size_debt_modules`, so the gap-fill solver reads the correct grant contribution.

**Consumption order within a single grant** (deterministic):

1. Use start phase ascending (acquisition → construction → operation → stabilized)
2. Use amount descending (ties broken largest first within same phase)

**Multiple grants on the same Use** — `stack_position` ascending. Each grant decrements per-Use remaining buckets; later grants see only what earlier grants left behind. No pro-rata split.

**Timing derivation** — `active_phase_start` / `active_phase_end` are re-derived from the covered Uses on every compute:

- `active_phase_start` = earliest phase of any Use the grant consumed against
- `active_phase_end` = latest phase of any Use the grant consumed against (capped — phases past where the cap fills are not included)

**Under-utilization** — when `source.amount < source.maximum`, the S&U table renders the row yellow with a tooltip showing the unused balance.

**UI surfaces:**

- **Edit drawer** (`partials/model_builder_line_form.html`) — eligibility checklist + Amount/Maximum label toggle for `grant`, `forgivable_loan`, `tax_credit`, and `equity` (`_FIXED_AMOUNT` set, inherited from Source vehicle refactor May 2026).
- **Add wizard step 1** (`sw-step-1`) — same checklist appears once a fixed-amount type is selected; ticking ≥1 Use flips Amount → Maximum and `_swCheck` validates the active field.

**Edge cases:**

- Cap set but no eligibility selected → `source.amount = 0` (UI rejects this state at save; engine defends).
- All eligibility unchecked at save → `source.maximum` cleared, source reverts to legacy fixed-amount behavior.
- Use deleted → grant's eligibility list shrinks via `eligible_module_ids` referential cleanup; if it empties, grant reverts to legacy mode on next save.
- Use timing changes → grant's `active_phase_*` recomputes on next compute.

### 2.12 Payment calendar, amortization shape and issue price (Dec 2026)

Any debt Source can carry generic payment terms on `carry.payments`
(FOLLOWUPS 250 slice A; engine `app/engines/loan_schedule.py`). Built for
bonds but not bond-specific — annual-pay notes, quarterly bank loans and
straight-line seller notes use the same keys.

| Key | Values | Default |
|---|---|---|
| `interest_every_months` | 1, 3, 6, 12 | 1 |
| `principal_every_months` | 1, 3, 6, 12 | 1 |
| `amortization` | `level`, `equal_principal`, `custom` | `level` |
| `principal_schedule_pct` | list of % of the balance at amortization start, one per principal payment (`custom`) | — |
| `principal_round_to` | e.g. 5000 | none |

**Defaults change nothing.** A loan with no `payments` block (or all
defaults) is never routed through `loan_schedule` — it keeps the monthly
PMT path above, so existing deals do not move.

**The first payment a month after closing (FOLLOWUPS 324 ruling 1, Steph
12-22).** The closing month (period 0) earns no rent and pays no loan: no
scheduled payment and no yearly fee falls in it, and nothing builds up on a
loan paid from leftover cash. A loan that funds at closing counts its loan
months from the month after (`_loan_start_abs_month` = 1; its funding month,
`_loan_fund_abs_month`, stays 0 and still sets the tax escrow's release
month). So 84 months of interest only are payments 1–84, a semi-annual
coupon falls in months 6, 12, …, and loan year 1 is months 1–12, paired with
months 1–12 of NOI. Pre-funded construction interest (an interest reserve,
capitalized interest) is sized on the same calendar: the closing month is
not a month of interest (`_loan_pre_op_months` less `_closing_months`), so a
loan pre-funded to lease-up on a six-month build raises six months, not
seven, and its yearly fees in the budget cover the same months. A
conversion or replacement at loan month N falls in month N + 1. A loan that funds
later (a takeout at stabilization) funds at the start of an operating month
and pays at its end, as before. Before, the closing month carried a full
payment: the operating reserve held at closing came out short by exactly it
(Driftwood $116,336 target, $99,670 held) and year 1 paired 11 months of NOI
with 12 payments.

**Math.** Interest accrues monthly at `rate/12` on the outstanding balance
and is paid at the end of each interest interval, counted from the loan's
first month (semi-annual → loan months 5, 11, 17 …). Principal intervals
count from the first month of the PI phase. `level` keeps the total
payment per principal interval level: `D = B·i / (1 − (1+i)^−n)` with
`i = rate × every / 12`, `n = amort_years × 12 / every`; principal =
`D − interest for the interval`. Monthly/monthly reproduces `_monthly_pmt`
exactly; annual principal with semi-annual coupons gives the level annual
debt service of a bond sizing. Rounding rounds the *cumulative* principal
target to the increment, so the balance never drifts off plan and the last
payment (which clears the balance) stays level. IR / CI phases make no
payments here — still funded up front.

**Sizer = payer.** `_custom_ds_factor(module)` is the monthly-equivalent
debt service per $1: the largest 12-month debt service of the amortizing
phase ÷ 12 (interest-only loans: `rate/12`). The gap-fill `pmt_factor`, the
DSCR cap (closed form `P = NOI/DSCR/12/factor`, DS being linear in P), the
Operating Reserve DS basis, the fixed-debt DSCR total and the DSCR
denominator all read this one factor, so sized DSCR = realised DSCR.

**Cash flow books monthly set-asides (slice B).** The payment calendar
sets *when* interest and principal are paid (and so the balance, the
interest and the payoff), but the cash-flow DS line books the monthly
set-aside toward each payment — interest as it accrues, each principal
payment in equal monthly parts across its interval — the way a bond trustee
or lender collects it (`LoanSchedule.set_aside_by_month`). A bond year's
set-asides equal that year's payments. Why: after the reserve is seeded the
engine treats a month's positive cash flow as distributable and a negative
month as a reserve draw, so a lumpy coupon month would bleed the reserve
and shift distributions. (Slice A booked the payments on their due dates.)
Waterfall DSCR still annualises from rolling 12-month sums if a stabilized
window ever has zero-DS months between payments, and the Stabilization-
anchor validator still compares a payment against the NOI of the months it
covers — both inert while DS is monthly. Prepay penalty and the investor
export's balloon read the schedule's balance.

**Simple-form loans** with a `payments` block are laid out on a schedule
translated from their two-phase carry (construction carry until lease-up,
operation carry after).

**One payment-frequency control (FOLLOWUPS 250 leftover 2).** How often a
loan pays is set once, by `interest_every_months` / `principal_every_months`
("Interest paid" / "Principal paid" in the debt drawer). The simple-carry
phases also store `carry.phases[].payment_frequency`
(monthly/quarterly/annual/at_exit); nothing in the engine reads that per-phase
key (the waterfall reads only a flat carry's top-level `payment_frequency`,
which imported deals may set and the drawer never wrote). The drawer no
longer shows the per-phase selects: the stored value rides along unchanged in
a hidden input, and a loan saved with a non-monthly value is told it never
changed the numbers and pointed to the Payments block. Stored data and every
deal's numbers are unchanged; folding the old values into `payments` would
have changed the numbers of any loan that holds one.

**Issue price → Original Issue Discount.** `source.issue_price_pct` is the
price per $100 of face value (e.g. 94). `source.amount` stays the face (par)
amount — owed, and interest-bearing. The discount `par × (100 − price)/100`
is written as a `{label} — Original Issue Discount` Use (cost category soft,
dev-fee bucket `total_finance_costs`) funded out of par, so cash received is
`par × price/100`. It rides the Total Finance Costs %-of-principal path:
folded into the gap-fill divisor (Sources = Uses in one pass), added at
`par × pct` for pre-sized loans, included in refi net proceeds. A prior
pass's OID row is subtracted before re-deriving it; the row is removed when
the price returns to par or the Source is deleted.

**Issue price above par → Original Issue Premium (FOLLOWUPS 250 leftover 1).**
A price above 100 (up to 150; higher reads as par) is the same row with the
sign flipped: `{label} — Original Issue Premium`, amount
`−par × (price − 100)/100`. The discount rate is simply negative, so every
path above carries it unchanged: the gap-fill divisor grows
(`1 − fc − oid`, `oid < 0`), so the loan is sized smaller — the extra cash
investors pay reduces what must be raised; a pre-sized loan's Uses drop by
`par × premium`; refi net proceeds rise. The loan stays at par (owed and
interest-bearing) and Sources = Uses still holds. The row keeps the
`total_finance_costs` bucket, so finance costs are counted net of the
premium (as with the discount). Elsewhere the signed row reads as it should:
the loan cost summary's arbitrage yield discounts to par + premium and NIC
subtracts it (§2.16); the tax checks' bond proceeds are par + premium
(§2.30). A Use row is the seam, not a second Source: the app's Sources are
its capital stack, and a premium is not a separate funder.

### 2.13 Lien order and loans paid from leftover cash (Dec 2026, FOLLOWUPS 250 D)

**Lien order = Stack Position** (1 = most senior). It already orders the
waterfall's auto debt tiers, capital calls and the levered series; no
separate senior/junior setting.

**Payment types.** On a schedule (default: the carry settings — P&I, IO,
interest reserve, capitalized/accruing interest paid at payoff) or **from
leftover cash** (`source.leftover_cash = {share_pct=100, compounds=false,
rate_pct=<interest_rate_pct>}`), the usual seller-note / soft-loan form.
Forgiveness stays on the exit type (`forgiven`: nothing is repaid).

A leftover-cash loan:
- has **no scheduled payments**: for the engine run its carry reads as
  `none` (`_leftover_cash_carry_overlay` sets the in-memory value without
  dirtying the row and restores it after the run, so switching back brings
  the stored carry back). No debt service, no interest reserve / capitalized
  interest Use, no DSCR load, no amortized payoff item;
- funds shortfalls like any loan (equity first up to Equity Required, then
  loans in stack order, equity last);
- **accrues** interest monthly on the principal it is owed (plus unpaid
  interest when `compounds`), rounded to cents, from the month it funds;
- each month with positive cash (after scheduled debt service, i.e. NCF > 0)
  takes `share_pct` of the cash reaching it, **interest first**, then
  principal; several leftover-cash loans are paid in stack order, each from
  what the one before left;
- at sale is repaid everything still owed (principal + unpaid interest);
  nothing when forgiven.

Same rules in two places: `app/engines/equity_flows.py` (`equity_series`,
the levered IRR and the multi-project rollup) and the waterfall's debt tier
(`_pay_leftover_cash_loan`; interest accrues in
`_accrue_current_period_obligations`). They agree period by period when the
loan's debt tier comes before the equity tiers and there is no asset
management fee (the waterfall takes that first). A loan switched to
leftover cash on a deal with a custom waterfall gets a debt tier right after
the last debt tier. Tests: `tests/engines/test_leftover_cash_loans.py`.

An engine-sized (gap-fill) leftover-cash loan books no capitalized interest
Use for the months before operations: that interest builds up on the loan
and is paid later, like the rest. Junior bond terms (a shared share of the
cash, interest only, lapsing interest, a fee behind the loan) are §2.21.

### 2.14 Linked loans — several loans paid as one issue (Dec 2026, FOLLOWUPS 250 E)

Loans whose `carry.payments.linked_issue` names match (case ignored) are
planned together, e.g. a tax-exempt and a taxable bond series, or a loan's
A and B notes. `carry.payments.payoff_order` (1 = first, default 1) orders
them. A name on one loan alone changes nothing.

- **One level payment.** `linked_principal_plans` (app/engines/loan_schedule.py)
  finds the smallest level total payment `D` per principal interval that
  retires the whole issue by the latest member's final maturity, and each
  member by its own (its amortization term), with no balloon. Each interval
  `D` covers every member's interest on the balances left; the rest is
  principal, to the lowest payoff order first. A member takes no principal
  before its own amortizing phase starts.
- **Rounding.** With the lead member's `principal_round_to` (bonds: $5,000)
  each interval's principal for the issue is rounded after the interest on
  the balances actually left, so every payment is within half a step of `D`
  (how serial maturities are set). The DBC CDCO quote reproduces exactly:
  2027A $14.73M at 7.5% + 2027B $430K at 9%, taxable first, largest year
  $1,275,625 = DBC's reserve.
- **Lead member** (lowest payoff order) sets how often principal is paid for
  the issue; each member keeps its own rate, interest calendar, carry phases
  and final maturity.
- **Engine route.** `_linked_loans_overlay` (cashflow.py), run after the
  phase plan and again after debt sizing, gives each member's carry, for the
  run only, a custom principal schedule (`amortization: custom`, the plan as
  % of its balance at amortization start, zeros holding their place) plus
  `linked_factor` = `largest interval payment / interval months / issue
  principal` (`linked_largest_payment`: with rounded principal, the level
  payment plus up to half a step -- a quote's MADS, $1,275,625 for DBC, not
  the unrounded $1,273,167). Debt service,
  payoff balances, coverage and the levered series read the member's custom
  schedule as for any custom-payment loan (§2.12); the sizer reads
  `linked_factor`, the same for every member, so their debt service adds up
  to the issue's largest payment. Because the plan's shape moves with the
  members' amounts, compute re-plans after sizing and sizes again until the
  factors settle (at most two extra passes). Stored settings are untouched
  (same in-memory mechanism as §2.13). Leftover-cash loans are never linked.

Tests: `tests/engines/test_linked_loans.py`; the whole DBC quote rebuilt as
one deal and read back against its pages: `tests/engines/test_dbc_rebuild.py`
(2027A sized to $14,730,000, DSRF $1,275,625, capitalized interest $571,725,
OID $883,800, underwriter's discount $303,200, Sources = Uses, page 4 debt
service identical 2032-2048 and within one $5,000 piece after, arbitrage
yield / TIC / average coupon / average life to page 2).

### 2.15 Percent caps on what a loan may fund (Dec 2026, FOLLOWUPS 250 F)

`source.fund_caps = [{"buckets": [<cost group>...], "max_pct": X}]`: the
loan may fund at most X% of its own principal of the Uses in those cost
groups (the dev-fee basis buckets, `app/engines/dev_fee.py`
`classify_basis_bucket`: Acquisition, Total Finance Costs, Remaining Soft
Costs, ...). Built for the federal rule that a tax-exempt bond may pay costs
of issuance only up to 2% of its proceeds; works for any similar limit. The
drawer sets one group.

- Applies to an auto-sized (gap-fill) loan, in the closed-form principal
  solve `P · divisor = numerator` (§2.4). A capped group is `G0` (its Use
  rows) plus, for Total Finance Costs, the loan's own %-of-principal finance
  costs `g · P` (they ride the divisor; issue discount excluded). The excess
  `max(0, G0 + g·P − X%·P)` is left out of what the loan covers:
  `P · divisor = numerator − excess`, solved by iteration.
- The excess is funded by the next source: equity, the residual, so
  Sources = Uses holds. The amount is written to `source.fund_cap_excess`
  and shown in the drawer.
- Not applied on the sizer's fallback branches (OpEx-reserve fallback,
  degenerate divisor, no-interest loans) or to fixed-amount loans.

Tests: `tests/engines/test_fund_caps.py`.

### 2.16 Loan cost summary (Dec 2026, FOLLOWUPS 250 G)

Every scheduled loan (and a linked issue, §2.14, as a whole) gets
`source.loan_cost`, written by each compute (`_write_loan_costs`) and shown in
the debt drawer: arbitrage yield, TIC, all-in TIC, NIC, average coupon,
average life, duration (`app/engines/loan_cost.py`).

- **Payments** run to the loan's final payment, not the deal's hold: the
  last amortizing phase's start + its amortization term (a loan that never
  amortizes: its hold term), anything left repaid with the last payment.
  Interest an interest reserve or capitalized-interest phase pre-funds still
  counts, paid on the loan's calendar.
- **Bond conventions:** yields compound semi-annually; a payment in loan
  month `m` falls `(m + 1) / 12` years after the loan starts. Arbitrage yield
  discounts to par − issue discount; TIC also takes off the underwriter's
  discount; all-in TIC takes off every finance cost; NIC = (interest + issue
  and underwriter's discount) / bond-years; duration = Macaulay at the TIC.
  The DBC CDCO quote's page 2 reproduces to the last digit
  (`tests/engines/test_loan_cost.py`).
- **In the app** a loan has one finance-cost figure (its "Total Finance
  Costs" Use), not an underwriter's discount apart from other costs of
  issuance, so TIC = arbitrage yield there and all finance costs go to the
  all-in TIC; the issue discount is the loan's OID Use.
- The arbitrage yield also caps the Operating Reserve's earnings rate when
  "No more than the bonds' yield" is ticked (§3, FOLLOWUPS 250 leftover 3).
  §2.30 still warns when something else held (e.g. float earnings) earns
  more than the bonds' yield; that it does not cap.
- With annual fees (§2.17) the summary adds `all_in_with_fees_pct` (every
  payment and every fee against the cash received) and `total_annual_fees`.

### 2.17 Annual fees charged on a loan's balance (Dec 2026, FOLLOWUPS 285)

Any scheduled debt Source can carry ongoing fees that are a percent of the
loan itself: a credit enhancement (guaranty) fee, servicing, a trustee or
issuer annual fee, a letter-of-credit fee. Generic — nothing is tied to one
lender, and the rates are settings. Engine `app/engines/loan_fees.py`.

`source.annual_fees` is a list (at most 12) of:

| Key | Values | Default |
|---|---|---|
| `label` | text | "Annual fee" |
| `rate_pct` | percent a year, ≥ 0 (capped at 25); 0 only with `min_annual` (a flat fee) | — (no rate = no fee) |
| `basis` | `outstanding` (balance at the start of the month), `original` (face amount), `all_bonds` (FOLLOWUPS 316: the face of every loan in the deal outstanding that month and not marked taxable, e.g. an issuer fee of 5 bp of all series, at least $5,000, 4252 Crenshaw OS p.179; enter it on one loan; sizing and the coverage outputs read it as `original`) | `outstanding` |
| `counts_in_coverage` | true / false | true |
| `applies` | `always`, `until_conversion`, `from_conversion`: read only on a loan that converts (§2.31) | `always` |
| `min_annual` / `max_annual` | dollars a year (FOLLOWUPS 309): the month's charge is held between a twelfth of each, e.g. an issuer fee of 1.5 bp, at least $500, never over $10,000. A floor above the cap drops the floor. The loan's sizing keeps the plain rate, and so does the every-year coverage layout (it is drawn on a stand-in $1M, where a dollar bound has no meaning). A rate of 0 with a floor is a **flat yearly fee** (FOLLOWUPS 316: a trustee's $4,500 a year): paid a twelfth a month, whatever the balance; it does not change the loan's size; a cap on it is dropped | none |

**Defaults change nothing.** No list, or an empty one, charges nothing and
never enters the fee math; the DBC rebuild and every engine test pass
untouched.

**Math.** A fee accrues monthly at `rate / 12` on its basis, in the months
the loan makes payments (carry `io_only` or `pi`), on the same balance path
the cash flow pays (`_loan_fee_charges` lays any loan on
`build_loan_schedule`). Months whose interest is pre-funded (interest
reserve, capitalized interest) carry no fee. Loans paid from leftover cash
(§2.13) carry none.

**Cash.** Every fee, counted or not, is paid with debt service: the
period's `debt_service` includes it, and each fee is its own line item
(category `debt_service`, label `{loan} — {fee}`, `adjustments.loan_fee`).
The "Debt Service" placeholder line item holds the rest, so the category
still sums to the row.

**Coverage (`counts_in_coverage`).** A lender that counts its fees sizes on
a payment of `P × (payment factor + Σ rate / 12)`:

- stabilized-year cap (`dscr_capped`, `dual_constraint`): closed form
  `P = NOI / DSCR / 12 / (factor + fee factor)` — debt service is linear in
  `P`. With no counted fee the existing solve runs, unchanged.
- every-loan-year test (§2.8.1): each year's fee on that year's balance
  joins `_loan_year_ds_per_dollar`, so the cap, the binding year and the
  coverage table all include it.
- a fixed loan's counted fees join `_sum_fixed_debt_ds_annual` (the debt an
  auto-sized loan must also cover).
- the reported DSCR divides by operating debt service plus counted fees on
  the full balance (`_counted_fees_operation_monthly`), so it reads the
  coverage the loan was sized to.

An uncounted fee changes none of those; it is only cash paid.

**Not included (deliberately, for now).** Fees do not enter reserve sizing
(a debt service reserve covers principal and interest), the gap-fill
lease-up carry, the interest reserve, or the bond cost measures other than
the two keys above. A fee with its own start or end (a letter-of-credit fee
that stops when the enhancer changes) is §2.31.

**In the app:** debt drawer → "Yearly fees charged on the loan" (five rows:
fee, % a year, charged on, counts in coverage).

### 2.18 The lender's own NOI for sizing a loan (Dec 2026, FOLLOWUPS 285)

A lender sizes on its underwriting of the property, not the sponsor's pro
forma. Any debt Source can carry the lender's adjustments on
`source.underwriting` (engine `app/engines/underwriting_noi.py`; generic,
every figure a setting):

| Key | Meaning |
|---|---|
| `vacancy_floor_pct` | vacancy of at least this % of potential rent |
| `management_fee_floor_pct` | management fee of at least this % of underwritten income |
| `replacement_reserve_per_unit` | at least this many dollars a unit a year taken out |
| `property_tax_annual` | the lender's tax figure; replaces the deal's (up or down) |
| `other_deduction_annual` | any other haircut (positive lowers NOI) |
| `noi_override_annual` | the lender's NOI itself; replaces all of the above |

**Defaults change nothing.** No block, or nothing set, and the loan is sized
on the deal's NOI exactly as before.

**One NOI for the deal, another for the loan.** The underwritten NOI is used
only inside `_auto_size_debt_modules` for that loan's tests: the coverage
cap (`dscr_capped`, `dual_constraint`, stabilized year or every loan year)
and the loan-to-value value (`NOI / cap rate`). The cash flow, the returns,
the reported NOI and DSCR, and the sizer's own cash needs (lease-up offset,
reserves) keep the pro forma NOI.

**The bridge.** Each floor lowers NOI only by what the deal is short of it,
measured on the deal's stabilized-year figures in today's dollars
(`_underwriting_figures`): rental streams (residential and commercial rent)
for vacancy; the Property Management lines for the fee; the property tax
lines for tax. Which NOI the adjustments apply to decides two of them: the
previous compute's NOI (the normal case — the app computes more than once)
already has the deal's replacement reserve and any legacy scalar property
tax taken out, so only the shortfall is deducted; the first-pass line-item
estimate has neither. The result is written to `source.underwriting_noi`:
`pro_forma_noi`, `rows` (label, signed amount), `underwritten_noi`,
`adjustment_annual`.

**Every-loan-year test.** Each month's projected NOI moves by 1/12 of
`adjustment_annual`, grown at the expense growth rate
(`_lender_noi_by_period`); the coverage table shows the NOI tested.

**Limits, for now.** Only engine-sized (auto-sized) loans are underwritten;
a fixed-amount loan with settings shows no bridge. In NOI income mode there
are no streams or lines to measure floors against: the reserve, the tax
figure, the other deduction and the override still apply. Value for the
loan-to-value test is the lender's `NOI / cap rate` unless the loan sets its
own (§2.19).

**Lender presets.** A loan's settings — rate, coverage, yearly fees (§2.17),
these floors, the sizing tests (§2.19), payment terms — can be saved from the debt drawer as a Source
Vehicle preset (`app/services/lender_program.py`; the organization's for an
org admin, the user's own otherwise). The amount, engine output and one
property's dollar figures (the tax figure, the other deduction, a typed NOI,
an appraised value) are left out. Deal Setup copies a picked preset whole into the loan it
creates, so the next deal's loan is sized the same way; editing the preset
in Settings keeps the extras.

**In the app:** debt drawer → "Lender's own NOI for sizing this loan" (six
boxes and, after a compute, the bridge) and "Save this loan's settings as a
lender preset".

### 2.19 The lender's own sizing tests (Dec 2026, FOLLOWUPS 285)

The sizer takes the lesser of the funding gap, a coverage test and a
loan-to-value test (§2.7, §2.8). By default coverage is tested on the payment
the loan really makes and the value is the lender's NOI at the cap rate. A
lender may test differently; any debt Source can say how on
`source.sizing_tests` (engine `app/engines/sizing_tests.py`; generic, every
figure a setting):

| Key | Meaning |
|---|---|
| `payment` | `"amortizing"`: test coverage on a level paying-down payment, even while the loan pays interest only or on a custom calendar. Absent: the payment the loan makes |
| `amort_years` | paydown term of that test payment (absent: the loan's own, else 30) |
| `rate_addon_pct` | added to the rate for that test only |
| `appraised_value` | a typed value; replaces `NOI / cap rate` |
| `value_cap` | `"purchase_price"` or `"all_costs"`: the value is no higher than that cost |
| `value_cap_addon_pct` | with `"purchase_price"` only, 0-25: the cap is the price plus this percent of it (closing and acquisition costs a lender counts, e.g. Freddie Guide 10.18: up to 3% + 1%). Dropped otherwise |

**Defaults change nothing.** No block, or nothing set, and every test runs
exactly as before. `amort_years` and `rate_addon_pct` mean nothing without
`payment: "amortizing"` and are dropped.

**The tests move; the payments do not.** These settings are read only inside
`_auto_size_debt_modules`. The loan's schedule, its cash debt service, its
yearly fees, the reserves the sizer funds and the reported DSCR are untouched,
so a loan sized on a paying-down test while it pays interest only reports
coverage above its floor in those years.

**The test payment** (`_sizing_test_payment`). Test rate = the loan's
operating rate + the yearly fees that count in coverage (§2.17,
`counts_in_coverage`) + `rate_addon_pct`. Test payment = the level monthly
payment at that rate over the paydown term. The fees are INSIDE the rate (the
agency "sizing rate" method), so they are not added to the payment again as
they are for an as-paid test. The coverage cap is then closed-form,
`P = (NOI / DSCR − fixed debt service) / (12 × test payment per $)`, in
`dscr_capped` and `dual_constraint`. With the every-loan-year test (§2.8.1)
each paying year's own debt service is replaced by twelve test payments, so
the binding year is the tested year with the lowest NOI. NOI is the lender's
(§2.18) when the loan has underwriting settings.

**The value** (`_sizing_value`). The typed appraisal when there is one,
otherwise the lender's `NOI / cap rate`; with `value_cap`, the lesser of that
and the cost named. Purchase price = the use lines in the Acquisition cost
category, times `1 + value_cap_addon_pct / 100` when that is set. All costs =
the sizer's own total of uses. Used wherever the sizer
tests loan-to-value: always in `dual_constraint`; in `dscr_capped` and
`gap_fill` when `source.ltv_pct` is set.

**What each test allowed.** A loan with sizing tests gets
`source.sizing_summary` from every compute: `gap_fill`, `dscr`, `ltv` (the
loan each test allows, whole dollars, before par rounding; null when a test
does not apply), `binding`, `noi`, `dscr_min`, `value`, `value_basis`
(`appraised` / `cap_rate` / `purchase_price` / `all_costs`), `value_addon_pct`
(when the add-on applies), `ltv_pct`, `test_payment`, and for the paying-down
test `test_rate_pct` and `test_amort_years`.

**Limits, for now.** Only engine-sized (auto-sized) loans are tested. A
linked issue (§2.14) is not sized as one combination. Checks across senior
and junior debt together are outputs, not sizing limits (§2.22).

**In the app:** debt drawer → "How the lender tests the loan's size" (five
settings and, after a compute, what each test allowed with the one that set
the loan in bold).

### 2.20 Refinance check at the end of a lender's commitment (Dec 2026, FOLLOWUPS 285)

Agency bond deals pair long bonds with a shorter lender commitment; when it
ends the bonds are tendered and the balance must be refinanced. Any debt
Source can ask the question on `source.refi_test` (engine
`app/engines/refi_test.py`; generic, every figure a setting):

| Key | Meaning |
|---|---|
| `at_year` | loan year the commitment ends (required) |
| `rate_pct` | the rate a new loan would carry: use a cautious one (required) |
| `amort_years` | the new loan's paydown term (default 30) |
| `dscr_min` | its coverage floor (default: this loan's `dscr_min`, else 1.25) |
| `ltv_pct` | optional: its loan-to-value limit |
| `cap_rate_pct` | cap rate for that value (default: `refi_cap_rate_pct`, else the exit cap rate) |
| `added_tax_annual` | property tax added to costs for the test, today's dollars |

**An output only.** No block, or no year and rate, and there is no test.
With one, nothing else moves: not the loan's size, not a payment, not the
cash flow. `_write_refi_tests` runs after sizing and writes
`source.refi_test_result`.

**The test.** Balance = what is still owed after `at_year × 12` loan months
on the loan's own payment terms (`_balance_after_loan_months`). NOI = the
twelve months after that date from the debt-free projection (§2.8.1), the
lender's NOI when the loan has underwriting settings (§2.18); when the
projection ends first, its last twelve months (`noi_from:
"last_projected_year"`). The added tax grows at the expense growth rate to
that year and comes off NOI. New loan by coverage = `NOI tested / DSCR / 12 /
level payment per $` at the test rate and term; by loan-to-value (when
`ltv_pct` and a cap rate exist) = `NOI tested / cap rate × LTV`. The balance
refinances when the lesser is at least the balance. All figures are whole
dollars so the table adds up.

**Result keys.** `year`, `balance`, `noi`, `added_tax`, `noi_tested`,
`rate_pct`, `amort_years`, `dscr_min`, `allowed_dscr`, `allowed_ltv`, `value`,
`ltv_pct`, `cap_rate_pct`, `allowed`, `shortfall`, `passes`, `binding`,
`covers_up_to_rate_pct` (the highest rate, to 0.01%, at which coverage alone
still refinances the balance; null when none does), `noi_from`.

**The check alone moves nothing.** It answers "could it", so a deal can be
judged before the structure is committed. Replacing the loan in the cash flow
on that date is a separate tick on the same block: §2.30.

**In the app:** debt drawer → "Can it be refinanced when the lender's
commitment ends?" (seven settings and, after a compute, the answer; the tick
and the cost of the new loan sit under them).

### 2.21 Junior bonds paid as bond documents pay them (Dec 2026, FOLLOWUPS 285)

Bond deals stack junior pieces behind the senior loan and pay them from a
fixed share of what is left each month, in a set order, with a fee slotted
between them. Four more settings on a leftover-cash loan (§2.13) cover it.
All default to today's behaviour: a loan without them is paid exactly as
§2.13 says.

| `source.leftover_cash` key | Meaning |
|---|---|
| `share_of: "pool"` | `share_pct` is a share of the month's WHOLE leftover cash, shared with the other pool loans: this loan may take up to `pool × share − what was already paid ahead of it this month`. Default: a share of the cash reaching the loan |
| `pays: "interest"` | only interest is paid from cash; principal is repaid at sale. Default: interest, then principal |
| `cumulative: false` | interest not paid in its month lapses. Default true: it builds up and is caught up |
| `fee_after` | `{label, annual_amount, growth_pct, growth_years, cumulative, revenue_pct}`: a yearly fee paid right behind this loan and ahead of the next one. A twelfth of the year's amount is due each month from the month the loan funds; it grows `growth_pct` a year (for `growth_years` years; blank = every year). `revenue_pct` (FOLLOWUPS 309, at most 25) adds that percent of the month's effective gross income, e.g. a property manager's 1% incentive fee; with no amount the fee is only that percent. An unpaid month lapses unless `cumulative` |

**The pool.** The month's leftover cash (after scheduled debt service and,
in the waterfall, found money) is fixed before any junior is paid. Each pool
loan in stack order, then its fee, takes what it is owed up to the pool
share less everything taken before it. Three juniors at 75% therefore share
75% of the cash between them and the owner keeps 25%; without `pool` each
would take 75% of what the one before left.

**Order within a month.** Loan (interest, then principal unless
`pays: "interest"`), then its fee, then the next loan. At sale each loan is
repaid what it is still owed, and a fee still owed (cumulative, or that
month's) is paid behind its loan. Lapsing happens after each month that is
not the sale.

**Outputs.** A loan with a fee gets `source.leftover_cash_fee_paid =
{label, total, by_year}` from every waterfall run (deal-only: presets and
edits never carry it). The fee comes out of the cash before the tiers
below, so it lowers the owner's distributions; it is not a line in NOI.

Same rules in both places (`equity_series` and the waterfall's
`_pay_leftover_cash_loan` / `_pay_leftover_fee` /
`_lapse_leftover_obligations`, sharing `leftover_cash_budget` and
`LeftoverPool`). Tests: `tests/engines/test_junior_bonds.py` (the Freddie
reference ten-year table to the dollar at 75%, and 85%).

**In the app:** debt drawer, payment type "from leftover cash" → "Junior
bond terms".

**Validation rebuild.** `tests/engines/test_crenshaw_rebuild.py` enters a
real Freddie Mac-enhanced 501(c)(3) closing (4252 Crenshaw, Los Angeles,
12/2025) with these settings and reads it back against the official
statement: sources and uses to the cent, the last junior piece sized by the
engine to the document's amount, the senior bonds' payments by year, and
the junior payment order. The statement does not disclose rents, Freddie's
fee rates or the junior coupons; those are labelled assumptions in the test.
`tests/engines/test_os_rebuilds.py` (FOLLOWUPS 308) does the same for the
other three: Elliot Baymeadows (Jacksonville, 7/2025, 75% share, tender in
year 10), Evergreen Heights (San Jose, 9/2026, 85% share, interest-only
bullet) and Paddock Club & Fairways (Columbia SC, 3/2025, two properties
entered as one). All three match to the cent: every use, the Class A
discount, Class B sized to its par (part of it issued in kind for the
purchase rights), the senior payments by bond year and the balance owed when
the ten years end. Entering a long bond with a short sinking fund: give the
amortizing phase a long term (the bond's), or the remaining balance falls due
as a scheduled payment at the end of the phase. Entered since FOLLOWUPS 309:
the property manager's 1% incentive fee paid from Available Cash Flow
(Elliot, behind Class A, paid in full; Paddock, with the asset manager fee
behind the Subordinate Bonds, which at the assumed rents take the whole
share) and Paddock's issuer fee floor and cap (1.5 bp of $67M is $10,050; it
pays $10,000). Not entered: the incentive fee's $2,500 a month floor with the
management fee, which never binds at these rents. The ready-made bond
templates pay the senior bonds monthly (Steph 12-20: in the precedents the
borrower pays the servicer monthly and the holders are paid twice a year from
those deposits; twice a year stays an option on the loan). Twice-yearly
payments left the junior pool short in those months: a month whose leftover
cash is negative gives the pool nothing rather than netting against the
other months. The rebuilds keep the holders' twice-yearly schedule because
they check it by bond year. A sixth Freddie closing,
Clipper Cove (Boynton Beach FL, 5/2026, from Steph's EMMA download 12-20),
joins the same test and matches the same way: interest only until its first
of three sinking fund dates, a $52,035,000 balloon, Class B sized to its par
with $7,000,000 issued in kind, the 0.5% incentive fee behind Class A and
the $200,000 administrator fee behind Class B. Its share of Available Cash
Flow is not printed (75% assumed). The junior papers' own rules (reserves' earnings, target paydown, current-pay
rate, overdue spread, surplus, several fees and a deposit) are §2.34.

A fifth rebuild (`tests/engines/test_os_rebuild_nyc_pact.py`) checks the first
closing with a large taxable series: NYC HDC Housing Impact Bonds 2025 C/D
(PACT Metro North and Ocean Hill/Stuyvesant Gardens, Freddie Mac standby
enhancement on about 90% of each property's loans). Each loan entered at its
printed all-in rate with the 0.20% servicing fee on original principal as a
yearly fee: five years of interest, then the forty-year level payment, the
flat fee, the balance at the sale, and the $2,943,589 Revenue Account deposit
(one month's interest plus one level payment) all match. The statement
discloses no budget, rents or tax credit equity, so only the loans are checked. Paddock's printed uses foot
one dollar over its printed sources; the rebuild carries the dollar.

### 2.22 Limits across all the loans together (Dec 2026, FOLLOWUPS 285)

A senior lender often limits what may sit beside and behind its loan. Any
scheduled debt Source can carry those limits on `source.stack_tests` (engine
`app/engines/stack_tests.py`; generic, every figure a setting):

| Key | Meaning |
|---|---|
| `taxable_share_max_pct` | the most of this lender's own financing that may be taxable |
| `combined_dscr_min` | NOI over the payments of every scheduled loan, at least |
| `combined_ltv_max_pct` | every scheduled loan over the value, at most |

and two marks any loan may carry: `source.tax_status` (`"taxable"` /
`"tax_exempt"`) and `source.financing_group` (a name; loans sharing it,
whatever the case, are one financing from one lender).

**An output only.** No block, or no limit set, and there is no check. With
one, nothing else moves: not a loan's size, not a payment, not the cash
flow. `_write_stack_tests` runs after sizing and writes
`source.stack_test_result` on the loan that carries the limits.

**Which loans count where.** Bridges are left out. The tested loan and the
scheduled loans in its financing group are "this lender's financing": the
taxable share is the taxable ones over that total. Every other scheduled
loan joins them for combined coverage and loan-to-value. Loans paid from
leftover cash (§2.13, §2.21) have no payment to cover: they are listed, and
counted only in an all-debt loan-to-value figure that has no limit.

**The figures.** NOI = the first twelve stabilized months of the debt-free
projection (§2.8.1), the lender's NOI when the tested loan has underwriting
settings (§2.18). Each scheduled loan's yearly payment = the lender's
paying-down test payment when the loan has one (§2.19, fees inside the
rate), otherwise the highest full loan year of what it pays, counted fees
included (so an interest-only loan is counted at its paying-down years, and
a balloon inside the hold counts in full). Value = the tested loan's own
(typed appraisal or cap at cost, §2.19), else that NOI at
`refi_cap_rate_pct` or the exit cap rate. At a limit exactly passes.

**Result keys.** `noi`, `value`, `value_basis`, `group_amount`,
`group_dscr`, `group_ltv_pct`, `taxable_amount`, `taxable_share_pct`,
`taxable_share_max_pct`, `taxable_ok`, `scheduled_amount`,
`scheduled_payment`, `combined_dscr`, `combined_dscr_min`, `dscr_ok`,
`combined_ltv_pct`, `combined_ltv_max_pct`, `ltv_ok`,
`leftover_cash_amount`, `all_debt_amount`, `all_debt_ltv_pct`, `passes`
(null when no set check could be measured), and `rows`: one per loan in
lien order after the tested one (`label`, `role`, `amount`, `share_pct` of
all debt, `rate_pct`, `annual_payment`, `tax_status`), which is the deal's
loan structure table.

**Not modelled.** The limits do not size anything: a stack that fails is
shown failing. Maturity and "interest may not accrue" rules for junior
loans are not checked.

**In the app:** debt drawer → "Limits across all the loans together" (the
two marks, three limits and, after a compute, the table of loans with each
check's verdict). Presets keep the limits and marks.

### 2.23 How a loan's amount is set, and ready-made financing templates (Dec 2026, FOLLOWUPS 285)

Three ways, chosen per loan (debt drawer → "Amount"). None chosen = today:
the loan is engine-sized only if Deal Setup or a preset made it so.

| Way | Stored on `source` | What the engine does |
|---|---|---|
| Sized by the app | `auto_size: true` | A loan with scheduled payments: the sizer (§2.8, §2.19). A loan paid from leftover cash (§2.13): the **gap junior** rule below. |
| A set amount | `auto_size: false`, `amount` | Used as it stands. |
| A percent of the purchase price | `auto_size: false`, `amount_pct_of_price` | `amount` = purchase price (the acquisition-category use lines) × percent, rounded down to `par_round_to`. Set before sizing on every compute, so it follows the price. Ignored on an engine-sized loan. |

**Gap junior.** An engine-sized loan paid from leftover cash has no payment
to test, so the sizer skips it. At the end of debt sizing, when every other
loan and every engine-written Use is final and before equity is sized, the
first such loan in lien order takes `max(0, all non-exit costs - every other
source)`, rounded down to its `par_round_to`; a gap under $1 is nothing; any
further such loan gets 0. "Every other source" leaves out engine-sized equity
and deferred fee (they come after), bridges and loans another loan retires,
and float earnings. It carries no finance-cost or issue-discount Use and no
capitalized interest. Consequence, cheapest money first: when the senior
loan's tests do not bind, the senior fills the costs and the gap junior is
only what par rounding leaves.

**Placeholder mark.** `source.placeholder_note` (free text) marks a loan
whose numbers no lender has confirmed. The Sources list shows a "placeholder
numbers" tag and the drawer a note with a "a lender has confirmed these
numbers" tick that removes it on save. It changes no arithmetic. Presets and
saved templates keep it.

**A template loan that stands in for Deal Setup's loan.**
`source.stands_in_for: "<debt type>"` (for example `permanent_debt`) on a
loan that came with a Scenario Template tells Deal Setup not to create its
own "(auto)" loan for that debt type. The drawer never writes or clears it.
A loan's `exit_terms.vehicle` now survives exports, templates and snapshots,
so a template loan keeps its own way out ("sale") instead of being paired
with another loan as its takeout.

**Ready-made templates.** A template definition is a JSON file (`name`,
`description`, `project_type`, `template_json` in the shape "Save as
template" stores); `scripts/seed_scenario_template.py --org <slug> --file
<json> [--replace]` puts it into an organization (one-shot, idempotent by
name). `scripts/templates/agency_bond_deal.json` is the first: senior
credit-enhanced bonds sized by the lender's tests, a taxable loan and two
mezzanine pieces as percents of the price, a sponsor piece as the gap
junior, owner equity as the last resort. Every figure in it is a typed
setting and marked placeholder; nothing in `app/` names a lender or a deal.
`scripts/templates/agency_bond_new_construction.json` is the second, for a
building still to be built (2.31): one senior bond loan that stands in for
the automatic construction-to-permanent loan (interest from the budget until
lease-up starts, interest only until lease-up ends, then paying down), a
letter of credit fee charged until it converts at `operation_stabilized`,
the conversion tested at the coverage and loan-to-value it was sized on with
the pay-down ticked, the value capped at all costs, and a junior bond piece
as the gap. The junior piece is issued at closing as well (charged interest
on its whole amount from the first month, 2.27) and raises 24 months of its
own interest, which pays it while the building goes up and leases (2.28;
Steph 12-18: the new-construction template only; the months are a
placeholder to set to the deal's schedule). Tests:
`tests/api/test_bond_construction_template.py`.
`scripts/templates/agency_bond_deal_variable.json` is the third (Steph's
pick 12-19): the first template with its senior bonds on a variable rate
(2.31). They float on SIFMA (3.00% assumed, plus 0.10% for remarketing)
under a five-year cap at 5.00% that costs 1% of the bonds, with 125% of the
next cap's cost set aside over each cap's term; a 0.20% liquidity fee joins
the yearly fees; the lender tests them at the rate plus the fees plus 2%
(6.05%, which covers the capped rate with its fees); interest is paid
monthly. The rest of the stack is the first template's, unchanged. Every
figure is a placeholder (Freddie does not publish its fee levels). On the
same OM the floating senior comes out smaller than the fixed one (tested at
6.05% against 5.25%) and the sponsor piece fills the difference. Both acquisition templates (the first and the third) hold six months of
property tax (the OM's own tax line, else 1% of the price) in a tax escrow
on the senior bonds, handed back twelve months in, with the exemption taken
to reach back to closing, so the deal pays no property tax (2.33; a
placeholder). Tests: `tests/api/test_bond_variable_template.py`.

**The template's own hold** (FOLLOWUPS 304). The engine models the deal over
the term of its initial financing, not what happens after it (Steph
12-20). A template may set `template_json.hold_years` (whole years, 1-40):
"Build the deal" then lays the timeline so closing to the end of the hold is
that many years (`app/services/om_build.timeline_specs`: the stabilized
years take what the steps between closing and them leave, at least one
year). Without it the organization's usual timeline is used (five years by
default), as before. Both acquisition bond templates set 10, the bonds'
term; the new-construction template sets 12, its bonds' term (issued at
closing, so pre-development, building and lease-up come out of the 12
years). A deal made on the New Deal form (or from an OM without the
one-click build) with such a template gets the same length on its seeded
stabilized step (`om_build.fit_seeded_hold`, with the deal type's default
steps between), and the timeline step keeps it when a sale is picked and no
stabilized length is typed; seeded without a template it is five years, as
before. Changing the building or lease-up length afterwards moves the sale.
A template saved from a deal does not carry it.

**A template on the New Deal form.** `POST /ui/deals/create` applies the
picked template before the default GP/LP equity is added (a template with
its own equity gets no default pair) and then attaches every source of the
new deal to its property (`deal_property.attach_unattached`), as the OM
build does. Before Dec 2026 the form added the default pair first and left
the template's sources attached to no property, so the engine never saw
them.

**Stored cost lines and their phase.** The engine writes its lease-up
reserve line ("Operating Deficit Reserve") with `phase="lease_up"`, and
older paths stored milestone keys; neither is in `UseLinePhase`.
`UseLineStored` (the base of `UseLineRead`, of the JSON import row and of
the restore helper) accepts any stored phase, so the cost-line list, the
JSON export and each Calculate's snapshot work on a deal that has such a
line. `UseLineCreate` / `UseLineUpdate` still take only the listed phases.

### 2.24 What the sponsor's side receives (Dec 2026, FOLLOWUPS 285)

An output table, written by the waterfall engine at the end of every run to
`OperationalOutputs.sponsor_earnings` (default project's row; `None` when
there is nothing to show). It reports what the run paid; it changes no
arithmetic. Builder: `app/engines/sponsor_earnings.py`.

**Received** (one row per source, a closing column and one column per
projection year, where months 0-11 are year 1 and the last year holds the sale):

| Row | From |
|---|---|
| Developer fee paid at closing | The auto developer-fee and acquisition-fee Use lines, less the deferred developer fee |
| Deferred developer fee | The waterfall's paydowns of the deferred fee |
| Asset management fee | The fee the waterfall takes ahead of its tiers (`asset_mgmt_fee_pct` of each period's distributable cash, the sale period included) |
| A fee behind a junior loan | `leftover_cash.fee_after` payments, only when the fee has `to_sponsor: true` |
| Payments on a loan the sponsor holds | Waterfall payments (leftover-cash payments and the payoff) on a debt module with `source.held_by_sponsor: true` |
| Owner's share of leftover cash and sale proceeds | The GP side's positive waterfall cash flows |

**Paid in:** the owner's (GP) cash contributions by year, and what the
waterfall drew on each loan the sponsor holds (at closing). The waterfall
draws loans only for the months that run short, last loan last, so a loan
at the bottom of the stack is drawn for less than its amount in Sources
when the costs include money the cash flow never spends (an operating
reserve larger than the shortfalls). The undrawn part earns no interest and
is not repaid; the table says so in `notes`. `net_total` = received total less
paid-in total, as shown (whole dollars).

**Keys.** `years`, `received` and `paid_in` (rows of `label`, `kind`,
`at_close`, `by_year`, `total`), `received_at_close`, `received_by_year`,
`received_total`, `paid_in_at_close`, `paid_in_by_year`, `paid_in_total`,
`net_total`, `notes`. Kinds: `fee_at_close`, `deferred_fee`,
`asset_mgmt_fee`, `fee_behind_loan`, `loan_held`, `owner`.

**Not counted.** Property management (an operating expense; the app does
not know whether the manager is an affiliate). The scheduled payments of a
sponsor-held loan that is not paid from leftover cash (only its payoff
reaches the waterfall; the table says so in `notes`). Closing fees to the
sponsor other than the developer / acquisition fee lines. LP investors are
not the sponsor.

**Known inconsistency, not changed here.** The waterfall takes the asset
management fee before its tiers; the levered return series
(`equity_flows.equity_series`) does not deduct it.

**In the app:** Owner's profit panel → "What the sponsor's side receives".
The two marks are ticks on a loan's edit form ("The sponsor or its
affiliate holds this loan"; on the fee behind a junior loan, "This fee is
paid to the sponsor or its affiliate"). Presets and templates keep them.

### 2.25 Where each year's cash goes (Dec 2026, FOLLOWUPS 285)

An output table, written by the waterfall engine with §2.24 to
`OperationalOutputs.yearly_cash`. It reports the run; it changes no
arithmetic. Builder: `app/engines/yearly_cash.py`. Years as in §2.24.

**Top half, the cash there was** (rows `available`, every month added up):
`noi` = NOI before the replacement reserve (`noi + capex_reserve`, since
the cash flow's NOI is already after the reserve); `reserve`;
`scheduled_loans` = the cash flow's debt service (scheduled payments and
yearly fees, negative); `one_time` = a month's net cash flow beyond
`noi - debt_service` (closing costs out, sale proceeds in, net of the
payoffs the cash flow itself books); `put_in` = the months that ran short
(negative net cash flow), covered by loans and owner cash; `found_money`.
Rows that are zero every year are left out (NOI stays). Each year's column
adds to `hand_out_by_year` = the months with cash left, plus found money.

**Bottom half, who was paid** (rows `paid`, in the waterfall's order):
`asset_mgmt_fee`, then each module the tiers paid (`loan` or `owner`), a
`fee` behind a junior loan right after that loan, the `deferred_fee`. A
scheduled loan appears here only with its payoff at sale. `left_by_year` =
handed out less paid (zero when the last tier takes the remainder).

**Coverage each year, for all the debt** (key `coverage`; the outline's
"coverage table by year: senior only and all debt"). For each projection
year, NOI (after the replacement reserve, every property added up) over
what the loans are due:

```
row 1  "Loans with scheduled payments" = NOI / the cash flow's debt service
                                         (scheduled payments and yearly fees)
row n  "Through <loan>"                = NOI / (row n-1's due + the interest
                                         that loan was charged that year)
```

one row per loan paid from leftover cash, in lien order, so the last row
is all the debt. The interest a leftover-cash loan is charged is what the
waterfall added to what it is owed each month (its rate on its balance,
`ModuleState.interest_by_period`), whether or not there was cash to pay
it. Such a loan is owed only out of cash that is there, so a figure near
or under 1.00x says how thin the cash is, not that a payment was missed. A
fee behind a junior loan is not counted. `lowest_year` marks each row's
lowest full year (twelve months; a part year at the start or the sale is
left out unless there is no full year). A year with nothing due or no NOI
has no figure. The loan drawer's "Coverage by loan year" (§2.8.1) is the
senior lender's own test, on the lender's NOI and loan years; this table
is the deal's cash, on projection years.

**In the app:** Owner's profit panel → "Where each year's cash goes", with
the coverage rows under it. **In the workbook:** the "Financing Tables"
sheet (`app/exporters/financing_tables.py`), added to the internal,
investor and lender workbooks of a deal that has a lender program result,
a loan paid from leftover cash, a reserve fund, sponsor earnings or a
reserve account. It copies the stored tables as plain numbers: the loans,
how a tested loan was sized, coverage by loan year, a shared loan by
property, the limits across the loans, the refinance check, this table,
§2.24 and §2.29's account. A deal with none of these gets no such sheet.

### 2.26 Several properties under one issue (Dec 2026, FOLLOWUPS 285)

One deal, several properties (Projects), one shared set of loans. The
sizing side is the "Shared Sources" design at the top of this document:
each property sizes its own share of every shared loan on its own numbers,
and the loan is the sum. That holds for all three ways a loan's amount is
set (§2.23): the senior by each property's own lender tests, a percent of
each property's own purchase price, the gap junior by each property's own
costs. Proven by `tests/engines/test_pooled_issue.py`: a deal over two
properties equals the two financed apart, added up.

**The waterfall, a month at a time (changed Dec 2026).** A deal with N
properties has N cash flow rows a month. Per month, in this order:

1. The month's money is put in for every row that ran short (capital
   calls), in row order.
2. Interest on loans paid from leftover cash, the fee behind such a loan
   and preferred return on equity build up **once** (before: once per row,
   so N times a month).
3. Found money: every property's `found_money_periods` for the month is
   added up and released once, with the month's first row (before: one
   arbitrary property's amount, once per row).
4. Each row's cash goes through the tiers. Loan and equity balances are
   shared, so what one row leaves unpaid the next row meets: a loan's
   share of leftover cash over the month's rows equals its share of the
   month's cash.
5. What lapses (non-cumulative interest and fees) does so after the
   month's last row, and not in a month with a sale row.

**Payoff at sale.** A scheduled loan's payoff (`payoff_fraction` of what
it funded) is worked out the first time a sale row reaches it and paid
down by each sale row (`ModuleState.exit_due`). Before, the fraction was
applied again to whatever an earlier sale row left unpaid, which overpaid
an amortizing shared loan. One sale row (every single-property deal): the
same number as before.

**What one issue has only one of.** The fee behind a junior loan (§2.21)
is one fee for the issue, where two separate deals would each pay one.

**The loan's amount is the sum, and now stays the sum (fixed Dec 2026).**
After the last property's pass `compute_cash_flows` sets a shared loan's
`source["amount"]` to the sum of the properties' shares. That write was
never flushed, the session does not flush on its own, and the waterfall
(which Calculate runs next, in the same transaction) reloads every loan
from the database: so in a real Calculate the loan kept the LAST property's
share as its amount. Every live several-property deal showed it (one bond:
$5.4M stored against $52.7M of shares). `compute_cash_flows` now flushes
before it returns. The pooled test runs the two engines in Calculate's
order (no commit between) so this cannot come back unseen.

**A property joins a deal (Dec 2026).** `app/services/deal_property.py`
is the one body behind the builder's "Add project" drawer and behind
"Build the deal" on an OM review page with an existing deal picked. A
shared source gets a junction row for the new property with amount 0 and
the source's own `auto_size`; the engine sizes the property's share on its
own numbers. From an OM the property joins every source the deal has
(sources attached to no property stay out, as the engine already ignores
them), takes the first property's deal-wide assumptions, lays its own
timeline from the offer date and brings its own rent roll and expenses.
A one-property deal that has never been calculated gets its junction rows
first (the engine writes them only while a deal has one property). A new
deal built from a saved template now has the template's sources attached
to its property at once; before, with an automatic loan beside them, they
were left out and a stand-in owner took their place.

**Each property's results, and the issue's (Dec 2026).** Every
property's pass writes the same result keys on a shared loan, so only the
last property's used to survive. Now, on a loan attached to two or more
computed properties (`app/engines/issue_summary.py`, called from
`compute_cash_flows` after the loop):

- `source["results_by_project"]`: per project id, that property's name,
  share of the loan and every result key as its own pass wrote it
  (`sizing_summary`, `coverage_by_year`, `dscr_binding_year`,
  `underwriting_noi`, `refi_test_result`, `stack_test_result`, `loan_cost`,
  `binding_constraint`).
- `source["issue_summary"]`: one row per property (share, percent of the
  loan, which test set it, NOI, value), the totals, and the lender's-NOI
  bridge added up.
- The loan's own result keys become the issue's. `sizing_summary`: what
  each test allows, added up over the properties, with `binding` =
  `by_property` when the properties' own differ (the loan is the sum of
  each property's smallest, not the smallest of the sums).
  `coverage_by_year`: NOI and debt service added up by loan year.
  `stack_test_result`: the whole-stack checks run again on the added-up
  loans, NOI and value, against the same limits. `refi_test_result`: the
  added-up balance against the added-up new loan (each property's own
  allowed loan, summed: the cautious reading). A table that any one
  property lacks is not shown for the issue; a missing limit on one
  property is "no limit" for the sum, never zero.
- Left as the last pass wrote them: `underwriting_noi` (the engine reads
  it while sizing), `loan_cost` (rates) and `binding_constraint`.

A loan on one property gets neither key, and its results are exactly as
before. The loan drawer shows a "By property" table and says its result
tables are for all the properties together.

**Limits.** Properties that sell in different months: the whole shared
loan is still due at the first sale (no release price per property yet).
A row's leftover cash is not netted against another property's shortfall
in the same month. (`total_project_cost` in the waterfall is every
property's added up since FOLLOWUPS 404; see §7.1.)

### 2.27 A reserve held with a loan and handed back (Dec 2026, FOLLOWUPS 285)

**Today (no loan marked), unchanged.** The Operating Reserve is a cost the
sources cover, but it is "balance-only": the cash flow never pays it out
and never returns it. Only the months that run short draw money, so
sources raised exceed money spent by the unspent reserve, and the
waterfall leaves the last loan in the stack drawn for that much less (it
earns no interest on it and is not repaid it).

**With a loan marked `source.reserve_returned_at_payoff: true`** (Steph
12-17: "Return it at the end of the Term of the bond. This may be sale, may
be a refinance, we don't care."): after a property's monthly rows are
built, `_hold_reserve_until_payoff` works out the unspent part,

`held = min(Operating Reserve line, all non-exit costs - sum of the short months)`

and, when it is at least $1, books two capital events: "Operating Reserve
- deposit held" (outflow) in the first month and "Operating Reserve -
handed back" (inflow) in the month the marked loan is paid off
(`_payoff_row`): the first month of the loan that refinances it, else the
sale month (the last month when there is no sale). Net cash flow moves by the same amounts; nothing else does. Every
source is then drawn in full at closing, as bonds issued at closing are,
and the reserve reaches the waterfall with the sale proceeds. Total project
cost is taken before the deposit, so it is not counted as spending. Sizing
is untouched. One marked loan is enough; it says where the reserve sits,
not how much. Each property of a multi-property deal holds and returns its
own.

**Interest paid from the budget (Dec 2026).** The same marked loan also
settles the other cost the cash flow never spends. A loan pays nothing in
its pre-funded months, so the "Interest Reserve" line was raised by the
sources and never left the cash flow: the last loan in the stack stayed
under-drawn by it, and a junior loan paid from leftover cash earned interest
on less than its amount (found by the CDC of Oregon rebuild, on the
new-construction template: about 15% of the junior piece). With a loan
marked, `_set_aside_prefunded_interest` books

`set aside = min(Interest Reserve line, never spent - held)`

as one capital event, "Interest Reserve - set aside at closing" (outflow,
detail `interest_set_aside`), in the first month. It is not handed back:
it is what the pre-funded months' interest was paid from. `never spent` is
all non-exit costs less the short months, read before either booking, so
interest the short months already paid for (lease-up interest met from the
later draws) is not set aside twice. No marked loan: nothing changes.

**Lease-up rent while interest is paid from the budget (Dec 2026).** For
an ordinary construction loan the reserves spec sweeps lease-up NOI "to
principal" in the months its interest is pre-funded (`LUR Sweep to
Principal`, a cash outflow; the Interest Reserve itself never leaves the
cash flow, so the two roughly offset). Bonds take no paydown from rent,
and with a loan marked the pre-funded interest has already left in cash at
closing, so the sweep would take the rent a second time (the CDC of Oregon
rebuild: $98,253 of the Tower's lease-up rent gone). With a loan marked on
the property there is no sweep: the rent stays in the cash flow and
reaches the junior loans and the owner like any other month's.

**A marked loan paid from leftover cash (Dec 2026).** Ordinarily such a
loan is charged interest on what it has funded so far, and as the last
loan in the stack it funds as the costs fall due. Bonds issued at closing
owe interest on every dollar from the first month, drawn or not (the
proceeds sit in the project fund). With the mark on the junior loan
itself, `interest_base` charges it on its whole amount less any principal
repaid, from the first month (the waterfall and the equity series alike).
At the sale it is still repaid what it funded. Pair it with a reserve
fund that pays its interest (2.28) to carry it through construction.

**Not modelled.** Other reserves (lease-up, deficit) are not returned.
`cumulative_cash_flow` (the capital balance) is left as it was. The
proceeds waiting in the project fund earn nothing here (float earnings
are their own setting).

**CDC of Oregon rebuild.** `tests/engines/test_cdco_rebuild.py` enters the
working structure of `freddie-ce-bible/11-cdco-v6-financing-sketch.md`
(two bought properties sharing one senior loan, a third on a forward
commitment, one junior loan across all three, a grant) with generic
settings and reads the engine's sizing, closing costs and yearly cash back
against the sketch. Its module note lists what matches and what differs.
Its last test adds the fourth building of `12-cdco-v6-plus-p4.md` (68 new
units on a second forward commitment) and matches that sketch too.

**Lease-up months a loan payment is not covered (Dec 2026).** When a loan's
interest is paid from the budget only until lease-up starts, the first
lease-up months can earn less than the payment. With no loan marked,
unchanged: the cash flow shows the shortfall, the waterfall draws it from
sources not yet drawn in full, and no cost line is sized for those months
(the Operating Deficit Reserve is operating costs less rent). With a loan
marked on the property, the same reserve also holds the loan payments rent
cannot cover (see "Operating Deficit Reserve", bond deals), the loans that
fill the gap raise it, the short months draw on it, and all of the
pre-funded interest is set aside. The rebuild: $101,532 on the Tower
against $101,596 of short months, $163,082 on P4 against $161,317; the
$1,764 P4 does not use is held and handed back ("Operating Deficit Reserve
- unused part held / handed back", in the first month and the month the
marked loan is paid off). Steph 12-18: enhance the lease-up reserve math
that exists, do not start over.

**In the app:** debt drawer → Amount → "This loan is issued in full at
closing (bonds)...". Presets and templates keep it; the bond templates
mark their senior bonds; the new-construction one its junior bonds too.

### 2.28 A reserve fund held for one loan (Dec 2026, FOLLOWUPS 290)

A bond series often carries its own debt service reserve fund: raised with
the bonds at closing, held for that series alone, released when it is
redeemed. Steph 12-17: buildings are bought with no reserves, so a reserve
is "built out of debt proceeds"; the bonds' reserve fund is borrowed money
"usually released when the bonds are redeemed". This is separate from the
one deal-wide Operating Reserve of 2.27; a deal can have both (the
precedent had two debt service reserves and an operating reserve fund).

**Settings** (`app/engines/reserve_fund.py`, pure), on the loan:

```jsonc
"reserve_fund": {"months": 12}        // months of this loan's own payments (0 < months <= 60)
"reserve_fund": {"amount": 428625}    // or a set dollar amount; wins when both are given
```

No block (the default) = no fund and nothing changes.

**Size.** `amount`, else `yearly payment x months / 12`, in whole dollars.
The yearly payment is the loan's largest year of scheduled payments
(`_loan_year_ds_per_dollar x amount`); a loan paid from leftover cash has no
scheduled payment, so it is `amount x stated rate` (the precedent: a year of
interest, $428,625 on $5,715,000 at 7.5% and $192,150 on $2,135,000 at 9%).

**Raised at closing.** `_write_reserve_fund_lines` keeps one cost line per
loan and property, "<loan> — Reserve Fund" (tied to the loan by
`source_capital_module_id`, in the loan's start phase, paid on its first
day). It is an ordinary cost: a real outflow, counted in total project
cost, so the sources are sized to raise it. The line is written three
times in a property's pass: before sizing, on the amounts as they stand;
once every loan with scheduled payments is sized; and for a loan that
fills the gap, in a short loop with `_size_gap_juniors` (the loan raises
its own fund, the fund is measured on the loan) until the loan stops
moving by more than $1. A loan sized by its lender's tests does not depend
on the costs, so its fund is exact in one pass. Whenever a line moves
inside the sizer, the pass returns `needs_recompute` and Calculate runs
another (loans sized before it saw the old figure).

**Released at payoff.** `_release_reserve_funds` books one inflow,
"<loan> — Reserve Fund released", for the same dollars: in the first month
of the loan that refinances it, else the sale month, else the last month.
Net cash flow rises by it, so it reaches the waterfall with that month's
cash.

**Several properties, one loan** (2.26). Months of payments need no split:
each property's line is measured on its own share of the loan, and the
lines add up to the two financed apart. A set amount is one fund for the
whole loan: each property's line is `amount x its share of the loan`
(evenly until the loan has an amount), so the lines add up to the figure
entered. The split follows the shares, so it settles one pass after they do.

**A fund that pays the loan's interest (Dec 2026).** `"pays_interest":
true` on a loan paid from leftover cash turns the fund into capitalized
interest (the CDC of Oregon sketch: "a year of junior interest" raised with
the junior bonds and spent on their first year). Sized and raised exactly
as above. Then, each month, right after the loan's interest is charged,
the fund pays what is owed (`fund_pays`) until it is used up, ahead of and
outside the leftover cash: the loan takes nothing from the pool in those
months, so the cash goes on to the loans behind it and the owner. Interest
the fund pays is not counted as due from the property in the all-debt
coverage rows (as a senior loan's interest paid from the budget is not).
Nothing is handed back at payoff (`_release_reserve_funds` skips it); what
is still in the fund at the sale counts against what the loan is owed.
Same rule in the waterfall (`ModuleState.fund_left`) and the equity series
(`Funder.fund_left`), both from `fund_paying_interest`. Off by default; on
a loan with scheduled payments the mark does nothing (its interest is
pre-funded on its payment schedule instead). Tests:
`tests/engines/test_reserve_fund.py`, `tests/engines/test_cdco_rebuild.py`.

**Not modelled.** The fund earns nothing. It never covers an operating
shortfall or a missed payment (restricted cash). It is not paid down as
the loan amortizes. A fund that pays interest and is not used up when its
loan is forgiven (not repaid) at the sale is not handed back. On a loan
several properties share, a set-amount fund that pays interest is credited
in full in each property's own levered return (the deal's is right).

**In the app:** debt drawer → Amount → "A reserve fund held for this
loan" (months, or a set amount, and a tick for a fund that pays the loan's
interest). Presets and templates keep the months and the tick and
drop the dollar amount (one deal's figure). The bond template gives each
mezzanine series a year of interest, as a placeholder.

### 2.29 The replacement reserve as an account (Dec 2026, FOLLOWUPS 290)

**Without a plan (the default), unchanged.** The replacement reserve is the
per-unit amount of section 5 ("CapEx Reserve"): set aside every month,
below NOI, and treated as spent on the building. Steph 12-17: "assume it
is all spent on the building unless capital items are entered". Nothing is
tracked and nothing comes back.

**A plan** lives on the property, `OperationalInputs.replacement_reserve_plan`
(`app/engines/reserve_account.py`, pure):

```jsonc
{"opening_deposit": 50000, "transferred": 30000,
 "items": [{"label": "Roofs", "year": 3, "amount": 120000}]}   // up to 12, years 1..50
```

**A balance that comes with the purchase** (`transferred`; Steph: "If OM
does offer reserves acquired as part of purchase price, we can use those")
starts the account's balance and adds no cost: it is in the price already.
An OM's "reserve balance sold with the property" lands here at Build.

**Opening deposit.** `_write_reserve_opening_line` keeps one cost line,
"Replacement Reserve — opening deposit", at closing: a real outflow the
sources are sized to raise (the building is bought with no reserves, so a
reserve "must be built out of debt proceeds"). On its own it is only that
cost.

**With at least one capital item the reserve is an account.**
`_run_replacement_reserve` runs it over the property's months once the
monthly rows exist (years are projection years: months 0-11 are year 1; an
item is due in its year's first month):

```
balance += opening deposit + transferred balance (month 0) + that month's reserve deposit
for each item due this month:
    from the reserve = min(balance, item)        -> informational line, no cash moves
    beyond the reserve = item - from the reserve -> outflow that month
balance at the end                                -> inflow in the sale month
```

The monthly deposit is already cash out of operations (section 6), so an
item paid from the balance costs the deal nothing more; only the part
beyond the balance is new cash out, and whatever is left returns with the
sale (the last month when there is no sale). NOI, loan sizing and coverage
do not move. Items in a year after the last month are listed, not counted.
The account by year (start, paid in, spent, paid beyond, end, returned) is
stored on `OperationalOutputs.replacement_reserve_account`.

**Not modelled.** The account earns nothing and never covers an operating
shortfall. No lender approval lag on draws. The balance is returned at the
sale even when a refinance comes first. A capital item is in that year's
dollars (no escalation).

**In the app:** Operating Expenses tab → "Replacement reserve account"
(opening deposit, a row per planned item); the account table shows there
after a Calculate. Per property.

---

### 2.30 A loan replaced when its lender's commitment ends (Dec 2026, FOLLOWUPS 285)

The tender as a real cash event. Two more keys on `source.refi_test` (§2.20):

| Key | Meaning |
|---|---|
| `replace` | `true`: on the test date the loan the test describes takes this loan's place in the cash flow. Default false: the test stays an output and nothing moves. |
| `cost_pct` | what the new loan costs to arrange, percent of its amount (read only with `replace`; default none). |

**When it applies.** `_write_refi_tests` adds `replaced` to
`source.refi_test_result` when `replace` is set, something is owed on the
date, and the date (loan start + `at_year × 12` months) falls **before** the
sale month. At or after the sale the sale repays the loan and nothing is
replaced. Not applied to a bridge, a loan paid from leftover cash, or a
member of a linked issue (§2.14).

```
new loan   = min(balance owed on the date, what the test allows)     # whole dollars
paid down  = balance owed − new loan                                  # 0 when the test passes
cost       = new loan × cost_pct
replaced   = {loan_month, new_loan, paid_down, cost, rate_pct, amort_years}
```

**What the cash flow does with it** (`_replacement_for`, `_with_replacement`,
`_paid_schedule`, `_book_loan_replacements` in `app/engines/cashflow.py`;
schedule support in `app/engines/loan_schedule.py`: a resolved phase with
`pay_down_to` and `plain_payments`):

- **Payments.** The loan is laid out month by month. Before the date it pays
  exactly as it did. From the date it pays a plain level monthly payment on
  the new loan at the test's `rate_pct` over `amort_years`, whatever the old
  loan's payment calendar was.
- **That month's one-time items** (capital events, booked after total project
  cost so neither counts as a project cost): `<loan> — replaced by a new loan`
  (informational, the new loan's amount), `<loan> — paid down when it was
  replaced` (outflow, only when the new loan is smaller), `<loan> — cost of
  the new loan` (outflow, only with a cost).
- **Yearly fees** (§2.17) charged on the old loan end with it.
- **Reserves.** The loan counts as paid off that month: the operating reserve
  held with it (§2.27) and its own reserve fund (§2.28) come back then.
- **At the sale** the payoff is what the new loan still owes
  (`_loan_payoff_fractions`), and the old loan's prepayment penalty is not
  charged.

**What does not move.** Sizing, the coverage the loan was sized to, the
loan cost summary (§2.16, the loan as issued) and the limits across the loans
(§2.22) all still describe the loan as it closes, and so does the reported
DSCR.

**Several properties under one loan (§2.26).** Each property's share is
replaced on its own answer; the issue's `replaced` record is their sum
(`issue_summary._issue_refi`). At the sale the waterfall repays what all
the shares still owe over what all of them borrowed
(`waterfall._load_payoff_fractions`; each property's payoff item carries its
`principal`), so one share paid down and another not is repaid correctly.

**Limits.** No cash-out: the new loan is never larger than the balance owed.
The workbook's Loan Summary sheet still lists the loan as issued; the
Financing Tables sheet states the replacement.

**In the app:** debt drawer → "Can it be refinanced when the lender's
commitment ends?" → "Also replace this loan with that new loan in the cash
flow on that date" and "Cost of the new loan (% of it)"; after a compute the
drawer says what the cash flow did, or that the date fell at or after the
sale.

### 2.31 A loan that converts part-way (Dec 2026, FOLLOWUPS 285)

Bonds for a building still to be built stay outstanding while what stands
behind them changes: a bank's letter of credit while it is built and leased,
the permanent lender's backing after. One loan, with one month in which its
fees change and its permanent lender tests it. Generic: any scheduled debt
Source, every figure a setting. Engine `app/engines/conversion.py`.

`source.conversion`:

| Key | Meaning |
|---|---|
| `at` | the milestone it converts at: `operation_lease_up` (construction finished) or `operation_stabilized` (leased up) |
| `after_months` | or: that many loan months after the loan starts (wins over `at`) |
| `dscr_min` | coverage floor for the test (default: this loan's `dscr_min`, else 1.25) |
| `ltv_pct` | optional: loan-to-value limit at conversion |
| `cap_rate_pct` | cap rate for that value (default: `refi_cap_rate_pct`, else the exit cap rate) |
| `pay_down` | `true`: a shortfall is paid in cash that month. Default false: the test is an output |

**Defaults change nothing.** No block, or neither `at` nor `after_months`,
and the loan does not convert: no test, no cost line, and a fee's `applies`
(§2.17) is ignored. Not read on a bridge or a loan paid from leftover cash.

**The month.** `conversion_loan_month`: `after_months`, else the milestone's
month on the deal's timeline less the loan's start (0 when the loan starts
at or after it). `operation_lease_up` on a timeline with no lease-up phase is
the first stabilized month.

**Fees with their own start or end.** On a converting loan a fee marked
`until_conversion` is charged only in loan months before that month, one
marked `from_conversion` only from it (`LoanFee.charged_in`). Everything that
lays fees on the loan's months follows: the cash (`_loan_fee_charges`), the
every-year coverage test (§2.8.1) and the loan cost summary (§2.16). What
the loan is **sized** on is the fees it keeps once converted
(`_loan_fees(permanent=True)`): the stabilized-year cap, the lender's test
rate (§2.19), the fixed-debt payment another loan must cover and the
reported DSCR all leave out an `until_conversion` fee.

**Fees in pre-funded months.** A loan with no conversion pays fees only in
the months it makes payments (§2.17, unchanged). A converting loan owes its
fees from its first day: the ones that fall in months whose interest is
pre-funded (carry `interest_reserve` or `capitalized_interest`) are added up
on the full amount (`loan_fees.prefunded_fees`) and written as a cost line
`<loan> — Fees During Construction` (`_write_prefunded_fee_lines`: soft
cost, at the loan's start, basis bucket `interest_reserve`), so the sources
raise them. The line is written before sizing and again on the sized
amount; a change of more than a dollar asks Calculate for another pass.

**The test** (`_write_conversion_tests`, after sizing; result on
`source.conversion_result`). Balance = what is owed in the conversion month
on the loan's own terms. NOI = the twelve months from that month in the
debt-free projection (the lender's NOI when the loan has underwriting
settings, §2.18; the last twelve projected months when the projection ends
first, `noi_from: "last_projected_year"`). Payment = a year of what the
lender counts on that balance: its paying-down test payment when the loan
has one (§2.19), else the highest full twelve months the loan really pays
from that month on, the fees it counts included
(`_conversion_payment_annual`).

```
allowed by coverage = balance × NOI / dscr_min / payment        # payments move with the balance
allowed by LTV      = NOI / cap rate × ltv_pct                  # only with ltv_pct
allowed             = the lesser;  shortfall = max(0, balance − allowed)
```

Result keys: `loan_month`, `balance`, `noi`, `payment_annual`, `coverage`,
`dscr_min`, `allowed_dscr`, `allowed_ltv`, `value`, `ltv_pct`,
`cap_rate_pct`, `allowed`, `shortfall`, `passes`, `binding`, `noi_from`, and
`paid_down` when the cash flow pays the shortfall.

**The pay-down.** With `pay_down` set, a shortfall of a dollar or more, and
the month before the sale, the result carries `paid_down`. The cash flow
(`_pay_down_for`, `_with_pay_down`, `_book_conversion_pay_downs`) then lays
the loan out month by month: unchanged before that month; in it the balance
drops to `allowed` and a capital event `<loan> — paid down when it
converted` goes out (after total project cost, so it is not a project cost);
from it the phase the month falls in runs on the smaller balance (a
paying-down phase plans its payments afresh on it, over its full term), and
fees on the balance follow. The sale repays what is then owed. Not applied
at or after the sale (the sale repays the loan) or to a member of a linked
issue (§2.14). Sizing, the loan cost summary, the limits across the loans
and the reported DSCR still describe the loan as it closes.

**Several properties under one loan (§2.26).** Each property's share is
tested and paid down on its own answer; the issue's record is their sum
(`issue_summary._issue_conversion`; none when the shares convert in
different months).

**Not modelled.** An occupancy condition (the timeline's milestone stands in
for it). A standby or commitment fee on a permanent loan that has not funded
yet (an unfunded forward: a bank's construction loan retired by the
permanent loan, §2.10): enter it as a cost line. A letter of credit sized
above the bonds (principal plus some days of interest): raise the fee's
rate. Pre-funded fees are a cost at closing, not month by month, and do not
enter the loan cost summary.

**In the app:** debt drawer → "Does this loan convert part-way (construction
backing to permanent)?" (when, the test's three settings, the pay-down
tick, and after a compute the answer), and "Charged when" on each yearly
fee. The workbook's Financing Tables sheet states the test.

### 2.30 Tax warnings on tax-exempt bonds (Dec 2026, FOLLOWUPS 285)

**What it is:** warnings, never changes. On a deal with at least one loan
marked tax exempt (§2.22's mark), each compute measures the deal against
four federal tax rules for 501(c)(3) housing bonds and stores the answer on
the first tax-exempt loan in the stack, `source.tax_check_result`. Nothing
here sizes a loan or moves a dollar: bond counsel decides whether bonds are
tax exempt, and these checks keep a model from showing a structure counsel
would reject without saying so. `app/engines/tax_checks.py` (settings and
arithmetic), `cashflow._write_tax_checks` (reads the deal, runs after the
by-property results are pooled). No tax-exempt loan: no result, on any loan.

| Check | Rule | What is measured | Warns when |
|---|---|---|---|
| Costs of issuance | IRC 147(g): tax-exempt bonds may pay costs of issuance up to **2%** of their proceeds | The tax-exempt loans' "Total Finance Costs" lines over their amounts less any issue discount | What is over 2% is more than the deal's other money |
| Good use | IRC 145(a): at least 95% of the proceeds go to the charity's own purpose (**5%** may not) | Costs of issuance plus any costs typed as private use, over the same proceeds | What is over 5% is more than the deal's other money |
| Residential rental | IRC 145(d): bonds may not buy existing rental housing unless it is first used under the issue, substantially rehabilitated, or set aside under IRC 142(d) | Each property, see below | Any property meets none of the three |
| Earnings on bond money | IRC 148 (arbitrage) | The highest rate anything held earns (an operating reserve's earnings rate, a Found Money source's yield) against the tax-exempt loans' yield (§2.16 arbitrage yield, weighted by amount) | Something earns more than the bonds' yield. Left out when nothing earns; no verdict when the yield is not worked out |

**Other money** = every source that is not a tax-exempt loan (taxable
loans, equity, grants), Found Money and deferred developer fees left out
(a deferred fee is a cost left unpaid, not cash that can pay another cost). Costs over a limit are
allowed when other money can pay them; the checks do not trace which dollar
pays which cost.

**Each property under the residential rental rule**, first that applies:

1. The deal is new construction: first used under these bonds.
2. Its construction costs (hard-cost lines) are more than what was paid for
   it (acquisition lines): substantially rehabilitated, the way IRC
   145(d)(4) borrows the test of 47(c)(1)(B). The two-year window for the
   work is stated in the note, not tested.
3. Nothing is paid for an existing building and there are construction
   costs: first use.
4. Its affordable plan (§4, the property tax exemption overlay) restricts
   enough homes: **20% at 50%** of area median income or **40% at 60%**.
   With the plan off, homes the analysis counts only after a rent cut
   (verdict `exempt_cut`) are still rented at today's rents; when the homes
   already under the limits would not meet the set-aside alone, the check
   still passes but its notes say it rests on rent cuts the cash flow does
   not make (`rents_not_cut` on the property; `PropertyFacts.uncut_units`;
   FOLLOWUPS 324 P1, Churchill Village: 109 of its 126 homes). A soft flag:
   no verdict and no number changes.
5. A set-aside is typed on a tax-exempt loan (`source.tax_checks.set_aside`,
   `"20_50"` or `"40_60"`): taken as stated, for every property.
6. Otherwise a warning that names the property and says, in plain words,
   what would clear it: substantially rehabilitated, or homes set aside
   (20% at 50% or 40% at 60%), stated on the loan under "Homes set aside for
   low-income residents" if the regulatory agreement commits to it. Where no
   exemption program is known in the property's city the property's note
   says that is why no home counts (FOLLOWUPS 324 S7; it said only "Not
   shown for: <name>.").

**Typed facts** (`source.tax_checks` on a tax-exempt loan; the first loan
that has any is read): `private_use_amount` (costs that are not the
charity's own use, such as space let to a business) and `set_aside`. A
lender preset and a saved template keep the set-aside and drop the dollar
figure; neither keeps the result.

**Limits:** a loan has one financing-cost figure (§2.16), so all of it is
counted as costs of issuance; a taxable loan's own costs are not netted out
of other money; Rev. Proc. 96-32's safe harbor (75% of homes at 80% of area
median income) is not tested; the earnings check compares rates and does
not compute a rebate.

**In the app:** debt drawer → "Limits across all the loans together": the
two typed facts on any loan, and on the loan that holds the result a table
of the checks with each property under the residential rental rule. The
Sources table shows a red "N tax warnings" pill on that loan. The
workbook's Financing Tables sheet states the same table.

### 2.31 A variable rate with a rate cap (Dec 2026, FOLLOWUPS 285)

**What it is:** a loan whose rate floats on an index (SIFMA for tax-exempt
bonds, SOFR for a taxable loan), with the interest rate cap a lender asks
for. Settings on the loan, `source.variable_rate`
(`app/engines/variable_rate.py`); only the index is needed, and no block is
a fixed-rate loan exactly as before:

    {"index_pct": 3.25, "index_later_years": [3.5, 4.0],
     "index_label": "SIFMA", "spread_pct": 0.10,
     "cap_strike_pct": 4.5, "cap_term_years": 5,
     "cap_cost_pct": 1.5, "cap_escrow_pct": 125}

Each part runs through a piece the engine already had:

| Part | How | Formula |
|---|---|---|
| The rate the loan pays | `cashflow._apply_variable_rates`, first thing in a compute (and the drawer on save), writes it over the loan's own rate fields: `source.interest_rate_pct`, and any rate held by `carry.io_rate_pct`, a `carry.schedule` phase or a legacy `carry.phases` row. A blank stays blank | `min(index, cap strike) + spread` |
| An index that moves (`index_later_years`: loan years 2, 3, …; the last carries on) | The cash flow lays the loan out month by month (the layout a loan replaced or paid down part-way already uses, `_paid_schedule`) and adds that year's rate less the first year's to the rate interest accrues at. Principal payments stay as planned on the first year's rate, as a bond's are fixed at issue. The loan cost summary (§2.16) follows the path too | year y pays `min(index_y, cap strike) + spread` |
| The rate the lender tests | The loan's sizing tests (§2.19): a paying-down test payment with a rate add-on. Nothing new | paying rate + counted fees + add-on |
| The cap's cost | A cost line at closing, "<loan> — Interest Rate Cap", written with the loan's other automatic cost lines (before sizing and again once the loans are sized) | `cap_cost_pct` × the loan's amount |
| Money set aside for the next cap | A yearly fee (§2.17) the fee reader adds from this block: on the original amount, paid in the months the loan makes payments, **not** counted in the lender's coverage test | `cap_cost_pct × cap_escrow_pct ÷ cap_term_years` a year |
| What the escrow still holds | `cashflow._release_cap_escrows`: an inflow in the month the loan is paid off (the month `_payoff_row` gives: replaced, refinanced, sold), "<loan> — Rate cap escrow handed back" | paid in (the fee to that month, plus its share of the fees raised at closing on a converting loan) − what the caps bought cost. A cap is bought each time `cap_term_years` runs out before the payoff month; one bought for less than a full term (the loan is paid off before it runs out) costs its share of a full cap, the months it covers ÷ the term's months (`VariableRate.replacement_cost`; FOLLOWUPS 324: a ten-year hold paid off 121 months in bought a whole five-year cap for its last month, $32,950 on Driftwood, $174,300 on Churchill Village). Stored on the line: `caps_bought`, `caps_cost` |
| What the cap protects against | `source.variable_rate_result`, written for the whole deal after the tax warnings | below |

**The stored result:** the paying rate, whether the index is held at the
cap, the most the loan can pay under the cap (`cap strike + spread`), a
year's extra interest at that rate (`amount × (max − paying)`), the cap's
cost and the yearly escrow on the loan as sized, the rate in each typed
loan year with the highest (`rates_by_year`, when the index moves), and, when the loan has a
paying-down test payment, whether the rate the lender tested
(`sizing_summary.test_rate_pct`, fees inside it) is at least the capped
rate plus the fees the lender counts (`test_covers_cap`).

**Why it is done this way:** the first year's rate is the loan's own rate,
so every path that reads a loan's rate (sizing, the schedule, the pre-funded
interest, the refinance check) keeps working with no second rate concept.
The rate is stored, not held in memory, so the drawer shows what the model
used. A moving index touches one thing, the interest a month accrues, in the
one place a loan is laid out month by month. A lender sizes on today's rate
plus its add-on, not on a forecast, so the tests stay on the first year.

**Limits:** the index is typed by loan year (no monthly resets, no curve
from a data source); with an index that moves, the loan's size, the
lender's tests, the yearly coverage table of an every-year-tested loan
(§2.8) and anything set aside at closing (an interest reserve, a
construction payment reserve) stay on the first year's rate, so a rising
index in a pre-funded year is not budgeted; the whole
loan floats (a loan that floats while it is built and is fixed after is two
rate steps typed by hand, §Appendix C); the cap's cost is a percent of the
loan, not a typed dollar figure; the renewal cap is assumed to cost what the
first did; a cap with nothing set aside is bought once and its renewals are
not costed; switching the block off
leaves the loan at the rate the index last gave it; a loan paid from
leftover cash takes the first year's rate and the cap's cost but not the
escrow or a moving index, and
when the engine sizes such a loan to fill the gap its cap line follows the
amount one Calculate behind; the rate slider (Appendix E) does not move a
variable-rate loan, because the next compute puts the index back. The
unused `RateSeries` scaffold in `app/engines/interest.py` is not part of
this.

**Freddie's own numbers** (bible 02, 28.2(a) and 28.12(k)): tested at the
52-week SIFMA average plus the fee stack plus 2.00%; a cap of at least five
years; an escrow of about 125% of the renewal cost; a liquidity fee on the
full balance (typed as a yearly fee). All are settings, none is built in.

**In the app:** debt drawer → "Variable rate with a rate cap" (the seven
settings, and after a compute the result). The workbook's Financing Tables
sheet states the same result. The ready-made template
`scripts/templates/agency_bond_deal_variable.json` (2.23 "Ready-made
templates") sets all of it on its senior bonds.

---

### 2.32 A set amount that passes on what one property does not need (Dec 2026, FOLLOWUPS 285)

**What it is:** on a deal of several properties, each property is sized on
its own: its costs against its own sources. A loan of a set amount stays on
the property it was entered for, so a property with more typed money than
it needs gets smaller engine-sized loans of its own (its senior comes out
under what its lender allows) and nothing moves to the other properties.
`source.pass_extra = {"from": <project id>}` on a set-amount loan changes
that for the loan: its home property keeps only what it still needs, and
the rest goes to the deal's other properties, where it cuts what their
gap-filling loan (or the owner) has to put in. Off by default; no existing
deal moves. Engine `_pass_extra_between_properties` in
`app/engines/cashflow.py`.

**The rule**, run once after every property's pass, on that pass's figures:

1. *What a property still needs* = its costs (every Use line that is not an
   exit cost) less its other sources. Other sources are counted as the
   gap-filling loan counts them (`_counts_ahead_of_gap`: not float earnings,
   bridges, loans another loan retires, or engine-sized equity and deferred
   fee), leaving out this loan and any gap-filling loan. An engine-sized
   loan that the funding gap bound (its `sizing_summary.binding` is
   `gap_fill`) is counted at what its lender's tests allow (the smaller of
   its `dscr` and `ltv` figures), not at the smaller amount the gap left
   it: the property is taken to borrow what its lender allows before it
   keeps any of this loan. An engine-sized loan with no lender test
   (pure gap-fill sizing) has no such figure and is counted as it stands.
2. The home property (`from`; if that is not one of the deal's properties,
   the one holding the most of the loan) takes what it needs first; the
   other properties follow in the deal's order, each up to what it needs;
   anything no property needs stays at home.
3. The parts are written to the loan's per-property rows
   (`capital_module_projects.amount`) for the next pass; a property the
   loan was not attached to gets a row when it receives money. The loan's
   amount (their sum) does not change. A change of $10 or more on any
   property asks Calculate for another pass; smaller differences are left,
   so a settled deal stays exactly as it was computed.

Everything that follows a loan's share by property follows the new parts:
its reserve fund measured in months, its cost lines, the by-property table
on the loan (`issue_summary`), the workbook's "by property" block.

**Example** (`tests/engines/test_cdco_rebuild.py`): the contractor's $3.4M
junior on P4 with the whole $1,124,200 fee deferred on P4. Left as it is,
P4's senior is trimmed from $9.87M to $9.50M and the junior still to be
found stays $4.08M. Passing on, P4's senior stays at 80% of its value, P4
keeps $3,049,715 of the contractor's bonds, $350,285 goes to Alcove
Hollywood, and the junior still to be found is $3,728,215: the same deal
as spreading the deferred fee over the four buildings.

**Not applied to:** a loan sized by the app, a loan set as a percent of the
purchase price, anything that is not debt, a deal of one property.

**Form and outputs:** the loan drawer's Amount block, for a set amount on a
deal of two or more properties: "If one property does not need all of this
loan" (leave it where it is, or pass the rest on starting from a named
property). Typing a new amount, or switching it off, puts the whole amount
back on the home property. The setting names a property of the deal, so it
does not travel into a lender preset or a saved template.

**Limits:**
- A property given exactly what it needs has its senior sitting at its
  lender's limit. Where the engine's sizing of a loan against the gap is
  approximate (a property with construction-period costs), that senior can
  come out a little under the limit and the gap-filling loan makes up the
  difference (about $30,000 of $7.1M in the test where the loan is larger
  than every property needs). The property's money still equals its costs.
- It settles over Calculate's passes (each pass corrects the last by the
  loan's own cost load, about 7% in the example): five passes reach the
  dollar there; a deal that also has other things settling may need
  Calculate pressed again.
- Money moves only through a loan marked this way. Grants, deferred fees
  and typed equity stay on their own property.

### 2.33 A tax escrow held until the tax exemption is granted (Dec 2026, FOLLOWUPS 285)

**No escrow where the deal is charged its tax (FOLLOWUPS 324 ruling 6, Steph
12-22).** Where no known exemption program runs in the property's city
(FOLLOWUPS 307: the deal pays its property tax although the loan says the
exemption reaches back to closing), a `no_tax` loan's escrow is not raised at
all: nothing is held for an exemption that is not coming and nothing comes
back a year in (`_write_tax_escrow_lines(charged=True)`). The warning on the
exemption panel says the deal pays its tax and holds no escrow. Driftwood
Terrace (Milwaukie): $19,600 less to raise.

Steph's pick 12-19 (the item parked since 12-17). All four Freddie
precedents closed with the nonprofit property tax exemption still pending,
and the bonds raised a Tax Escrow covering a few months of full taxes until
it was granted (4252 Crenshaw three months; Evergreen Heights eight). The
exemption is expected to reach back to the closing date, so what the escrow
holds comes back to the borrower.

**Setting** (`source.tax_escrow` on the loan whose proceeds raise it; read by
`app/engines/reserve_fund.read_tax_escrow`, beside the reserve fund of 2.28):

- `months`: months of the yearly property tax the property would pay
  without the exemption. That yearly tax is the lender's own figure when the
  loan's lender settings carry one (`underwriting.property_tax_annual`,
  2.18: Freddie sizes on full taxes), else `tax_rate_pct` percent of the
  purchase price (the acquisition cost lines).
- `amount`: a set dollar amount instead (wins when given).
- `released_month`: months after the loan starts when the exemption is
  granted and the escrow comes back. Blank: when the loan is paid off.
- `no_tax` (FOLLOWUPS 304): the exemption reaches back to closing, so the
  property pays no property tax (Steph's ruling for these deals: $0).
- `exempt_share_pct` (with `no_tax`; Steph 12-20, from the EMMA documents):
  the exemption covers only this percent of the tax, the share of homes
  rented to qualifying households (Crenshaw OS p.32: pro rata to tenants at or
  below 80% of area median income, 71.2% at closing; Evergreen p.31). The rest
  is charged: each property tax line is computed at (100 - share)% of itself,
  in the cash flow and in every NOI a loan is sized on; the stored lines are
  unchanged. Blank or 100: none is charged (as before).

No block, or no months, no amount and no `no_tax`: nothing changes.

**The yearly tax, in order** (FOLLOWUPS 304): the lender's own figure, else
the property's own property tax lines (what the OM says it pays today, a
year, active when stabilized), else `tax_rate_pct` percent of the price.

**No property tax** (`no_tax`, FOLLOWUPS 304). When any loan on a property
holds a tax escrow with `no_tax`, `_compute_project_cashflow` leaves the
property's property tax lines out of the expense lines it computes with, so
they are charged in no month and in no NOI a loan is sized on (the lender's
NOI included, unless its own tax figure is set). The lines stay on the deal,
as what the property would pay, and still size the escrow. The legacy scalar
`property_tax_annual` (set only through the API) is not affected.

*Only where a program is known* (Steph 12-20, FOLLOWUPS 307). The lines come
out only when one of the organization's exemption programs (section 5.4)
covers the property's city (`_known_program_covers`: the city recorded on
its opportunity, else the one its address names; a program without
`places` covers everywhere). In a known city no program covers (Willamette
Pointe in Woodburn) the deal pays its tax and says why, naming the cities
with a program, in the escrow line's note and first among the exemption
panel's warnings. A property whose city is unknown is taken as covered, as
before. On Willamette Pointe ($28,125 tax) the fixed-rate senior bonds go
from $3,945,000 to $3,605,000.

**Engine** (`app/engines/cashflow.py`): `_write_tax_escrow_lines` writes a
cost line "<loan> — Tax Escrow" at the loan's start, before sizing, so the
sources are sized to raise it (its size does not follow the loan's, so one
write a pass is enough). `_release_tax_escrows` books it all coming back
("<loan> — Tax Escrow handed back", detail `tax_escrow_released`) in the
month the exemption is expected, never later than the month the loan is
paid off (`_payoff_row`: replaced, refinanced, else the sale), which is also
when it comes back with no month typed. On a loan several properties share,
a percent of the price is each property's own; a set amount and the
lender's figure are one figure for the loan, split by each property's share
of it (a change in the split asks Calculate for another pass).

**Example** (`tests/engines/test_tax_escrow.py`): six months of tax at 1% of
a $2.5M price is a $12,500 cost line; the senior, sized by its own tests,
does not move, the gap-filling junior grows by $12,500, and $12,500 comes
back twelve months in. With a $25,000 tax line and `no_tax`, the escrow is
six months of that tax ($12,500), no tax is charged, and the senior grows
on the larger NOI. The two acquisition bond templates (2.23) carry it on
the senior bonds as a placeholder (six months of the OM's tax, else 1% of
the price, back after twelve, `no_tax`): $15,600 on an OM showing $31,200
of tax. Churchill Village (Eugene, $24.5M, tax $204,124; FOLLOWUPS 304):
escrow $102,062, no tax charged, senior bonds $19,025,000 against
$16,555,000 with the tax.

**Form and outputs:** the loan drawer, "A tax escrow until the tax exemption
is granted" (months, yearly tax as a percent of the price, or a set amount,
and when it comes back). The months, the rate and the month travel into a
lender preset or a saved template; a set amount is one deal's figure and
does not. The workbook's loans table gains an "Its tax escrow" column when
any loan holds one.

**Limits:**
- Without `no_tax` the deal's own property tax is left as the deal
  carries it; either way the escrow pays no tax and comes back whole.
- An exemption that never comes is not modelled: Freddie can then require a
  partial prepayment of the bonds (Guide 8.19), and a precedent turned the
  leftover escrow into replacement reserve deposits. Neither is applied.

### 2.34 The junior papers' own rules (Dec 2026, FOLLOWUPS 401)

Five real closings' junior memoranda (Elliot Baymeadows, Clipper Cove,
Evergreen Heights, Paddock Club & Fairways, 4252 Crenshaw) print six rules
§2.21 could not express. Each is one more key on `source.leftover_cash`, off
by default: a loan without them computes exactly as before.

| `source.leftover_cash` key | Meaning |
|---|---|
| `reserves` | `{amount, earnings_rate_pct, released_at_payoff}`: reserve funds the junior indenture holds (a debt service reserve, an operating reserve), raised at closing as ordinary cost lines. They earn `earnings_rate_pct` a year from the loan's first month through the month it is paid off (`_payoff_row`), and when `released_at_payoff` the `amount` comes back in that month |
| `target_balances` | `{balances, every_months (6), first_month (every_months)}`: the balance the loan should be down to after each payment date; dates are loan months `first_month`, `first_month + every_months`, ... (loan month 1 = its first month after funding) |
| `current_rate_pct` | the most cash pays a month: this rate a year on principal plus the interest deferred before the month. The loan's own rate keeps accruing; the rest is deferred and paid at the sale. No principal is paid from cash (except from surplus) |
| `overdue_spread_pct` | unpaid interest bears the loan's rate plus this (a Default Rate), whether or not the loan `compounds` |
| `redeemed_from_surplus` | what the share has left once every leftover-cash loan and fee in the month is paid pays down this loan's principal; several marked loans in stack order |
| `fee_after` as a list | several fees behind the loan, paid in the order listed (one dict is one fee, as before) |
| `deposit_before` | a fee-shaped deposit (`label, annual_amount, growth_pct, cumulative, revenue_pct`) taken from the share ahead of the loan, e.g. a capital expense account's $50 a unit growing 3%. Not paid to anyone in the waterfall; not taken at the sale |
| a fee's `from_owner_share` | (FOLLOWUPS 405b) the fee is paid from the owner's part: after every junior loan and surplus redemption in the month, from whatever cash is left, with no share limit, instead of from the shared slice right behind its loan. Unpaid amounts carry (if `cumulative`) and are settled at the sale like any fee. Not on a deposit |
| a fee's `steps_on: "calendar_year"` | (405b) the growth steps each January 1, not on the loan's anniversary; the first (part) calendar year is year one, and `growth_years` counts calendar steps. Also read on a deposit |
| `reserves.counts_in_senior_coverage` | (405b) the scheduled loans' coverage adds these reserves' earnings to NOI (see below); only when they earn |

**Reserves: earnings and release.** `_book_held_reserves` (cashflow.py)
books each month's earnings, `amount x rate / 12` in cents, as an inflow
capital event "<loan> — Interest earned on reserves held", and the release
as "<loan> — Reserves held released". Both are in `net_cash_flow` below NOI,
so they reach the leftover cash before the share is taken, as the
memoranda's projections count them (Excess Cash Flow = NOI + investment
earnings − senior debt service; Available Cash Flow = the share of it). The
indentures' own definition adds investment income to the junior share in
full; the projections' reading is used. Senior sizing and coverage use NOI
and do not count them unless the reserves are marked
`counts_in_senior_coverage` (405b, below), as the projections' senior
coverage does. A loan
several properties share splits the amount by each property's share.

**One month on a junior loan** (`app/engines/equity_flows.py`, used by both
the waterfall and the equity series):

```
junior_accrue (after the closing month):
    base      = interest_base(...) + target_pending      # paid toward a date bears interest until it
    current   = base_with_deferred × current_rate / 12   # the month's cap, if any
    interest += base × rate / 12  (+ unpaid × (rate + spread) / 12, or × rate when compounding)
    fees / deposit due += their twelfth (from the month the loan funds)
    months += 1
    target_due += the next date's amount × (1 / months in its window)   # cents that add up
junior_pay (before the sale), each within leftover_cash_budget:
    deposit ahead
    loan budget (worked out once): interest (≤ current cap), target_due, then principal
        unless interest only or current-pay
    each fee behind, in order
then, after every loan in the month: surplus_redemption for marked loans
junior_month_end: non-cumulative fees and deposits lapse; on a target date
    target_pending → 0 (the balance, and the interest, step down)
```

A target amount the cash cannot pay is carried into later months. At the
sale each loan is repaid what it owes (deferred and overdue interest
included) and the fees still owed are settled; a deposit still owed is not.

**Three more, from where the projections differ from the papers
(FOLLOWUPS 405b, Steph 12-27: "Build them as options for how the deal might
work. So it's accurate per deal and an option for the future.")** Each is
off by default.

* *A fee from the owner's part.* `junior_pay` skips such a fee; after the
  surplus redemptions `junior_owner_fees` pays each, in stack order, out of
  the cash still in hand (the owner's share and anything the juniors left),
  in the waterfall in the last debt tier paying a leftover-cash loan (cash
  that leaves the deal, `pool.tier_fees`), in the equity series the same
  way. Crenshaw's projection pays its Non Profit Member and Asset Manager
  fees ($75,000 growing 3%) from the borrower's 25% (pdf 99); its indenture
  puts the Project Administrator fee behind B-1 and ahead of B-2 (Revenue
  Fund (4)). A fee ahead of a particular junior is already `fee_after` on
  the loan just above it (or `deposit_before` on that loan).
* *Calendar-year steps.* `LeftoverFee.fee_year(m)` =
  `(first_calendar_month − 1 + m) // 12` instead of `m // 12`. The cash
  flow engine writes `source.leftover_cash_first_month` ("YYYY-MM", an
  engine output) on each loan with such a fee: the deal's first dated start
  milestone (pre-construction, acquisition, construction, lease-up) moved
  on by `_loan_start_abs_month`. No date: the key is removed and the fee
  steps on the loan's anniversaries. A loan whose first month is January
  steps as before either way.
* *Reserve earnings in the senior coverage.* `_coverage_earnings_by_period`
  books, for coverage only, what `_book_held_reserves` books in cash (a
  twelfth of `amount × rate`, from the loan's first month to the end; a
  shared loan by the property's share). With any reserves so marked the
  NOI of every scheduled loan's coverage figure counts them: the
  year-by-year coverage table (`coverage_by_year`), the stack checks'
  coverage (`stack_test_result.noi`, plus `reserve_earnings` = the year
  counted) and coverage sizing (the stabilized-year cap gets a year of the
  earnings from the first stabilized month; the every-year cap each year's).
  A value (cap rate on NOI, loan-to-value) is still taken from NOI alone,
  and the refinance and conversion tests (a future lender's) do not count
  them. No cash moves.

**Outputs.** `leftover_cash_fee_paid` totals every fee behind the loan
(label "A, B and C"), with `by_fee` when there are several;
`leftover_cash_deposit_paid = {label, total, by_year}`. The yearly cash
table lists the deposit before the loan and each fee after it; the sponsor
earnings table counts each fee marked `to_sponsor`.

**Workbook.** The Underwriting Cash Flow sheet has a "Reserves Held for
Junior Bonds: Interest Earned & Released" row inside its Levered and
Unlevered formulas; the Financing Tables sheet lists each loan's rules and
what was paid, and says the app applies them month by month. A fee from the
owner's part is listed "Paid from the owner's part, after every junior";
a calendar-step fee says "grows each January 1 (first month YYYY-MM)"; the
reserves counted in the coverage get "Its earnings counted in the senior
loans' coverage (a year)".

**In the app:** debt drawer, payment type "from leftover cash" → "Junior
bond terms" → "More rules from the bond papers". Saved templates and
presets drop the target balances and the reserves' amount (one deal's
dollars); the rate and the release tick travel. 405b adds, in the same
section: for the first fee, "Paid from the owner's part" and "Grows each
January 1"; the same two ticks on the second and third fees; and on the
reserves, "The senior loans' coverage counts these earnings as income too".
The ticks travel in templates; `leftover_cash_first_month` does not.

**Validation.** `tests/engines/test_os_rebuilds.py` and
`tests/engines/test_crenshaw_rebuild.py` enter the five closings' rules as
printed. Clipper's Class A interest falls $1,141,500 (year 2) to $1,007,438
(year 9) and its balance is $13,250,000 after year 9, as printed; the
printed coverage ratios match from each projection's steady years (Elliot
2.10x, Evergreen 2.10x, Clipper 2.16x, Paddock 1.54x in year 9); Class B's
payments match Clipper's, Evergreen's and Paddock's printed rows. Still
different on purpose: the projections pay Class B partly from the
borrower's share (the indentures do not). Unit tests:
`tests/engines/test_junior_rules_401.py`; workbook
`tests/exporters/test_junior_rules_export.py`.

405b, read back against the papers:

* Crenshaw, the indenture's order (the fee behind B-1, ahead of B-2): B-2
  still owes $1,903,630 after year 9 (printed $1,010,000). The
  projection's order (its fees from the borrower's 25%, the new tick; B-2's
  first interest from its Capitalized Interest Account): B-2 within $35,000
  of the printed balance every year ($1,035,976 after year 9, $25,976 over:
  the engine's first coupon is a full six months, the print's runs Dec 5 to
  Jun 1), the fees paid in full, and the borrower's remaining cash the
  printed row to the dollar in years 2-9 ($130,238 ... $157,544).
* Senior coverage with the reserves' earnings: Crenshaw's printed Senior
  DSCR (1.77x year 2 ... 1.76x year 9) and Paddock's (1.69x year 3 ...
  1.56x year 9) read back within 0.006 once the issuer fee is put where the
  print has it (inside NOI); without the earnings each reads 0.02x-0.03x
  under. Elliot, Evergreen and Clipper print no senior coverage.
* Evergreen's fee on calendar years: the memorandum says "for the first ten
  fiscal years" and the Borrower's fiscal year ends December 31, but the
  projection's fees row steps on bond years (year 4 on is the loan-year
  figure exactly, $300,500 ... $348,362); calendar steps give $307,261 in
  year 4, $6,000-$8,000 a year over the print. Its years 2 and 3 ($295,620
  and $279,378 against $283,250 and $291,748) are a $12,370 shift that nets
  to nothing, which no step rule makes. The rebuild keeps loan years;
  `test_evergreen_fee_on_calendar_years_is_not_how_the_projection_steps`
  pins the calendar figures. Unit tests: `tests/engines/test_bond_rules_405b.py`.

**Not modelled.** The Surplus Fund redeems monthly, not on interest dates.
Crenshaw's surplus order (B-2 ahead of the senior-ranking B-1) is not
expressible: marked loans are redeemed in stack order. Unpaid target
principal bears no Default Rate. The incentive fee's $2,500-a-month floor
with the management fee is not entered.

## 3. Reserves

> **2026-06 reserves-spec-align note.** This section was rewritten in
> June 2026 to reflect the spec-aligned reserve model that landed in
> commits `f2233ba` … `624210b`. The previous model used a `Lease-Up
> Reserve` (LUR-aware IR) plus a debugging-era `Cash Flow Support
> Reserve` (CFSR) sized from a bank-account proof. Both concepts are
> retired. The three reserves below now tile the timeline with no
> gaps by construction:
>
> | Reserve | Window |
> |---|---|
> | Interest Reserve (IR) | Debt Source Start → Stabilization |
> | Operating Deficit Reserve (ODR) | Lease-Up start → Stabilization |
> | Operating Reserve (OR) | Stabilization → end of model |
>
> The Stabilization milestone is now a runtime requirement (auto-
> created by `ensure_stabilization_milestone` on every builder load
> and backfilled by Alembic 0110 for pre-existing projects).

### Interest Reserve (IR) [investor, lender, app]

**Window.** Debt Source Start → Stabilization. Spans pre-development,
acquisition, construction, and lease-up phases under a single
umbrella. Multiple internal **sources of interest** (pre-dev loan,
acquisition loan, construction loan, lease-up accrual) are summed
inside the sizer; the writer collapses them into one
`Interest Reserve` UseLine so the user-facing S&U panel does not
balkanize a single concept.

**Formula — LUR-blind.**
```
IR = Σ_m=1..N  P × period_rate(m)
```
where `N = months between Source Start and Stabilization`,
`P = full funded principal` (the **lump** draw schedule, not the
legacy `(N+1)/2` linear average), and `period_rate(m)` is the
day-count-precise monthly rate from `app/engines/interest.py:period_interest_months()`.

**Critically, IR is *not* offset by Lease-Up Revenue (LUR).** The
lender's full interest is funded at Close, regardless of how the
operating curve ramps. Excess LUR during lease-up does not shrink
IR sized; it sweeps to **principal paydown** at runtime — see §6.5.

**Sizing/accrual basis identity.** The period loop accrues interest
on the **interest-bearing balance** (held flat at the original funded
principal) using the same `period_interest_months` helper that
sized IR. Under a zero-revenue counterfactual the cumulative
period-loop accrual exactly equals the sized IR pool. This is
locked by `tests/engines/test_reserves.py::test_interest_invariance_to_lur_sweep`.

**Why LUR-blind?** Per spec critique #2: if LUR netted against IR
sizing, then during the runtime period loop any revenue shortfall
would manifest as an IR over-draw (interest > funded IR), and the
lender would see late payment. LUR-blind sizing + DS-flat convention
+ sweep-to-principal collectively guarantee that the lender always
sees their full interest, and that excess revenue accrues to the
borrower's benefit via a smaller balloon — not via a smaller IR.

### Operating Deficit Reserve (ODR) [investor, lender, app]

**Window.** Lease-Up start → Stabilization. Only created when a
Lease-Up phase exists in the timeline.

**Formula — curve-driven.**
```
ODR = Σ_m in lease_up_window  max(OpEx(m) − LUR(m), 0)
```
where both `OpEx(m)` and `LUR(m)` come from the per-month operating
curves (occupancy ramp × stream rents on the income side; phase
ramps on the expense side). Months where revenue covers OpEx
contribute zero. The sum is balance-independent — it depends on the
operating curves, not on the principal — so it enters the
auto-sizing solve as a fixed Use, not a divisor term.

**ODR window is endogenous.** A slower absorption curve produces
both a **larger** ODR amount AND a **later** ODR end month. ODR is
not a fixed `R × month` rectangle; it is a curve-driven integral.
A scenario without a Lease-Up phase skips ODR entirely (acquisition
deals, turnkey rentals).

**Bond deals: loan payments too (Dec 2026, FOLLOWUPS 285).** With a loan
on the property marked as issued in full at closing
(`source.reserve_returned_at_payoff`, 2.27), the reserve is

```
ODR = Σ_m in lease_up_window  max(OpEx(m) + loan payments(m) − LUR(m), 0)
```

`loan payments(m)` = what the schedule-based loans are paid that month,
payments and yearly fees (`_lease_up_loan_payments`, from the same
`_schedule_ds_by_month` and `_loan_fee_items_by_month` the cash flow
uses): zero in a month whose interest is paid from the budget. It is
measured after the loans with payments are sized and before the loans
that fill the gap, so those raise it in the same pass. The first sizing of
the pass still uses the operating-costs-only figure, so a loan sized to
fill the gap (not by its lender's tests) does not grow for it. No loan
marked, or no payments in lease-up: the formula above, unchanged. The
reserve is priced at today's rents and costs while the months carry
growth, so it can differ from what the months draw by a percent or two;
what is not drawn is held and handed back (2.27).

**Excess at window end.** Any unused ODR balance at Stabilization
sweeps to principal — same plumbing as the LUR sweep (§6.5).

**Replaces.** The legacy "Cash Flow Support Reserve" (CFSR) that
was sized post-hoc from a bank-account proof. ODR is sized from
the same curves the lender underwrites, not from a circular
self-funding feedback loop, so the auto-sizer converges in one
pass.

### Operating Reserve (OR) [investor, lender, app]

**Window.** Stabilization → end of model.

**Formula — parametrized basis.**
```
OR = R × basis(OR_basis_mode)
```
where `R = operation_reserve_months` (default 6) and
`basis(...)` is selected from `OperationalInputs.operation_reserve_basis`:

| `operation_reserve_basis` | basis |
|---|---|
| `ds` (default) | `max(DS_monthly, OpEx_monthly)` — DS-driven, with an OpEx floor |
| `opex` | `OpEx_monthly` (stabilized) |
| `opex_plus_ds` | `DS_monthly + OpEx_monthly` (stabilized) |

> **OpEx floor on the `ds` basis.** The gap-fill auto-sizer funds the
> reserve on `max(opex_monthly, ds_monthly)` (its `ds_check <
> opex_monthly_pre` fallback — §2.4). The write-back therefore books the
> same `max()` for the `ds` basis, otherwise a low-leverage / high-opex
> deal (monthly opex > monthly debt service) would have the loan size for
> the larger opex-based reserve while only booking the smaller DS-based
> reserve — a phantom Sources/Uses surplus. The `99/100` case has
> `DS_monthly > OpEx_monthly`, so the floor is inert and the basis is
> effectively DS-only.

**Simultaneous solve with IR when `OR_basis = ds`.** Per spec
critique #1, the `ds` basis makes OR principal-dependent (DS scales
with the loan), creating a second balance-dependent reserve on top
of IR-covers-IR. The auto-sizer's closed-form divisor folds both
terms into one expression (see §2.4 — the `1 − f_c − f_IR − f_OR`
denominator). When the closed form does not converge cleanly the
solver falls back to `newton_solve.solve_principal_for_dscr` with
both reserves recomputed per pass.

**Unused at end of model.** By default the unspent Operating Reserve is
neither drawn nor handed back (the last loan in the stack is simply drawn
for less). It is borrowed in full at closing and handed back at the sale
only when a loan carries the "reserve returned at payoff" tick (section
2.27).

**Sizing rule (Dec 2026, FOLLOWUPS 250 B; alembic 0155).**
`OperationalInputs.operation_reserve_sizing`:

| Rule | Reserve | In the gap-fill divisor |
|---|---|---|
| `months` (default) | basis × `operation_reserve_months` (above, unchanged) | `f_m · R` |
| `max_annual_ds` | the largest year's debt service — a bond DSRF | `f_m · 12` |
| `tax_exempt_lesser_of` | least of 10% of the loan, the largest year's DS, 125% × the average year's DS (federal DSRF limit) | `min(0.10, 12·f_m, 1.25·g)` |
| `fixed` | `operation_reserve_fixed_amount` | constant added to effective uses |

`f_m` is the sizer's monthly-equivalent DS per $ (for custom payment terms
the largest year ÷ 12, §2.12), so `12·f_m` is the largest year exactly. `g`
is the average year's DS per $ over the loan's paying life (interest-only
years + amortization; pre-funded IR/CI months excluded) —
`_avg_annual_ds_per_dollar`. The write-back mirrors the rule on the final
principals (`_or_amount_for_rule`) and records which term bound in the Use
line's note. The OpEx fallback (`ds_check < opex_monthly`) applies to
`months` only.

**Several loans under a bond-style rule (FOLLOWUPS 250 leftover 5).** The
`max_annual_ds` / `tax_exempt_lesser_of` reserve covers the whole issue, and
the write-back takes the least of the issue's *totals*. The sizer used to
fund each loan's *own* least term (summed), and a gap-fill loan sized after
an earlier engine-sized loan that a coverage or loan-to-value test held back
funded none of that loan's reserve share or its own %-of-principal finance
costs — the earlier loan's divisor carried them, and its cap cut them off.
Both left Sources < Uses (tens of thousands of dollars on a $4M test deal,
not cents). Cause: the order the loans are sized in plus a per-loan least
term. Now (`_issue_reserve_terms`) each term is written as `a + b·P` for the
loan being sized — `a` from the fixed-amount loans beside and from any
earlier engine-sized loan held below its gap-fill amount (`_held_below_gap_fill`,
which also adds that loan's finance costs and issue discount), `b` per $ of
this loan — and the loan takes the least of the per-term solves, which is
the solve that funds the least of the totals. Sources = Uses within a dollar
(`tests/engines/test_reserve_several_loans.py`). One loan alone, or an
earlier loan that was not held back, sizes exactly as before. Not covered:
an earlier held-back loan's pre-funded construction interest. The same
sizing-order gap under the `months` rule is closed too (FOLLOWUPS 324
ruling 7, below).

**Months of today's payment (Steph 12-20, FOLLOWUPS 306).** Under the
`months` rule a loan with custom payment terms counts the payment it makes
today, not its largest year: interest only (`rate / 12`) while its first
paying phase is interest-only, else the amortizing factor
(`_current_payment_factor`; sizer and write-back both). The coverage tests
and the `max_annual_ds` / `tax_exempt_lesser_of` rules keep the largest
year. Before, the fixed-rate bond template held six months of the payment
that starts once principal does (year 8) while the variable one held six
months of today's interest-only payment; on Powell Heights (29 units) the
fixed reserve goes from $145,043 to $106,875 (six months of interest on
$4,750,000 at 4.5%).

**Everything paid to the lenders each month (FOLLOWUPS 324 ruling 5, Steph
12-22).** The `months` rule's debt-service basis is every scheduled loan's
payment today plus its yearly fees, a month's worth: the engine-sized loans
and the fixed-amount loans beside them (`_fixed_debts_beside`), each
`_or_months_monthly` = `_reserve_ds_monthly(current=True)` + the fees per $
(`_or_fee_per_dollar`: every percent fee the loan pays now, counted in
coverage or not, on the loan's own amount; a flat floor or cap is left out).
A loan paid from leftover cash has no scheduled payment and counts nothing.
Sizer and write-back read the same per-dollar factor (`_reserve_ds_factor`,
interest only while it is, on a scheduled loan with no custom payment terms
too; before, the sizer took the amortizing factor there while the write-back
booked interest only, leaving Sources above Uses). The OpEx floor compares
OpEx with this whole basis. Before, only the engine-sized loans' payment
counted: Churchill Village held six months of $71,344 (the senior bonds'
interest) while $87,880 went to the lenders each month; now
$526,099 = 6 × $87,683.

**A held-back loan's share under `months` (FOLLOWUPS 324 ruling 7, Steph
12-22).** As for the bond-style rules: an engine-sized loan sized ahead and
held below its gap-fill amount by a lender limit could not fund its part of
the months reserve (its payment and fees × months) or its own percent
finance costs; the next gap-fill loan funds both (`_or_ds_fixed`,
`_or_carried`). Sources = Uses within a dollar
(`tests/engines/test_reserve_several_loans.py`; $36k–38k short before).

**The exemption check on a no-tax loan.** When a loan's tax escrow says the
deal pays no property tax (section 2.33) the tax lines are charged nowhere,
but the exemption analysis (section 5.4) still reads them, as what the homes
would pay, so its tax saved and its set-aside homes (which the bond rule
check counts) are not zeroed by the setting.

**Fixed-amount loans beside an engine-sized one (Dec 2026, 250 rebuild).**
`max_annual_ds` and `tax_exempt_lesser_of` cover every scheduled loan of the
deal, not only the auto-sized ones (a bond reserve covers the whole issue):
a fixed-amount debt (`_fixed_debts_beside`: not auto, not a bridge, not
retired by another source, not leftover-cash) adds `par × rule coefficient`
to the sizer's fixed uses and its debt service to the booked reserve's basis.
Its pre-funded interest (an IR / CI phase of its `carry.schedule`,
`_compute_preop_carry_cost`) is likewise a fixed use and is booked into the
Interest Reserve / Capitalized Construction Interest line. `months` and
`fixed` are unchanged. A schedule's IR / CI months that run past
construction with no lease-up IR pool to net income against (a bond's
capitalized interest into operations) are booked at the full balance, the
way the sizer funds them -- before, the sizer funded them and the Use line
dropped them (Sources > Uses).

**Earnings.** `operation_reserve_earnings_rate_pct` (annual %): from the
month after the reserve is seeded (first stabilized month) until exit, the
reserve balance (capped at the reserve amount) earns `rate/12` a month,
booked as a "Reserve Interest Earnings" capital-event inflow in that month's
net cash flow — a DSRF's earnings credited against debt service. Not NOI and
not debt service, so DSCR is unchanged. Blank = no earnings (as before).

**Earnings limited to the bonds' yield (FOLLOWUPS 250 leftover 3).**
`operation_reserve_earnings_yield_capped` (Model Settings, "No more than the
bonds' yield"; alembic 0168; default off = the rate as entered). Ticked, the
rate used is `min(rate, bond yield)`, the bond yield being the par-weighted
arbitrage yield (`source.loan_cost.arbitrage_yield_pct`, §2.16, written
earlier in the same compute) of the loans marked tax-exempt — or, if none is
marked, of every loan with a yield; none of those loans with a yield = no
cap (a tax-exempt loan whose yield is not worked out is never capped by the
taxable loans' yield, FOLLOWUPS 341). The
federal arbitrage rule limits what tax-exempt bond money held in a reserve
may earn to the bonds' yield. The earnings line records `earnings_rate_pct`
(the rate used) and `yield_cap_pct`; §2.30's earnings warning reads the
capped rate. (Real bond documents allow yield restriction by other means,
e.g. a yield reduction payment; the engine models only the cap.)

**A bond's capitalized interest fund** is already an interest-reserve carry
phase of N months on a fully drawn loan (`duration: months`,
`draw_type: fully_drawn`): N months of interest on par. DBC CDCO: 6 months on
$14.73M at 7.5% + $430K at 9% = $571,725. Earnings on unspent proceeds are the
float-earnings source (Appendix I).

### Stabilization milestone is required

All three reserve windows reference the Stabilization milestone. The
runtime service `app/services/stabilization_milestone.py:ensure_stabilization_milestone`
auto-creates one on every builder load when missing, anchored to
the natural predecessor (operation_lease_up > construction >
pre_development > close). Alembic 0110 backfilled all pre-existing
projects.

The bank-account proof (`_run_bank_account_proof`) extends to a
**Stabilization-anchor validator** (Slice 5d): it computes the
first operating-window month where `NOI ≥ DS` from the actual
curves — the curve-derived Stabilization point — and compares
against the user's anchor:

| Anchor vs curve | Result |
|---|---|
| Anchor earlier than curve | `status="error"` — IR window ends before NOI can carry DS; OR is absorbing what should still be IR coverage. Red banner. |
| Anchor later than curve | `status="warning"` — OR sized for longer runway than needed. Conservative; deal still pencils. |
| Anchor matches curve | No payload added. |

The validator does **not** block compute. It surfaces on the
Underwriting view via `OperationalOutputs.bank_account_proof.stabilization_anchor`.

### Plain English (all three)

> **IR.** "Cover every dollar of interest the lender wants from
> Source Start through Stabilization. Don't take credit for the
> rent that hasn't shown up yet."
>
> **ODR.** "Cover the months where OpEx is higher than the rent
> ramp can pay. Stop covering once Stabilization arrives — the
> deal can carry itself from then on."
>
> **OR.** "Park `R` months of cushion at Stabilization so the
> deal survives a quarter or two of bad performance without
> defaulting."

### Cash Flow Support Reserve (CFSR) [investor, lender, app]

**Status.** Retired as an auto-emitted reserve. CFSR remains in the
engine vocabulary as a **manual / per-scenario-allowlist** label so
legacy deals continue to load and per-deal LP requests can be
honored. New deals should size ODR (curve-driven) instead.

**Where it can still appear.** A `UseLine` carrying the label
`Cash Flow Support Reserve` is treated as balance-only (excluded
from TPC), carried as opening cash in the bank-account proof
(included in `bank_account_extractor._RESERVE_LABELS`), and
rendered on the S&U sheet under its own row with a named cell
`s_cfsr_amount`.

**Why retired.** CFSR was sized post-hoc from a bank-account-proof
shortfall, creating a circular self-funding loop that needed
multiple convergence passes. ODR sizes off the same operating
curves the lender underwrites and clears in one pass.

### Bank-Account Solvency Proof [investor, lender, app]

**Definition.** A period-level simulation that walks the bank
balance month by month from Day 0 (Close) through Stabilization
and verifies the balance never breaches the operating reserve
floor. Surfaces as `OperationalOutputs.bank_account_proof`.

**Reported fields (engine output).**
```
{
  "opening_cash":          Day-0 cash from reserve Uses,
  "min_balance":           lowest cash held over the window,
  "min_balance_date":      ISO date of the lowest-cash month,
  "max_shortfall":         largest dip below the reserve floor,
  "max_shortfall_date":    ISO date of the worst breach,
  "is_solvent":            True when no breach occurred,
  "co_period":             month index of Construction Completion,
  "stabilized_period":     month index of Stabilization,
  "months_simulated":      window length,
  "proof_start":           "day_0" | "co" | "stabilized",
  "stabilization_anchor":  user-vs-curve anchor validator (Slice 5d)
}
```

**Investor Summary tile.** The Excel export's Underwriting Summary
sheet aggregates across projects, picks the worst-case (lowest
`min_balance`) row, and emits the named cells
`s_bank_proof_min_balance`, `s_bank_proof_min_balance_date`, and
`s_bank_proof_is_solvent`. Insolvent rows additionally emit
`s_bank_proof_max_shortfall` and `s_bank_proof_max_shortfall_date`.

**Engine source.** `_run_bank_account_proof` in
`app/engines/cashflow.py`; window extraction in
`app/engines/bank_account_extractor.py`. Full math in Appendix G.

### Deferred Developer Fee Balance [investor, lender, app]

**Definition.** The unpaid portion of the Developer Fee that the
sponsor agrees to leave in the deal at Close, repaid from
operating cash flow per the waterfall. Persisted as
``OperationalOutputs.dev_fee_balance_series`` (Phase B, 2026-06-02).

**Schedule shape.**
```
{
  "opening_at_close":    str(Decimal),
  "fully_paid_period":   int | None,
  "total_paid":          str(Decimal),
  "remaining_at_horizon": str(Decimal),
  "periods": [
    {
      "period":                 int,
      "opening_balance":        str(Decimal),
      "paydown_from_waterfall": str(Decimal),
      "paydown_from_float_topup": str(Decimal),
      "closing_balance":        str(Decimal),
    }
  ]
}
```

**Excel surfaces (Underwriting Cash Flow).**
- ``r_uw_cf_ddf_balance`` — end-of-year closing balance, summed
  across projects. Y0 carries ``opening_at_close``. Years past
  ``fully_paid_period`` show $0.
- ``r_uw_cf_ddf_recovered`` — sum of ``paydown_from_waterfall +
  paydown_from_float_topup`` for periods inside each year.

**Engine source.** ``app/engines/dev_fee_balance.py``;
``OperationalOutputs.dev_fee_balance_series`` written by
``compute_waterfall``. Float-paydown contributions come via
``float_topups_by_milestone`` (Float Earnings Phase B).

### Float Earnings (Found Money) [investor, lender, app]

**Definition.** Treasury-yield earnings on a parent debt source's
drawn-but-unspent balance during construction. When a debt
module's ``balance_earns_interest=True``, the funded principal
sitting in the deposit account between Close and full deployment
earns interest at the user-entered ``yield_pct``. The accumulated
yield is then re-injected into the deal as a "Found Money"
source.

**Source schema.** A separate ``CapitalModule`` carries
``vehicle_type="float_earnings"``, ``source.parent_module_id``
pointing at the debt module, ``source.yield_pct`` (annual %), and
splits ``dev_fee_split_pct`` / ``debt_paydown_split_pct``
controlling where the accrued amount lands.

**Engine output.** ``OperationalOutputs.float_earnings_series``:
```
{
  "sources":             [{float_source_id, parent_module_id,
                            total_earnings, schedule[...]}],
  "found_money_periods": {str(period): float},
  "warnings":            [...]
}
```

**Excel surface.** ``r_uw_cf_float_earnings`` row ("Construction Fund
Interest Earned (Found Money)") on Underwriting Cash Flow sums the
"Found Money → Waterfall" items per year and is part of the Levered
formula (since 2026-12-13 the levered series counts it, §7.6). The S&U Sources
block already renders each float-earnings ``CapitalModule`` as
its own row via the existing ``s_<slug>_principal`` mechanism —
no extra named cell needed.

**Engine source.** ``app/engines/float_earnings.py``;
``compute_scenario_float_earnings`` runs inside the cashflow
convergence loop. Phase B (commit ``dc4de2c``) routes operating
NCF through a ``deferred_developer_fee`` waterfall tier so the
``debt_paydown_split`` and ``dev_fee_split`` interact correctly.

### Acquisition Fee [investor, lender, app]

**Definition.** A separate sponsor fee paid at close, computed as a
percentage of the purchase price. Appears as its own UseLine when
``dev_fee_acquisition_treatment="separate_fee"`` on the auto Dev Fee
row; the engine maintains it via ``is_auto_acquisition_fee=True`` so
the amount re-derives whenever the purchase price changes.

**Calculation.**
```
acquisition_fee_amount = acquisition_fee_pct × purchase_price
```

**Excel surfaces.**
- ``s_acquisition_fee`` — first-occurrence cell in the S&U Acquisition
  cost section (auto Acquisition Fee rows render under Acquisition
  rather than Soft Costs, regardless of their stored ``cost_category``).
- ``s_acquisition_fee_pct`` — input percentage on Block A of the
  Assumptions sheet.

**Engine source.** ``app/engines/dev_fee.py``; the Acquisition Fee row
is created and maintained alongside the auto Dev Fee row whenever the
treatment is ``separate_fee``. Setting any other treatment deletes the
row.

### Dev Fee Caps (per Source) [investor, lender, app]

**Definition.** Each ``CapitalModule`` may carry a ``fee_terms``
JSONB rule that limits how much of the Developer Fee that source can
fund. The engine evaluates every source's allowable amount and the
lowest one becomes the **binding** cap — the source the deal would
hit first if Dev Fee were sized up.

**Cap kinds (any field optional — null means "no cap of this kind").**
- ``max_pct`` — maximum Dev Fee as a percentage of basis.
- ``per_unit_cap`` — maximum dollars per unit (residential).
- ``absolute_cap`` — a hard dollar ceiling.
- ``basis_inclusions_override`` / ``basis_exclusions`` — which cost
  buckets feed the basis for this source.

**Excel surface.** ``r_su_dev_fee_caps`` — table on the S&U sheet
under the Sources block, one row per CapitalModule with non-empty
``fee_terms``. Columns: Source, Max %, Per-Unit Cap, Absolute Cap,
Allowable $, Binding (✓/—). The binding row is rendered bold; the
binding source is read from
``UseLine.dev_fee_binding_context.binding_source_id``.

**Engine source.** ``app/engines/dev_fee.py`` — the multi-source
binding pipeline (``_compute_one_fee`` + binding selector). Per-source
allowables are persisted on the Dev Fee UseLine's
``dev_fee_binding_context.per_source_allocation``.

### Dev Fee Release Schedule [investor, lender, app]

**Definition.** Milestone-weighted disbursement plan for the
Developer Fee. Each weight is a fraction (0–1) tied to a milestone;
when that milestone clears, the engine releases ``weight × elected_fee``
in that period. A separate ``final_holdback`` releases its ``pct`` at
the chosen milestone. Sum of all ``weights[].weight + final_holdback.pct``
must equal 1.0 (validated at write and again before scheduling).

**Stored shape.** ``UseLine.dev_fee_release_schedule``:
```
{
  "weights": [{"milestone_id": UUID, "weight": Decimal}, ...],
  "final_holdback": {"milestone_id": UUID, "pct": Decimal}
}
```

**Excel surface.** ``r_su_dev_fee_release`` — table on the S&U sheet
under the Caps block, one row per weight plus a final holdback row.
Columns: Milestone, Weight %, Holdback %. Mini-block omitted when
schedule is empty (legacy "release at close" behavior).

**Engine source.** ``app/engines/dev_fee.py`` — the schedule drives
the timing entries on the auto Dev Fee row. The Assumptions sheet
cell ``s_dev_fee_final_holdback_pct`` mirrors the final-holdback
percentage for at-a-glance review.

### Retired reserve concepts

The following UseLine labels are no longer auto-emitted by the
engine. Alembic 0109 remaps any leftover `dev_fee_basis_bucket`
values to the new vocabulary; the labels themselves no longer
appear in `BASIS_BUCKETS`.

| Retired label | Replacement |
|---|---|
| `Lease-Up Reserve` | Subsumed into umbrella `Interest Reserve` |
| `Construction DS Reserve` | Subsumed into umbrella `Interest Reserve` |
| `Cash Flow Support Reserve` | `Operating Deficit Reserve` (curve-driven) |
| `Pre-Development Interest Reserve` | Subsumed into umbrella `Interest Reserve` |
| `Acquisition Interest Reserve` | Subsumed into umbrella `Interest Reserve` |
| `Construction Interest Reserve` | Subsumed into umbrella `Interest Reserve` |

The `_lease_up_carry` PI-amortization-during-lease-up code path
and the `Construction DS Reserve` UseLine writer are retained in
the engine but no longer fire for IR-carry loans on the new spec
(they remain as fallbacks for legacy non-IR PI loans). Their
removal is tracked as an open item.

---

## 4. Revenue / NOI

### Gross Revenue [investor, lender, app]

**Definition.** Sum of escalated stream amounts before vacancy, bad debt, and
concessions. Also called Gross Potential Rent (GPR) when all streams are rent.

**Calculation.**
```
gross_revenue = Σ escalated_stream_amount  (per period, summed across active streams)
```

**Engine source.** `_compute_period` in `app/engines/cashflow.py`.

**Notes / edge cases.** Only meaningful in `revenue_opex` mode. In `noi` mode,
the engine reports gross revenue equal to NOI by construction.

### EGI (Effective Gross Income) [investor, lender, app]

**Definition.** Gross revenue minus vacancy loss, bad debt, and concessions —
the income actually expected to be collected before operating expenses.

**Calculation.**
```
EGI = gross_revenue − vacancy_loss − bad_debt − concessions
```

**Engine source.** `_compute_period` in `app/engines/cashflow.py`.

**Floor invariant.** EGI is floored at zero. When `bad_debt + concessions > after_vacancy`
(e.g. full vacancy with non-zero deduction percentages), both are scaled down proportionally
so their sum equals `after_vacancy` exactly, preserving the accounting identity:

```
net_income + vacancy_loss + bad_debt + concessions == gross_revenue
```

**Notes / edge cases.** Bad debt and concessions are separate percentage
deductions from GPR (default 0%). They match the standard CRE pro forma
format and enable HelloData/CoStar feeds that supply them as distinct fields.

### NOI (Net Operating Income) [investor, lender, app]

**Definition.** EGI minus operating expenses minus CapEx reserve. The
income-statement bottom line above the debt-service deduction.

**Calculation.**
```
NOI = EGI − OpEx − CapEx_Reserve
```

In `noi` mode the user enters NOI directly and the engine applies an annual
escalation factor anchored at the first stabilized month (see §4.6).

**Engine source.** `_compute_period` writes monthly NOI into `CashFlow.noi`;
`OperationalOutputs.noi_stabilized` materializes the stabilized annual value.

**Notes / edge cases.** CapEx Reserve sits below NOI because it is a cash
deduction, not an accounting expense. The distinction matters: DSCR uses NOI
(excluding CapEx) while cash-on-cash uses distributable cash (including
CapEx). See §5.3.

### Stabilized NOI [investor, lender, app]

**Definition.** The first year's annualized NOI once lease-up has completed
and occupancy reaches `stabilized_occupancy_pct`.

**Calculation.**
```
stabilized_noi = NOI_monthly_at_first_stabilized_month × 12
```

**Engine source.** `OperationalOutputs.noi_stabilized` (per project), summed
across projects by `rollup_summary` for scenario-wide display.

**Excel formula (Phase 4 hero-KPI conversion, 2026-05-24).** The
Underwriting Summary "Combined Stabilized NOI" cell is now the hybrid
formula `=IF(s_pf_noi_y1>0, s_pf_noi_y1, <engine_fallback>)`. The
underlying `s_pf_noi_y1` named cell points at Stabilized Y1 of the Pro
Forma NOI line, which is itself a formula chain back to Block F (revenue)
and Block G (OpEx) inputs. Since 2026-12-21 (Steph: "stabilized year") the
Pro Forma is on the stabilized-year basis, so Stabilized Y1 NOI *is* this
stabilized NOI (first stabilized month × 12) to the dollar, construction
deals included (Appendix F, "Stabilized Year Basis"). LP edits to any
single revenue stream or OpEx line ripple through Pro Forma Y1 → this KPI
without re-running the engine. The engine value is preserved as the
false-branch fallback for a sheet whose Y1 NOI is not positive.

The companion **Stabilized DSCR (combined)** cell is the related
formula `=IF(AND(s_pf_noi_y1>0, s_pf_debt_service_y1>0),
s_pf_noi_y1/s_pf_debt_service_y1, <engine_fallback>)` where
`s_pf_debt_service_y1` is Stabilized Y1 of the Pro Forma debt-service line
(per-loan annual P&I, each gated on the loan being in force in the year
that ends 12 months after `s_pf_stab_month` — see §2.2).

**Notes / edge cases.** This is the NOI used by `dscr_capped` and
`dual_constraint` debt sizing modes. Drift between stabilized NOI used for
sizing and stabilized NOI computed in the cash flow loop is the reason the
`/compute` endpoint runs a fix-point iteration (§4.7).

### 4.1 Two income modes

`Scenario.income_mode` selects between:
- **`revenue_opex`** (default): sum `IncomeStream` rows minus `OperatingExpenseLine` rows → NOI
- **`noi`**: user enters stabilized NOI directly via `OperationalInputs.noi_stabilized_input`; engine applies an annual escalation factor

Both produce the same downstream math (DSCR, reserves, gap-fill). The difference is where NOI comes from.

### 4.2 Income streams (revenue_opex mode)

**Schema (deal.py:372):**
```python
class IncomeStream:
    unit_count: int | None
    amount_per_unit_monthly: Decimal | None
    amount_fixed_monthly: Decimal | None
    stabilized_occupancy_pct: Decimal      # default 95
    bad_debt_pct: Decimal                  # default 0 — % of GPR lost to bad debt
    concessions_pct: Decimal               # default 0 — % of GPR lost to concessions
    renovation_absorption_rate: Decimal | None  # if set, ramps premium 0→100% over reno+lease-up
    escalation_rate_pct_annual: Decimal    # default 0
    active_in_phases: list[str]            # e.g. ["lease_up", "stabilized"]
```

**Base amount per month:**
```
if amount_fixed_monthly is set:
    base = amount_fixed_monthly
else:
    base = amount_per_unit_monthly × unit_count
```

**Per-period computation:**
```
escalated = base × (1 + escalation_rate)^(period/12)

# Renovation absorption: if renovation_absorption_rate is set, ramp
# the premium linearly from 0→100% over reno + lease-up months
if renovation_absorption_rate > 0 and phase is reno/construction/lease-up:
    absorption = min(period + 1, reno_months + leaseup_months) / (reno_months + leaseup_months)
    escalated = escalated × absorption

after_vacancy = escalated × occupancy_pct_this_phase
vacancy = escalated − after_vacancy
bad_debt = escalated × bad_debt_pct
concessions = escalated × concessions_pct
# proportional cap: if bad_debt + concessions > after_vacancy, scale both down
# so net_income floors at 0 and accounting identity holds
if bad_debt + concessions > after_vacancy:
    scale = after_vacancy / (bad_debt + concessions)
    bad_debt = bad_debt × scale
    concessions = after_vacancy − bad_debt
net_income = after_vacancy − bad_debt − concessions  # >= 0
```

Summed across all active streams → gross_revenue, vacancy_loss, EGI.

**Bad debt and concessions** are separate percentage deductions from GPR, distinct from vacancy. Default to 0% (backward-compatible). These match the industry-standard CRE pro forma structure where vacancy, bad debt, and concessions are separate line items between GPR and EGI.

**Why `(1 + rate)^(period/12)`?** This is continuous annual escalation — `rate = 3%` compounds monthly at `(1.03)^(1/12) − 1 ≈ 0.247%`. At month 24 (two years in), the factor is `1.03^2 = 1.0609` exactly.

### 4.3 Occupancy ramp (lease-up)

**Formula:**
```
step = (stabilized_occ − initial_occ) / (months − 1)
occupancy_month_i = clamp(initial_occ + step × i, 0, stabilized_occ)
```

Where `initial_occ` defaults to 50% and `stabilized_occ` defaults to 95% (configurable per stream / per deal).

**Why 0% initial when NULL?** This is the `OperationalInputs.initial_occupancy_pct` field. In new construction it should be 0%; in acquisition-with-repositioning it should be ~60% (existing tenants retained). **As of 2026-06-03 the engine defaults NULL to 0%** (matching the wizard slider's default rendering and the slider label text "0% = new construction (no pre-leasing)"). Before that date the engine defaulted NULL to 50%, which produced a silent mismatch where the wizard slider rendered at 0 but the cash-flow loop ran the deal as if the slider were at 50 — surfaced on deal `cf0e77c3` when Operating Deficit Reserve sized at $0 despite an actual operating shortfall. The New Deal Wizard (collected since 2026-05-29) supplies an explicit value on the way in for all new deals; legacy deals on NULL now read 0%.

**Shared ramp helper (2026-06-03).** The lease-up occupancy formula lives in `app/engines/cashflow_compile.py:lease_up_ramp_occupancy` and is called from three call sites that previously had divergent implementations:

| Call site | What it scales | Pre-2026-06-03 behavior |
|---|---|---|
| `_stream_occupancy_pct` | Per-stream revenue occupancy | Read `lease_up_curve` (linear / s_curve) |
| `_compute_period` OpEx ramp | Per-line OpEx where `scale_with_lease_up = True` | **Always linear** regardless of slider |
| `_odr_pool` integral | OpEx side of `Σ max(OpEx − LUR, 0)` | **Always linear** regardless of slider |

Result of the divergence: an S-curve deal had revenue ramping S-shape while OpEx ramped linear, producing a shape mismatch that fed into Operating Deficit Reserve sizing. The shared helper aligns all three call sites — revenue, OpEx, and ODR now walk the same curve with the same `initial_occupancy_pct`, `stabilized_occupancy` (0.95), and `lease_up_curve_steepness` (default 5) inputs.

**S-curve option.** When `OperationalInputs.lease_up_curve = "s_curve"`, the ramp uses a logistic function instead of linear:

```
t_norm = month_index / (months - 1)           # 0.0 → 1.0
raw = 1 / (1 + e^(-k × (t_norm - 0.5)))       # logistic sigmoid
normalized = (raw - sigmoid(-k/2)) / (sigmoid(k/2) - sigmoid(-k/2))
occupancy = initial_occ + (stabilized_occ - initial_occ) × normalized
```

Where `k` = `lease_up_curve_steepness` (default 5; range 1=flat to 10=steep). At k=5 this produces the classic slow-start → rapid-middle → slow-finish absorption pattern observed in real lease-ups. The normalization ensures occ(0) = initial and occ(N) = stabilized exactly.

**When to use S-curve.** Large new-construction or major-reno projects where absorption follows a marketing-driven pattern. Keep linear (default) for smaller value-add deals where units turn one at a time.

### 4.4 Occupancy in hold / renovation phases

**Hold phase:** `stabilized_occ × (1 − hold_vacancy_rate_pct)` — user-specified vacancy during the hold period (e.g., while planning renovations).

**Renovation phase:** `stabilized_occ × (1 − income_reduction_pct_during_reno)` — user-specified income hit during renovations.

### 4.5 Renovation absorption rate (value-add premium phase-in)

When `renovation_absorption_rate` is set on an income stream, the stream's escalated amount is scaled by an absorption fraction that ramps linearly from 0 to 1 over the combined renovation + lease-up timeline:

```
total_abs_months = renovation_months + lease_up_months
absorption_frac = min(current_period + 1, total_abs_months) / total_abs_months
escalated_amount = escalated_amount × absorption_frac
```

**Why this matters for value-add deals.** In a 200-unit renovation where you're adding a $200/mo premium, not all units come online at once. Without absorption, the pro forma shows full premium from day one — overstating Year 1-2 revenue, which directly affects:
- Leveraged IRR (very sensitive to early-period cash flows)
- DSCR during the ramp period (could show false covenant breach)
- Draw schedule sizing (lower early cash flow = more reserves needed)

**When to use.** Set `renovation_absorption_rate = 1.0` on premium-driven income streams for value-add deals. Leave it `NULL` (default) for acquisition deals where income is already stabilized.

**Discrete capture schedule (engine only — not exposed in UI).** The engine supports `renovation_capture_schedule` as a JSON array of `{year, capture_pct}` entries for PropRise-style discrete steps. However, the UI exposes only the continuous ramp (`renovation_absorption_rate`). The discrete schedule is available for API/import use but is not a primary modeling path. Continuous ramp is simpler to configure and produces smoother cash flows.

### 4.7 LTL Catchup Escalation

When an income stream has `catchup_target_rent` set, the engine applies accelerated escalation capped at `LTL_CATCHUP_CAP_PCT` (hardcoded 10%) per year until the target is reached, then reverts to normal `escalation_rate_pct_annual`.

**Formula (per year):**
```
if current_rent < catchup_target_rent:
    increase = min(target - current, current × 0.10)
    current = current + increase
else:
    current = current × (1 + normal_escalation_rate)
```

**Example** ($1,200 in-place → $1,500 market, 10% cap, 3% normal):
```
Year 0: $1,200 (in-place)
Year 1: $1,200 + min($300, $120) = $1,320  (10% cap binds)
Year 2: $1,320 + min($180, $132) = $1,452  (10% cap binds)
Year 3: $1,452 + min($48, $145)  = $1,500  (gap closed, full amount < cap)
Year 4: $1,500 × 1.03            = $1,545  (normal escalation resumes)
```

**Partial-year interpolation.** Within a year, the catchup increase is pro-rated by month: `increase × (month_in_year / 12)`. This preserves monthly granularity.

**Why 10% cap?** A 10% annual rent increase is at the upper end of what the Portland multifamily market can absorb without mass turnover. Higher increases (15-20%) are theoretically possible but cause vacancy spikes that offset the revenue gain. The cap is a global constant (`LTL_CATCHUP_CAP_PCT`) — not user-configurable — to enforce realistic modeling.

**Relationship to renovation absorption.** LTL catchup and renovation absorption are independent and apply to different unit pools:
- **LTL catchup** applies to units NOT being renovated — closing the gap between in-place and market rent through lease renewals
- **Renovation absorption** applies to units being renovated — phasing in the post-renovation premium as units are turned

For units in the value-add pool, renovation supersedes LTL: the unit goes directly from `in_place_rent` to `post_reno_rent`. The LTL gap ($300 in the example) is captured implicitly because `post_reno_rent` ($1,800) already exceeds `market_rent` ($1,500).

### 4.8 Unit Strategy Assignment (unit_mix JSONB)

> **Storage (migration 0072):** `unit_mix` is now a JSONB column on `Project` (not a standalone DB table). Each element is a dict with the fields below. Deep-copied from the Opportunity at Project creation. Edit inside a Deal never writes back to the Opportunity.

| Strategy | Driving Fields | Rent Trajectory |
|---|---|---|
| `base_escalation` | `in_place_rent_per_unit` | `in_place` → normal annual escalation |
| `ltl_catchup` | `in_place_rent_per_unit`, `market_rent_per_unit` | `in_place` → accelerated (cap 10%/yr) to `market_rent` → normal |
| `value_add_renovation` | `post_reno_rent_per_unit`, `renovation_absorption_rate` | `in_place` → renovation → `post_reno_rent` → normal |

**UnitMix schema fields (April 18 2026):**

| Field | Type | Notes |
|---|---|---|
| `label` | str | Display label (e.g., "1BR/1BA") |
| `unit_count` | int | Number of units of this type |
| `avg_sqft` | Numeric(18,2) | Average square footage |
| `beds` | Numeric(4,1) | Bedrooms: 0, 1, 2, 3, 4, 5+ (5 represents "5 or more") |
| `baths` | Numeric(4,1) | Baths in 0.5 increments: 0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5+ |
| `in_place_rent_per_unit` | Numeric(18,2) | Current tenant rent (loss-to-lease anchor) |
| `market_rent_per_unit` | Numeric(18,2) | Market rent (LTL target + property value basis) |
| `post_reno_rent_per_unit` | Numeric(18,2) | Post-renovation rent (value-add strategy only) |
| `unit_strategy` | str | `base_escalation` / `ltl_catchup` / `value_add_renovation` |

**Removed April 18 2026**: `avg_monthly_rent` (legacy). It duplicated `in_place_rent_per_unit` semantically and created ambiguity. Migration 0046 drops the column. Bed/bath were added as numeric variables so comp-data ingestion (HelloData, etc.) can populate them directly.

**Derived building totals (Excel export inputs, May 12 2026):**

| Total | Source | Notes |
|---|---|---|
| Total units | `Σ unit_mix[].unit_count` | Captured per row at pro forma import or in the unit-mix editor |
| Net rentable sq ft | `Σ (unit_mix[].unit_count × unit_mix[].avg_sqft)` | Computed at read time; no separate column |
| Gross building sq ft | **stubbed** | No active capture path. Previously collected via the wizard's "Building Data Needed" step (removed 2026-05-12). Re-introduce when a workflow needs it; Excel exports currently leave the cell blank or echo net rentable. |

**Apply to Revenue** (endpoint: `POST /ui/models/{id}/unit-mix/apply-to-revenue`) auto-generates IncomeStream rows per unit type:
- `ltl_catchup` units → stream with `catchup_target_rent = market_rent_per_unit`, base = `in_place_rent_per_unit`
- `value_add_renovation` units → stream labeled `"{unit} Rent (Renovated)"` with `renovation_absorption_rate = 1.0`, base = `post_reno_rent_per_unit or market_rent_per_unit or in_place_rent_per_unit`
- `base_escalation` units → stream with standard escalation only, base = `in_place_rent_per_unit or market_rent_per_unit`

Idempotent — re-running replaces matching-labeled streams, preserves one-off streams (parking, laundry, etc.). Only available in `revenue_opex` mode; hidden in `noi` mode.

### 4.6 NOI-mode direct input

```python
_noi_annual = _to_decimal(inputs.noi_stabilized_input)
_esc_period = max(0, period - first_stab_period)  # anchored at first stabilized month
_esc_factor = _growth_factor(inputs.noi_escalation_rate_pct or Decimal("3"), _esc_period)
_noi_monthly = _q(_noi_annual / Decimal("12") * _esc_factor)
```

Applied month-by-month in stabilized/lease-up/exit phases. Construction phases see `_noi_monthly = 0`.

**Escalation anchor (important — April 18 2026).** Escalation is anchored at `first_stab_period` (the month index of the first stabilized period), **not** at deal month 0. Semantics: the user-entered `noi_stabilized_input` is the NOI at **year 1 of stabilization**, the underwriting convention. Previously the engine applied escalation from deal month 0, so a 22-month construction/lease-up timeline lifted the displayed first-stabilized-month NOI above the raw input by `(1+rate)^(22/12)`. This caused DSCR in `dscr_capped` / `dual_constraint` sizing to drift above the minimum (e.g. 1.1557 instead of 1.15) because sizing used the raw input but display used the escalated value.

With the anchor fix:
- First stabilized month: `esc_period = 0` → `esc_factor = 1.0` → NOI = raw input
- Year 2 of stabilization: `esc_period = 12` → `esc_factor = (1+rate)^1`
- Lease-up months (if any, period < first_stab_period): clamped to 0 via `max(0, ...)` → factor = 1.0 (simplification — lease-up NOI isn't modeled separately in NOI mode)

The `first_stab_period` is computed once in the main compute loop from the phase plan and passed into `_compute_period`.

### 4.7 Fix-point iteration for DSCR convergence

When `debt_sizing_mode` is `dscr_capped` or `dual_constraint`, the **first** sizing pass within a compute can only use an **estimated** stabilized NOI (from `_estimate_stabilized_noi_monthly`) or a `prev_noi_stabilized` from a prior compute. The estimator misses escalation carry-in and capex reserve deductions; `prev_noi_stabilized` is stale if inputs changed. Either way, the NOI used for sizing may differ from the NOI the compute ultimately produces, causing DSCR to drift above the target minimum.

The `POST /api/models/{id}/compute` endpoint wraps `compute_cash_flows` in a fix-point loop:

```python
MAX_ITERATIONS = 5
DSCR_CONVERGENCE_TOLERANCE = Decimal("0.005")
for _iter in range(MAX_ITERATIONS):
    result = await compute_cash_flows(...)
    if sizing_mode not in {"dscr_capped", "dual_constraint"}:
        break
    cur_dscr = result.get("dscr")
    if prev_dscr is not None and abs(cur_dscr - prev_dscr) < TOLERANCE:
        break
    prev_dscr = cur_dscr
```

The iteration loop lives in the **compute endpoint** (`app/api/routers/models.py`), not inside `cashflow.py`. The cashflow engine runs a single pass — it accepts inputs and returns results. The endpoint calls `compute_cash_flows()` up to 5 times, each time feeding the prior pass's `OperationalOutputs.noi_stabilized` into the next pass's auto-sizer. This is why the constants `MAX_ITERATIONS` and `DSCR_CONVERGENCE_TOLERANCE` belong to the endpoint, not the engine.

Each iteration reads the **previous** `OperationalOutputs.noi_stabilized` (via the code at line 116 of `cashflow.py`) and passes it to `_auto_size_debt_modules` as `prev_noi_stabilized`. Iteration N+1 sizes using iteration N's actual computed NOI, so by iteration 2–3 the sized debt service matches the final NOI and DSCR converges.

- **Convergence tolerance**: 0.005× (half a basis point of DSCR).
- **Iteration cap**: 5. If math doesn't converge (shouldn't happen — NOI is debt-independent so convergence is in 2 passes), the 5th iteration's result is returned as-is.
- **Performance**: typical deals run in 2 iterations (~600ms–1s total). Cap of 5 bounds worst case at ~3s.
- **Observability**: `result["sizing_iterations"]` surfaces the count used (exposed to logs and the frontend).

Note: `gap_fill` mode doesn't iterate — only sizes once.

---

## 5. Operating Expenses

### 5.1 Stabilized OpEx (pre-compute)

Before the cash flow loop runs, we sum up stabilized OpEx to use in reserve sizing:

```python
opex_monthly_pre = ZERO
for line in expense_lines:
    active = {str(phase) for phase in (line.active_in_phases or [])}
    if "stabilized" in active:
        opex_monthly_pre += _q(_to_decimal(line.annual_amount) / Decimal("12"))
```

This feeds the `max(OpEx, DS)` computation in the operating reserve (§3.1).

### 5.2 Per-period OpEx

Each month in the cash flow loop, for each expense line active in the current phase:

```
line_growth = (1 + escalation_rate)^(max(period − 1, 0)/12)
line_base = (annual_amount / 12) × line_growth

if phase is lease_up and line.scale_with_lease_up:
    lease_up_scale = clamp(occupancy_ramp_this_month, floor_pct, 1.0)
    line_amount = line_base × lease_up_scale
else:
    line_amount = line_base
```

**Growth starts after month 1 (FOLLOWUPS 324 ruling 4, Steph 12-22).** Period 0 is
the closing month and month 1 the first month after it; both carry today's
prices, the offering memorandum's, and growth starts after month 1 (month 2
is one month grown, month 13 a full year): `_growth_months(period) =
max(period − 1, 0)` in `cashflow_compile.py`, used for rents, expense lines,
the legacy expense scalars, the replacement reserve, the lender's NOI
adjustments, the affordable-unit test year and the renovation capture and
loss-to-lease catch-up years. Before, month 1 was already one month of 3%
above the OM (about 0.25%). The Excel Pro Forma's Y1 grows each line by
`(1+esc)^(MAX(stab_month−1,0)/12)` to match. NOI mode is unchanged (already
anchored at the first stabilized month).

**Why `scale_with_lease_up` and `lease_up_floor_pct`?** Some expense lines (utilities, trash, leasing commissions) scale directly with occupancy — `scale_with_lease_up = True`, `lease_up_floor_pct = 0`. Others (property taxes, insurance, base salaries) are fixed — `scale_with_lease_up = False`, they stay at 100% regardless. Some are in between (maintenance at 50% minimum even when empty) — `scale_with_lease_up = True, lease_up_floor_pct = 0.5`.

The default when creating a new expense line is `scale_with_lease_up = False` (conservative: costs show at full during lease-up). Users opt in to lease-up scaling.

**Ramp curve consistency (2026-06-03).** When `scale_with_lease_up = True`, the OpEx ramp now calls the shared `lease_up_ramp_occupancy` helper in `app/engines/cashflow_compile.py` — the same helper that drives revenue occupancy and ODR sizing. Result: if the slider is set to S-curve, both revenue and OpEx ramp on the S-curve; if linear, both ramp linearly. Prior to this change, revenue honored the slider while OpEx always ran linear, producing a shape mismatch on S-curve deals.

### 5.3 Standard OpEx categories

All expense lines carry a `category` label drawn from `STANDARD_OPEX_CATEGORIES` in `app/models/deal.py`. The investor export groups lines by exact category label; the pro forma import parser maps arbitrary source labels to this vocabulary.

| Category | Typical contents |
|---|---|
| Real Estate Taxes | Property tax, special assessments |
| Insurance | Property & liability premiums |
| Jurisdiction Fees | Municipal levies — Gresham Police/Fire/Parks, city assessments |
| Property Management | On-site and off-site management fees |
| Utilities — Water/Sewer | Water, sewer, stormwater |
| Utilities — Electric | Common-area and unit electric |
| Utilities — Gas | Natural gas |
| Utilities — Trash | Garbage removal, recycling |
| Repairs & Maintenance | Routine repairs, elevator, general maintenance |
| Marketing & Leasing | Advertising, leasing commissions |
| Administrative | Office supplies, postage, printing |
| Payroll | Salaries, benefits, payroll taxes |
| Landscaping & Snow Removal | Grounds maintenance, snow removal |
| Pest Control | Pest and rodent treatment |
| Cleaning & Janitorial | Common-area cleaning |
| Security | Security monitoring, guard service |
| Resident Services | Tenant events, social services, resident programming |
| Legal | Legal fees, professional fees, licenses |
| Source Compliance | Funder monitoring fees — LIFT, OHCS, bond covenant reporting, HUD compliance |
| Bank/Software Fees | Bank service charges, property management software |
| Unit Turnover | Turnover cleaning, paint, minor repairs between tenants |
| Other | Catch-all for items not fitting above |

`"Other"` is the catch-all. The investor export groups by this exact label; typos create orphan groups. The pro forma import parser targets these labels for its confidence-scored mapping.

### 5.4 Affordable units for a property tax exemption (Dec 2026, FOLLOWUPS 273)

**What it decides.** Which unit types to make affordable so the property tax on their floor area is exempted (Portland NPLTE, ORS 307.540-.548 / City Code 3.101), following Steph's "Affordable Unit Selection Method -- 60% AMI Tax Exemption" (2026-12-13). Engine: `app/engines/affordable.py` (pure), wired in `cashflow._affordable_overlay` / `_affordable_rent`.

**Per unit-mix type, on the test year** (operating year 3 = first stabilized period + 24, the bank's DSCR year):

- `M` = gross rent limit(beds, program year) − utility allowance(beds, tenant-paid end uses or a building-specific override) − required fees per unit. Program years start July 1; limits grow `rent_limit_growth_pct` a year from the table year, the allowance 5% through 2027 then 3%, fees `fee_growth_pct` (0).
- `O` = planned rent − `M` (planned rent = the matching rent stream's per-unit rent escalated to the test period; stream ↔ unit-mix row by the app's label rule "{label}" / "{label} Rent").
- `T` = property tax in the test year (every expense line whose label is a property tax, plus the legacy scalar) × the unit's sf ÷ rentable sf ÷ 12.
- `R` = RAMP credit (water × water% + sewer/stormwater × sewer%, the tier's discounts) × sf ÷ RSF ÷ 12; 0 when water and sewer are not entered.
- **gain** = `T + R − max(O, 0) × (1 − vacancy)`, vacancy = 1 − stabilized occupancy + bad debt + concessions of that stream. The type goes affordable when gain > the org's bar (`affordable_min_gain_per_unit_monthly`, default $25 per unit per month); its rent is cut to `M` when `O > 0`.
- **RAMP tier**: the plan is evaluated at tier B and tier A; when the tier A plan's affordable floor area is under 70%, units are added cheapest gain-per-sf first (a type may be split) until it clears, and that topped-up plan is kept only when its total gain beats the tier B plan.
- No bedroom count (entered or read from the label: Studio/micro = 0, "2BR", "2x1"), no matching rent line, or no limit for the bedroom count → the type stays taxable ("unknown"), the cautious answer.

**Output.** `OperationalOutputs.affordable_analysis` (JSON) on every compute of a project with a unit mix and rent lines (not NOI mode): per type `planned_rent`, `max_rent`, `overage`, `tax_per_unit_mo`, `ramp_per_unit_mo`, `gain_per_unit_mo`, `verdict` (exempt_as_is / exempt_cut / topup / taxable / unknown), `exempt_units`, `note`; totals `annual_gain`, `tax_saved`, `ramp_credit`, `rent_given_up`, `low_income_share_pct`, `tier`; `exempt_start`, `cap_start`, `applied`, `warnings`.

**Applied (the project's `npl_enabled` toggle).** `_compute_period` receives the plan:
- capped streams: from `cap_start_period` the affordable units' rent is `min(rent, M(period))` with `M` recomputed each program year (line item `adjustments.affordable`: units, max_rent, rent_given_up, net_rent_given_up after vacancy);
- property tax lines (and the legacy scalar) × taxable share of floor area from the exemption start (`adjustments.taxable_share`, `tax_exempt_amount`);
- a "RAMP Water/Sewer Credit" negative expense line on operating months from the exemption start, grown with expense growth.
The exemption starts July 1 after the first January 31 application deadline on or after period 0 (the first milestone date); acquisitions cap rents from then, new construction from the first lease-up month (lease up at the limit). Both end with the program (`program_end_year`, June 2033 per PHB): full tax and market rents after, with a warning. **A no-tax loan** (2.33, `tax_escrow.no_tax`) takes the tax out of every month, so the program's end brings none back: the warning then says the model charges no tax in any year (or only the part a partial `exempt_share_pct` leaves), that the tax would return after the program's end if the exemption ends with it, and, with the toggle on, that the rent caps lift then (FOLLOWUPS 324 P2: Roseland was told tax returned after June 2033 while its cash flow charged none). Whether it should return is a question for Steph.

**Rules.** Built-in rule set `app/data/affordable_rules.py` (`portland_nplte`: PHB 2026 60% MFI gross limits, Home Forward 2026 utility allowances, RAMP tiers; sources in `docs/reference/`). **Where a program runs** (FOLLOWUPS 304): a rule set may name its cities (`places`; Portland's: `["Portland"]`). A property whose opportunity records another city (`city`, else the city its address names before ", OR") is not judged by it: `affordable.outside_program` sets every type to verdict `outside_program` with 0 affordable units and nothing saved, `outside_program` = the city, a warning first, `applied` false, no plan even with the toggle on; so the bond tax check (2.30) sees no homes set aside and warns. An unknown city, or a rule set naming no places, is judged as before. An org's saved copy of a built-in rule set keeps the built-in `places` when it has none. **Which program** (FOLLOWUPS 305, `affordable.pick_rule`): the deal's `npl_rule_set` when it covers the property's city, else the first rule set naming that city, else the deal's choice (judged outside it). **Eugene** (`eugene_lirhpte`, built in 12-20; Steph: "Like Portland"): Low-Income Rental Housing Property Tax Exemption, ORS 307.515-.523 / Eugene Code 2.937-2.940 / Resolution 5459; 60% AMI gross limits from the City's 2026 FAQ (studio $1,033, 1 BR $1,107, 2 BR $1,329, 3 BR $1,535, 4 BR $1,713; the FAQ's 5-bedroom figure is a misprint, so a 5-bedroom takes the 4-bedroom limit); Homes for Good 2026 multi-family allowances for Eugene (EWEB electric, gas, EWEB water, City of Eugene sewer, Sanipac trash); no water/sewer discount (no RAMP block, no RAMP warning); apply before December 1 (`application_deadline_month` 11, day 30), exempt from the next July 1 (`exemption_start` = the first program-year start after the deadline, which keeps Portland's January-deadline timing); `applications_until` 2030-06-30 (a later first deadline is warned, the exemption still applied); 20-year exemption, renewable, so no program end. The city's rule that the rent "reflect the full value of the property tax exemption" is not modelled: as in Portland, the deal keeps the tax saved less the rent given up (Steph 12-20). Sources in `docs/reference/` (eugene-lirhpte-faq-2026-06-12.pdf, eugene-resolution-5459-2025-10-27.pdf, homes-for-good-2026-*.pdf). The org overrides it in Settings → Organization → "Affordable Units" (org setting `affordable_rule_sets`, JSON of the same shape; empty = built-in), read through `app/settings/affordable.load_affordable_config`. Later places add rule sets; a deal picks one with `npl_rule_set`.

**Not modelled.** Over-income households in acquisitions; the percentage management fee's small pull toward cutting; the "pick full compliance when close" check (Steph 12-13: best mix only).

### OER (Operating Expense Ratio) [investor, lender, app]

**Definition.** Operating expenses divided by effective gross income —
the standard CRE operating-efficiency metric. Lower is better.

**Calculation.**
```
OER_period = operating_expenses_period / effective_gross_income_period
```

**Engine source.** Computed inline by the investor export from
`CashFlow.operating_expenses` and `CashFlow.effective_gross_income`
per annual bucket. Not stored as a single column on `OperationalOutputs`.

**Notes / edge cases.** Multifamily benchmarks: 35-45% is typical, 50%+ is
a yellow flag for the LP / lender. Returns "—" in the export when EGI = 0
(pre-stabilization periods).

### Yield on Cost [investor, lender, app]

**Definition.** Stabilized NOI divided by Total Project Cost — the asset's
unlevered earnings rate against what it cost to acquire/build. Headline
"is this deal reasonable on its own?" check.

**Calculation.**
```
yield_on_cost = NOI_stabilized / TPC
```

**Engine source.** Computed inline by the investor export's Underwriting
Summary "Property Valuation" section from `OperationalOutputs.noi_stabilized`
(summed across projects) and `OperationalOutputs.total_project_cost`.

**Notes / edge cases.** Equivalent to "going-in cap rate on cost." Compare
against the going-in market cap rate (`OperationalInputs.going_in_cap_rate_pct`)
to read the deal's yield premium / discount — see Cap Spread.

### Going-In Cap Value [investor, app]

**Definition.** Property value implied by capping stabilized NOI at the
going-in (acquisition) cap rate — the analyst's market valuation snapshot
at deal close.

**Calculation.**
```
going_in_cap_value = NOI_stabilized_combined / going_in_cap_rate
```

**Engine source.** Computed inline by the investor export's Property
Valuation section from `OperationalOutputs.noi_stabilized` and
`OperationalInputs.going_in_cap_rate_pct`.

**Notes / edge cases.** Differs from Direct Cap Value (Exit Cap basis)
only when the analyst sets going-in and exit cap rates differently, e.g.
modeling cap-rate decompression on exit. Common conservative pattern:
exit cap > going-in cap by 25-50 bps.

### Cap Spread [investor, lender, app]

**Definition.** Yield on Cost minus Going-In Cap rate — the deal's yield
premium (or discount) relative to the market cap input.

**Calculation.**
```
cap_spread = yield_on_cost − going_in_cap_rate
```

**Engine source.** Computed inline by the investor export's Property
Valuation section.

**Notes / edge cases.** Positive spread → buying below-market cap (yield
premium); negative → above-market acquisition price relative to NOI. A
spread of 100-200 bps is typical for value-add multifamily; below 50 bps
the deal needs cap compression or NOI growth to clear hurdle returns.

### Risk-Free Rate [investor, app]

**Definition.** The annualised risk-free benchmark rate (typically the
10-year US Treasury yield) at the time of underwriting. Used as the
denominator benchmark in the Spread Stack KPIs on the Underwriting
Summary sheet.

**Engine source.** `Scenario.risk_free_rate_pct` (nullable; falls back to
`settings.default_risk_free_rate_pct` = 4.25% when NULL). Set in the
Model Settings drawer.

**Notes / edge cases.** Scenario-level input, not a computed output. A
stale rate can make spreads misleading — update this when underwriting a
new deal if the rate environment has shifted materially.

### Cap Rate Spread [investor, app]

**Definition.** Going-in cap rate on cost minus the risk-free rate — the
unlevered risk premium the property earns over a T-bill.

**Calculation.**
```
cap_rate_spread = yield_on_cost − risk_free_rate
```

**Engine source.** Excel formula (Phase 4): the Cap Rate Spread cell on
Underwriting Summary is written as `=IFERROR(s_spread_cap_pct-s_rfr_pct,0)`.
`s_spread_cap_pct` is itself the formula `=IFERROR(s_combined_noi/s_total_project_cost,0)`,
so an LP edit to revenue / OpEx / Use lines re-derives NOI + TPC upstream
and the spread row follows without re-running the engine.

**Notes / edge cases.** A cap rate spread of 150–250 bps over the 10Y
Treasury is typical for stabilised multifamily. Below 100 bps the deal's
unlevered return offers little cushion vs. a risk-free alternative.

### Levered IRR Spread [investor, app]

**Definition.** Levered IRR minus a benchmark rate — quantifies the
return premium engineering (leverage + execution) delivers over a passive
benchmark. Two variants appear in the Spread Stack:

- **vs Cap Rate** (`s_irr_spread`): how much leverage adds to the
  unlevered going-in cap.
- **vs RFR** (`s_irr_rfr_spread`): total levered return premium over the
  risk-free rate.

**Calculation.**
```
irr_spread_vs_cap   = levered_irr − yield_on_cost
irr_spread_vs_rfr   = levered_irr − risk_free_rate
```

**Engine source.** Excel formula (Phase 4): both IRR Spread cells on
Underwriting Summary are written as formulas referencing
`s_combined_irr` (from the Primary KPI block, sourced from
`OperationalOutputs.levered_irr` via `rollup_summary`):

```
s_irr_spread      = =IFERROR(s_combined_irr-s_spread_cap_pct,0)
s_irr_rfr_spread  = =IFERROR(s_combined_irr-s_rfr_pct,0)
```

**Notes / edge cases.** Negative IRR vs Cap spread means leverage is
dilutive — the deal would return more unlevered. A positive spread of
200–400 bps over cap rate is a reasonable leverage hurdle for
value-add multifamily.

### Direct Cap Value [investor, app]

**Definition.** Property value implied by capping stabilized NOI at the
exit cap rate — the textbook valuation reconciliation against a DCF.

**Calculation.**
```
direct_cap_value = NOI_stabilized_combined / exit_cap_rate
```

**Engine source.** Computed inline by the investor export's Underwriting
Summary "Valuation Reconciliation" section from
`OperationalOutputs.noi_stabilized` (summed across projects) and
`OperationalInputs.exit_cap_rate_pct`.

**Notes / edge cases.** Should land within a few percent of the Modeled
Exit Value (engine-written sale events at the exit period). A wide delta
flags either the Exit Cap input or the underlying CF projection.

### Modeled Exit Value [investor, app]

**Definition.** Sum of `Sale` / `Exit`-prefixed `CashFlowLineItem` rows
in the exit period(s) — the engine's DCF-derived sale proceeds.

**Calculation.**
```
modeled_exit_value = Σ CashFlowLineItem.net_amount
                       where label.startswith("Sale" | "Exit")
```

**Engine source.** Synthesized in `_compute_capital_events_for_phase`
when `period_type == PeriodType.exit`; the export aggregates them across
projects.

**Notes / edge cases.** Compared against Direct Cap Value in the
Valuation Reconciliation section. Both numbers should converge if the
exit cap matches the implied DCF discounting; divergence is intentional
when the analyst has set `refi_cap_rate_pct` separately.

### Operating Expenses (OpEx) [investor, lender, app]

**Definition.** Recurring operating costs of the property — taxes, insurance,
property management, utilities, repairs, payroll. Sits between EGI and NOI on
the P&L.

**Calculation.**
```
opex_period = property_tax + insurance + opex_per_unit
            + Σ itemized_OperatingExpenseLine.amount
            + management_fee + carrying_cost
```

**Engine source.** `CashFlow.operating_expenses` (per project, per month).
Itemized rows live in `OperatingExpenseLine` and are summed in the engine's
per-period loop.

**Property management** (Steph 2026-12-16, FOLLOWUPS 280). A deal uses the fee it
has (an OM's, a pro forma's, or one typed in). Without one it carries a
"Property Management" line at the organization's `management_fee_pct`, charged on
income collected: `per_type = "pct_egi"`, `per_value` = the percent. Each month it
is that percent of the month's EGI, with no escalation or lease-up scaling of its
own; `annual_amount` holds what it comes to at stabilized income
(`refresh_percent_lines`), which the builder shows and sizing reads.
`app/services/management_fee.py` decides when a deal's expenses are first written:
creation, the import step, a project added to a deal, the first OM merged into an
empty deal. `management_fee` in the formula above is the old hidden
`OperationalInputs.mgmt_fee_pct`: 0 on new deals, and still charged, on top of any
line, by deals made before that date.

**Notes / edge cases.** OpEx differs from CapEx Reserve: OpEx hits the P&L
NOI line (DSCR uses NOI ÷ DS), CapEx is a below-NOI cash deduction (cash-on-
cash includes CapEx, DSCR doesn't). OpEx scales with occupancy when
`scale_with_lease_up = True`, with a configurable floor (`lease_up_floor_pct`)
for partially-fixed costs.

### CapEx Reserve [investor, lender, app]

```python
capex_reserve = (
    _q((_to_decimal(inputs.capex_reserve_per_unit_annual) * units / Decimal("12")) * expense_growth)
    if phase.period_type in {lease_up, stabilized, exit}
    else ZERO
)
```

**Plain English.** Per-unit annual CapEx reserve × unit count / 12, escalated by the expense growth rate, applied in operational phases only. This is a below-the-NOI-line deduction that reduces distributable cash but does not hit the P&L NOI figure.

**Why below-NOI and not an OpEx line?** CapEx reserves are a cash deduction, not an accounting expense. The distinction matters for DSCR (calculated on NOI, which excludes CapEx) vs. cash-on-cash returns (calculated on distributable cash, which includes CapEx).

**What the code does (checked Dec 2026).** The reserve is its own line, not
an OpEx line, but the engine's NOI is after it:
`noi = EGI - OpEx - CapEx Reserve` (section 6). Loan sizing and coverage
therefore already see the reserve.

**A reserve line in an OM or imported pro forma (Dec 2026, FOLLOWUPS 290).**
A line read into the "CapEx Reserve" category is never written as an
operating expense, because that took the reserve twice (once as OpEx, once
here). Its yearly total divided by the unit count becomes
`capex_reserve_per_unit_annual` when that is larger than the figure the deal
already has (the organization's standard on a new deal); a smaller OM figure
changes nothing. The import step, the OM one-click build and the OM merge
all go through `app/services/replacement_reserve.py`. With no unit count the
line stays an expense, as before.

**What the OM reader captures, and the NOI on the same footing (Dec 2026,
FOLLOWUPS 290 step 4).** Three fields: the replacement reserve per year,
the reserve per unit, and a reserve balance sold with the property. A
reserve stated outside the expense lines (below NOI, or only as a per-unit
figure) joins them at Build as a reserve line, so it sets the per-unit
reserve by the same larger-of rule. `replacement_reserve.om_basis` works
out, from the printed figures alone, where the OM puts its reserve (among
the expenses; below them, when income - expenses - reserve = NOI; stated
but not taken, when income - expenses = NOI; or nowhere) and so whether
the OM's NOI is before or after it. The review page then shows the OM's
NOI counted the deal's way, `NOI before any reserve - units x max(OM per
unit, standard)`, and flags the note when the two are more than 2% of NOI
apart. The usual OM shows no reserve, so the deal's NOI is lower than the
OM's by the whole standard reserve.

**The unit count follows the rent roll (Dec 2026).** The reserve is
`capex_reserve_per_unit_annual` x `OperationalInputs.unit_count_new`. An
import or OM build that wrote a unit mix never filled that count in, so it
stayed 0 and the reserve (and every other per-unit figure) was $0 on those
deals. Now writing a unit mix sets `unit_count_new` to its total, and an OM
merge that changes the rent roll, takes the reserve, or finds the count at
0 does the same. Deals built before are corrected only by a new import, a
merge, or the one-shot `app/scripts/backfill_unit_counts.py`. The reserve money is not tracked as
a balance unless the property has a plan with capital items: the building
is bought with none, and nothing is returned at the sale (section 2.29).
Cloning a deal resets the per-unit figure to the organization's standard
(`force_type1_on_existing`).

---

## 6. Period Cash Flow (`_compute_period`)

Each month of the project runs through this calculation:

```
1. Gross Revenue        = Σ escalated_stream_amounts
2. Vacancy Loss         = Σ (escalated − net_income) per stream
3. EGI                  = Gross Revenue − Vacancy Loss
4. OpEx                 = property_tax + insurance + opex_per_unit + Σ itemized_lines + mgmt_fee + carrying_cost
5. CapEx Reserve        = capex_per_unit × units × growth / 12  (operational phases only)
6. NOI                  = EGI − OpEx − CapEx Reserve
7. Debt Service         = construction_debt_monthly or operation_debt_monthly (by phase)
8. Capital Outflows     = Σ use_line_amounts active this month
9. Capital Inflows      = exit-phase inflows (sale proceeds)
10. Net Cash Flow       = NOI − DS − Capital Outflows + Capital Inflows
```

### 6.1 UseLine timing: `first_day` vs `spread`

```python
if ul_timing == "spread":
    monthly_amount = total_amount / phase.months
    # last month picks up the rounding remainder
    if month_index == phase.months - 1:
        monthly_amount = total_amount - (monthly_amount × (phase.months − 1))
else:  # first_day
    if month_index != 0: continue
    amount = total_amount
```

**Plain English.** `first_day` drops the full amount on month 1 of its phase (used for closing costs, deposits, lump-sum payments). `spread` divides the amount evenly across all months of the phase (used for hard construction costs, ongoing soft costs).

### 6.2 Construction vs operation debt service

```python
debt_service = (
    construction_debt_monthly
    if phase.period_type in _CONSTRUCTION_PERIOD_TYPES
    else operation_debt_monthly
)
```

Where `_CONSTRUCTION_PERIOD_TYPES = {acquisition, hold, pre_construction, construction, minor_renovation, major_renovation, conversion}`.

This lets a single loan charge IO during construction and P&I during operations (the `io_then_pi` carry pattern). The two monthly figures are computed once at sizing time from the carry config.

### 6.3 Cash balance seeding invariant

```python
cumulative_cash_flow = total_sources  # period 0

for each period:
    ncf = compute_period(...)
    if is_stabilized and not seeded:
        cumulative_cash_flow = operating_reserve_amount   # reset
        seeded = True
    elif seeded:
        if ncf < 0:
            cumulative_cash_flow += ncf   # drain only on negative NCF
    else:
        cumulative_cash_flow += ncf       # pre-seed: accumulate everything
```

**What this enforces.** Pre-stabilization, the cash balance carries the running net of sources and uses — it can go negative, triggering equity calls in the waterfall. At first stabilized month, it resets to exactly the operating reserve (the gap-fill math guarantees this). Post-stabilization, positive NCF is distributable (not banked) and negative NCF drains the reserve.

**Why not carry forward post-stabilization NCF?** Because positive post-stabilized NCF goes out to investors through the waterfall. If we also added it to the cash balance, we'd be double-counting.

### 6.4 Prepay penalty at exit

At exit (sale), any debt module with `source.prepay_penalty_pct > 0` incurs a prepay penalty computed on the remaining balloon balance:

```
balloon = _balloon_balance(principal, rate, amort_years, total_hold_months, io_months)
prepay_cost = balloon × prepay_penalty_pct / 100
```

This is injected as a capital event line item ("Prepay Penalty — {label}") in the exit period, reducing net cash flow. Bridge modules (`is_bridge = True`) are excluded — their prepay is handled at refi (§2.10).

### 6.5 Refi capital events

When a bridge→perm takeout is detected (§2.10), the following line items are injected at the first month of the perm's active phase:

| Line Item | Direction | Amount |
|---|---|---|
| Refi — Bridge Payoff | outflow | bridge balloon balance |
| Refi — Prepay Penalty | outflow | bridge balloon × prepay_pct (if > 0) |
| Refi — Financing Costs | outflow | perm closing costs |
| Refi — Net Proceeds to Equity | inflow | surplus (if positive) |
| Refi — Equity Call (Shortfall) | outflow | deficit (if negative) |

---

## 7. Waterfall & Profit Metrics

**Waterfall style: American.** Distributions are computed period-by-period (cash distributed as earned, not held until exit). This is the industry standard for US multifamily syndications and JV structures.

### Cap Rate (Going-In) [investor, lender, app]

**Definition.** Year-1 NOI divided by total project cost — the
return-on-cost rate the lender and LP both check against market caps.

**Calculation.**
```
going_in_cap_rate = NOI_year_1 / TPC
```

**Engine source.** Computed for display by `rollup_summary`; `OperationalInputs`
carries `going_in_cap_rate_pct` as an analyst input on direct-NOI deals.

**Notes / edge cases.** Year-1 NOI may be negative or low if the project is
still in lease-up during the first 12 months. Stabilized cap (year-1 of
stabilization NOI ÷ TPC) is the more comparable number for value-add deals.

### Exit Cap Rate [investor, lender, app]

**Definition.** The cap rate applied to exit-year NOI to derive the sale
value of the asset.

**Calculation.**
```
months_to_exit   = exit_period - first_stabilized_period
NOI_at_exit      = stabilized_noi_monthly
                   × (1 + noi_escalation_rate_pct/100) ^ (months_to_exit/12)
                   × 12
exit_value       = NOI_at_exit / exit_cap_rate
```

`stabilized_noi_monthly` is the NOI at the *first* stabilized period (year-1
anchor). The engine grows it forward to the exit period using
`noi_escalation_rate_pct` regardless of income mode (`revenue_opex` or
`noi`). This means the sensitivity matrix correctly produces distinct IRR
values across the rent-growth axis — the exit price changes as NOI growth
changes.

**Engine source.** `OperationalInputs.exit_cap_rate_pct` and
`OperationalInputs.noi_escalation_rate_pct` (default 3%), used by
`_phase_capital_events` in `cashflow.py`.

**Notes / edge cases.** Default LTV property value uses the *going-in* cap; refi
LTV uses `source.refi_cap_rate_pct` when set, otherwise falls back to the
exit cap. Conservative convention: assume no cap-rate compression unless the
analyst explicitly models it. The Underwriting Summary "Valuation
Reconciliation" block uses year-1 `NOI_stabilized` (not the escalated exit
NOI) — that is intentional; it shows the going-in direct-cap value as a
cross-check, not the modeled exit price.

### DSCR (Debt Service Coverage Ratio) [investor, lender, app]

**Definition.** Stabilized annual NOI divided by stabilized annual debt
service — the lender's primary coverage metric.

**Calculation.**
```
DSCR = NOI_stabilized_annual / (operation_debt_monthly × 12)
```

**Engine source.** `OperationalOutputs.dscr` (per project). The cashflow
engine writes the initial value using the junction-overlaid principal.
`_apply_levered_metrics` in `waterfall.py` recomputes DSCR for the default
project only, using the cashflow engine's authoritative `debt_service` values
from `CashFlow` rows — it does not use `WaterfallResult.cash_distributed`
from the `debt_service` tier. Non-default projects retain the cashflow-engine
value unchanged.

**Notes / edge cases.** Lenders typically require ≥ 1.20–1.25. DSCR is per
loan, so multi-debt scenarios surface a worst-case across modules.
`PLACEHOLDER_DSCR = 1.25` is the engine fallback when `CapitalModule.source.dscr_min` is unset on the perm-debt module being sized.

### LTV (Loan-to-Value) [investor, lender, app]

**Definition.** Total non-bridge debt divided by stabilized property value.
Bridge modules are excluded to avoid double-counting with the perm that takes
them out.

**Calculation.**
```
property_value = NOI_stabilized / exit_cap_rate
LTV = total_non_bridge_debt / property_value
```

**Engine source.** LTV appears in two places: (1) inside the `dual_constraint` sizing loop in `cashflow.py` — the engine computes `P_ltv = (NOI / cap_rate) × LTV%` during auto-sizing and uses it as a principal ceiling; (2) at status-pill render time in `ui.py` (`_compute_calc_status`) for the informational display above the model builder. The metric value shown to the user is the render-time computation; the sizing-loop value is an intermediate that affects the resulting principal but is not stored as a separate output column.

**Notes / edge cases.** Per-loan LTV caps live on
`CapitalModule.source.ltv_pct`, NOT on a top-level `OperationalInputs`
column. (Wizard staging mirror at `inputs.debt_terms.{funder_type}.ltv_pct`
exists for re-edit population only.) Default LTV when absent is funder-
type-specific (typically 70% for acquisition, 75% for perm). In
`dual_constraint` sizing, LTV is one of three binding constraints (LTV /
DSCR / gap-fill).

### Debt Yield [lender, app]

**Definition.** Stabilized NOI divided by total non-bridge debt balance — a
coverage metric independent of interest rate and amortization.

**Calculation.**
```
debt_yield_pct = (NOI_stabilized / total_outstanding_debt_balance) × 100
```

**Engine source.** `OperationalOutputs.debt_yield_pct` (computed alongside
DSCR in the cashflow engine).

**Notes / edge cases.** Lenders increasingly use this as the primary coverage
gate. A 10% debt yield means NOI covers 10% of the loan balance annually;
most institutional lenders require 8–10% minimum.

### Asset Management Fee [investor, app]

**Definition.** A fee deducted from positive net cash flow before it enters
the waterfall tier distribution. Compensates the asset manager for ongoing
oversight.

**Calculation.**
```
if available_cash > 0 and am_fee_pct > 0:
    am_fee = available_cash × am_fee_pct / 100
    available_cash = available_cash − am_fee
```

**Engine source.** `OperationalInputs.asset_mgmt_fee_pct` is the input;
`compute_waterfall` (`app/engines/waterfall.py`) applies the deduction, and
the levered series behind Levered IRR takes it the same way (§7.6,
FOLLOWUPS 250 leftover 4).

**Notes / edge cases.** Pre-distribution placement makes the AM fee senior to
all investor distributions, consistent with how AM fees work in real fund
structures.

### Debt Service [investor, lender, app]

**Definition.** Annual cash payment to all debt modules — interest plus
amortization (or interest only during construction / pre-stabilization).

**Calculation.**
```
debt_service_annual = Σ debt_service_monthly_per_loan × 12
```

**Engine source.** `CashFlow.debt_service` (per project, per month). The
investor export aggregates to annual buckets for the Cash Flow sheet
(`r_uw_cf_debt_service`, `r_p<n>_cf_debt_service`).

**Notes / edge cases.** Construction-phase debt service uses the loan's
construction carry rate; operations-phase uses P&I or interest-only per
the carry config. Bridge → perm refi events show up as separate
**Capital Events** lines, not in Debt Service.

### Capital Events [investor, app]

**Definition.** Per-period capital cash flows that aren't operating: the
acquisition outflow at close, exit proceeds at sale, refi takeout
proceeds, prepay penalties, and equity calls / refi shortfalls.

**Calculation.**
```
capital_events_period = Σ CashFlowLineItem.net_amount
                          where label.startswith("Acquisition" | "Sale" |
                                                 "Refi —" | "Prepay" | "Exit")
```

**Engine source.** `CashFlowLineItem` rows tagged with the category
prefixes above; the investor export separates them from operating flows
on the Cash Flow sheet so the LP sees one-time events distinctly.

**Notes / edge cases.** Y0 typically holds the acquisition outflow; the
exit-year period holds sale proceeds net of selling costs. Multi-project
deals can have acquisition outflows in different periods (anchor-driven
date resolution).

### Cumulative Cash Flow [investor, app]

**Definition.** Running total of operating + capital cash flows from
period 0 through the current period — the LP's "what's the project
worth in cumulative dollars to me right now?" view.

**Calculation.**
```
cumulative[t] = cumulative[t-1] + levered_cf[t] + capital_events[t]
cumulative[0] = levered_cf[0] + capital_events[0]
```

**Engine source.** Computed inline by the investor export from the
per-project `CashFlow.net_cash_flow` series + `CashFlowLineItem` capital
events. `CashFlow.cumulative_cash_flow` carries the engine's own running
total but resets at first stabilized month per the cash-balance seeding
invariant (§6.3), so the export computes a separate non-resetting
cumulative for the investor view.

**Notes / edge cases.** The engine's `cumulative_cash_flow` is a *cash
balance* (with reserves seeded) used for solvency tracking; the export's
**Cumulative Cash Flow** is a *return-tracking* sum used for IRR/EM
intuition. Both are valid views on the same data.

### GP Promote [investor, app]

**Definition.** Total GP profit-share dollars from the catch-up and
residual waterfall tiers — the GP's compensation for outperformance
above the LP's preferred return / hurdle.

**Calculation.**
```
gp_promote_dollars = Σ WaterfallResult.cash_distributed
                       where tier.tier_type in ("catch_up", "residual")
```

**Engine source.** `WaterfallResult` rows tagged with `catch_up` or
`residual` tier types via `WaterfallTier.tier_type`.

**Notes / edge cases.** Pure catch-up dollars (the GP catching up to
its target share *after* the LP's pref) and pure residual promote (the
GP's share of the upside above the final hurdle) both count as "promote"
from the LP's perspective — the LP cares about total fees out, not their
tier-by-tier breakdown.

### Hold Period [investor, lender, app]

**Definition.** Number of months from acquisition close to exit/divestment.
Drives the cash flow horizon, the levered IRR base, and the year axes on the
investor export.

**Calculation.**
```
hold_months = sum(phase.months for phase in phases) − 1   # the closing month is not held
```

**The sale at the end of the hold's last month (FOLLOWUPS 324 ruling 2, Steph
12-22).** A ten-year hold is exactly ten years: the closing month (period 0)
and 120 operating months (periods 1–120), the last of them the exit period,
which operates, pays its loans and sells. `_sale_closes_the_hold`
(`cashflow_compile.py`) carves the exit month out of the stabilized phase
(stabilized = hold − 1 months, the divestment date ends the last month), so
the hold stays the user's setting (`hold_term_years`, or stabilization to
the divestment date). The sale repays each loan's balance after that month's
payment (`_loan_payoff_fractions`, the prepayment penalty), and a fee on all
the bonds runs through it. Projection years (`yearly_cash.year_index`) put
the closing month and months 1–12 in year 1, so the yearly tables, sponsor
earnings, the replacement reserve account and a leftover-cash fee's years
show ten years. Before, the timeline was closing + 120 operating months + a
sale month that also operated and paid: 121 months of rent, the sale priced
a month later, and an 11th, two-month year.

**Engine source (refactor 2026-04-29).** Stabilized phase length comes from
`_resolve_horizon_months(capital_modules, orm_milestones)` in
`app/engines/cashflow.py`, then `_apply_milestone_phase_overrides` resizes
in calendar months when both `stabilized_start` and `exit_date` resolve
from the milestone trigger chain.

Resolver order:

1. Exit (`divestment`) milestone with resolvable date → override path resizes
   stabilized to `_calendar_month_count(stabilized_start, exit_date)`.
2. Else permanent-debt modules present → `MAX(perm_debt.source.hold_term_years) × 12`.
3. Else `operation_stabilized` milestone present → `duration_days // 30`.
4. Else fallback `60` months.

The deprecated `OperationalInputs.hold_period_years` column was dropped in
alembic 0060. Per-perm-debt `CapitalModule.source.hold_term_years` is the
single source of truth for loan-side hold; the divestment milestone date
overrides it for deal-side horizon when set.

**Notes / edge cases.** In multi-project deals, the scenario hold period is
the longest project's hold (so all projects' cash flows are captured).
Multi-perm-debt deals with mismatched `hold_term_years` take MAX for
horizon; per-loan early balloon at `min(hold_term × 12, horizon)` for
shorter loans is a future enhancement (currently each loan amortizes
through the full horizon unless its `exit_terms.vehicle` points at a
specific takeout source).

### 7.1 Module stack and tiers

**Capital modules** (`CapitalModule`) define the stack: debt and equity lines with a `stack_position` (0 = senior, higher = junior) and a `funder_type` (`permanent_debt`, `construction_loan`, `common_equity`, etc.).

**Waterfall tiers** (`WaterfallTier`) define the distribution order. Each tier has:
- `priority`: execution order (1 = first)
- `tier_type`: one of `debt_service`, `pref_return`, `return_of_equity`, `catch_up`, `irr_hurdle_split`, `deferred_developer_fee`, `residual`
- `lp_split_pct`, `gp_split_pct`: split ratios (for splittable tiers)
- `irr_hurdle_pct`: hurdle rate (for `irr_hurdle_split`)
- `capital_module_id`: optional link to a specific module

**A module's commitment** (`_resolve_commitment`) is its `source.amount`; failing that, `source.pct_of_total_cost` × the deal's total project cost; failing that, the sum of its `source.draws`. The deal's total project cost (`_resolve_total_project_cost`) is every property's `OperationalOutputs.total_project_cost` added up, as `underwriting_rollup.rollup_summary` totals it; until every property's row has one, it is the sum of every negative `net_cash_flow` row, all properties' rows together. A one-property deal takes its own row's cost, as before. Before FOLLOWUPS 404 (2026-12-26) the waterfall read the scenario's one-row `operational_outputs` link, so on a deal with several properties a %-of-cost source was sized off whichever property's row loaded first (`tests/engines/test_waterfall_pct_of_cost.py`).

### 7.2 Asset management fee (pre-distribution deduction)

When `OperationalInputs.asset_mgmt_fee_pct` is set (> 0), the AM fee is deducted from positive net cash flow **before** it enters the waterfall tier distribution. On a deal with several properties each cash flow row takes its own property's `asset_mgmt_fee_pct` (a row with no property takes the first property's), as the levered series does (FOLLOWUPS 341):

```
if available_cash > 0 and am_fee_pct > 0:
    am_fee = available_cash × am_fee_pct / 100
    available_cash = available_cash − am_fee
```

**Why pre-distribution?** The AM fee compensates the asset manager (typically the GP/sponsor's management entity) for ongoing oversight. It's an operational cost of the partnership, not a profit split. Deducting it before the waterfall ensures it's senior to all investor distributions — consistent with how AM fees work in real fund structures.

### 7.3 Capital calls (pre-distribution)

When `net_cash_flow < 0` in any period, the waterfall allocates capital calls in stack-position order:

```python
if net_cash < ZERO:
    capital_calls = _allocate_capital_calls(-net_cash, phase_name, module_states)
    for module_id, amount in capital_calls.items():
        if _is_gp_equity_module(state.module):
            _append_period_cashflow(gp_cashflows, cash_flow.period, -amount)
        elif _is_equity_module(state.module):
            _append_period_cashflows(lp_cashflows, cash_flow.period, -amount)
```

**Plain English.** Negative periods (usually construction/lease-up) are funded first by drawing debt up to commitments, then by calling equity from the lowest-priority capital (GP first if `_is_gp_equity_module`, then LP).

### 7.3 Distribution tiers (positive cash flow)

In each period with positive cash, the engine iterates through waterfall tiers in priority order, allocating until cash is exhausted.

#### Tier: `debt_service`
Pays accrued interest first, then principal at exit:
```
due = accrued_interest_due + (outstanding_principal if exit and full_payoff else 0)
amount = min(remaining_cash, due)
```

#### Tier: `pref_return`
Pays accrued preferred return on equity modules up to the cap:
```
amount = min(remaining_cash, accrued_pref_due)
```
Pref typically accrues at a fixed annual rate on outstanding contributed capital.

#### Tier: `return_of_equity`
Returns original contributions before any profit split:
```
amount = min(remaining_cash, outstanding_principal)
```

#### Tier: `catch_up`
Allows GP to "catch up" to its target share after LP pref has been paid:
```
gp_target = (gp_split / (1 − gp_split)) × total_LP_distributions_to_date
gp_shortfall = max(gp_target − total_GP_distributions_to_date, 0)
gp_amount = min(available_cash, gp_shortfall)
lp_amount = available_cash − gp_amount
```

**Plain English.** If the split is 80/20 LP/GP and LP has received $80k pref while GP has received nothing, GP's target is `(20/80) × 80k = $20k`. Catch-up tier sends up to $20k to GP before the normal split resumes.

#### Tier: `irr_hurdle_split`
LP gets everything until its IRR reaches the hurdle; above the hurdle, cash splits by tier ratios:
```
lp_irr = compute_xirr(lp_cashflows)
if lp_irr < hurdle_pct:
    all_to_lp
else:
    lp_amount = cash × lp_split
    gp_amount = cash × gp_split
```

**Why use XIRR (not IRR)?** Because our periods are monthly but distributions can happen at any period. XIRR handles irregular-date cash flows; IRR assumes equal periods.

#### Tier: `residual`
Whatever remains after all earlier tiers — split by tier ratios. This is "the promote above the final hurdle".

### 7.4 Profit metrics

### Stabilized profit: run-rate vs Year-1 sum [app]

The builder surfaces **two distinct annual profit figures** at stabilization.
They differ on purpose and must not be conflated:

| Figure | Definition | Engine source | Where shown |
|---|---|---|---|
| **Run-rate (annual)** | First stabilized month × 12 — the same basis as `noi_stabilized`. NOI − annual debt service. Steady recurring profit, escalation not yet compounded across the year. | `profit_runrate_after_debt` in `_load_builder_data` = `stabilized_revenue_annual − stabilized_opex_annual − carrying_annual`, where the revenue/opex run-rates are the first stabilized `effective_gross_income` / `operating_expenses` row × 12. | Owners & Profit panel "Stabilized Run-Rate" box; nav cards' **Stabilized** column; "Profit — Mo. 1" × 12. |
| **Year-1 sum** | Sum of the actual first 12 stabilized months' `net_cash_flow`. | `stabilized_year1_ncf` = `sum(stab_rows[:12])`. | Owners & Profit panel "Profit — Yr. 1 (Stabilized)" card. |

**Why they differ.** Rent escalates each month (`noi_escalation_rate_pct`,
applied monthly) while operating debt service is flat. So the 12 monthly cash
flows climb across Year 1, and their **sum exceeds the run-rate** (month-1 × 12)
by the within-year escalation. The run-rate is the clean recurring number; the
Year-1 sum is the realized first-year distributable. Neither is "wrong" — they
answer different questions.

**Nav-card columns.** Revenue and OpEx nav cards show **Day 0** (input-basis,
un-escalated: `revenue_annual` / `opex_annual`) and **Stabilized** (run-rate:
`stabilized_revenue_annual` / `stabilized_opex_annual`). The capex reserve is
**below the NOI line** — excluded from the OpEx card total (shown as a meta
note) to match the engine, which does not subtract capex reserve inside NOI.
This is why `Stabilized Revenue − Stabilized OpEx − Carrying = NOI − DS =`
run-rate profit reconciles cleanly, while a naïve `Day-0 Revenue − Day-0 OpEx
(incl. capex) − Stabilized Carrying` understates it.

### LP IRR [investor, app]

**Definition.** Internal rate of return on the LP cash flow stream.

**Calculation.** Solve for `r` such that `Σ CF_LP_i / (1 + r)^((t_i − t_0) / 365) = 0`,
where each `CF_LP_i` is the LP's net of contributions and distributions in
period i and `t_i` is the date of that period.

**Engine source.** `_compute_xirr_fraction` in `app/engines/waterfall.py`,
materialized to `OperationalOutputs.lp_irr`; used as fallback in the Excel formula.

**Excel export.** Named cell `s_lp_irr` on the Investor Returns sheet.
Formula-driven (Phase 5g): `=IFERROR(XIRR(r_returns_lp_cf,r_returns_cf_dates), {engine_fallback})`.
`r_returns_lp_cf` is the annual LP cash flow series: Y0 = −committed LP equity,
Y1..YN = waterfall distributions bucketed by year (`period // 12 + 1`).
`r_returns_cf_dates` is a shared annual date series anchored at `DEFAULT_IRR_BASE_YEAR` (2020):
Y0 = 2020-01-01, Y1 = 2021-01-01, …; shared by LP and GP XIRR calls.

**Notes / edge cases.** Annual CF buckets with equal-annual date spacing make XIRR
numerically identical to IRR() but semantically correct — allows future substitution
of real deal dates without formula changes. When the CF series has no sign change
(e.g. no equity configured), XIRR returns `#NUM!` and IFERROR substitutes the
engine scalar.

### GP IRR [investor, app]

**Definition.** IRR on the GP cash flow stream — same mechanic as LP IRR, GP side.

**Calculation.** XIRR over GP capital calls and distributions (including
promote tier proceeds).

**Engine source.** `_compute_xirr_fraction` in `app/engines/waterfall.py`,
materialized to `OperationalOutputs.gp_irr`; used as fallback in the Excel formula.

**Excel export.** Named cell `s_gp_irr` on the Investor Returns sheet.
Formula-driven (Phase 5g): `=IFERROR(XIRR(r_returns_gp_cf,r_returns_cf_dates), {engine_fallback})`.

**Notes / edge cases.** GP IRR usually exceeds LP IRR thanks to the promote;
the spread quantifies the deal's promote economics.

#### Period→date mapping

```python
def _compute_xirr_fraction(period_cashflows: dict[int, Decimal]) -> Decimal | None:
    ordered = sorted(period_cashflows.items())
    values = [float(amount) for _, amount in ordered if amount != 0]
    dates = [_period_to_date(period) for period, amount in ordered if amount != 0]
    return pyxirr.xirr(dates, values)
```

**Period → date mapping:**
```python
def _period_to_date(period: int) -> date:
    year = 2020 + (period // 12)    # DEFAULT_IRR_BASE_YEAR
    month = (period % 12) + 1
    return date(year, month, 1)
```

**Formula.** IRR solves for the rate `r` such that:
> `Σ (CF_i / (1+r)^((t_i − t_0) / 365)) = 0`

Where `CF_i` are individual cash flows (negative = contribution, positive = distribution) and `t_i` are the month-1 dates of each period.

**Why 2020 as base year?** It's arbitrary — XIRR only cares about the date differences between flows, not their absolute values. 2020 is a round number inside the pyxirr-supported range.

### LP Distributions Total [investor, app]

**Definition.** Total cash distributed to LP investors across all waterfall tiers.

**Calculation.** Sum of LP-share amounts across all configured waterfall tiers:
```
lp_distributions_total = Σ (tier_distributed × lp_split_pct / 100)  for each tier
```

**Excel export.** Named cell `s_lp_distributions_total` on the Investor Returns sheet.
Formula-driven: `=IFERROR(IFERROR(s_waterfall_tier_1_lp_amt,0)+…+IFERROR(s_waterfall_tier_7_lp_amt,0), {engine_fallback})`.
Editing Assumptions Block D LP split inputs and pressing F9 reflows this total without re-running the engine.

**Engine source.** Computed from `WaterfallResult.cash_distributed` × `WaterfallTier.lp_split_pct` for each tier.

### GP Distributions Total [investor, app]

**Definition.** Total cash distributed to GP / sponsor across all waterfall tiers (includes pref return GP share, catch-up, residual/promote).

**Calculation.** Mirror of LP Distributions Total for the GP side:
```
gp_distributions_total = Σ (tier_distributed × gp_split_pct / 100)  for each tier
```

**Excel export.** Named cell `s_gp_distributions_total` on the Investor Returns sheet.
Formula-driven: `=IFERROR(IFERROR(s_waterfall_tier_1_gp_amt,0)+…+IFERROR(s_waterfall_tier_7_gp_amt,0), {engine_fallback})`.

**Engine source.** Same as LP Distributions Total, GP side.

### Equity Multiple (MOIC) [investor, app]

```python
equity_multiple = (total_LP_positive + total_GP_positive) / (total_LP_contributed + total_GP_contributed)
```

**Plain English.** Total dollars out divided by total dollars in, across LP and GP combined. A value of 2.0× means investors doubled their money.

**Why combined LP + GP?** This is the **project-level** equity multiple. Separate LP and GP multiples are also computed but are not the headline metric.

### Weighted Equity Multiple [investor, app]

**Definition.** Time-value-adjusted equity multiple at the investor's hurdle rate: (equity invested + NPV of distributions) ÷ equity invested. A 2.0× WEM means distributions are worth 2× equity in present-value terms at the hurdle rate.

**Calculation.**
```
npv = Σ (cash_distributed_t / (1 + r)^(t/12)) − equity_required   # t in months
weighted_em = (equity_required + npv) / equity_required
```

**Engine source.** `_weighted_em_calc` + `_npv_levered` in `app/exporters/investor_export.py`. Suppressed when `equity_required < $1` (all-debt deals).

### DCF NPV [investor, app]

**Definition.** Net Present Value of levered equity cash flows discounted at the investor's hurdle rate, less equity invested. Positive = IRR exceeds hurdle; zero = exactly at hurdle; negative = below hurdle.

**Calculation.**
```
pv_distributions = Σ (cash_distributed_t / (1 + r)^(t/12))   # t in months, LP+GP equity tiers only
dcf_npv = pv_distributions − equity_required
```

**Engine source.** `_npv_levered` in `app/exporters/investor_export.py`.

### Cash-on-Cash Year 1 [investor, app]

```python
year_one_distributions = Σ positive cash flows (LP + GP) in periods 0–11
total_contributed = Σ all capital calls (LP + GP)
cash_on_cash_year_1_pct = (year_one_distributions / total_contributed) × 100
```

**Plain English.** "If I put in $1M, how much cash did I receive in year 1 as a percentage of what I put in?" — a standard first-year yield metric that's easy to explain to investors.

**Why "periods 0–11" and not "the year after stabilization"?** By convention, "year 1" means the first 12 months from deal close. If the deal is still in construction during year 1, cash-on-cash will be 0% or negative. That is the correct, honest number — the user should interpret it in context.

**LP / GP party-scoped variants (Phase 5f).** Named cells `s_lp_coc_y1` and `s_gp_coc_y1` on the Investor Returns sheet compute CoC for each party separately:
- `s_lp_coc_y1 = =IFERROR(s_returns_lp_y1 / s_committed_lp_equity, {fallback})`
- `s_gp_coc_y1 = =IFERROR(s_returns_gp_y1 / s_committed_gp_equity, {fallback})`

`s_returns_lp_y1` is the LP-side Y1 cash flow from the LP CF series row (sum of waterfall distributions to LP modules in periods 0–11). These cells alias to the "Cash-on-Cash Year 1" doc entry.

#### Debt yield (already tagged above)

The debt-yield definition lives in the §7 prelude as a tagged metric header
(`Debt Yield [lender, app]`). Repeating context here for the in-flow read:
debt yield equals stabilized NOI divided by total non-bridge debt balance.
See the tagged entry above for the full definition.

### Loss-to-Lease [investor, app]

Tracked on `UnitMix` rows via `market_rent_per_unit` and `in_place_rent_per_unit`:

```
loss_to_lease_pct = (market_rent - in_place_rent) / market_rent × 100
```

A positive LTL indicates below-market rents — the primary value-add opportunity in multifamily acquisitions. Three of five benchmark CRE models (A.CRE Acquisition, PropRise, A Simple Model) track LTL as a first-class metric. Exported in the JSON payload via `unit_mix` and available for investor-facing reports.

### 7.5 Debt service in the waterfall — cashflow engine is authoritative

The cashflow engine computes debt service using closed-form IO/P&I formulas and writes the authoritative `debt_service`, `net_cash_flow`, and `cumulative_cash_flow` columns on every `CashFlow` row. **The waterfall engine does not overwrite these values.**

`_apply_levered_metrics` builds `levered_cashflows` directly from the cashflow engine's `net_cash_flow` for use in levered IRR:

```python
for cash_flow in _default_cashflows:
    levered_cashflows[cash_flow.period] = _to_decimal(cash_flow.net_cash_flow)
```

DSCR is then computed from the `_default_cashflows` rows using the cashflow engine's `debt_service` values (via `_compute_dscr`), and written to `OperationalOutputs.dscr`.

**Why not use WaterfallResult.cash_distributed for the debt_service tier?** The waterfall distributes from **post-DS** `net_cash_flow` as `available_cash`. This means the `debt_service` tier receives only the residual equity slice (e.g. NOI $45,352 − DS $36,770 = $8,582/period) — not the PMT obligation. Reading `cash_distributed` from this tier and writing it back to `cash_flow.debt_service` would swap the two values (debt_service ≈ $8,582, net_cash_flow ≈ $36,770), corrupting DSCR for both single- and multi-project deals. The cashflow engine's sized PMT is the correct obligation; the waterfall respects it.

### 7.6 Levered vs unlevered project IRR

- **Unlevered project IRR**: `XIRR(TPC outflows, NOI inflows, exit proceeds)` — returns as if the deal were 100% equity. Measures asset quality.
- **Levered project IRR**: `XIRR(equity contributions, post-DS distributions, post-payoff residual)` — returns to the equity stack. Measures the deal's return after leverage.

The spread between the two is the "leverage amplification" — positive if leverage is accretive, negative if the deal is over-levered.

**How the engine builds both (fixed 2026-12-10, `app/engines/equity_flows.py`).** `net_cash_flow` is a hybrid: every Use is charged as a cost when it fires and debt service is subtracted, but loan proceeds never arrive in it and loans are not repaid at sale (the sale lands gross). Until 2026-12-10 both IRRs were taken on that series, so they came out equal on most deals (51 of 83 in prod). Now:

- **Unlevered series** = `NCF + debt_service − financing`, where `financing` is the loan cash already inside NCF (refinance net proceeds +, exit prepay penalties −).
- **Levered (equity) series** = `NCF + funded − payoff`: equity goes in first, up to the project's Equity Required (Uses − loans — the lender's usual order); after that each month's shortfall (negative NCF) is funded by each loan, grant or forgivable loan up to its amount, in stack order (a project's junction share on a multi-project deal), and equity takes the rest — equity is always the last funder, whatever its stack position (a takeout loan is skipped because its proceeds arrive in the refinance event). The waterfall's capital calls use the same order (`_allocate_equity_first`). At sale each loan repays `funded × payoff_fraction`; loan room never drawn against cash (reserves the loan funded) is neither funded nor repaid. A deal whose loans and grants cover the whole cost has no equity cash: the IRR card says "No equity in".
- **`payoff_fraction`** = the loan's balance at sale ÷ principal, from its own payment schedule (`_loan_payoff_fractions`; custom payment terms honoured). The cash flow writes it as an informational exit item per loan, `"Loan Payoff Balance — {label}"` (`detail: loan_payoff_balance`, `capital_module_id`, `payoff_fraction`, and `payoff_fraction_by_period`: the same fraction for a sale at the end of each year before the real one, periods 12, 24, …) — not in TPC, not in NCF. Bridges retired at refinance and forgiven / converted loans have none.
- **The investor export (FOLLOWUPS 256, 2026-12-12)** reads the same series through `underwriting_rollup.load_equity_inputs` / `equity_by_period` / `unlevered_by_period`. Underwriting Cash Flow: "Loan & Grant Draws" (what loans and grants fund, by year) and "Loan Repayments (leftover cash + payoff at sale)" rows join the Levered formula (`NOI + Capital Events + Draws + Repayments − Debt Service`), so `r_uw_cf_levered` — and the IRR / EM / CoC / WEM formulas on it — is the equity series by year; Unlevered = `NOI + Capital Events − refinance / prepay cash`. The per-year matrix's Levered / Unlevered CF rows are the two series by year, and "IRR (if exit at Y)" stops each series at period Y×12, adds a sale at year-Y NOI ÷ the project's exit cap, and repays each loan its `payoff_fraction_by_period` balance (the whole principal for rows computed before 12-12); a project already sold by then runs whole. Combined Unlevered IRR is XIRR on the summed unlevered series (refinance cash out). Both Combined IRRs (Levered, Unlevered) are Excel XIRR over the "Monthly Cash Flow — what both IRRs are priced on" block under the yearly rows (`r_uw_cf_monthly_dates` / `_levered` / `_unlevered`: each month's two series, dated a month apart from the engine's own 2026-01-01 anchor), so they are the site's figures to the basis point (Steph 2026-12-21: "monthly, like the site"); until then the Levered cell was IRR() on the yearly row, which books a sale two months into a year a whole year late (10.7% vs 12.5% on the parity deal) and drops a sale past the table's tenth year. On a one-property deal the export prices the equity series on Equity Required as the cash flow compute set it (`_site_equity_first`): the waterfall later rewrites the stored figure with its LP + GP calls, but the site keeps the compute's own IRR (`rollup_irr`), and the rewritten figure put the Excel IRR 0.4-25 bp off. EM / WEM / CoC still read the yearly row. Project sheets' Levered / Unlevered / Cumulative rows likewise. "Loan Payoff Balance" items are never counted as capital events.
- **Found Money (2026-12-13).** Interest earned on bond proceeds held during construction (`float_earnings`) sits below NOI and outside NCF, as an informational `"Found Money → Waterfall"` item at its waterfall milestone. The waterfall pays it to equity there, so the levered series adds it in that period too (`equity_series(extra=…)`; cashflow, `underwriting_rollup.EquityInputs.found_money`). It does not fund that period's shortfall (the waterfall's capital calls do not see it) but does pay leftover-cash loans first, as the waterfall's debt tiers do. Before 12-13 the Levered IRR, the rollup and the export's Levered rows left it out. The unlevered series does not include it (no loan, no proceeds to earn on). Export: "Construction Fund Interest Earned (Found Money)" row (`r_uw_cf_float_earnings`) sits above Debt Service and joins the Levered formula.
- **Asset management fee (FOLLOWUPS 250 leftover 4, 2026-12-21).** The waterfall takes `asset_mgmt_fee_pct` of each positive row's NCF before its tiers (§7.2); the levered series now takes it the same way (`equity_series(am_fee_pct=…)`; cashflow per project, `underwriting_rollup.EquityInputs.am_fee_pct` per project): on the month's own NCF, sale month included, before Found Money is added and before any leftover-cash loan is paid; none on a shortfall month. Equity = `NCF + extra + drawn − repaid − fee` (the fee is not in `repaid`). The levered series by period now equals the waterfall's LP + GP cash on a deal with the fee (`tests/engines/test_asset_mgmt_fee_levered.py`); a deal without one is unchanged. Before, the levered IRR, rollup and export left the fee out, overstating levered returns. Export: "Asset Management Fee" row (`r_uw_cf_am_fee`, negative) joins the Levered formula. (a) On a deal with several properties the waterfall now takes each property's own fee % on its rows, as the levered series does (FOLLOWUPS 341; before, it applied the first property's % to every row). **Flagged, not resolved:** (b) Appendix F.1.3 "Asset Mgmt Fee" describes a different definition — a % of EGI, said to be applied in `cashflow.py` (it is not) and written into the Excel Pro Forma as `−EGI × s_asset_mgmt_fee` — which conflicts with the waterfall's % of distributable cash.
- The cash flow engine writes `project_irr_levered` / `project_irr_unlevered`; the waterfall no longer overwrites them. `rollup_irr` / `rollup_em` (Underwriting tab, investor export hero, combined sensitivity grid) use `rollup_equity_series`, the same series summed across projects.

**Waterfall loan tiers (same fix).** A loan's interest and principal are paid in the cash flow's debt service, so the waterfall no longer accrues interest on debt modules (it used to, and its debt tiers took that "interest" out of the post-debt-service cash — equity's operating distributions). A debt tier now pays only at sale: the payoff fraction × what the waterfall funded through capital calls.

### Unlevered IRR [investor, app]

**Definition.** XIRR of TPC outflows, NOI inflows, and exit proceeds — the
return as if the deal were 100% equity. Measures asset quality independent
of capital structure.

**Calculation.**
```
unlevered_irr = XIRR(
  outflows = TPC capital deployments,
  inflows  = monthly NOI + exit proceeds (net of selling costs)
)
```

**Engine source.** `OperationalOutputs.project_irr_unlevered`, computed by
the cashflow engine per project on `NCF + debt service − refinance/prepay
cash` (see §7.6).

**Notes / edge cases.** Unlevered IRR is the standard apples-to-apples metric
for comparing assets across different capital stacks.

### Levered IRR [investor, app]

**Definition.** XIRR of equity contributions and post-debt-service distributions
through exit — the return realized by the equity stack after leverage.

**Calculation.**
```
levered_irr = XIRR(
  outflows = equity capital calls,
  inflows  = post-DS distributions + post-payoff residual at exit
)
```

**Engine source.** `OperationalOutputs.project_irr_levered`, computed by the
cashflow engine per project on the equity series (§7.6); combined across
projects by `rollup_irr`. The waterfall only fills it if nothing was written.

**Notes / edge cases.** Levered IRR > unlevered IRR when leverage is
accretive; reversed when the deal is over-levered. The spread is what the
investor is paying the GP to engineer.

### Levered Cash Flow [investor, app]

**Definition.** Net cash flow to the equity stack each period after debt
service.

**Calculation.**
```
levered_cf_period = NOI − debt_service − capital_outflows + capital_inflows
```

**Engine source.** `CashFlow.net_cash_flow` (per project; rollup sums across
projects for scenario-wide display).

**Notes / edge cases.** Negative levered CF triggers capital calls in the
waterfall. Cumulative levered CF resets to the operating reserve at first
stabilized month — see §6.3.

**Not NCF (2026-12-12).** NCF holds no loan proceeds and no loan payoff
at sale. The Levered IRR is priced on the equity series (§7.6), and the
investor export's annual Levered Cash Flow rows and "IRR (if exit at Y)"
matrix read that series too (FOLLOWUPS 256).

### Unlevered Cash Flow [investor, app]

**Definition.** Net cash flow assuming no debt — operating cash flow plus
capital events, minus capital outflows.

**Calculation.**
```
unlevered_cf_period = NOI − capital_outflows + capital_inflows
```

**Engine source.** Computed inline by the investor export sheet builder from
`CashFlow.noi`, `CashFlowLineItem` capital events.

**Notes / edge cases.** Subtracting debt service from unlevered CF gives
levered CF — the two columns appear side-by-side on the investor cash flow
sheet so the LP can see the leverage spread per period.

### 7.7 Calculation Status diagnostic (3-factor model)

The Calculation Status pill in the builder topbar surfaces the health of the model via three factors. Any factor in `warn` or `fail` state marks the overall as `warn` (yellow); all `ok`/`na` = `ok` (green).

**Factor 1: Sources = Uses**
```
gap = capital_total − uses_total
```
- `|gap| < $1` → `ok` "Sources = Uses"
- `gap > 0` → `warn` "Surplus $X" (extra capital not needed)
- `gap < 0` → `fail` "Gap $X" (Uses exceed Sources)

**Factor 2: DSCR**
```
dscr = noi_stabilized / (operation_debt_monthly × 12)
```
- `dscr ≥ source.dscr_min` (first perm-debt module; fallback `1.20`) → `ok` with headroom amount
- `dscr < source.dscr_min` → `fail` with shortfall amount

**Factor 3: LTV**
```
property_value = noi_stabilized / (exit_cap_rate_pct / 100)
actual_ltv_pct = total_non_bridge_debt / property_value × 100
```
- Computed regardless of sizing mode (always shown as informational)
- When `debt_sizing_mode == "dual_constraint"`: green/red status based on binding constraint (red if LTV binds AND gap exists)
- When any other sizing mode: grey `na` status with the computed LTV %

**Pill label (center-top of builder):**
- All `ok`: "✓ Calculation Valid"
- Single failing factor: specific label (e.g., "⚠ -$478,284 Sources Gap", "⚠ 1.14× DSCR — Too Low", "⚠ 72.3% LTV — Too High")
- Multiple failures: "⚠ N issues"

Click opens a modal with per-factor details, current/target values, and actionable explanation text.

**Endpoints:**
- `GET /ui/models/{id}/calc-status` — pill HTML
- `GET /ui/models/{id}/calc-status/modal` — modal body HTML

The pill replaces the legacy sidebar "Sources = Uses" banner (removed April 18 2026).

---

## 8. Key constants and defaults (quick reference)

| Constant | Value | Where it lives | What it controls |
|---|---|---|---|
| `MONEY_PLACES` | `Decimal("0.000001")` | cashflow.py | 6-decimal rounding for all cash math |
| `DEFAULT_IRR_BASE_YEAR` | `2020` | waterfall.py | Period → date conversion origin for XIRR |
| `PLACEHOLDER_DSCR` | `Decimal("1.25")` | cashflow.py | Fallback if `CapitalModule.source.dscr_min` not set on perm-debt module |
| `_LEASE_UP_INCOME_FACTOR` | `1/3` | cashflow.py | Phantom CF avg income during lease-up |
| `operation_reserve_months` | `6` (default) | OperationalInputs | Reserve horizon for gap-fill sizing |
| `initial_occupancy_pct` | `0` (default when NULL, as of 2026-06-03) | OperationalInputs | Starting point of lease-up ramp. Wizard slider supplies an explicit value on new deals. |
| `stabilized_occupancy_pct` | `95` (default) | IncomeStream | Ending point of lease-up ramp |
| `expense_growth_rate_pct_annual` | `3` (default) | OperationalInputs | Annual OpEx escalation |
| `noi_escalation_rate_pct` | `3` (default) | OperationalInputs | NOI-mode escalation |
| `bad_debt_pct` | `0` (default) | IncomeStream | % of GPR lost to bad debt |
| `concessions_pct` | `0` (default) | IncomeStream | % of GPR lost to concessions |
| `renovation_absorption_rate` | `NULL` (default) | IncomeStream | Ramp fraction for reno premium phase-in |
| `prepay_penalty_pct` | `NULL` (default) | CapitalSourceSchema (JSONB) | % of balloon balance at payoff |
| `refi_cap_rate_pct` | `NULL` (default) | CapitalSourceSchema (JSONB) | Cap rate override for refi LTV sizing |
| `asset_mgmt_fee_pct` | `NULL` (default) | OperationalInputs | AM fee deducted pre-waterfall |
| `debt_yield_pct` | computed | OperationalOutputs | NOI / total debt balance × 100 |
| `sensitivity_matrix` | computed (JSON) | OperationalOutputs | 5×5 grid storage for investor export |
| `lease_up_curve` | `NULL` → "linear" | OperationalInputs | "linear" or "s_curve" ramp shape |
| `lease_up_curve_steepness` | `NULL` → 5 | OperationalInputs | S-curve steepness (1=flat, 10=steep) |
| `market_rent_per_unit` | `NULL` | UnitMix | Market rent for loss-to-lease calculation |
| `in_place_rent_per_unit` | `NULL` | UnitMix | Current lease rent for LTL |
| `renovation_capture_schedule` | `NULL` | IncomeStream | Discrete year-by-year capture rates (JSON, engine only) |
| `catchup_target_rent` | `NULL` | IncomeStream | Market rent target for LTL catchup escalation |
| `LTL_CATCHUP_CAP_PCT` | `10` | cashflow.py constant | Max annual rent increase % during LTL catchup |
| `unit_strategy` | `NULL` | UnitMix | "base_escalation", "ltl_catchup", or "value_add_renovation" |
| `post_reno_rent_per_unit` | `NULL` | UnitMix | Monthly rent after renovation (value-add strategy) |
| `beds` | `NULL` | UnitMix | Bedrooms (0–5+, whole numbers) |
| `baths` | `NULL` | UnitMix | Baths (0–3.5+, 0.5 increments) |
| `MAX_ITERATIONS` | `5` | models.py compute endpoint | Fix-point iteration cap for DSCR convergence |
| `DSCR_CONVERGENCE_TOLERANCE` | `0.005` | models.py compute endpoint | DSCR stability threshold between iterations (half a bp) |
| `first_stab_period` | computed | compute_cash_flows loop | Month index of first stabilized phase; anchor for NOI-mode escalation |

---

## 9. Why we made the choices we made — summary

1. **Exact avg-draw formula (`rate/12 × (N+1)/2`) over industry 50% heuristic** for Interest Reserve sizing. We model monthly draws, so we can compute the exact factor rather than the large-N limit. On short construction timelines this matters.

2. **Four distinct carry types** (True IO, Interest Reserve, Capitalized Interest, P&I) instead of three or two. Phase 1 rewrite split True IO from Interest Reserve because they produce different principals for the same base cost. Matches Argus / REFM / FDIC handbook conventions.

3. **`max(OpEx, DS)` for operating reserve** in revenue_opex mode. Both obligations are ongoing; the reserve must cover the larger one. NOI mode sizes on DS only because OpEx isn't broken out.

4. **`1/3` lease-up income factor** (not `1/2`). The derivation in §2.6 shows that linear revenue ramps combined with sticky fixed costs produce a 33.3% average, not 50%. The difference is material (~$63k on a 9-month lease-up at $500k NOI).

5. **Closing costs folded into perm divisor** (not iterated). `P × (1 − 0.5%) = TPC → P = TPC / 0.995` is exact in one pass. Iterative convergence would work but is fragile and ugly.

6. **Closing costs excluded from bridge loan sizing via `_cc_labels`**. A construction loan should not cover its own origination fee — the fee lives in `pre_construction`, the same phase that sizes the pre-dev loan. Without the exclusion, pre-dev loan would double-count. Perm gap-fill covers all closing costs.

7. **Cashflow engine is authoritative for `debt_service`, `net_cash_flow`, and `cumulative_cash_flow`.** The waterfall engine does not overwrite these columns. The waterfall distributes from post-DS `net_cash_flow` as `available_cash`, so `WaterfallResult.cash_distributed` for the `debt_service` tier is the residual NCF allocation — not the PMT obligation. Overwriting `cash_flow.debt_service` with this value would swap the two columns and corrupt DSCR. `_apply_levered_metrics` builds `levered_cashflows` from the cashflow engine's `net_cash_flow` and computes DSCR from the cashflow engine's `debt_service` values.

8. **Cumulative cash flow resets to operating reserve at first stabilized month**. This is the invariant the entire gap-fill formula is designed to satisfy. Without it, you couldn't prove that Sources = Uses after the cash flow loop runs. With it, the reserve is guaranteed to exist at stabilization regardless of what happens in lease-up.

9. **6-decimal Decimal precision throughout**. Eliminates rounding drift across 60+ periods of compounding math. Sources = Uses must balance to the penny, not "close enough".

10. **Always-recompute vs user-override sentinels**. Operating Reserve, Capitalized Interest, Lease-Up Reserve are always recomputed from current debt (pure derivation). Closing costs respect `amount > 0` as a user override (allows real deal terms to override market defaults). This split matches how users actually think about these numbers.

11. **MIN(LTV, DSCR, gap-fill) three-way constraint** (not just MIN(LTV, DSCR)). Gap-fill acts as a ceiling: there's no point borrowing more than the project needs, even if the lender would fund it. This prevents deals from showing negative equity (sources > uses) when LTV/DSCR constraints are loose.

12. **Refi cap rate defaults to going-in cap, not exit cap**. Conservative: assumes no cap rate compression from value-add. The projected NOI at stabilization already reflects vacancy, bad debt, concessions, and lease-up — so the cap rate applied to it is purely about market pricing of the income stream, not operational risk discounting. Override via `refi_cap_rate_pct` for scenarios modeling cap compression.

13. **Bad debt and concessions as separate named fields** (not bundled into vacancy). The math is equivalent (all are % deductions from GPR), but separating them matches the standard CRE pro forma format and enables HelloData/CoStar data feeds that provide these as distinct fields.

14. **American-style waterfall only** (no European toggle). American (period-by-period distribution) is the standard for US multifamily syndications. European (return-all-capital-plus-pref-before-any-promote) can be modeled by arranging `return_of_equity` and `pref_return` tiers in the correct priority order — no separate engine path needed.

15. **Renovation absorption as a per-stream attribute** (not a global deal setting). Different income streams may have different absorption profiles — e.g., residential rent premiums phase in with unit turns, but parking income may stabilize immediately. Per-stream gives the user control without global assumptions.

16. **S-curve lease-up as opt-in** (linear default). Linear is transparent, conservative, and produces verifiable results. S-curve is more realistic for large projects but adds a steepness parameter that most users won't calibrate. Default to the simpler model; power users can switch via `lease_up_curve = "s_curve"`. Modeled after Adventures in CRE Development Model which offers a similar toggle.

17. **Debt yield as a standard output metric** alongside DSCR. Three of five benchmark models expose debt yield. Lenders increasingly use it as a rate-independent coverage measure. Computed as `NOI / total_debt_balance` — no new inputs required, just a new output.

18. **Loss-to-lease on UnitMix** (not IncomeStream). LTL is a property characteristic (market vs. in-place rent), not an income stream attribute. It lives on UnitMix because that's where unit-level rent data belongs. The value-add thesis is literally "buy at in-place, renovate to market."

19. **Discrete capture schedule as alternative to continuous ramp**. PropRise uses 0%/50%/100% year-by-year steps. This is simpler to explain to investors than a continuous fraction. Both options available per-stream: `renovation_capture_schedule` (discrete) overrides `renovation_absorption_rate` (continuous) when set.

20. **NOI-mode escalation anchored at first stabilized month** (April 18 2026). The user-entered `noi_stabilized_input` means "NOI at year 1 of stabilization" (underwriting convention), not "NOI at deal close". Previously escalation ran from deal month 0, causing DSCR drift in `dscr_capped` / `dual_constraint` sizing. Anchor fix: `esc_period = max(0, period − first_stab_period)`. First stabilized month = raw input (no escalation applied yet).

21. **Fix-point iteration for sizing convergence** (April 18 2026). DSCR-bound sizing requires knowing the "true" NOI, but the first compute pass can only use an estimate. Each subsequent call reads the previous OperationalOutputs.noi_stabilized, so re-running converges in 2 passes. The `/compute` endpoint loops up to 5x with a 0.005× DSCR tolerance. `gap_fill` mode breaks after one pass.

22. **Deal type labels renamed for business clarity** (April 18 2026). Display labels updated throughout the UI:
    - `acquisition` → "Acquisition" (was "Minor Renovation"). Construction milestone removed from the default preset — this strategy is pure hold/stabilize with LTL catchup or base escalation on unrenovated units.
    - `value_add` → "Value-Add" (was "Major Renovation"). Used for unit renovations with measurable rent uplift.
    - `conversion` → "Conversion" (was "Acquisition — Conversion"). Change-of-use projects.
    - `new_construction` unchanged.
    Enum values kept for DB compatibility; only display strings changed.

23. **Calculation Status pill over sidebar balance bar** (April 18 2026). A center-top pill replaces the legacy sidebar "Sources = Uses" banner. Surfaces three factors (S=U gap, DSCR vs. minimum, LTV vs. binding constraint) with per-factor details in a modal. Single-issue label shows the specific value ("⚠ -$478,284 Sources Gap" rather than "⚠ 1 issue") for immediate diagnostic context.

24. **Legacy `avg_monthly_rent` removed; beds/baths added** (April 18 2026). `avg_monthly_rent` duplicated `in_place_rent_per_unit` semantically. Beds (0–5+, whole numbers) and baths (0–3.5+, 0.5 increments) are now first-class numeric variables so comp-data ingestion can populate them directly. Migration 0046 drops the legacy column.

---

## 10. Sources (market data for closing cost defaults)

- [How Much Are Commercial Property Closing Costs? — commloan](https://www.commloan.com/research/commercial-property-closing-costs/)
- [Commercial Property Closing Costs: What to Know — Finance Lobby](https://financelobby.com/cre-insights/commercial-property-closing-costs-what-to-know/)
- [Bridge Loan Costs in 2025 — Hurst Lending](https://hurstlending.com/cost-of-a-bridge-loan/)
- [Phase I ESA Costs & Best Practices for 2025 — Aegis Environmental](https://aegisenvironmentalinc.com/phase-i-environmental-site-assessment-costs/)
- [Ins and Outs of Construction Loan Closing Costs — FasterCapital](https://fastercapital.com/content/Ins-and-Outs-of-Construction-Loan-Closing-Costs.html)
- [Construction Loan Closing Costs — mrrate](https://mrrate.com/guide/construction-loan-closing-costs-on-fees/)
- [Understanding Commercial Closing Costs — Rochford Law](https://info.rochfordlawyers.com/resources/understanding-commercial-closing-costs)
- FDIC Comptroller's Handbook — Commercial Real Estate Lending (for carry type conventions)
- Argus Enterprise, REFM documentation (for industry practice on IR, CI, True IO distinctions)

---

*Document current as of April 18, 2026. Recent updates: NOI escalation anchor + fix-point iteration (§4.6–4.7), Calculation Status diagnostic (§7.7), UnitMix bed/bath + strategy (§4.8), deal type rename, constants table. Prior: HelloData model parity (§2.8–2.10, §4.5, §6.4–6.5, §7.2 AM fee). When changing any formula, update the corresponding section and reference the commit hash.*

---

## Appendix A: Per-Loan Active-Window Months (April 2026)

### A.1 Why per-loan windowing replaced `constr_months_total`

Prior to April 2026, every bridge loan used the same global `constr_months_total` — the sum of all construction-type phase months. This was wrong for multi-debt deals where loans have different active periods. A pre-development loan active from close to construction should only count pre-construction months, not the full construction duration.

### A.2 Phase rank system

Each phase has a numeric rank. A loan's active window is `[start_rank, end_rank)` — half-open, end-exclusive.

```python
_PERIOD_TYPE_RANK = {
    PeriodType.acquisition:      0,
    PeriodType.hold:             1,
    PeriodType.pre_construction: 2,
    PeriodType.construction:     3,  # also minor_renovation, major_renovation, conversion
    PeriodType.lease_up:         4,
    PeriodType.stabilized:       5,
    PeriodType.exit:             6,
}

_APS_TO_RANK = {
    "acquisition": 0, "close": 0,
    "pre_construction": 2,
    "construction": 3,
    "lease_up": 4, "operation_lease_up": 4,
    "stabilized": 5, "operation_stabilized": 5,
    "exit": 6, "divestment": 6,
}
```

### A.3 `_loan_pre_op_months(module, capital_modules, phases)` function

Live code (`app/engines/cashflow_compile.py` — promoted from an inner function of `_auto_size_debt_modules` to a free function in the compile/evaluate split; `capital_modules` and `phases` are explicit parameters, formerly closure references):

```python
def _loan_pre_op_months(module: object, capital_modules: list, phases: list) -> int:
    start = str(getattr(module, "active_phase_start", "") or "")
    start_rank = _APS_TO_RANK.get(start, 0)
    # End-exclusive: derived from Exit Vehicle (supersedes active_phase_end).
    end_rank = _resolve_active_end_rank(module, capital_modules)
    return sum(
        p.months for p in phases
        if p.period_type in _CONSTRUCTION_PERIOD_TYPES
        and start_rank <= _PERIOD_TYPE_RANK.get(p.period_type, 99) < end_rank
    )
```

**End rank comes from the Exit Vehicle, not `active_phase_end`.** The user-editable `active_phase_end` field is deprecated (it duplicated the Exit Vehicle intent). `_resolve_active_end_rank(module, all_modules)` derives the end rank:

- non-debt `vehicle_type` (equity, grants, etc.) → 99 (perpetuity; waterfall handles at exit)
- `exit_terms.vehicle == "sale"` → 6 (exit/divestment rank)
- `exit_terms.vehicle == "maturity"` or unset → 99 (balloon uses amort)
- `exit_terms.vehicle == <uuid>` → the retiring module's start rank (handoff point)
- dangling reference / no vehicle → legacy fallback to a stored `active_phase_end` if present, else 99

**End-exclusive semantics.** An end rank of 5 (`operation_stabilized`) means the loan is active for all phases with rank < 5. The loan is NOT active during stabilized itself — it is taken out at the START of stabilized. This matches CRE convention: a construction loan is retired when the project stabilizes.

**Example.** A construction loan with `active_phase_start = "pre_construction"` (rank 2) and `active_phase_end = "lease_up"` (rank 4):
- Counts pre_construction (rank 2) + construction (rank 3) = both included
- Does NOT count lease_up (rank 4) — end-exclusive
- If pre_construction = 3 months, construction = 12 months → N = 15

### A.4 Impact on carry formulas

All three bridge loan branches (pre-dev, acquisition, construction) call `_n = _loan_pre_op_months(_m)` instead of the global `constr_months_total`. The carry formulas themselves are unchanged — only the input `N` is now per-loan.

---

## Appendix B: Milestone Trigger Chains (April 2026)

### B.1 How phase durations reach the engine

The cashflow engine derives phase months from milestone dates. Milestones form a **trigger chain**: each non-anchor milestone has a `trigger_milestone_id` pointing to the previous milestone, with `trigger_offset_days = 0`. The chain is:

```
close (anchor, fixed date) → pre_development → construction → lease_up → stabilized → divestment
```

`computed_start(milestone_map)` walks the chain: `start = trigger_milestone.computed_start() + trigger_milestone.duration_days + offset_days`.

### B.2 Fallback behavior

If a milestone has no `trigger_milestone_id`, `computed_start()` returns `None`. The engine then falls back to `OperationalInputs.*_months` scalars. If those are also NULL (common for wizard-created deals), the phase defaults to 1 month.

This fallback produces degenerate carry math — e.g., a 12-month construction project computing with N=1. Deals created before the trigger-chain fix (commit `5d5caf4`) may need a backfill script.

### B.3 Timeline wizard two-pass creation

The timeline wizard creates milestones in two passes:
1. **Pass 1:** Create all milestones with durations + target_date on the anchor
2. **Pass 2:** Wire `trigger_milestone_id` so `computed_start()` resolves for every non-anchor milestone

Without Pass 2, the engine can't derive phase durations from milestones.

### B.4 Divestment as a single-day event

Divestment has `duration_days = 1` across all deal types. It represents the sale closing date — a point-in-time event, not a phase with duration. The cashflow engine uses `PhaseSpec(PeriodType.exit, 1)` for the exit phase regardless of the milestone's actual duration: the hold's last month, which operates and ends with the sale (FOLLOWUPS 324 ruling 2; see Hold Period).

On the Gantt, divestment gets a minimum display width of 30 days for visual presence (`_GANTT_DISPLAY_MINS`).

---

## Appendix C: Multi-Phase Carry Configuration (April 2026)

### C.0 Two carry formats

Two JSONB shapes exist and serve different purposes:

| Format | Where stored | Purpose |
|---|---|---|
| `phases` array (engine format) | `CapitalModule.carry` | Consumed by cashflow engine; max 2 phases named `construction` / `operation` |
| `schedule` array (wizard format) | `SourceVehicle.carry_config` | UI template; arbitrary N phases with duration/milestone anchors; wizard pre-fills from this on vehicle select |

The wizard's "Simple (2-phase)" mode writes flat `construction_carry_type` / `operation_carry_type` keys; the engine maps these to the `phases` format internally. The wizard's "Custom Schedule" mode writes the `schedule` array to `carry_config` on the vehicle (see DATA_MODEL.md §12.6a).

### C.1 Phased carry format (engine)

A single loan can have different carry types in different phases. The `carry` JSONB column stores this as:

```json
{
  "phases": [
    {"name": "construction", "carry_type": "interest_reserve", "io_rate_pct": 7.0},
    {"name": "operation",    "carry_type": "pi",               "io_rate_pct": 6.5, "amort_term_years": 30}
  ]
}
```

The engine's `_carry_type_for_phase(carry, is_construction)` extracts the carry type for the relevant phase. The `_get_phase_carry(carry, phase_name)` function returns the full phase dict for rate lookup.

### C.2 Rate lookup precedence

For any carry calculation, the rate is resolved as:
1. `source["interest_rate_pct"]` (from the capital module's source config)
2. `carry_phase["io_rate_pct"]` (from the phase-specific carry dict)
3. `carry["io_rate_pct"]` (from the flat carry format, legacy)

### C.3 Common patterns

| Pattern | Construction carry | Operations carry | Example |
|---|---|---|---|
| True IO → P&I | `io_only` | `pi` | Typical construction + perm |
| Interest Reserve → P&I | `interest_reserve` | `pi` | Construction with reserve |
| Capitalized Interest → P&I | `capitalized_interest` | `pi` | PIK during construction |
| IO then PI (C2P) | `io_only` | `pi` | Construction-to-perm bond |

### C.4 `"accruing"` alias

The carry type `"accruing"` is normalized to `"capitalized_interest"` by `_carry_type_for_phase()` in the cashflow engine only. The waterfall engine keeps `"accruing"` distinct for side-pocket vs principal accrual treatment. User-facing UI shows "Capitalized Interest (PIK)".

---

## Appendix D: Two-Way Sensitivity (April 2026)

### D.1 What it is

A 5x5 grid of Combined Levered IRR computed by re-running the full cashflow engine across the cartesian product of two assumption axes. The default pair is **Exit Cap Rate** (rows) × **NOI / Rent Growth** (columns) — the two highest-conviction-loss variables for stabilized multifamily underwriting per the LP/IC sensitivity convention.

The grid is rendered as the **Sensitivity** sheet of the investor Excel export (between Underwriting Cash Flow and Investor Returns) and is also surfaced in the in-app Sensitivity tab via `compute_sensitivity_matrix()`.

### D.2 Engine — `compute_sensitivity_matrix`

Located at `app/engines/sensitivity_matrix.py`. Two modes:

- **`mode="first"`** (default, back-compat): mutates only the first project's `OperationalInputs`. Cell value is read from the last project's per-project summary returned by `compute_cash_flows`. Suitable for single-project scenarios and the existing UI Sensitivity tab.
- **`mode="combined"`**: mutates **every** project's `OperationalInputs` in lockstep. For `metric="project_irr_levered"` the cell value is the deal-level Combined Levered IRR computed via `rollup_irr` over the summed monthly NCF series across all projects. Required for multi-project deals where the per-project IRR doesn't reflect the LP-facing return.

Steps per axis are configurable via `step_overrides: dict[str, Decimal]`. The investor export uses:
- `noi_escalation_rate_pct` step = `1.0` (window ±200bps around base)
- `exit_cap_rate_pct` step = `0.5` (window ±100bps around base)

### D.3 Grid layout in the investor export

| Row | Content |
|---|---|
| 1 | Title: "Two-Way Sensitivity" |
| 2 | Subtitle: `<axis_y_label> × <axis_x_label> → <metric_label> (combined deal-level)` |
| 4 | Corner label (A4) + x-axis values (B4:F4) |
| 5–9 | y-axis values (A5:A9) + 5x5 IRR grid (B5:F9) |
| 11 | Base-case readout (axis values + base IRR) |
| 13+ | Notes |

The base-case cell uses the brand fog fill + hero-value font. The data range carries a red→yellow→green 3-color conditional-formatting scale (red = lowest IRR, green = highest). Failed cells (engine errors, infeasible debt sizing) appear blank rather than zero so they don't skew the gradient.

### D.4 Defined name

The 5x5 data range registers the workbook-scoped name `r_sensitivity_grid`. External tooling can `INDIRECT()` against it; the bidirectional doc validator aliases this name to the existing **Levered IRR** doc entry (the underlying metric for every cell).

### D.5 Performance

Each cell is one full `compute_cash_flows` cycle. 25 cells × ~0.2s = ~5s added to export latency. Acceptable for a synchronous LP-facing artifact; not used for Monte Carlo (10K+ runs would need Celery offload).

### D.6 Mutation safety

The engine mutates `OperationalInputs` in place during the run, then restores per-project base values from a snapshot taken before iteration begins. A final `compute_cash_flows` call re-persists the base-case `CashFlow`/`OperationalOutputs` rows so downstream rollup queries see consistent numbers. The mutation window is the duration of the export request; concurrent reads during this ~5s window may see transient values.


---

## Appendix E: Gap Adjustment Sliders + Compile/Evaluate Split (April 2026)

### D.1 Motivation

When the auto-sizer hits the DSCR floor (default 1.15) or the user's LTV cap, a Sources/Uses gap appears that the engine cannot close on its own. The user has to pick where to give: lower Purchase Price, raise Revenue assumptions, or cut OpEx — each choice has different real-world feasibility, so the model can't decide for them. The Gap Adjustment slider feature gives the user three knobs:

- **Revenue (/mo)** — adds a fixed monthly amount to gross revenue
- **OpEx (/yr)** — adds an annual amount (negative = imagined reduction) to operating expenses
- **Purchase Price** — adds an amount (negative = imagined reduction) to total Uses

Each slider materializes a **phantom line item** in the corresponding table (`IncomeStream`, `OperatingExpenseLine`, `UseLine`). The phantom row persists in the database, so the user's "what reach was needed to make this pencil" survives across sessions and tells the deal's story. Drag a slider to zero and the row stays at zero (gray, un-highlighted) — the lineage is preserved. Click "Reset all" and all three rows go to zero in one action.

### D.2 Reserved labels (single source of truth)

The three phantom rows are identified by exact-match labels, defined in `app/schemas/gap_adjustment_names.py`:

```python
REVENUE_ADJUSTMENT_LABEL          = "Gap Adjustment — Revenue"
OPEX_ADJUSTMENT_LABEL             = "Gap Adjustment — OpEx"
PURCHASE_PRICE_ADJUSTMENT_LABEL   = "Gap Adjustment — Purchase Price"
```

`is_reserved_label(label)` returns True for an exact match; comparison is case- and whitespace-sensitive. The constants are imported wherever name protection is enforced (Pydantic schemas, router handlers, the slider endpoint, the pill renderer, the panel template).

### D.3 Name protection (perimeter)

The slider feature is the only legitimate creator/mutator of phantom rows. Two enforcement layers:

- **Pydantic validators** (`app/schemas/deal.py`): `IncomeStreamCreate`/`Update`, `OperatingExpenseLineCreate`/`Update`, and `UseLineCreate`/`Update` all run `_validate_label_not_reserved` on the `label` field. Any user attempt to create a new row with a reserved label or rename an existing row to a reserved label fails with a `ValidationError`. Read schemas are unaffected — they have to deserialize phantom rows from the DB.

- **Router guards** (`app/api/routers/models.py`): the PATCH and DELETE handlers for `/income-streams/{id}`, `/expense-lines/{id}`, and `/use-lines/{id}` all call `_assert_not_phantom_row(label, kind)` before mutating. If the target row's label is reserved, the handler returns HTTP 403 with a message pointing the user at the slider drawer.

To remove an adjustment, the user drags the slider back to zero. Direct `DELETE` of phantom rows is intentionally blocked.

### D.4 Slider endpoint

`POST /api/models/{model_id}/sliders` (defined in `app/api/routers/models.py`):

```jsonc
// Request
{
  "revenue_delta_monthly": "1000",   // optional; null = leave revenue phantom alone
  "opex_delta_annual":     "-12000", // optional; negative supported
  "pp_delta":              "-50000"  // optional; negative supported
}

// Response (SliderResponse)
{
  "revenue_delta_monthly": "1000",
  "opex_delta_annual":     "-12000",
  "pp_delta":              "-50000",
  "has_any_adjustment":    true,         // drives pill yellow override
  "dscr":                  "1.235",      // post-compute
  "total_project_cost":    "1850000",
  "equity_required":       "0"
}
```

For each non-null delta, the endpoint upserts the corresponding phantom row to that absolute amount on the deal's default project. Omitted fields leave the row untouched. After the upserts, `compute_cash_flows` runs synchronously and the response carries the post-compute metrics.

The endpoint bypasses the schema validators (it writes via ORM directly) — that's the intended contract: the slider is the only path that legitimately produces reserved-label rows.

### D.5 How phantom amounts flow into the engine

Phantom rows are **structurally identical** to user-created rows of the same type. The cashflow engine doesn't special-case them:

- A `Gap Adjustment — Revenue` row is an `IncomeStream` with `amount_fixed_monthly` set. Its amount flows into `_calculate_noi_period` (cashflow.py:1470 area) and adds to monthly gross revenue across the operating phases listed in `active_in_phases` (default: lease_up, stabilized, exit).

- A `Gap Adjustment — OpEx` row is an `OperatingExpenseLine` with `annual_amount` set, possibly negative. The engine sums it directly: `operating_expenses += annual / 12` (cashflow.py:1476). A negative annual amount reduces total OpEx, which is the "imagine OpEx were $X lower" semantic.

- A `Gap Adjustment — Purchase Price` row is a `UseLine` with `amount` set, possibly negative, in the acquisition phase. The auto-sizer sums all use_lines in `_auto_size_debt_modules` (cashflow.py:1603): `total_uses += _to_decimal(ul.amount)`. A negative amount subtracts from total Uses, lowering the principal solve and reducing the Sources/Uses gap.

No ORM CHECK constraints, no Pydantic `ge=0`, no UI input minimums prevent negatives — the engine has supported negative line items all along.

### D.6 Pill yellow override

The calc-status pill (top of the model builder page) normally renders green ("✓ Calculation Valid") when Sources=Uses, DSCR≥floor, and LTV≤cap. When *any* phantom row has a nonzero amount, that green state is overridden to yellow ("⚠ Balanced w/ adjustments"):

```python
# app/api/routers/ui_model_builder.py — _render_calc_status_pill_html
if status["overall"] == "ok" and has_any_adjustment:
    label = "⚠ Balanced w/ adjustments"
    cls = "warn"
elif status["overall"] == "ok":
    label = "✓ Calculation Valid"
    cls = "ok"
else:
    # real failure — keep existing warn label
    ...
```

Real failures (gap nonzero, DSCR below floor, LTV above cap) keep their existing warn label even when phantoms are nonzero — `has_any_adjustment` doesn't downgrade real failures, only converts the otherwise-green case.

The flag is computed by `_has_any_gap_adjustment(session, project_id)`, which queries the three phantom rows and returns True iff at least one has a nonzero amount.

### D.7 Compile / Evaluate engine split (foundation, partial)

The slider drawer's "drag, see DSCR move" UX wants snappy response per slider release. The current implementation runs the full `compute_cash_flows` engine on each POST — fine for now (200ms–2s perceived latency over a debounced release), but the architectural goal is to split the engine into two phases so future slider drag can be sub-100ms server-side:

- **`compile(scenario) → CompiledScenario`**: builds all structure that doesn't depend on slider inputs (timing, schedules, trigger chains, rates, terms, escalation factors, lease-up curves). Runs once per scenario.
- **`evaluate(compiled, dR, dE, dP) → EvaluationResult`**: takes the compiled structure plus three scalar deltas (revenue monthly, opex annual, PP). Returns sized loan, total uses/sources, DSCR/LTV, gap, per-period arrays. Cheap (~1ms) and pure.

The full save/export path is `evaluate(compile(scenario), 0, 0, 0)` — same code path as the slider, just with zero deltas. **No parallel implementation** — preventing two-engine drift was the explicit reason for choosing this approach over a separate fast estimator.

**Status as of this writing (April 2026):**
- ✅ Phase-plan layer extracted to `app/engines/cashflow_compile.py` (PR1 slice 1): `PhaseSpec`, `_build_phase_plan`, `_milestone_dates_from_orm`, helpers
- ✅ Per-loan windowing + Exit Vehicle pairing extracted (PR1 slice 2): `_APS_TO_RANK`, `_PERIOD_TYPE_RANK`, `_module_rank`, `_eligible_retirers`, `_resolve_vehicle`, `_resolve_active_end_rank`, `_loan_pre_op_months`
- ✅ Per-period structural helpers extracted (PR1 slice 3): `_is_stream_active`, `_is_expense_line_active`, `_stream_occupancy_pct`, `_operating_unit_count`, `_phase_is_operational`, `_growth_factor`, `_manifest_unit_count`
- ⏳ Auto-sizer arithmetic + DB writeback split (PR2): the 1,000+ line `_auto_size_debt_modules` still mixes principal-solve math with ORM mutation. Closed-form `evaluate()` and pure `persist_evaluation()` are deferred until the debounced full-engine UX proves too slow in practice.

### D.8 Snapshot harness as safety net

The compile/evaluate refactor is risky — cashflow.py drives every financial number on the platform. Byte-identical output across the refactor is enforced by the snapshot harness at `tests/engines/test_engine_snapshots.py`:

- Four scenarios cover the major engine paths: minimal NOI, single-project + auto-sized perm debt + IO carry, new-construction with capitalized-interest carry + retirement chain, multi-project rollup
- Each scenario seeds via in-memory SQLite, runs `compute_cash_flows`, serializes the full persisted state (CashFlow, CashFlowLineItem, OperationalOutputs, post-auto-size CapitalModule.source.amount) to canonical JSON
- Output is compared byte-for-byte against checked-in snapshots; `SNAPSHOT_UPDATE=1 pytest ...` regenerates when engine output is intentionally changed
- Snapshot serializer sorts in Python by stable project_idx ordinal (not the auto-generated UUID) so output is reproducible across runs — a UUID-ordering bug initially made multi-project output 30% flaky

Production-data verification continues to live alongside in `scripts/phase2_verify_byte_identical.py` + the five baselines under `tests/phase2_baseline/`.

### D.9 Worked example (multi-project gap scenario)

A two-project deal has a Sources/Uses gap on Project 1 because NOI doesn't support more debt at 1.15 DSCR. The user opens the slider drawer and:

1. Drags Purchase Price down $30k → phantom UseLine with `amount = -30000` materializes on Project 1, total Uses drops by ~$30k. The pill is now yellow ("⚠ Balanced w/ adjustments").
2. Notices the DSCR didn't move (PP doesn't affect NOI; the DSCR-cap loan size is unchanged). Drags Revenue +$500/mo → phantom IncomeStream materializes, NOI rises, sized loan rises to keep DSCR=1.15, the gap closes by another ~$60k.
3. Drags OpEx -$5k/yr → phantom OperatingExpenseLine with `annual_amount = -5000`, NOI rises further, sized loan rises again, gap closes.

The final state: three phantom rows persisted, pill yellow with "Balanced w/ adjustments", Sources = Uses, DSCR = 1.150, equity_required = 0. The model "pencils" but only via fictional inputs the user knows have to be operationalized (find the $500/mo from somewhere; find the $5k/yr opex savings; negotiate the $30k off PP).

When the user later finds real budget for any of those, they edit the underlying real lines (not the phantoms) and drag the corresponding slider back to zero. The pill goes green only when all three sliders are zero.

---

## Appendix F: Investor Excel Export — Formula-Driven Cells (May 2026)

The investor workbook ships with selected metric cells wired as live Excel formulas referencing **defined names** rather than engine-computed Decimals. LP edits to upstream input cells re-derive downstream metrics inside the workbook without re-running the Python engine.

Implementation lives in [`app/exporters/investor_export.py`](../app/exporters/investor_export.py). The `CellRegistry` (in [`_workbook_helpers.py`](../app/exporters/_workbook_helpers.py)) tracks every named cell so cross-sheet formulas resolve at workbook write time.

### F.1 Data-Point Catalog

Each row documents one data point: definition, named range, app-side calc, app-side caveats, Excel formula, Excel-side caveats, and a Refs column listing every other data point or named range mentioned in this row (for navigation + drift detection).

**Slug convention:** anchor for each Data Point = lowercase-hyphenated form of column A (e.g. "Going-In Cap Value" → `#going-in-cap-value`, "NOI" → `#noi`).

#### F.1.1 Returns / Profitability

##### Combined Equity Multiple

| Field | Value |
|---|---|
| **Definition** | Total equity distributions ÷ total equity contributions over hold. |
| **Named Range** | `s_combined_equity_multiple` (UW Summary), `s_returns_combined_em` (Investor Returns) |
| **App Calc/Use** | `app/exporters/investor_export.py:_combined_em` reads waterfall rollup; sum positive distributions ÷ sum negative contributions per equity module. |
| **App Notes** | Returns `None` when total committed equity < $1 (auto-funded deals); falls back to `totals.combined_em_x` for implied-equity scenarios. |
| **Excel Formula** | `=IFERROR(SUMIF(r_uw_cf_levered,">0")/(-SUMIF(r_uw_cf_levered,"<0")),0)` |
| **Excel Notes** | Operates on annual Levered Cash Flow row, not monthly. Equity-call timing differs from engine's monthly waterfall — parity is ±0.5x, not bit-for-bit. |
| **Refs** | [Levered Cash Flow](#levered-cash-flow), [s_combined_equity_multiple](#combined-equity-multiple), [s_returns_combined_em](#combined-equity-multiple), [r_uw_cf_levered](#levered-cash-flow) |

##### Combined Levered IRR

| Field | Value |
|---|---|
| **Definition** | Internal rate of return on the scenario's levered (after-debt) cash flow stream. |
| **Named Range** | `s_combined_irr` (UW Summary), `s_returns_combined_irr` (Investor Returns) |
| **App Calc/Use** | `app/engines/cashflow.py` computes `combined_irr_pct` via monthly XIRR over the period-level levered NCF; surfaced through `totals.combined_irr_pct`. |
| **App Notes** | Engine uses monthly XIRR with explicit dates; annualized for display. |
| **Excel Formula** | `s_combined_irr` (UW Summary) and `s_returns_combined_irr` (Investor Returns) = `=IFERROR(XIRR(r_uw_cf_monthly_levered,r_uw_cf_monthly_dates),<engine value>)`; `s_combined_unlevered_irr` (UW Summary) the same over `r_uw_cf_monthly_unlevered`. The ranges are the monthly block at the foot of Underwriting Cash Flow (Steph 2026-12-21: "monthly, like the site"). |
| **Excel Notes** | The monthly block is the engine's equity and unlevered series, one row per month, dated a month apart from the engine's XIRR anchor, so the cells equal the site's figures to the basis point. They are engine values, not formulas: an LP edit upstream moves the yearly rows (and EM / WEM / CoC on them) but not the IRRs. IFERROR falls back to the engine's value; an uncomputed scenario gets the engine value alone. Until 12-21 the cell was `IRR(r_uw_cf_levered)` over the yearly row (sale booked up to a year late). |
| **Refs** | [Levered Cash Flow](#levered-cash-flow), [s_combined_irr](#combined-levered-irr), [s_returns_combined_irr](#combined-levered-irr), [r_uw_cf_levered](#levered-cash-flow) |

##### Yield on Cost

| Field | Value |
|---|---|
| **Definition** | Stabilized NOI ÷ Total Project Cost. Unlevered return on cost basis. |
| **Named Range** | `s_yield_on_cost` |
| **App Calc/Use** | `app/exporters/investor_export.py` computes as `combined_noi / total_uses` for the UW Summary KPI row. |
| **App Notes** | Stabilized = first 12 ops months per default NOI basis. |
| **Excel Formula** | `=IFERROR(s_combined_noi/s_su_uses_total,"")` |
| **Excel Notes** | Both operands are scenario-level named cells; LP edits to revenue/OpEx (through NOI) or Use-line amounts (through Total Uses) re-derive YoC inside the workbook. |
| **Refs** | [NOI](#noi), [Total Uses](#total-uses), [s_combined_noi](#noi), [s_su_uses_total](#total-uses), [s_yield_on_cost](#yield-on-cost) |

#### F.1.2 Valuation

##### Cap Spread

| Field | Value |
|---|---|
| **Definition** | Yield on Cost − Going-In Cap Rate. Positive = yield premium (creating value above market cap); negative = paying above-market cap. |
| **Named Range** | `s_cap_spread` |
| **App Calc/Use** | `app/exporters/investor_export.py` Property Valuation block; engine still computes raw value to drive the "Yield premium / discount" hint text. |
| **App Notes** | Hint text gated on `cap_spread > 0`. |
| **Excel Formula** | `=IFERROR(s_yield_on_cost-s_going_in_cap_rate,"")` |
| **Excel Notes** | Both operands are decimal fractions (e.g. 0.085 for 8.5%), so subtraction yields the spread directly. |
| **Refs** | [Yield on Cost](#yield-on-cost), [Going-In Cap Rate](#going-in-cap-rate), [s_yield_on_cost](#yield-on-cost), [s_going_in_cap_rate](#going-in-cap-rate), [s_cap_spread](#cap-spread) |

##### Exit Cap Value

| Field | Value |
|---|---|
| **Definition** | Market value at exit = Exit-Year NOI ÷ Exit Cap Rate. Reconciles against DCF NPV. |
| **Named Range** | `s_direct_cap_value` |
| **App Calc/Use** | `app/exporters/investor_export.py` Property Valuation block; engine still computes for hint text ("Market value at exit ({pct}% cap, Y{n} NOI)"). |
| **App Notes** | Exit year = `min(max(annual_periods), 10)`. |
| **Excel Formula** | `=IFERROR(s_exit_year_noi/s_exit_cap_rate,"")` |
| **Excel Notes** | `s_exit_year_noi` pointer = last column of UW Pro Forma NOI row, so edits to NOI growth chain feed through. |
| **Refs** | [NOI](#noi), [Exit Cap Rate](#exit-cap-rate), [s_exit_year_noi](#noi), [s_exit_cap_rate](#exit-cap-rate), [s_direct_cap_value](#exit-cap-value) |

##### Going-In Cap Value

| Field | Value |
|---|---|
| **Definition** | Market value at acquisition = stabilized NOI ÷ Going-In Cap Rate. |
| **Named Range** | `s_going_in_cap_value` |
| **App Calc/Use** | `app/exporters/investor_export.py` Property Valuation block; engine still computes for hint text. |
| **App Notes** | Uses stabilized (Y1) NOI, not exit-year. |
| **Excel Formula** | `=IFERROR(s_combined_noi/s_going_in_cap_rate,"")` |
| **Excel Notes** | LP edits to NOI (revenue / OpEx) and Going-In Cap input both flow through. |
| **Refs** | [NOI](#noi), [Going-In Cap Rate](#going-in-cap-rate), [s_combined_noi](#noi), [s_going_in_cap_rate](#going-in-cap-rate), [s_going_in_cap_value](#going-in-cap-value) |

#### F.1.3 Income / Operating

##### Asset Mgmt Fee

| Field | Value |
|---|---|
| **Definition** | Annual asset management fee charged to the scenario; modeled as a % of EGI. |
| **Named Range** | `s_asset_mgmt_fee` (the rate input on Assumptions) |
| **App Calc/Use** | `app/engines/cashflow.py` applies the fee as a monthly OpEx-adjacent line, debiting EGI. Pro Forma annual row aggregates monthly outlay. |
| **App Notes** | Stored as decimal fraction (0.03 = 3%). |
| **Excel Formula** | `=IFERROR(-{col}{egi_row}*s_asset_mgmt_fee,0)` |
| **Excel Notes** | One formula per year column; `{col}{egi_row}` resolves to the same column on the [EGI](#egi) row. Negative sign — outflow. |
| **Refs** | [EGI](#egi), [s_asset_mgmt_fee](#asset-mgmt-fee) |

##### Net Cash Flow (Pro Forma)

| Field | Value |
|---|---|
| **Definition** | NOI − Debt Service for the year. The "net" line before equity distributions. |
| **Named Range** | (per-year cell; not separately named) |
| **App Calc/Use** | `app/engines/cashflow.py` computes monthly NCF in `_compute_period`; annual aggregate emitted via `_DERIVED_FORMULA_FIELDS["net_cash_flow"] = ("+noi", "-debt_service")`. |
| **App Notes** | Excludes capital events (sale proceeds, refi) — those land on the Levered Cash Flow row instead. |
| **Excel Formula** | `={col}{noi_row}-{col}{ds_row}` |
| **Excel Notes** | Per-year derived formula, generated by `_DERIVED_FORMULA_FIELDS` in `_build_uw_proforma`. Operand rows guaranteed written first by row-order. |
| **Refs** | [NOI](#noi), [Debt Service](#debt-service) |

##### OpEx Y1 Sum (Block G chain seed)

| Field | Value |
|---|---|
| **Definition** | Pro Forma Y1 Operating Expenses = SUM of every `s_opex_<slug>_annual` cell on Assumptions Block G. LP edits to any OpEx line's annual amount ripple to Y1, then forward via the Y2+ growth chain. |
| **Named Range** | (cell-only — no defined name; the Pro Forma Y1 cell carries the formula) |
| **App Calc/Use** | `_build_uw_proforma._opex_y1_formula()` enumerates `_all_opex_slugs(ctx).values()` and emits `=SUM(s_opex_<s1>_annual, s_opex_<s2>_annual, …)`. |
| **App Notes** | Replaces the prior engine-value seed for Y1. Y0 still keeps engine value because construction-phase OpEx differs from stabilized inputs. |
| **Excel Formula** | `=SUM(s_opex_1_annual,s_opex_2_annual,…)` |
| **Excel Notes** | One ref per `OperatingExpenseLine` record across all projects, slugs from `_all_opex_slugs`. When no OpEx records exist the cell falls back to the engine value. |
| **Refs** | [OpEx Annual](#opex-annual), [OpEx Growth Chain (Y2+)](#opex-growth-chain-y2), [s_opex_n_annual](#opex-annual) |

##### Revenue Per-Stream Breakout (Pro Forma transparency block)

| Field | Value |
|---|---|
| **Definition** | One indented row per `IncomeStream` rendered directly below the Pro Forma's Gross Revenue total, exposing each stream's annual ramp so the LP can trace any single revenue line back to its Assumptions Block F input. Symmetric to the OpEx per-line breakout — total row left unchanged. |
| **Named Range** | (cell-only — breakout rows are read-only references, no defined names) |
| **App Calc/Use** | `_build_uw_proforma` walks `_all_revenue_streams_ordered(ctx)` after writing the Gross Revenue total row and emits one breakout per stream using the slug from `_all_revenue_slugs(ctx)`. |
| **App Notes** | Y0 left blank (closing; no operations). Stabilized Y1 = the stream's `s_rev_<slug>_y1_monthly` cell × 12, grown at its own rate to the project's first stabilized month, as the engine earns it. Y2+ = prior-year breakout cell × (1 + per-stream `s_rev_<slug>_escalation_pct`), so rent-controlled and market-rate units can ramp at their own rates rather than the sheet-wide `s_revenue_growth_rate`. |
| **Excel Formula** | Y1 = `=s_rev_<slug>_y1_monthly*12*(1+s_rev_<slug>_escalation_pct)^(MAX(p<n>_pf_stab_month-1,0)/12)`; Y2+ = `={col-1}{row}*(1+s_rev_<slug>_escalation_pct)` |
| **Excel Notes** | Labels start with the ``   •`` indent marker; hint font (italic, muted color) reinforces "transparency, not a primary KPI". Mirror of the OpEx Per-Line Breakout entry below. |
| **Refs** | [Revenue Y1 Sum (Block F chain seed)](#revenue-y1-sum-block-f-chain-seed), [OpEx Per-Line Breakout (Pro Forma transparency block)](#opex-per-line-breakout-pro-forma-transparency-block) |

##### OpEx Per-Line Breakout (Pro Forma transparency block)

| Field | Value |
|---|---|
| **Definition** | One indented row per `OperatingExpenseLine` rendered directly below the Pro Forma's Operating Expenses total, exposing each line's annual ramp so the LP can trace any single expense back to its Assumptions Block G input. The total row is left unchanged — these are pure transparency rows, not summed back into anything downstream. |
| **Named Range** | (cell-only — breakout rows are read-only references, no defined names) |
| **App Calc/Use** | `_build_uw_proforma` walks `_all_opex_lines_ordered(ctx)` after writing the OpEx total row and emits one breakout per line using the slug from `_all_opex_slugs(ctx)`. |
| **App Notes** | Y0 left blank (closing; no operations). Stabilized Y1 = the line's `s_opex_<slug>_annual` cell grown at its own rate to the project's first stabilized month, as the engine charges it. Y2+ = prior-year breakout cell × (1 + per-line `s_opex_<slug>_escalation_pct`), so heterogeneous escalation rates render correctly — each line ramps at its own rate rather than the sheet-wide `s_opex_growth_rate`. |
| **Excel Formula** | Y1 = `=s_opex_<slug>_annual*(1+s_opex_<slug>_escalation_pct)^(MAX(p<n>_pf_stab_month-1,0)/12)`; Y2+ = `={col-1}{row}*(1+s_opex_<slug>_escalation_pct)` |
| **Excel Notes** | Labels start with the ``   •`` indent marker so the LP visually parses them as a sub-list of the Operating Expenses total. Hint font (italic, muted color) reinforces "transparency, not a primary KPI". |
| **Refs** | [OpEx Y1 Sum (Block G chain seed)](#opex-y1-sum-block-g-chain-seed), [OpEx Annual](#opex-annual) |

##### Percent-of-Income Expense Rows and the NOI Check (Pro Forma, FOLLOWUPS 280)

| Field | Value |
|---|---|
| **Definition** | An expense line charged on income (`per_type = "pct_egi"`) is the percent times that year's EGI, Y1 on; with several projects, each takes its share of EGI by its revenue rows. Deals still carrying the hidden `mgmt_fee_pct` show it as "Property Management (% of income, deal setting)"; deals still carrying the older `property_tax_annual`, `insurance_annual` or `opex_per_unit_annual` settings show each as its own row ("Property Tax (deal setting)", "Insurance (deal setting)", "Cost per Unit (deal setting, per unit per year)", the last on the stabilized unit count), grown at the deal's OpEx growth rate to each year's priced month, as the engine charges them, growth starting after month 1 (FOLLOWUPS 19 d; FOLLOWUPS 324 ruling 4). Negative lines (an OpEx Gap Adjustment) are included; in typed-NOI mode no expense line is, as in the engine. Below OER, "NOI in the app" gives the engine's NOI and "Check: sheet matches the app" reads OK or CHECK. |
| **Named Range** | `s_opex_<slug>_pct`, `s_opex_deal_mgmt_p<n>_pct`, `s_opex_deal_{tax,ins}_p<n>_annual`, `s_opex_deal_unit_p<n>_per_unit` / `_units`, `s_opex_deal_{tax,ins,unit}_p<n>_escalation_pct` (Assumptions Block G) |
| **App Calc/Use** | `_share_of_income`, `_hidden_management_rows`, `_deal_opex_settings` / `_deal_setting_rows`, `_write_noi_check`. |
| **App Notes** | "NOI in the app" is on the sheet's stabilized-year basis (each year's priced month × 12; Stabilized Y1 = the app's Stabilized NOI), so on an untouched sheet the two agree to rounding. The check runs only in years every project is still stabilized in that month, within 3% (the slack covers effects the formulas cannot see, e.g. an affordable exemption on a legacy tax setting). |
| **Excel Formula** | `=s_opex_<slug>_pct*{EGI}`; `=s_opex_deal_tax_p<n>_annual*(1+s_opex_deal_tax_p<n>_escalation_pct)^(MAX(p<n>_pf_stab_month-1,0)/12+{year-1})`; `=IF(ABS({NOI}-{app})<=0.03*ABS({app}),"OK","CHECK")` |
| **Refs** | [OpEx Annual](#opex-annual), `s_opex_<slug>_pct` (its own Assumptions input), `s_opex_deal_tax_p<n>_annual` / `_escalation_pct` (the deal-setting inputs in Block G) |

##### Stabilized Year Basis (Underwriting Pro Forma, Steph 2026-12-21)

| Field | Value |
|---|---|
| **Definition** | Every Underwriting Pro Forma line is a normal stabilized full year on one basis: column Y0 is the closing (no operations), "Stabilized Y1" the first stabilized year, priced as the engine prices Stabilized NOI (its first stabilized month × 12, rent and costs already grown to that month), and each later column one year on. Stabilized Y1 NOI is the app's Stabilized NOI. The columns run through each project's stabilized and sale months (the last is the year after the sale, the year an exit price is set on), at most 10. |
| **Named Range** | `p<n>_pf_stab_month` (each project's first stabilized month, months after close), `s_pf_stab_month` (the latest of them), `s_pf_vacancy_pct` (vacancy plus any bad debt and concessions, as the engine's stabilized share of gross) — the "Stabilized year basis" block under the NOI check. |
| **App Calc/Use** | `_stabilized_periods`, `_stab_year_period`, `_stabilized_annual`, `_stabilized_line_items_by_category`, `_write_stabilized_basis` in `app/exporters/investor_export.py`. |
| **App Notes** | Revenue and expense lines are formulas grown to the stabilized month (see the per-stream / per-line breakout entries). Vacancy Loss = −Gross × `s_pf_vacancy_pct` ("Vacancy & Credit Loss" when the deal has bad debt or concessions). CapEx Reserve, a typed-in NOI, debt service without loan formulas, the affordable rows and the Revenue / OpEx breakout tables are the engine's priced month × 12. Debt service formulas gate each loan on stabilized year Y ending `12×Y + s_pf_stab_month` months after close. A project that never stabilizes is priced on its last month, as the engine does. Before 12-21 revenue and expenses were a full year but vacancy and reserves the engine's calendar year, so a construction-year deal showed full rent with almost no vacancy. The Pro Forma profile's sheets and the per-project sheets stay on calendar years. |
| **Excel Formula** | Vacancy: `=-{col}{gross}*s_pf_vacancy_pct`; Debt Service Y: `=IF(s_loan_i_term_months>=(12Y+s_pf_stab_month),s_loan_i_annual_pi,0)+…` |
| **Refs** | [Percent-of-Income Expense Rows and the NOI Check (Pro Forma, FOLLOWUPS 280)](#percent-of-income-expense-rows-and-the-noi-check-pro-forma-followups-280), [Revenue Per-Stream Breakout (Pro Forma transparency block)](#revenue-per-stream-breakout-pro-forma-transparency-block) |

##### Affordable Units Adjustment Rows (Pro Forma, FOLLOWUPS 273)

| Field | Value |
|---|---|
| **Definition** | When a project's affordable toggle is on (§5.4), the engine caps the affordable units' rent, removes the exempt share of property tax and books the RAMP water/sewer credit, from the exemption start (often mid-hold). The Pro Forma's revenue and OpEx rows grow from the Assumptions Y1 inputs and cannot see that, so three labelled engine-value rows carry it in, per year: "Less: Affordable Rent Caps (NPLTE)", "Less: Property Tax Exemption (NPLTE)", "Less: RAMP Water/Sewer Credit". |
| **Named Range** | (cell-only — no defined names) |
| **App Calc/Use** | `_affordable_adjustments_annual` sums the line items by year (`_period_to_year`; on the Underwriting Pro Forma by stabilized year, each year's priced month × 12): rent caps = −(`adjustments.affordable.net_rent_given_up` + `rent_given_up` × vacancy share), tax = −`adjustments.tax_exempt_amount`, RAMP = the "RAMP Water/Sewer Credit" expense line (negative). Rows appear only when a year is nonzero, so a deal without the feature gets an unchanged sheet. |
| **App Notes** | The rent-cap row is the rent given up *before* vacancy (the Vacancy Loss row already reads the engine's vacancy on the capped rent) and after bad debt and concessions (which the Pro Forma does not show), so the sheet's EGI and NOI move by exactly the engine's change. The legacy `OperationalInputs.property_tax_annual` scalar is not on the Pro Forma, so its exemption is not either. |
| **Excel Formula** | Underwriting Pro Forma: the rows sit inside the bullet ranges, so Gross Revenue / Operating Expenses stay `=SUM(...)`. Pro Forma profile: "Gross Revenue (before affordable rent caps)" and "Operating Expenses (before tax exemption)" carry Y0/Y1 engine values with the effect added back and the usual growth chain from Y2; the totals become `={col}{before}+{col}{adjustment}…`. EGI / NOI formulas are unchanged. |
| **Excel Notes** | The Unit Mix sheet adds an "Affordable (tax exemption)" column (each type's verdict) and an "Affordable units — property tax exemption" notes block per project, whether or not the toggle is on. |
| **Refs** | [OpEx Per-Line Breakout (Pro Forma transparency block)](#opex-per-line-breakout-pro-forma-transparency-block), [Revenue Per-Stream Breakout (Pro Forma transparency block)](#revenue-per-stream-breakout-pro-forma-transparency-block) |

##### OpEx Growth Chain (Y2+)

| Field | Value |
|---|---|
| **Definition** | Operating expenses for Year N = Year N−1 × (1 + OpEx growth rate). |
| **Named Range** | `s_opex_growth_rate` |
| **App Calc/Use** | `app/engines/cashflow.py` applies escalation factor to monthly OpEx lines based on each line's `escalation_rate_pct`; Pro Forma annual row aggregates. |
| **App Notes** | Engine supports per-line escalation rates; Excel chain uses one scenario-wide growth rate as a simplification. Y0 keeps engine value as seed; Y1 is now formula-driven via [OpEx Y1 Sum (Block G chain seed)](#opex-y1-sum-block-g-chain-seed). |
| **Excel Formula** | `={col-1}{exp_row}*(1+s_opex_growth_rate)` |
| **Excel Notes** | Diverges from engine when expense lines have heterogeneous escalation rates. Same chain feeds CapEx Reserve row. |
| **Refs** | [s_opex_growth_rate](#opex-growth-chain-y2), [OpEx Y1 Sum (Block G chain seed)](#opex-y1-sum-block-g-chain-seed) |

##### Revenue Y1 Sum (Block F chain seed)

| Field | Value |
|---|---|
| **Definition** | Pro Forma Y1 Gross Revenue = SUM of every `s_rev_<slug>_y1_monthly` cell on Assumptions Block F, annualized × 12. LP edits to a stream's unit count / rent / occupancy on Assumptions ripple to Y1, then forward via the Y2+ growth chain. |
| **Named Range** | (cell-only — no defined name; the Pro Forma Y1 cell carries the formula) |
| **App Calc/Use** | `_build_uw_proforma._gross_revenue_y1_formula()` enumerates `_all_revenue_slugs(ctx).values()` and emits `=SUM(s_rev_<s1>_y1_monthly, …)*12`. |
| **App Notes** | Replaces the prior engine-value seed for Y1. Y0 still keeps engine value because construction-phase revenue is governed by lease-up ramp / pre-stabilized engine math, not the stabilized Y1 inputs. |
| **Excel Formula** | `=SUM(s_rev_1_y1_monthly,s_rev_2_y1_monthly,…)*12` |
| **Excel Notes** | Annualization wraps the whole SUM via the outer `*12` (each stream's `y1_monthly` cell already reflects unit count × rent × occupancy via Block F's IFERROR formula). |
| **Refs** | [Stream Y1 Monthly](#stream-y1-monthly), [Revenue Growth Chain (Y2+)](#revenue-growth-chain-y2), [s_rev_n_y1_monthly](#stream-y1-monthly) |

##### Revenue Growth Chain (Y2+)

| Field | Value |
|---|---|
| **Definition** | Gross revenue for Year N = Year N−1 × (1 + revenue growth rate). |
| **Named Range** | `s_revenue_growth_rate` |
| **App Calc/Use** | `app/engines/cashflow.py` applies per-stream escalation rates to monthly revenue; Pro Forma annual row aggregates to year totals. |
| **App Notes** | Engine default uses per-stream `escalation_rate_pct`; Excel chain collapses to a scenario-wide growth rate seeded by unit-count-weighted mean of stream escalations (`_revenue_growth_default`). Y0 keeps engine value as seed; Y1 is now formula-driven via [Revenue Y1 Sum (Block F chain seed)](#revenue-y1-sum-block-f-chain-seed). |
| **Excel Formula** | `={col-1}{rev_row}*(1+s_revenue_growth_rate)` |
| **Excel Notes** | Chain compounds Y2+. Diverges from engine for streams with non-default escalation. |
| **Refs** | [s_revenue_growth_rate](#revenue-growth-chain-y2) |

#### F.1.4 Debt

##### Amort Annual Payment (per year)

| Field | Value |
|---|---|
| **Definition** | Total P&I outlay for the year on the perm-loan amortization table. |
| **Named Range** | (per-cell, not named) |
| **App Calc/Use** | Pre-formula: engine computed via `_monthly_pmt × 12`. Now formula-only. |
| **App Notes** | During IO window: equals interest only (no principal reduction). |
| **Excel Formula** | `=IF($G${perm_row}>={end_period}, $C${perm_row}*$D${perm_row}, IFERROR(-PMT($D${perm_row}/12,$F${perm_row}*12,$C${perm_row})*12,0))` |
| **Excel Notes** | References Loan Summary cells: C=principal, D=rate, F=amort yrs, G=IO months. IO branch fires when IO months cover the year-end month. |
| **Refs** | [Loan Summary](#loan-summary) |

##### Amort Beginning Balance

| Field | Value |
|---|---|
| **Definition** | Loan balance at start of year on the perm-loan amortization table. |
| **Named Range** | (per-cell, not named) |
| **App Calc/Use** | Pre-formula: engine computed via `_balloon_balance`. Now formula-only. |
| **App Notes** | Year 1 pulls principal; Year N reads prior year's End Balance. |
| **Excel Formula** | Y1: `=$C${perm_row}` (absolute principal ref); Y2+: `=F{prev_row}` (prior End Balance) |
| **Excel Notes** | Chain breaks if amort table is reordered; relative refs intentional. |
| **Refs** | [Loan Summary](#loan-summary) |

##### Amort Ending Balance

| Field | Value |
|---|---|
| **Definition** | Loan balance at end of year = Beginning Balance − Principal Paid. |
| **Named Range** | (per-cell, not named) |
| **App Calc/Use** | Pre-formula: engine `_balloon_balance(end-of-year)`. Now formula-only derivation. |
| **App Notes** | Should reach 0 at amort-term-end year (sweep enforced naturally by CUMPRINC chain). |
| **Excel Formula** | `=B{cur_row}-E{cur_row}` |
| **Excel Notes** | Pure cell arithmetic; no named-range refs. |
| **Refs** | (none) |

##### Amort Interest (per year)

| Field | Value |
|---|---|
| **Definition** | Interest portion of the year's debt service on the perm-loan amortization table. |
| **Named Range** | (per-cell, not named) |
| **App Calc/Use** | Pre-formula: engine computed via average-balance approximation (`(beg + end) / 2 × rate × 12`). Now formula uses Excel's `CUMIPMT`. |
| **App Notes** | Engine average-balance was display-only; period-level cashflow uses `period_interest_months` with actual day-count. |
| **Excel Formula** | `=IF($G${perm_row}>={end_period}, $C${perm_row}*$D${perm_row}, IFERROR(-CUMIPMT($D${perm_row}/12,$F${perm_row}*12,$C${perm_row},{start_period},{end_period},0),0))` |
| **Excel Notes** | CUMIPMT returns negative under Excel sign convention; negated. IO branch: interest = principal × rate. |
| **Refs** | [Loan Summary](#loan-summary) |

##### Amort Principal (per year)

| Field | Value |
|---|---|
| **Definition** | Principal portion of the year's debt service = Annual Payment − Interest. |
| **Named Range** | (per-cell, not named) |
| **App Calc/Use** | Pre-formula: engine derived from `_balloon_balance` deltas. Now formula-only. |
| **App Notes** | Zero during IO window. |
| **Excel Formula** | `=C{cur_row}-D{cur_row}` |
| **Excel Notes** | Pure cell arithmetic; no named-range refs. Equivalent to `CUMPRINC` but cheaper as a derivation from already-computed neighbors. |
| **Refs** | (none) |

##### Annual P&I (pi loans, Loan Summary)

| Field | Value |
|---|---|
| **Definition** | Annual principal + interest payment for an amortizing (`carry_type == "pi"`) loan. |
| **Named Range** | `s_loan_{n}_annual_pi` (one per pi loan, n = 1-based index) |
| **App Calc/Use** | `app/engines/cashflow.py` `_monthly_pmt(...)*12` for engine-side aggregation. |
| **App Notes** | Other carry types (`io_only`, `interest_reserve`, `capitalized_interest`) leave this cell at engine value (or em-dash) — formula path skipped because annual outlay isn't a simple PMT. |
| **Excel Formula** | `=IFERROR(PMT(D{r}/12,F{r}*12,-C{r})*12,0)` |
| **Excel Notes** | References Loan Summary cells: C=principal, D=rate (fraction), F=amort yrs. Negative principal flips PMT sign so result is positive annual payment. |
| **Refs** | [Loan Summary](#loan-summary), [s_loan_n_annual_pi](#annual-pi-pi-loans-loan-summary) |

##### Debt Service (Pro Forma per year)

| Field | Value |
|---|---|
| **Definition** | Total debt service for the year, summed across all PMT-eligible loans active in that year. |
| **Named Range** | (per-cell on the Debt Service row; not separately named) |
| **App Calc/Use** | `app/engines/cashflow.py` sums period-level interest + principal across all debt modules per loan's active window (`_loan_pre_op_months`). |
| **App Notes** | Engine respects per-loan `active_phase_start/end`. Excel formula gates by both `term_months` (hold end) and, when registered, `perm_origination_month` (start of operations) — closes the prior Y1 overstatement for construction-to-perm stacks. Loans with no registered perm cell (pure-acquisition scenarios, loans funding only ineligible projects) keep the legacy term-only gate. Single-project value_add / new-construction scenarios get the perm-gated form since Block E on Assumptions emits `p1_perm_origination_month`. |
| **Excel Formula** | `=IF(AND(s_loan_1_term_months>={y*12},{y*12}>=s_loan_1_perm_origination_month),s_loan_1_annual_pi,0)+IF(s_loan_2_term_months>={y*12},s_loan_2_annual_pi,0)+…` (per-loan: `AND(...)` form when the loan has a registered perm cell, legacy term-only form otherwise) |
| **Excel Notes** | Per-year formula, threshold scales with the column's year. Y0 keeps engine value (construction-phase DS differs from stabilized PMT). |
| **Refs** | [Loan Summary](#loan-summary), [Annual P&I](#annual-pi-pi-loans-loan-summary), [Loan Perm Origination Month](#loan-perm-origination-month), [s_loan_n_term_months](#loan-summary), [s_loan_n_annual_pi](#annual-pi-pi-loans-loan-summary), [s_loan_n_perm_origination_month](#loan-perm-origination-month) |

##### Loan Summary

| Field | Value |
|---|---|
| **Definition** | Per-loan reference row on the Debt Schedule. Columns: Label, Funder, Principal (C), Rate (D), Term-months (E), Amort-yrs (F), IO-months (G), Carry, Day-Count, Annual P&I, Balloon. |
| **Named Range** | `s_loan_{n}_principal`, `s_loan_{n}_rate`, `s_loan_{n}_term_months`, `s_loan_{n}_annual_pi`, `s_loan_{n}_balloon` (one set per debt module) |
| **App Calc/Use** | `app/exporters/investor_export.py:_build_debt_schedule` enumerates debt modules, writes one row per loan, registers per-cell named ranges so downstream formulas can ref them. |
| **App Notes** | Index `n` is 1-based and matches enumeration order — same order used by `_pmt_loan_indices` for Pro Forma DS SUM. |
| **Excel Formula** | (input cells, not formulas) |
| **Excel Notes** | Annual P&I cell on this row IS a formula for `pi`-carry loans — see [Annual P&I](#annual-pi-pi-loans-loan-summary). |
| **Refs** | [Annual P&I](#annual-pi-pi-loans-loan-summary), [s_loan_n_principal](#loan-summary), [s_loan_n_rate](#loan-summary), [s_loan_n_term_months](#loan-summary), [s_loan_n_annual_pi](#annual-pi-pi-loans-loan-summary), [s_loan_n_balloon](#loan-summary) |

#### F.1.5 Cover sheet

##### Cover Hero — Cap Rate

| Field | Value |
|---|---|
| **Definition** | Top-of-Cover snapshot of yield on cost. |
| **Named Range** | (cell on Cover; not separately named) |
| **App Calc/Use** | Cross-sheet ref to [Yield on Cost](#yield-on-cost) named range. |
| **App Notes** | Cover renders before UW sheets; formula evaluation defers to Excel calc engine. |
| **Excel Formula** | `=s_combined_noi/s_su_uses_total` |
| **Excel Notes** | Same operands as YoC but unwrapped IFERROR — assumes the UW Summary already validates non-zero denominator. |
| **Refs** | [NOI](#noi), [Total Uses](#total-uses), [Yield on Cost](#yield-on-cost), [s_combined_noi](#noi), [s_su_uses_total](#total-uses) |

##### Cover Hero — IRR

| Field | Value |
|---|---|
| **Definition** | Top-of-Cover snapshot of Combined Levered IRR. |
| **Named Range** | (cell on Cover; not separately named) |
| **App Calc/Use** | Cross-sheet ref to [Combined Levered IRR](#combined-levered-irr) named range. |
| **App Notes** | Only emitted when profile renders UW Summary (so the named range exists). |
| **Excel Formula** | `=s_combined_irr` |
| **Excel Notes** | Pure cross-sheet ref. |
| **Refs** | [Combined Levered IRR](#combined-levered-irr), [s_combined_irr](#combined-levered-irr) |

##### Cover Hero — NOI

| Field | Value |
|---|---|
| **Definition** | Top-of-Cover snapshot of stabilized NOI. |
| **Named Range** | (cell on Cover; not separately named) |
| **App Calc/Use** | Cross-sheet ref to [NOI](#noi) named range. |
| **App Notes** | Same gating as Cap Rate / IRR hero cells. |
| **Excel Formula** | `=s_combined_noi` |
| **Excel Notes** | Pure cross-sheet ref. |
| **Refs** | [NOI](#noi), [s_combined_noi](#noi) |

#### F.1.6 Engine-driven inputs + aggregates

These data points have a named cell on the workbook (so Excel formulas can reference them) but their *primary* computation lives in the engine. The cell value is an engine write, not a formula.

##### Debt Service

| Field | Value |
|---|---|
| **Definition** | Total interest + principal outlay per period across all active debt modules. |
| **Named Range** | (annual aggregate row on Underwriting Cash Flow; not separately named — referenced positionally) |
| **App Calc/Use** | `app/engines/cashflow.py` sums `period_interest_months` + principal amortization per loan's active window; aggregated to annual columns in `app/exporters/investor_export.py:_build_uw_cashflow`. |
| **App Notes** | Per-loan `active_phase_start/end` controls which periods contribute. Construction-phase debt service differs from stabilized PMT — see [Annual P&I](#annual-pi-pi-loans-loan-summary). |
| **Excel Formula** | `—` (engine-written value; the Pro Forma version is [Debt Service (Pro Forma per year)](#debt-service-pro-forma-per-year), which IS a formula) |
| **Excel Notes** | Annual aggregate over monthly periods loses sub-month precision. |
| **Refs** | [Annual P&I](#annual-pi-pi-loans-loan-summary), [Debt Service (Pro Forma per year)](#debt-service-pro-forma-per-year) |

##### EGI

| Field | Value |
|---|---|
| **Definition** | Effective Gross Income = Gross Revenue × (1 − vacancy). Pre-OpEx, post-vacancy income. |
| **Named Range** | (per-year cell on Pro Forma row; not separately named) |
| **App Calc/Use** | `app/engines/cashflow.py:_compute_period` applies stream-level vacancy + occupancy ramp to monthly Gross Revenue; annual EGI on the Pro Forma is the year-sum. |
| **App Notes** | Vacancy is `1 − occupancy_pct`; occupancy uses a lease-up curve during the lease-up phase, snaps to stabilized after. |
| **Excel Formula** | `—` (engine-written annual value) |
| **Excel Notes** | Referenced positionally by the [Asset Mgmt Fee](#asset-mgmt-fee) formula (`{col}{egi_row}`). If the EGI row moves rows, the Asset Mgmt Fee `{egi_row}` placeholder needs to be re-resolved during emit. |
| **Refs** | [Asset Mgmt Fee](#asset-mgmt-fee) |

##### Exit Cap Rate

| Field | Value |
|---|---|
| **Definition** | Discount rate applied to exit-year NOI to derive sale-time market value. Driver of terminal value in DCF / waterfall. |
| **Named Range** | `s_exit_cap_rate` |
| **App Calc/Use** | User-editable cell on Assumptions Block A; default from `Scenario.exit_cap_rate_pct` or org default. `_pct_value` converts the stored whole-percent (e.g. 6.5) to a decimal fraction (0.065). |
| **App Notes** | Stored as decimal fraction in the named cell; **not** as whole-number percent. Formulas dividing by this cell get correct value directly. |
| **Excel Formula** | (input cell, no formula) |
| **Excel Notes** | LP-editable; edits flow through to [Exit Cap Value](#exit-cap-value). Format is PCT (renders as percent but stored as fraction). |
| **Refs** | [Exit Cap Value](#exit-cap-value), [s_exit_cap_rate](#exit-cap-rate) |

##### Going-In Cap Rate

| Field | Value |
|---|---|
| **Definition** | Capitalization rate at acquisition; used to derive market value from stabilized NOI. |
| **Named Range** | `s_going_in_cap_rate` |
| **App Calc/Use** | User-editable cell on Assumptions Block A; default from `Scenario.going_in_cap_rate_pct` or org default. `_pct_value` divides by 100 to store as fraction. |
| **App Notes** | Stored as decimal fraction; same convention as [Exit Cap Rate](#exit-cap-rate). |
| **Excel Formula** | (input cell, no formula) |
| **Excel Notes** | LP-editable; edits flow through to [Going-In Cap Value](#going-in-cap-value) and [Cap Spread](#cap-spread). |
| **Refs** | [Going-In Cap Value](#going-in-cap-value), [Cap Spread](#cap-spread), [Exit Cap Rate](#exit-cap-rate), [s_going_in_cap_rate](#going-in-cap-rate) |

##### Levered Cash Flow

| Field | Value |
|---|---|
| **Definition** | Cash to and from equity per year: the equity series (§7.6) = NOI + Capital Events + Loan & Grant Draws + Loan Repayments (negative) − Debt Service. |
| **Named Range** | `r_uw_cf_levered` (annual row range on Underwriting Cash Flow) |
| **App Calc/Use** | `app/engines/underwriting_rollup.equity_by_period` (with its drawn / repaid parts) by year; `_build_uw_cashflow` writes the Levered row as a formula over NOI, Capital Events, `r_uw_cf_debt_proceeds`, `r_uw_cf_loan_repayments` and Debt Service, and registers `r_uw_cf_levered`. |
| **App Notes** | Includes capital events (sale proceeds, refi) and equity calls — distinct from [Net Cash Flow (Pro Forma)](#net-cash-flow-pro-forma) which excludes both. |
| **Excel Formula** | (annual row; per-cell engine-written) |
| **Excel Notes** | Consumed by [Combined Levered IRR](#combined-levered-irr) via `IRR()` and [Combined Equity Multiple](#combined-equity-multiple) via `SUMIF`. Annual aggregation loses sub-year equity-call/distribution timing — primary parity gap vs engine's monthly XIRR. |
| **Refs** | [NOI](#noi), [Debt Service](#debt-service), [Combined Levered IRR](#combined-levered-irr), [Combined Equity Multiple](#combined-equity-multiple), [Net Cash Flow (Pro Forma)](#net-cash-flow-pro-forma), [r_uw_cf_levered](#levered-cash-flow) |

##### NOI

| Field | Value |
|---|---|
| **Definition** | Net Operating Income = EGI − Operating Expenses. The fundamental income measure for cap-rate valuation. |
| **Named Range** | `s_combined_noi` (stabilized aggregate, scenario-level); `s_exit_year_noi` (last column of UW Pro Forma NOI row, used for terminal-value math). |
| **App Calc/Use** | `app/engines/cashflow.py:_compute_period` produces monthly NOI; `totals.noi_stabilized` aggregates the stabilized-window months. `_build_uw_summary` registers `s_combined_noi`. The UW Pro Forma NOI row is per-year aggregate; `s_exit_year_noi` points at its last column. |
| **App Notes** | Stabilized = first 12 months of the stabilized phase. Edits to revenue / OpEx flow through monthly engine → annual aggregate → named range. |
| **Excel Formula** | (engine-written value; consumed by formulas elsewhere) |
| **Excel Notes** | `s_combined_noi` is the Y1-stabilized number; `s_exit_year_noi` is Y_N where N = exit year. They differ when the OpEx/revenue growth chains compound. Formulas referencing the wrong one give materially wrong cap values. |
| **Refs** | [EGI](#egi), [Yield on Cost](#yield-on-cost), [Going-In Cap Value](#going-in-cap-value), [Exit Cap Value](#exit-cap-value), [Cover Hero — NOI](#cover-hero-noi), [s_combined_noi](#noi), [s_exit_year_noi](#noi) |

##### Total Uses

| Field | Value |
|---|---|
| **Definition** | Sum of all UseLine amounts in the scenario excluding the `exit` phase. The denominator of cost-basis metrics like Yield on Cost. |
| **Named Range** | `s_su_uses_total` |
| **App Calc/Use** | `app/exporters/investor_export.py:_build_su_sheet` aggregates `UseLine.amount` per cost category, then totals; the engine value `total_project_cost` in `OperationalOutputs` is the same number per project, summed across projects. |
| **App Notes** | Excludes `phase=exit` UseLines (selling costs, exit fees) — those are netted from sale proceeds, not part of acquisition basis. |
| **Excel Formula** | (engine-written value; consumed by formulas elsewhere) |
| **Excel Notes** | Consumed by [Yield on Cost](#yield-on-cost) and [Cover Hero — Cap Rate](#cover-hero-cap-rate). Edits to UseLines on the S&U sheet re-derive this via the sheet's own SUM formulas (S&U Use rows are formulas — see S&U documentation in the formula-conversion plan). |
| **Refs** | [Yield on Cost](#yield-on-cost), [Cover Hero — Cap Rate](#cover-hero-cap-rate), [s_su_uses_total](#total-uses) |

#### F.1.7 Underwriting metrics (engine-only, no Excel formula)

These are LP-facing metrics the engine computes for the Underwriting Summary / Investor Returns sheets but does not yet expose as formula-driven cells. Workbook cells hold the engine value; LP edits to upstream inputs do **not** propagate without re-running the Python engine.

##### Cash-on-Cash (Year 1)

| Field | Value |
|---|---|
| **Definition** | Year-1 cash distributions to equity ÷ equity contributed. |
| **Named Range** | `s_coc_year_one` |
| **App Calc/Use** | `app/exporters/investor_export.py:_coc_year_one` sums waterfall `cash_distributed` for periods 1–12 across equity modules; divides by total equity commitments. |
| **App Notes** | Returns `None` when committed equity is $0 (auto-funded deals); falls back to scenario `equity_required` × Y1 distributions as the denominator. |
| **Excel Formula** | Phase 4 KPI-tail conversion (2026-05-25): `=IFERROR(MAX(0,INDEX(r_uw_cf_levered,1,1))/s_equity_required, <engine_fallback>)`. `INDEX(...,1,1)` picks the first column of `r_uw_cf_levered` — which IS Y1 because `year_cols` on the Underwriting Cash Flow sheet starts at 1 (the Y0 acquisition stub is intentionally skipped on that sheet). `MAX(0, ...)` clamps the negative-Y1 case (equity call in year one) so a deal still ramping shows 0% CoC rather than a misleading negative. LP edits to NOI, debt service, or capital events on the Y1 column, or to Equity Required, ripple to CoC Y1 without re-running the engine. |
| **Excel Notes** | Engine sums per-period waterfall `cash_distributed` across periods 1–12 (monthly grain) for equity tiers only; Excel formula uses annual aggregated Levered CF (sum of all tier distributions). Same approximation envelope as the Combined EM / WEM formulas on this row group. IFERROR catches the zero-equity / unconfigured-waterfall degenerate cases by falling back to the engine value. |
| **Refs** | [Combined Equity Multiple](#combined-equity-multiple), [s_coc_year_one](#cash-on-cash-year-1) |

##### DCF NPV

| Field | Value |
|---|---|
| **Definition** | Net Present Value of levered cash flows at the configured hurdle rate. NPV > 0 = asset clears the hurdle; NPV < 0 = doesn't. |
| **Named Range** | `s_dcf_npv` |
| **App Calc/Use** | `app/exporters/investor_export.py:_npv_levered` discounts waterfall distributions and equity calls at `s_discount_rate`; subtracts initial equity contribution. |
| **App Notes** | Hint text gates on `npv_lev > 0` to show "Value created above hurdle" vs "Return below hurdle". |
| **Excel Formula** | `—` (engine value; could become `=IFERROR(NPV(s_discount_rate,r_uw_cf_levered),0)` but Excel `NPV` assumes period-1 start, not period-0; needs an explicit Y0 add-back. Deferred.) |
| **Excel Notes** | Excel `NPV` discounts from period 1, not period 0 — naive conversion would understate NPV by the discount on the Y0 equity call. Use `XNPV` with explicit dates for parity. |
| **Refs** | [Combined Levered IRR](#combined-levered-irr), [Levered Cash Flow](#levered-cash-flow), [s_dcf_npv](#dcf-npv) |

##### DSCR (Minimum, Stabilized)

| Field | Value |
|---|---|
| **Definition** | Debt Service Coverage Ratio = NOI ÷ Debt Service, minimum across all stabilized periods. Bank's primary debt-sizing constraint. |
| **Named Range** | (not yet exposed as a named cell) |
| **App Calc/Use** | `app/engines/underwriting.py:MetricsCalculator.calculate_dscr` takes per-period `dscr_for_period` from `CashFlowPeriod` (which is `noi / debt_service` per month), filters to stabilized periods, returns min + average. |
| **App Notes** | When `debt_sizing_mode == "dscr_capped"`, the auto-sizer uses Newton-Raphson (`app/engines/newton_solve.py:solve_principal_for_dscr`) to size the loan such that the minimum DSCR exactly meets the target. |
| **Excel Formula** | `—` (engine value only) |
| **Excel Notes** | Could be formulized as `MIN(NOI_row/DS_row)` over the operating-period columns once a per-period DSCR row is named. The Debt Schedule's [Notes block](#debt-service-pro-forma-per-year) calls out when DSCR-cap was binding so the LP doesn't miss that the loan didn't size to LTV/LTC. |
| **Refs** | [NOI](#noi), [Debt Service](#debt-service) |

##### LTC (Loan-to-Cost)

| Field | Value |
|---|---|
| **Definition** | Total debt principal ÷ Total Project Cost. Bank's cost-basis lending limit. |
| **Named Range** | (not yet exposed) |
| **App Calc/Use** | `app/engines/underwriting.py:MetricsCalculator.calculate_ltc` sums debt module principals, divides by `total_project_cost` from `OperationalOutputs`. |
| **App Notes** | Auto-sizer respects `max_ltc_pct` from each loan's source config (default 75% for senior debt, see `_DEFAULT_LOAN_COSTS` in `cashflow.py`). |
| **Excel Formula** | `—` (engine value only) |
| **Excel Notes** | Could be formulized as `=SUM(s_loan_*_principal)/s_su_uses_total` once `SUMPRODUCT` or per-loan addition is wired (similar pattern to [Debt Service (Pro Forma per year)](#debt-service-pro-forma-per-year)). Deferred. |
| **Refs** | [Total Uses](#total-uses), [Loan Summary](#loan-summary) |

##### Operating Reserve

| Field | Value |
|---|---|
| **Definition** | Cash held aside at stabilization to cover N months of OpEx + Debt Service. A bank covenant + LP risk buffer. |
| **Named Range** | `s_operating_reserve_months` (the input — months count), `s_operating_reserve_dollars` (the derived $ amount as a UseLine, formula-driven on S&U) |
| **App Calc/Use** | `app/engines/cashflow.py` sizes the UseLine as `max(OpEx_monthly, DS_monthly) × reserve_months`, where `DS_monthly` is the stabilized PI payment. The `max()` ensures the reserve floor covers whichever is larger — important when debt service exceeds operating expenses. |
| **App Notes** | Pre-funded at closing as a Use line. Not drawn down in the cashflow model (stabilized operations are cash-flow positive); functions as a stress buffer for unexpected vacancy or expense spikes. |
| **Excel Formula** | S&U "Operating Reserve" row: `=s_operating_reserve_months * MAX(s_y1_opex, s_pf_debt_service_y1) / 12`. Both named ranges exist in the export registry. |
| **Excel Notes** | Two related cells: input months (`s_operating_reserve_months`) and derived dollars (`s_operating_reserve_dollars`). Both LP-editable indirectly via the months input. |
| **Refs** | [Total Uses](#total-uses), [s_operating_reserve_months](#operating-reserve) |

##### Total Project Cost (TPC)

| Field | Value |
|---|---|
| **Definition** | Sum of all hard costs, soft costs, financing costs, and reserves needed to acquire + build + stabilize the project. Synonymous with Total Uses excluding exit-phase costs. |
| **Named Range** | Same as [Total Uses](#total-uses) at the scenario level (`s_su_uses_total`). |
| **App Calc/Use** | `app/engines/cashflow.py:_calculate_total_project_cost` sums all `CashFlowLineItem` amounts excluding the `exit` phase per project; engine emits as `OperationalOutputs.total_project_cost`. |
| **App Notes** | The auto-sizer's one-pass divisor fold-in (`_auto_size_debt_modules`) ensures closing-cost UseLines are included in TPC so Sources = Uses balance holds. |
| **Excel Formula** | `—` (engine value; identical to [Total Uses](#total-uses) in scenario aggregate) |
| **Excel Notes** | Per-project TPC is on each project's per-project sheet (when present); scenario TPC is on S&U via [Total Uses](#total-uses). |
| **Refs** | [Total Uses](#total-uses) |

##### Weighted Equity Multiple

| Field | Value |
|---|---|
| **Definition** | Risk-adjusted EM that incorporates the time value of money at the hurdle rate. `(Equity + NPV) / Equity`. Always ≥ 1.0 when NPV ≥ 0. |
| **Named Range** | `s_weighted_equity_multiple` |
| **App Calc/Use** | `app/exporters/investor_export.py:_weighted_em_calc` reads `_npv_levered` (DCF NPV) and divides by equity required. |
| **App Notes** | Returns `None` when `equity_required < $1`. Hurdle rate from `Scenario.discount_rate_pct` (default 8% or org default). |
| **Excel Formula** | Phase 4 KPI-tail conversion (2026-05-25): `=IFERROR(SUMPRODUCT((r_uw_cf_levered>0)*r_uw_cf_levered/(1+s_discount_rate)^(COLUMN(r_uw_cf_levered)-MIN(COLUMN(r_uw_cf_levered))))/s_equity_required, <engine_fallback>)`. Uses annual SUMPRODUCT discounting over the Underwriting Cash Flow levered row (net-to-equity after debt service) at the user-editable Block A discount rate. LP edits to the hurdle, to any revenue / OpEx / debt-service cell, or to the equity-required denominator all ripple to WEM without re-running the engine. |
| **Excel Notes** | Engine uses **monthly** periods with `t/12` exponent against **equity-tier-only** waterfall distributions; Excel formula uses **annual** periods and the **aggregate** levered CF (sum of all tier distributions per period). Same approximation envelope as the Combined Equity Multiple formula already shipped on this row group — typical parity ±0.1×, worst case ±0.3× when waterfall has meaningful non-equity tiers. IFERROR catches zero-equity / no-distributions degenerate cases by falling back to the engine value. |
| **Refs** | [Combined Equity Multiple](#combined-equity-multiple), [DCF NPV](#dcf-npv), [s_weighted_equity_multiple](#weighted-equity-multiple) |

#### F.1.8 Per-project phase plan (absolute month boundaries)

These cells expose each project's phase boundaries as 1-based absolute month indices. They are computed by `app/engines/phase_plan.py:build_project_phase_windows` (which wraps the engine's `_build_phase_plan` to fold cumulative durations into `(start_month, end_month)` pairs) and registered by `app/exporters/investor_export.py:_emit_phase_plan_block`. The cells are the foundation for formula-driven construction-to-perm origination gating — a permanent-debt formula can reference `p<n>_perm_origination_month` directly instead of re-walking the milestone trigger chain.

**Host sheet routing:**
- **Multi-project scenarios** — emitted on each `P{n} <Name>` per-project sheet inside `_build_project_sheet`.
- **Single-project scenarios** — the per-project sheet is suppressed (noise reduction since it would duplicate Underwriting Pro Forma), so the block is emitted on the Assumptions sheet under **Block E: Phase Plan (Per Project)**. Cell names are identical (`p1_*`) so downstream consumers like the Debt Schedule's C2P Status block and the Pro Forma Debt Service formula resolve unchanged in both layouts.

##### Phase Start Month

| Field | Value |
|---|---|
| **Definition** | Absolute, 1-based month index when a phase begins on a project's timeline. Acquisition is always month 1. |
| **Named Range** | `p<n>_phase_<phase>_start_month` (e.g. `p1_phase_construction_start_month`, `p1_phase_stabilized_start_month`) |
| **App Calc/Use** | `build_project_phase_windows` folds the cumulative sum of phase durations from `_build_phase_plan`. Phase membership rules (which phases apply to which project type) are unchanged — this only adds the absolute-month coordinate. |
| **App Notes** | Phase set varies by `Scenario.project_type` (new_construction adds pre_construction + construction; conversion adds pre_construction + conversion; value_add adds optional pre_construction + major_renovation; acquisition opt-in adds minor_renovation). Zero-duration phases are dropped so a downstream formula never indexes an empty range. |
| **Excel Formula** | (engine-written integer; consumed by formulas elsewhere) |
| **Excel Notes** | Registered on every workbook that has phase windows: per-project sheet for multi-project scenarios, Assumptions Block E for single-project scenarios. Skipped only for `profile == "proforma"` (engine-only path) or projects with no construction-side phase. |
| **Refs** | [Phase End Month](#phase-end-month), [Phase Duration Months](#phase-duration-months), [Perm Origination Month](#perm-origination-month) |

##### Phase End Month

| Field | Value |
|---|---|
| **Definition** | Last month of a phase, **inclusive** (1-based). A phase of `duration_months=3` starting at month 4 has `end_month=6`. |
| **Named Range** | `p<n>_phase_<phase>_end_month` (e.g. `p1_phase_construction_end_month`) |
| **App Calc/Use** | `build_project_phase_windows` computes `end_month = start_month + duration_months - 1`. |
| **App Notes** | The month *after* a phase ends is `end_month + 1`. That convention is used by `perm_origination_month` to compute the construction-to-perm switchover. |
| **Excel Formula** | (engine-written integer) |
| **Excel Notes** | Used by future construction-to-perm origination formulas — the perm loan's "active from" month equals the last construction-side phase's `end_month + 1`. |
| **Refs** | [Phase Start Month](#phase-start-month), [Perm Origination Month](#perm-origination-month) |

##### Phase Duration Months

| Field | Value |
|---|---|
| **Definition** | Length of a phase in months (positive integer). |
| **Named Range** | `p<n>_phase_<phase>_duration_months` |
| **App Calc/Use** | Equals `PhaseSpec.months` from `_build_phase_plan` — sourced from `OperationalInputs.construction_months` / `lease_up_months` / etc., with milestone-driven overrides via `_apply_milestone_phase_overrides`. |
| **App Notes** | Zero-duration windows are dropped before registration, so every registered duration is ≥ 1. |
| **Excel Formula** | (engine-written integer) |
| **Excel Notes** | Sum across all phases of a project equals [Total Horizon Months](#total-horizon-months). |
| **Refs** | [Phase Start Month](#phase-start-month), [Phase End Month](#phase-end-month) |

##### Perm Origination Month

| Field | Value |
|---|---|
| **Definition** | Absolute month a construction-to-perm loan would convert from its construction tranche to its permanent tranche. Defined as `end_month + 1` of the project's last construction-side phase. |
| **Named Range** | `p<n>_perm_origination_month` |
| **App Calc/Use** | `app/engines/phase_plan.py:perm_origination_month` scans the windows for the last phase whose `period_type` is in `(pre_construction, construction, conversion, major_renovation, minor_renovation)`. |
| **App Notes** | Returns `None` — and the named cell is omitted — for pure-hold projects (`project_type=acquisition` with no opt-in renovation). Perm origination is undefined when there's no construction-side phase. |
| **Excel Formula** | (engine-written integer when present) |
| **Excel Notes** | Future construction-to-perm formulas should reference this cell via `IFERROR(p<n>_perm_origination_month, …)` so pure-hold projects with no cell don't break. |
| **Refs** | [Phase End Month](#phase-end-month), [Annual P&I](#annual-pi-pi-loans-loan-summary), [Debt Service](#debt-service) |

##### Total Horizon Months

| Field | Value |
|---|---|
| **Definition** | Sum of all phase durations for a project — the full modeled timeline including exit month. |
| **Named Range** | `p<n>_total_horizon_months` |
| **App Calc/Use** | `app/engines/phase_plan.py:total_horizon_months` sums `PhaseWindow.duration_months` across the project's windows. Equals the last window's `end_month` (1-based inclusive). |
| **App Notes** | Independent of `Scenario.discount_rate_pct` — purely a timeline length. |
| **Excel Formula** | (engine-written integer) |
| **Excel Notes** | Distinct from `p<n>_timeline_months` (which is the engine's `OperationalOutputs.total_timeline_months`). The two should match in steady state; divergence indicates either a milestone override or a zero-duration phase that was dropped. |
| **Phase 4 hero-KPI consumer** | UW Summary's `s_modeled_duration_months` cell (Total Modeled Duration) now formulas-down to these per-project horizons: single-project = `=IFERROR(p1_total_horizon_months,0)`; multi-project = `=IFERROR(MAX(p1_total_horizon_months,…,pN_total_horizon_months),0)`. LP edits to any phase duration on Assumptions Block E ripple to the hero KPI without re-running the engine. |
| **Refs** | [Phase Duration Months](#phase-duration-months) |

#### F.1.9 Construction-to-Perm Status (per-loan)

First slice of construction-to-perm formula gating. The Debt Schedule's "Construction-to-Perm Status" sub-section emits one row per debt module that funds at least one project with a registered perm-origination month. Each row's two formula cells let an LP see, at a glance, which loans cross the construction-to-perm boundary and whether their active term extends past it.

Rendered by `app/exporters/investor_export.py:_build_c2p_status_block`. Renders for both multi-project and single-project workbooks — single-project gets its `p1_*` phase cells from Assumptions Block E (see §F.1.8 host sheet routing). Skipped only when no debt module funds a project with a construction-side phase (e.g. pure-acquisition scenarios).

##### Loan Perm Origination Month

| Field | Value |
|---|---|
| **Definition** | Per-loan scalar: the month a construction-to-perm loan's permanent tranche would originate. For multi-project loans, the latest perm origination across funded projects (most conservative — "by this month, all funded projects are post-construction"). |
| **Named Range** | `s_loan_<n>_perm_origination_month` |
| **App Calc/Use** | `_build_c2p_status_block` walks the `capital_module_projects` junction to find each loan's funded projects, then writes a formula referencing those projects' `p<idx>_perm_origination_month` cells. |
| **App Notes** | Engine-side, the loan's actual perm switch is governed by `carry.schedule` phases (per `_carry_type_for_phase`). This cell is the formula-side mirror — they should match for well-formed loans, but the engine value is authoritative when they disagree. |
| **Excel Formula** | `=IFERROR(MAX(p<idx1>_perm_origination_month, p<idx2>_perm_origination_month, ...), "")` |
| **Excel Notes** | Wrapped in `IFERROR` so the cell renders blank rather than `#NAME?` when none of the funded projects have a registered perm cell (e.g. all funded projects are pure-hold acquisition). |
| **Refs** | [Perm Origination Month](#perm-origination-month), [Loan Active in Operations](#loan-active-in-operations), [s_loan_n_perm_origination_month](#loan-perm-origination-month) |

##### Loan Active in Operations

| Field | Value |
|---|---|
| **Definition** | Per-loan boolean: TRUE iff the loan's active term extends past perm origination — i.e. the loan's operations-phase carry ever applies in-model. |
| **Named Range** | `s_loan_<n>_active_in_operations` |
| **App Calc/Use** | `_build_c2p_status_block` writes the formula on the same row as the perm-origination cell. Term-months comes from the existing `s_loan_<n>_term_months` cell (registered by `_build_debt_schedule`'s Loan Summary section). |
| **App Notes** | Returns `FALSE` (not `#N/A` or blank) when either input is missing — keeps the section readable in scenarios where one input didn't get a registered cell. |
| **Excel Formula** | `=IFERROR(IF(AND(ISNUMBER(s_loan_n_term_months),ISNUMBER(s_loan_n_perm_origination_month),s_loan_n_term_months>=s_loan_n_perm_origination_month),TRUE,FALSE),FALSE)` |
| **Excel Notes** | `AND(ISNUMBER(...))` guards keep the boolean from returning TRUE when either input is the empty-string `IFERROR` fallback from [Loan Perm Origination Month](#loan-perm-origination-month). |
| **Refs** | [Loan Perm Origination Month](#loan-perm-origination-month), [s_loan_n_perm_origination_month](#loan-perm-origination-month), [s_loan_n_term_months](#loan-summary), [s_loan_n_active_in_operations](#loan-active-in-operations) |

#### F.1.10 Revenue inputs (Assumptions Block F)

Foundation of the engine-to-formula migration for the Pro Forma / Cash Flow / Unit Mix sheets. Every `IncomeStream` record in the scenario gets a row on Assumptions Block F with four user-editable input cells and one computed convenience cell. Downstream sheets can then write `=SUMPRODUCT(s_rev_<slug>_unit_count, s_rev_<slug>_rent_per_unit_monthly, s_rev_<slug>_occupancy_pct)` style formulas instead of baking the numbers in as hardcoded values.

Rendered by `app/exporters/investor_export.py:_build_assumptions_revenue_block`. Slugs come from `_stream_slugs` — lowercased `label`, non-alphanumerics → `_`, collision-resolved with `_2` / `_3` suffixes, blank labels fall back to `stream_<idx>`.

##### Stream Unit Count

| Field | Value |
|---|---|
| **Definition** | Number of units in a revenue stream (typically a unit-type row: studios, 1BR, 2BR, etc.). `None` for fixed-amount streams like parking / laundry. |
| **Named Range** | `s_rev_<slug>_unit_count` |
| **App Calc/Use** | Mirrors `IncomeStream.unit_count` verbatim. Engine multiplies count × rent × occupancy to compute Gross Revenue. |
| **App Notes** | Editable as an input — LP can model add-units scenarios by bumping this cell. Future Pro Forma Gross Revenue formula will SUMPRODUCT across all `s_rev_<slug>_unit_count` cells. |
| **Excel Formula** | (input cell, integer) |
| **Excel Notes** | Empty when the stream is fixed-amount; the Y1 monthly formula falls back to rent-only via `IFERROR`. |
| **Refs** | [Stream Rent Per Unit Monthly](#stream-rent-per-unit-monthly), [Stream Y1 Monthly](#stream-y1-monthly) |

##### Stream Rent Per Unit Monthly

| Field | Value |
|---|---|
| **Definition** | Per-unit monthly rent for a revenue stream, gross of vacancy/concessions. |
| **Named Range** | `s_rev_<slug>_rent_per_unit_monthly` |
| **App Calc/Use** | Mirrors `IncomeStream.amount_per_unit_monthly`. |
| **App Notes** | LP-editable input. Pro Forma Gross Revenue Y1 formula will multiply by unit_count × occupancy × 12. |
| **Excel Formula** | (input cell) |
| **Excel Notes** | For fixed-amount streams (parking, laundry, billboard), the unit_count cell is empty and this cell holds the full monthly amount. The Y1 monthly formula's `IFERROR` branch handles that case. |
| **Refs** | [Stream Unit Count](#stream-unit-count), [Stream Y1 Monthly](#stream-y1-monthly) |

##### Stream Occupancy Pct

| Field | Value |
|---|---|
| **Definition** | Stabilized occupancy percentage applied to this stream's gross revenue. |
| **Named Range** | `s_rev_<slug>_occupancy_pct` |
| **App Calc/Use** | Mirrors `IncomeStream.stabilized_occupancy_pct`. Engine applies during stabilized periods; lease-up phases use a ramp instead. |
| **App Notes** | Stored as 0–100 (e.g. 95.0). Excel display format is `0.0%`. |
| **Excel Formula** | (input cell, 0–100) |
| **Excel Notes** | Stream-level granularity lets LPs model unit-type-specific vacancy (e.g. studios 90%, 2BR 95%). |
| **Refs** | [Stream Unit Count](#stream-unit-count), [Stream Y1 Monthly](#stream-y1-monthly) |

##### Stream Escalation Pct

| Field | Value |
|---|---|
| **Definition** | Annual rent escalation rate for this stream. Applied Y2+ in Pro Forma; Y1 = stabilized rent. |
| **Named Range** | `s_rev_<slug>_escalation_pct` |
| **App Calc/Use** | Mirrors `IncomeStream.escalation_rate_pct_annual`. |
| **App Notes** | Per-stream so LP can model differential escalation (e.g. retail CAM 0%, residential 3%). Future Pro Forma Y2+ revenue formula: `=Y1 * (1 + s_rev_<slug>_escalation_pct/100)^(year-1)`. |
| **Excel Formula** | (input cell, 0–100) |
| **Excel Notes** | Distinct from scenario-level `s_revenue_growth_rate` which is the engine's default fallback when stream-level escalation is 0. |
| **Refs** | [Stream Rent Per Unit Monthly](#stream-rent-per-unit-monthly) |

##### Stream Y1 Monthly

| Field | Value |
|---|---|
| **Definition** | Computed Y1 stabilized monthly revenue for the stream — gives an LP an at-a-glance sanity check on each line. |
| **Named Range** | `s_rev_<slug>_y1_monthly` |
| **App Calc/Use** | Formula cell, not stored on `IncomeStream`. Recomputes live when any of the three input cells change. |
| **App Notes** | Future Pro Forma Gross Revenue Y1 will be `=SUMPRODUCT` across `s_rev_*_y1_monthly * 12` (annualizing). |
| **Excel Formula** | `=IFERROR(s_rev_1_unit_count*s_rev_1_rent_per_unit_monthly*s_rev_1_occupancy_pct, s_rev_1_rent_per_unit_monthly*s_rev_1_occupancy_pct)` |
| **Excel Notes** | `IFERROR` branch covers fixed-amount streams (no unit_count) — falls back to rent × occupancy. The `_1_` index in the formula is illustrative; the real slug embeds the stream label (e.g. `s_rev_1br_units_unit_count`). |
| **Refs** | [Stream Unit Count](#stream-unit-count), [Stream Rent Per Unit Monthly](#stream-rent-per-unit-monthly), [Stream Occupancy Pct](#stream-occupancy-pct), [s_rev_n_unit_count](#stream-unit-count), [s_rev_n_rent_per_unit_monthly](#stream-rent-per-unit-monthly), [s_rev_n_occupancy_pct](#stream-occupancy-pct) |

#### F.1.11 Operating Expense inputs (Assumptions Block G)

Companion to §F.1.10 for OpEx side of the model. Every `OperatingExpenseLine` record in the scenario gets a row on Assumptions Block G with two user-editable input cells and one computed convenience cell. Downstream Pro Forma OpEx rows can reference these instead of hardcoding annual amounts.

Rendered by `app/exporters/investor_export.py:_build_assumptions_opex_block`. Slugs come from `_opex_slugs` (same algorithm as `_stream_slugs`, blank labels fall back to `opex_<idx>`).

##### OpEx Annual

| Field | Value |
|---|---|
| **Definition** | Y1 annual operating expense for an OpEx line (property mgmt, insurance, taxes, etc.). |
| **Named Range** | `s_opex_<slug>_annual` |
| **App Calc/Use** | Mirrors `OperatingExpenseLine.annual_amount`. |
| **App Notes** | LP-editable input. Future Pro Forma OpEx row Y1 formula: `=s_opex_<slug>_annual`. Y2+ applies escalation. |
| **Excel Formula** | (input cell) |
| **Excel Notes** | Total OpEx will be `=SUM(s_opex_*_annual)` on the Pro Forma sheet once that conversion lands. |
| **Refs** | [OpEx Escalation Pct](#opex-escalation-pct), [OpEx Monthly](#opex-monthly) |

##### OpEx Escalation Pct

| Field | Value |
|---|---|
| **Definition** | Annual escalation rate for this OpEx line. Applied Y2+; Y1 = `s_opex_<slug>_annual`. |
| **Named Range** | `s_opex_<slug>_escalation_pct` |
| **App Calc/Use** | Mirrors `OperatingExpenseLine.escalation_rate_pct_annual`. |
| **App Notes** | Per-line so LP can model contracted-rate lines (e.g. property tax CPI-capped at 2%) separately from market-driven lines (insurance +5%/yr). |
| **Excel Formula** | (input cell, 0–100) |
| **Excel Notes** | Distinct from scenario-level `s_opex_growth_rate` which the engine uses as default when this is 0. |
| **Refs** | [OpEx Annual](#opex-annual) |

##### OpEx Monthly

| Field | Value |
|---|---|
| **Definition** | Computed Y1 monthly OpEx for the line — convenience cell for LPs reviewing per-line burden vs. revenue. |
| **Named Range** | `s_opex_<slug>_monthly` |
| **App Calc/Use** | Formula cell. Updates live with `s_opex_<slug>_annual`. |
| **App Notes** | Not used by the engine — pure display convenience. Pro Forma uses annual figures. |
| **Excel Formula** | `=s_opex_1_annual/12` |
| **Excel Notes** | Reciprocal of the Pro Forma's annual-display convention. The `_1_` index is illustrative; real slug embeds the line label (e.g. `s_opex_property_management_annual`). |
| **Refs** | [OpEx Annual](#opex-annual), [s_opex_n_annual](#opex-annual) |

### F.2 Defined-name conventions

- `s_*` — single scalar (one cell). E.g. `s_combined_noi`, `s_revenue_growth_rate`, `s_loan_3_annual_pi`.
- `p<n>_*` — per-project scalar. E.g. `p1_noi_stabilized`.
- `r_*` — multi-cell row range. E.g. `r_uw_cf_levered` is the annual Levered Cash Flow row on Underwriting Cash Flow.

A test (`tests/exporters/test_investor_export.py::test_every_named_range_traces_to_doc_entry`) enforces that every `s_*` name on the workbook either maps to a metric documented elsewhere in this file or is explicitly listed as a non-metric input (assumption cell, header, etc.).

### F.3 Parity with the engine

Excel formulas only have to *track* engine values, not match bit-for-bit:

- **Engine-side** is Decimal arithmetic with monthly periods and day-precise interest accrual (see §1–§6).
- **Workbook-side** is Excel float arithmetic over annual columns. Excel's `IRR()` runs annual intervals; the engine's `combined_irr_pct` runs monthly XIRR.

Parity tests in `tests/exporters/test_formula_parity_*.py` recalc workbooks via Excel COM (Windows) or LibreOffice headless and assert Excel-evaluated values match engine values within tolerances calibrated per metric (e.g. ±0.5pp for IRR, ±$1 for $-denominated cells, ±0.5x for EM). Tests skip when no recalc backend is available.

### F.4 Graceful degradation

- Every conditional metric is wrapped in `IFERROR(...,"")` or `IFERROR(...,0)` so missing inputs render as empty (or 0) rather than `#DIV/0!` / `#NUM!`.
- The Debt Schedule's "Notes" block conditionally emits disclosure rows only when the underlying state is present (DSCR-capped sizing, interest-reserve carry, PIK carry). Vanilla perm-debt deals see no Notes section.
- The Assumptions sheet's Block A includes editable `s_anchor_date` so the LP can overlay a reporting calendar on the relative Y0/Y1/Y2 grid without rebuilding the model.

---

## Appendix G: Bank-Account Solvency Proof (May 2026)

The cashflow engine sizes reserves (OR, IR, LUR) as static lump sums funded at Close. The bank-account proof is a separate *period-level simulation* that walks the bank balance month by month from Day 0 (Close) through Stabilization Start and verifies it never dips below the operating reserve floor. A violation is engine-side proof that reserve sizing is wrong — it is not a user-facing warning.

### G.1 Two simulators, one continuous window

Pre-existing engines each cover half the window:

- `app/engines/draw_schedule.py` — `_simulate_cash_balance()` produces `MonthlyCashFlow` rows for **Close → CO** (construction)
- `app/engines/cashflow.py` — `_compute_project_cashflow()` produces `CashFlow` rows for **CO → exit** (operations, including lease-up)

`extract_full_window_proof(...)` in `app/engines/bank_account_extractor.py` stitches the two into one continuous timeline:

1. **Opening cash** = sum of `first_day` reserve UseLines (OR + IR + LUR + Cash Flow Support Reserve, etc.).
2. **Segment 1 — construction** = `MonthlyCashFlow` rows from `draw_schedule.py`.
3. **Segment 2 — lease-up** = `CashFlow` rows from `cashflow.py` filtered to months between CO and Stabilization Start.
4. **Overlap resolution** = construction wins on any overlap month (the draw-schedule simulator owns construction).

`_RESERVE_LABELS` in `bank_account_extractor.py` is the canonical set of reserve labels recognized at Close — "Operating Reserve", "Interest Reserve", "Lease-Up Reserve", "Cash Flow Support Reserve". Renaming a reserve elsewhere without updating this set will break the opening-cash invariant.

### G.2 `funded_carry` flag on `SourceDef`

The draw schedule engine has two interest models:

| Model | When | Behavior |
|---|---|---|
| Self-referential capitalized | `funded_carry=False` and `annual_interest_rate > 0` | `D = (uses + payoff + B × (F−1)) / (2−F)` where `F = (1+r)^n` — compound interest version. For `n=1` (monthly draws) this is algebraically identical to the prior simple-interest formula `(uses + B×r)/(1−r)`. Implemented in `compound_draw_sizing()` in `app/engines/period_engine.py`. |
| Funded-carry pool | `funded_carry=True` | Carry on this loan is paid from a pre-funded Interest Reserve UseLine. Draw = `uses + payoff` only; `carry_cost = 0` to avoid double-counting (the IR pool already drained for the same interest). |

`app/api/routers/ui_model_outputs.py` builds `SourceDef.funded_carry = True` when the `CapitalModule.carry.schedule` contains a phase with `carry_type="interest_reserve"`. Without this flag, the draw schedule and the cashflow engine would charge the same loan interest twice (once via capitalization in `_calc_source_draws`, once via the IR pool drawdown in `_compute_project_cashflow`).

**Loans closing together (`funds_alongside`).** Debt sources are otherwise a chain: each later loan's first draw pays off the one before it. Two or more debt sources whose windows start in the same month are instead a stack closing together (senior, taxable, mezzanine and subordinate bonds of an acquisition). `_run_draw_schedule` marks them `funds_alongside` with `total_commitment` = the module's Sources & Uses amount; `_calc_alongside_group` has the group first take out any loan outstanding before it, then fund the Uses month by month inside each loan's window, in `stack_position` order, each capped at its amount, with no capitalized carry. The stack's last auto-sized loan is its gap filler (`total_commitment=None`): it draws last, whatever the others leave, so a stack Calculate has not sized yet never reads as short of the costs (which would make the bank-account proof add a Cash Flow Support Reserve); once Sources & Uses balance it draws exactly its own amount. Their amounts are never written back (the cashflow engine sizes them). Before this, a five-bond acquisition at $3,994,082 of debt showed $63,944,844 in the Cash Flow page's draw panel (the new-construction bond template: about $63.6M against $10.6M), and Calculate wrote the running sums over the fixed loan amounts.

**The Operating Reserve is held cash (FOLLOWUPS 341).** The panel's operating floor (`min_reserve_operational`, defaulting to the Operating Reserve Use) is that same reserve. A lone first loan's first draw carries the floor as a buffer; a stack closing together draws none, so the reserve, read as a Use paid, left the panel's bank at $0 against its own floor through lease-up (a red warning on the new-construction bond template). `_run_draw_schedule` marks the Operating Reserve `UseLineItem.held`; with no buffer drawn the simulation counts held reserves in `cash_balance` from the first draw (`MonthlyCashFlow.reserve_held`), as the bank-account proof counts reserve Uses as opening cash. `draw_received`, `uses_paid` and `net` (what the proof reads) are unchanged, so Calculate's results do not move.

### G.3 Cash Flow Support Reserve — auto-emitted gap-filler

When `extract_full_window_proof` detects a month where `cash_balance < required_reserve`, cashflow auto-emits a new `UseLine` labeled **"Cash Flow Support Reserve"** sized to plug the largest shortfall. It is:

- `timing_type="first_day"` — funded at Close
- `cost_category="soft"` — appears in Sources & Uses under soft costs
- Included in `_RESERVE_LABELS` so the next sizing iteration counts it toward opening cash

The compute loop in `app/api/routers/models.py` re-runs draw schedule + cashflow up to `MAX_ITERATIONS` times. Each iteration recomputes `construction_monthly` from the latest draw schedule and passes it to `compute_cash_flows`. Convergence: once Cash Flow Support is in opening cash, the next pass either eliminates the shortfall (gap → 0) or stabilizes at a fixed reserve amount within tolerance. If `_RESERVE_LABELS` omitted "Cash Flow Support Reserve", the loop would spin at the same shortfall forever — the emitted reserve wouldn't be recognized as opening cash.

### G.3.1 Deferred Dev Fee paydown outflows

The bank-account proof's outflow formula was `operating_expenses + debt_service` per row through 2026-06-02. After Float Earnings Phase B shipped, the CF waterfall began routing operating NCF to a `deferred_developer_fee` tier, draining real cash from the operating account that the proof was blind to. This caused the Cash Flow Support Reserve to undersize on any deal with a deferred Dev Fee balance.

Fix (2026-06-02): each `_run_bank_account_proof` call now receives a `dev_fee_paydowns_by_period` dict — period → paydown amount from the prior iteration's waterfall — and the extractor folds those into `outflows[m]` alongside opex + debt service. The convergence loop in `compute_model_cashflows` runs the waterfall **inside** the loop (previously after) and trips `needs_recompute=True` whenever the deferred Dev Fee paydown total shifts by more than $1 between passes, so CFS sizing converges against a stable schedule.

- Iteration 0: `dev_fee_balance_series` is empty on `OperationalOutputs`; proof sees no paydowns → matches pre-Phase-B behavior on new deals.
- Iteration 1+: prior iteration's series populates the paydown dict; proof outflows reflect cash leaving the operating account into the dev fee creditor.
- Only `paydown_from_waterfall` counts. `paydown_from_float_topup` is funded by a float source (not the operating account) and is invariant-preserving (Appendix I.2 — float earnings never appear in `effective_gross_income` either).

### G.4 Per-scenario allowlist

The bank-account reserve emission is gated by `_bank_account_reserve_active_for(scenario_id)` in `cashflow.py`:

```
_BANK_ACCOUNT_RESERVE_ALLOWED_SCENARIOS = set from env BANK_ACCOUNT_RESERVE_ALLOWED_SCENARIOS
_BANK_ACCOUNT_RESERVE_ENABLED          = global on/off (BANK_ACCOUNT_RESERVE_ENABLED env)
```

Precedence:

1. If the allowlist env var is non-empty → only scenarios in the list have reserve emission active. All others fall back to the legacy `extract_operating_proof_window` path.
2. If the allowlist is empty → the global flag applies to every scenario.

This is a pilot-mode lever: ship to one production deal first, verify, then either remove the allowlist (everyone gets the feature) or expand it.

### G.5 Files involved

| File | Role |
|---|---|
| `app/engines/period_engine.py` | `run_period_engine()`, `compound_draw_sizing()`, `compound_accrual()` — canonical carry math for all 4 carry types; IR pool tracking; bank balance accounting |
| `app/engines/bank_account_extractor.py` | `extract_full_window_proof`, `_RESERVE_LABELS` |
| `app/engines/draw_schedule.py` | `_simulate_cash_balance`, `_calc_source_draws`, `SourceDef.funded_carry` |
| `app/engines/cashflow.py` | `_run_bank_account_proof`, `_bank_account_reserve_active_for`, Cash Flow Support emission |
| `app/api/routers/ui_model_outputs.py` | Builds `SourceDef.funded_carry` from `CapitalModule.carry.schedule` |
| `app/api/routers/models.py` | `/compute` iteration loop wiring `construction_monthly` between engines |

### G.6 Convergence invariants (test coverage)

- `tests/engines/test_bank_account_extractor.py` — opening-cash recognition, segment ordering, overlap resolution
- `tests/engines/test_draw_schedule.py::test_funded_carry_skips_self_referential_capitalization` — `funded_carry=True` does not capitalize
- `tests/engines/test_draw_schedule.py::test_funded_carry_vs_capitalized_diverge_by_expected_amount` — divergence equals expected interest pool
- `tests/engines/test_cashflow_bank_account_wiring.py` — allowlist gate (4 tests covering all precedence cases)
- `tests/engines/test_bank_account_extractor.py::test_cash_flow_support_reserve_counts_toward_opening_cash` — convergence regression

## Appendix H: Multi-Source Developer Fee (June 2026)

Pre-0103, Developer Fee was a single auto-managed UseLine
(`is_auto_dev_fee=True`) with one global basis and one global %. In any deal
with mixed capital — regulated/affordable Sources (LIHTC, tax-exempt bonds,
HUD, HFA) alongside private debt or equity — each Source imposes a
different rule about what TPC means and what fee it allows. The binding fee
is the minimum allowable across all Sources, and which Source binds drives
sponsor economics and deferred-fee sizing.

Migration 0103 added the four-layer configuration hierarchy that supports
this, the multi-source engine that computes per-Vehicle allowances and
binding constraint, the funded-vs-deferred split, the milestone-based
release schedule, and three acquisition treatments.

### H.1 Four-layer configuration

| Layer | Source of truth |
|---|---|
| Org/User defaults | `org_settings` / `user_settings` keyed by deal type — `dev_fee_pct_*`, `dev_fee_basis_*`, `dev_fee_acquisition_treatment_*`, `dev_fee_acquisition_pct_*`, `acquisition_fee_pct_*`, `dev_fee_final_holdback_pct_*`, `dev_fee_milestone_weights_*` |
| Source Vehicle preset | `source_vehicles.fee_terms` JSONB — per-preset rule edited at `/settings/vehicles`. Empty dict = no cap from this preset (renamed from per-Type defaults table; migration 0105 dropped `capital_vehicle_fee_defaults`) |
| Source Vehicle row (`CapitalModule`) | `fee_terms` JSONB + `fee_terms_inherited_from_type` flag — when True, engine reads `SourceVehicle.fee_terms` from the preset referenced by `source_vehicle_id`; when False, the instance `fee_terms` is the source of truth |
| Per-(UseLine × Vehicle) custom-Use override | `use_line_source_fee_basis` join table — required for any UseLine whose `cost_category` is outside the eight standard categories |

### H.2 Standard cost categories

Used by `basis_exclusions` on each Vehicle's `fee_terms`:

`acquisition`, `hard_costs`, `soft_costs`, `financing_fees`,
`interest_reserve`, `operating_reserves`, `developer_overhead`,
`consulting_fees`.

UseLines outside this set are treated as custom Uses. The engine reads
`use_line_source_fee_basis` for `(use_line_id, capital_module_id)` to
decide inclusion; if missing, the pair is flagged as a pending decision
and conservatively excluded from the basis.

### H.3 Binding constraint reducer

For each Vehicle with at least one cap set on `fee_terms`
(`max_pct` / `per_unit_cap` / `absolute_cap`):

`allowable = min(max_pct × basis, per_unit_cap × units, absolute_cap)`

where `basis = sum(use_lines included by this Vehicle's basis_exclusions
and use_line_source_fee_basis)`.

Engine takes the minimum allowable across all constrained Vehicles. This
is the binding cap. **Elected fee always wins**: the engine never
overrides the user-elected fee. Overage is reported in
`UseLine.dev_fee_binding_context` and surfaced in the explainer modal.

### H.4 Funded vs deferred split

After the elected fee is fixed, the engine allocates greedily to
constrained Vehicles (capacity-ordered) up to each Vehicle's allowance.
Remainder = deferred. V1 keeps the full elected fee on the auto Dev Fee
UseLine `amount` (today's Uses treatment); the funded/deferred split is
reported in the binding context for display and is **informational only**
in the cashflow engine today. Subordinate-claim operating-cash
consumption of the deferred portion is a Phase 3b follow-up.

### H.5 Milestone release schedule

`UseLine.dev_fee_release_schedule` JSONB carries
`{weights: [{milestone_id, weight}], final_holdback: {milestone_id, pct}}`.
Weight sum + holdback pct must equal 1.0. Engine emits a list of dated
receipts (`milestone_id`, `date`, `weight`, `amount`) in the binding
context. Holdback releases at its assigned milestone.

### H.6 Acquisition treatments

`UseLine.dev_fee_acquisition_treatment` ∈ `{excluded, split_rate,
separate_fee, NULL}`.

| Treatment | Behavior |
|---|---|
| `excluded` | Standard Dev Fee on TPC excl. acquisition. No Acquisition Fee row. |
| `split_rate` | Single auto Dev Fee row with basis partitioned: `dev_fee_pct × construction_basis + dev_fee_acquisition_pct × acquisition_basis`. Each half honors per-Vehicle `basis_exclusions`. |
| `separate_fee` | Standard Dev Fee on construction basis PLUS a parallel auto Acquisition Fee UseLine (`is_auto_acquisition_fee=True`) where `amount = acquisition_fee_pct × purchase_price`. Both fees independently capped by each Vehicle's `fee_terms`; results stored side by side in `dev_fee_binding_context.acquisition_fee_context`. |
| `NULL` (legacy) | Pre-0103 behavior — `tpc_excl_self` sums ALL non-self UseLines, including acquisition. Preserved for backward compat. |

Defaults by deal type: `acquisition → separate_fee`,
`value_add → split_rate`, `conversion → excluded`,
`new_construction → excluded`.

### H.7 Structural diff signal

Each compute hashes `(sorted CapitalModule IDs, sorted non-auto UseLine
IDs)` and writes it to
`UseLine.dev_fee_binding_context.last_compute_signature`. Next compute
compares against the previous signature; mismatch sets
`structural_diff_detected=True`. The UI auto-opens the explainer modal
with a warning banner so the user reconfirms the fee treatment when the
capital stack shape changes. Pure amount edits do not trip the diff.

### H.8 Files involved

| File | Role |
|---|---|
| `alembic/versions/0103_dev_fee_multi_source.py` | Schema migration |
| `app/models/capital.py` | `CapitalModule.fee_terms`, `UseLineSourceFeeBasis` |
| `app/models/source_vehicle.py` | `SourceVehicle.fee_terms` (per-preset Dev Fee rule; migration 0105) |
| `app/models/deal.py` | `UseLine.dev_fee_release_schedule`, `dev_fee_binding_context`, `is_auto_acquisition_fee`, `dev_fee_acquisition_treatment`, `dev_fee_acquisition_pct`, `acquisition_fee_pct` |
| `app/schemas/capital.py` | `CapitalFeeTermsSchema` |
| `app/schemas/deal.py` | `DevFeeReleaseScheduleSchema`, `DevFeeBindingContextSchema`, `UseLineSourceFeeBasisSchema` |
| `app/engines/dev_fee.py` | Multi-source pipeline (binding constraint, funded/deferred, release, structural diff) |
| `app/engines/cashflow.py` | Call site passes `modules`, `org_id`, `milestone_dates` |
| `app/settings/defaults.py` + `resolver.py` | 20 new keys + extended `resolve_dev_fee_config` |
| `app/api/routers/capital.py` | `/models/{id}/use-line-source-fee-basis` CRUD |
| `app/api/routers/ui_model_builder.py` | `GET /ui/models/{id}/dev-fee/explainer` HTMX route |
| `app/templates/partials/dev_fee_explainer_modal.html` | Explainer modal partial |
| `tests/engines/test_dev_fee_multi_source.py` | 12 priority tests |

### H.9 Phase 2 / follow-up scope

**Shipped — June 2026 (Float Earnings Phase B, simplified):** all float
earnings route directly to the GP/LP profit waterfall as a lump sum
at the user-chosen **Waterfall Milestone**. The `deferred_developer_fee`
tier (auto-seeded between `debt_service` and `residual` when the DDF
capital module amount > 0) consumes operating cash period-by-period
up to the remaining DDF balance. Found-money injection into `available_cash`
at the milestone period then flows through normal tier order
(debt service → DDF → residual equity split). The split-routing model
(dev_fee_split_pct / debt_paydown_split_pct) was removed in favour of
this single clean path. See Appendix I.4 and I.5.

Still pending:

- Source Vehicle drawer "Developer Fee Rule" section with inheritance
  affordance.
- UseLine drawer "Release Schedule" editor.
- Capital Vehicle Defaults Org settings page.
- Risk / tax layers and construction-fund reinvestment module.

## Appendix I — Float Earnings on Day-1 Draws

Some capital sources — most importantly tax-exempt construction bonds — are required to draw 100% of proceeds at closing. The cash sits in an account earning Treasury yield until it is paid out against construction Uses. Appendix I documents how the engine models that interest income, the routes it can take to benefit the deal, and the conservative invariants that protect reserve sizing.

### I.1 Source taxonomy and trigger

A new capital `vehicle_type` value, `float_earnings`, represents this kind of source. It is distinct from `debt`, `equity`, `forgivable_loan`, and `grant`, and is intentionally invisible to the waterfall (`waterfall.py` filters only `debt` vs `equity`) and to the source-routing gap-fill solver (`source_routing.eligible_sources_for_use` excludes it).

Two flags on the **parent** source gate float-earnings computation:

- `source.draw_type == "fully_drawn"` — parent must lump-draw on Day 1
- `source.balance_earns_interest == True` — explicit opt-in by the user

When either is missing, the engine pauses the child float-earnings source and surfaces a warning rather than silently producing zero. The child source remains in the Sources table with its config intact; it resumes earnings on the next recompute when the parent is fixed.

### I.2 Closed-form balance schedule

For a parent source with principal `P` drawn day 1, construction over `N` months, and annual user-entered yield `y%`, the engine computes a per-month series and the closed-form total:

```
balance(t)   = P × (1 − t/N)              for t in 0..N    (linear depletion)
earnings(t)  = balance(t-1) × y/100/12    for t in 1..N
total        = Σ earnings(t)
             = P × y/100/12 × (N + 1)/2
```

Why linear depletion: it matches the `linear` draw-schedule convention already used by the interest-reserve sizer (`_draw_schedule_for("interest_reserve", "draw_down") == "linear"`). Float earnings then become a natural mirror image of IR on a lump-drawn loan.

Why earnings are not reinvested into the balance: the dollars are committed downstream (to debt paydown or developer-fee top-up via the user-entered split) and never return to the parent's drawn balance. Compounding would overstate income.

Implementation lives in `app/engines/float_earnings.py:compute_balance_schedule`.

### I.3 Reserve-sizing invariant

Float earnings DO NOT shrink any reserve. Specifically:

- **Interest Reserve** — sized by `_auto_size_debt_modules()` which operates algebraically on principal × rate × duration. Float earnings run *after* this call and never reach the sizer's inputs.
- **Operating Reserve / Lease-Up Reserve / Cash Flow Support Reserve** — sized by their respective extractors (`bank_account_extractor`, `_run_bank_account_proof`) which see the cashflow row stream and reserve UseLines. Float earnings never appear as cashflow inflows.

Reason for the conservative position: T-bond secondary-market sale timing cannot be reliably aligned to construction draw needs. Treating the income as freely available would allow the engine to under-size reserves on the optimistic assumption that the bonds clear when the project needs cash. The sponsor would be exposed if that timing slipped.

### I.4 Application path — "Found Money"

All float earnings route to the GP/LP profit waterfall as a **lump sum** at the
user-chosen **Waterfall Milestone**. No split routing, no direct debt paydown,
no direct Dev Fee balance reduction.

Mechanics:
1. `cashflow.py` resolves the waterfall milestone to a period number and writes it into
   `float_earnings_series["found_money_periods"]` (a `{str(period): amount}` dict).
2. In the waterfall loop, at that period the lump sum is added to `available_cash`.
3. Normal tier order applies: debt service is paid first, then DDF balance (if any),
   then residual equity split. Float earnings are not ring-fenced — they flow wherever
   the deal's tier ordering directs them.

The engine does **not** surface a separate `capital_event` line item for the injection;
the amount becomes visible through the DDF Recov. column (if the DDF tier consumes it)
or the equity distribution rows in the waterfall report.

**Backward compat:** the legacy `paydown_milestone_id` key on `CapitalSourceSchema` is
still read if `waterfall_milestone_id` is absent, so existing source JSONB rows continue
to work without re-save.

### I.5 Persistence and UI surface

Per-source results are persisted on `OperationalOutputs.float_earnings_series` (JSONB):

```json
{
  "sources": [{
    "float_source_id": "...",
    "parent_module_id": "...",
    "total_earnings": 302017.47,
    "waterfall_milestone_id": "...",
    "schedule": [{"period": 1, "opening_balance": 10000000, "monthly_earnings": 41666.67, "closing_balance": 9000000}],
    "warnings": []
  }],
  "found_money_periods": {"43": 302017.47},
  "warnings": []
}
```

`found_money_periods` is a `{str(period): amount}` dict pre-resolved by `cashflow.py`
so the waterfall loop can inject lump sums with a dict lookup rather than re-loading
milestones. It is the only key the waterfall reads from this blob.

The computed `total_earnings` is also written back to the float_earnings capital
module's `source["amount"]` at the end of each cashflow compute, so the S&U panel
shows the Found Money dollar amount without re-running the engine.

`OperationalOutputs.dev_fee_balance_series` tracks the DDF repayment schedule:

```json
{
  "opening_at_close": "628195.68",
  "fully_paid_period": 40,
  "total_paid": "628195.68",
  "remaining_at_horizon": "0",
  "periods": [{
    "period": 1,
    "opening_balance": "628195.68",
    "paydown_from_waterfall": "12563.91",
    "paydown_from_float_topup": "0",
    "closing_balance": "615631.77"
  }, ...]
}
```

`opening_at_close` = the DDF **capital module** `source["amount"]` (what was contributed
as a source and needs to be repaid), not the total developer fee deferred.
A deferred fee source belongs to one property, so a deal with several
properties can hold several: the opening balance is all of them together
(`_read_deferred_dev_fee_at_close`), repaid as one balance from the deal's
cash.

Both columns follow `bank_account_proof` (Appendix G.4) semantics: always written so
stale data clears, None when no relevant source/module exists.

### I.6 Files involved

| File | Role |
|---|---|
| `app/engines/float_earnings.py` | Validation gate, closed-form balance math, scenario orchestrator. `FloatEarningsResult` carries `float_source_id`, `parent_module_id`, `total_earnings`, `waterfall_milestone_id`, `schedule`, `warnings` — no split fields. |
| `app/engines/dev_fee_balance.py` | Pure-function DDF balance schedule; `compute_deferred_balance_schedule` + `serialize_balance_result`. `float_topups_by_period` param accepted but passed as `{}` — found money no longer reduces the DDF balance directly. |
| `app/engines/cashflow.py` | Pre-resolves `found_money_periods` dict from float results; writes `total_earnings` back to each float module's `source["amount"]`; runs `_auto_size_ddf_module()` after `_auto_size_debt_modules()`. |
| `app/engines/waterfall.py` | DDF tier auto-seeded when DDF capital module amount > 0 (reads `_read_deferred_dev_fee_at_close` from the module, not the use line). Found money injected into `available_cash` at the milestone period. Persists `dev_fee_balance_series` on `OperationalOutputs`. |
| `app/engines/source_routing.py` | Excludes `float_earnings` from Use-funding eligibility. |
| `app/models/capital.py` | `VehicleType.float_earnings`; `VehicleType.deferred_developer_fee`; `WaterfallTierType.deferred_developer_fee` |
| `app/models/cashflow.py` | `OperationalOutputs.float_earnings_series` and `dev_fee_balance_series` JSON columns |
| `app/schemas/capital.py` | `CapitalSourceSchema` float-earnings fields (parent ref, yield, `waterfall_milestone_id`). `CapitalExitSchema.trigger` is optional (`str \| None = None`) to accommodate DDF modules whose `exit_terms` lack a trigger. |
| `app/api/routers/ui_model_builder.py` | CF routes load `dev_fee_balance_series` into template context as `ddf_recovery_by_period` + `ddf_balance_by_period`. Float source save handler writes `waterfall_milestone_id` (reads legacy `paydown_milestone_id` for compat). |
| `app/templates/partials/model_builder_line_form.html` | Float-earnings form: parent module picker, yield %, Waterfall Milestone picker. Split % fields removed. Developer Fee Rule section hidden for `float_earnings` vehicle type. |
| `app/templates/partials/model_builder_panel.html` | CF table has DDF Recov. (orange, period paydown from waterfall) and DDF Bal. (remaining balance) columns. S&U "Found Money" summary block shows total earnings → GP/LP Profit Waterfall. |
| `app/templates/partials/vehicle_form.html` | Developer Fee Rule section hidden for `float_earnings` vehicle type. |
| `alembic/versions/0104_operational_outputs_float_earnings.py` | Migration for `float_earnings_series` column |
| `alembic/versions/0107_dev_fee_balance_series.py` | Migration for `dev_fee_balance_series` column |
| `tests/engines/test_float_earnings.py` | Unit coverage |
| `tests/engines/test_dev_fee_balance.py` | Unit tests for balance schedule helper |
| `tests/engines/test_waterfall.py` | Integration tests for DDF tier consumption + auto-seed |

### I.7 Known limitations

| Limitation | Resolution |
|---|---|
| Yield curve is a single user-entered annual % | Future: scheduled fetch of Treasury curve with per-month yield indexing |
| Multi-project scenarios: DDF balance reads from the default-project OO row only (`Scenario.operational_outputs` is `uselist=False`); matches same limitation in `_apply_levered_metrics` | Phase 2f+ multi-project waterfall work |
| Integration + E2E tests for the float-earnings Waterfall Milestone form field are still pending | Follow-up: API integration test for capital-module CRUD + E2E flow |
| DDF opening balance is the DDF capital module amount, not the total deferred dev fee — if the developer deferred more than the gap-fill amount, the excess dev fee recovery is not modeled in the DDF balance schedule | Phase 2+ full dev-fee payout tracking |

### I.8 DDF auto-sizing

When a `deferred_developer_fee` capital module has `source.auto_size == true`, the
engine automatically sets its `source["amount"]` to fill the residual Sources = Uses
gap after all debt modules have been sized:

```
ddf_amount = min(gap, dev_fee_total)
gap        = max(0, uses_total − other_sources_total)
dev_fee_total = Σ use_lines where is_auto_dev_fee or is_auto_acquisition_fee
```

`other_sources_total` excludes `deferred_developer_fee` and `float_earnings` vehicle
types. The DDF is intentionally last-resort: `_auto_size_ddf_module()` runs in
`cashflow.py` after `_auto_size_debt_modules()` completes.

This means:
- If debt auto-sizing already closes the gap, DDF amount → $0 (still in stack, just
  draws nothing).
- If a gap remains, DDF fills it up to the available developer fee pool.
- `float_earnings` is excluded from Sources total so found-money never inflates the
  apparent Sources balance and masks a real gap.

The Gap Adjustment slider (`/models/{id}/gap-adjust`) operates on top of this: it
adds/removes a phantom use line to shift the Sources = Uses balance after
auto-sizing has run.

