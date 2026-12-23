# 268. OMs at volume: self-checking read, pick one model, broker email for gaps

**Status:** 12-13 slices 1-2 LIVE (3a1ab401a, merged 4fe34c6e5): five ties, one second look, checks box on the review page, stored on `inbound_emails.om_checks` (0158). Plus Steph's ask: the "OM read" email says complete or what is off/missing, and goes ONLY to `OM_NOTIFY_TO` in VM 114 `.env` (threaded reply when that address forwarded it; separate summary otherwise; a failed read is emailed too). Fran-Mar copy 2 re-read: 5/5 tie, no second look; the real email sent 12-13. NEXT: after 20-30 real OMs run `docker compose exec -T -e PYTHONPATH=/app worker-default python scripts/om_check_ledger.py`, report the rates to Steph, and ask about slices 3-5 (pick one model, one-click create with the financing template, broker note). Was numbered 267 until 12-13 (another item took 267 the same day); code comments still say 267.

**Steph's goal (12-13):** send OMs at a high rate; about 30 seconds of human
thought per OM; a fully built deal in Viciniti Deals when the OM has the numbers;
when it does not, a ready-to-paste email asking the broker for what is missing.

**Builds on:** 258 (OM email intake, live) and 264 (Claude reads each rent-roll and
expense line with its page, live 942e713a6). Reader: `app/services/om_reader.py`;
review page: `app/templates/email_deal_review.html`; create path:
`app/api/routers/email_ingest.py` create-deals, then the wizard import
(`proforma_from_staged` / `proforma_confirm` in `app/api/routers/ui_model_outputs.py`).

**Proposed slices:**
1. **Arithmetic ties.** After the read, check the OM against itself: expense lines
   sum to total expenses; income less vacancy less expenses equals NOI; NOI / price
   equals the cap rate; rent-roll units sum to the unit count; rent roll x 12 is
   close to gross rent. Each tie shown as a green tick or a named miss.
2. **Second look.** For each miss, one more Claude call with only the pages
   involved and the failing sum; it corrects a misread or confirms the OM itself
   disagrees (like Fran-Mar's taxes, $29,494 vs $30,398).
3. **Every model the OM prints.** Read each column (T12 actuals, annualized current,
   pro forma / stabilized) as its own candidate; Claude recommends one with a
   one-line reason; Steph picks one.
4. **One-screen review.** "All checks tie" means one click to create; only misses
   and missing numbers are shown for review.
5. **Missing numbers.** List what the model needs and the OM lacks (taxes,
   insurance, rent roll, year built...); a short email body to copy to the broker.
6. **Accuracy ledger.** Each OM records ties passed first time, fixed by the second
   look, and left to Steph; read it after the next 20-30 OMs.

**Steph's choices (12-13):**
- Go-ahead: self-checks only first; decide the rest after seeing them on real OMs.
- OM disagrees with itself across pages: use the number from the actual income or
  expense sheet (operating statement / rent roll), not the marketing pages. If one
  table disagrees with itself (a column does not sum), ask Steph.
- Models not picked: keep them as alternate scenarios on the deal.
- Missing numbers: leave blank until the broker answers (no estimate); broker note.
- Steph's frame: OM to a deal evaluated on real financing from the pre-made
  financing template, in about a minute of human work.

Evidence so far: one real OM (Fran-Mar, 22 units) -- 20/20 fields boxed, 12 rent-roll
lines, 6 expenses summing to the OM's total to the cent; one real internal
disagreement (taxes). One OM is not a measurement.

## Steph's review of Willamette Pointe (12-14, email 906f3e7b, upload batch)

1. "Currently 100% occupied" vs a 95% occupancy on the summary is NOT a
   conflict: a point-in-time occupancy vs the underwriting vacancy. Steph's
   model: income at 100% of rent, then the org's vacancy rate (set per
   organization, changeable per deal) -- an org default does not exist yet
   (the wizard takes stabilized occupancy from market data or 100%).
2. Building SF vs the rent roll's unit SF: call it out only when more than
   20% apart (gross vs rentable is expected).
3. RUBS $33,780 is printed apart from Other Income $2,160; the reader has one
   other_income field, took $2,160, and RUBS reached nothing. Fix: copy each
   income line other than rent (RUBS, laundry, parking, pet, other) as its own
   line, like expense lines.
4. The rent roll x 12 ($479,451) equals the statement's Gross Potential Income
   ($443,508 rent + $33,780 RUBS + $2,160 other = $479,448): the rent roll's
   "current rent" carries RUBS and other income (Steph's read; confirmed).
   Taking the rent roll as rent AND RUBS as income counts RUBS twice.
5. Unit 1590B (no current rent, market $1,499): Steph reads it as leased, the
   data not in yet; the unit should count (24 units, not 23).

Steph's answers (12-14): 4 = statement rent, RUBS apart, unit rents scaled
(`app/services/om_rent.py`); 5 = the statement's remainder after the listed
units, shared evenly, else market rent, else the type's average; vacancy =
the org's existing "Stabilized Occupancy" setting, which deal setup and the
import step now use (they used a market estimate / a fixed 95%).

## Steph's review of Churchill Village + Preble Way (12-14)

- Churchill (c2aae889): the only statement is a pro forma, so the reader
  skipped it, and wrote no unit lines for a unit-by-unit rent roll. Rule now:
  read a pro-forma-only statement (one note), always write unit lines.
- Property tax: take the assessor's / tax statement's figure; note only when
  the other tax is more than 5% off.
- No notes on comps, a year-built span ending in the printed year, where the
  ZIP appears, or values read from an image.
- "If Claude read it, write it in": every value read is filled in now; the
  ones not found as text on the page are marked (Preble's page 6 is a picture).
- $ and commas on money; zoom on the OM pages; the cited-passage panel shows
  only for the email; the deal-name step drops the "pages" boxes when the OM
  lines are used (the lines ARE the import -- nothing is read again).
- OPEN (asked Steph): cleaning addresses ("BAILEY HILL ROAD BETWEEN ...",
  missing ZIPs). Oregon's address locator (`app/utils/geocoder.py`) does not
  answer from VM 114 today (connection fails through the GIS proxy); the tax
  lot / R number route needs each county's records.
- Addresses, Steph 12-14 "yes, county records": no statewide searchable
  tax-lot service exists (Forestry's 36-county layer is display-only), so
  `app/services/om_taxlot.py` asks Lane (address points), Marion (parcels)
  and the Water Resources tax lots (13 counties: Baker, Benton, Clackamas,
  Curry, Grant, Harney, Jackson, Jefferson, Klamath, Lake, Lincoln, Tillamook,
  Wheeler) at once, plus Portland Maps regional taxlots (Multnomah,
  Washington, Clackamas by R number or map-taxlot; 12-14 Steph: most
  important), when the locator finds no street address and the OM
  prints a tax lot. Churchill -> 1700 Bailey Hill Rd, Eugene 97402.
- Addresses, 12-22 (finance/taxlot-counties, BUILT, awaiting release): 12 more
  counties' own public records, asked at the same time, by map-taxlot or the
  county's account number; each checked 12-22 with a real lot and account
  (recorded answers in `tests/fixtures/om_taxlot/`). 29 of 36 counties now.
  The printed number is read into township / range / section / quarter / lot
  and spelled each county's way (they all differ). Two counties answering:
  the one whose street, city, ZIP or "X County" the OM names; else the
  first for a map-taxlot; for an account / R number the first of the
  services that were there before (Portland Maps, Lane, Marion, water
  records), so a Portland-area R number answers as before; none only when
  the tie is among the new counties alone (an account is a counter, not a
  place). The hints are read from the OM's printed address line, which is
  what the intake passes in.
  | County | Service (ArcGIS query) | Lot field / account field |
  |---|---|---|
  | Deschutes | maps.deschutes.org `Dial2_Taxlots/MapServer/0` | `TAXLOT` 171229DC04501 / `ACCOUNT_ID` |
  | Linn | gis.co.linn.or.us `baselayers/Pub_address/MapServer/0` (address points) | `MAP_PIN` 11S04W12DA09700 / `ACT_NUM` |
  | Douglas | gis.co.douglas.or.us `Parcel/PlanParcels/MapServer/5` | `TAXID` 270625AB00700 (E ranges keep the E) / `PROP_ID` R20401 |
  | Yamhill | county ArcGIS Online `AT_Taxlots/FeatureServer/1` | `maptaxlot` "R4421AC 02111" / `acctnbr` |
  | Polk | maps.co.polk.or.us `arcserv2/.../Klop_core/Acct_35/FeatureServer/0` | `TaxlotTemp_ORTaxlot` (statewide ORMAP id) / `PrimAccNum` |
  | Josephine | gis.co.josephine.or.us `Assessor/Assessor_Taxlots/MapServer/0` | `MapNum` 360508BA000403 / `ACCOUNT` R307611 |
  | Umatilla | county ArcGIS Online `Tax_Lots/FeatureServer/0` (nightly) | `TLID` 2N3202DC02001 / `account_id` |
  | Columbia | gis.columbiacountymaps.com `BaseData/Tax_Map/MapServer/0` | `ACCELA_MT` 7216-BB-03109 / `ACCOUNT_ID` |
  | Clatsop | delta.co.clatsop.or.us `Taxlots/FeatureServer/1` | `ORTaxlot`, `TAXLOTKEY` / `ACCOUNT_ID` |
  | Malheur | county ArcGIS Online `County_GIS_Portal_WFL1/FeatureServer/16` ("TL Jun2026") | `MapTaxlot` 21S46E14CD00800 / none |
  | Hood River | county ArcGIS Online `Tax_Lot_Parcels_Public/FeatureServer/54` | `MAPTAXLOT` 03N10E26DD07100 / `ACCOUNT` |
  | Crook | gis.crookcountyor.gov `CC_Current_Address_Points/FeatureServer/0` | `maptaxlot` 151605BA04300 / `account` |
  Terms: none of these publish a licence beyond "as is, informational"
  disclaimers (Umatilla, Hood River); all are open public query endpoints, no
  sign-in. Jackson: the Water Resources layer already covers it (95,614 of
  96,151 lots with a site address), so no Jackson service was added.
  Malheur's layer is named for its month; if the county republishes it under
  a new number the lookup goes quiet there (it does not answer wrong).
  Columbia prints street and city as one string, so its addresses read
  "909 KING DR RAINIER, OR 97048" (the address locator tidies it after).
- Still no county record (12-22): Coos (county map viewer is ORMAP only; the
  ArcGIS copies found belong to a watershed council and Forestry, no site
  address), Union and Wasco (no public query service found), Morrow (its
  taxlot layer carries no address or owner), Wallowa (taxlot number only),
  Sherman (none found), Gilliam (a layer with situs addresses exists but is
  hosted under Harney County's account with no description or date: not
  used). Statewide options checked and ruled out: the state's address points
  (1.9 million points, but the parcel id is blank in every county) and
  Forestry's tax lots (display only, no query). NEXT: add one when an OM
  from those counties arrives and a service turns up.

## Steph's batch of 23 OMs (12-16, parent 1879e117) -- the ledger is in

- 18 read, 5 already sent; all done in under 6 minutes, 15-60 s each, about
  $0.31 an OM. Ledger over 24 OMs (with the 6 before): 16 complete; 9 took a
  second look, which fixed 4.
- 8 not complete: 3 false alarms (Trymax, Vista Hills, Walnut Manor: utility and
  fee income printed BELOW the "effective gross income" line); 1 real misread
  (The Drake: rents printed as ranges, the low end taken, $16,080 a year short);
  3 with no financials in the PDF at all (Huber Terrace, North Willamette,
  Duplexes on 119th); 1 with no asking price and only a pro forma (Eastwood).
- Fixed 12-16, on feature/om-intake: income below the line counts; a range with
  its monthly total takes the average (new sixth part of a `unit` line); a unit
  count in words ("six") is read. After deploy, re-read those five with
  `scripts/om_reread_email.py`: 900b0934 (Trymax), b1216af3
  (Vista), 8b887b8b (Walnut Manor), 1c09265a (Drake), 64468a71 (119th).
- Steph 12-16 on ranges: "We use the income statement as the truth and just map
  a rough idea of how it breaks down by unit": one line per unit type, its count,
  an average rent; the types add up to the statement's rent (its line totals when
  printed, else the middles of the ranges scaled to fit). Built.
- Steph 12-16 (Walnut Apartments 48452bdc): the statement's 5% vacancy and its
  two other-income lines left Occupancy and Other income blank. Now worked out
  when blank (`app/services/om_derived.py`, marked "The OM prints no figure:
  ..."): other income = the sum of its lines; occupancy = 100% less the
  vacancy, on rent or on rent and other income, whichever gives a round
  percent. New check: rent + other income - vacancy = EGI. Existing OMs:
  `scripts/om_fill_derived.py --apply` after deploy (dry run 12-16: 30 fields
  on 17 OMs).
- LIVE 12-16 (b2c7a984d, merged 077121a98, deployed, smoke PASS, prod E2E 5/5):
  the five re-read -- Trymax, Vista, Walnut Manor, The Drake all 6/6 tie (Drake
  rents 1,095 / 1,485 / 1,661.67 / 1,895 = $216,000); 119th still has no
  financials. `om_fill_derived.py --apply` filled 29 fields (Walnut: other
  income $32,840, occupancy 95). Ledger now 20 of 24 complete.
- Steph 12-17 ANSWER: slice 4, one-click create -- "the important part is I
  need to be able to apply a financing model (pre-saved config) before
  creation". Pre-saved config = Scenario Templates (Settings; model
  `scenario_templates`, applied by `app/exporters/template_apply.py`). Live has
  ONE template, "RJ Rollup" (06-16, acquisition), carrying repeated pieces (2
  grants, 4 deferred developer fees, 2 float earnings). BUILDING on
  feature/om-intake.
- Steph 12-17 on the timeline: "have user input an offer date and then have
  the default settings apply the future steps and their timing".
- BUILT 12-17 (feature/om-intake): review page has Financing template (user
  default, else org default, preselected), Offer date (today) and "Build the
  deal" next to "Set up step by step" (the old wizard path). Build =
  template applied before the GP/LP preload; timeline from
  resolve_timeline_defaults anchored on the offer; OM lines written by
  `app/services/proforma_lines.py` (shared with the import step); Deal Setup
  finished by `finish_deal_setup` (moved out of the wizard's last step);
  Calculate; lands on the builder. Templates now carry debt sizing mode.
  Code: `app/services/om_build.py`; tests `tests/api/test_om_build.py`.
  LIVE 12-17 (0fe8fede8, merged 65da8d135; gate + smoke pass; prod E2E
  test_email_om_review 6/6 and test_deal_lifecycle 8/8). The Build button
  itself was NOT pressed on production (it makes a real deal from Steph's
  OM); the first real press is Steph's. NEXT in this item: slice 5, the
  broker email -- after item 285 (Steph 12-17: Freddie first).
- (was) ASKED Steph 12-16: which slice next. Recommended: slice 4, one-click create
  with the financing template (most OMs are now complete), then 5 (broker note).

## 12-21: slice 5 built, slice 3 is next (Steph GO)

- BUILT (finance/om-broker-note): the broker note. `app/services/om_broker_note.py`
  turns the "Not in the OM" list into a short email body (greeting with the
  broker's first name, the property, one line per thing asked, each asked once:
  a T12 answers the totals, expense lines and NOI together). Shown on the review
  page under the checks with Copy and "Open in my email" (a mailto link to the
  broker's address; nothing is sent by the app), and added to the "OM read"
  email, which still goes only to `OM_NOTIFY_TO`. A table that does not add up
  stays a question for Steph, never the broker.
- Steph 12-21: GO on slice 3, every model the OM prints: read each set (T12
  actuals, annualized current, pro forma) separately, recommend one with a
  one-line reason, Steph picks on the review page, the others become alternate
  scenarios on the deal (her 12-13 rule). Next on this item.

## 12-21 slice 3 design (finance/om-models; approved 12-21)

What the corpus shows (60 of `om-test-batch-2026-12`, text only): about half
print more than one set, nearly always side by side on one page: Current vs
Pro-Forma (The Drake p14), Current vs Budget / Projected (Powell p13: the rent
roll has a "projected" rent column too), Actual T-12 vs Pro-Forma (907 15th
p11, where the T-12 shows $0 for several lines: a partial set). Three sets
(T-12 + annualized current + pro forma) are rarer (Eagles Lair, Lund Village).

**Reading (one call, as today).** The current / in-place set is read exactly
as now, unprefixed, so a one-set OM reads and stores the same as before.
Added to `instructions()` (new `MODEL_INSTRUCTIONS`):
- `model | 1 ; <its name as printed> ; current` for the set just read (kind
  `actual` when it is the trailing actuals, `pro forma` when only a pro forma
  is printed, as the rule already says).
- For each OTHER set the OM prints (at most 3 more; a multi-year projection is
  one set, its first full year): `model | 2 ; Pro-Forma ; pro forma`, then that
  set's numbers on lines prefixed with its number, cited like the rest:
  `m2.gross_rent`, `m2.other_income`, `m2.vacancy_loss`,
  `m2.effective_gross_income`, `m2.operating_expenses`, `m2.noi`,
  `m2.cap_rate`, `m2.replacement_reserve`, and `m2.income | ...` /
  `m2.expense | ...` lines in the same form as today's. A number a set does
  not print is left out (never borrowed from another set, never estimated).
- When there is more than one set: `recommend | m<n> ; <one-line reason>`.
  Guidance (question 1 below): lean to the numbers the property earns today.
Parser: `_LINE` accepts the `m<n>.` prefix; `parse_reply` returns the models
(name, kind, their fields and lines) beside today's fields/lines.
`verify` / `verify_lines` box each model's numbers on their pages unchanged.

**Per model.** Each model = the shared fields (price, units, address...) with
its own deal-shaping fields, the shared rent roll, and its own income and
expense lines. `om_rent.settle_rents` / `settle_taxes` and `om_checks.report`
run once per model, so each model's unit rents add up to ITS statement's rent
(Steph 12-16: "the income statement is the truth"; a pro forma's units carry
pro forma rents) and each has its own ticks. The default (model 1) keeps
today's second look; see question 2 for the others.

**Storage (migration 0169, `inbound_emails.om_models` JSONB, NULL = one set /
read before this).** `{"recommended": n, "reason": "...", "picked": n|null,
"models": [{"n", "name", "kind", "totals": {gross_rent, other_income,
vacancy_loss, effective_gross_income, operating_expenses, noi, cap_rate},
"checks": CheckReport.as_dict()}]}`. Model 1's fields and lines stay as today's
`EmailDealSuggestion` rows (unprefixed) and `om_checks` stays model 1's report
(inbox board, ledger, ready email unchanged). Models 2+ store their fields and
lines as suggestion rows with the prefix (`m2.noi`, `m2.om_unit_1`,
`m2.om_expense_3`; units copied per model with that model's fitted rents), so
boxes, pages and quotes work the same. Nothing that looks up exact paths
(create-deals, `om_derived`, merge, ledger) sees them; `om_merge` is taught to
skip the prefixed rows; `om_derived` runs per model.

**Review page.** Only when `om_models` holds 2+ models: a "Sets of numbers in
the OM" box above the checks, one column per model (name as printed, kind,
rent, other income, vacancy, EGI, expenses, NOI, cap rate, "5 of 6 checks
tie" with the misses), the recommended one marked "Claude recommends" with its
reason, a radio `om_model` on each, the recommended one preselected. The
deal-shaping field rows and the rent roll / income / expense sections are
rendered once per model (model 1 with today's input names; model n with the
`m<n>.` prefix); a few lines of script show only the picked model's block, so
the page looks like today's with a switch on top. Every model stays editable.
Old readings render exactly as today.

**Creating the deal.** `create-deals` reads `om_model`: the picked model's
inputs become the deal's fields and lines (`_om_line_result(form, prefix)`),
the others become `(name, lines)` alternates; `om_models["picked"]` is saved
for the ledger.
- Build the deal: build the picked scenario as today (named "Base Case" as
  now), then for each alternate copy it with the builder's existing variant
  copy (`create_deal_copy` in `ui_model_builder.py`, its body moved into a
  service function that does not commit, the route calling it), name the copy
  after the model ("Pro-Forma (OM)"), write that model's lines on the copy
  (`write_proforma_lines`, which replaces the unit mix, income and OpEx), re-seed
  the standard OpEx and reserve lines as `add_to_deal` does, then Calculate
  every scenario. The copies show as the builder's variant tabs.
- Step by step: the picked model's lines go to the import step as now; the
  alternates are parked in Redis beside them (`proforma:scenario:<id>:om_alternates`,
  7 days like the rest) and made, the same way, when Steph finishes Deal Setup
  (`deal_setup_wizard_complete`), so each copy carries the financing and
  timeline Steph set. Popped once, so a re-run does not copy again.
- Joining an existing deal as another property: see question 3.

**"OM read" email.** One line when there are 2+ models: "The OM prints 3 sets
of numbers: Current, T-12 Actuals, Pro-Forma. Claude recommends T-12 Actuals:
<reason>."

**Tests.** tests/services: parser (prefixed lines, model lines, recommend,
one-set reply unchanged), per-model checks and rents. tests/api: review page
with and without models; Build makes the picked scenario + one variant per
alternate with its own lines; step-by-step parks the alternates and the wizard
finish makes them; an old reading unchanged. E2E (collect only): the switch
and columns on a stored OM with several models, skipped when none exists.

**Questions for Steph (12-21; the coordinator answered all three A, consistent with Steph's rules, and is telling Steph).**
1. Which set should Claude lean to when recommending? (A, recommended) what
   the property earns today -- the actual trailing year or the current rents --
   with the broker's projection only when it is all there is; (B) whichever set
   is most complete; (C) the broker's projection.
2. When one of the extra sets does not add up on its own, should Claude look
   again? (A, recommended) yes, in the same single second look as today (at
   most one extra read per OM, a few cents); (B) no, just show it as not
   adding up.
3. When the OM is added to a deal that already exists (as another property),
   the other sets cannot become their own versions without copying the whole
   existing deal. (A, recommended) use only the set picked and list the others
   in the deal's notes; (B) copy the whole deal once per other set.

## 12-21 slice 3 as built (finance/om-models, not yet released)

- Reader (`om_reader.py`): `MODEL_INSTRUCTIONS` appended to the prompt;
  `parse_all` returns the other sets (`OmModel`: name, kind, own fields and
  income / expense lines) and `recommend`; `parse_reply` is unchanged for
  model 1. Each other set is boxed, checked on its own statement
  (`om_checks.report(statement_only=True)`: expenses, NOI, EGI, cap rate; the
  rent roll checks stay model 1's) and joins the one second look; its copy of
  the rent roll is fitted to its own rent (`om_rent.fit_to_rent`).
- Storage: migration 0169 `inbound_emails.om_models` (NULL for one set);
  other sets' rows stored with the `m<n>.` prefix (`_persist_om_models`, also
  in `scripts/om_reread_email.py`); `om_derived` works out each set's other
  income; `om_merge` skips the prefixed rows.
- Review page: "Sets of numbers in the OM" box (totals, checks, Claude's pick
  preselected with its reason), each set's own boxes and lines behind the
  switch; the inbox board marks "N sets".
- Deal: built on the picked set; every other set becomes an alternate scenario
  named "<set> (OM)" via the builder's variant copy (now `copy_scenario` in
  `ui_model_builder.py`, shared with the Copy button) with its own lines, all
  calculated. Step by step: parked in Redis, made when Deal Setup finishes.
  Joining an existing deal: only the picked set; the others listed in the
  property's notes. The "OM read" email has one line naming the sets and the pick.
- Tests: tests/services/test_om_models.py, tests/tasks/test_email_ingest_om_models.py,
  tests/api/test_om_models.py; E2E `test_an_om_with_several_sets_of_numbers_lets_steph_pick_one`
  (skips when no OM on the board has several sets).
- After release: OMs already read have one set stored; re-read one with
  `scripts/om_reread_email.py` (an API call: Steph's say) to see its sets.
