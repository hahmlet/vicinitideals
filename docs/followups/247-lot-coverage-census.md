# 247. Lot coverage census (12-05): close the gaps it found

[Claude] [scan: YES for (b)(c); NO for (a)(d)] Steph 12-05: "accuracy in the numbers, traceability to its reasoning, and
coverage of all lots and all rules". Read-only census of live run 142:
../vicinitideals-worktrees/lot-coverage-census.md (queries and scripts inside, so it can be re-run).

Headline: 656,383 county records; 587,815 lots in run 142; 497,127 answered (5,659 G / 23,273 Y / 468,195 R);
90,688 unanswered but SHOWN YELLOW (outside the UGB 62,822; switched off 13,955, almost all Lake Oswego; not encoded
13,423 in Forest Grove, Molalla, North Plains, Banks, Gaston and Barlow; no zone 252; unencodable 213; pocket 23).
275,103 reds were carried forward from rel11-era packages (every live G/Y was screened under rel16).

(a) **Traceability:** no reason stores its citation on the lot (0 of 91 in the sample; 394,676 red reasons carry no
    source). Lane reason-cites (12-05): attach doc#line / ruling id / measurement marker to every reason, plus a guard
    test; fix the 3 mapped-resource misses; move Portland Main Street refs out of Python. Zero colour change.
(b) **Flag lot assumed:** 4,680 G/Y. Lane flag-shape (12-05): measure pole and body from the polygon.
(c) **Driveway spacing not read:** 4,571 G/Y. Scout street-class-scout (12-05) for city street-class maps, then
    an encoder lane.
(d) **Numbers:** the 90,688 unanswered lots count as YELLOW in totals. Show them as "not screened (reason)", not
    yellow. Copilot-able once the place is found.
(e) Smaller unmeasured holds (census top 25): max front setback reach 1,218 (reading), soil class 1,207 (data),
    side-yard parking code-silent 1,168 (Steph ruling?), planted parking strip 1,138 (reading).
(f) Not counted above: every live answer rests on UNSIGNED rules (433,942 measured; 319 ambiguous). Signing is a
    separate, bigger question.
North Plains, Banks and Gaston stay out (Steph, HUMAN_TODO 25D). Forest Grove and Molalla wait on HUMAN_TODO 28/29.

**12-05 progress:** (a) reason-cites ab80e3fa4 (163 B/row keys); (b) flag-shape beb8ea152 (4,084 cleared); (c)
street-class-maps a466abb6b (Hillsboro, Canby, Cornelius); (d) mostly moot after Steph's UGB/LO ruling
(unscreened-colours 8aecf6031). Wave 2 lanes on the top-25 holds: holds-pdx (front max street, plan districts, drive
setback street, neighbour exception), holds-reading (parking strip OAR, rule ambiguous, historic unsettled),
holds-lotdims (width/depth on the code's line), holds-traces (Rockwood, street end, Beaverton frontage, access street).
FIRE-DEAD-END (801) -> 245 q16. SIDE-YARD-PARKING-SILENT (1,168) stays per Steph 11-05.

Lead from access-street-400 (12-05): 24 held lots have a public street within ~55 ft with nothing private between, mostly a dead end
meeting the lot -- s4 misses that frontage kind (possible wrong YELLOWs). Lots in ../vicinitideals-worktrees/access-street-400.lots.csv.
(c) cont. driveway-unread-2 (12-05): biggest remaining unread cause = frontages at street ends, short stubs, cul-de-sac bulbs.
