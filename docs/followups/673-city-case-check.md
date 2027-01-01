# 673. City complaint check over every new GREEN

[Claude] [scan: NO]

Past car ground is YELLOW (old_cars in flats/config/retail_land.yaml). Until 2027-01-01 Portland's complaint cases were asked only
in one-off passes, so lots that turned GREEN between passes were never asked. scripts/flats_city_cases.py (flats/rel46) reads all
196,000 complaints in about 3 minutes and lists the strong hits; it caught all 18 car grounds that readers had found by hand.

Done: 306 live hits read, 55 held, 214 noted, 37 clear (rel46.cases/ beside the worktrees). Holds ride rel45.
Left: keep it in the release checklist, every strong hit read before promotion. Trap: the city's lot numbers have no leading zeros.
Zoning cases are not in it. Clackamas and Washington counties publish no complaints; the state company register is asked there.
