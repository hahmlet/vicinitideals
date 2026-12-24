"""Hold the PDF text extraction at the rules the corpus was read under.

Nearly every PDF in the provenance store was extracted by pypdf 6.15.0, and
every pypdf since has moved spaces and line breaks: "9.0801" came back
"9 .0 801", "regulations" came back "regulatio ns", and "L/SUR" with footnote
"14" fused into "L/SUR14". A drift check then reports each such document as
amended by the city when only the library changed, and a refresh would store
the damaged text and strand the citations that point into it.

Until pypdf 7 this module patched seven lines of pypdf in memory. pypdf 7
rewrote its text extraction (gaps measured another way, spaces invented from
glyph positions, more again in each 7.x release), so there is no line left to
patch. The reader itself is now ours: ``flats.provenance.pdf_text`` is pypdf
6.21.4's extraction layer with those seven lines written in, running on the
installed pypdf's parser, stream filters and font reader. So:

- the stored text stays as it is, and so does every line a citation names;
- the security fixes, which are in the parser, filters and CMap code, are the
  installed pypdf's and are never held back;
- a new pypdf can change the text only through how it parses a font or a
  content stream. ``scripts/flats_pdf_corpus.py check`` re-extracts every
  stored PDF and compares it; run it before moving the pypdf pin.

The seven held rules, each marked ``HELD`` where it stands:

- layout, spaces between two runs are ``floor(gap / space width)``; 6.16.2
  rounds (py-pdf/pypdf#3992), so half a space of kerning became a space;
- layout, the character spacing ``Tc`` counts once per run; 6.16.1 counts it
  once per character, which moves every run's end;
- layout and plain, a run is measured on its decoded characters; 6.20 measures
  the raw byte codes, which gives a bullet or an em dash another width;
- layout, each Td/Tm stacks a new text matrix; 6.20 folds it into the last;
- plain, the text leading is scaled by the font size and text matrix; 6.16.2
  stops scaling it (py-pdf/pypdf#3987), and a superscript joins its line;
- plain, a fragment breaks the line when it drops more than 0.8 of a line from
  the fragment before it; 6.20 measures from the line's range of baselines
  (py-pdf/pypdf#4130), and a map label joins its neighbour.
"""

from __future__ import annotations

from flats.provenance.pdf_text import page_text

__all__ = ["READER_LOGGER", "page_text"]

#: Where the reader says it could not read something (rotated text, above all).
READER_LOGGER = "flats.provenance.pdf_text"
