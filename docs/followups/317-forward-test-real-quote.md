# 317. Forward test: build a live deal and compare to the lender's real quote

**Status:** OFFERED 12-21, waits on Steph having a real Freddie (or other lender) quote or term sheet.

**Why.** Every Freddie check so far was backward: a closed deal's own final numbers typed in,
and the app's payments, fees, reserves and junior order matched the documents (Crenshaw, NYC
PACT, Clipper Cove, Elliot, Paddock). That proves the arithmetic, not the prediction. The loan
size the app gives depends on Freddie's real sizing rules and fee rates, which are still
placeholders (credit enhancement + servicing 0.67%, coverage 1.25 / 1.10 combined), and on the
rents and costs typed in. The disclosure reports showed real deals missing their own projections
badly (Palmera year-1 NOI 60% of projection; Forest View 21-26% vacancy vs ~9.5%).

**What.** When Steph has a lender quote or term sheet for a real deal: build it in the app from the
quote's terms, before the lender sizes it if possible, then compare loan amount, coverage, rate,
fees and reserves line by line; log every difference with page and figure; fix only clear bugs;
replace the template placeholders with the quote's figures (Steph's call).
