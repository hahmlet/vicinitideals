"""A lot whose fire hose was never measured, said on the lot (rel34 reading L).

The screen measures the hose's route on the drawn plan (:func:`flats.ingest.
quadfit.fire_checked`). Where the drawing stands no building a route could run
to, and the plan is held short of GREEN by something else already, it leaves
the check out: the colour was not going to rest on it. The row then lists
``fire_access_ft`` among its unchecked and no flag says so, and a lot opened
from RED to YELLOW reads as if the hose were fine (1S304CB13000, 1,174 lots of
release 34).

So the last step before the map puts MEASURE-FIRE-ROUTE on each such row that
is not RED (:func:`held`). It is the last gate as well: with the flag a row is
YELLOW whatever its colour was, so no lot whose hose nobody measured is ever
GREEN, by whichever step it came to be. A row that says why its hose is
unchecked (:data:`SAID`) is left alone.
"""

from __future__ import annotations

from typing import Any

from flats.ingest.holds import hold
from flats.ingest.lot_map import HOLD_COLUMNS

CHECK = "fire_access_ft"
FLAG = "MEASURE-FIRE-ROUTE"
REASON = "FACT_UNOBSERVED"
#: The flags a row whose hose is unchecked already says so with.
SAID = (
    FLAG, "FIRE-DEAD-END", "FIRE-NARROW-STREET", "FIRE-GRAVEL-STREET", "FIRE-ROAD-UNCLEAR", "FIRE-WIDENED-STREET",
)
SOURCE = "the fire hose was not measured on this plan: the lot is held on something else and its drawing gives no route"


def unsaid(row: Any) -> bool:
    """Whether ``row``, not RED, leaves the hose unchecked and says nothing of
    it."""
    if row["colour"] == "red" or CHECK not in str(row["unchecked"] or "").split(","):
        return False
    said = str(row["flags"] or "")
    return not any(f'"{code}"' in said for code in SAID)


def held(frame: Any) -> tuple[Any, list[str], list[str]]:
    """The assign ``frame`` with each row :func:`unsaid` held YELLOW with
    :data:`FLAG`; those lots, and the ones of them that were GREEN."""
    ask = frame.index[(frame["colour"] != "red") & frame["unchecked"].fillna("").str.contains(CHECK, regex=False)]
    at = [i for i in ask if unsaid(frame.loc[i])]
    if not at:
        return frame, [], []
    green = sorted({str(frame.at[i, "TLID"]).rstrip() for i in at if frame.at[i, "colour"] == "green"})
    rows = [hold({c: frame.at[i, c] for c in (*HOLD_COLUMNS, "design")}, FLAG, REASON, SOURCE) for i in at]
    frame = frame.copy()
    for c in HOLD_COLUMNS[1:]:
        frame[c] = frame[c].astype(object)
        frame.loc[at, c] = [r[c] for r in rows]
    return frame, sorted({str(r["TLID"]).rstrip() for r in rows}), green


__all__ = ["CHECK", "FLAG", "SAID", "held", "unsaid"]
