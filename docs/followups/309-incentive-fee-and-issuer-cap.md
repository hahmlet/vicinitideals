# 309. Two bond-deal terms the app cannot enter yet

**Status:** found 12-20 by the official-statement rebuilds (308,
tests/engines/test_os_rebuilds.py); offered to Steph.

1. *Incentive management fee from leftover cash.* Elliot Baymeadows and
   Paddock Club pay the property manager 1% of project revenues from
   "Available Cash Flow", after the Class A bonds, with a floor ($2,500 a
   month less the regular 2.5% fee). The app's fee behind a junior loan
   (`leftover_cash.fee_after`) is a fixed yearly amount only.
2. *An issuer fee's yearly dollar cap.* Paddock's issuer fee is 1.5 bp of
   bonds outstanding, at least $500 and never more than $10,000 a year.
   A loan's yearly fees (`source.annual_fees`) take a rate, not a floor or
   cap.

Both would be generic settings, default off (today's behaviour), each with
an engine test and the rebuilds updated to enter them.
