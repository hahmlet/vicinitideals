"""Which encoded values sit under a footnote, and whether anybody ruled on it.

The census finds footnotes. The disposition register records what was decided
about each. This is the join that makes either of them bite: for every value
in the corpus, the footnotes that govern the lines it was read from, and their
states.

Scope is the block's *region* -- the run of lines between the previous notes
block and this one's heading. That is deliberately wider than the cell the
marker sits on. A marker binds one cell, a marker on a row binds a zone, one
on a column head binds every zone in the column, and telling those apart from
extracted text is exactly the judgement that gets made wrong silently. An
over-scoped footnote costs a review. An under-scoped one costs a false GREEN,
which is the failure the whole subsystem exists to prevent, so the wider
reading is the one taken and the narrowing is a decision somebody records.

``zones:`` on a disposition is where they record it. Until one is written the
region governs, which is the conservative answer; once one is written it is
checked against the layer, because a narrowing naming a zone nobody has would
be a cap cancelled by a typo.

What this produces is a queue: values whose evidence is qualified by text
nobody has read yet. It is not a claim that the value is wrong. It is a claim
that we do not yet know, which is a different thing and the only honest one
available until the footnote is ruled on.

Run it::

    uv run python -m flats.encode.qualified
    uv run python -m flats.encode.qualified --layer or/multnomah/gresham
    uv run python -m flats.encode.qualified --blocking
    uv run python -m flats.encode.qualified --write-caps
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from flats.encode.dispositions import DispositionError, Note, notes
from flats.encode.footnotes import Census, census, survey
from flats.provenance import sections
from flats.provenance.store import ProvenanceError, ProvenanceStore, parse_quote
from flats.rules.caps import LEDGER as CAPS
from flats.rules.loader import load_rules
from flats.rules.model import LIKE, Layer


@dataclass(frozen=True, slots=True)
class Qualified:
    """One encoded value and the footnotes governing the lines it cites."""

    layer: str
    zone: str
    field: str
    quote: str
    governing: tuple[Note, ...]

    @property
    def blocking(self) -> tuple[Note, ...]:
        return tuple(note for note in self.governing if note.blocking)

    @property
    def clear(self) -> bool:
        return not self.blocking

    @property
    def capping(self) -> tuple[Note, ...]:
        """Notes somebody read and could not answer -- see `caps`.

        A note narrowed to other zones is skipped here and nowhere else. It
        still counts as governing, because it is still in the region this
        value was read from and a reviewer should see it; what the narrowing
        says is that it does not reach this column.
        """
        return tuple(
            note
            for note in self.governing
            if note.state == "unmeasured" and note.governs(self.zone)
        )

    @property
    def standard(self) -> str:
        """The field name without the variant's condition key."""
        return self.field.split(" [", 1)[0]


def _quoted(layer: Layer) -> Iterable[tuple[str, str, str]]:
    """Every (zone, field, quote) in a layer that points at a document.

    Variants and incorporation clauses count: both are values somebody has to
    read, and a footnote qualifying one of them qualifies the screen.
    """
    for name, value in layer.defaults.items():
        if value.prov.quote:
            yield "(defaults)", name, value.prov.quote
    for zone_code, zone in sorted(layer.zones.items()):
        for name, value in sorted(zone.values.items()):
            if value.prov.quote:
                yield zone_code, name, value.prov.quote
            for variant in value.variants:
                if variant.prov.quote:
                    key = "+".join(sorted(variant.when))
                    yield zone_code, f"{name} [{key}]", variant.prov.quote
        if zone.like is not None and zone.like.prov.quote:
            yield zone_code, LIKE, zone.like.prov.quote


def _cited_lines(quote: str) -> tuple[str, tuple[int, ...]]:
    """The document a quote points at and every line it names.

    Every line, not the first one. This used to read the first number and give
    up on anything it could not parse with a string split, which meant a quote
    of the form ``doc.txt#L950,L951`` -- a row label on one line and the cell
    under it on another, the ordinary shape of a citation into an extracted
    table -- returned line zero and dropped out of the join entirely. That was
    583 of the corpus's 1,952 quoted values, thirty percent, silently exempt
    from the footnote gate while the report read as though they had passed it.

    A quote may also straddle two regions: a value cited to its table cell and
    to the footnote body under it names lines on both sides of a notes block.
    Both are returned and the caller takes the union, because a footnote over
    any line a value was read from qualifies that value.
    """
    try:
        ref = parse_quote(quote)
    except ProvenanceError:
        # A malformed citation is somebody else's rung: readiness fails it at
        # `misquoted`, well below this one. Skipping it here keeps one broken
        # quote from taking the whole join down with it.
        return quote.partition("#")[0], ()
    return ref.path, ref.numbers


def _governing(
    census: Census, lines: Sequence[int], per_doc: dict[str, list[Note]]
) -> tuple[Note, ...]:
    """The notes of every block whose region contains one of these lines.

    A block's bodies are usually this document's; a declared block borrowed
    from a neighbouring section (:func:`flats.encode.footnotes._borrowed`)
    keeps the document its paragraphs are printed in.
    """
    bodies: set[tuple[str, int]] = set()
    for block in census.blocks:
        low, high = block.region
        if any(low <= line - 1 < high for line in lines):
            bodies |= {(body.doc, body.line) for body in block.bodies}
    if not bodies:
        return ()
    docs = [census.doc] + sorted({doc for doc, _ in bodies} - {census.doc})
    return tuple(
        note for doc in docs for note in per_doc.get(doc, []) if (note.doc, note.line) in bodies
    )


_WHOLE: dict[tuple[Path, str, str], Census] = {}


def _reach(
    doc: str, lines: Sequence[int], per_doc: dict[str, list[Note]], store: ProvenanceStore
) -> list[Note]:
    """The notes a section's lines were under when the chapter was one document.

    Only for a chapter its jurisdiction lists in ``note_reach``
    (:class:`flats.provenance.sections.Rule`). The lines are walked back to the
    proof copy, the proof copy is read as it was before it was cut, and each
    block whose region holds one of them gives its notes, which are then found
    again in whichever section file now holds their words.
    """
    part = store.part_of(doc)
    if part is None:
        return []
    rule = sections.rules().get(part.layer)
    stem = part.proof.rsplit("/", 1)[-1].removesuffix(".txt")
    if rule is None or stem not in rule.note_reach:
        return []
    proof, ranges = sections.in_proof(store, doc, [(n, n) for n in lines])
    wanted = {n for low, high in ranges for n in range(low, high + 1)}
    key = (store.root, proof, store.load(proof).sha256)
    if key not in _WHOLE:
        _WHOLE[key] = census(store.load(proof).text, layer=part.layer, doc=proof)
    taken: set[int] = set()
    for block in _WHOLE[key].blocks:
        low, high = block.region
        if any(low <= n - 1 < high for n in wanted):
            taken |= {body.line for body in block.bodies}
    where = sections.addresses(store, proof)
    out: list[Note] = []
    for line in sorted(taken):
        at = where.get(line)
        if at is None:
            continue
        path, local = at
        out.extend(n for n in per_doc.get(path, []) if n.line in local and n not in out)
    return out


def over(
    doc: str,
    lines: Sequence[int],
    censuses: Mapping[str, Census],
    per_doc: dict[str, list[Note]],
    store: ProvenanceStore | None = None,
) -> tuple[Note, ...]:
    """The notes governing these lines of ``doc``, wherever the words now live.

    A document that was cut into section files is not censused -- its words
    are, once, in its sections (:meth:`ProvenanceStore.owned`) -- but a
    citation that spans two sections or takes in a page footer is left on it
    as the proof copy. Such a citation is followed into the section files its
    lines were cut into and takes the notes over each (FOLLOWUPS 123). Before
    this it took none: ~200 values in the cut cities stood under no footnote
    at all, the under-scoped direction, which is the false-GREEN path.
    """
    census = censuses.get(doc)
    if census is not None:
        found = _governing(census, lines, per_doc)
        store = store or ProvenanceStore()
        more = [n for n in _reach(doc, lines, per_doc, store) if n not in found]
        return (*found, *more)
    store = store or ProvenanceStore()
    out: list[Note] = []
    for path, local in sections.in_sections(store, doc, lines).items():
        found = censuses.get(path)
        if found is None:
            continue
        out.extend(n for n in _governing(found, local, per_doc) if n not in out)
    return tuple(out)


def _check_narrowings(per_doc: dict[str, list[Note]], layers: dict[str, Layer]) -> None:
    """Refuse a narrowing that names a zone its jurisdiction does not have.

    A misspelled zone code would narrow the note to nothing, which reads in
    the ledger exactly like a note that was never over this value -- a cap
    cancelled by a typo, silently, in the loosening direction. Checked against
    the layer whose file carries the ruling rather than the one the note was
    captured in, so a layer that adopts another's rulings is not asked to hold
    the other's zone codes.
    """
    for rows in per_doc.values():
        for note in rows:
            owner = layers.get(note.ruled_in)
            if not note.zones or owner is None:
                continue
            unknown = sorted(set(note.zones) - set(owner.zones))
            if unknown:
                raise DispositionError(
                    f"{note.quote}: narrowed to {', '.join(unknown)}, which "
                    f"{note.ruled_in} does not have"
                )


def qualified(layer_id: str | None = None) -> list[Qualified]:
    """Every quoted value in the corpus, with the footnotes over it."""
    censuses = {c.doc: c for c in survey(layer_id)}
    per_doc: dict[str, list[Note]] = {}
    for note in notes(layer_id):
        per_doc.setdefault(note.doc, []).append(note)

    layers = load_rules()
    _check_narrowings(per_doc, layers)
    store = ProvenanceStore()
    out: list[Qualified] = []
    for identifier, layer in sorted(layers.items()):
        if layer_id and identifier != layer_id:
            continue
        for zone, field, quote in _quoted(layer):
            doc, lines = _cited_lines(quote)
            if not lines:
                continue
            governing = over(doc, lines, censuses, per_doc, store)
            if governing:
                out.append(
                    Qualified(
                        layer=identifier,
                        zone=zone,
                        field=field,
                        quote=quote,
                        governing=governing,
                    )
                )
    return out


def caps(rows: Sequence[Qualified]) -> dict[str, dict[str, dict[str, list[str]]]]:
    """Layer -> zone -> field -> the unmeasured facts its footnotes turn on.

    What :mod:`flats.rules.caps` reads. A value under a footnote nobody could
    answer is not a value the screen may certify, and this is how the rule
    layer finds out: the fact becomes a lever on that standard, and a lever
    nothing measured is what turns a would-be GREEN into an UNKNOWN naming the
    data it needs.

    Variants collapse onto their standard on purpose. A footnote qualifying
    the corner-lot column qualifies the setback, and the screen asks about a
    standard, not about a column.
    """
    out: dict[str, dict[str, dict[str, list[str]]]] = {}
    for row in rows:
        facts = sorted({note.fact for note in row.capping if note.fact})
        if not facts:
            continue
        field = out.setdefault(row.layer, {}).setdefault(row.zone, {}).setdefault(
            row.standard, []
        )
        for fact in facts:
            if fact not in field:
                field.append(fact)
    for zones in out.values():
        for fields in zones.values():
            for names in fields.values():
                names.sort()
    return out


def write_caps(rows: Sequence[Qualified], path: Path | None = None) -> Path:
    """Write the ledger the rule layer reads. Sorted, so the diff is the news."""
    file = path or CAPS
    file.parent.mkdir(parents=True, exist_ok=True)
    payload = caps(rows)
    ordered = {
        layer: {zone: dict(sorted(fields.items())) for zone, fields in sorted(zones.items())}
        for layer, zones in sorted(payload.items())
    }
    file.write_text(json.dumps(ordered, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return file


def render(rows: Sequence[Qualified], *, blocking_only: bool = False) -> str:
    """The join as text, for a terminal or a commit message."""
    shown = [r for r in rows if not blocking_only or r.blocking]
    lines = [
        f"{r.layer:<28} {r.zone:<10} {r.field:<26} {len(r.blocking):>2} unread"
        f" of {len(r.governing):>2}  {r.quote}"
        for r in sorted(shown, key=lambda r: (-len(r.blocking), r.layer, r.zone))
    ]
    blocked = [r for r in rows if r.blocking]
    layers = sorted({r.layer for r in blocked})
    lines.append("")
    lines.append(
        f"qualified_values={len(rows)}  blocked={len(blocked)}  "
        f"jurisdictions={len(layers)}"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    layer = args[args.index("--layer") + 1] if "--layer" in args else None
    rows = qualified(layer)
    if "--write-caps" in args:
        # Always over the whole corpus: a per-layer write would silently drop
        # every other jurisdiction's caps from the file it overwrites.
        written = write_caps(qualified())
        capped = sum(len(f) for z in caps(qualified()).values() for f in z.values())
        print(f"{written}  {capped} value(s) capped by an unmeasured footnote")
        return 0
    print(render(rows, blocking_only="--blocking" in args))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = ["Qualified", "caps", "qualified", "render", "write_caps"]
