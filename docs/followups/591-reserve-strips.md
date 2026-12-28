# 591. Reserve strips missed at the end of 'missed' streets

**Tags:** [Claude] [scan: YES -- possible wrong GREENs] For rel39, branch flats/reserve-strips-591.

Found 2026-12-28 (Greens-38). 1S2E15AB  -01600: a 3 ft by 40 ft lot owned by the city (1S2E15AB  -01312) lies across the whole end of SE 116th, so the lot does not touch that street (ruling 2026-12-23-strip-between-lot-and-street). Its entry in missed_streets.jsonl calls it a street.

**Do:** compare every new street line in missed_streets.jsonl with the county lots for thin strips; correct entries; list lots that move.

**Same branch:** SE 84th at 1S2E04CB  -07800: clear asphalt 10 to 11 ft wide stops about 11 ft short of where the truck is placed; hose 154.6 ft of 155. Read as paved in part (street_surface_read.csv, ruling 2026-12-25); check the other lots that rest on that street end.
