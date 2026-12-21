# 315. Two loans both set to "size it for me" each fill the whole gap

**Status:** OPEN 12-20, found while rebuilding the NYC deal (a test-setup slip left two
fixed loans marked auto-size on their project link).

**What.** With two debt sources marked auto-size (gap fill) on one project and no other
sizing limit, `compute_cash_flows` sized EACH to the full funding gap: $89.07M of uses got
$178.14M of loans, and both loans' interest and fees were charged. The UI sets the link's
`auto_size` from the loan, so a user reaches this only by ticking auto-size on two loans.

**Pending decision (Claude, small):** confirm whether the app flags sources above uses for
this case; if not, either size the second gap-filler to what the first leaves, or show a
soft flag. Test: two auto-size loans on one project, total loans = uses (or a flag shown).
