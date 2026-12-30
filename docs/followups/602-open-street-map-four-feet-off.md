# 602. The OpenStreetMap roads and the 398 position fix

**Tags:** [Claude] [scan: rel40 carries the joint mend]

Found 2026-12-29 (Pack-34). 398 (12-23) moved this layer's position in the settings, but the layer was never fetched again, so the unmoved map is in use. It was first thought to be 4 ft off. Measured against the middle of the gap between lots, and Portland's curbs:

- Our map sits 1 to 1.7 ft east and 0.7 to 1.8 ft south of the truth; the moved one 2 to 2.5 ft west and 0.2 to 1.2 ft north. The moved one is nearer on only half the streets (W 186 of 383, M 220 of 440, C 128 of 247). Metro's own lines are within 0.7 ft.
- **Decision (coordinator):** keep today's map; take the shift off this layer in the fetch settings, else January brings the moved map in.
- 402 GREENs tried on the moved map: 1S123DD10400 and 1S201BC08400 fell, held in rel39. Both may be the moved map's error; both go in rel40's scan with a reader.
- Joint mend in rel40: where two road pieces meet, take the class when both agree, else the stricter. 16 lots change reading, 2 GREEN (1S110DA05400, 1S114DD02010).
- To check the same way: the station-land and Cedar Mill files, a sample of the overlay maps 398 moved, and 586's photo offset (all the same distance).
