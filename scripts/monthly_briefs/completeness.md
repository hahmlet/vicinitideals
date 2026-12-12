completeness-{SLUG} -- "do we have everything?" for {PLACE} (FOLLOWUPS 217 tier 2, monthly)

Steph's worry, in Steph's own words: "Is there an overlay somewhere we haven't read? Have we
made all the cross references within code we can? Have we found all the locations of defined
words?" Answer those three for {SCOPE}.

Where things are: rules `{RULES}`; stored code text {STORE}; state rules
`flats/provenance/docs/or/*.txt`. Existing ledgers to start from (run them, do not rebuild
them): `uv run python -m flats.encode.crossrefs` (writes data/flats/crossrefs.csv: sections
our documents point at that no held document answers), `uv run python -m flats.encode.uncited`
(measured lines no value quotes), `flats/encode/definitions.py` / `glossary.py` / `words.py`
(who defines what). Report only what these MISS or what is still open in them for
{PLACE} -- do not re-list what they already show as handled. Last month's report for this
place, if the coordinator kept one, is not here: judge from the repo as it stands.

A. Overlays / special districts / plan districts. List every overlay, plan district, special
   area, natural-resource or hazard zone the stored code for {PLACE} names (grep the chapter
   titles and "overlay", "district", "plan district", "subarea", "special", "combining").
   For each: is it encoded or deliberately ruled out in the config (cite path#line), or not
   handled at all? For "not handled": does it touch residential land where a 4-unit attached
   townhouse building could go, and could it make a GREEN wrong (stricter standard) -- yes /
   no / can't tell, with the sentence quoted.
B. Cross-references. For every "see Section X", "subject to", "as provided in", "except as"
   inside the passages our values cite (within ~12 lines of a cited line): is the target held
   and read? List each unfollowed one that could change a number for the building, its
   target, and whether we hold the target document.
C. Defined words. For each word the code defines AND our values depend on (corner lot,
   through lot, lot width, lot depth, front lot line, yard, setback, height, grade, story,
   townhouse/attached, middle housing, floor area, lot coverage, driveway, alley, street,
   frontage, accessory, flag lot -- plus any others you see in cited lines): where is the
   definition (path#line), and is there a SECOND definition elsewhere in the code (a chapter
   glossary, a district's own "for the purposes of this section" sentence, a table note) we
   have not captured? Whole-document grep, shown.

Rank every finding by whether it could make a GREEN wrong. Each finding: one line, the
evidence (path#Lnn or exact quote), and the question it leaves. Do not edit anything; no
rulings. If the cap stops you, finish A, then B, then C, and say what is left.
