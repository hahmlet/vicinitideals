"""Portland lots whose only street nobody's crews keep up: YELLOW (FOLLOWUPS 608).

"Triplexes and fourplexes are prohibited on lots that do not have frontage on a
maintained street" (Portland 33.110.265.E, all five single-house zones R20 to R2.5;
the RM, commercial and campus zones have no such sentence, only cottage clusters
do). The city renewed the ban for 2027 and a state law may overrule it, so Steph
ruled "Yellow" (rulings.yaml ``2026-12-30-portland-unmaintained-street-yellow``).
The unincorporated pockets Portland's code governs carry the same sentence.

The city's map of who keeps up each street (:mod:`flats.geom.street_upkeep`) is laid
over the street lines the screen read, here at the assign step, so it needs no scan:

* a lot with enough of one kept street in front of it passes, whatever its other
  streets are (:attr:`~flats.geom.street_upkeep.Frontage.kept`);
* a lot on a private road or drive passes, as the code says of "a private street that
  connects to a maintained street": Steph, 2026-09-30, "All private streets we care
  about are connected to maintained streets". That is not known where the lot also
  fronts a street the city does not keep up, or where such a street is the nearest one
  the map has, and the lot is held;
* a lot whose street the map says is public land the city does not keep up is held
  YELLOW (:data:`NOT_MAINTAINED`);
* so is one whose street is not on the map, is a county's or a park's by it, or whose
  kept stretch only touches the lot's corner (:data:`UPKEEP_UNREAD`).

A RED row is left alone, and nothing here opens a lot.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from flats.geom import street_upkeep
from flats.geom.street_upkeep import KEPT, NO_RECORD, NOT_KEPT, PRIVATE, UNREAD, Frontage
from flats.ingest.holds import held as hold_rows

PLACES = frozenset({"or/multnomah/portland", "or/multnomah/_unincorporated"})
ZONES = frozenset({"R20", "R10", "R7", "R5", "R2.5"})
NOT_MAINTAINED, FLAG = "STREET_NOT_MAINTAINED", "ACCESS-STREET-NOT-MAINTAINED"
UPKEEP_UNREAD, UNREAD_FLAG = "STREET_UPKEEP_UNREAD", "ACCESS-STREET-UPKEEP-UNREAD"

BARRED = (
    "The city's records show no city, county or state upkeep of the only street this lot fronts. Portland does not allow a "
    "fourplex on such a street, and renewed that rule for 2027. A state law may overrule it, but expect the permit desk to say no"
)
ASK = (
    "Portland allows a fourplex only on a lot that fronts a street the city, a county or the state keeps up. Ask the city "
    "who keeps this one up before buying"
)


def why(front: Frontage) -> tuple[str, str] | None:
    """The reason a lot with this ``front`` is held and the words for it, or None
    where it passes."""
    if front.kept:
        return None
    if front.enough(PRIVATE) and not front.ft(NOT_KEPT):
        if front.joins is None or front.joins[0] == KEPT:
            return None
        return UPKEEP_UNREAD, (
            f"This lot is on a private road, and the nearest street on the city's map, {front.joins[1]}, is one the map does "
            f"not show the city keeping up. {ASK}"
        )
    if touch := front.ft(KEPT):
        at = f" ({', '.join(front.streets.get(KEPT, ()))})"
        return UPKEEP_UNREAD, (
            f"A street that is kept up{at} runs along only {max(1, round(touch))} ft of this lot's street line, by the city's "
            f"map, and that may be the map's own error. {ASK}"
        )
    if front.ft(NOT_KEPT) and front.ft(NOT_KEPT) >= front.ft(UNREAD) + front.ft(NO_RECORD):
        return NOT_MAINTAINED, BARRED
    if front.ft(UNREAD):
        at = ", ".join(front.streets.get(UNREAD, ()))
        return UPKEEP_UNREAD, f"The city's records say the city does not keep up the street this lot fronts ({at}), and not whether anyone else does. {ASK}"
    return UPKEEP_UNREAD, f"The city's map of who keeps up each street does not show the street this lot fronts. {ASK}"


def asked(frame: Any) -> set[str]:
    """The lots of the assign ``frame`` the rule reaches: in its zones, and not RED."""
    ours = frame["layer_id"].isin(PLACES) & frame["zone"].isin(ZONES) & (frame["colour"] != "red")
    return {str(t).rstrip() for t in frame.loc[ours, "TLID"]}


def plan(table: Mapping[str, Mapping[str, Any]], tlids: Iterable[str], green: Iterable[str],
         upkeep: street_upkeep.Upkeep | None = None) -> dict[str, tuple[str, str]]:
    """TLID -> why it is held and the words, for each of ``tlids`` that is. ``table`` is
    :func:`flats.ingest.window_check.street_table`'s: a lot with two readings of its
    lines passes on both or not at all. A ``green`` lot with no line read is held; any
    other lot with none is held already, for having no street."""
    from flats.ingest.window_check import AGAIN

    upkeep = upkeep or street_upkeep.load()
    green = set(green)
    read: list[tuple[str, Mapping[str, Any]]] = []
    for t in sorted(set(tlids)):
        row = table.get(t)
        if row is not None and row.get("edges_json"):
            read.append((t, row))
            if row.get(AGAIN):
                read.append((t, row[AGAIN]))
        elif t in green:
            read.append((t, {}))
    out: dict[str, tuple[str, str]] = {}
    fronts = upkeep.fronts((row.get("edges_json"), row.get("street_kind_json")) for _t, row in read)
    for (t, _row), front in zip(read, fronts, strict=True):
        if not front.feet and t not in green:
            continue  # no street line at all: another check's to say
        if (said := why(front)) is not None and (t not in out or said[0] == NOT_MAINTAINED):
            out[t] = said
    return out


def run(frame: Any, quadfit_dir: Path | None) -> tuple[Any, dict[str, list[str]]]:
    """The assign ``frame`` with every such lot held, and the lots by reason. With no
    ``quadfit_dir`` there is no street line to read, and every GREEN is held."""
    from flats.ingest.window_check import street_table

    lots = asked(frame) if len(frame) else set()
    if not lots:
        return frame, {NOT_MAINTAINED: [], UPKEEP_UNREAD: []}
    green = {str(t).rstrip() for t in frame.loc[frame["colour"] == "green", "TLID"]} & lots
    said = plan(street_table(quadfit_dir, lots) if quadfit_dir else {}, lots, green)
    got: dict[str, list[str]] = {}
    for reason, code in ((NOT_MAINTAINED, FLAG), (UPKEEP_UNREAD, UNREAD_FLAG)):
        frame, got[reason] = hold_rows(frame, {t: w for t, (r, w) in said.items() if r == reason}, code, reason)
    return frame, got
