# 254 -- End-wall window gap on zero-setback sides [Claude]

**What.** When a side line has a zero setback, placement can hug it (0.42 ft seen). ORSC R302.1 then
reads the end-wall openings RED. Placement should keep the 3 ft gap that lets end-wall windows stand
(or try it before calling RED).

**Why.** Wrong REDs. Exposed (not caused) by the geometry-leftovers front-jog fix (826b1c8f4): 1N3E31DC
-09200 and -09300 (NE Couch, Gresham SC through lots) go Y->R once their sides read as real sides.
Other zero-side-setback zones may carry the same miss today. Hand-off
`../vicinitideals-worktrees/geometry-leftovers.handoff.md`.

**Ship with** geometry-leftovers in rel19, so the jog fix does not land 2 wrong REDs.

**Test.** The two Couch lots read YELLOW/GREEN with a >=3 ft end gap; a lot that cannot keep 3 ft still
reads RED. Bound: every zero-side-setback lot.

Coordinator call 12-09.
