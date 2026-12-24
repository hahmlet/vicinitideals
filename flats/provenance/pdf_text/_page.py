"""One page's text, plain or layout: pypdf 6.21.4's ``_page.py``, frozen.

From ``PageObject._extract_text``, ``_extract_text__xform``, ``_layout_mode_fonts``
and ``_layout_mode_text``, written as functions of a page. The visitor callbacks
and the debug files are left out: nothing here uses them, and no text depends
on them. The rest is upstream's, line for line.
"""

from typing import Any, Optional, cast

from pypdf._configuration import get_configuration
from pypdf._utils import _TraversalState, logger_warning
from pypdf.generic import (
    ArrayObject,
    ContentStream,
    DictionaryObject,
    EncodedStreamObject,
    FloatObject,
    NameObject,
    NullObject,
    NumberObject,
    StreamObject,
    is_null_or_none,
)

from . import _layout_mode
from ._fonts import Font, font_of
from ._text_extractor import TextExtraction

_ORIENTATIONS = (0, 90, 180, 270)
#: pypdf's default for a font that gives its space no width.
_SPACE_WIDTH = 200.0


def _get_page_resources(obj: Any) -> DictionaryObject:
    """Return the inherited /Resources, or an empty dictionary if malformed."""
    resources = obj.get_inherited(key="/Resources", default=DictionaryObject())
    if is_null_or_none(resources):
        return DictionaryObject()
    if not isinstance(resources, DictionaryObject):
        logger_warning(
            "Page resources are not a dictionary: %(resources)s",
            source=__name__,
            resources=resources,
        )
        return DictionaryObject()
    return resources


def _get_font_resources(resources: Any) -> DictionaryObject:
    """Return the /Font resources, or an empty dictionary if missing or malformed."""
    fonts = resources.get("/Font")
    if is_null_or_none(fonts):
        return DictionaryObject()
    fonts = fonts.get_object()
    if not isinstance(fonts, DictionaryObject):
        logger_warning(
            "Font resources are not a dictionary: %(fonts)s", source=__name__, fonts=fonts
        )
        return DictionaryObject()
    return fonts


def plain_text(page: Any) -> str:
    """``page.extract_text()`` as the corpus was read."""
    return _extract_text(page, page.pdf, "/Contents", set(), _TraversalState())


def _extract_text(
    obj: DictionaryObject,
    pdf: Any,
    content_key: Optional[str],
    known_ids: set[int],
    traversal_state: _TraversalState,
) -> str:
    extractor = TextExtraction()
    font_resources: dict[str, DictionaryObject] = {}
    fonts: dict[str, Font] = {}

    resources_dict = _get_page_resources(obj)
    if not resources_dict:
        # No resources means no text is possible (no font); we consider the
        # file as not damaged, no need to check for TJ or Tj
        return ""

    if font_resources_dict := _get_font_resources(resources_dict):
        for font_resource in font_resources_dict:
            try:
                font_resource_object = cast(
                    DictionaryObject, font_resources_dict[font_resource].get_object()
                )
                font_resources[font_resource] = font_resource_object
                font = fonts[font_resource] = font_of(font_resource_object)
                # Override space width, if applicable
                if font.character_widths.get(font.space_char, 0) == 0:
                    font.space_width = _SPACE_WIDTH
            except (AttributeError, TypeError):
                pass

    try:
        content = obj[content_key].get_object() if isinstance(content_key, str) else obj
        if not isinstance(content, ContentStream):
            content = ContentStream(content, pdf, "bytes")
    except (AttributeError, KeyError):  # no content can be extracted (certainly empty page)
        return ""

    extractor.initialize_extraction(_ORIENTATIONS, None, font_resources, fonts)

    for operands, operator in content.operations:
        # Multiple operators are handled here
        if operator == b"'":
            extractor.process_operation(b"T*", [])
            extractor.process_operation(b"Tj", operands)
        elif operator == b'"' and len(operands) >= 3:
            extractor.process_operation(b"Tw", [operands[0]])
            extractor.process_operation(b"Tc", [operands[1]])
            extractor.process_operation(b"T*", [])
            extractor.process_operation(b"Tj", operands[2:])
        elif operator == b"TJ":
            # The space width may be smaller than the font width, so the width should be 95%.
            _confirm_space_width = extractor._space_width * 0.95
            if operands and isinstance(operands[0], ArrayObject):
                for op in operands[0]:
                    # A name is a str too, but not text to show
                    if isinstance(op, (str, bytes)) and not isinstance(op, NameObject):
                        extractor.process_operation(b"Tj", [op])
                    if isinstance(op, (int, float, NumberObject, FloatObject)) and (
                        abs(float(op)) >= _confirm_space_width
                        and extractor.text
                        and extractor.text[-1] != " "
                    ):
                        extractor.process_operation(b"Tj", [" "])
        elif operator == b"TD" and len(operands) >= 2:
            # a non-numeric ty leaves the leading unchanged, like a non-numeric TL
            if isinstance(operands[1], (int, float)):
                extractor.process_operation(b"TL", [-operands[1]])
            extractor.process_operation(b"Td", operands)
        elif operator == b"Do" and operands:
            extractor.output += extractor.text
            if extractor.output and extractor.output[-1] != "\n":
                extractor.output += "\n"
            try:
                text = _extract_xform_text(pdf, resources_dict, operands, known_ids, traversal_state)
                if text is not None:
                    extractor.output += text
            except MemoryError:  # pragma: no cover
                raise
            except Exception as exception:  # noqa: BLE001 -- upstream's own
                logger_warning(
                    "Impossible to decode XFormObject %(operand)s: %(exception)s",
                    source=__name__,
                    operand=operands[0],
                    exception=exception,
                )
            finally:
                extractor.text = ""
                extractor.memo_cm = extractor.cm_matrix.copy()
                extractor.memo_tm = extractor.tm_matrix.copy()
        else:
            extractor.process_operation(operator, operands)
    extractor.output += extractor.text  # just in case
    return extractor.output


def _extract_xform_text(
    pdf: Any,
    resources_dict: DictionaryObject,
    operands: Any,
    known_ids: set[int],
    traversal_state: _TraversalState,
) -> Optional[str]:
    xobj = cast(DictionaryObject, resources_dict["/XObject"])
    xform = cast(EncodedStreamObject, xobj[operands[0]])
    if xform["/Subtype"] == NameObject("/Image"):
        return None

    xform_id = id(xform)
    if xform_id in known_ids:
        logger_warning(
            "Detected cyclic form XObject reference, skipping %(operand)s.",
            source=__name__,
            operand=operands[0],
        )
        return ""

    limit = get_configuration().xform_maximum_invocations_per_extraction
    if traversal_state.entry_count >= limit:
        if not traversal_state.has_logged:
            traversal_state.has_logged = True
            logger_warning(
                "Exceeded %(limit)d form XObject invocations while extracting text; "
                "further form content is skipped.",
                source=__name__,
                limit=limit,
            )
        return ""

    traversal_state.entry_count += 1
    known_ids.add(xform_id)
    try:
        return _extract_text(xform, pdf, None, known_ids, traversal_state)
    finally:
        known_ids.discard(xform_id)


def _layout_mode_fonts(page: Any) -> dict[str, Font]:
    """The page's fonts by name, its parents' included."""
    obj: Any = page
    fonts: dict[str, Font] = {}
    visited: set[int] = set()
    while True:
        obj_id = id(obj)
        if obj_id in visited:
            logger_warning(
                "Detected cycle in /Parent hierarchy when retrieving fonts.", source=__name__
            )
            break
        visited.add(obj_id)

        resources_dict: Any = obj.get("/Resources", DictionaryObject()).get_object()
        if not isinstance(resources_dict, DictionaryObject):
            logger_warning(
                "Page resources are not a dictionary: %(resources)s",
                source=__name__,
                resources=resources_dict,
            )
            resources_dict = DictionaryObject()
        if page.pdf is not None and (font_resources := _get_font_resources(resources_dict)):
            for font_name in font_resources:
                font_object = font_resources[font_name].get_object()
                if isinstance(font_object, DictionaryObject):
                    fonts[font_name] = font_of(font_object)

        parent = obj.get("/Parent", NullObject()).get_object()
        if not isinstance(parent, DictionaryObject):
            break
        obj = parent

    return fonts


def layout_text(page: Any) -> str:
    """``page.extract_text(extraction_mode="layout")`` as the corpus was read."""
    fonts = _layout_mode_fonts(page)

    contents = page.get("/Contents")
    if contents is not None:
        contents = contents.get_object()
    if not isinstance(contents, (ArrayObject, StreamObject)):
        # No content can be extracted (certainly an empty page).
        return ""

    ops = iter(ContentStream(contents, page.pdf, "bytes").operations)
    bt_groups = _layout_mode.text_show_operations(ops, fonts)
    if not bt_groups:
        return ""
    ty_groups = _layout_mode.y_coordinate_groups(bt_groups)
    char_width = _layout_mode.fixed_char_width(bt_groups)
    return _layout_mode.fixed_width_page(ty_groups, char_width, True, 1)
