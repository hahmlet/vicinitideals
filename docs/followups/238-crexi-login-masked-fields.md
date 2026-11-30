# 238 -- Crexi hides year built, APN, NOI, parking from logged-out scraping

**Status:** offered 2026-11-30; waits on Steph (does the team have / want a Crexi account for the scraper?).

**Context.** On 2026-11-30 Steph saw Crexi listings with no units or sqft. Cause: Crexi
stopped sending `summaryDetails` around 2026-09-11; facts moved to a label-keyed `details`
dict. Fixed in 0e8be57e (mapper reads `details`; units/cap rate also taken from the short
"| 6.75% CAP | 23 Units" description) and backfilled 285 of 364 rows via
`scripts/backfill_crexi_details.py --write`. Also fixed the nightly stale-listing archive
crash (2fa26120).

**What is still missing.** Crexi masks these for logged-out users ("****"): Year Built
(163/163 masked in the last 30 days), APN (159), NOI (115), Cap Rate row (114; description
covers most), Parking (86), Price/SF, Occupancy, Price/Unit, Net Rentable SF, Pro-forma.

**What a fix needs.** `crexi_username` / `crexi_password` exist in config (empty on VM 114).
`_authenticate()` gets a token but the token is only used for search; `_fetch_listing_bundle`
fetches detail without it. A fix = set creds in VM 114 `.env` + send the bearer token on the
detail call + check a real authed detail response unmasks these rows. Risk: Crexi account
terms / rate-limit on an account. Test: fake-session test that the detail GET carries the
Authorization header.
