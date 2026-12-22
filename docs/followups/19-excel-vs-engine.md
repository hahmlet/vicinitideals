# 19. Excel export vs the engine -- one disagreement left: the Pro Forma skips the legacy per-deal expense settings.

19. [Claude] [scan: NO] **Excel Pro Forma skips the legacy per-deal expense
   settings.** (a) loan payoff, (b) IRR timing and (c) Pro Forma basis are
   done: (a) ad5c91603 (live 12-12); (b) + (c) on finance/export-19bc
   (Steph 12-21: IRR "monthly, like the site"; Pro Forma "stabilized
   year"). Left, (d): the Underwriting Pro Forma reads expenses only from
   the deal's expense lines (and, since item 280, the old management
   percent). The older per-deal settings the engine still charges --
   property tax (`OperationalInputs.property_tax_annual`), insurance
   (`insurance_annual`), cost per unit (`opex_per_unit_annual`) -- are not
   on the sheet, so a deal that still carries them shows a higher NOI than
   the app ($8.6k vs $75k of expenses on the standard test deal,
   `tests/conftest.py::seed_deal_model_with_financials`). No deal made in
   the app today sets them; the Pro Forma tests zero them. Fix would be a
   labelled row per setting in the Operating Expenses bullets
   (`_build_uw_proforma` in app/exporters/investor_export.py, like
   `_hidden_management_rows`), grown to the stabilized month, plus
   Assumptions Block G inputs; or a ruling that no live deal uses them and
   the item is dropped. The "NOI in the app" check row flags such a deal
   (CHECK) in the meantime.
