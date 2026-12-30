# 583. The lot page's car count ignores the plan's own parking court

**Tags:** [Claude] [scan: YES -- display only, no colour]

Found 2026-12-28 (Redrawn-38). `seats()` in flats/score/screen.py counts stalls without the plan's own longer or wider court. In rel38 1,969 GREENs (1,945 Portland) say 0 cars seated against 4 required; live rel37 has 150. Colours are not affected. List on LXC 137: /root/redrawn38/green_seated_below_charged.csv.

- Page fix in rel38: flats/seat-count-583.
- Proper fix: pass the plan's court size into `seats()`; needs those lots re-screened. Any later scan.
