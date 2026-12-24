"""The fonts the frozen reader measures and decodes text with.

pypdf's own ``Font`` still parses the font, so its limits on a hostile font
program (the security fixes) stay live. Two of its answers changed between
6.21.4 and 7.4.2, both measured in the stored corpus, and :func:`font_of`
gives them back as 6.21.4 did:

- **The width of a space the font does not list.** 6.21.4 takes half of the
  default width the font declares (/DW, /MissingWidth); 7 takes half of an
  average of the listed widths, and only then reads the declared default.
  Tualatin's Development Code indents by it on 269 pages.
- **A Type3 font's widths.** 6.21.4 reads /Widths as they stand, cut to whole
  numbers; 7 scales them by /FontMatrix.
"""

from __future__ import annotations

import dataclasses

from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject
from pypdf.generic._font import Font
from pypdf.constants import FontFlags

__all__ = ["Font", "font_of"]


def _unscaled(resource: DictionaryObject) -> DictionaryObject:
    """A Type3 font without its /FontMatrix, its widths cut to whole numbers."""
    plain = DictionaryObject(resource)
    plain.pop("/FontMatrix", None)
    widths = plain["/Widths"].get_object() if "/Widths" in plain else None
    if isinstance(widths, ArrayObject):
        plain[NameObject("/Widths")] = ArrayObject(
            NumberObject(int(width)) if isinstance(width := entry.get_object(), (int, float)) else width
            for entry in widths
        )
    return plain


def _space_width(font: Font) -> float:
    """6.21.4's ``Font._add_space_width``, asked after the default is known."""
    listed = font.character_widths.get(font.space_char, 0)
    if listed != 0:
        return listed
    default = font.character_widths["default"]
    if (font.font_descriptor.flags & FontFlags.FIXED_PITCH) == FontFlags.FIXED_PITCH:
        return default
    return default // 2


def font_of(resource: DictionaryObject) -> Font:
    """``Font.from_font_resource``, measured as pypdf 6.21.4 measured it."""
    if resource.get("/Subtype") == "/Type3":
        resource = _unscaled(resource)
    font = Font.from_font_resource(resource)
    space_width = _space_width(font)
    if space_width == font.space_width:
        return font
    return dataclasses.replace(font, space_width=space_width)
