"""The YELLOW holds the region's owner of record puts on a lot (FOLLOWUPS 397).

:mod:`flats.geom.owner_record` reads the record; this step puts its holds on
the assign rows, by :func:`flats.ingest.holds.held`: a RED row is left alone.

* a lot whose RED school or park outline the record took away: outline and
  owner disagree (``OUTLINE_OWNER_DISAGREE``);
* a lot an association owns, or a public body owns bare (``OWNER_NOT_PRIVATE``);
* a lot a school, hospital, utility or railroad owns, unless it is an ordinary
  one the owner pays tax on (``INSTITUTION_OWNS_LOT``, FOLLOWUPS 506);
* a lot inside its school's or hospital's own land use site, taxed or not
  (``LOT_IN_INSTITUTION_SITE``, FOLLOWUPS 609);
* a housing authority's land, RED taken away or not, built or bare
  (``HOUSING_AUTHORITY_LAND``, the scan's own reason: a row the scan already
  held for it is not held twice).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from flats.geom import owner_record
from flats.ingest.holds import held


def _reason(kind: str) -> str:
    if kind == owner_record.HOUSING:
        return owner_record.HOUSING_AUTHORITY_LAND
    return owner_record.INSTITUTION_OWNS_LOT if kind in owner_record.INSTITUTIONS else owner_record.OWNER_NOT_PRIVATE


def plan(
    lot_rows: Iterable[Mapping[str, Any]], lifted: Mapping[tuple[str, str], tuple[str, str]], rules: owner_record.Rules
) -> dict[str, dict[str, str]]:
    """Per reason, TLID -> the flag's words. ``lifted``: ``(county, TLID)`` ->
    what the record made of the lot's RED, and what had made it RED."""
    layer = f"the region's tax lot layer, {rules.retrieved}"
    holds: dict[str, dict[str, str]] = {
        owner_record.OUTLINE_OWNER_DISAGREE: {}, owner_record.OWNER_NOT_PRIVATE: {},
        owner_record.INSTITUTION_OWNS_LOT: {}, owner_record.HOUSING_AUTHORITY_LAND: {},
        owner_record.LOT_IN_INSTITUTION_SITE: {},
    }
    for (_county, tlid), (answer, was) in lifted.items():
        if answer == owner_record.OUTLINE:
            holds[owner_record.OUTLINE_OWNER_DISAGREE][tlid] = f"{was}, but {layer}: a private owner, and a taxable value"
        elif answer == owner_record.HOUSING:
            holds[owner_record.HOUSING_AUTHORITY_LAND][tlid] = f"{layer}: a housing authority owns the lot ({was})"
    for row in lot_rows:
        if (found := owner_record.not_private(row, rules)) is not None:
            kind, why = found
            holds[_reason(kind)].setdefault(str(row["tlid"]).rstrip(), why)
        if (site := owner_record.case_site(row, rules)) is not None:
            holds[owner_record.LOT_IN_INSTITUTION_SITE][str(row["tlid"]).rstrip()] = site
    return holds


FLAGS = {
    owner_record.OUTLINE_OWNER_DISAGREE: owner_record.OUTLINE_FLAG,
    owner_record.OWNER_NOT_PRIVATE: owner_record.NOT_PRIVATE_FLAG,
    owner_record.INSTITUTION_OWNS_LOT: owner_record.INSTITUTION_FLAG,
    owner_record.HOUSING_AUTHORITY_LAND: owner_record.HOUSING_FLAG,
    owner_record.LOT_IN_INSTITUTION_SITE: owner_record.SITE_FLAG,
}


def hold(frame: Any, holds: Mapping[str, Mapping[str, str]]) -> tuple[Any, dict[str, list[str]]]:
    """The assign ``frame`` with every lot of ``holds`` that is not RED held,
    and the lots each reason held."""
    done: dict[str, list[str]] = {}
    for reason, lots in holds.items():
        said = {
            str(t).rstrip()
            for t, reasons in zip(frame["TLID"], frame["reasons"], strict=True)
            if str(t).rstrip() in lots and reason in str(reasons or "").split(",")
        }
        frame, done[reason] = held(frame, {t: why for t, why in lots.items() if t not in said}, FLAGS[reason], reason)
    return frame, done
