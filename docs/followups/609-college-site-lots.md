# 609. A school's own lot inside its campus case reads as an ordinary lot

**Tags:** [Claude] [scan: NO -- assign step]

Found 2026-12-30 (FG10-Mult). 514, 520, 526 and 654 S Palatine Hill Rd and 565 S Riverside St: taxed, classed as homes, not in a campus zone, but the city's case map draws them inside the college site. PCC 33.815.040.B lets such a site add 2,000 sq ft without review; our building is 4,000. PCC 33.815 and 33.820 are not in the library: fetch and read whether a lot can leave the site. Then the rule: a school's lot inside its own case site = YELLOW (flats/geom/owner_record.py L200-L208).

**Built 2026-12-30** (hand-off `../vicinitideals-worktrees/college-site-609.handoff.md`).
**Asked Steph:** 60 GREENs sit inside a church's own approved site with no school (5431 NE 20th Ave, 3728 SE 34th Ave), about 16 at $100k a home or less. PCC 33.815/33.820 let a site add only 2,000 sq ft without a review; four homes are about 4,000. The lot may leave the site if the church's approvals still hold; nobody has read those. The 2026-10-06 ruling keeps church land screened. Pick: YELLOW. Switch: add `church` to `hold.case_sites.held` in owner_records.yaml.

**STEPH 2026-12-31:** "If the land just needs church approval, nthats called a sale and so that doesn't govern color". **Read the same day** (Church-Read, `../vicinitideals-worktrees/church-614-read.md`): a separate legal lot leaves the church's site by right since June 2020 (33.815.040.B.1) unless the church's own approval suffers; losing more than one stall or 4% of its car park needs a discretionary city review. Coordinator call: 17 live GREENs (16 church car parks and 11225 NE Prescott St), 9 at $100k a home or less, YELLOW by name in rel44; the 17 lots the church stands on stay GREEN. Left: two of the 60 not named; whether state housing law defeats the car-park review.

**Outside Portland, read 2026-12-31** (`../vicinitideals-worktrees/church-park-read.md`): in all nine places read, a church needs a city or county review to give up its approved car park, though none but Oregon City still requires the stalls. Coordinator call: YELLOW. One live GREEN changes, 1645 Elm St, Forest Grove (rel45). Clackamas is the weakest: if the county holds no approved plan for 15655 SE Johnson Rd, 15621 would be GREEN.
