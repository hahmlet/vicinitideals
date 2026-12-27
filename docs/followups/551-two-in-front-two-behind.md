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

## Scope, written 2026-12-27 and set aside (read on flats/rel35-fixes ba15512f7; nothing built)

Order: (1) 2 front + 2 back; (2) 1 front with the parking beside it + 3 back; (3) 1 front sideways + 3 back.

**What assumes one building.** Deep: the search for one rectangle with lane and court (`fit/rectangle.py` Fitter.fit, fit_beside; `score/screen.py` fit_for); the drawing's one `building` ring (`fit/draw.py`, `fit/kept_plan.py`; about 110 reads in 33 files, 39 in quadfit.py); parking between (`score/paper.py` court_depth, side_court; `fit/turning.py`; `ingest/side_drive.py`); steps, floor and doors (`ingest/foundation_cap.py` facts_for, `foundation/place.py`, `foundation/doors.py`). Medium: design footprint (`designs/model.py`), hose to the worst of two with each blocking the other's route (`quadfit.fire_checked`, `fit/fire.py`), slope, street doors and front maximum. Small: wall gaps (`ingest/wall_openings.py`, add building to building), flags, lot page. Density: none. Townhouse retry: off (a lone home is not a townhouse).

**Slices.** 1 city rules table (second reader agrees; after the 2027 texts load, 249). 2 plan holds a list of buildings, still one used (full sweep identical; after clean-up Part A). 3 hose, steps, slope, doors, walls per building (hand-drawn plans; after B1). 4 layout 1, parking between, price-gated, never better than YELLOW (sample read, no lot worse). 5 layout 1 may be GREEN (every GREEN read). 6 layout 2. 7 layout 3 (needs side door 179 and parking 549). 8 layout 1 without parking (needs 549). Size: slices 2, 3, 4 each like the lower floor (528); 5 to 8 each like the side door (179); 1 is reading.

**Rules to read by city.** One building or attached homes in stored text: Portland (33.910), Happy Valley, Oregon City, Estacada; Cornelius mixed; any arrangement in Gresham, Beaverton, Milwaukie, Tualatin, West Linn, Fairview, Forest Grove, Gladstone. Distance between buildings mostly unread. Back doors, courtyard, open space, parking in front. Hose: with parking between, the far wall is about 93 ft behind the front yard line, deeper than the end-on building (corrects the note above). Fire separation is state building code: unrated walls need 3 ft each side of an imaginary line (2023; 2026 unread).
State law from 2027-01-01: "attached or detached ... in any configuration"; no density cap for a quadplex and no larger setbacks than a house in large cities; a building more than half hidden behind a dwelling is exempt from the street entrance rule: layout 1's back pair is, the back three of layouts 2 and 3 are NOT (33 and 42 percent hidden). Parking not behind a dwelling at most half the frontage: layout 2 needs about 76 ft of frontage, which the shape test did not ask. Medium cities: duplexes only. Our stored August rule is headed "Draft Amendments": use the filed text.

**Scan time.** About 32,000 of 280,000 fit REDs are at or under $100k a home; the cheap shape test leaves about 4,800 (layouts 1 and 2 with parking) or 13,200 (no parking). 4,800 is roughly 120 to 150 processor-hours. The price gate decides what is tried, never the colour; no-price lots are tried.

**Factory questions for Steph.** Buildings of 1, 2 and 3 homes with finished ends? Street door and windows on the front home's 25 ft end? Doors on either long side per building? Crane over or past the front building, clear width? Cost of two foundations and two utility sets? Smallest courtyard you would sell? Two floor heights?

**False GREEN risks.** A check that reads only the front building; cars and people not fitting between (test: 43 ft pad, 7 ft drive; our own court is 47 ft before steps); state law read too widely.
