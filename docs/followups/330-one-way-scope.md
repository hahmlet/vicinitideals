# 330. A rule that can only tighten should not re-screen lots already RED

[Claude] [scan: NO, makes every later scan shorter] Status: open, lane RUNNING.

**What:** the scope tool (`python -m flats.ingest.reach scope`) takes every lot of
a place whose place-wide rules changed. The 322 rule (no parking ahead of the
building in five silent codes) only adds a ban, so a RED lot can only stay RED,
yet the tool asked for 163,647 lots on 12-23 where 22,067 could move. 141,580 of
them were already RED and in for that reason alone; trimmed by hand
(`/root/rel28_scope/trim.py` on 137).

**Build:** the scope tool says, per changed rule, whether the change can only
tighten (a ban added, a minimum raised, a maximum lowered, nothing loosened) and
then leaves RED lots out of that reason; every other reason still brings them in.
A field whose direction is not declared counts as both ways (today's behaviour).
Say in reach.json how many were left out and why. The control sample must be able
to catch a wrong direction: draw part of it from the lots left out this way.

**Test:** a tightening edit leaves REDs out, a loosening edit and an undeclared
field do not; an edit that does both does not.
