# 559. The Hand-off page takes over 30 seconds to open

**Tags:** [Claude] [scan: NO]

**Status:** FOUND 12-27 after rel35b: 31 to 35 s, `tests/e2e/test_flats_reading.py` (limit 30 s) failed three times. The host was full (rel36 scan and parking count on 137). Re-run that file once 137 is quiet; if it still fails, speed the page up. No reading-page code changed in rel35b.
