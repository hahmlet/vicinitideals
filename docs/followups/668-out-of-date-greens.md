# 668. Live GREENs last scanned before release 42 may be out of date

**Tags:** [Claude] [scan: YES -- about 11,100 live GREENs]

Found 2026-12-31 by Pack-45. 1S2E01CC -09400 is GREEN live on a plan drawn by release 37's code; releases 42 to 44 draw it YELLOW (front walk). Scans since then asked only the lots each change was expected to touch. In a random check of 160 live GREENs, one moved, so a few dozen of the 11,100 older answers may be wrong.

**Do:** rescan every live GREEN answered by code older than release 42, on release 46's code; read each GREEN lost; count the lots that stay GREEN on a changed plan. Then ask which release's change list missed them, so the next one does not.
