# 236. Clackamas ZDO 709 water-quality areas: streams the map leaves out are not caught

[Claude] [scan: YES -- possible false GREEN]

From rel15-notes (2026-11-30): ZDO 709 says some protected water-quality areas are not on the map. The flag uses
Metro's stream map as a stand-in, so a lot beside an unmapped stream is not caught. Fix: add NHDPlus HR streams
(already loaded for Canby/Sandy/Estacada on flats/gaps-205-207, now in rel15) as a second source for the 709 flag in
unincorporated Clackamas, YELLOW only, at the 709 buffer width read from the text. Count the newly flagged greens.
Hand-off: ../vicinitideals-worktrees/rel15-notes.handoff.md.
