"""What a stored row says of the pod's two forms once its answer is finished
(FOLLOWUPS 364).

The screen records both forms -- one apartment building on the one lot, four
townhouses on four unit lots -- part way through
(:func:`flats.ingest.quadfit.forms_record`), and its later checks, and the
holds the county map puts on a finished row (:mod:`flats.ingest.cemetery`,
:mod:`flats.ingest.lot_map`), read the answer kept and not the record: 569 live
lots turned RED or YELLOW still read as working on the lot page and in the Lots
filter. :func:`finished` makes the record say what the row says. It is asked
where a row is written with its colour (:func:`flats.ingest.quadfit.row_for`)
and again where the loader stores it (``scripts/flats_load_bridge.py``
``result_checks``), so nothing comes after it, and a row carried from an older
run is put right without a new screen. It reads the colour and changes none.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

#: The two forms, as the lot page and the Lots filter name them.
APARTMENT = "apartment"
TOWNHOMES = "townhomes"
#: On a form's record: its own answer came out better than the lot's finished
#: one, so the checks that settled the lot were never run on it.
UNFINISHED = "unfinished"
#: The townhouse form's own note, which no form's record repeats.
LAND_DIVISION = "LAND-DIVISION"

#: On the record of both forms: how many of the row's :data:`HOMES` homes have
#: a street their front doors face as drawn, where that is fewer than all and
#: the zone asks it of each townhouse (FOLLOWUPS 519). Absent, nothing is known
#: against the townhouse form.
DOOR_HOMES = "door_homes"
#: On the record of a lot that works as townhouses only, whose homes' doors do
#: not all face the street: how many do not. Moves no colour; kept so the lots
#: can be counted for the colour question it leaves open (FOLLOWUPS 519).
DOORS_SHORT = "doors_short"
#: On the record of both forms: how many of the :data:`HOMES` homes would have the
#: street line their zone asks of each new lot, where that is fewer than all, or
#: :data:`NOT_MEASURED` (:mod:`flats.ingest.unit_lots`, FOLLOWUPS 615).
LOT_LINES = "lot_lines"
NOT_MEASURED = "not_measured"
#: The homes in the pod's row of townhouses.
HOMES = 4

_RANK = {"green": 0, "yellow": 1, "red": 2}


def works_as(apartment: bool, townhomes: bool) -> str:
    """Which forms work, as one word: ``both``, ``apartment``,
    ``townhomes`` or ``neither``."""
    if apartment and townhomes:
        return "both"
    if apartment:
        return APARTMENT
    if townhomes:
        return TOWNHOMES
    return "neither"


def finished(
    forms: Mapping[str, Any] | None,
    colour: str,
    binds: Sequence[Mapping[str, Any]],
    flags: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """``forms`` as a row of ``colour``, missing ``binds`` and carrying
    ``flags``, leaves it. The form the lot wears (``kept``) says what the row
    says, and so does the other where it was the same answer. The lot wears
    the better form, so another one recorded better than the row is one the
    later checks were never run on: ``unknown``, marked :data:`UNFINISHED`,
    and never said to work. One no better keeps its own reasons."""
    if not forms:
        return None if forms is None else dict(forms)
    worn: dict[str, Any] = {"colour": colour}
    if colour != "green":
        worn["binds"] = [dict(b) for b in binds]
        worn["flags"] = [dict(f) for f in flags if f["code"] != LAND_DIVISION]
    out: dict[str, Any] = {}
    for name, form in forms.items():
        if isinstance(form, Mapping):
            if name == forms.get("kept") or form.get("screened") is False:
                form = {**worn, **({"screened": False} if form.get("screened") is False else {})}
            elif _RANK.get(form.get("colour"), 3) < _RANK.get(colour, 1):
                form = {"colour": "unknown", UNFINISHED: True}
        out[name] = form
    _doors_checked(out)
    _lines_checked(out)
    out["works_as"] = _works(out)
    return out


def _works(forms: Mapping[str, Any]) -> str:
    return works_as(*((forms.get(f) or {}).get("colour") == "green" for f in (APARTMENT, TOWNHOMES)))


def with_lot_lines(forms: Mapping[str, Any], homes: int | None) -> dict[str, Any]:
    """The finished ``forms`` of a row whose new lots were asked their street line at
    the assign step: ``homes`` have it, None where it was not measured. Kept on the
    record, so :func:`finished` says the same when the row is stored."""
    out = {**forms, LOT_LINES: NOT_MEASURED if homes is None else homes}
    _lines_checked(out)
    out["works_as"] = _works(out)
    return out


def door_words(homes: int) -> str:
    """The lot page's sentence for a row whose townhouses' doors do not all
    face the street (:data:`DOOR_HOMES`)."""
    some = "None" if homes <= 0 else f"Only {homes}"
    return (
        f"{some} of the {HOMES} homes' front doors would face the street; "
        "this zone needs each townhouse's door to."
    )


def line_words(homes: Any) -> str:
    """The lot page's sentence for a row whose new lots would not all have the
    street line the zone asks of each (:data:`LOT_LINES`)."""
    if homes == NOT_MEASURED:
        return "whether each home's new lot would have the street line the zone asks was not measured"
    some = "none" if homes <= 0 else f"only {homes}"
    return f"{some} of the {HOMES} homes' new lots would have the street line the zone asks of each"


def _lines_checked(out: dict[str, Any]) -> None:
    """``out`` with the townhouse form no longer working where its new lots would not
    all have their street line (:data:`LOT_LINES`). A label: a row that works as
    townhouses alone is held by :mod:`flats.ingest.unit_lots`, and is left here."""
    homes = out.get(LOT_LINES)
    if homes is None or (homes != NOT_MEASURED and homes >= HOMES):
        return
    if all((out.get(f) or {}).get("colour") == "green" for f in (APARTMENT, TOWNHOMES)):
        out[TOWNHOMES] = {"colour": "yellow", "binds": [], "flags": [], LOT_LINES: homes, "reason": line_words(homes)}


def _doors_checked(out: dict[str, Any]) -> None:
    """``out`` with the townhouse form no longer working where the drawn plan
    stands fewer than all :data:`HOMES` homes' doors toward a street and the
    zone asks it of each (:data:`DOOR_HOMES`, written by
    :func:`flats.ingest.quadfit.finished_forms`; FOLLOWUPS 519). A label, not
    a colour: where the apartment form works too, the townhouse form's record
    is YELLOW with the reason; where the townhouses are all that works, the
    record is left and only marked (:data:`DOORS_SHORT`), for a colour
    question this does not answer. A record without the count reads as
    before, and a second pass changes nothing."""
    homes = out.get(DOOR_HOMES)
    if isinstance(homes, bool) or not isinstance(homes, int) or homes >= HOMES:
        return
    town, flat = out.get(TOWNHOMES), out.get(APARTMENT)
    if not isinstance(town, Mapping) or town.get("colour") != "green":
        return
    if isinstance(flat, Mapping) and flat.get("colour") == "green":
        out[TOWNHOMES] = {
            "colour": "yellow",
            "binds": [],
            "flags": [],
            DOOR_HOMES: homes,
            "reason": door_words(homes),
        }
    else:
        out[DOORS_SHORT] = HOMES - homes


__all__ = [
    "APARTMENT",
    "DOORS_SHORT",
    "DOOR_HOMES",
    "HOMES",
    "LAND_DIVISION",
    "LOT_LINES",
    "NOT_MEASURED",
    "TOWNHOMES",
    "UNFINISHED",
    "door_words",
    "finished",
    "line_words",
    "with_lot_lines",
    "works_as",
]
