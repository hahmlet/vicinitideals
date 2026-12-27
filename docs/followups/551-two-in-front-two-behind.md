# 551. Four homes as two pairs, one behind the other with a courtyard

**Tags:** [Claude] [Steph: raised it 12-26; no go yet] [scan: YES -- toward green, large]

**Status:** Steph asked 12-27 what it unlocks that the end-on building does not. Shape test only, upper limits: with parking about 12,300 REDs fit this and no single building with parking (1,700 at or under $100k a home); without parking about 48,400 fit this and not the end-on (4,100), and 27,300 the other way round. Script: scratch cmp.py over dd.pkl and fit.pkl. Nothing built; after the January clean-up.

Steph 12-26: some southern cities allow double deep buildings: 2 homes facing the street, 2 behind with no street exposure, a courtyard or parking pad between, driveway up the side.

Shape test (dd.py, turndd.py in ../vicinitideals-worktrees/unit-counts-548/; setbacks only, no steps, slope, fire, open space): 40 ft wide, 25 + gap + 25 deep.
- The 9,044 YELLOWs held by the side door alone: 8,576 fit with a 15 ft courtyard and no parking, 6,101 with a 43 ft parking pad between and a side drive. Of the 1,332 worth 400k or less: 1,245 and 915. Four homes, no side door.
- REDs failing fit (5 percent sample): about 128,000 with the courtyard and no parking, 75,900 at or under 150k a home, 11,900 at or under 100k; about 19,600 with parking between, 11,300 and 2,500. Overlaps the other layouts. A 50 ft lot takes it only without parking.

Law, first read:
- HB 2138 (2025), ORS 197A.420 as amended: a quadplex is "four attached or detached dwellings in any configuration"; a cottage cluster may be attached in groups of up to four round a common courtyard. Cities conform by 2027-01-01, cottage cluster changes by 2028-01-01; a city that has not acted applies the state model code directly (OAR 660-046 as adopted 2026-08).
- State model code, large cities, entry orientation: a detached structure more than half hidden from the street by a dwelling is exempt from the street-facing entrance rule.
- Portland's stored text still defines a fourplex as one structure with shared walls (33.910) and asks 6 ft between homes in a cottage cluster (33.110.265.G). Whether the city has changed it must be checked. 249's build did not cover the detached plex.

To check before any build: which cities' own text differs after 2027-01-01; fire hose to the far wall of the back pair (about 75 to 85 ft in, no deeper than today's end-on building); wall rating between buildings; open space; setting the back pair by crane; two foundations; how a 50 ft lot with no parking sells (549).

**Mixed layouts, Steph 12-27 (1 front 3 back, 3 and 1, front homes sideways):** shape test on the same sample (mix.py, mixsum.py in ../vicinitideals-worktrees/unit-counts-548/), REDs, all lots / at or under $100k a home. No parking: one building fits 161,800 / 15,600; two pairs add 39,900 / 3,800; all four mixed layouts together add 5,400 / 500 more, nearly all from one sideways in front and three behind. With parking: two pairs or one building 25,800 / 3,200; one in front with the parking beside it and three behind adds 23,300 / 2,000; three in front and two sideways in front add almost nothing on top. Upper limits; parking beside the front home is barred in some places. Coordinator pick: build the two-building placement once, with two pairs, 1+3 with parking beside, and 1 sideways + 3; skip the rest.
