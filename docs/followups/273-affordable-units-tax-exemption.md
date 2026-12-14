# 273. Affordable units to avoid property tax (Portland NPLTE): pick, toggle, report

[Claude] -- finance; Steph named it 2026-12-13. Status: **Portland LIVE 2026-12-14** (a0009fa41 + 693a275e; migration 0161; prod E2E test_affordable_units_flow green). Left: slice D (geobound + a second city's rule set) when a second city comes; Steph sets up deals (tax bill, water/sewer split, tenant-paid utilities) and turns the toggle on per deal.

**As built (12-14):** engine app/engines/affordable.py + cashflow._affordable_overlay; org settings (bar default $25/unit/mo, editable Portland tables) in Settings > Organization > Affordable Units; Property tab panel (summary, per-type table, toggle, inputs, Save & Compute); investor export Unit Mix column + notes, pro forma adjustment rows (also fixed the proforma-profile Vacancy Loss sign); FINANCIAL_MODEL 5.4. Steph 12-14: top up to the RAMP 70% tier when one more unit is net positive for NOI -- built (taken only when the topped-up plan's total gain beats tier B). Check on prod: Edgemont (dbf59d85) carries $0 property tax in its model, so it shows no gain until the real bill is entered; at 2028 limits with no utility allowance all its rents are under the limits.

**Source.** Steph's method doc "Affordable Unit Selection Method -- 60% AMI Tax
Exemption" (2026-12-13, Bond 1: Edgemont, Alcoves, Foster). The method has 4 steps:
1. The max contract rent M is the 60% MFI gross limit by bedroom count, minus the
   utility allowance, minus required fees.
2. The cost of staying taxable is T plus R: the unit's square-foot share of property
   tax and of the RAMP water/sewer credit, each per month.
3. Compare the overage O = planned rent − M with H = (T + R) / (1 − vacancy):
   - O ≤ 0: exempt as is.
   - 0 < O ≤ H: exempt, with the rent cut to M.
   - O > H: stays taxable.
4. Property-level checks on the Year 3 NOI.

**Steph's decisions (2026-12-13):**
- The engine computes the answer on every deal. A per-deal toggle turns it on or off. On means it changes rents, property tax, the RAMP credit, every report and the pro forma, and adds a note on each affordable unit.
- There is an organization setting for the worth-it bar, in $ per unit per month. A unit flips only when it gains more than the bar (tax and RAMP saved minus rent given up, after vacancy).
- No "go fully affordable when close" switch. The deal takes the best mix.
- The RAMP water/sewer credit is in the first version:
  - Tier A: 70% or more low-income floor area, 50% off sewer and stormwater, 20% off water.
  - Tier B: below 70%, 35% off sewer and stormwater, 14% off water.
  - When the best mix lands just under 70%, top it up with the cheapest units (method check 1).
- Rule tables live at organization level in settings. Steph can edit them, and Claude can update them too. The tables are the 60% MFI limits by bedroom count, the utility allowances, the growth rates and the RAMP tiers.
- For now it applies to all deals. Later it will be limited to places that have the program, so it is built as rule sets, one per program or city (Portland NPLTE first). A deal picks a rule set, and later its location will pick it.

**Design defaults (Claude's, from the method doc; change if Steph objects):**
- **Unit = a unit-mix type** (label, beds, avg sqft, count, rent).
  - The per-unit rule gives the same answer to every unit of a type.
  - A type can still be split ("9 of 14 exempt") when the RAMP top-up needs only part of it.
- **Missing bedroom count:** the type stays taxable, with the note "bedroom count needed". This is the cautious answer, because 73 of 113 projects have a unit mix and many have beds blank. A micro unit counts as a studio (0BR).
- **Test year:** Year 3 of operations (the bank's DSCR year). The decision is then held for the whole hold. Capped rents reset to the new limit each July 1.
- **Escalation (org settings, defaults from the doc):**
  - Limits grow 3% a year.
  - The utility allowance grows 5% to 2027, then 3%.
  - Required fees are held flat.
  - Tax uses the deal's own expense growth.
- **Exemption start:**
  - Acquisition: the first July 1 after a January 31 application that follows close. Tax is paid until then.
  - New construction: may start in construction (NPLTE covers land held to develop).
- **Per-deal inputs:**
  - Who pays which utilities, which sets whether an allowance applies.
  - Required fees per unit: RUBS, water/sewer/garbage fee, tech package.
  - Water, sewer and stormwater annual cost split, for RAMP.
  - Vacancy and bad debt from the deal's rent inputs.
- **Program sunset:** PHB says 2033; the statute online says 2027. Show a warning on any deal held past 2027 until Steph confirms.
- **Default toggle off**, so no existing deal moves when this ships.

**Engine facts that shape the build (checked 2026-12-13):**
- Rents come from income streams such as "Studio Rent" or "1BR Rent", one per type. Sqft and beds live in `Project.unit_mix` (JSONB). The two are linked only loosely, by label, so the build needs a firm link (stream ↔ unit-mix type).
- Property tax on live deals is an expense line named "Real Estate Taxes" (93 lines). The `property_tax_annual` scalar is 0 on all 113. The exemption must reduce that line, matched by label or by a tag.
- Water and sewer are not split out on most deals today, so RAMP needs new inputs.

**Data to gather (Duet legwork):**
- PHB 2026 income and rent limits at 60% MFI by bedroom count.
- Home Forward 2026 utility allowance schedule, by bedroom count and end use.
- The RAMP tier B floor, confirmed with the Water Bureau page.
- The NPLTE sunset date (2027 or 2033).

**Proposed slices, in order:**
- A: rule-set settings (org level, editable) seeded with Portland NPLTE, plus the worth-it bar.
- B: engine calculation, as a suggestion only:
  - Per type: M, O, T, R, H and the verdict.
  - The RAMP tier.
  - A deal drawer that shows it.
  - No effect on numbers yet.
- C: the toggle applies it:
  - Capped rents, reduced tax line and RAMP credit in the cash flow.
  - Notes on affordable units in the unit mix, pro forma and investor export.
  - Recompute.
- D: geobound and second rule set (later, when a second city comes).

**Tests:** an engine unit test for each verdict branch and for the RAMP top-up. Rebuild Edgemont's Bond 1 answer (33 already under, 31 cut, 20 taxable, 75.5% low-income square feet) as the validation case. Add an E2E for the toggle and the settings page.
