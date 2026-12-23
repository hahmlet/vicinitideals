# 332. GREEN lots that no longer exist in the newer county lot map

[Claude] [scan: YES -- 2 GREENs off, 6 to re-screen] Status: BUILT f1b6d1c3, in flats/rel29 (not live).

**What:** the screen uses the 2026-10-01 lot map; in the 2026-11-14 map 8
Multnomah GREENs are gone. Cut into lots too small for the building, take off:
`1S1E32BA  -06300`, `1S2E19DD  -00800`. Re-screen on the new map: `1S2E14AC  -06200`,
`1S3E24AA  -02500`, `1N2E29CC  -10200`, `1N2E29CC  -10800`, `1N2E29CC  -10900`,
`1S2E20AA  -00400`. Size changed: `1S119BC00800`, `1S123DD04302`.

**Build:** a release step that compares every GREEN with the newest lot map we
hold and holds back any lot that is gone or shrank, so a full map refresh is not
the only cure. Clackamas and Washington too.
