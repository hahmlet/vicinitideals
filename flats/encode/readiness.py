"""What stands between a jurisdiction and screenable lots.

The encoding effort is a queue of jurisdictions, not a pile of 603 undifferentiated
values, and the two consumers that matter — a person working a review UI and an
agent picking up work — both need the same thing from it: *for this jurisdiction,
what is the next blocking action?*

``review status`` answers "0.0% verified", which is true and useless. It cannot
distinguish a city nobody has found a code URL for from one where every number is
written, quoted and waiting on a signature. Those are hours apart in effort and
they belong in different places in a queue.

So readiness is a **ladder**, and a jurisdiction sits on the first rung it fails:

===============  =========================================================
stage            what it means
===============  =========================================================
``no_zones``     nothing encoded here at all -- no zones, or zones with no
                 standards written under them
``no_source``    zones written, no document declared to read them from
``unfetched``    documents declared, not in the store
``unquoted``     values that point at no text — unreviewable as written
``no_evidence``  quotes that do not resolve to stored text
``misquoted``    quotes that resolve, to text that does not state the number
``undefined``    the evidence is written in a word this city defined and this
                 layer never captured, so geometry would decide it by
                 somebody else's code
``footnoted``    the quoted lines sit under a footnote nobody has ruled on
``unsigned``     everything present; waiting on somebody to read it
``stale``        read, but the source has moved since
``ready``        every value verified against text that still says it
===============  =========================================================

The ladder is ordered by what blocks what, not by severity. Signing values whose
evidence was never fetched is not possible, so ``unfetched`` outranks ``unsigned``
however few documents are missing. That ordering is the whole product: it turns
"603 drafts" into one sentence per jurisdiction that names the next command.

One thing cuts across every rung: a jurisdiction can be **switched off**. Four
are — Johnson City and Rivergrove are under the 1,000-person line that ends
ORS 197A.420's middle-housing mandate, Maywood Park has no multi-dwelling
zoning, and Lake Oswego is an owner decision about the Mountain Park PUD. The
ladder placed them like everywhere else, so the plan told a reader to encode
two cities that will never be screened and to sign 138 values on land nobody
intends to buy. A rung says what is missing; it cannot say whether anyone wants
it. ``eligible`` is carried alongside so the action can, and the rows stay
visible rather than filtered out: a queue that hides its decided rows is a
queue that cannot tell "done" from "not asked", which is the older bug this
one is a cousin of.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable, Sequence

from flats.encode.despace import repair_text
from flats.encode.load import Trusted
from flats.encode.qualified import qualified
from flats.encode.tagging import blocked, gaps
from flats.provenance.sections import derived
from flats.provenance.store import ProvenanceError, ProvenanceStore
from flats.rules.fields import FIELDS
from flats.rules.model import LIKE, Layer, Status

#: Rungs, blocking-order first. A jurisdiction reports the first one it fails.
STAGES = (
    "no_zones",
    "no_source",
    "unfetched",
    "unquoted",
    "no_evidence",
    "misquoted",
    "undefined",
    "footnoted",
    "unsigned",
    "stale",
    "ready",
)

#: The action for a jurisdiction the screen does not cover, whatever rung it is
#: on. Deliberately not a reason: the reasons differ -- a statutory population
#: floor in two of them, an owner's judgement about a PUD in the third -- and
#: they are written in the layer's own notes, which is the one place they can be
#: argued with. Repeating a summary here would be a second copy to drift.
OFF = (
    "switched off (`eligible: false`) — the screen does not cover this "
    "jurisdiction, so nothing here reaches a verdict and none of it is worth "
    "signing until that decision changes. The reason is in the layer's notes"
)

#: What to do about each, phrased as the thing somebody would actually run or
#: read. `{layer}` is filled in; anything else is prose on purpose, because the
#: first two rungs are human work with no command behind them.
ACTION = {
    # Reached by a jurisdiction with no zones and by one whose zones hold no
    # standards; the work is the same sentence either way.
    "no_zones": "encode this jurisdiction's zones: nothing is written yet",
    "no_source": "find the URL that serves the ordinance text, and declare it under `code:`",
    "unfetched": "python -m flats.provenance.fetch --layer {layer}",
    # Not attach. Most unquoted values are not attachable — the document
    # footnotes the number, states two of them, or never mentions it — and
    # sending every jurisdiction to a command that will refuse them reads as
    # citation work remaining when the real work is finding a chapter. `gaps`
    # sorts them by cause and names attach only where attach can act.
    "unquoted": "python -m flats.encode.review gaps --layer {layer} --verbose",
    "no_evidence": "python -m flats.provenance.fetch --layer {layer} (quotes point at text that is not stored)",
    "misquoted": (
        "python -m flats.encode.attach {layer} --doc {doc} — quotes resolve to text that "
        "does not state the number, which is what a re-fetch does to line numbers"
    ),
    # A number is written in the city's words, and one of those words is one
    # geometry has to decide on a real parcel. Without this city's meaning
    # captured, the parcel gets decided by somebody else's -- four codes give
    # four incompatible corner lots -- and nothing in the file records the
    # substitution. It outranks the footnote rung because it is about the
    # vocabulary the footnote is written in.
    "undefined": (
        "python -m flats.encode.tagging --layer {layer} --gaps, then capture the term "
        "under `definitions:` in this jurisdiction's YAML with its quote"
    ),
    # Signing a number while an unread footnote governs the lines it was read
    # from is how a conditional standard gets encoded as an unconditional one.
    # The footnote may halve the number, or apply it only to a use we are not.
    # Either way the reviewer cannot know until somebody reads it.
    "footnoted": (
        "python -m flats.encode.qualified --layer {layer} --blocking, then rule on each "
        "footnote in flats/config/footnotes/{layer}.yaml"
    ),
    "unsigned": "python -m flats.encode.review queue --layer {layer}, then read and sign",
    "stale": "re-read the values whose source moved, then re-sign",
    "ready": "nothing: every value is verified against text that still says it",
}


@dataclass(frozen=True, slots=True)
class Readiness:
    """One jurisdiction's position on the ladder, and the counts behind it."""

    layer: str
    label: str
    stage: str
    zones: int = 0
    values: int = 0
    verified: int = 0
    #: Declared documents that are not in the store.
    unfetched: tuple[str, ...] = ()
    #: (zone, field) pairs carrying no quote.
    unquoted: tuple[tuple[str, str], ...] = ()
    #: (zone, field) pairs whose figure is drawn rather than written, read off
    #: the sheet by a named person. Not a gap and never blocking -- the rung
    #: list has no entry for it -- but reported for the life of the value,
    #: because nobody else can re-read it from stored text.
    drawn: tuple[tuple[str, str], ...] = ()
    #: (zone, field) pairs whose quote does not resolve.
    no_evidence: tuple[tuple[str, str], ...] = ()
    #: (zone, field) pairs whose quote resolves to text without the number in
    #: it. The silent one: re-extracting a document moves every line, so a
    #: citation keeps pointing at line 136 while line 136 becomes a nav bar.
    #: Nothing else in the ladder can see that, because the value still has a
    #: quote and the quote still resolves.
    misquoted: tuple[tuple[str, str], ...] = ()
    #: (zone, field) pairs whose evidence is written in a term this city
    #: defines and this layer has not captured -- or one it is silent on in a
    #: chapter we could not read whole, which is the same gap wearing the
    #: other face: their code saying nothing and our matcher finding nothing
    #: look identical and license opposite conclusions.
    undefined: tuple[tuple[str, str], ...] = ()
    #: (zone, field) pairs whose quoted lines sit under a footnote nobody has
    #: ruled on. Not a claim the value is wrong -- a claim that we do not yet
    #: know, which is the only honest state until the note is read.
    footnoted: tuple[tuple[str, str], ...] = ()
    #: Values demoted because their evidence moved.
    stale: int = 0
    #: A declared document, for actions that name one. The first is as good as
    #: any: a jurisdiction with several is one where somebody has to choose,
    #: and printing all of them would bury the sentence.
    doc: str = ""
    #: Does the screen cover this jurisdiction at all? A false here does not
    #: change the rung -- the values are as unquoted or as unsigned as they
    #: ever were -- it changes whether the rung is work anybody should pick up.
    eligible: bool = True

    @property
    def rung(self) -> int:
        return STAGES.index(self.stage)

    @property
    def ready(self) -> bool:
        return self.stage == "ready"

    @property
    def pct_verified(self) -> float:
        return 100.0 * self.verified / self.values if self.values else 0.0

    @property
    def action(self) -> str:
        if not self.eligible:
            return OFF
        return ACTION[self.stage].format(layer=self.layer, doc=self.doc or "<document>")

    def line(self) -> str:
        stage = self.stage if self.eligible else f"{self.stage} (off)"
        return (
            f"{stage:18} {self.layer:34} {self.verified:>4}/{self.values:<4} verified"
            f"  -> {self.action}"
        )


def _printed(value: object) -> object:
    """The figure a reader will find in the text, for one value.

    A derived standard is checked against the figure the code prints rather
    than the one arithmetic made of it. MCC 39.4862(C) states 5,000 square
    feet for each dwelling unit and prints 20,000 nowhere; Portland's Table
    120-4 asks one unit per 2,500 sq ft of site area and prints 17.424 units
    per acre nowhere; MCC 39.4245(A) asks 80 acres and prints 3,484,800
    nowhere. Each carrier holds the operand the sentence contains, and this
    picks whichever one is set.
    """
    return (
        value.per_dwelling
        if value.per_dwelling is not None
        else value.sqft_per_unit
        if value.sqft_per_unit is not None
        # A rate a table prints as a share -- "1 per 2 units" -- is checked
        # against the denominator, which is the only figure on the page.
        # Table 266-2 prints 1 and prints 2 and prints the 0.5 they come to
        # nowhere.
        else value.per_units
        if getattr(value, "per_units", None) is not None
        # A width/depth ratio is checked against the ratio the table prints.
        # Gresham Table 4.0430 prints 0.5 : 1 and prints the 2 nowhere.
        else value.width_to_depth
        if getattr(value, "width_to_depth", None) is not None
        # A rule that counts spaces for the whole building -- "two spaces in
        # total" -- is checked against the count. OAR 660-046-0220 prints
        # one, two, three and four and prints the rates they come to nowhere.
        else value.spaces_total
        if getattr(value, "spaces_total", None) is not None
        else value.acres
        if getattr(value, "acres", None) is not None
        else value.metres
        if getattr(value, "metres", None) is not None
        else value.acres_per_dwelling
        if getattr(value, "acres_per_dwelling", None) is not None
        # A standard measured off the building is checked against the ratio
        # the code prints, not against what it comes to. Table 150-2 prints 2
        # and prints 10 and prints 13 nowhere.
        else value.per_height_ft
        if getattr(value, "per_height_ft", None) is not None
        # An angle off the top of the building is checked against the angle.
        # ZDO 1005.02(L) prints 60 and 15 and prints 45.03 nowhere.
        else value.from_top_degrees
        if getattr(value, "from_top_degrees", None) is not None
        # A standard stated as EQUAL TO another is checked against the floor,
        # which is the only figure its own sentence carries. HV 16.43.030.E.4
        # prints ten and comes to twenty-two, and the twenty-two is printed in
        # the district table, where the setback it borrows is checked against
        # its own quote.
        #
        # A borrowing with NO floor carries no figure at all, and `None` is
        # the right answer rather than a fallthrough to the resolved number.
        # Troutdale 9.095(D) is the whole sentence -- "Parking areas shall be
        # set back from a lot line adjoining a street the same distance as
        # required building setbacks" -- and the ten feet printed beside it
        # belongs to industrial districts. Asking a reader to find the 15 that
        # sentence comes to in MU-2 is asking them to find a number it does
        # not contain, which is the thing this check exists to stop. The
        # citation is still opened and still staleness-checked; what is
        # verified is that the sentence is where the file says it is, exactly
        # as for `measured_on` and `qualified_by` below. The figure is checked
        # on the lender's own row, in the same zone, where it is printed.
        else value.floor_ft
        if getattr(value, "same_as", None) is not None
        # A distance stated as feet past a setback's line is checked against
        # the feet its own sentence prints. MMC 19.505.3.D.5.c prints "10 ft
        # from the required setback line"; the 20 ft setback is checked on
        # its own row, and the 30 is printed nowhere.
        else value.plus_ft
        if getattr(value, "offset_from", None) is not None
        # A step-back ADDS to the district's own setback rather than replacing
        # it, so the district table is checked against the figure the district
        # table prints. The other half gets its own row.
        else value.before_step_back
        if getattr(value, "before_step_back", None) is not None
        # A height in stories is checked against the count the table prints;
        # the feet a story may be get their own row below. Hillsboro prints
        # "2 1/2 stories" and 10 feet and prints the 25 nowhere.
        else value.stories
        if getattr(value, "stories", None) is not None
        # A rate printed per the city's own acre is checked against the rate
        # the table prints; the acre's size is checked on the denominator's
        # row below. Cornelius prints four and 32,670 and prints 5.333
        # nowhere.
        else value.before_acre
        if getattr(value, "before_acre", None) is not None
        # A yard grown per story is checked against the single-story figure;
        # the growth is printed in the same sentence. Cornelius prints 10
        # and five and prints 15 nowhere.
        else value.before_story
        if getattr(value, "before_story", None) is not None
        else getattr(value, "value", None)
    )


def _printed_variant(variant: object) -> object:
    """The same question for an exception.

    A reduction is checked against the percentage the code states, not against
    the product. Portland's 33.110 prints 12,000 and prints 10 and prints
    10,800 nowhere, so looking for the result would flag the one encoding that
    did not invent it.
    """
    return (
        variant.before_step_back
        if getattr(variant, "before_step_back", None) is not None
        else variant.acres
        if getattr(variant, "acres", None) is not None
        else variant.per_dwelling
        if getattr(variant, "per_dwelling", None) is not None
        else variant.acres_per_dwelling
        if getattr(variant, "acres_per_dwelling", None) is not None
        else variant.sqft_per_unit
        if getattr(variant, "sqft_per_unit", None) is not None
        # A multiple is checked against the figure it multiplies: Wilsonville
        # Table 1 prints 3, and "four times" it, never 12.
        else round(variant.value / variant.times, 3)
        if getattr(variant, "times", None) and isinstance(variant.value, (int, float))
        # A ceiling stated as a margin over a minimum is checked against the
        # margin, which is what its own sentence prints: TDC 4.690 prints
        # "one (1)" and prints the totals it comes to nowhere. The minimum
        # gets its own row, against the chapter that prints it.
        else variant.spaces_over_minimum
        if getattr(variant, "spaces_over_minimum", None) is not None
        else variant.spaces_total
        if getattr(variant, "spaces_total", None) is not None
        # A height in stories, as on a base value: checked against the count
        # the table prints; the feet a story may be get their own row.
        else variant.stories
        if getattr(variant, "stories", None) is not None
        # A share of the lot's width is checked against the share, which is
        # the figure on the page. WDC 4.113(.02)A.2 prints 20 and prints ten
        # and prints the 15.6 a 78 ft lot owes nowhere.
        else variant.pct_of_lot_width
        if getattr(variant, "pct_of_lot_width", None) is not None
        else variant.pct_of_lot_depth
        if getattr(variant, "pct_of_lot_depth", None) is not None
        else variant.reduce_pct
        if variant.reduce_pct is not None
        else getattr(variant, "value", None)
    )


def _rows(
    where: str, name: str, value: object
) -> Iterable[tuple[str, str, str | None, object, bool]]:
    """Every citation one value asks a reader to open, and what to look for.

    The last element says the citation is a DRAWING -- the number is drawn on
    the sheet and a named person read it off. Carried per row rather than per
    value because a value's own figure and its step-back can come from
    different documents, and only one of them may be a picture.
    """
    yield where, name, value.prov.quote, _printed(value), value.prov.drawn
    if value.step_back_quote:
        # The half of the number that lives in another chapter. Unlike a
        # denominator there IS a figure to corroborate -- Gresham prints 21
        # and prints the 20 it comes to nowhere -- so this row is checked
        # like any other.
        yield where, f"{name} [step-back]", value.step_back_quote, value.step_back_at_ft, False
    if value.measured_on_quote:
        # The denominator's definition is a rule somebody read, and a citation
        # nothing checks is the provenance hole this field was added to close.
        # No number to corroborate -- what is being verified is that the
        # sentence is still where the file says it is.
        # Where the city sizes its own acre, that figure is on this sentence
        # and is checked like any other.
        yield (
            where,
            f"{name} <{value.measured_on}>",
            value.measured_on_quote,
            getattr(value, "acre_sqft", None),
            False,
        )
    if getattr(value, "story_ft_quote", None):
        # The other operand of a height in stories, printed in its own
        # chapter, so checked against its own sentence like a step-back.
        yield where, f"{name} [story]", value.story_ft_quote, value.story_ft, False
    if value.qualified_quote:
        # The rule that says this standard is not the whole rule. No figure
        # either -- what it states is a condition, and the citation exists so
        # a reader can see the sentence rather than take "there is more to
        # this" on trust.
        yield where, f"{name} ?{value.qualified_by}", value.qualified_quote, None, False
    for variant in value.variants:
        yield (
            where,
            f"{name} [{'+'.join(sorted(variant.when))}]",
            variant.prov.quote,
            _printed_variant(variant),
            variant.prov.drawn,
        )
        if getattr(variant, "measured_on_quote", None):
            # A variant's own denominator, checked as a base value's is: the
            # sentence must still be where the file says (FOLLOWUPS 138).
            yield (
                where,
                f"{name} [{'+'.join(sorted(variant.when))}] <{variant.measured_on}>",
                variant.measured_on_quote,
                None,
                False,
            )
        if getattr(variant, "minimum_spaces", None) is not None:
            # The other half of a ceiling over a minimum, printed in the
            # chapter `via` names (TDC 9.010 Table 1), so checked there.
            yield (
                where,
                f"{name} [{'+'.join(sorted(variant.when))}] [minimum]",
                variant.prov.via,
                variant.minimum_spaces,
                False,
            )
        if getattr(variant, "story_ft_quote", None):
            yield (
                where,
                f"{name} [{'+'.join(sorted(variant.when))}] [story]",
                variant.story_ft_quote,
                variant.story_ft,
                False,
            )


def _quoted_parts(
    layer: Layer,
) -> Iterable[tuple[str, str, str | None, object, bool]]:
    """Every (zone, field, quote, number, drawn) in a layer, exceptions included.

    A variant citing a different chapter and an incorporation clause are both
    values somebody has to read, so both are counted here. Leaving either out
    would report a jurisdiction as finished with unread rules in it.

    A layer-level default is read exactly like a zone value. It used to be
    read as its bare `value`, which meant a derived default was checked
    against the arithmetic instead of against the page, and a default's
    exceptions were not checked at all -- the state parking cap is banded
    four ways and only the widest band was ever looked for.
    """
    for name, value in layer.defaults.items():
        yield from _rows("defaults", name, value)
    for zone_code, zone in layer.zones.items():
        for name, value in zone.values.items():
            yield from _rows(zone_code, name, value)
        if zone.like is not None:
            yield zone_code, LIKE, zone.like.prov.quote, None, zone.like.prov.drawn
    for w in layer.wanted:
        # Quarantined out of the zones, still owed. Dropping them here would
        # report a jurisdiction as finished the moment its worst values left.
        yield w.zone, w.field, None, getattr(w.value, "value", None), False


#: A number as an ordinance prints one: 7500, 7,500, 7500.0, 7.5 -- grouped by
#: commas, possibly decimal, and not preceded by a digit or a dot. That last
#: guard is what keeps the tail of a citation like 33.110.220 from reading as
#: the number 220.
#:
#: The second alternative is a decimal with no leading zero, which is how a
#: table prints a figure below one: Wood Village's Table 210-3 gives its LR12
#: density floor as ".9 (25%)" and Table 220-3 gives a coverage as ".80". The
#: pattern read those as no number at all, so a value encoded 0.9 against the
#: line that states it came back misquoted -- the check disagreeing with the
#: typography rather than with the encoding. The lookbehind still applies to
#: it, so the ".220" of a citation is no more a number than it was.
#:
#: Defined once. It was defined twice, and the second definition -- unguarded,
#: three hundred lines further down -- silently won every lookup, which meant
#: the citation-tail guard this comment describes had never once run.
_NUMBER = re.compile(r"(?<![\d.,])(?:\d[\d,]*(?:\.\d+)?|\.\d+)")


def _states(text: str, number: float) -> bool:
    """Whether the text states this number, as a number.

    Compared by value rather than by spelling, because a code prints 0.60 for
    six tenths and 7,500 for seven and a half thousand, and every attempt to
    enumerate the spellings either misses one or matches inside a longer
    number — 350 reading as 35, or any line with a 20 in it reading as a
    zero, which matters now that zero is how the corpus says "no minimum".
    """
    for found in _NUMBER.finditer(text):
        try:
            if math.isclose(float(found.group(0).replace(",", "")), number):
                return True
        except ValueError:  # pragma: no cover - the pattern only matches numbers
            continue
    return False


#: An ordinance written as prose spells its numbers: Wilsonville's OTR zone
#: says "Minimum side yard setback: One story: five feet; Two or more stories:
#: seven feet". Encoded as 5 and 7, correctly, against a line in which neither
#: digit appears — 46 of that jurisdiction's values read as misquoted for this
#: reason alone, which is the check disagreeing with the language rather than
#: with the encoding.
_UNITS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
    "sixteen", "seventeen", "eighteen", "nineteen",
)
_TENS = {
    20: "twenty", 30: "thirty", 40: "forty", 50: "fifty",
    60: "sixty", 70: "seventy", 80: "eighty", 90: "ninety",
}

#: What a spelled number has to be followed by to count. "One" and "two" are
#: ordinary English words — "one story", "two or more" — and a bare match on
#: them would let a citation about anything at all corroborate a setback of 1.
#: A dimension in a code is always said with its unit close behind.
#:
#: The optional bracket in the middle is the drafting convention this whole
#: corpus is written in -- "Five (5) feet", "seven and one-half (7 1/2)
#: feet". A whole number restated that way is found by the digit scan and
#: never reaches here, but a half is not: Troutdale prints "seven and
#: one-half (7" and breaks the line before the vulgar fraction, which leaves
#: too much whitespace between the two for the fraction repair to join them.
#: The words in front carry the value on their own -- the numeral in brackets
#: is the same number said twice, and stepping over it is what lets the unit
#: behind it be seen.
#:
#: A UNIT IN THIS CORPUS IS A NOUN PHRASE, NOT A WORD, which is why up to two
#: words may sit between the number and the word this pattern recognises.
#: Oregon City writes "Two entire stories", and a window that ended at the
#: adjective read the sentence as stating no number at all -- WFDD's minimum
#: of two storeys was reported misquoted against the only line in the code
#: that states it. Scanning the whole store for the shape found 489 of them
#: and 63 spellings, and nearly all are compound units rather than adjectives:
#: "four hundred square feet", "one parking space", "thirty linear feet",
#: "three cubic feet", "two caliper inches", "seven bicycle parking spaces".
#: The gap also picks up "eighty squar e feet", where the letter-spacing that
#: breaks numbers has broken the unit instead.
#:
#: Two words, not more, and the separators between them are whitespace and
#: hyphens only -- no full stop, so the window cannot cross out of one
#: sentence and corroborate itself on the next one's unit.
#:
#: The gap words have to be words a unit is BUILT from, and the way to say
#: that without listing every noun in Oregon is to refuse the function words.
#: A preposition or an article after the number means the number has stopped
#: being a measurement and started being a subject -- "three OF THE stories
#: are ours" counts nothing, and a window that let it through would be the
#: loosening the tight original was written to prevent. That sentence is
#: pinned in `test_a_word_the_typesetter_broke_across_a_line_is_still_a_word`,
#: which is what caught this gap the first time it was opened too wide.
_NOT_A_UNIT_WORD = (
    r"of|the|an?|or|per|for|in|on|at|to|by|with|from|its|their|such|any|each"
    r"|all|is|are|be|shall|may|must|that|th[oe]se|this|than|more|less"
)

#: A density band printed as prose, Sandy's "Density shall not be less than
#: five or more than eight units per net acre": the unit sits behind the
#: second number, so the first number's window steps over "or more than <n>".
_UNIT_WORD = re.compile(
    r"^[\s.,:;)\-]{0,3}"
    r"(?:\(\s*[\d\s.,¼½¾⅓⅔⅛⅜⅝⅞]*\)"
    r"[\s.,:;\-]{0,3})?"
    r"(?:and\s+)?"
    r"(?:or\s+more\s+than\s+(?:\d[\d,.]*|[A-Za-z]+(?:-[A-Za-z]+)?)\s+)?"
    rf"(?:(?!(?:{_NOT_A_UNIT_WORD})\b)[A-Za-z]+[\s\-]{{1,2}}){{0,2}}"
    r"(?:feet|foot|ft|inch|inches|stor(?:y|ies)|percent"
    r"|unit|units|space|spaces|square|sq|acre|acres|dwelling|dwellings|percent|%)\b",
    re.I,
)


def _spelled(number: float) -> str:
    """How a code would write this number out in words, or "" for none.

    Whole numbers to nine hundred and ninety-nine, and halves, which is the
    whole of what any ordinance in this corpus spells. Beyond that they print
    digits.

    The hundreds were added 2026-09-08 for one line -- Oregon City's
    Willamette Falls Downtown District, "Maximum site coverage: One hundred
    percent" -- and they are the ceiling on a coverage standard, so the value
    that could not be corroborated was the one that lets a building take the
    whole lot. Ninety-nine was never a principled limit; it was as far as
    anything had needed to count.
    """
    whole = int(number)
    if whole != number:
        return f"{_spelled(whole)} and one-half" if abs(number - whole - 0.5) < 1e-9 else ""
    if 0 <= whole < len(_UNITS):
        return _UNITS[whole]
    if whole in _TENS:
        return _TENS[whole]
    if 20 < whole < 100:
        return f"{_TENS[whole // 10 * 10]}-{_UNITS[whole % 10]}"
    if 100 <= whole < 1000:
        hundreds = f"{_UNITS[whole // 100]} hundred"
        # Not `if rest` -- _spelled(0) is "zero", and "one hundred zero" is
        # not a thing anybody has ever printed.
        return f"{hundreds} {_spelled(whole % 100)}" if whole % 100 else hundreds
    # The thousands were added 2026-10-22 for Oregon City's concept plans:
    # "Residences with footprints over one thousand two hundred square feet"
    # (17.21.040.A, 17.22.040.A) is the only way either chapter prints 1,200.
    if 1000 <= whole < 10000:
        thousands = f"{_UNITS[whole // 1000]} thousand"
        return f"{thousands} {_spelled(whole % 1000)}" if whole % 1000 else thousands
    return ""


def _says(text: str, number: float, *, spaced: bool = False) -> bool:
    """Whether the text states this number in words, with a unit behind it.

    ``spaced`` lets the letters of the word be interrupted, because a scan
    that breaks "10,000" into "1 0 , 000" breaks "Eighty" into "Eight y", and
    the second is not repaired by anything that repairs the first -- both
    halves are real words, so nothing downstream can tell it happened. The
    unit still has to follow, which is what stops "eight years" reading as
    eighty: after the "y" comes an "e", and the word boundary refuses it.
    """
    word = _spelled(number)
    if not word:
        return False
    parts = [p for p in re.split(r"[- ]", word) if p]
    if spaced:
        parts = [r"\s*".join(re.escape(c) for c in part) for part in parts]
    else:
        parts = [re.escape(part) for part in parts]
    # Components join over a hyphen, a space, an "and", or -- after a
    # hyphenated line break has been closed up -- nothing at all.
    # A word run into the one before it by the scan -- Canby prints
    # "fifteen feet single story ortwenty feet two-story" -- still starts at
    # its own letters when what is glued on front is "or" or "and".
    pattern = re.compile(
        r"(?:\b|(?<=\bor)|(?<=\band))" + r"[-\s]*(?:and[-\s]+)?".join(parts) + r"\b",
        re.I,
    )
    return any(
        _UNIT_WORD.match(text[found.end():]) or _UNIT_BEFORE.search(text[: found.start()])
        for found in pattern.finditer(text)
    )


#: A unit printed BEFORE the spelled number, as a heading names it: King City
#: 16.84.040 note 3, "Minimum average lot width, in feet: twenty-four." The
#: unit is the same guard, read the other way round, and only in that "in
#: <unit>:" form -- "four years: twenty" states no number of feet.
_UNIT_BEFORE = re.compile(r"\bin\s+(?:feet|square\s+feet|units)\s*:\s*$", re.I)


#: A word broken across a line by the typesetter, in either of the two hyphens
#: this corpus uses. Closed up before anything is looked for, because the unit
#: that has to follow a spelled number is as breakable as any other word --
#: Oregon City prints "Forty feet or three sto-\nries", and a check that could
#: not see "stories" there reported a correctly cited three as a misquote.
#:
#: Guarded on a letter before and a LOWERCASE letter after, which is what a
#: continuation looks like and what a range or a compound does not. Without
#: that guard "20-\n30" would close up into 2030 and invent a number the page
#: does not state.
_HYPHEN_BREAK = re.compile(r"(?<=[A-Za-z])[-­][ \t]*\r?\n[ \t]*(?=[a-z])")


def _dehyphenate(text: str) -> str:
    return _HYPHEN_BREAK.sub("", text)


#: How an ordinance prints a standard it does not impose. A zero encoded
#: against one of these is not a misquote — it is the only way this system has
#: to say "the code states no minimum here", and the alternative (leaving the
#: field out) inherits the standard for a different housing type.
_STATES_NONE = ("none", "n/a", "no min", "—", "--")

#: The same statement made in a sentence rather than in a table cell. Prose
#: codes do not print an em dash: Wilsonville writes "No setback is required
#: along property lines where townhouses are attached", which states zero as
#: plainly as a zero would and appears in none of the spellings above. The
#: patterns are kept narrow on purpose -- this is the permissive direction,
#: and a bare "no" anywhere in a passage is not a standard being waived.
_NO_STANDARD = tuple(
    re.compile(pattern, re.I)
    for pattern in (
        r"\bno\s+minimum\b",
        r"\bno\s+maximum\b",
        r"\bnot\s+required\b",
        r"\bno\s+[a-z][a-z ]{0,24}?\s+(?:is|are)\s+required\b",
        # One word or two before "requirement": Tigard's Table 18.280.1 note
        # 2 says "There is no rear setback requirement when the rear property
        # line abuts an alley" (2026-10-01), and the one-word form read it as
        # no statement at all.
        r"\bthere\s+is\s+no\s+(?:[a-z]+\s+){1,2}requirement\b",
        # "This standard does not apply to a common wall lot line where the
        # dwelling units are attached" -- Tigard's Table 18.280.1 note 1, on
        # the side setback row. Scoped to "this standard", the note's own
        # subject, not to "does not apply", which a code says of far more
        # than a standard it is waiving.
        r"\bthis\s+standard\s+does\s+not\s+apply\b",
        # "The ratios for the maximum number of off-street vehicle parking
        # spaces allowed are provided in Table 18.410.3" -- Tigard CDC
        # 18.410.030.A.1, the chapter's whole quantity rule for vehicles
        # (2026-10-01). Like West Linn's repeal below, a chapter that states a
        # ceiling and no floor, and the citation must quote the sentence that
        # says the table holds maximums. Scoped to the whole phrase: "maximum
        # number" alone is said of far more than parking.
        r"\bratios\s+for\s+the\s+maximum\s+number\s+of\s+off-street\s+vehicle\s+parking\s+spaces\b",
        # "Development inside the UGB is exempt from minimum parking
        # standards" -- Washington County CDC 413-6.1, which says it in the
        # heading of the only table that states a count. Scoped to "exempt
        # from minimum" rather than to "exempt", which reaches sentences that
        # take something off a list without removing a floor.
        r"\bexempt\s+from\s+minimum\b",
        # "The City of Hillsboro does not have standards which require
        # mandate the provision of parking" -- Hillsboro CDC 12.50.310 A.2,
        # the city's whole answer to a parking minimum (the stray "require"
        # is the code's). Scoped to a code that does not have standards
        # requiring something, not to "does not have", which a code says of
        # far more than floors.
        r"\bdoes\s+not\s+have\s+standards\s+which\s+require\b",
        # "single-family attached dwellings shall not be required to have a
        # side yard on side(s) where structures are attached" -- Cornelius
        # CMC 18.70.050 (D)(3)(a), the Core Residential common-wall side. The
        # passive "not be required to have" puts two words between "not" and
        # "required" that the pattern above does not allow; scoped to that
        # exact phrase rather than to any gap between the two words.
        r"\bnot\s+be\s+required\s+to\s+have\b",
        # "may be reduced to zero" -- Happy Valley's townhouse footnote, and
        # the one spelled number `_says` cannot see, because it is not
        # followed by a unit the way "five feet" is.
        r"\bzero\b",
        # A standard a city REPEALED rather than zeroed, which is the strongest
        # way to state none and the only one that leaves nothing on the page to
        # read. West Linn deleted CDC 46.080, Computation of Required Parking
        # Spaces, and CDC 46.100, Parking Requirements for Unlisted Uses, by
        # Ord. 1754 in 2024, and left the heading OFF-STREET PARKING SPACE
        # REQUIREMENTS standing over a subsection that states only a maximum.
        # The sentence that used to require parking is gone, and no sentence
        # arrived saying so -- which is why Fairview's "there is no minimum"
        # corroborates its zero and West Linn's cannot.
        #
        # Safe because this whole branch is unreachable for any value but zero
        # -- see the `value != 0` guard above -- so the most it can corroborate
        # is "this code no longer imposes the standard", which is what the word
        # means. What it cannot check is WHICH standard was repealed, so a
        # citation using it has to quote the heading the repeal sits under.
        r"\brepealed\b",
    )
)


#: A vulgar fraction is one character, and the number scan reads the digits
#: around it: Clackamas ZDO 315 states the VR-5/7 garage setback as "19½
#: feet to the garage door", which is stored as 19 followed by U+00BD and
#: matches no spelling of 19.5. Rewritten to a decimal before the scan, the
#: way the letter-spacing repair rewrites a scanned line.
_VULGAR = {
    "¼": 0.25, "½": 0.5, "¾": 0.75,
    "⅓": 1 / 3, "⅔": 2 / 3,
    "⅛": 0.125, "⅜": 0.375, "⅝": 0.625, "⅞": 0.875,
}
_FRACTION = re.compile(r"(\d*)\s?([" + "".join(_VULGAR) + r"])")

#: The same fraction typed with a slash: Beaverton BDC 60.30.10.7 sizes every
#: residential space as "not less than 8 1/2 feet wide and 18 1/2 feet long"
#: (2026-12-13, parallel-read-92), which the scan read as 8, 1 and 2. Only a
#: whole number followed by a proper fraction with a small denominator, and
#: then a unit of length, is rewritten: a date (6/24/2025), a ratio standing
#: alone, or a fraction with nothing dimensional behind it is left as is.
_MIXED = re.compile(
    r"(?<![\d.,/])(\d+)[ -]+([1-7])/([2348])(?=\s*(?:feet|foot|ft\b|'|′))", re.I
)


def _decimalise(text: str) -> str:
    """19½ -> 19.5, a bare ½ -> 0.5, and 8 1/2 -> 8.5."""

    def sub(m: re.Match[str]) -> str:
        whole = int(m.group(1)) if m.group(1) else 0
        return f"{whole + _VULGAR[m.group(2)]:g}"

    def mixed(m: re.Match[str]) -> str:
        num, den = int(m.group(2)), int(m.group(3))
        if num >= den:
            return m.group(0)
        return f"{int(m.group(1)) + num / den:g}"

    return _MIXED.sub(mixed, _FRACTION.sub(sub, text))


#: A dimension written in two units. Portland's Table 266-4 states its stall
#: width as "8 ft. 6 in." and its curb lengths as "22 ft. 6 in." and "9 ft.
#: 9 in.", which are 8.5, 22.5 and 9.75 and appear as none of those. The
#: corpus stores feet, so the reader has to be able to read feet-and-inches or
#: it reports a correctly cited table row as a misquote -- the check
#: disagreeing with the drafting convention rather than with the encoding.
#:
#: The inches half is capped at eleven. Twelve or more is not a dimension
#: written this way, it is two numbers that happen to be adjacent.
#:
#: Molalla's Table 17-3.5.030.F (2026-12-09, molalla-encode) prints the stall
#: as "8′-6″", the prime and double-prime marks with a hyphen between.
_INCHES = re.compile(
    r"(\d+)\s*(?:ft\.?|feet|foot|'|′)\s*-?\s*(\d+)\s*(?:in\.?|inches|inch|\"|″)",
    re.I,
)


#: A dimension in inches alone. Gresham's Springwater setback table gives the
#: THR-SW townhouse rear yard on an alley as "8 in." -- the corpus stores
#: feet, 0.67, and the quote states no such figure. Read only where the
#: inches are not the tail of a feet-and-inches phrase (those are read above),
#: and stated to the hundredth of a foot, which is how the corpus writes it.
_INCHES_ONLY = re.compile(r"(?<![\d.])(\d+)\s*(?:in\.|inches|inch)(?![a-z])", re.I)


def _in_feet(text: str) -> str:
    """The same text with "8 ft. 6 in." also stated as 8.5, and "8 in." as 0.67.

    Added rather than substituted. The feet and the inches are each a number
    the page really prints, and a row elsewhere may be cited for one of them;
    rewriting the phrase away would turn one blind spot into another.
    """
    extra = [
        f"{int(m.group(1)) + int(m.group(2)) / 12:g}"
        for m in _INCHES.finditer(text)
        if int(m.group(2)) < 12
    ]
    alone = _INCHES.sub(" ", text)
    extra += [f"{round(int(m.group(1)) / 12, 2):g}" for m in _INCHES_ONLY.finditer(alone) if int(m.group(1)) < 12]
    return f"{text} {' '.join(extra)}" if extra else text


#: A number with a footnote marker stuck to it, in a document that says it
#: does that: "154" for fifteen with note 4, and "8.71" for eight point seven
#: with note 1. Only a single trailing digit is tried, and only on a token
#: carrying no comma -- cutting a digit off "7,500" would leave 750 standing
#: in the text as a number the table never printed.
#:
#: The decimal half of this was learned from Gresham's Downtown table, which
#: states its densities to a tenth and its ceilings to a hundredth and marks
#: both: 8.7 units per acre arrives as "8.71" and 12.45 as "12.458". The
#: earlier pattern skipped any token containing a point, so a whole column of
#: correctly cited rates read as misquoted -- the check disagreeing with the
#: flag that was set to tell it about this exact document.
#:
#: A comma after the token ends it when a space follows: Gresham's Downtown
#: table prints a maximum front setback of 10 with notes 12 and 16 as
#: "1012, 16", and "7,500" -- a comma with a digit straight after -- is still
#: one number and still left alone.
_GLUED = re.compile(r"(?<![\d.,])(\d+(?:\.\d+)?)(?![\d.]|,\d)")


def _unmarked(text: str) -> str:
    """The same text with one trailing digit dropped from each bare number."""

    def cut(match: re.Match[str]) -> str:
        token = match.group(0)
        # A marker only ever hangs off the end, and taking it off has to leave
        # a figure behind: "154" -> "15" and "8.71" -> "8.7", but "5" -> ""
        # and "7.1" -> "7." are not numbers any table prints.
        trimmed = token[:-1]
        return trimmed if trimmed and trimmed[-1].isdigit() else token

    return _GLUED.sub(cut, text)


#: A note's body as a table prints it under the grid, at the start of a line:
#: "18. Applies to all development other than townhouses."
_NOTE_BODY = re.compile(r"^\s*([1-9]\d)\.\s", re.M)


def _unmarked_by_notes(text: str) -> str:
    """The same text with a two-digit marker dropped, where its note is quoted.

    Beaverton's tables run past note 9 and glue those markers on too: "2018"
    is 20 feet with note 18, "3514" is 35 with note 14, "1.524" is 1.5 with
    note 24. Cutting two digits off every number would read Gresham's
    "12.458" as 12.4, a figure its table never printed, so a two-digit tail is
    cut only when the cited text also carries that note's own line -- the
    quote shows the marker is a marker, and the reader does not guess.
    """
    notes = set(_NOTE_BODY.findall(text))
    if not notes:
        return text

    def cut(match: re.Match[str]) -> str:
        token = match.group(0)
        trimmed = token[:-2]
        if token[-2:] in notes and trimmed and trimmed[-1].isdigit():
            return trimmed
        return token

    return _GLUED.sub(cut, text)


#: A thousands-grouped number with a marker glued to its last group: King
#: City's Table 16.114-4 prints 1,500 square feet with note 16 as "1,50016".
#: Both readers above skip a token with a comma in it, so the figure was
#: stated and read as absent. Here the grouping settles what the notes have
#: to settle for a bare token: a group after a thousands comma holds exactly
#: three digits, so a fourth or fifth can only be a marker, and cutting it
#: leaves the number the table printed. More than two is not a marker any
#: table here runs to, and is left alone.
_GROUPED = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})*,\d{3})\d{1,2}(?![\d.,])")


def _regrouped(text: str) -> str:
    """The same text with a marker cut from each overlong thousands group."""
    return _GROUPED.sub(r"\1", text)


#: What follows a number, where anything does. Area before length on purpose:
#: "square feet" ends in a length unit and is not one.
_UNIT = re.compile(
    r"\s*(sq\.?\s*ft\.?|square\s+feet|sf\b|acres?\b"
    r"|%|percent|per\s*cent"
    r"|ft\.?|feet|foot)",
    re.I,
)
#: Which of those a field is measured in. Only the two kinds that share a
#: number space are listed: a coverage of 35 and a height of 35 ft are both
#: "35", and nothing else in this corpus collides that way.
_OWN_UNIT = {
    "percent": ("%", "percent", "per cent"),
    "length_ft": ("ft", "ft.", "feet", "foot"),
}


def cites_a_different_unit(text: str, field: str, value) -> bool:
    """Whether the line prints this number, but never in this field's unit.

    The gap that made this necessary was silent for as long as it existed.
    West Linn R-10 allows 35 percent lot coverage and a 35 ft building, and
    the coverage value cited the height line. Every check passed: the quote
    resolved, the line printed 35, and a reviewer opening it would have found
    a sentence about how tall the building may be.

    Deliberately narrow. It fires only when *every* printing of the number in
    the line carries a unit this field is not measured in — one bare number,
    or one in the right unit, and the citation stands. A check that guessed
    would cost more than the one it replaces.
    """
    kind = FIELDS[field].kind if field in FIELDS else None
    own = _OWN_UNIT.get(kind or "")
    if own is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return False

    seen = False
    for found in _NUMBER.finditer(text):
        try:
            if float(found.group(0).replace(",", "")) != float(value):
                continue
        except ValueError:
            continue
        after = _UNIT.match(text, found.end())
        if after is None:
            # A bare number. Half this corpus is tables stripped of their
            # units — "35" in a cell under a header reading "(ft)" — and a
            # bare printing evidences anything.
            return False
        if " ".join(after.group(1).lower().split()) in own:
            return False
        seen = True
    # If the number never appeared, the line not stating it is the other
    # check's business and not this one's.
    return seen


#: A percent sign or word straight after a number.
_PERCENT_AFTER = re.compile(r"\s*(?:%|percent\b|per\s*cent\b)", re.I)


def states_as_percent(text: str, field: str, value) -> bool:
    """Whether the line prints a ratio field's value as a percent of it.

    Sherwood's 16.68.030 A caps floor area at "50% of lot area" in LDR: a
    floor area ratio of 0.5, held as one because the field is a ratio. The
    line never prints 0.5, so the four values it sets read as misquoted --
    the check disagreeing with the typography, as it did for ".80", rather
    than with the encoding.

    Narrow on purpose. Only a ``ratio`` field, only a positive value, and only
    a printing with the percent mark after it: a bare 50 in a ratio's quote
    is still a misquote.
    """
    kind = FIELDS[field].kind if field in FIELDS else None
    if kind != "ratio" or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)) or value <= 0:
        return False
    share = round(float(value) * 100, 6)
    for found in _NUMBER.finditer(text):
        try:
            if float(found.group(0).replace(",", "")) != share:
                continue
        except ValueError:
            continue
        if _PERCENT_AFTER.match(text, found.end()):
            return True
    return False


#: A share a code writes as a word. Only "half": it is the one this corpus
#: has met (Happy Valley 16.44.120.B.4.b.iii, approaches "limited to half the
#: parcel frontage width"), and a word list longer than the evidence would
#: pass quotes nobody has read.
_SHARE_WORDS = {
    50.0: re.compile(r"\b(?:one[-\s])?half\b", re.I),
    # 2026-12-07 (rel18 pack; FOLLOWUPS 240 cards-240-work): Cornelius CMC
    # 18.60.060 (A), "buildings shall occupy the full width of the parcel's
    # frontage" -- 100 percent, printed nowhere as 100. Scoped to "full width".
    100.0: re.compile(r"\bfull\s+width\b", re.I),
}

#: A street-scoped building-share rule names the streets it binds and says
#: nothing of the rest, and `building_frontage_min_pct_least` holds that
#: silence as 0 (the floor: a lot short of the named-street share is held out
#: of GREEN, never failed). The zero is read off the sentence's own scope, so
#: the line must carry the scoping phrase: Cornelius CMC 18.60.060 (A) and
#: 18.75.065 (A) "For lots with frontage on ... Street", Tigard CDC
#: 18.620.070.C.1 "of arterial and collector street frontages" (2026-12-07,
#: cards-240-work). Only this field, only zero.
_NAMED_STREET_SCOPE = re.compile(
    r"\bfor\s+lots\s+with\s+frontage\s+on\b|\bof\s+[a-z ]{0,40}?\bstreet\s+frontages\b",
    re.I,
)


def states_a_named_street_floor(text: str, field: str, value) -> bool:
    """Whether a 0 `_least` share is the silence of a rule scoped to named streets."""
    if field != "building_frontage_min_pct_least" or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)) or value != 0:
        return False
    return bool(_NAMED_STREET_SCOPE.search(" ".join(text.split())))


#: A district that refuses a flat roof without printing a pitch. "Hipped,
#: gambrel, or gabled roofs are required. Flat roofs are prohibited" (ZDO
#: Table 315-3, HVMC 16.22, FDC 19.150.050) states no number, and the field
#: holds such a rule as 1 in 12 -- the least pitch that is not flat -- so the
#: line has no figure to show. Narrow on purpose: the sentence has to refuse
#: flat roofs in so many words.
_FLAT_ROOF_REFUSED = re.compile(
    r"\bflat\s+roofs?\s+(?:are|is|shall\s+be)\s+(?:not\s+(?:permitted|allowed)|prohibited)\b",
    re.I,
)


def states_a_roof_rule(text: str, field: str, value) -> bool:
    """Whether the line states a roof-pitch floor in a code's own words.

    Two spellings no digit scan reads. Oregon City's Park Place plan pitches
    the primary roof "at a minimum ratio of five-twelfths" (17.21.030.A), and
    a flat-roof refusal with no pitch in it is held as 1 (see
    :data:`_FLAT_ROOF_REFUSED`). Only ``min_roof_pitch_in_12``.
    """
    # A variant's row is named "<field> [<conditions>]".
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if field.split(" ", 1)[0] == "roof_design_elements_min":
        # Tualatin 73A.030(1)(b): "At least three Residential Roof Design
        # Elements" -- a count whose unit is the menu's own name (rel8,
        # 2026-11-12; FOLLOWUPS 181(b)).
        word = _spelled(float(value))
        if not word or value <= 0:
            return False
        spelled = r"[-\s]+".join(re.escape(p) for p in re.split(r"[- ]", word) if p)
        return bool(
            re.search(rf"\b{spelled}\s+(?:residential\s+)?roof\s+design\s+elements?\b", text, re.I)
        )
    if field.split(" ", 1)[0] != "min_roof_pitch_in_12":
        return False
    if value == 1 and _FLAT_ROOF_REFUSED.search(text):
        return True
    word = _spelled(float(value))
    if not word or value <= 0:
        return False
    spelled = r"[-\s]+".join(re.escape(p) for p in re.split(r"[- ]", word) if p)
    return bool(re.search(rf"\b{spelled}[-\s]+twelfths?\b", text, re.I))


#: A main entrance that must face the street and prints no angle. Portland's
#: Lombard Subdistrict A: "The main entrance of each primary structure must
#: face the street lot line" (33.545.120.C.2). The angle field holds that as
#: nought -- the door face parallel to the street line -- so the line has no
#: figure to show. Narrow on purpose: the sentence has to make the entrance
#: face the street in so many words.
_ENTRANCE_MUST_FACE = re.compile(
    r"\bentrances?\b[^.]{0,80}?\b(?:must|shall)\s+face\s+the\s+street\b", re.I
)


def states_an_entrance_angle(text: str, field: str, value) -> bool:
    """Whether the line states an entrance angle in a code's own words.

    Oregon City spells it, "at an angle of up to forty-five degrees from the
    street" (17.16.060.C.2.b), and a code that makes the entrance face the
    street with no angle is held as 0 (see :data:`_ENTRANCE_MUST_FACE`). Only
    ``entrance_angle_max_deg`` (rel4 move-read finding 2, 2026-11-08).
    """
    # A variant's row is named "<field> [<conditions>]".
    if field.split(" ", 1)[0] != "entrance_angle_max_deg" or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    flat = re.sub(r"\s+", " ", _dehyphenate(text))
    if value == 0:
        return bool(_ENTRANCE_MUST_FACE.search(flat))
    word = _spelled(float(value))
    if not word:
        return False
    spelled = r"[-\s]+".join(re.escape(p) for p in re.split(r"[- ]", word) if p)
    return bool(re.search(rf"\b{spelled}\s+degrees?\b", flat, re.I))


def states_as_share_word(text: str, field: str, value) -> bool:
    """Whether the line writes a percent field's value as a word.

    Happy Valley caps a driveway approach at "half the parcel frontage
    width": 50 percent, printed nowhere as 50. Narrow on purpose: only a
    ``percent`` field, and only a share in :data:`_SHARE_WORDS`.
    """
    kind = FIELDS[field].kind if field in FIELDS else None
    if kind != "percent" or isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    word = _SHARE_WORDS.get(float(value))
    return bool(word and word.search(text))


def quotes_the_number(
    text: str, value, *, spaced: bool = False, glued: bool = False
) -> bool:
    """Whether the cited text actually states the value's number.

    Deliberately generous: a code writes "7,500 sq ft" and "0.60" and "7.5
    ft", and a check that demanded one spelling would flag half the corpus.
    Non-numeric values — permission flags, enums, curves — are nothing this
    can check, so they pass. What it does catch is the citation that no
    longer points at its own sentence.

    Spelled numbers count too, where a unit follows them: half this corpus is
    prose rather than tables, and prose says "five feet".

    ``spaced`` repairs a letter-spaced OCR line before looking. Oregon City's
    Title 17 is a scan, and its ten-thousand square feet is stored as
    "1 0 , 000 squ are f eet" — a correct quote that no spelling of 10000
    appears in. Fifteen of its values read as misquoted for that reason alone,
    which is a check disagreeing with itself: the same flag that tells the
    readers to repair this document told this one to compare it raw.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return True
    hay = _dehyphenate(_in_feet(_decimalise(repair_text(text) if spaced else text)))
    if _states(hay, float(value)) or _says(hay, float(value), spaced=spaced):
        return True
    if glued and (
        _states(_unmarked(hay), float(value))
        or _states(_unmarked_by_notes(hay), float(value))
        or _states(_regrouped(hay), float(value))
    ):
        return True
    if value != 0:
        return False
    lowered = hay.lower()
    return any(word in lowered for word in _STATES_NONE) or any(
        pattern.search(hay) for pattern in _NO_STANDARD
    )


def _statuses(layer: Layer) -> list[Status]:
    out = [v.status for v in layer.defaults.values()]
    for zone in layer.zones.values():
        for value in zone.values.values():
            out.append(value.status)
            out.extend(v.status for v in value.variants)
        if zone.like is not None:
            out.append(zone.like.status)
    return out


def readiness_for(
    layer: Layer,
    *,
    store: ProvenanceStore,
    stale: int = 0,
    footnoted: Sequence[tuple[str, str]] = (),
    undefined: Sequence[tuple[str, str]] = (),
) -> Readiness:
    """Place one jurisdiction on the ladder."""
    statuses = _statuses(layer)
    verified = sum(1 for s in statuses if s is Status.verified)

    unfetched = tuple(sorted(p for p in layer.documents() if not store.exists(p)))
    # Declared on the book; a quote into a section cut from it reads the same type.
    spaced = derived((p for p, doc in layer.documents().items() if doc.spaced), store)
    glued = derived((p for p, doc in layer.documents().items() if doc.glued_markers), store)
    unquoted: list[tuple[str, str]] = []
    drawn: list[tuple[str, str]] = []
    no_evidence: list[tuple[str, str]] = []
    misquoted: list[tuple[str, str]] = []
    parts = list(_quoted_parts(layer))
    for zone_code, name, quote, number, is_drawn in parts:
        if is_drawn:
            # A number that is drawn and not written. It has no quote and it
            # never will, so it is not `unquoted` -- that rung means nobody has
            # sourced the number yet, and this one is sourced to a sheet and a
            # person. It is recorded rather than cleared, because it is the one
            # evidence form here a later reader cannot check without reopening
            # the drawing, and a ledger that stopped mentioning it would let
            # that fact go quiet.
            drawn.append((zone_code, name))
            continue
        if not quote:
            unquoted.append((zone_code, name))
            continue
        try:
            cited = store.quote(quote)
        except (ProvenanceError, KeyError, ValueError):
            # Whatever went wrong — document absent, line range past the end,
            # malformed reference — the reviewer's problem is the same: there
            # is nothing on screen to compare the number against.
            no_evidence.append((zone_code, name))
            continue
        doc_id = quote.split("#", 1)[0]
        states = quotes_the_number(
            cited, number, spaced=doc_id in spaced, glued=doc_id in glued
        ) or states_as_percent(cited, name, number) or states_as_share_word(
            cited, name, number
        ) or states_a_roof_rule(cited, name, number) or states_an_entrance_angle(
            cited, name, number
        ) or states_a_named_street_floor(cited, name, number)
        if not states or cites_a_different_unit(cited, name, number):
            misquoted.append((zone_code, name))

    if not parts:
        # Not `not layer.zones`: a zone may be declared and still hold nothing.
        # Johnson City is one zone block with a label, no standards under it
        # and no ordinance published to write any from. Every later rung asks a
        # question about a value, so with no values every one of them passes,
        # and the ladder called the emptiest jurisdiction in the corpus
        # finished. `parts` rather than `statuses` because a quarantined value
        # is still an encoded one -- it is why the rung above this exists.
        stage = "no_zones"
    elif not layer.code:
        stage = "no_source"
    elif unfetched:
        stage = "unfetched"
    elif unquoted:
        stage = "unquoted"
    elif no_evidence:
        stage = "no_evidence"
    elif misquoted:
        stage = "misquoted"
    elif undefined:
        stage = "undefined"
    elif footnoted:
        stage = "footnoted"
    elif verified < len(statuses):
        stage = "unsigned"
    elif stale:
        stage = "stale"
    else:
        stage = "ready"

    return Readiness(
        layer=layer.layer,
        label=layer.label,
        stage=stage,
        zones=len(layer.zones),
        values=len(statuses),
        verified=verified,
        unfetched=unfetched,
        unquoted=tuple(unquoted),
        drawn=tuple(drawn),
        no_evidence=tuple(no_evidence),
        misquoted=tuple(misquoted),
        undefined=tuple(undefined),
        footnoted=tuple(footnoted),
        stale=stale,
        doc=next(iter(layer.documents()), ""),
        eligible=bool(layer.eligible),
    )


def readiness(
    trusted: Trusted,
    store: ProvenanceStore,
    *,
    footnoted: dict[str, list[tuple[str, str]]] | None = None,
    undefined: dict[str, tuple[tuple[str, str], ...]] | None = None,
) -> list[Readiness]:
    """Every jurisdiction, worst rung first.

    Ties break on how much is already verified, descending — among cities at the
    same rung, the one closest to done is the cheapest to finish, and finishing
    one jurisdiction is worth more than advancing three, because a half-encoded
    city screens no lots at all.
    """
    stale_by_layer: dict[str, int] = {}
    for s in trusted.stale:
        stale_by_layer[s.layer] = stale_by_layer.get(s.layer, 0) + 1

    # Computed once for the whole corpus: the join reads every stored document
    # to find its footnotes, which is cheap once and silly per jurisdiction.
    # Injectable because it is the one input that does not come from the store
    # this function was handed -- a caller working against a different corpus
    # has to be able to say so, or it reads the real one behind their back.
    footnoted_by_layer: dict[str, list[tuple[str, str]]] = {}
    if footnoted is None:
        for row in qualified():
            if row.blocking:
                footnoted_by_layer.setdefault(row.layer, []).append((row.zone, row.field))
    else:
        footnoted_by_layer = footnoted

    # Same argument, same injection: the vocabulary gate reads every stored
    # definitions chapter, which is cheap once and wrong to do behind the back
    # of a caller working against a corpus of their own.
    undefined_by_layer = blocked(gaps(store=store)) if undefined is None else undefined

    out = [
        readiness_for(
            layer,
            store=store,
            stale=stale_by_layer.get(layer_id, 0),
            footnoted=footnoted_by_layer.get(layer_id, ()),
            undefined=undefined_by_layer.get(layer_id, ()),
        )
        for layer_id, layer in trusted.layers.items()
    ]
    out.sort(key=lambda r: (r.rung, -r.pct_verified, r.layer))
    return out


def by_stage(reports: Iterable[Readiness]) -> dict[str, int]:
    """How many jurisdictions sit on each rung, in ladder order."""
    counts = {stage: 0 for stage in STAGES}
    for r in reports:
        counts[r.stage] += 1
    return {k: v for k, v in counts.items() if v}


__all__ = [
    "ACTION",
    "STAGES",
    "Readiness",
    "by_stage",
    "readiness",
    "readiness_for",
]
