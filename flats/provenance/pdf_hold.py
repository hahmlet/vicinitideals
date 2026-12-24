"""Hold pypdf's text extraction at the rules the corpus was read under.

Nearly every PDF in the provenance store was extracted by pypdf 6.15.0.
pypdf 6.16.1 and 6.16.2 changed three lines of extraction, and none of the
changes is neutral for the codifiers' PDFs we read. On Portland's Title 33 and
Gresham's Development Code, layout mode now splits numbers and words that
6.15 kept whole ("9.0801" -> "9 .0 801", "regulations" -> "regulatio ns"),
and plain mode joins a footnote marker onto the line above it ("L/SUR" and
"14" became "L/SUR14"). A drift check then reports each such document as
amended by the city when only the library changed, and a refresh would store
the damaged text and strand the citations that point into it.

So the three lines are held at their 6.15 form here, and nowhere else:

- layout, ``recurse_to_target_op``: the spaces between two text runs are
  counted as ``floor(gap / space width)``. 6.16.2 rounds (py-pdf/pypdf#3992),
  so a gap of half a space, the normal kerning slack inside a word set by
  these publishers, became a space.
- layout, ``TextStateParams.word_tx``: the character spacing ``Tc`` is added
  once per run. 6.16.1 adds it once per character. That is what the PDF spec
  says, but it moves the end of every run and so every gap measured from it.
- plain, ``TextExtraction._handle_tl``: the text leading is scaled by the font
  size and the text matrix. 6.16.2 stops scaling it (py-pdf/pypdf#3987), so
  a line break from T* no longer registers where a superscript sits.

pypdf 6.20 changed extraction again, and four more lines are held so pypdf
6.21.4 (the release that clears the security alerts against 6.19) stores the
same text 6.19 did. Checked 2026-11-28: every cached book under
``data/flats/books``, each in the mode its documents declare, came out
byte-identical under 6.19 and under 6.21.4 with this hold (FOLLOWUPS 224).

- plain, ``crlf_space_check``: a fragment breaks the line when it moves more
  than 0.8 of a line height from the fragment before it. 6.20 measures from
  the range of baselines the line has collected (py-pdf/pypdf#4130), so a map
  label set between two baselines joins the line ("AVE" then "SW 67TH AVE"
  became "AVE SW 67TH AVE").
- plain, ``get_text_operands``, and layout, ``TextStateParams.word_tx``: a
  run's width is measured on its decoded characters. 6.20 measures a simple
  font on the raw byte codes, which gives a remapped glyph (a bullet, an em
  dash, a curly quote) another width and so adds or drops the space after it.
- layout, ``TextStateManager.add_tm``: each Td/Tm stacks a new text matrix.
  6.20 folds it into the one below; on Washington County's CDC chapter 106
  that alone added one blank line (inside the notification-list fee text).

Each held line is pypdf's own 6.19 rule written into the 6.21.4 function
(origins cited at each entry of ``_HELD``); the rest of pypdf, the parser the
security fixes touch included, runs unpatched.

Each patch rewrites one line by exact text. If a later pypdf changes the
line, the rewrite finds nothing and ``held_extraction`` raises rather than
extract under a rule nobody chose. Re-verify the corpus against the new
pypdf (every stored PDF re-extracted and compared) before changing the hold.
"""

from __future__ import annotations

import importlib
import inspect
import textwrap
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from types import FunctionType

_EXTRACTION = "pypdf._text_extraction"
_EXTRACTOR = "pypdf._text_extraction._text_extractor"

#: (module the function is defined in, qualified name, the line pypdf ships,
#: the line the corpus was read under, module globals the held line needs that
#: pypdf no longer imports, the module whose attribute is swapped -- the
#: defining module unless another module imported the function by name).
#: Every shipped line is pypdf 6.21.4's; every held line restores pypdf 6.19.0
#: (the 6.15 rules plus the hold as it stood under 6.19).
_HELD: tuple[tuple[str, str, str, str, tuple[str, ...], str], ...] = (
    (
        # 6.16.2 rounds (py-pdf/pypdf#3992); 6.20.1 also scales the space width
        # by the text matrix (``page_space_tx``). The held line uses neither.
        "pypdf._text_extraction._layout_mode._fixed_width_page",
        "recurse_to_target_op",
        "spaces = round(excess_tx / page_space_tx) if excess_tx > 0 and page_space_tx else 0",
        "spaces = int(excess_tx // _tj.space_tx) if _tj.space_tx else 0",
        (),
        "",
    ),
    (
        "pypdf._text_extraction._layout_mode._text_state_params",
        "TextStateParams.word_tx",
        "+ len(word) * self.Tc",
        "+ self.Tc",
        (),
        "",
    ),
    (
        # Layout-mode run width. 6.20 measures a simple font's run on the raw
        # byte codes (``_raw_chars``); pypdf 6.19.0
        # _text_extraction/_layout_mode/_text_state_params.py
        # TextStateParams.word_tx measured the decoded characters
        # (``_decoded_value``), so an em dash or curly quote read as the
        # default width and the gap after it as a space ("Note— See"). The
        # held line decodes as 6.21.4 decodes the run's text; 6.19's
        # utf-8 fallback for a byte the encoding lacks is not carried (no
        # cached book has one: the texts agree character for character).
        "pypdf._text_extraction._layout_mode._text_state_params",
        "TextStateParams.word_tx",
        "word = self._raw_chars",
        "word = (\n"
        "                \"\".join(self.font.encoding.get(x, chr(x)) for x in self.value)\n"
        "                if isinstance(self.font.encoding, dict)\n"
        "                else self._raw_chars\n"
        "            )",
        (),
        "",
    ),
    (
        # Layout-mode text matrices. 6.20 folds a Td/Tm into the text matrix
        # below it instead of stacking it; pypdf 6.19.0
        # _text_extraction/_layout_mode/_text_state_manager.py
        # TextStateManager.add_tm always stacked it (the else branch).
        "pypdf._text_extraction._layout_mode._text_state_manager",
        "TextStateManager.add_tm",
        'if top.get("is_text") and not top.get("is_render"):',
        "if False:",
        (),
        "",
    ),
    (
        _EXTRACTOR,
        "TextExtraction._handle_tl",
        "self.TL = _get_number_operand(operands, 0, 0.0)\n",
        "scale_x = math.sqrt(self.tm_matrix[0] ** 2 + self.tm_matrix[2] ** 2)\n"
        "    self.TL = _get_number_operand(operands, 0, 0.0) * self.font_size * scale_x\n",
        ("math",),
        "",
    ),
    (
        # Plain-mode line breaks. 6.20 (py-pdf/pypdf#4130) measures a fragment's
        # vertical move against the baseline range of the line so far, so a
        # label set between two baselines ("AVE" / "SW 67TH AVE") joins the
        # line. pypdf 6.19.0 _text_extraction/__init__.py crlf_space_check
        # measured it against the previous fragment only:
        # ``if abs(moved_height) > 0.8 * min(...)``. The rest of the 6.21.4
        # function then does what 6.19's did; the range it still tracks is
        # never read.
        _EXTRACTION,
        "crlf_space_check",
        "distance = 0.0 if lower <= axis <= upper else min(abs(axis - lower), abs(axis - upper))",
        "distance = abs(moved_height)",
        (),
        _EXTRACTOR,
    ),
    (
        # Plain-mode run width, which decides whether a gap is a space. 6.20
        # measures a simple font's run on the raw byte codes; pypdf 6.19.0
        # (_text_extraction/__init__.py get_display_str, and the str branch of
        # _text_extractor.py TextExtraction._handle_tj) measured it on the
        # decoded characters, so a glyph the encoding remaps (a bullet) read
        # as another width: "•Concentrated" rather than "• Concentrated".
        _EXTRACTION,
        "get_text_operands",
        "for char in (raw_characters or text):",
        "for char in text:",
        (),
        _EXTRACTOR,
    ),
)

_FIXED = "pypdf._text_extraction._layout_mode._fixed_width_page"
_STATE = "pypdf._text_extraction._layout_mode._text_state_params"

#: What a document declared ``extraction: layout-scaled`` is read under instead
#: (shipped line -> line). Pages edited in Acrobat set the font at size 1, put
#: the real size in the text matrix, and leave the last string of a text array
#: with no number after it. The hold's rules then count every gap about eleven
#: times over, and pypdf starts the next run where that last string began:
#: Portland's 12/11/26 chapters came out 1,400 characters wide with
#: "33.110.29 6" and "street- facing". So text set at size 1 is read as the PDF
#: specification has it: the space width scaled by the matrix (floored, as the
#: hold floors), the character spacing once per character, and every shown
#: string moving the position on by its own width. Text at any other size, the
#: pages the city did not edit, keeps the hold's rules.
_SCALED: dict[tuple[str, str], dict[str, str]] = {
    (_FIXED, "recurse_to_target_op"): {
        "spaces = round(excess_tx / page_space_tx) if excess_tx > 0 and page_space_tx else 0": (
            "_space = page_space_tx if _tj.font_size == 1 else _tj.space_tx\n"
            "                    spaces = int(excess_tx // _space) if _space else 0"
        ),
        "tj_ops.append(text_state_mgr.text_state_params(operands[0]))": (
            "tj_ops.append(text_state_mgr.text_state_params(operands[0]))\n"
            "            if tj_ops[-1].font_size == 1:\n"
            "                text_state_mgr.add_trm(tj_ops[-1].displacement_matrix())"
        ),
        "                    tj_ops.append(_tj)\n": (
            "                    tj_ops.append(_tj)\n"
            "                    if _tj.font_size == 1:\n"
            "                        text_state_mgr.add_trm(_tj.displacement_matrix())\n"
        ),
        "_tj.displacement_matrix(td_offset=tj_op)": (
            '_tj.displacement_matrix("" if _tj.font_size == 1 else None, td_offset=tj_op)'
        ),
    },
    (_STATE, "TextStateParams.word_tx"): {
        "+ len(word) * self.Tc": "+ (len(word) if self.font_size == 1 else 1) * self.Tc",
    },
}

_lock = threading.Lock()
_compiled: dict[bool, list[tuple[object, str, object, object]]] = {}


def _rewrite(
    module_name: str,
    qualname: str,
    lines: list[tuple[str, str]],
    needs: tuple[str, ...],
    bound_in: str,
) -> tuple[object, str, object, object]:
    module = importlib.import_module(module_name)
    owner: object = importlib.import_module(bound_in) if bound_in else module
    *path, name = qualname.split(".")
    for part in path:
        owner = getattr(owner, part)
    original = getattr(owner, name)
    if bound_in and original is not getattr(module, name):
        raise RuntimeError(
            f"pypdf {bound_in}.{name} is no longer {module_name}.{name}; "
            "re-verify the stored corpus against this pypdf before changing the hold"
        )
    source = textwrap.dedent(inspect.getsource(original))
    for shipped, held in lines:
        if source.count(shipped) != 1:
            raise RuntimeError(
                f"pypdf {qualname} no longer carries the line held by "
                f"flats.provenance.pdf_hold ({shipped.strip()!r}); re-verify the "
                "stored corpus against this pypdf before changing the hold"
            )
        source = source.replace(shipped, held)
    for needed in needs:
        module.__dict__.setdefault(needed, importlib.import_module(needed))
    namespace: dict[str, object] = {}
    code = compile(source, inspect.getsourcefile(original) or "", "exec")
    # pypdf's own source with the held lines changed, run in pypdf's own module
    # namespace so every other name resolves exactly as it would unpatched.
    exec(code, module.__dict__, namespace)  # noqa: S102
    replacement = namespace[name]
    if isinstance(replacement, FunctionType) and isinstance(original, FunctionType):
        replacement.__qualname__ = original.__qualname__
    return owner, name, original, replacement


def _patches(scaled: bool = False) -> list[tuple[object, str, object, object]]:
    if scaled not in _compiled:
        # One rewrite per function: two held lines in the same function (word_tx
        # holds two) must land in one copy of its source, not two copies that
        # each undo the other.
        grouped: dict[tuple[str, str, str], tuple[list[tuple[str, str]], set[str]]] = {}
        rules = _HELD
        if scaled:
            changed = {(*where, line) for where, lines in _SCALED.items() for line in lines}
            rules = tuple(rule for rule in _HELD if rule[:3] not in changed) + tuple(
                (*where, line, read, (), "")
                for where, lines in _SCALED.items()
                for line, read in lines.items()
            )
        for module_name, qualname, shipped, held, needs, bound_in in rules:
            lines, wanted = grouped.setdefault((module_name, qualname, bound_in), ([], set()))
            lines.append((shipped, held))
            wanted.update(needs)
        _compiled[scaled] = [
            _rewrite(module_name, qualname, lines, tuple(sorted(wanted)), bound_in)
            for (module_name, qualname, bound_in), (lines, wanted) in grouped.items()
        ]
    return _compiled[scaled]


@contextmanager
def held_extraction(*, scaled: bool = False) -> Iterator[None]:
    """Extract inside this block and pypdf reads text as 6.15 did.

    ``scaled`` is the one declared exception (see ``_SCALED``).

    Held for the length of the block only, under a lock: the patches are
    module attributes, so two extractions must not interleave with a third
    caller that expects pypdf's own behaviour.
    """
    with _lock:
        patches = _patches(scaled)
        for owner, name, _, replacement in patches:
            setattr(owner, name, replacement)
        try:
            yield
        finally:
            for owner, name, original, _ in patches:
                setattr(owner, name, original)
