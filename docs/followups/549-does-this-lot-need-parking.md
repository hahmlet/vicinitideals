# 549. A per-lot answer to "do we need parking here?"

**Tags:** [Claude] [scan: NO for the trial]

**Status:** STARTED 12-26 (Steph: yes, as a parallel investigation): Portland trial, working folder ../vicinitideals-worktrees/parking-need-549/; no scan, no product code yet.

Steph 12-26 asked whether this can be known systematically (walkability score, street parking supply, a metric of our own, others' work).

Evidence found 12-26: Portland's January 2025 middle housing progress report (efiles.portlandoregon.gov/record/17159748, pages 32 to 35): 64 of 86 duplex, triplex, fourplex and cottage cluster projects permitted 8/2022 to 7/2023 had no off-street parking (22 had some); developers cite lack of space. King County's Right Size Parking calculator: about 200 apartment buildings, seven variables, R-squared 81 percent; apartments, not infill, and no curb supply. Bay Area parking census: street supply from curb length less unparkable parts. No sale-price study of homes with and without parking found.

Offered: three bands (no parking needed / probably not, with a note / needs parking) from (1) may the city require it (held), (2) curb room near the lot: curb length less driveways and corners, street width (Portland curbs and paving held; parked cars countable on aerial photos), (3) likely cars per home: census car ownership by neighbourhood, distance to groceries and transit (transit held). Test it against where Portland builders did and did not build parking, and what those homes sold for. Pilot Portland only; the suburbs have no such evidence yet. A walkability score alone is too coarse and says nothing about curb room.

**Steph's frame, 12-26 (use this order, it replaces the three equal parts above):** not "a quarter mile to transit": people do not sell a car because a MAX stop is near. "We know they'll want a car, so can they park on the street, if not, can we convince them to go without, if not, do we build the parking." So: assume a car per home; ask the curb first (room near the lot against cars already parked there overnight); only where the curb is full ask whether daily life works without a car; else charge the lot for the parking, and test fewer homes to make room for it (548). Transit distance alone never answers it.

**Steph's addition, 12-26: collect the formal parking studies filed with developments and by cities, as islands of good data.** Checked the same day, copies in ../vicinitideals-worktrees/parking-need-549/ (outside git):
- Portland 2012 (efiles Record/5629974), eight inner buildings with little or no parking, every street within two blocks counted: peak 28 to 75 percent full, none over the 85 percent line where a space gets hard to find; 72 percent of 115 surveyed households own a car, two thirds of those park on the street; 0.5 to 1.2 cars a home; owning a car did not differ by whether the building had parking.
- PBOT Cully and 57th (counts June 2025, summary March 2026): 512 spaces, 29 percent full at the average peak hour within a block, but single block sides up to about 90.
- Found, not readable by script: Milwaukie residential occupancy study (link dead for scripts), Tualatin exhibit E (refused), Beaverton Exhibit 3.11 (not opened). NW Parking District yearly counts exist.
Use: within about two blocks take the counted figure; elsewhere use the studies to test our own estimate. Record date, hours, area, space length (Portland's 2012 study used 15 ft a space; use 20 to 22).

**Curb method (from Steph's other agent, sound):** curb length less driveways with 3 to 5 ft each side, corners 20 to 30 ft, hydrants 10 ft each side, bus stops; divide by 20 to 22 ft; count parked cars on several dates of public aerial photos. Paid curb data (INRIX, HERE, Parknav, CurbIQ) not needed for a pilot. PBOT's parking slot layer is metered and special spaces, not house streets. Google Earth for spot checks by eye only.

**Free sources checked 12-26:** RLIS aerial photos every year 2013 to 2025, streets, sidewalks, bus stops (no pavement edge or hydrant layer); PBOT signs 196,064 (code and arrow), permit zones 22, curbs, paving; OpenStreetMap parking tags on about 3 percent of Portland streets, 3 of 3,700 in Gresham; no public CDS feed found; San Francisco's census used 17 ft a car (test 17, 20, 22).

**Steph, 12-26: the street's build is not the question, a place to park is.** "Can someone park their car nearby?" A bad street with room beats a good street without. So curb, paving and sidewalk never score; they only bound how many cars fit, and gravel shoulders where people park count. The answer is free spaces within a short walk of the door at night. Exception: permit zones our owners could join. Mapillary (Steph: near complete in Multnomah, good in Washington, poor in Clackamas) shows cars on the street with a date and time.
