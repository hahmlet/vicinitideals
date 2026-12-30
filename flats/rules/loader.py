"""Load the jurisdiction hierarchy off disk into validated :class:`Layer` objects.

Layer identity comes from the file's path under ``config/jurisdictions``:

===========================================  ==========================================
path                                          layer id
===========================================  ==========================================
``or/_state.yaml``                            ``or``
``or/41051-multnomah/_county.yaml``           ``or/41051-multnomah``
``or/41051-multnomah/_unincorporated.yaml``   ``or/41051-multnomah/_unincorporated``
``or/41051-multnomah/4159000-portland.yaml``  ``or/41051-multnomah/4159000-portland``
===========================================  ==========================================

Directory names carry a Census GEOID prefix for humans; the authoritative GEOID
is joined from TIGER at ingest and never hand-typed here.

Errors accumulate rather than short-circuiting — porting a jurisdiction should
surface every problem in one pass, not one per run.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from flats import kept
from flats.rules.conditions import (
    ACROSS_STREET_CONDITIONS,
    CONDITIONS,
    DRAWN_CONDITIONS,
    NEIGHBOUR_ZONE_CONDITIONS,
    PARK_CONDITIONS,
)
from flats.rules.fields import (
    DESIGN_HEIGHT_FT,
    DESIGN_STORIES,
    DWELLINGS,
    SQFT_PER_ACRE,
    field,
)
from flats.rules.definitions import parse as parse_definitions
from flats.rules.net_area import DEDUCTIONS, NetArea
from flats.rules.model import (
    CROSSREF_OUTCOMES,
    DrawnArea,
    FreewayRuling,
    LotZone,
    POCKET_ZONE_FROM_MAP,
    ZONE_RULING_OUTCOMES,
    NeighbourRule,
    ORCA_UNIT_TYPES,
    ParkRule,
    ClearVision,
    PrivateDriveRuling,
    SightRule,
    SetAside,
    ZoneRuling,
    READING_OUTCOMES,
    WORD_OUTCOMES,
    LAYER_META,
    ZONE_META,
    Amendment,
    CodeDocument,
    Incorporation,
    Layer,
    LotWidthShare,
    Parity,
    Preempt,
    Provenance,
    Reading,
    Ruling,
    Status,
    Value,
    Band,
    Variant,
    Wanted,
    Zone,
)

CONFIG_ROOT = Path(__file__).resolve().parents[1] / "config" / "jurisdictions"
#: Where a layer's traced areas live (``drawn_areas``, :class:`DrawnArea`).
AREAS_ROOT = CONFIG_ROOT.parent / "areas"
#: The one coordinate system a traced area may be drawn in: quadfit's, so a
#: lot and the area are compared without a projection in between.
AREA_CRS = "EPSG::2913"

_PROV_KEYS = ("cite", "url", "retrieved", "quote", "clause", "drawn", "read_by", "read_on", "via")
_REVIEW_KEYS = ("status", "reviewer", "reviewed", "preempts")


def _prov_args(src) -> dict:
    """Provenance keyword arguments, absent keys included as None.

    Every key is passed even when the YAML omits it, so a value that inherits
    half its provenance from `cite_default` still gets a complete Provenance.
    `drawn` is the exception: it is a flag, not a string, and pydantic will not
    read a missing one as False on its own.
    """
    args = {k: src.get(k) for k in _PROV_KEYS}
    args["drawn"] = bool(args["drawn"])
    return args


class RuleLoadError(Exception):
    """One or more rule files failed to load. Carries every problem found."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        joined = "\n  - ".join(problems)
        super().__init__(f"{len(problems)} rule problem(s):\n  - {joined}")


def _layer_id(path: Path, root: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    # `_state` / `_county` name their parent directory; anything else is its own node.
    if parts[-1] in ("_state", "_county"):
        parts = parts[:-1]
    return "/".join(parts)


def _kind_for(layer_id: str, stem: str) -> str:
    if stem == "_state":
        return "state"
    if stem == "_county":
        return "county"
    if stem == "_unincorporated":
        return "unincorporated"
    return "city"


def _parse_values(
    raw: dict[str, Any],
    cite_default: dict[str, Any] | None,
    where: str,
    problems: list[str],
    wanted: list[Wanted] | None = None,
    zone: str = "",
) -> dict[str, Value]:
    """Turn a mapping of field name → (scalar | full object) into Values.

    A value with no ``quote`` does not become one. It has a citation naming a
    chapter and nothing in the store that says the chapter states it, which
    means nobody has read it against the code — and FLATS screening on a number
    nobody read is the failure the whole provenance chain exists to prevent. It
    goes to ``wanted`` instead, and becomes work rather than an answer.
    """
    out: dict[str, Value] = {}

    def _borrows(node: Any) -> bool:
        return isinstance(node, dict) and (
            node.get("same_as") is not None or node.get("offset_from") is not None
        )

    # A value stated as equal to another resolves against the block it sits
    # in, so it is parsed after everything that block might lend it. Sorting on
    # a bool is stable, which leaves the file's own order intact otherwise --
    # and the file's order is what a reviewer reads.
    for key, node in sorted(raw.items(), key=lambda kv: _borrows(kv[1])):
        large_city_only = False
        residential_use_only = False
        try:
            field(key)
        except KeyError as exc:
            problems.append(f"{where}: {exc.args[0]}")
            continue

        if isinstance(node, dict) and ({"pct_of_lot_width", "pct_of_lot_depth"} & set(node)):
            # A share of the lot's width is a number only once a lot is in
            # hand, and a base standard is read with none -- the rules table
            # and the paper lot both print it. WDC 4.113(.02)A.2 states its
            # share for corner lots in one lot band, which is a variant.
            problems.append(
                f"{where}.{key}: 'pct_of_lot_width' is a number only on a lot — "
                f"state it as a variant, under the condition(s) and band it applies to"
            )
            continue
        if isinstance(node, dict) and (
            {"value", "exempt", "per_dwelling", "sqft_per_unit", "per_units",
             "spaces_total", "acres", "metres", "acres_per_dwelling", "per_height_ft",
             "floor_ft", "same_as", "step_back", "qualified_by", "stories",
             "from_top_degrees", "width_to_depth", "offset_from", "plus_ft"}
            & set(node)
        ):
            body = dict(node)
            value = body.pop("value", None)
            exempt = bool(body.pop("exempt", False))
            per_dwelling = body.pop("per_dwelling", None)
            sqft_per_unit = body.pop("sqft_per_unit", None)
            # Clackamas ZDO 1012.08(C): net acreage over the District Land
            # Area, "multiply the result by 80 percent". The page prints the
            # area and the percent and never the product.
            of_pct = body.pop("percent_of_it", None)
            per_units = body.pop("per_units", None)
            width_to_depth = body.pop("width_to_depth", None)
            spaces_total = body.pop("spaces_total", None)
            acres = body.pop("acres", None)
            metres = body.pop("metres", None)
            acres_each = body.pop("acres_per_dwelling", None)
            per_height = body.pop("per_height_ft", None)
            from_top = body.pop("from_top_degrees", None)
            floor_ft = body.pop("floor_ft", None)
            same_as = body.pop("same_as", None)
            offset_from = body.pop("offset_from", None)
            plus_ft = body.pop("plus_ft", None)
            step_back = _parse_step_back(
                body.pop("step_back", None), f"{where}.{key}", problems
            )
            raw_measured_on = body.pop("measured_on", None)
            measured_on, measured_on_cite, measured_on_quote, acre_sqft = (
                _parse_measured_on(raw_measured_on, f"{where}.{key}", problems)
            )
            large_city_only = body.pop("large_city_only", False)
            residential_use_only = bool(body.pop("residential_use_only", False))
            net_area = _parse_net_area(raw_measured_on, f"{where}.{key}", problems)
            qualified, qualified_cite, qualified_quote = _parse_qualified_by(
                body.pop("qualified_by", None), f"{where}.{key}", problems
            )
            stories = body.pop("stories", None)
            plus_per_story = body.pop("plus_per_story_ft", None)
            story_ft, story_ft_cite, story_ft_quote = _parse_story_ft(
                body.pop("story_ft", None), f"{where}.{key}", problems
            )
            unless = body.pop("unless", ()) or ()
            only_when = body.pop("only_when", ()) or ()
            raw_variants = body.pop("variants", None) or ()
            unknown = set(body) - set(_PROV_KEYS) - set(_REVIEW_KEYS)
            if unknown:
                problems.append(f"{where}.{key}: unknown key(s) {sorted(unknown)}")
            if exempt and value is not None:
                problems.append(
                    f"{where}.{key}: a value states a number or states that the code "
                    f"imposes no such standard, not both"
                )
                continue
            if per_dwelling is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states a total or a per-dwelling "
                        f"figure, not both"
                    )
                    continue
                if not isinstance(per_dwelling, (int, float)) or isinstance(
                    per_dwelling, bool
                ):
                    problems.append(f"{where}.{key}: 'per_dwelling' expects a number")
                    continue
                # The product, computed here rather than typed into the file.
                # A code that says "5,000 square feet for each dwelling unit"
                # never prints 20,000, and a file that did would be citing a
                # sentence for a number the sentence does not contain.
                value = _per_dwelling(float(per_dwelling))
            if sqft_per_unit is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states a density or an area per "
                        f"dwelling, not both"
                    )
                    continue
                if not isinstance(sqft_per_unit, (int, float)) or isinstance(
                    sqft_per_unit, bool
                ):
                    problems.append(f"{where}.{key}: 'sqft_per_unit' expects a number")
                    continue
                if sqft_per_unit <= 0:
                    problems.append(
                        f"{where}.{key}: sqft_per_unit {sqft_per_unit} is not an area"
                    )
                    continue
                # "1 unit per 2,500 sq. ft. of site area" is 17.424 units per
                # acre, and 17.424 is in no ordinance anywhere.
                value = _as_density(float(sqft_per_unit))
                if of_pct is not None:
                    if not isinstance(of_pct, (int, float)) or isinstance(
                        of_pct, bool
                    ) or not 0 < of_pct <= 100:
                        problems.append(
                            f"{where}.{key}: percent_of_it {of_pct!r} is not a percent"
                        )
                        continue
                    value = round(value * of_pct / 100, 3)
            elif of_pct is not None:
                problems.append(
                    f"{where}.{key}: percent_of_it needs the sqft_per_unit it is a percent of"
                )
                continue
            if per_units is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states a rate or the units it "
                        f"is shared between, not both"
                    )
                    continue
                if not isinstance(per_units, (int, float)) or isinstance(
                    per_units, bool
                ):
                    problems.append(f"{where}.{key}: 'per_units' expects a number")
                    continue
                if per_units <= 0:
                    problems.append(
                        f"{where}.{key}: per_units {per_units} is not a count of units"
                    )
                    continue
                # "1 per 2 units" is half a space per unit, and 0.5 is in no
                # ordinance anywhere.
                value = _per_units(float(per_units))
            if width_to_depth is not None:
                if key != "max_lot_depth_ratio":
                    problems.append(
                        f"{where}.{key}: 'width_to_depth' states a minimum lot "
                        f"width/depth ratio, which only max_lot_depth_ratio holds"
                    )
                    continue
                if value is not None or exempt or per_units is not None:
                    problems.append(
                        f"{where}.{key}: a value states a depth ratio or the "
                        f"width/depth ratio it inverts, not both"
                    )
                    continue
                if not isinstance(width_to_depth, (int, float)) or isinstance(
                    width_to_depth, bool
                ) or width_to_depth <= 0:
                    problems.append(
                        f"{where}.{key}: 'width_to_depth' expects a positive ratio"
                    )
                    continue
                # Gresham Table 4.0430 row C: "Minimum Lot Width/ Depth Ratio
                # 0.5 : 1", width divided by depth (4.0431.A). A lot at least
                # half as wide as it is deep is one at most twice as deep as
                # it is wide, and the 2 is printed nowhere.
                value = _width_to_depth(float(width_to_depth))
            if spaces_total is not None:
                # Ahead of the value check, because `per_units` above has
                # already put its quotient in `value` and the conflict a
                # reader needs told about is the two carriers, not the
                # arithmetic one of them just did.
                if per_units is not None:
                    problems.append(
                        f"{where}.{key}: a table states parking per unit or in "
                        f"total, not both"
                    )
                    continue
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states a rate or a count of "
                        f"spaces for the whole building, not both"
                    )
                    continue
                if not isinstance(spaces_total, (int, float)) or isinstance(
                    spaces_total, bool
                ):
                    problems.append(
                        f"{where}.{key}: 'spaces_total' expects a number"
                    )
                    continue
                if spaces_total <= 0:
                    problems.append(
                        f"{where}.{key}: spaces_total {spaces_total} is not a "
                        f"count of spaces — a code that asks for none states "
                        f"'exempt: true'"
                    )
                    continue
                # "two spaces in total" for a Quadplex is half a space per
                # unit, and OAR 660-046-0220 prints 0.5 nowhere.
                value = _in_total(float(spaces_total))
            if acres is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states an area in square feet "
                        f"or in acres, not both"
                    )
                    continue
                if not isinstance(acres, (int, float)) or isinstance(acres, bool):
                    problems.append(f"{where}.{key}: 'acres' expects a number")
                    continue
                if acres <= 0:
                    problems.append(f"{where}.{key}: acres {acres} is not an area")
                    continue
                # "80 acres in the EFU base zone" is 3,484,800 square feet, and
                # 3,484,800 is in no ordinance anywhere.
                value = _in_acres(float(acres))
            if metres is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states a length in feet or in "
                        f"metres, not both"
                    )
                    continue
                if not isinstance(metres, (int, float)) or isinstance(metres, bool):
                    problems.append(f"{where}.{key}: 'metres' expects a number")
                    continue
                if metres <= 0:
                    problems.append(f"{where}.{key}: metres {metres} is not a length")
                    continue
                # Multnomah County's DCM Table 2.2.1 prints a 35.1 m
                # right-of-way, and 115.157 feet is in no document anywhere.
                value = _in_metres(float(metres))
            if acres_each is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states an area outright or per "
                        f"dwelling unit, not both"
                    )
                    continue
                if not isinstance(acres_each, (int, float)) or isinstance(
                    acres_each, bool
                ):
                    problems.append(
                        f"{where}.{key}: 'acres_per_dwelling' expects a number"
                    )
                    continue
                if acres_each <= 0:
                    problems.append(
                        f"{where}.{key}: acres_per_dwelling {acres_each} is not "
                        f"an area"
                    )
                    continue
                # MCC 39.5340(A) divides the site by the underlying district's
                # minimum lot area per dwelling unit, which in Rural Residential
                # is five acres. Four dwellings therefore need twenty, and
                # twenty is a figure the code prints nowhere.
                value = _per_dwelling(_in_acres(float(acres_each)))
            if floor_ft is not None and per_height is None and same_as is None:
                problems.append(
                    f"{where}.{key}: 'floor_ft' is the least a height-"
                    f"proportional or borrowed standard may come to, and there "
                    f"is no 'per_height_ft' and no 'same_as' here for it to floor"
                )
                continue
            if floor_ft is not None and (
                not isinstance(floor_ft, (int, float))
                or isinstance(floor_ft, bool)
                or floor_ft < 0
            ):
                problems.append(
                    f"{where}.{key}: floor_ft {floor_ft!r} is not a distance"
                )
                continue
            if per_height is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states a distance or a ratio of "
                        f"building height, not both"
                    )
                    continue
                if not isinstance(per_height, (int, float)) or isinstance(
                    per_height, bool
                ):
                    problems.append(f"{where}.{key}: 'per_height_ft' expects a number")
                    continue
                if per_height <= 0:
                    problems.append(
                        f"{where}.{key}: per_height_ft {per_height} is not a ratio"
                    )
                    continue
                # "1 ft. for every 2 ft. of building height but not less than
                # 10 ft." is 13 ft for a 26 ft pod, and 13 is printed nowhere.
                value = _off_the_building(
                    float(per_height), None if floor_ft is None else float(floor_ft)
                )
            if from_top is not None:
                if value is not None or exempt or per_height is not None:
                    problems.append(
                        f"{where}.{key}: a value states a distance or an angle "
                        f"off the top of the building, not both"
                    )
                    continue
                if not isinstance(from_top, (int, float)) or isinstance(
                    from_top, bool
                ) or not 0 < float(from_top) < 90:
                    problems.append(
                        f"{where}.{key}: from_top_degrees {from_top!r} is not an "
                        f"angle between the vertical and the horizontal"
                    )
                    continue
                # ZDO 1005.02(L): "a 60-degree angle line from the top of the
                # structure", and "b x .267 (tan 15 degrees)" says the angle
                # is measured from the vertical. 45 feet for a 26 ft pod,
                # printed nowhere.
                value = _off_the_top(float(from_top))
            if stories is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states feet or a count of "
                        f"stories, not both"
                    )
                    continue
                if (
                    not isinstance(stories, (int, float))
                    or isinstance(stories, bool)
                    or story_ft is None
                ):
                    problems.append(
                        f"{where}.{key}: 'stories' expects a number and a "
                        f"'story_ft' block saying how tall a story may be"
                    )
                    continue
                # "2 1/2 stories" at "not more than 10 feet" a story is 25
                # feet, and 25 is printed nowhere.
                value = float(stories) * float(story_ft)
            elif story_ft is not None:
                problems.append(
                    f"{where}.{key}: 'story_ft' says how tall a story is, and "
                    f"there is no 'stories' here for it to multiply"
                )
                continue
            if same_as is not None:
                if value is not None or exempt:
                    problems.append(
                        f"{where}.{key}: a value states a standard of its own or "
                        f"states that it equals another, not both"
                    )
                    continue
                lent = out.get(str(same_as))
                if lent is None or not isinstance(lent.value, (int, float)) or (
                    isinstance(lent.value, bool)
                ):
                    problems.append(
                        f"{where}.{key}: 'same_as' borrows {same_as!r}, and "
                        f"there is no number for it here. The lender lives in "
                        f"the same block on purpose -- a borrowed standard is "
                        f"only as readable as the row it borrows from"
                    )
                    continue
                # "the same distance as the required building setbacks...
                # Regardless of other provisions, a minimum setback of ten
                # feet". Twenty-two is the answer in six Happy Valley
                # districts, and the sentence prints ten.
                value = float(lent.value)
                if floor_ft is not None:
                    value = max(value, float(floor_ft))
            if offset_from is not None or plus_ft is not None:
                if offset_from is None or plus_ft is None:
                    problems.append(
                        f"{where}.{key}: a distance past another standard's "
                        f"line states both the standard ('offset_from') and "
                        f"the feet ('plus_ft')"
                    )
                    continue
                if value is not None or exempt or any(
                    form is not None
                    for form in (per_dwelling, sqft_per_unit, per_units,
                                 spaces_total, acres, acres_each, per_height,
                                 floor_ft, same_as, step_back, stories, from_top)
                ):
                    problems.append(
                        f"{where}.{key}: 'offset_from' states the standard as "
                        f"feet past another one's line, and nothing else"
                    )
                    continue
                if not isinstance(plus_ft, (int, float)) or isinstance(
                    plus_ft, bool
                ) or plus_ft <= 0:
                    problems.append(
                        f"{where}.{key}: 'plus_ft' expects a positive distance"
                    )
                    continue
                if raw_variants:
                    # A variant carries its number and its quote; one stated
                    # past a line the base never drew would be a sum nobody
                    # printed. Refused rather than half-derived.
                    problems.append(
                        f"{where}.{key}: 'offset_from' derives the base and no "
                        f"variant -- state the standard without variants"
                    )
                    continue
                lent = out.get(str(offset_from))
                if lent is None or not isinstance(lent.value, (int, float)) or (
                    isinstance(lent.value, bool)
                ) or lent.variants:
                    problems.append(
                        f"{where}.{key}: 'offset_from' measures past "
                        f"{offset_from!r}, and there is no single number for it "
                        f"here. The line it is measured from lives in the same "
                        f"block, stated once, so the sum is readable on one "
                        f"screen"
                    )
                    continue
                # MMC 19.505.3.D.5.c: "no further than 10 ft from the
                # required setback line". Thirty, behind a 20 ft front
                # setback, is printed nowhere.
                value = float(lent.value) + float(plus_ft)
            before_story = None
            if plus_per_story is not None:
                if exempt or not isinstance(value, (int, float)) or isinstance(
                    value, bool
                ) or acre_sqft is not None or any(
                    form is not None
                    for form in (per_dwelling, sqft_per_unit, per_units,
                                 spaces_total, acres, acres_each, per_height,
                                 same_as, stories, from_top)
                ):
                    problems.append(
                        f"{where}.{key}: 'plus_per_story_ft' adds to the "
                        f"single-story figure the code prints -- state that "
                        f"figure as a plain 'value'"
                    )
                    continue
                if not isinstance(plus_per_story, (int, float)) or isinstance(
                    plus_per_story, bool
                ) or plus_per_story <= 0:
                    problems.append(
                        f"{where}.{key}: 'plus_per_story_ft' expects a positive "
                        f"distance"
                    )
                    continue
                if raw_variants:
                    # A variant carries its number and its quote and nothing
                    # else; adding the stories to the base and not to the
                    # exception would compare a two-story yard with a
                    # one-story one. Refused rather than half-applied.
                    problems.append(
                        f"{where}.{key}: 'plus_per_story_ft' adds to the base "
                        f"and no variant -- state the standard without variants"
                    )
                    continue
                # Cornelius 18.35.050 (D)(2): "10 feet in depth for a
                # single-story structure, plus five feet per additional
                # story". Fifteen for a two-story pod, printed nowhere.
                before_story = float(value)
                value = _per_story(float(value), float(plus_per_story))
            before_acre = None
            if acre_sqft is not None:
                if exempt or not isinstance(value, (int, float)) or isinstance(
                    value, bool
                ) or any(
                    form is not None
                    for form in (per_dwelling, sqft_per_unit, per_units,
                                 spaces_total, acres, acres_each, per_height,
                                 same_as, stories, from_top)
                ):
                    problems.append(
                        f"{where}.{key}: 'acre_sqft' says how big this city's "
                        f"acre is, and converts a rate the code prints per that "
                        f"acre -- state the printed rate as a plain 'value'"
                    )
                    continue
                if raw_variants:
                    # A variant carries its number and its quote and nothing
                    # else, so it would be read on the 43,560 sq ft acre while
                    # its base was read on the city's. Refused rather than
                    # half-converted.
                    problems.append(
                        f"{where}.{key}: 'acre_sqft' converts the base rate and "
                        f"no variant -- state the standard without variants"
                    )
                    continue
                # Cornelius 18.20.050 (A): "A net acre is equal to 32,670
                # square feet". Four dwellings per net acre is 5.333 per
                # 43,560 square feet, and 5.333 is printed nowhere.
                before_acre = float(value)
                value = _per_own_acre(float(value), acre_sqft)
            if not exempt and value is None:
                problems.append(f"{where}.{key}: expected a 'value' or 'exempt: true'")
                continue
            before_step_back = None
            if step_back is not None and step_back.at_ft is not None:
                if exempt or not isinstance(value, (int, float)) or isinstance(
                    value, bool
                ):
                    problems.append(
                        f"{where}.{key}: a step-back is added to the district's "
                        f"own setback, and there is no distance here to add it to"
                    )
                    continue
                if step_back.rise is None or step_back.rise <= 0:
                    problems.append(
                        f"{where}.{key}: a step-back rises at a rate the code "
                        f"prints — state it as 'rise_per_ft'"
                    )
                    continue
                # Applied below, after the variants are parsed: a step-back
                # is a property of the standard rather than of its base, so
                # whatever setback the district's own rules produce, the roof
                # plane pushes it back by the same amount. Parsing the variants
                # against a base that had already moved would compound it.
                before_step_back = value
        else:
            # Shorthand: the scalar is the value, everything else is inherited.
            body = {}
            value = node
            exempt = False
            per_height = None
            from_top = None
            floor_ft = None
            same_as = None
            offset_from = plus_ft = None
            step_back = None
            before_step_back = None
            per_dwelling = None
            sqft_per_unit = None
            per_units = None
            width_to_depth = None
            spaces_total = None
            acres = None
            metres = None
            acres_each = None
            measured_on = measured_on_cite = measured_on_quote = None
            net_area = None
            acre_sqft = before_acre = None
            plus_per_story = before_story = None
            qualified = qualified_cite = qualified_quote = None
            stories = None
            story_ft = story_ft_cite = story_ft_quote = None
            unless = ()
            only_when = ()
            raw_variants = ()

        prov_src: dict[str, Any] = dict(cite_default or {})
        prov_src.update({k: body[k] for k in _PROV_KEYS if k in body})
        missing = [k for k in ("cite", "url", "retrieved") if not prov_src.get(k)]
        if missing:
            problems.append(
                f"{where}.{key}: missing provenance {missing} — supply it on the value "
                f"or via cite_default. No unsourced numbers."
            )
            continue

        declared = str(body.get("status", "draft"))
        if declared in (Status.verified.value, Status.stale.value, Status.disputed.value):
            # Trust is not typeable. `verified` is a signature over the value,
            # its cite and its quote (flats/config/verifications.jsonl), and
            # `stale` is derived at load. Accepting either here would let an
            # edit to a YAML file certify a number nobody read.
            problems.append(
                f"{where}.{key}: a file may not declare status {declared!r} — "
                f"verify or dispute it with a signature, and leave stale to be derived"
            )
            continue

        try:
            prov = Provenance(**_prov_args(prov_src))
            variants = _parse_variants(
                raw_variants, prov_src, f"{where}.{key}", problems, base=value
            )
            if before_step_back is not None and any(
                v.step_back_at_ft is not None for v in variants
            ):
                # Two planes on one number would compound, and no code in
                # the corpus writes one plane on top of another.
                problems.append(
                    f"{where}.{key}: a step-back on the standard and another on "
                    f"one of its variants — state the plane once"
                )
                continue
            if before_step_back is not None:
                # 21 ft of roof at the rear setback line, rising one foot per
                # foot further back, and a 26 ft box. Five more feet, and 20 is
                # printed in neither chapter.
                value = _stepped_back(
                    float(value), float(step_back.at_ft), float(step_back.rise)
                )
                variants = tuple(
                    variant
                    if not isinstance(variant.value, (int, float))
                    or isinstance(variant.value, bool)
                    else variant.model_copy(
                        update={
                            "before_step_back": float(variant.value),
                            "value": _stepped_back(
                                float(variant.value),
                                float(step_back.at_ft),
                                float(step_back.rise),
                            ),
                        }
                    )
                    for variant in variants
                )
            built = Value(
                name=key,
                value=value,
                exempt=exempt,
                per_dwelling=None if per_dwelling is None else float(per_dwelling),
                sqft_per_unit=None if sqft_per_unit is None else float(sqft_per_unit),
                per_units=None if per_units is None else float(per_units),
                width_to_depth=(
                    None if width_to_depth is None else float(width_to_depth)
                ),
                spaces_total=(
                    None if spaces_total is None else float(spaces_total)
                ),
                acres=None if acres is None else float(acres),
                metres=None if metres is None else float(metres),
                acres_per_dwelling=(
                    None if acres_each is None else float(acres_each)
                ),
                per_height_ft=None if per_height is None else float(per_height),
                from_top_degrees=None if from_top is None else float(from_top),
                floor_ft=None if floor_ft is None else float(floor_ft),
                same_as=None if same_as is None else str(same_as),
                offset_from=None if offset_from is None else str(offset_from),
                plus_ft=None if plus_ft is None else float(plus_ft),
                step_back_at_ft=None if step_back is None else step_back.at_ft,
                step_back_rise=None if step_back is None else step_back.rise,
                step_back_degrees=None if step_back is None else step_back.degrees,
                step_back_cite=None if step_back is None else step_back.cite,
                step_back_quote=None if step_back is None else step_back.quote,
                before_step_back=before_step_back,
                measured_on=None if measured_on is None else str(measured_on),
                measured_on_cite=measured_on_cite,
                measured_on_quote=measured_on_quote,
                net_area=net_area,
                acre_sqft=acre_sqft,
                before_acre=before_acre,
                plus_per_story_ft=(
                    None if plus_per_story is None else float(plus_per_story)
                ),
                before_story=before_story,
                qualified_by=qualified,
                qualified_cite=qualified_cite,
                qualified_quote=qualified_quote,
                stories=None if stories is None else float(stories),
                story_ft=story_ft,
                story_ft_cite=story_ft_cite,
                story_ft_quote=story_ft_quote,
                unless=tuple(unless),
                only_when=tuple(only_when),
                prov=prov,
                status=Status(declared),
                reviewer=body.get("reviewer"),
                reviewed=body.get("reviewed"),
                preempts=Preempt.read(body.get("preempts")),
                large_city_only=large_city_only,
                residential_use_only=residential_use_only,
                variants=variants,
            )
            if not (built.prov.quote or "").strip() and not built.prov.drawn:
                # Not an error in the file — encoding debt. The honest place for
                # it is a queue somebody can work, not a zone somebody screens.
                #
                # `drawn` is the one exception, and it is why the flag exists at
                # all. This quarantine reads a missing quote as "nobody has
                # sourced this number", which is true of every value that
                # reaches it but one: a figure that is drawn on the sheet rather
                # than written in it has been sourced, to a named person on a
                # named date, and it will never acquire a quote no matter how
                # long it sits in a queue. Holding it here would mean the
                # corpus could hold a number it can never use. The model
                # enforces what `drawn` must carry before it gets this
                # exemption; see `_check_drawn`.
                if wanted is not None:
                    wanted.append(Wanted(zone=zone, field=key, value=built))
                continue
            out[key] = built
        except Exception as exc:  # pydantic ValidationError or ValueError
            problems.append(f"{where}.{key}: {_terse(exc)}")
    return out


def _per_dwelling(each: float) -> float:
    """What a per-dwelling area comes to for the pod, kept whole where it is.

    5,000 square feet for each dwelling unit is 20,000 for a fourplex, not
    20,000.0 — for the same reason `_reduced` rounds: a file that reads
    20000.0 back out invites somebody to wonder which of the two the code said.
    """
    total = each * DWELLINGS
    return int(total) if float(total).is_integer() else total


def _per_story(single_story: float, plus: float) -> float:
    """A yard printed for one story, grown by the stories above it.

    The building is :data:`DESIGN_STORIES` tall, so it owes the single-story
    figure and ``plus`` for each story after the first.
    """
    return single_story + plus * max(0, DESIGN_STORIES - 1)


def _per_own_acre(rate: float, acre: float) -> float:
    """A rate printed per a city's own acre, restated per 43,560 sq ft.

    The screen divides the pod's units by the lot's area in 43,560 sq ft
    acres. Cornelius prints its densities per "net acre" and says a net acre
    "is equal to 32,670 square feet", so four per net acre is 5.333 per
    43,560, and 5.333 is printed nowhere. Read the other way -- four per
    43,560 -- the floor would pass a lot a third again as large as the code
    allows.
    """
    return round(rate * SQFT_PER_ACRE / acre, 6)


#: Feet in one metre's worth: the international foot is 0.3048 m exactly.
METRE_FT = 1 / 0.3048


def _in_metres(length: float) -> float:
    """Metres to feet -- the unit every length field is defined in.

    Multnomah County's Design and Construction Manual prints its urban
    right-of-way widths in metres (Tables 2.2.1-2.2.4). The file keeps the
    figure a reader will find on the page, and the feet are made here.
    """
    return round(length * METRE_FT, 3)


def _in_acres(size: float) -> float:
    """Acres to square feet — the unit rural Oregon writes its lot sizes in.

    MCC 39.4245(A) asks 80 acres of a new EFU parcel; a parcel record answers
    in square feet, and 3,484,800 appears in no ordinance. The product is made
    here so that the file keeps the figure a reader can find, and kept whole
    where it is whole, for the reason `_per_dwelling` gives.
    """
    total = round(size * SQFT_PER_ACRE, 3)
    return int(total) if float(total).is_integer() else total


def _off_the_building(per_height: float, floor: float | None) -> float:
    """What a height-proportional standard comes to for the pod.

    Portland's Table 150-2 states IR's minimum setback as "1 ft. for every 2
    ft. of building height but not less than 10 ft." Both figures are printed
    and 13 is not, so the file keeps the two a reader can find and the quotient
    is made here -- the same bargain `_in_acres` and `_per_dwelling` strike.

    The floor is a maximum against the ratio, not a substitute for it: below
    the floor the ratio governs and above it the floor does, and which one
    binds depends on the building rather than on the code.
    """
    off_height = round(DESIGN_HEIGHT_FT / per_height, 3)
    total = max(off_height, floor) if floor is not None else off_height
    return int(total) if float(total).is_integer() else total


def _off_the_top(degrees: float) -> float:
    """How far a line from the top of the building reaches along the ground.

    Clackamas ZDO 1005.02(L) separates a structure from the lot line by a line
    drawn from its top at a printed angle, and its own arithmetic --
    "Separation = b x .267 (tan 15 degrees)" -- measures that angle from the
    vertical: the reach is the height times the tangent. Sixty degrees off a
    26 ft roof is 45.03 ft; fifteen is 6.97.
    """
    total = round(DESIGN_HEIGHT_FT * math.tan(math.radians(degrees)), 3)
    return int(total) if float(total).is_integer() else total


def _stepped_back(setback: float, at_ft: float, rise: float) -> float:
    """How far a building of this height stands back, given a roof-plane rule.

    Gresham 7.0420(G)(1): "The maximum roof height at the rear setback line is
    21 feet and increases at a rate of one foot in height for every one foot of
    distance further from the rear property line." A 26 ft box is five feet
    over the allowance at the line, and at one foot per foot it buys those five
    feet by standing five feet further back.

    A building shorter than the allowance owes nothing extra, which is the
    `max(0, ...)`: the rule limits a roof, and a roof under the limit is not
    pushed anywhere.
    """
    owed = max(0.0, (DESIGN_HEIGHT_FT - at_ft) / rise)
    total = round(setback + owed, 3)
    return int(total) if float(total).is_integer() else total


def _in_total(spaces: float) -> float:
    """A count of spaces a rule states for the whole building, said per unit.

    The denominator is not in the sentence as a digit; it is in the sentence as
    a word. OAR 660-046-0220(2)(e)(B) opens "For Quadplexes", and a quadplex is
    four dwellings -- :data:`DWELLINGS`, the same constant the per-dwelling
    conversions multiply by, used here the other way round.
    """
    return round(spaces / DWELLINGS, 3)


def _width_to_depth(ratio: float) -> float:
    """A minimum lot width/depth ratio, said as a maximum depth over width.

    "0.5 : 1" -- the width at least half the depth -- is a depth at most twice
    the width. Rounded to three places, as the other derived forms are.
    """
    return round(1.0 / ratio, 3)


def _per_units(shared_between: float) -> float:
    """A rate a table prints as "1 per N units", said per unit.

    Only the numerator 1 is handled, because that is the shape every parking
    table in this corpus prints -- "1 per 2 units", "1 per 4 bedrooms". A cell
    reading "2 per 3 units" would need its own carrier rather than a division
    done here, and it would be better to notice that when it appears than to
    generalise for it now and get the rounding wrong for the case that exists.
    """
    return round(1.0 / shared_between, 3)


def _as_density(each: float) -> float:
    """An area per dwelling unit, said as dwellings per acre.

    Rounded to three places. The quotient is rarely whole -- 43,560 over 2,500
    is 17.424 -- and carrying the full float would put a number with fifteen
    digits of precision in front of a reader who is checking it against a table
    cell that says "2,500".
    """
    return round(SQFT_PER_ACRE / each, 3)


def _reduced(base: float, pct: float) -> float:
    """The base cut by a percentage, kept whole where the base is whole.

    A minimum lot area of 12,000 reduced by ten percent is 10,800 square feet,
    not 10,800.0 -- and a file that reads 10800.0 back out invites somebody to
    wonder which of the two the code said.
    """
    cut = base * (1.0 - pct / 100.0)
    rounded = round(cut, 6)
    return int(rounded) if float(rounded).is_integer() else rounded


def _parse_variants(
    raw: Any,
    prov_src: dict[str, Any],
    where: str,
    problems: list[str],
    base: Any = None,
) -> tuple[Variant, ...]:
    """Parse the exceptions attached to one standard.

    A variant inherits the base value's citation, because the usual case is one
    table cell with a footnote hanging off it. Overriding matters when the
    exception lives somewhere else entirely — a bonus chapter, a different
    section — and then the variant carries the citation for where *it* was read,
    which is what a reviewer will be sent to.
    """
    if not raw:
        return ()
    if not isinstance(raw, list):
        problems.append(f"{where}.variants: expected a list")
        return ()

    out: list[Variant] = []
    for i, node in enumerate(raw):
        at = f"{where}.variants[{i}]"
        if not isinstance(node, dict) or not (
            {
                "value",
                "exempt",
                "reduce_pct",
                "acres",
                "per_dwelling",
                "acres_per_dwelling",
                "sqft_per_unit",
                "spaces_total",
                "minimum_spaces",
                "spaces_over_minimum",
                "pct_of_lot_width",
                "pct_of_lot_depth",
                "stories",
            }
            & set(node)
        ):
            problems.append(
                f"{at}: expected a mapping with a 'value', a 'reduce_pct', an "
                f"'acres', a 'per_dwelling', an 'acres_per_dwelling', a "
                f"'spaces_total' (or 'minimum_spaces' + 'spaces_over_minimum'), a "
                f"'pct_of_lot_width', or 'exempt: true'"
            )
            continue
        body = dict(node)
        value = body.pop("value", None)
        exempt = bool(body.pop("exempt", False))
        pct_of_width = body.pop("pct_of_lot_width", None)
        pct_of_depth = body.pop("pct_of_lot_depth", None)
        share_of = "lot_width_ft"
        if pct_of_depth is not None:
            # PCC 33.120.220.B.2.a: "25 percent of the total depth of the
            # site" -- the same form on the lot's other axis.
            if pct_of_width is not None:
                problems.append(f"{at}: a variant states one share, of the width or of the depth")
                continue
            pct_of_width, share_of = pct_of_depth, "lot_depth_ft"
        share_key = "pct_of_lot_depth" if share_of == "lot_depth_ft" else "pct_of_lot_width"
        floor_ft = body.pop("floor_ft", None)
        if pct_of_width is not None:
            if value is not None:
                problems.append(
                    f"{at}: a variant states a number or a share of the lot "
                    f"width, not both"
                )
                continue
            if not isinstance(pct_of_width, (int, float)) or isinstance(
                pct_of_width, bool
            ):
                problems.append(f"{at}: '{share_key}' expects a number")
                continue
            if floor_ft is not None and (
                not isinstance(floor_ft, (int, float)) or isinstance(floor_ft, bool)
            ):
                problems.append(f"{at}: 'floor_ft' expects a number")
                continue
            # WDC 4.113(.02)A.2: "not less than 20 percent of the width of
            # the lot, but not less than ten feet". The file states the 20 and
            # the 10 the sentence prints; what a 78 ft lot owes is worked out
            # on the lot, in `Value.under`, where it can be checked.
            try:
                value = LotWidthShare(
                    pct=float(pct_of_width),
                    floor_ft=None if floor_ft is None else float(floor_ft),
                    of=share_of,
                )
            except Exception as exc:
                problems.append(f"{at}: {_terse(exc)}")
                continue
        elif floor_ft is not None:
            problems.append(
                f"{at}: 'floor_ft' is the floor under a 'pct_of_lot_width' and "
                f"states nothing on its own"
            )
            continue
        raw_v_measured = body.pop("measured_on", None)
        v_measured_on, v_measured_cite, v_measured_quote, v_acre = _parse_measured_on(
            raw_v_measured, at, problems
        )
        v_net_area = _parse_net_area(raw_v_measured, at, problems)
        if raw_v_measured is not None:
            # A variant's own denominator (FOLLOWUPS 138, East Hillsboro's
            # overlay of Hillsboro MR-2 densities per net acre on county
            # R-24). The same checks a base value's gets, said here because
            # a variant is not a Value.
            if v_measured_on is None or not (v_measured_cite and v_measured_quote):
                problems.append(
                    f"{at}: 'measured_on' names the quantity a rate is computed "
                    f"on -- name its 'fact' and cite and quote where the code "
                    f"defines it"
                )
                continue
            if v_acre is not None:
                problems.append(f"{at}: 'acre_sqft' is not taught on a variant")
                continue
            if v_net_area is not None and v_measured_on != "net_developable_area":
                problems.append(
                    f"{at}: a subtraction list belongs to net_developable_area, "
                    f"and this variant is measured on {v_measured_on!r}"
                )
                continue
        v_stories = body.pop("stories", None)
        v_story_ft, _, v_story_ft_quote = _parse_story_ft(
            body.pop("story_ft", None), at, problems
        )
        if v_stories is not None:
            if value is not None or exempt:
                problems.append(f"{at}: a variant states feet or a count of stories, not both")
                continue
            if (
                not isinstance(v_stories, (int, float))
                or isinstance(v_stories, bool)
                or v_story_ft is None
            ):
                problems.append(
                    f"{at}: 'stories' expects a number and a 'story_ft' block "
                    f"saying how tall a story may be"
                )
                continue
            # As on a base value: "2 1/2 stories" at "not more than 10 feet" a
            # story is 25 feet, printed nowhere. East Hillsboro's overlay puts
            # Hillsboro's story-counted height on a county district that
            # states feet, so the stories arrive as a variant (FOLLOWUPS 138).
            value = float(v_stories) * float(v_story_ft)
        elif v_story_ft is not None:
            problems.append(
                f"{at}: 'story_ft' says how tall a story is, and there is no "
                f"'stories' here for it to multiply"
            )
            continue
        acres = body.pop("acres", None)
        if acres is not None:
            if value is not None:
                problems.append(
                    f"{at}: a variant states a number or an acreage, not both"
                )
                continue
            if not isinstance(acres, (int, float)) or isinstance(acres, bool):
                problems.append(f"{at}: 'acres' expects a number")
                continue
            if acres <= 0:
                problems.append(f"{at}: acres {acres} is not an area")
                continue
            value = _in_acres(float(acres))
        each = body.pop("per_dwelling", None)
        if each is not None:
            if value is not None:
                problems.append(
                    f"{at}: a variant states a number or an area per dwelling "
                    f"unit, not both"
                )
                continue
            if not isinstance(each, (int, float)) or isinstance(each, bool):
                problems.append(f"{at}: 'per_dwelling' expects a number")
                continue
            if each <= 0:
                problems.append(f"{at}: per_dwelling {each} is not an area")
                continue
            # GMC 17.12.050 asks an average of 1,500 sq ft of each townhouse
            # dwelling. Four of them, 6,000 -- a figure the table prints
            # nowhere, and the one that binds.
            value = _per_dwelling(float(each))
        acres_each = body.pop("acres_per_dwelling", None)
        if acres_each is not None:
            if value is not None:
                problems.append(
                    f"{at}: a variant states a number or an acreage per "
                    f"dwelling unit, not both"
                )
                continue
            if not isinstance(acres_each, (int, float)) or isinstance(
                acres_each, bool
            ):
                problems.append(f"{at}: 'acres_per_dwelling' expects a number")
                continue
            if acres_each <= 0:
                problems.append(
                    f"{at}: acres_per_dwelling {acres_each} is not an area"
                )
                continue
            # MCC 39.5340(A) divides the site by the underlying district's
            # minimum lot area per dwelling unit. One acre in OR, four
            # dwellings, four acres -- a figure neither article prints.
            value = _per_dwelling(_in_acres(float(acres_each)))
        sqft_each = body.pop("sqft_per_unit", None)
        if sqft_each is not None:
            if value is not None:
                problems.append(
                    f"{at}: a variant states a density or an area per dwelling, not both"
                )
                continue
            if not isinstance(sqft_each, (int, float)) or isinstance(sqft_each, bool):
                problems.append(f"{at}: 'sqft_per_unit' expects a number")
                continue
            if sqft_each <= 0:
                problems.append(f"{at}: sqft_per_unit {sqft_each} is not an area")
                continue
            value = _as_density(float(sqft_each))
        times = body.pop("times", None)
        if times is not None:
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                problems.append(
                    f"{at}: 'times' multiplies the figure the variant prints, "
                    f"and there is no figure here to multiply"
                )
                continue
            if not isinstance(times, (int, float)) or isinstance(times, bool) or times <= 0:
                problems.append(f"{at}: 'times' expects a positive number")
                continue
            # TDC 3.140.B.3.a: "four (4) times the allowed density for
            # detached single-family dwellings". The product is printed nowhere.
            value = round(float(value) * float(times), 3)
        spaces_total = body.pop("spaces_total", None)
        minimum_spaces = body.pop("minimum_spaces", None)
        over_minimum = body.pop("spaces_over_minimum", None)
        if minimum_spaces is not None or over_minimum is not None:
            # TDC 4.690 (Town Center Overlay) allows "at least one (1) parking
            # space in excess of the minimum amount required", and TDC 9.010
            # Table 1 prints that minimum. The file states the two printed
            # figures; their sum is printed in neither chapter.
            if minimum_spaces is None or over_minimum is None:
                problems.append(
                    f"{at}: 'minimum_spaces' and 'spaces_over_minimum' are the two "
                    f"halves of one ceiling -- state both"
                )
                continue
            if spaces_total is not None:
                problems.append(
                    f"{at}: a ceiling over a minimum states its two printed figures, "
                    f"and its total is derived -- not 'spaces_total' as well"
                )
                continue
            if any(
                not isinstance(n, (int, float)) or isinstance(n, bool) or n < 0
                for n in (minimum_spaces, over_minimum)
            ) or over_minimum <= 0:
                problems.append(
                    f"{at}: 'minimum_spaces' and 'spaces_over_minimum' expect counts "
                    f"of spaces, the margin above zero"
                )
                continue
            if not body.get("via"):
                problems.append(
                    f"{at}: the minimum is printed in another chapter -- cite where "
                    f"in 'via', so it is checked against its own line"
                )
                continue
            spaces_total = float(minimum_spaces) + float(over_minimum)
        if spaces_total is not None:
            if value is not None:
                problems.append(
                    f"{at}: a variant states a number or a count of spaces for "
                    f"the whole building, not both"
                )
                continue
            if not isinstance(spaces_total, (int, float)) or isinstance(
                spaces_total, bool
            ):
                problems.append(f"{at}: 'spaces_total' expects a number")
                continue
            if spaces_total <= 0:
                problems.append(
                    f"{at}: spaces_total {spaces_total} is not a count of "
                    f"spaces — a band that allows none states 'exempt: true'"
                )
                continue
            # OAR 660-046-0220(2)(e)(B) bands a quadplex's parking ceiling by
            # lot size: one space in total under 3,000 sq ft, four at 7,000.
            # A quarter of a space per unit is a figure the rule never prints.
            value = _in_total(float(spaces_total))
        reduce_pct = body.pop("reduce_pct", None)
        if reduce_pct is not None:
            if value is not None:
                problems.append(f"{at}: a variant states a number or a reduction, not both")
                continue
            if not isinstance(base, (int, float)) or isinstance(base, bool):
                # The reduction is arithmetic on the base, so a base that is a
                # curve, a flag or absent leaves nothing to reduce -- and
                # inventing a number here is exactly what the key exists to
                # stop.
                problems.append(
                    f"{at}: 'reduce_pct' needs a numeric base value to reduce; "
                    f"this standard's base is {base!r}"
                )
                continue
            try:
                value = _reduced(base, float(reduce_pct))
            except (TypeError, ValueError) as exc:
                problems.append(f"{at}.reduce_pct: {exc}")
                continue
        own_step_back = _parse_step_back(body.pop("step_back", None), at, problems)
        before_step_back = None
        if own_step_back is not None:
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                problems.append(
                    f"{at}: a step-back is added to the variant's own setback, "
                    f"and there is no distance here to add it to"
                )
                continue
            if own_step_back.rise is None or own_step_back.rise <= 0:
                problems.append(
                    f"{at}: a step-back rises at a rate the code prints — "
                    f"state it as 'rise_per_ft'"
                )
                continue
            # Wood Village 235-2 note (2): twenty-five feet out, twenty-five
            # feet of roof, a foot for every two after. A 26 ft box stands 27
            # feet off that line, which the note prints nowhere.
            before_step_back = float(value)
            value = _stepped_back(
                float(value), float(own_step_back.at_ft), float(own_step_back.rise)
            )
        when = body.pop("when", None)
        if isinstance(when, str):
            when = [when]
        if when is None:
            when = []
        if not isinstance(when, list):
            problems.append(f"{at}: 'when' must list the condition(s) this applies under")
            continue
        unless = body.pop("unless", None)
        if isinstance(unless, str):
            unless = [unless]
        if unless is None:
            unless = []
        if not isinstance(unless, list):
            problems.append(f"{at}: 'unless' must list the condition(s) that exclude this")
            continue
        raw_band = body.pop("band", None)
        bands: list[Band] = []
        if raw_band is not None:
            # One mapping, or a list of them where the sentence bands the lot
            # on more than one measure -- "over 10,000 square feet" and "less
            # than 100 feet in width" is one sentence and two bands.
            raw_bands = raw_band if isinstance(raw_band, list) else [raw_band]
            bad = False
            for j, one in enumerate(raw_bands):
                if not isinstance(one, dict):
                    problems.append(
                        f"{at}.band: expected a mapping — measure, and a bound: "
                        f"at_least or more_than, and/or at_most — or a list of them"
                    )
                    bad = True
                    break
                try:
                    bands.append(Band(**one))
                except Exception as exc:
                    where_band = f"{at}.band[{j}]" if isinstance(raw_band, list) else f"{at}.band"
                    problems.append(f"{where_band}: {_terse(exc)}")
                    bad = True
                    break
            if bad:
                continue
        if not when and not bands:
            problems.append(
                f"{at}: 'when' must list the condition(s) this applies under, "
                f"or 'band' the lot sizes it was written for"
            )
            continue
        unknown = set(body) - set(_PROV_KEYS) - set(_REVIEW_KEYS)
        if unknown:
            problems.append(f"{at}: unknown key(s) {sorted(unknown)}")

        declared = str(body.get("status", "draft"))
        if declared in (Status.verified.value, Status.stale.value, Status.disputed.value):
            # Same rule as a base value: trust is a signature, not a keyword.
            # A variant is if anything easier to wave through, because it looks
            # like a detail of a value somebody already checked.
            problems.append(
                f"{at}: a file may not declare status {declared!r} — "
                f"verify or dispute it with a signature, and leave stale to be derived"
            )
            continue

        merged = dict(prov_src)
        if "quote" in body:
            # A variant quoting its own text is sent there by its own passage,
            # not by the one that sent the base value to its table.
            merged["via"] = None
        merged.update({k: body[k] for k in _PROV_KEYS if k in body})
        try:
            out.append(
                Variant(
                    value=value,
                    exempt=exempt,
                    reduce_pct=None if reduce_pct is None else float(reduce_pct),
                    acres=None if acres is None else float(acres),
                    per_dwelling=None if each is None else float(each),
                    acres_per_dwelling=(
                        None if acres_each is None else float(acres_each)
                    ),
                    sqft_per_unit=None if sqft_each is None else float(sqft_each),
                    times=None if times is None else float(times),
                    spaces_total=(
                        None if spaces_total is None else float(spaces_total)
                    ),
                    minimum_spaces=(
                        None if minimum_spaces is None else float(minimum_spaces)
                    ),
                    spaces_over_minimum=(
                        None if over_minimum is None else float(over_minimum)
                    ),
                    stories=None if v_stories is None else float(v_stories),
                    story_ft=None if v_stories is None else float(v_story_ft),
                    story_ft_quote=None if v_stories is None else v_story_ft_quote,
                    measured_on=v_measured_on,
                    measured_on_cite=v_measured_cite,
                    measured_on_quote=v_measured_quote,
                    net_area=v_net_area,
                    before_step_back=before_step_back,
                    step_back_at_ft=(
                        None if own_step_back is None else float(own_step_back.at_ft)
                    ),
                    step_back_rise=(
                        None if own_step_back is None else float(own_step_back.rise)
                    ),
                    when=tuple(str(c) for c in when),
                    bands=tuple(bands),
                    unless=tuple(str(c) for c in unless),
                    prov=Provenance(**_prov_args(merged)),
                    status=Status(declared),
                    reviewer=body.get("reviewer"),
                    reviewed=body.get("reviewed"),
                )
            )
        except Exception as exc:
            problems.append(f"{at}: {_terse(exc)}")
    return tuple(out)


def _parse_sections(raw: object) -> tuple[str, ...]:
    """`section: "4.122"` or `section: ["4.122", "4.113"]`, both to a tuple."""
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw.strip(),) if raw.strip() else ()
    return tuple(str(item).strip() for item in raw if str(item).strip())


@dataclass(frozen=True)
class _StepBack:
    at_ft: float | None
    rise: float | None
    cite: str | None
    quote: str | None
    #: The angle, when that is what the code printed. Kept so the rule file
    #: holds the figure on the page and the rate stays computed.
    degrees: float | None = None


def _parse_step_back(raw: Any, where: str, problems: list[str]) -> _StepBack | None:
    """Parse a height limit near a lot line, and where the code prints it.

    Always a mapping. There is no shorthand because there is nothing short to
    say: the rule is a height, a rate and a section, and a bare number would be
    the half of it that decides nothing.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        problems.append(f"{where}.step_back: expected a mapping")
        return None

    body = dict(raw)
    at_ft = body.pop("height_ft", None)
    rise = body.pop("rise_per_ft", None)
    degrees = body.pop("slope_degrees", None)
    cite = body.pop("cite", None)
    quote = body.pop("quote", None)
    if body:
        problems.append(f"{where}.step_back: unknown key(s) {sorted(body)}")
    for label, number in (
        ("height_ft", at_ft),
        ("rise_per_ft", rise),
        ("slope_degrees", degrees),
    ):
        if number is not None and (
            not isinstance(number, (int, float)) or isinstance(number, bool)
        ):
            problems.append(f"{where}.step_back.{label}: expected a number")
            return None
    if at_ft is None:
        problems.append(
            f"{where}.step_back: state the height allowed at the setback line "
            f"under 'height_ft' — it is what the rule limits"
        )
        return None
    if rise is not None and degrees is not None:
        problems.append(
            f"{where}.step_back: states both a rate and an angle for the same "
            f"plane — write the one the code prints"
        )
        return None
    if degrees is not None:
        if not 0 < float(degrees) < 90:
            problems.append(
                f"{where}.step_back.slope_degrees: {degrees} is not a plane "
                f"rising from the setback line"
            )
            return None
        # Rounded because the right angles are the ones codes print, and
        # tan(45 degrees) coming back as 0.9999999999999999 would put a
        # setback at 11.000000000000002 and a slack figure just under
        # zero on a lot that exactly fits.
        rise = round(math.tan(math.radians(float(degrees))), 10)
    return _StepBack(
        float(at_ft),
        None if rise is None else float(rise),
        None if cite is None else str(cite),
        None if quote is None else str(quote),
        None if degrees is None else float(degrees),
    )


def _parse_measured_on(
    raw: Any,
    where: str,
    problems: list[str],
) -> tuple[str | None, str | None, str | None, float | None]:
    """Parse the quantity a rate is computed on, and where the code defines it.

    A bare string used to be the whole of it, and that was the bug: seven
    Oregon codes say "net acre" and subtract seven different lists to get
    there, so the name alone records nothing a reviewer can check. The mapping
    form names the fact and sends the reader to the sentence that says what
    this city takes out.

    The string form is still accepted and still incomplete — it parses, and
    :class:`~flats.rules.model.Value` refuses it, so the error names the
    missing citation rather than a YAML shape.

    `acre_sqft` is the size of the acre itself, where the code defines one
    that is not 43,560 square feet. Cornelius 18.20.050 (A) and 18.35.050:
    "A net acre is equal to 32,670 square feet". It lives here because the
    sentence that sizes the acre is the sentence that defines it, so it shares
    this block's citation.
    """
    if raw is None:
        return None, None, None, None
    if isinstance(raw, str):
        return raw, None, None, None
    if not isinstance(raw, dict):
        problems.append(f"{where}.measured_on: expected a fact name or a mapping")
        return None, None, None, None

    body = dict(raw)
    fact = body.pop("fact", None)
    cite = body.pop("cite", None)
    quote = body.pop("quote", None)
    acre = body.pop("acre_sqft", None)
    # The subtraction list, as far as anything here measures it
    # (:mod:`flats.rules.net_area`); popped by the caller's second parse.
    for key in ("less", "may_less", "assumed_none"):
        body.pop(key, None)
    if body:
        problems.append(f"{where}.measured_on: unknown key(s) {sorted(body)}")
    if not fact:
        problems.append(
            f"{where}.measured_on: name the quantity under 'fact' — the rate is "
            f"computed on it"
        )
        return None, None, None, None
    if acre is not None and (
        not isinstance(acre, (int, float)) or isinstance(acre, bool) or acre <= 0
    ):
        problems.append(
            f"{where}.measured_on: 'acre_sqft' expects a positive number of "
            f"square feet"
        )
        return None, None, None, None
    return (
        str(fact),
        None if cite is None else str(cite),
        None if quote is None else str(quote),
        None if acre is None else float(acre),
    )


def _parse_net_area(raw: Any, where: str, problems: list[str]) -> NetArea | None:
    """The deductions a ``measured_on`` block names, where it names any.

    Absent ``less`` means the list has not been taught yet, and the screen
    keeps to the gross-area bound; ``less: []`` is a city whose list takes
    nothing off an existing lot that anything here could see (Fairview's
    street right-of-way, which is already outside the tax lot).
    """
    if not isinstance(raw, dict) or "less" not in raw:
        if isinstance(raw, dict) and ("may_less" in raw or "assumed_none" in raw):
            problems.append(
                f"{where}.measured_on: 'may_less' and 'assumed_none' need a "
                f"'less' list beside them, even an empty one"
            )
        return None
    lists: dict[str, tuple[str, ...]] = {}
    for key in ("less", "may_less", "assumed_none"):
        items = raw.get(key) or []
        if not isinstance(items, list) or not all(
            isinstance(i, str) and i.strip() for i in items
        ):
            problems.append(f"{where}.measured_on.{key}: expected a list of names")
            return None
        lists[key] = tuple(items)
    unknown = sorted((set(lists["less"]) | set(lists["may_less"])) - DEDUCTIONS)
    if unknown:
        problems.append(
            f"{where}.measured_on: {unknown} is not a deduction anything here "
            f"measures ({', '.join(sorted(DEDUCTIONS))}); name it under "
            f"'assumed_none' if the code lists it and nothing measures it"
        )
        return None
    return NetArea(**lists)


def _parse_story_ft(
    raw: Any,
    where: str,
    problems: list[str],
) -> tuple[float | None, str | None, str | None]:
    """Parse how tall a story may be, and the sentence that says so.

    A mapping with `ft`, `cite` and `quote`, because the feet a story may be
    live in a different chapter from the table that counts the stories
    (Hillsboro 12.50.140 B.6 against every residential district table), and a
    number without its own citation is a number nobody can re-read.
    """
    if raw is None:
        return None, None, None
    if not isinstance(raw, dict):
        problems.append(f"{where}.story_ft: expected a mapping with ft, cite and quote")
        return None, None, None
    body = dict(raw)
    ft = body.pop("ft", None)
    cite = body.pop("cite", None)
    quote = body.pop("quote", None)
    if body:
        problems.append(f"{where}.story_ft: unknown key(s) {sorted(body)}")
    if not isinstance(ft, (int, float)) or isinstance(ft, bool) or ft <= 0:
        problems.append(f"{where}.story_ft: 'ft' expects a positive number of feet")
        return None, None, None
    return float(ft), None if cite is None else str(cite), None if quote is None else str(quote)


def _parse_qualified_by(
    raw: Any,
    where: str,
    problems: list[str],
) -> tuple[str | None, str | None, str | None]:
    """Parse a rule elsewhere that moves this standard on a fact nobody holds.

    Same shape as ``measured_on`` and the same reason for it: the fact is one
    name shared across the corpus, and the sentence that invokes it is local.
    Fairview's building height transition and Gresham's hillside release would
    both be "the height standard is not the whole rule here", and they are not
    the same rule, so each carries its own citation.

    The string form parses and :class:`~flats.rules.model.Value` refuses it, so
    a file that names a fact and cites nothing is told which half is missing
    rather than being told its YAML is the wrong shape.
    """
    if raw is None:
        return None, None, None
    if isinstance(raw, str):
        return raw, None, None
    if not isinstance(raw, dict):
        problems.append(f"{where}.qualified_by: expected a fact name or a mapping")
        return None, None, None

    body = dict(raw)
    fact = body.pop("fact", None)
    cite = body.pop("cite", None)
    quote = body.pop("quote", None)
    if body:
        problems.append(f"{where}.qualified_by: unknown key(s) {sorted(body)}")
    if not fact:
        problems.append(
            f"{where}.qualified_by: name the fact under 'fact' — the qualifying "
            f"rule turns on it"
        )
        return None, None, None
    return str(fact), None if cite is None else str(cite), None if quote is None else str(quote)


def _parse_like(
    raw: Any,
    cite_default: dict[str, Any] | None,
    where: str,
    problems: list[str],
) -> Incorporation | None:
    """Parse a zone's claim to adopt another zone's standards.

    Shorthand is a bare zone code, which inherits the zone's ``cite_default``
    and takes the common conflict rule (the zone's own statement wins). The
    full form is for when the incorporation is stated somewhere other than the
    zone's own section, or when the code's conflict clause runs the other way —
    both of which are things a reviewer has to be sent to the text for.
    """
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = {"zone": raw}
    if not isinstance(raw, dict):
        problems.append(f"{where}.like: expected a zone code or a mapping")
        return None

    body = dict(raw)
    zone = body.pop("zone", None)
    wins = body.pop("wins", "local")
    unknown = set(body) - set(_PROV_KEYS) - set(_REVIEW_KEYS) - {"preempts"}
    if unknown:
        problems.append(f"{where}.like: unknown key(s) {sorted(unknown)}")
    if not zone:
        problems.append(f"{where}.like: name the zone whose standards this one adopts")
        return None

    prov_src: dict[str, Any] = dict(cite_default or {})
    prov_src.update({k: body[k] for k in _PROV_KEYS if k in body})
    missing = [k for k in ("cite", "url", "retrieved") if not prov_src.get(k)]
    if missing:
        # Adopting another zone's standards is itself a rule somebody read.
        # Unsourced, it is a guess about which numbers govern a whole zone.
        problems.append(
            f"{where}.like: missing provenance {missing} — an incorporation is a rule too"
        )
        return None

    declared = str(body.get("status", "draft"))
    if declared in (Status.verified.value, Status.stale.value, Status.disputed.value):
        problems.append(
            f"{where}.like: a file may not declare status {declared!r} — "
            f"verify or dispute it with a signature, and leave stale to be derived"
        )
        return None

    try:
        return Incorporation(
            zone=str(zone),
            wins=str(wins),
            prov=Provenance(**_prov_args(prov_src)),
            status=Status(declared),
            reviewer=body.get("reviewer"),
            reviewed=body.get("reviewed"),
        )
    except Exception as exc:
        problems.append(f"{where}.like: {_terse(exc)}")
        return None


def _parse_code(raw: Any, where: str, problems: list[str]) -> tuple[CodeDocument, ...]:
    """Parse a layer's declaration of which documents hold its code."""
    if not raw:
        return ()
    if not isinstance(raw, list):
        problems.append(f"{where}.code: expected a list of documents")
        return ()

    out: list[CodeDocument] = []
    seen: set[str] = set()
    for i, node in enumerate(raw):
        at = f"{where}.code[{i}]"
        if not isinstance(node, dict):
            problems.append(f"{at}: expected a mapping with 'id' and 'url'")
            continue
        try:
            doc = CodeDocument(**node)
        except Exception as exc:
            problems.append(f"{at}: {_terse(exc)}")
            continue
        if doc.id in seen:
            # Two entries would fetch to the same file, and the second would
            # silently overwrite the first every run.
            problems.append(f"{at}: document {doc.id!r} declared twice")
            continue
        seen.add(doc.id)
        out.append(doc)
    return tuple(out)


def _adoptions(raw: object, *, where: str, problems: list[str]) -> list[str]:
    """Layer ids whose definitions this layer says it adopts.

    Deliberately dumb: a list of ids, in the order the code names them, and
    nothing is added that the YAML did not write down. The resolver never
    fills this in from the hierarchy, because "the county is above you" is a
    fact about our file layout and not about who wrote your definitions.
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        problems.append(f"{where}.definitions_from: expected a list of layer ids")
        return []
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            problems.append(f"{where}.definitions_from: {item!r} is not a layer id")
            continue
        out.append(item.strip())
    return out


#: Short enough to be a shrug. A ruling that says "n/a" or "not relevant"
#: closes a queue row without telling the next reader anything, which is worse
#: than leaving the row open — the row at least still shows the sentence.
MIN_RULING = 40


def _parse_crossrefs(
    raw: object, *, where: str, problems: list[str]
) -> dict[str, Ruling]:
    """Sections this layer has read and ruled out of the cross-reference queue.

    Keyed by the number the ledger prints. Both halves are checked: a key
    nothing points at is a ruling on a reference that does not exist, and a
    one-word reason is a row closed rather than answered.

    Two authoring forms. A bare string is the original one and stays valid --
    the seventeen rulings written before the vocabulary existed are prose and
    load as ``read``. A mapping carries the shape of the decision beside the
    prose::

        crossrefs:
          "17.62.070": >-
            Setbacks for manufactured homes in a mobile home park ...
          "16.44.050":
            outcome: other_building
            note: >-
              Accessory dwelling unit standards ...

    The note is required in both forms and held to the same length, because
    the outcome is a filter and the note is the argument. A row closed with a
    tag and no reasoning tells the next reader less than an open row does: the
    open row at least still shows the sentence.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{where}.crossrefs: expected a mapping of section -> why")
        return {}
    out: dict[str, Ruling] = {}
    for ref, why in raw.items():
        ref = str(ref).strip()
        if not ref:
            problems.append(f"{where}.crossrefs: a ruling needs a section number")
            continue

        outcome = "read"
        if isinstance(why, dict):
            outcome = str(why.get("outcome", "read")).strip()
            if outcome not in CROSSREF_OUTCOMES:
                problems.append(
                    f"{where}.crossrefs.{ref}: unknown outcome {outcome!r}; "
                    f"one of {', '.join(sorted(CROSSREF_OUTCOMES))}"
                )
                continue
            extra = set(why) - {"outcome", "note"}
            if extra:
                problems.append(
                    f"{where}.crossrefs.{ref}: unexpected "
                    f"{', '.join(sorted(extra))}; a ruling is an outcome and a note"
                )
                continue
            why = why.get("note")

        if not isinstance(why, str) or len(why.strip()) < MIN_RULING:
            problems.append(
                f"{where}.crossrefs.{ref}: a ruling states why the chapter does "
                f"not reach this building, in at least {MIN_RULING} characters"
            )
            continue
        out[ref] = Ruling(" ".join(why.split()), outcome)
    return out


def _parse_zone_rulings(
    raw: object, zones: dict[str, Zone], *, where: str, problems: list[str]
) -> dict[str, ZoneRuling]:
    """Zone codes the county map carries here that are not zone blocks, ruled.

    Keyed by the code as the map prints it (after the layer's own
    normalisation -- Portland's lowercase suffix is stripped before the
    lookup). Both halves are checked: a ruled code that is also a zone block
    is a contradiction, an ``alias`` has to name a block this layer holds,
    and a ``pocket`` has to say whose zoning it is::

        zone_rulings:
          MURm2:
            outcome: alias
            of: MURM2
            note: >-
              One lot on the 2026-09 map, the city's own casing ...
          RRFF5:
            outcome: pocket
            of: or/clackamas/_unincorporated
            note: >-
              County zoning inside the city line ...

    The note is required and held to the cross-reference ruling's length,
    for the same reason: the outcome is a filter and the note is the argument.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{where}.zone_rulings: expected a mapping of code -> ruling")
        return {}
    out: dict[str, ZoneRuling] = {}
    for code, why in raw.items():
        code = str(code).strip()
        if not code:
            problems.append(f"{where}.zone_rulings: a ruling needs a zone code")
            continue
        if code in zones:
            problems.append(
                f"{where}.zone_rulings.{code}: this code is a zone block here; "
                "a code is a zone or a ruling, never both"
            )
            continue
        if not isinstance(why, dict):
            problems.append(f"{where}.zone_rulings.{code}: a ruling is an outcome, a note and, for an alias or a pocket, what it is of")
            continue
        outcome = str(why.get("outcome", "")).strip()
        if outcome not in ZONE_RULING_OUTCOMES:
            problems.append(
                f"{where}.zone_rulings.{code}: unknown outcome {outcome!r}; "
                f"one of {', '.join(sorted(ZONE_RULING_OUTCOMES))}"
            )
            continue
        extra = set(why) - {"outcome", "note", "of", "zone", "observes", "lots", "lots_read"}
        if extra:
            problems.append(
                f"{where}.zone_rulings.{code}: unexpected {', '.join(sorted(extra))}"
            )
            continue
        note = why.get("note")
        if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
            problems.append(
                f"{where}.zone_rulings.{code}: a ruling says what this code is, "
                f"in at least {MIN_RULING} characters"
            )
            continue
        of = why.get("of")
        of = str(of).strip() if of is not None else None
        if outcome == "alias" and of not in zones:
            problems.append(
                f"{where}.zone_rulings.{code}: an alias names a zone block this layer holds; "
                f"{of!r} is not one"
            )
            continue
        if outcome == "pocket" and not of:
            problems.append(f"{where}.zone_rulings.{code}: a pocket says whose zoning it is (of: <layer id>)")
            continue
        zone = why.get("zone")
        zone = str(zone).strip() if zone is not None else None
        if zone is not None and (outcome != "pocket" or not zone):
            problems.append(
                f"{where}.zone_rulings.{code}: only a pocket names the zone it screens under "
                f"in the other layer (zone: <code> or {POCKET_ZONE_FROM_MAP})"
            )
            continue
        observes = _parse_observes(why.get("observes"), outcome, zones.get(of or ""), where=f"{where}.zone_rulings.{code}", problems=problems)
        if observes is None:
            continue
        lots, lots_read = why.get("lots"), why.get("lots_read")
        if lots is not None or lots_read is not None:
            # A by-hand reading of another map, lot by lot: only where the
            # label names no district, and never without saying which map.
            if zone != POCKET_ZONE_FROM_MAP:
                problems.append(
                    f"{where}.zone_rulings.{code}: lots are read by hand only for a "
                    f"pocket whose zone is {POCKET_ZONE_FROM_MAP}"
                )
                continue
            if not isinstance(lots, dict) or not lots or not all(
                str(k).strip() and isinstance(v, str) and v.strip() for k, v in lots.items()
            ):
                problems.append(f"{where}.zone_rulings.{code}: lots maps a TLID to the district a map reads on it")
                continue
            if not isinstance(lots_read, str) or len(lots_read.strip()) < MIN_RULING:
                problems.append(
                    f"{where}.zone_rulings.{code}: lots_read names the map, its date and the share "
                    f"it covered, in at least {MIN_RULING} characters"
                )
                continue
            lots = {str(k).rstrip(): v.strip() for k, v in lots.items()}
            lots_read = " ".join(lots_read.split())
        out[code] = ZoneRuling(
            outcome=outcome,
            note=" ".join(note.split()),
            of=of,
            zone=zone,
            observes=observes,
            lots=lots or {},
            lots_read=lots_read,
        )
    return out


def _parse_observes(
    raw: object, outcome: str, block: Zone | None, *, where: str, problems: list[str]
) -> tuple[str, ...] | None:
    """An alias ruling's ``observes``: the site facts its map code settles.

    Three checks, each a way the list could lie: only an alias may carry one
    (a pocket screens under another layer, whose variants this layer does
    not write); every name is a registered SITE FACT (an elective is the
    developer's to take, never the map's to give); and every name is one a
    variant of the aliased block turns on -- a fact fed to nothing is a
    claim nobody can see acted on. None where a check failed.
    """
    if raw is None:
        return ()
    if outcome != "alias":
        problems.append(f"{where}.observes: only an alias ruling observes a fact")
        return None
    if not isinstance(raw, list) or not all(isinstance(n, str) for n in raw) or not raw:
        problems.append(f"{where}.observes: expected a list of site-fact names")
        return None
    names = tuple(n.strip() for n in raw)
    turned_on = {
        name
        for value in (block.values.values() if block is not None else ())
        for variant in value.variants
        for name in variant.when
    }
    for name in names:
        defn = CONDITIONS.get(name)
        if defn is None or defn.kind != "site_fact":
            problems.append(f"{where}.observes: {name!r} is not a registered site fact")
            return None
        if name not in turned_on:
            problems.append(
                f"{where}.observes: no variant of the aliased block turns on {name!r}"
            )
            return None
    return names


def _parse_neighbours(
    raw: object, *, where: str, problems: list[str]
) -> dict[str, NeighbourRule]:
    """Which zone codes across a lot line are which, per neighbour-zoning
    condition -- the layer's reading of its own code::

        neighbours:
          abuts_nonresidential_zone:
            true_for: [OS, RX, CR, CM1, CM2, CM3, CE, CX, EG1, EG2, EX, IG1, IG2, IH]
            false_for: [RF, R20, R10, R7, R5, R2.5, RM1, RM2, RM3, RM4, RMP, IR]
            quote: "or/multnomah/portland/33.130.txt#L832-L836"
            cite: PCC 33.130.215.B.2
            note: >-
              "no minimum setback ... from a lot line that abuts an OS, RX,
              C, E or CI zone"; "from a lot line that abuts an RF through
              RM4, RMP, or IR zone is 10 feet" ...

    Only the three registered neighbour-zoning conditions, and the
    across-the-street ones read per street line
    (``ACROSS_STREET_CONDITIONS``), may appear; both
    lists are required, are disjoint, and hold codes as strings; the quote
    and a note of a ruling's length are required, because the list is a
    reading and a reading without its sentence is a recollection. The lists
    are ``true_for`` and ``false_for`` and not ``yes`` and ``no``, which
    YAML reads as booleans before the loader sees them.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{where}.neighbours: expected a mapping of condition -> lists")
        return {}
    out: dict[str, NeighbourRule] = {}
    for name, body in raw.items():
        name = str(name).strip()
        at = f"{where}.neighbours.{name}"
        if name not in NEIGHBOUR_ZONE_CONDITIONS + ACROSS_STREET_CONDITIONS:
            problems.append(
                f"{at}: not a neighbour-zoning condition; one of "
                f"{', '.join(NEIGHBOUR_ZONE_CONDITIONS + ACROSS_STREET_CONDITIONS)}"
            )
            continue
        if not isinstance(body, dict):
            problems.append(f"{at}: expected true_for, false_for, quote and note")
            continue
        extra = set(body) - {"true_for", "false_for", "quote", "cite", "note"}
        if extra:
            problems.append(f"{at}: unexpected {', '.join(sorted(str(e) for e in extra))}")
            continue
        lists: dict[str, tuple[str, ...]] = {}
        bad = False
        for side in ("true_for", "false_for"):
            codes = body.get(side)
            if not isinstance(codes, list) or not codes or not all(
                isinstance(c, (str, int, float)) for c in codes
            ):
                problems.append(f"{at}.{side}: a non-empty list of zone codes")
                bad = True
                continue
            lists[side] = tuple(dict.fromkeys(str(c).strip() for c in codes))
        if bad:
            continue
        both = set(lists["true_for"]) & set(lists["false_for"])
        if both:
            problems.append(f"{at}: on both sides of the line: {', '.join(sorted(both))}")
            continue
        quote = body.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            problems.append(f"{at}: a quote of the sentence the lists are read from")
            continue
        note = body.get("note")
        if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
            problems.append(
                f"{at}: a note saying how the code sorts its zones, in at least {MIN_RULING} characters"
            )
            continue
        cite = body.get("cite")
        out[name] = NeighbourRule(
            condition=name,
            true_for=lists["true_for"],
            false_for=lists["false_for"],
            quote=quote.strip(),
            cite=None if cite is None else str(cite).strip(),
            note=" ".join(note.split()),
        )
    return out


def _parse_private_drives(
    raw: object, *, where: str, problems: list[str]
) -> PrivateDriveRuling | None:
    """Whether a private drive the lot abuts is a street here::

        private_drives:
          street: true
          quote: "or/clackamas/wilsonville/4.planning.txt#L795"
          says: "abut a street or private drive"
          cite: WDC 4.001(157)
          note: >-
            ...

    ``street`` is a boolean; ``quote`` a store pointer, ``says`` words the
    pointed line holds (checked against the store by the tests); ``note``
    the argument, at a ruling's length. Absent: the code is silent.
    """
    if raw is None:
        return None
    at = f"{where}.private_drives"
    if not isinstance(raw, dict):
        problems.append(f"{at}: expected street, quote, says and note")
        return None
    extra = set(raw) - {"street", "access_choice", "doors", "quote", "says", "cite", "note"}
    if extra:
        problems.append(f"{at}: unexpected {', '.join(sorted(str(e) for e in extra))}")
        return None
    street = raw.get("street")
    if not isinstance(street, bool):
        problems.append(f"{at}.street: true or false")
        return None
    quote, says, note = raw.get("quote"), raw.get("says"), raw.get("note")
    if not isinstance(quote, str) or "#L" not in quote:
        problems.append(f"{at}.quote: a store pointer, path#Lnn")
        return None
    if not isinstance(says, str) or not says.strip():
        problems.append(f"{at}.says: the words the quoted line holds")
        return None
    if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
        problems.append(f"{at}: a note of at least {MIN_RULING} characters")
        return None
    choice = raw.get("access_choice", False)
    if not isinstance(choice, bool) or (choice and not street):
        problems.append(f"{at}.access_choice: true or false, and only with street: true")
        return None
    doors = raw.get("doors")
    if doors is not None and (not isinstance(doors, bool) or (doors and not street)):
        problems.append(f"{at}.doors: true or false, and true only with street: true")
        return None
    cite = raw.get("cite")
    return PrivateDriveRuling(
        street=street, access_choice=choice, doors=doors, quote=quote.strip(), says=says.strip(),
        cite=None if cite is None else str(cite), note=note.strip(),
    )


def _parse_freeways(raw: object, *, where: str, problems: list[str]) -> FreewayRuling | None:
    """Whether a freeway or its ramp is a street here::

        freeways:
          street: false
          quote: "or/multnomah/portland/33.910/33.910.030.txt#L999"
          says: "the interstate freeways and the Sunset Highway including their ramps"
          cite: PCC 33.910.030 (Street)
          note: >-
            ...
          connectors_street: true      # optional, FOLLOWUPS 215 F2
          connectors_quote: "...#L1010"
          connectors_says: "A right-of-way that is intended for motor vehicle"

    A layer read only on its slip roads leaves out ``street``, ``quote`` and
    ``says`` (FOLLOWUPS 220): its freeway lines stay screened both ways.

    The shape of ``private_drives`` (:func:`_parse_private_drives`) without
    its ``access_choice``. Absent: the code is silent.
    """
    if raw is None:
        return None
    at = f"{where}.freeways"
    if not isinstance(raw, dict):
        problems.append(f"{at}: expected street, quote, says and note")
        return None
    extra = set(raw) - {
        "street", "quote", "says", "cite", "note",
        "connectors_street", "connectors_quote", "connectors_says",
    }
    if extra:
        problems.append(f"{at}: unexpected {', '.join(sorted(str(e) for e in extra))}")
        return None
    street = raw.get("street")
    connectors = raw.get("connectors_street", False)
    # A layer read only on its slip roads declares no freeway reading
    # (FOLLOWUPS 220): street, quote and says go together or not at all.
    freeway_read = street is not None or "quote" in raw or "says" in raw
    if freeway_read and not isinstance(street, bool):
        problems.append(f"{at}.street: true or false")
        return None
    if not freeway_read and connectors is not True:
        problems.append(f"{at}: street (true or false), or connectors_street: true")
        return None
    c_quote, c_says = raw.get("connectors_quote"), raw.get("connectors_says")
    if not isinstance(connectors, bool):
        problems.append(f"{at}.connectors_street: true or false")
        return None
    if connectors and (not isinstance(c_quote, str) or "#L" not in c_quote):
        problems.append(f"{at}.connectors_quote: a store pointer, path#Lnn")
        return None
    if connectors and (not isinstance(c_says, str) or not c_says.strip()):
        problems.append(f"{at}.connectors_says: the words the quoted line holds")
        return None
    quote, says, note = raw.get("quote"), raw.get("says"), raw.get("note")
    if freeway_read and (not isinstance(quote, str) or "#L" not in quote):
        problems.append(f"{at}.quote: a store pointer, path#Lnn")
        return None
    if freeway_read and (not isinstance(says, str) or not says.strip()):
        problems.append(f"{at}.says: the words the quoted line holds")
        return None
    if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
        problems.append(f"{at}: a note of at least {MIN_RULING} characters")
        return None
    cite = raw.get("cite")
    return FreewayRuling(
        street=street,
        quote=quote.strip() if isinstance(quote, str) else None,
        says=says.strip() if isinstance(says, str) else None,
        cite=None if cite is None else str(cite), note=note.strip(),
        connectors_street=connectors,
        connectors_quote=c_quote.strip() if isinstance(c_quote, str) else None,
        connectors_says=c_says.strip() if isinstance(c_says, str) else None,
    )


_SIGHT_KEYS = frozenset({
    "status", "kind", "legs_ft", "base_ft", "depth_ft", "depth_from", "sight_ft",
    "eye_back_ft", "basis", "except_zones", "unsettled_zones", "exempt_no_setback",
    "exempt_at_lot_line", "note_only", "quote", "says", "source", "cite", "ruling", "note",
    "zone_legs_ft", "vehicles", "driveways", "vehicles_quote", "alley", "alley_legs_ft",
    "alley_quote", "class_map", "class_rank_min", "engineer_set", "wide_from_ft", "wide_legs_ft",
    "row_width_legs_ft", "row_width_quote",
})
_SIGHT_KINDS = {"corner": ("triangle", "asymmetric", "wedge"), "driveway": ("edge", "apex", "wedge")}


def _feet(raw: object) -> tuple[float, ...] | None:
    """A figure or a list of figures (options), each a positive number."""
    vals = raw if isinstance(raw, list) else [raw]
    out: list[float] = []
    for v in vals:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            return None
        out.append(float(v))
    return tuple(out)


def _parse_sight_rule(raw: object, *, at: str, which: str, problems: list[str]) -> SightRule | None:
    from flats.rules.model import CLEAR_VISION_ALLEY, CLEAR_VISION_BASES, CLEAR_VISION_STATUSES

    if not isinstance(raw, dict):
        problems.append(f"{at}: expected status, legs_ft, basis, quote and note")
        return None
    extra = set(raw) - _SIGHT_KEYS
    if extra:
        problems.append(f"{at}: unexpected {', '.join(sorted(str(e) for e in extra))}")
        return None
    status = raw.get("status")
    if status not in CLEAR_VISION_STATUSES:
        problems.append(f"{at}.status: one of {', '.join(CLEAR_VISION_STATUSES)}")
        return None
    kind = raw.get("kind", _SIGHT_KINDS[which][0])
    if kind not in _SIGHT_KINDS[which]:
        problems.append(f"{at}.kind: one of {', '.join(_SIGHT_KINDS[which])}")
        return None
    basis = raw.get("basis", "lot_line")
    if basis not in CLEAR_VISION_BASES:
        problems.append(f"{at}.basis: one of {', '.join(CLEAR_VISION_BASES)}")
        return None
    note = raw.get("note")
    if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
        problems.append(f"{at}: a note of at least {MIN_RULING} characters")
        return None
    quote, says, source = raw.get("quote"), raw.get("says"), raw.get("source")
    if quote is not None and (not isinstance(quote, str) or "#L" not in quote):
        problems.append(f"{at}.quote: a store pointer, path#Lnn")
        return None
    if quote is not None and (not isinstance(says, str) or not says.strip()):
        problems.append(f"{at}.says: the words the quoted line holds")
        return None
    if source is not None and (not isinstance(source, str) or "#L" not in source):
        problems.append(f"{at}.source: a manual pointer, path#Lnn")
        return None
    if status == "read" and quote is None and source is None:
        problems.append(f"{at}: a read rule needs a quote or a source")
        return None
    nums: dict[str, object] = {}
    for key in ("legs_ft", "sight_ft", "wide_legs_ft"):
        if key in raw:
            got = _feet(raw[key])
            if got is None:
                problems.append(f"{at}.{key}: a positive figure or a list of them")
                return None
            nums[key] = got
    for key in ("base_ft", "depth_ft", "eye_back_ft", "wide_from_ft"):
        if key in raw:
            got = _feet(raw[key])
            if got is None or len(got) != 1:
                problems.append(f"{at}.{key}: one positive figure")
                return None
            nums[key] = got[0]
    if status != "none":
        need = {"triangle": "legs_ft", "asymmetric": "legs_ft", "edge": "legs_ft",
                "wedge": "sight_ft", "apex": "base_ft"}[kind]
        if need not in nums:
            problems.append(f"{at}.{need}: required for a {kind}")
            return None
        if kind == "asymmetric" and len(nums["legs_ft"]) != 2:  # type: ignore[arg-type]
            problems.append(f"{at}.legs_ft: [through street, other street]")
            return None
        if kind == "wedge" and "eye_back_ft" not in nums:
            problems.append(f"{at}.eye_back_ft: required for a wedge")
            return None
        if kind == "apex" and ("depth_ft" not in nums and raw.get("depth_from") != "front_setback"):
            problems.append(f"{at}.depth_ft: required for an apex (or depth_from: front_setback)")
            return None
    if ("wide_from_ft" in nums) != ("wide_legs_ft" in nums) or (
        "wide_from_ft" in nums and which != "driveway"
    ):
        problems.append(f"{at}: wide_from_ft and wide_legs_ft together, on a driveway rule only")
        return None
    depth_from = raw.get("depth_from")
    if depth_from is not None and depth_from not in ("curb", "lot_line", "front_setback"):
        problems.append(f"{at}.depth_from: curb, lot_line or front_setback")
        return None
    flags = {}
    for key in ("exempt_no_setback", "exempt_at_lot_line", "note_only", "vehicles", "driveways"):
        v = raw.get(key, False)
        if not isinstance(v, bool):
            problems.append(f"{at}.{key}: true or false")
            return None
        flags[key] = v
    zones = {}
    for key in ("except_zones", "unsettled_zones"):
        v = raw.get(key, [])
        if not isinstance(v, list) or not all(isinstance(z, str) for z in v):
            problems.append(f"{at}.{key}: a list of zone codes")
            return None
        zones[key] = tuple(v)
    extras: dict[str, object] = {}
    if (flags["vehicles"] or flags["driveways"]) and not _pointer(raw.get("vehicles_quote")):
        problems.append(f"{at}.vehicles_quote: the words that keep vehicles out, path#Lnn")
        return None
    if raw.get("vehicles_quote") is not None:
        extras["vehicles_quote"] = str(raw["vehicles_quote"]).strip()
    alley = raw.get("alley", "unread")
    if alley not in CLEAR_VISION_ALLEY:
        problems.append(f"{at}.alley: one of {', '.join(CLEAR_VISION_ALLEY)}")
        return None
    if alley != "unread" and not _pointer(raw.get("alley_quote")):
        problems.append(f"{at}.alley_quote: the words that size or exclude alley corners, path#Lnn")
        return None
    if alley == "read":
        got = _feet(raw.get("alley_legs_ft"))
        if got is None:
            problems.append(f"{at}.alley_legs_ft: required for a read alley corner")
            return None
        extras["alley_legs_ft"] = got
    extras["alley"] = alley
    if raw.get("alley_quote") is not None:
        extras["alley_quote"] = str(raw["alley_quote"]).strip()
    cmap, cmin = raw.get("class_map"), raw.get("class_rank_min")
    if (cmap is None) != (cmin is None) or (
        cmap is not None
        and (not isinstance(cmap, str) or isinstance(cmin, bool) or not isinstance(cmin, int))
    ):
        problems.append(f"{at}: class_map (a TSP map key) and class_rank_min (an integer) together")
        return None
    if cmap is not None:
        extras["class_map"], extras["class_rank_min"] = cmap, cmin
    engineer = raw.get("engineer_set")
    if engineer is not None:
        # The ruling that makes the engineer-set area a flag (Steph 2026-11-14,
        # corners; 2026-12-13, Hillsboro's driveway area). On a read rule it
        # reaches only the rule's unsettled_zones (Cornelius CMU, coordinator
        # call 2026-12-09-cornelius-cmu-sight-case-by-case-green).
        unsettled = status == "unsettled" or bool(zones["unsettled_zones"])
        if not unsettled or not isinstance(engineer, str) or not engineer.strip():
            problems.append(
                f"{at}.engineer_set: a ruling id, on an unsettled rule (or one with unsettled_zones) only"
            )
            return None
        extras["engineer_set"] = engineer.strip()
    if raw.get("row_width_legs_ft") is not None or raw.get("row_width_quote") is not None:
        # A figure by right-of-way width (Gladstone GMC 17.54.020(1),
        # FOLLOWUPS 239): printed [right-of-way, leg] rows, each leg one of
        # the rule's own figures, on a corner triangle.
        table = raw.get("row_width_legs_ft")
        pairs: list[tuple[float, float]] = []
        ok = which == "corner" and kind == "triangle" and isinstance(table, list) and bool(table)
        for pair in table if ok else ():  # type: ignore[union-attr]
            got = _feet(pair) if isinstance(pair, list) else None
            if got is None or len(got) != 2 or got[1] not in nums.get("legs_ft", ()):  # type: ignore[operator]
                ok = False
                break
            pairs.append((got[0], got[1]))
        if not ok or not _pointer(raw.get("row_width_quote")):
            problems.append(
                f"{at}.row_width_legs_ft: [[right-of-way, leg], ...] with each leg one of legs_ft, "
                "on a corner triangle, and row_width_quote (path#Lnn)"
            )
            return None
        extras["row_width_legs_ft"] = tuple(pairs)
        extras["row_width_quote"] = str(raw["row_width_quote"]).strip()
    zone_legs: dict[str, tuple[float, ...]] = {}
    for z, v in (raw.get("zone_legs_ft") or {}).items():
        got = _feet(v)
        if got is None:
            problems.append(f"{at}.zone_legs_ft.{z}: a positive figure or a list of them")
            return None
        zone_legs[str(z)] = got
    return SightRule(
        zone_legs_ft=zone_legs,
        status=status, kind=kind, basis=basis, depth_from=depth_from,
        quote=None if quote is None else quote.strip(),
        says=None if says is None else str(says).strip(),
        source=None if source is None else source.strip(),
        cite=str(raw.get("cite") or ""), ruling=raw.get("ruling"), note=note.strip(),
        **nums, **flags, **zones, **extras,  # type: ignore[arg-type]
    )


def _pointer(raw: object) -> bool:
    """A ``path#Lnn`` pointer (store or manual)."""
    return isinstance(raw, str) and "#L" in raw


def _parse_clear_vision(
    raw: object, *, where: str, problems: list[str]
) -> ClearVision | None:
    """The corner and driveway clear-vision areas (FOLLOWUPS 161)::

        clear_vision:
          corner:
            status: read
            legs_ft: 30
            basis: lot_line
            quote: "or/washington/tigard/tdc.18.930.vision-clearance.txt#L61"
            says: "..."
            cite: TDC 18.930.030
            note: >-
              ...
          driveway: {...}

    Figures are stored as printed; :mod:`flats.geom.sight_triangle` draws
    them. Absent: the layer is not checked (a test holds every eligible
    layer to declaring one).
    """
    if raw is None:
        return None
    at = f"{where}.clear_vision"
    if not isinstance(raw, dict) or set(raw) - {"corner", "driveway"}:
        problems.append(f"{at}: expected corner and/or driveway")
        return None
    rules: dict[str, SightRule | None] = {}
    for which in ("corner", "driveway"):
        if raw.get(which) is None:
            rules[which] = None
            continue
        got = _parse_sight_rule(raw[which], at=f"{at}.{which}", which=which, problems=problems)
        if got is None:
            return None
        rules[which] = got
    return ClearVision(**rules)


def _parse_parks(
    raw: object, *, where: str, problems: list[str]
) -> dict[str, ParkRule]:
    """Which kinds of Metro ORCA open land this code calls a park::

        parks:
          abuts_park:
            true_for: [Park]
            false_for: [Home Owners Association, School Land, Cemetery]
            quote: "or/multnomah/troutdale/1.020.definitions.txt#L686-L687"
            cite: TDC 1.020 (Park)
            note: >-
              "A forest, reservation, playground, beach, recreation center or
              any other area in the City, owned, operated, or maintained by
              the City and devoted to active or passive recreation" ...

    Only the registered park conditions may appear. ``true_for`` is required
    and non-empty; ``false_for`` may be empty (every other kind then leaves
    a line unresolved); both hold ORCA unit types (``ORCA_UNIT_TYPES``) and
    are disjoint. The quote and a note of a ruling's length are required,
    for the reason ``neighbours`` requires them.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{where}.parks: expected a mapping of condition -> lists")
        return {}
    out: dict[str, ParkRule] = {}
    for name, body in raw.items():
        name = str(name).strip()
        at = f"{where}.parks.{name}"
        if name not in PARK_CONDITIONS:
            problems.append(f"{at}: not a park condition; one of {', '.join(PARK_CONDITIONS)}")
            continue
        if not isinstance(body, dict):
            problems.append(f"{at}: expected true_for, false_for, quote and note")
            continue
        extra = set(body) - {"true_for", "false_for", "quote", "cite", "note"}
        if extra:
            problems.append(f"{at}: unexpected {', '.join(sorted(str(e) for e in extra))}")
            continue
        lists: dict[str, tuple[str, ...]] = {}
        bad = False
        for side in ("true_for", "false_for"):
            kinds = body.get(side)
            if side == "false_for" and kinds is None:
                lists[side] = ()
                continue
            if not isinstance(kinds, list) or (side == "true_for" and not kinds) or not all(
                isinstance(k, str) for k in kinds
            ):
                problems.append(f"{at}.{side}: a list of ORCA unit types")
                bad = True
                continue
            unknown = sorted({k.strip() for k in kinds} - ORCA_UNIT_TYPES)
            if unknown:
                problems.append(
                    f"{at}.{side}: not an ORCA unit type: {', '.join(unknown)} "
                    f"(one of {', '.join(sorted(ORCA_UNIT_TYPES))})"
                )
                bad = True
                continue
            lists[side] = tuple(dict.fromkeys(k.strip() for k in kinds))
        if bad:
            continue
        both = set(lists["true_for"]) & set(lists["false_for"])
        if both:
            problems.append(f"{at}: on both sides of the line: {', '.join(sorted(both))}")
            continue
        quote = body.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            problems.append(f"{at}: a quote of the code's definition of a park")
            continue
        note = body.get("note")
        if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
            problems.append(
                f"{at}: a note saying which open land the code calls a park, in at least {MIN_RULING} characters"
            )
            continue
        cite = body.get("cite")
        out[name] = ParkRule(
            condition=name,
            true_for=lists["true_for"],
            false_for=lists["false_for"],
            quote=quote.strip(),
            cite=None if cite is None else str(cite).strip(),
            note=" ".join(note.split()),
        )
    return out


def _parse_drawn_areas(
    raw: object, zones: Mapping[str, Zone], *, where: str, problems: list[str]
) -> dict[str, DrawnArea]:
    """The boundaries this code draws inside a zone, traced here::

        drawn_areas:
          residential_sub_district:
            condition: inside_mapped_use_area
            zones: [CC]
            file: or/clackamas/tualatin/residential-sub-district.geojson
            source: Comprehensive Plan Map 10-3, blocks 2, 3 ... traced ...
            quote: "or/clackamas/tualatin/58.central-tualatin-overlay.txt#L20-L22"
            cite: TDC 58.110, 58.200(2)(a)
            note: >-
              Why these blocks, and how the tracing was made ...

    Only a registered drawn condition (``DRAWN_CONDITIONS``); zones that are
    zone blocks of this layer, none of them answered by two areas for the
    same condition; a GeoJSON FeatureCollection under ``AREAS_ROOT`` drawn in
    EPSG:2913; a source, a quote and a note of a ruling's length.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{where}.drawn_areas: expected a mapping of area name -> area")
        return {}
    out: dict[str, DrawnArea] = {}
    claimed: dict[tuple[str, str], str] = {}
    for name, body in raw.items():
        name = str(name).strip()
        at = f"{where}.drawn_areas.{name}"
        if not isinstance(body, dict):
            problems.append(f"{at}: expected condition, zones, file, source, quote and note")
            continue
        extra = set(body) - {"condition", "zones", "file", "source", "quote", "cite", "note", "within_ft"}
        if extra:
            problems.append(f"{at}: unexpected {', '.join(sorted(str(e) for e in extra))}")
            continue
        cond = str(body.get("condition") or "").strip()
        if cond not in DRAWN_CONDITIONS:
            problems.append(f"{at}.condition: one of {', '.join(DRAWN_CONDITIONS)}")
            continue
        listed = body.get("zones")
        if not isinstance(listed, list) or not listed:
            problems.append(f"{at}.zones: a list of this layer's zone blocks")
            continue
        names = tuple(dict.fromkeys(str(z).strip() for z in listed))
        missing = [z for z in names if z not in zones]
        if missing:
            problems.append(f"{at}.zones: not a zone block here: {', '.join(missing)}")
            continue
        twice = [z for z in names if (cond, z) in claimed]
        if twice:
            problems.append(
                f"{at}.zones: {', '.join(twice)} already answered for {cond} by "
                f"{', '.join(sorted({claimed[(cond, z)] for z in twice}))}"
            )
            continue
        file = str(body.get("file") or "").strip()
        problem = _area_file_problem(file)
        if problem:
            problems.append(f"{at}.file: {problem}")
            continue
        within = body.get("within_ft")
        if within is not None:
            problem = _line_area_problem(within, file)
            if problem:
                problems.append(f"{at}.within_ft: {problem}")
                continue
        texts = {k: body.get(k) for k in ("source", "quote")}
        blank = [k for k, v in texts.items() if not isinstance(v, str) or not v.strip()]
        if blank:
            problems.append(f"{at}: {' and '.join(blank)} required")
            continue
        note = body.get("note")
        if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
            problems.append(f"{at}: a note saying what the area is and why, in at least {MIN_RULING} characters")
            continue
        cite = body.get("cite")
        for z in names:
            claimed[(cond, z)] = name
        out[name] = DrawnArea(
            name=name,
            condition=cond,
            zones=names,
            file=file,
            source=" ".join(str(texts["source"]).split()),
            quote=str(texts["quote"]).strip(),
            cite=None if cite is None else str(cite).strip(),
            note=" ".join(note.split()),
            within_ft=None if within is None else float(within),
        )
    return out


def _line_area_problem(within: object, file: str) -> str | None:
    """Why a ``within_ft`` area is not one this loader accepts, or None: the
    distance is a positive number of feet, and every feature of ``file`` is a
    line. A polygon is refused, so a tracing of an area is never taken for the
    line the code measures from, unless the feature says ``REACH: area``: an
    area the code reaches as a whole (Washington County's TSP Special Area
    Street Corridors, where the street's line is not yet drawn), which a lot
    inside is at distance 0 from (:func:`flats.geom.drawn.within_line`)."""
    if isinstance(within, bool) or not isinstance(within, (int, float)) or within <= 0:
        return "a positive distance in feet"
    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    kinds = {
        str((f.get("geometry") or {}).get("type"))
        for f in data["features"]
        if not (
            (f.get("properties") or {}).get("REACH") == "area"
            and (f.get("geometry") or {}).get("type") in ("Polygon", "MultiPolygon")
        )
    }
    if not kinds <= {"LineString", "MultiLineString"}:
        return f"the file must hold lines only, not {', '.join(sorted(kinds))}"
    return None


def _parse_lot_zones(
    raw: object, zones: Mapping[str, Zone], *, where: str, problems: list[str]
) -> dict[str, LotZone]:
    """Tax lots whose zone is read off the city's own map by hand::

        lot_zones:
          1N335CD01200:
            zone: R-10
            source: City of Cornelius Zoning Map, April 2025 ...
            note: >-
              Why this lot, and how it was identified ...

    The zone is a zone block of this layer; a source and a note of a ruling's
    length are required, because this overrides the zoning layer for one lot.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{where}.lot_zones: expected a mapping of tax lot -> zone")
        return {}
    out: dict[str, LotZone] = {}
    for tlid, body in raw.items():
        tlid = str(tlid).strip()
        at = f"{where}.lot_zones.{tlid}"
        if not isinstance(body, dict) or set(body) - {"zone", "source", "note"}:
            problems.append(f"{at}: expected zone, source and note")
            continue
        zone = str(body.get("zone") or "").strip()
        if zone not in zones:
            problems.append(f"{at}.zone: not a zone block here: {zone or 'nothing'}")
            continue
        source, note = body.get("source"), body.get("note")
        if not isinstance(source, str) or not source.strip():
            problems.append(f"{at}.source: the map the zone is read from")
            continue
        if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
            problems.append(f"{at}.note: why this lot, in at least {MIN_RULING} characters")
            continue
        out[tlid] = LotZone(
            tlid=tlid, zone=zone, source=" ".join(source.split()), note=" ".join(note.split())
        )
    return out


def _area_file_problem(file: str) -> str | None:
    """Why ``file`` is not a traced area this loader accepts, or None."""
    if not file:
        return "a GeoJSON file under flats/config/areas"
    path = AREAS_ROOT / file
    if not path.is_file():
        return f"no such file under flats/config/areas: {file}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"not JSON: {_terse(exc)}"
    if data.get("type") != "FeatureCollection" or not data.get("features"):
        return "a GeoJSON FeatureCollection with at least one feature"
    crs = str(((data.get("crs") or {}).get("properties") or {}).get("name") or "")
    if not crs.endswith(AREA_CRS):
        return f"drawn in {AREA_CRS} (the crs member says {crs or 'nothing'})"
    return None


def _parse_readings(
    raw: object, *, where: str, problems: list[str]
) -> dict[str, Reading]:
    """Sections of this layer's own documents that have been read and ruled.

    The cross-reference block's twin, one step nearer home. ``crossrefs``
    records a chapter the store cannot open; this records a chapter it can,
    which somebody opened, and decided about::

        readings:
          "4.1100.downtown.txt#4.1152":
            queue: nofield
            outcome: design
            note: >-
              Facade articulation for the downtown design district ...
            fingerprint: 3f9a1c2b8e7d4560

    Always a mapping. There is no bare-string form and there will not be one:
    every ruling here was written by this queue, which knows its own outcome,
    and admitting a shape with no outcome would put untagged rows into a ledger
    whose whole purpose is to be counted by outcome.

    The fingerprint is optional and its absence is not an error -- a ruling can
    be written by hand -- but it is what lets a re-fetched document reopen the
    card instead of leaving it closed against words nobody has seen.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{where}.readings: expected a mapping of section -> ruling")
        return {}
    out: dict[str, Reading] = {}
    for key, body in raw.items():
        key = str(key).strip()
        if not key or "#" not in key:
            problems.append(
                f"{where}.readings: a key is '<document>#<section>'; got {key!r}"
            )
            continue
        if not isinstance(body, dict):
            problems.append(
                f"{where}.readings.{key}: a ruling is a queue, an outcome and a note"
            )
            continue
        extra = set(body) - {"queue", "outcome", "note", "fingerprint"}
        if extra:
            problems.append(
                f"{where}.readings.{key}: unexpected {', '.join(sorted(extra))}"
            )
            continue

        queue = str(body.get("queue", "")).strip()
        if queue not in READING_OUTCOMES:
            problems.append(
                f"{where}.readings.{key}: unknown queue {queue!r}; "
                f"one of {', '.join(sorted(READING_OUTCOMES))}"
            )
            continue
        outcome = str(body.get("outcome", "")).strip()
        # Checked against the queue that asked, not against every outcome the
        # vocabulary holds. "Different building" is a real answer to a section
        # we have no field for and a meaningless one to a chapter nobody has
        # opened, and a ruling that answers a question it was not asked is the
        # kind of row that reads fine and means nothing.
        if outcome not in READING_OUTCOMES[queue]:
            problems.append(
                f"{where}.readings.{key}: {outcome!r} is not an answer the "
                f"{queue} queue asks for; one of "
                f"{', '.join(sorted(READING_OUTCOMES[queue]))}"
            )
            continue
        note = body.get("note")
        if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
            problems.append(
                f"{where}.readings.{key}: a ruling states what was read and why "
                f"it does or does not reach this building, in at least "
                f"{MIN_RULING} characters"
            )
            continue
        out[key] = Reading(
            queue=queue,
            outcome=outcome,
            note=" ".join(note.split()),
            fingerprint=str(body.get("fingerprint", "")).strip(),
        )
    return out


def _parse_words(
    raw: object, *, where: str, problems: list[str]
) -> dict[str, Reading]:
    """What the words this layer's standards are written in mean here::

        words:
          lot width:
            queue: defined
            outcome: differs
            note: >-
              Measured at the building line, not the frontage, so the 50 ft
              minimum is not the same 50 ft as Portland's ...
            fingerprint: 8c14be07a2f9

    Keyed by the word as :data:`flats.encode.words.GOVERNS` names it, in our
    vocabulary rather than the city's -- a code that files the entry "Lot,
    Width" and another that writes "lot width" are answering the same question,
    and keying on their spelling would make the ledger uncountable.

    ``queue`` is the standing the card had when it was answered. Checked
    against the outcome for the same reason a reading is: "means what we
    assumed" is not an answer anybody can give about a glossary nobody has
    opened, and a ruling that answers a question it was not asked reads fine
    and means nothing.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{where}.words: expected a mapping of word -> ruling")
        return {}
    out: dict[str, Reading] = {}
    for key, body in raw.items():
        term = str(key).strip().lower()
        if not term:
            problems.append(f"{where}.words: a key is the word being ruled on")
            continue
        if not isinstance(body, dict):
            problems.append(
                f"{where}.words.{term}: a ruling is a standing, an outcome and a note"
            )
            continue
        extra = set(body) - {"queue", "outcome", "note", "fingerprint"}
        if extra:
            problems.append(
                f"{where}.words.{term}: unexpected {', '.join(sorted(extra))}"
            )
            continue

        standing = str(body.get("queue", "")).strip()
        if standing not in WORD_OUTCOMES:
            problems.append(
                f"{where}.words.{term}: unknown standing {standing!r}; "
                f"one of {', '.join(sorted(WORD_OUTCOMES))}"
            )
            continue
        outcome = str(body.get("outcome", "")).strip()
        if outcome not in WORD_OUTCOMES[standing]:
            problems.append(
                f"{where}.words.{term}: {outcome!r} is not an answer asked of a "
                f"{standing} word; one of "
                f"{', '.join(sorted(WORD_OUTCOMES[standing]))}"
            )
            continue
        note = body.get("note")
        if not isinstance(note, str) or len(note.strip()) < MIN_RULING:
            problems.append(
                f"{where}.words.{term}: a ruling states what the code says and "
                f"how it differs from how we measure, in at least "
                f"{MIN_RULING} characters"
            )
            continue
        out[term] = Reading(
            queue=standing,
            outcome=outcome,
            note=" ".join(note.split()),
            fingerprint=str(body.get("fingerprint", "")).strip(),
        )
    return out


def _terse(exc: Exception) -> str:
    """Pydantic errors are verbose; keep the message a reviewer can scan."""
    msg = str(exc).replace("\n", " ")
    return msg[:300]


#: The *safe* loader, C-accelerated where PyYAML was built against libyaml and
#: the pure-Python one where it was not. Both are safe in the sense that
#: matters -- ``yaml.safe_load`` is exactly ``yaml.load(text, SafeLoader)``,
#: and ``CSafeLoader`` resolves the same closed tag set, so neither will
#: construct a Python object out of a rule file.
#:
#: Every review screen re-reads all nineteen jurisdiction files,
#: and the pure-Python scanner is most of what that costs -- two and a half
#: seconds a page, spent tokenising files that have not changed. Same grammar,
#: same safe tag set, same ``yaml.YAMLError`` on a file we cannot read; only
#: the speed differs, so there is nothing here to fall back *from* if a build
#: lacks the extension.
_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


_SET_ASIDE_QUOTE = re.compile(r"^[^#\s]+#L\d+(?:-L\d+)?(?:,L\d+(?:-L\d+)?)*$")


def _parse_set_aside(
    raw: Any, zones: Mapping[str, Zone], *, where: str, problems: list[str]
) -> tuple[SetAside, ...]:
    """The ``set_aside:`` list: located refusals, each a quote and a why."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        problems.append(f"{where}.set_aside: expected a list")
        return ()
    out = []
    for n, item in enumerate(raw):
        here = f"{where}.set_aside[{n}]"
        if not isinstance(item, dict) or set(item) - {"quote", "why", "zones"}:
            problems.append(f"{here}: expected quote, why and optional zones")
            continue
        quote = str(item.get("quote") or "")
        if not _SET_ASIDE_QUOTE.match(quote):
            problems.append(f"{here}: quote {quote!r} is not <document>#L<a>-L<b>")
            continue
        named = tuple(str(z) for z in item.get("zones") or ())
        unknown = [z for z in named if z not in zones]
        if unknown:
            problems.append(f"{here}: zones {unknown} are not zone blocks here")
            continue
        out.append(SetAside(quote=quote, why=str(item.get("why") or ""), zones=named))
    return tuple(out)


def _parse_parity(
    raw: Any, layer_cite: Mapping[str, Any] | None, *, where: str, problems: list[str]
) -> tuple[Parity, ...]:
    """The ``parity:`` list: a standard clipped to another of the same zone's
    (see :class:`Parity`). Each carries its own citation and quote."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        problems.append(f"{where}.parity: expected a list")
        return ()
    keys = {"field", "ceiling", "large_city_only", "residential_use_only", "kinds", "unless", "effective"}
    out = []
    for n, item in enumerate(raw):
        here = f"{where}.parity[{n}]"
        if not isinstance(item, dict) or set(item) - keys - set(_PROV_KEYS) - set(_REVIEW_KEYS):
            problems.append(f"{here}: expected field, ceiling, scope flags and provenance")
            continue
        try:
            a, b = field(str(item.get("field"))), field(str(item.get("ceiling")))
        except KeyError as exc:
            problems.append(f"{here}: {exc.args[0]}")
            continue
        if a.kind != b.kind or a.is_maximum is not False or b.is_maximum is not False:
            problems.append(
                f"{here}: {a.name} and {b.name} must be minimums of one kind -- "
                f"clipping a floor to a floor is the only shape this states"
            )
            continue
        prov_src: dict[str, Any] = dict(layer_cite or {})
        prov_src.update({k: item[k] for k in _PROV_KEYS if k in item})
        if not prov_src.get("quote"):
            problems.append(f"{here}: a parity rule needs the quote of the sentence that states it")
            continue
        try:
            prov = Provenance(**_prov_args(prov_src))
        except Exception as exc:  # pydantic's message names the missing key
            problems.append(f"{here}: {_terse(exc)}")
            continue
        effective = item.get("effective")
        if effective is not None and (isinstance(effective, datetime) or not isinstance(effective, date)):
            problems.append(f"{here}: effective must be a date, got {effective!r}")
            continue
        out.append(
            Parity(
                field=a.name,
                ceiling=b.name,
                large_city_only=bool(item.get("large_city_only", False)),
                residential_use_only=bool(item.get("residential_use_only", False)),
                kinds=tuple(str(k) for k in item.get("kinds") or ()),
                unless=tuple(str(k) for k in item.get("unless") or ()),
                effective=effective,
                prov=prov,
            )
        )
    return tuple(out)


def _parse_zone(
    zname: str,
    zraw: Mapping[str, Any],
    layer_cite: Mapping[str, Any] | None,
    where: str,
    problems: list[str],
    wanted: list[Wanted],
) -> Zone:
    """One zone block: its values, its notes, and what it borrows."""
    zone_cite = {**(layer_cite or {}), **(zraw.get("cite_default") or {})}
    value_keys = {k: v for k, v in zraw.items() if k not in ZONE_META}
    values = _parse_values(value_keys, zone_cite, where, problems, wanted, zname)
    return Zone(
        zone=zname,
        values=values,
        notes=zraw.get("notes"),
        clauses=tuple(zraw.get("clauses") or ()),
        section=_parse_sections(zraw.get("section")),
        like=_parse_like(zraw.get("like"), zone_cite, where, problems),
        residential_use=_parse_residential_use(zraw.get("residential_use"), where, problems),
    )


def _parse_residential_use(raw: Any, where: str, problems: list[str]) -> bool | None:
    """A zone's ``residential_use:`` -- True, False, or absent (unclassified)."""
    if raw is None or isinstance(raw, bool):
        return raw
    problems.append(f"{where}.residential_use: expected true or false, got {raw!r}")
    return None


#: The keys of one ``amended:`` entry besides its provenance.
_AMENDMENT_KEYS = frozenset({"id", "label", "adopted", "effective", "effect", "zone"})


def _parse_amended(
    raw: Any,
    zname: str,
    layer_cite: Mapping[str, Any] | None,
    where: str,
    problems: list[str],
) -> tuple[Amendment, ...]:
    """A zone's ``amended:`` list: adopted changes that take effect on a date.

    Each entry's ``zone:`` is a whole zone block, parsed now whatever the date,
    so a mistake in a change that takes effect next month is a load problem
    today rather than a surprise on the morning it arrives. The entry's own
    citation -- the adopting exhibit -- is the default for the block it holds.
    """
    if raw is None:
        return ()
    if not isinstance(raw, list):
        problems.append(f"{where}.amended: expected a list")
        return ()
    out: list[Amendment] = []
    for n, item in enumerate(raw):
        here = f"{where}.amended[{n}]"
        if not isinstance(item, dict):
            problems.append(f"{here}: expected a mapping")
            continue
        unknown = set(item) - _AMENDMENT_KEYS - set(_PROV_KEYS)
        if unknown:
            problems.append(f"{here}: unknown key(s) {sorted(unknown)}")
            continue
        body = item.get("zone")
        if not isinstance(body, dict):
            problems.append(f"{here}.zone: expected the zone block as it reads once in force")
            continue
        if "amended" in body:
            problems.append(f"{here}.zone: an amendment's block cannot carry amendments")
            continue
        prov_src = {**(layer_cite or {}), **{k: item[k] for k in _PROV_KEYS if k in item}}
        if not prov_src.get("quote"):
            # The date is the whole of what makes this law, and a date nobody
            # can point at is a guess about when the law changes.
            problems.append(f"{here}: quote the adopting text that states the change")
            continue
        # A queued read inside a block that is not in force yet would sit in
        # the reading queue under the zone's name as though it were today's law.
        queued: list[Wanted] = []
        block_cite = {k: v for k, v in prov_src.items() if k != "quote"}
        try:
            zone = _parse_zone(zname, body, block_cite, f"{here}.zone", problems, queued)
            if queued:
                problems.append(
                    f"{here}.zone: every value in an amendment must be quoted "
                    f"({', '.join(sorted(w.field for w in queued))} are not)"
                )
                continue
            out.append(
                Amendment(
                    id=str(item.get("id") or ""),
                    label=str(item.get("label") or ""),
                    adopted=item.get("adopted"),
                    effective=item.get("effective"),
                    prov=Provenance(**_prov_args(prov_src)),
                    effect=str(item.get("effect") or ""),
                    zone=zone,
                )
            )
        except Exception as exc:
            problems.append(f"{here}: {_terse(exc)}")
    ids = [a.id for a in out]
    if len(set(ids)) != len(ids):
        problems.append(f"{where}.amended: ids must be unique, got {ids}")
    return tuple(sorted(out, key=lambda a: (a.effective, a.id)))


#: Set to an ISO date to load the law in force on that day instead of today.
LAW_ON_ENV = "FLATS_LAW_ON"


def law_on(today: date | None = None) -> date:
    """The date whose law a screen applies: ``FLATS_LAW_ON`` when set, else today.

    Today in Oregon, not on the machine's clock: an ordinance effective on
    November 1 is in force from midnight Pacific, and a container keeping UTC
    would otherwise start applying it at five in the afternoon on October 31.
    """
    pinned = os.environ.get(LAW_ON_ENV, "").strip()
    if pinned:
        return date.fromisoformat(pinned)
    if today is not None:
        return today
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("America/Los_Angeles")).date()
    except Exception:  # noqa: BLE001 -- no tz database: the local clock is the best left
        return date.today()


def law_in_force(layers: Mapping[str, Layer], on: date) -> dict[str, Layer]:
    """``layers`` with every amendment in force on ``on`` put in its zone's place.

    The latest amendment in force wins; the replaced block keeps the whole
    ``amended`` list (so a page can still say what changed and when) and
    names the one it is in ``in_force``. A state parity rule not yet in force
    is dropped (:class:`Parity`). A layer the date changes nothing on is
    returned as it was.
    """
    out: dict[str, Layer] = {}
    for layer_id, layer in layers.items():
        zones = dict(layer.zones)
        changed = False
        for code, zone in layer.zones.items():
            live = [a for a in zone.amended if a.in_force(on)]
            if not live:
                continue
            latest = live[-1]
            zones[code] = latest.zone.model_copy(
                update={"amended": zone.amended, "in_force": latest.id}
            )
            changed = True
        update: dict[str, Any] = {"zones": zones} if changed else {}
        parity = tuple(p for p in layer.parity if p.in_force(on))
        if parity != layer.parity:
            update["parity"] = parity
        out[layer_id] = layer.model_copy(update=update) if update else layer
    return out


def amendments_in_force(layers: Mapping[str, Layer]) -> list[str]:
    """``layer:zone:id`` for every amendment the loaded corpus applies, and
    ``layer:parity:field:date`` for every dated state parity rule.

    What a run key needs: two runs on different dates screen the same lots
    differently exactly when this list differs, and not otherwise.
    """
    return sorted(
        [
            f"{layer_id}:{code}:{zone.in_force}"
            for layer_id, layer in layers.items()
            for code, zone in layer.zones.items()
            if zone.in_force
        ]
        + [
            f"{layer_id}:parity:{rule.field}:{rule.effective.isoformat()}"
            for layer_id, layer in layers.items()
            for rule in layer.parity
            if rule.effective
        ]
    )


def load_layer(path: Path, root: Path, problems: list[str]) -> Layer | None:
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_LOADER) or {}
    except yaml.YAMLError as exc:
        problems.append(f"{path}: unparseable YAML — {_terse(exc)}")
        return None
    if not isinstance(raw, dict):
        problems.append(f"{path}: expected a mapping at the top level")
        return None

    layer_id = _layer_id(path, root)
    where = layer_id or str(path)
    unknown = set(raw) - LAYER_META
    if unknown:
        problems.append(f"{where}: unknown top-level key(s) {sorted(unknown)}")

    layer_cite = raw.get("cite_default")
    wanted: list[Wanted] = []
    defaults = _parse_values(
        raw.get("defaults") or {},
        layer_cite,
        f"{where}.defaults",
        problems,
        wanted,
        # The same word every review command uses for a layer-wide standard, so
        # a queued default is addressable exactly like a read one.
        "defaults",
    )

    zones: dict[str, Zone] = {}
    for zname, zraw in (raw.get("zones") or {}).items():
        zraw = zraw or {}
        if not isinstance(zraw, dict):
            problems.append(f"{where}.zones.{zname}: expected a mapping")
            continue
        here = f"{where}.zones.{zname}"
        zone = _parse_zone(str(zname), zraw, layer_cite, here, problems, wanted)
        amended = _parse_amended(zraw.get("amended"), str(zname), layer_cite, here, problems)
        zones[str(zname)] = zone.model_copy(update={"amended": amended}) if amended else zone

    try:
        return Layer(
            layer=layer_id,
            kind=raw.get("kind") or _kind_for(layer_id, path.stem),
            label=raw.get("label") or layer_id,
            eligible=bool(raw.get("eligible", True)),
            large_city=raw.get("large_city"),
            defaults=defaults,
            zones=zones,
            notes=raw.get("notes"),
            wanted=tuple(wanted),
            ingest=raw.get("ingest") or {},
            code=_parse_code(raw.get("code"), where, problems),
            crossrefs=_parse_crossrefs(raw.get("crossrefs"), where=where, problems=problems),
            readings=_parse_readings(raw.get("readings"), where=where, problems=problems),
            words=_parse_words(raw.get("words"), where=where, problems=problems),
            definitions=parse_definitions(raw.get("definitions"), where=where, problems=problems),
            definitions_from=_adoptions(raw.get("definitions_from"), where=where, problems=problems),
            zone_rulings=_parse_zone_rulings(raw.get("zone_rulings"), zones, where=where, problems=problems),
            neighbours=_parse_neighbours(raw.get("neighbours"), where=where, problems=problems),
            parks=_parse_parks(raw.get("parks"), where=where, problems=problems),
            private_drives=_parse_private_drives(
                raw.get("private_drives"), where=where, problems=problems
            ),
            freeways=_parse_freeways(raw.get("freeways"), where=where, problems=problems),
            clear_vision=_parse_clear_vision(
                raw.get("clear_vision"), where=where, problems=problems
            ),
            drawn_areas=_parse_drawn_areas(
                raw.get("drawn_areas"), zones, where=where, problems=problems
            ),
            lot_zones=_parse_lot_zones(raw.get("lot_zones"), zones, where=where, problems=problems),
            set_aside=_parse_set_aside(raw.get("set_aside"), zones, where=where, problems=problems),
            parity=_parse_parity(raw.get("parity"), layer_cite, where=where, problems=problems),
        )
    except Exception as exc:
        problems.append(f"{where}: {_terse(exc)}")
        return None


def load_rules(
    root: Path | None = None, strict: bool = True, *, on: date | None = None
) -> dict[str, Layer]:
    """Load every jurisdiction file under ``root`` keyed by layer id.

    ``strict`` raises :class:`RuleLoadError` on any problem. Pass ``False`` only
    from tooling that means to report problems rather than act on the rules —
    the pipeline itself must never run on a partially-valid rule set.

    ``on`` loads the law in force on that date (:func:`law_in_force`): every
    zone with an adopted change effective by then reads as changed. Omitted,
    the corpus is the codified text as written, which is what every encoding
    tool, ledger and digest works on -- they describe what was read, and it
    must not move under them with the calendar. The screens pass
    :func:`law_on`.
    """
    root = root or CONFIG_ROOT
    layers, problems = kept.keep(
        "rules",
        lambda: _read_rules(root),
        module=__name__,
        # The layers' own files, and the traced areas they are checked against.
        files={
            **{p.relative_to(root).as_posix(): p for p in root.rglob("*.yaml")},
            **{f"areas/{p.relative_to(AREAS_ROOT).as_posix()}": p for p in AREAS_ROOT.rglob("*") if p.is_file()},
        },
        # A problem names the file it is in, by where this checkout stands.
        sound=lambda got: not got[1],
    )
    if problems and strict:
        raise RuleLoadError(problems)
    # Always reassigned, including to empty — a stale list from an earlier
    # non-strict call would report problems the current rule set does not have.
    load_rules.last_problems = problems  # type: ignore[attr-defined]
    return law_in_force(layers, on) if on is not None else layers


def _read_rules(root: Path) -> tuple[dict[str, Layer], list[str]]:
    """Every layer under ``root``, and what is wrong with the files."""
    problems: list[str] = []
    layers: dict[str, Layer] = {}
    for path in sorted(root.rglob("*.yaml")):
        layer = load_layer(path, root, problems)
        if layer is None:
            continue
        if layer.layer in layers:
            problems.append(f"{layer.layer}: defined twice (second file {path})")
            continue
        layers[layer.layer] = layer
    return layers, problems
