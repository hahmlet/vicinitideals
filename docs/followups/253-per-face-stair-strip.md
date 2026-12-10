# 253 -- Per-face stair strip [Claude]

**What.** `StairRoom.lot_ft` keeps one stair strip as deep as the worst door's run on BOTH long faces
(`flats/fit/draw.py` `StairLot` / `_stairs_bad`, "uniform ... the cautious side"). Ruling
`2026-11-20-stair-room-reserved` says the strip is as deep as THAT FACE's precast steps need.

**Why.** Wrong REDs. Geometry-leftovers lane (12-09, hand-off
`../vicinitideals-worktrees/geometry-leftovers.handoff.md` case (b)) found 8 of 43 sampled stair-room
REDs have hits on one face only and could open: back face 1S126AA14400, 22E20CA00300, 22E20DB07200,
22E17BA00203; front face 1N231AC00103, 1S125AA02100, 1S113CC02400. About 10-20 lots in production.

**Where.** ~5 files in core placement: StairRoom fields, `stair_room_of` need per face, `next_room`,
`stair_lot_of`, draw `_stairs_bad` and its listing. Touches every lot that keeps stair room.

**Safety.** Cannot make a false GREEN: every final placement is re-checked door by door by
`stair_room_of`; a hit widens the room again or reads RED.

**Test.** Unit test per face on the one-face sample lots; bound the stair-room lot set and read the moves.

Coordinator call 12-09: queue as its own item (scan lane), pack after rel19.
