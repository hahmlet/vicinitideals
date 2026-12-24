"""The text reader the stored corpus was read with, kept as our own copy.

This is the text-extraction layer of pypdf 6.21.4 (BSD-3-Clause, see
``LICENSE``), with the seven lines ``flats.provenance.pdf_hold`` used to patch
into it written in directly; each is marked ``HELD``. It runs on whatever
pypdf is installed: opening the file, decompressing its streams, splitting
them into operators and parsing the fonts are all still pypdf's, which is
where its security fixes land. Only "where does a space or a line break go"
is ours.

Do not tidy this code or take upstream's improvements one by one. A changed
space moves stored text, and the line numbers citations point at move with it.
``scripts/flats_pdf_corpus.py`` is the check that nothing moved.
"""

from __future__ import annotations

from typing import Any

from ._page import layout_text, plain_text

__all__ = ["layout_text", "page_text", "plain_text"]


def page_text(page: Any, *, extraction: str = "layout") -> str:
    """One pypdf page's text; ``extraction`` is ``layout`` or ``plain``."""
    return plain_text(page) if extraction == "plain" else layout_text(page)
