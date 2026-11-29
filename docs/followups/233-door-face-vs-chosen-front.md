# 233. Owner's-choice / entrance corner fronts: the drawn doors are not tied to the street taken as the front

[Claude] [scan: YES -- possible false GREEN]

Found 2026-11-29 by the rel14-c lane (Canby): where `front_lot_line_corner` is `owner` (Beaverton, Gladstone, Happy
Valley, Milwaukie, Sandy, Troutdale) or `entrance` (Fairview), the screen picks the front street, but the door search in
the drawing lets the doors face ANY street the lot touches. A plan can therefore take street A as the front (A's yards)
while the doors face street B -- and in codes where the front is the street the entrance faces, B is the front, so the
lot can pass on the wrong yards. Fix: a plan in those places passes only if its drawn door face is on the street taken
as the front (else try the other front, else the worse answer). Verify the claim first (corner.py / draw.py door search).
Lane rel14-d; Canby can then move from `worse` to the owner reading.
