# 325. Lots held by two or more placement holds at once are never searched

[Claude] [scan: YES -- toward green]

## What
907 YELLOW lots in rel27 carry two or more holds that a different placement could clear (front maximum + court in the
front yard 135, doors + court 74, ...). The court search and the doorstep search start only when their own hold stands
alone. Found by Sizer-2 (../vicinitideals-worktrees/sizer-greens-2.md). 907 is a ceiling, not a trial result.

## Next
One search that looks for a plan clearing every placement hold together; a plan counts only if the whole screen passes it.
