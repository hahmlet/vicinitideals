# 214 -- Precast steps standing in a front or side setback (projection allowances not encoded)

Opened 2026-11-21 from the stair-room build (FOLLOWUPS 213, `flats/foundation-fd8` a78c1ade; hand-off
`../vicinitideals-worktrees/foundation-fd8.handoff.md`, section "Setbacks").

## What

The stair-room build keeps every door's precast unit inside the lot and clear of the drawn court and
lane, but not out of the setbacks. A building drawn at the front or side setback line puts its steps
(about 3.2 ft out at one riser, 97 in at six) inside the setback. Codes usually list what may project
into a setback; anything not listed may not. FLATS encodes no projection allowance (`flats/fields.py`
has no field), so a lot can read GREEN with steps where the code limits them. Not new: live screens
have the same exposure (the steps were never modelled before 213).

Grep of the stored codes found allowances in: Happy Valley (dimensional-table footnote, stairways over
30 in high), Wilsonville (note F, a porch 5 ft into the front; 4.127 note B), Clackamas unincorporated
(notes 14, 17, 7), Milwaukie (porch to 5 ft from the line), Sandy (accessory projections). Other
cities not yet read; Portland 33.110/120 projections section to be read.

## To do

1. Reading job, every encoded jurisdiction: what may project into the front, side and rear setbacks,
   uncovered steps/stairs/landings specifically, limits by height and distance. Whole-document grep
   per the absence-claims rule; follow cross-references.
2. Encode as a projection field; the stair-room reserve then also keeps each face's units within the
   allowed projection. Where a code is silent, conservative (steps outside the setback).
3. Bound, move read (each lost GREEN read), release.

Decision pending: none; queue after the 213 release.

## Steph rulings 2026-11-27 (chat)
- Where a code is SILENT on steps (no steps, stairs, porches or decks named as projections), the steps
  ARE allowed in the setback ("Allowed in setback"; replaces the conservative default in step 2 above).
  A section not stored is not silent: fetch and read it.
- A porch/deck/landing allowance counts for the steps ("Yes, count it as a porch").
- Building on flats/step-setbacks (encoder a83bcadc); rulings go in rulings.yaml on that branch.

## 2026-11-29 steps-214 lane
BUILT flats/steps-214 47a31042 (on estacada-tsp): Portland EX, West Linn outside the Willamette Historic District,
Hillsboro MU + South Hillsboro; area-gated step rules. Toward green only. Rides rel15. Hand-off ../vicinitideals-worktrees/steps-214.handoff.md.
Steph questions (batch): (1) Gladstone/Happy Valley/Cornelius/Estacada allowance printed in the accessory-structure section -- count it for house steps? (2) Wood Village "attached to the building" -- do precast steps against the wall count?
