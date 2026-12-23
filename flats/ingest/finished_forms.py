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
    out["works_as"] = works_as(*((out.get(f) or {}).get("colour") == "green" for f in (APARTMENT, TOWNHOMES)))
    return out


__all__ = ["APARTMENT", "LAND_DIVISION", "TOWNHOMES", "UNFINISHED", "finished", "works_as"]
