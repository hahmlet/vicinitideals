"""The two notes printed on the cell that permits this building, and why
neither of them could be seen.

Table 315-1 of the Clackamas ZDO is the use table for the whole chapter, and
the Quadplexes row reads ``P7,8`` in all nine districts this layer holds:
permitted, subject to note 7 and note 8. Both notes were invisible, for two
unrelated reasons that happened to compound.

*The block headed one level too deep.* Note 1 of that table ends "subject to
the following criteria:" and its criteria restart at 1. The census reads a run
by its numbering, so it took the inner list -- four sub-criteria -- for notes 1
to 4 and ended the block there, eleven notes short of note 7. Reading a
sub-list as the list is not a near miss; it is four bodies that answer nothing
and eleven that were never captured at all.

*The cell that would not admit to being one.* An HTML table puts every cell on
its own line, so the row arrives as the four characters ``P7,8``. The marker
reader asks an ungapped line to carry more than one permission code before it
believes the line is a table row, because a lone "P1" in running prose is a
design element and not a permission -- and that rule, correct where it came
from, refuses every marker in a table extracted one cell per line.

Between them: the permission itself, in nine districts, governed by a pair of
notes nobody had read, and the census reporting the block reconciled because
neither the markers nor the bodies existed to disagree.
"""

from __future__ import annotations

import pytest

from flats.encode.dispositions import notes as dispositions
from flats.encode.footnotes import census
from flats.provenance.store import ProvenanceStore

pytestmark = pytest.mark.unit

CLACKAMAS = "or/clackamas/_unincorporated"
ZDO = f"{CLACKAMAS}/zdo.315.txt"


@pytest.fixture(scope="module")
def store() -> ProvenanceStore:
    return ProvenanceStore()


# --- a note's own criteria are more of the note --------------------------


def test_a_colon_and_a_restart_are_a_sub_list_not_a_new_block() -> None:
    text = "\n".join(
        [
            "Quadplexes",
            "P3",
            "",
            "1 The limited use is permitted subject to the following criteria:",
            "",
            "1 The use shall be allowed only in a development meeting the density.",
            "",
            "2 No outdoor storage of materials shall be allowed.",
            "",
            "2 The use shall be developed in conjunction with a primary use.",
            "",
            "3 The development of a quadplex is subject to Section 845.",
        ]
    )
    seen = census(text, doc="d.txt")
    assert [b.mark for b in seen.bodies] == ["1", "2", "3"]
    # The criteria are carried as part of note 1 rather than dropped.
    assert "No outdoor storage" in seen.bodies[0].text
    assert seen.bodies[2].text.startswith("The development of a quadplex")


def test_the_sub_list_gets_first_refusal_when_both_lists_want_the_number() -> None:
    """The hard case, and the reason the rule is not simply "a lower number
    ends the sub-list". After note 1's sub-item 1, a line marked 2 is equally
    consistent with sub-item 2 and with note 2. The sub-list takes it, because
    it is the one continuing by exactly one; the outer list gets it back at the
    first mark that falls BELOW the sub-list's highest."""
    text = "\n".join(
        [
            "Quadplexes",
            "P2",
            "",
            "1 The limited use is permitted subject to the following criteria:",
            "",
            "1 The use shall meet the minimum density.",
            "",
            "2 The floor area shall not exceed 15 percent.",
            "",
            "3 No outdoor storage shall be allowed.",
            "",
            "4 The use shall produce no odor, smoke or glare.",
            "",
            "2 The use shall be developed in conjunction with a primary use.",
            "",
            "3 The development of a quadplex is subject to Section 845.",
        ]
    )
    seen = census(text, doc="d.txt")
    assert [b.mark for b in seen.bodies] == ["1", "2", "3"]
    assert "15 percent" in seen.bodies[0].text
    assert seen.bodies[1].text.startswith("The use shall be developed in conjunction")


def test_a_short_sub_list_hands_back_at_the_number_the_outer_list_wants() -> None:
    """Note 3's criteria run 1, 2 and stop, and note 4 follows. Four is above
    the sub-list's highest, so "falls back" alone would miss it -- what settles
    it is that 4 is precisely the mark the outer list is waiting for."""
    text = "\n".join(
        [
            "Quadplexes",
            "P4",
            "",
            "1 The first note.",
            "",
            "2 The second note.",
            "",
            "3 The third note, subject to the following criteria:",
            "",
            "1 The use shall meet the minimum density.",
            "",
            "2 No outdoor storage shall be allowed.",
            "",
            "4 The fourth note.",
        ]
    )
    seen = census(text, doc="d.txt")
    assert [b.mark for b in seen.bodies] == ["1", "2", "3", "4"]
    assert seen.bodies[3].text == "The fourth note."


def test_without_the_colon_a_restart_still_ends_the_block() -> None:
    """The guard that keeps this from merging two tables' notes into one. A
    restart is the next table's note 1 unless the note above it said it was
    about to list its own criteria."""
    text = "\n".join(
        [
            "Quadplexes",
            "P2",
            "",
            "1 The first note.",
            "",
            "2 The second note.",
            "",
            "3 The third note.",
            "",
            "1 The next table's first note.",
        ]
    )
    seen = census(text, doc="d.txt")
    assert len(seen.blocks) == 1
    assert [b.mark for b in seen.blocks[0].bodies] == ["1", "2", "3"]


# --- one cell on a line of its own ---------------------------------------


def test_a_lone_cell_carrying_two_notes_is_a_row() -> None:
    """"P7,8" is four characters and no room for doubt: prose does not consist
    of a permission code, and no row is called P7,8."""
    text = "\n".join(
        [
            "Quadplexes",
            "P2,3",
            "",
            "1 A note about something else.",
            "",
            "2 Each lot of record may be developed with only one dwelling type.",
            "",
            "3 The development of a quadplex is subject to Section 845.",
        ]
    )
    seen = census(text, doc="d.txt")
    assert sorted({m.mark for m in seen.markers}) == ["2", "3"]
    assert seen.unbodied == ()


def test_a_lone_cell_with_one_note_stands_only_where_a_note_answers_it() -> None:
    """Fairview numbers its menu of design options P1 through P8, one per line,
    and a bare "P1" cannot be told from a permission with note 1 on it. So the
    single-mark form is provisional: it is a marker where a note in the region
    defines it, and nothing where none does. Read as certain either way it
    invents forty-three orphans in two documents that print no notes at all, or
    loses a hundred real markers in the documents that do."""
    answered = "\n".join(
        [
            "Quadplexes",
            "P1",
            "",
            "1 The development is subject to Section 845.",
            "",
            "2 A second note.",
            "",
            "3 A third note.",
        ]
    )
    assert [m.mark for m in census(answered, doc="d.txt").markers] == ["1"]

    menu = "\n".join(
        [
            "Table 19.65.090(B)(2) - Menu of Options",
            "No.",
            "Design Option",
            "P1",
            "Additional Plaza Area. Provide an outdoor plaza abutting a sidewalk.",
            "P2",
            "Outdoor Recreation Area. Provide 800 square feet of common area.",
        ]
    )
    got = census(menu, doc="d.txt")
    assert got.markers == ()
    assert got.reconciled


# --- what the document behind the layer says now -------------------------


def test_the_use_table_block_reaches_the_notes_on_the_cell(store: ProvenanceStore) -> None:
    got = census(store.load(ZDO).text, layer=CLACKAMAS, doc=ZDO)
    first = got.blocks[0]
    assert first.head == 1064
    # Twenty-three when a block was capped at eighty lines from its head:
    # note 23 carries five lettered criteria of its own and spent what was
    # left. See test_block_limit.py. Thirty until Ord. ZDO-293 (2026-09-08)
    # added two and renumbered the quadplex cell's notes 7 and 8 to 8 and 9.
    assert [b.mark for b in first.bodies] == [str(n) for n in range(1, 33)]
    eight, nine = (b for b in first.bodies if b.mark in ("8", "9"))
    assert "each lot of record may be developed with only one" in eight.text
    assert nine.text.startswith("The development of a triplex, quadplex, townhouse")


def test_and_the_cell_that_points_at_them_is_read_as_a_row(store: ProvenanceStore) -> None:
    got = census(store.load(ZDO).text, layer=CLACKAMAS, doc=ZDO)
    on_the_cell = {m.mark for m in got.markers if m.line in (296, 297)}
    assert on_the_cell == {"8", "9"}


def test_every_note_in_this_layer_is_ruled_and_none_of_them_blocks(qualified_rows) -> None:
    """Three hundred, and fifty-five of them left unread deliberately. The
    count is the point: the layer reported clean at
    zero, at fifty-seven, at seventy-seven, at eighty-four, at eighty-nine, at
    ninety-six, at a hundred and forty-four, at two hundred and fifteen and
    now at three hundred, and only the last of those is because it is. The
    fifth block is Table 1012-1, Bonus Density, which announces itself with
    nothing but a weld.

    Three of the blocks arrived with ZDO 1015 on 2026-08-27, when this layer
    was read for parking. Five of the seven govern the encoded number, because
    the whole notes block under a table governs and not the cell -- only two
    are about a quadplex at all. The other two blocks are Table 1015-1's unit
    and the rural bicycle discount, and they are ruled for the reason every
    note here is ruled: a layer that reports clean because nobody looked reads
    exactly like a layer that is clean.

    The last two arrived with ZDO 316 on 2026-09-08, when the rural half of the
    county was read: Table 316-1's thirty-five use-table notes, which govern
    all five rural refusals, and Table 316-2's thirteen dimensional ones, which
    govern nothing at all. Eight of the forty-eight needed no reason written
    for them -- the county repeats sentences about towers, recyclable drop-off
    sites, temporary signs and utility cabinets verbatim between chapters, and
    a ruling here is a statement about a sentence, so the digests written for
    Section 315 answered them where they stand.

    Table 316-2's thirteen are the interesting ones, because nothing cites the
    lines they sit on and the blocking check would never have looked at them.
    Ruling them on "it qualifies nothing we hold" would have been a reason
    about our corpus, and one that expires the day somebody encodes a
    dimension in these districts. They are ruled on what they say instead:
    another application path, another building, a rule about creating lots
    rather than building on one, or a relaxation.

    The last three blocks arrived with ZDO 510 later the same day, when the
    commercial half of the county was read, and they are where this test stops
    asserting that nothing is unread. Table 510-1's forty-four notes govern
    the three refusals encoded from it and are all ruled -- thirty-six here,
    eight already answered because the county prints the same sentences under
    Table 315-1. Tables 510-2 and 510-3 are captured and their twenty-seven
    notes are left UNREAD on purpose, which is a different claim from nobody
    having looked and is why the assertion below names their lines.

    Nothing is encoded from either table, so neither block governs a value,
    and eleven of the twenty-seven are live site conditions on a setback or a
    height: "If the rear lot line abuts a residential zoning district, the
    minimum shall be 15 feet." Dismissing those today buys nothing and would be
    an amnesty collected by whoever encodes a dimension in these districts
    tomorrow, because a dismissed note does not block and an unread one does.
    Leaving them unread is the register working, not a gap in it.

    Eighty-five more arrived on 2026-09-20 with six chapters fetched to rule
    the September map's zone codes -- 401 (EFU), 406 (TBR), 511 (VCS), 513
    (RTC and RC), 602 (BP, LI and GI) and 604 (RI), every one a use-gate
    refusal. Fifty-seven are ruled: the use-table notes, all on nonresidential
    rows, on the one reason that fits them all; note 2 of Table 513-1, which
    is quoted with the RC refusal because it narrows the only dwelling row
    that table has; and five numbered paragraphs of 401.05 the extractor takes
    for notes. The other twenty-eight are the dimensional tables -- 513-2,
    513-3, 602-2 and 604-2 -- left unread for exactly the reason Tables 510-2
    and 510-3 are: nothing is encoded from them, and most are live site
    conditions on a setback or a height -- what the lot line abuts.

    Fourteen more, net, on 2026-09-27, when Ord. ZDO-293 (in force
    2026-09-08) was re-read: the notes the ordinance added (child care,
    Section 849, design standards), and ten in 510, 511, 513 and 602 the
    census had never seen because the county welds the bracket to the first
    word ("[14]A congregate"); less five paragraphs of 401.05 the rewritten
    chapter no longer prints like notes. One of the ten, 513's note 8, sits
    in a dimensional table and joins the unread.

    Twenty-five left the unread on 2026-10-08 (FOLLOWUPS 52): Table 510-2's
    notes, ruled when SCMU and PMU1-3 were encoded from it as refusals and the
    table started governing values. Table 510-3's two stay unread.
    """
    ruled = list(dispositions(CLACKAMAS))
    # 314 -> 318 on 2026-11-10 (flats/fg4-fixes): ZDO 1001's Table 1001-1, stored for the
    # R/VR 1009 exemption, brings four notes, all ruled (dismissed).
    # 318 -> 378 on 2026-11-29 (rel15 pack): FOLLOWUPS 229 stored the Roadway
    # Standards drawings C110, C130 and C140 (38 notes; C110's 10 ruled, 23 of
    # C130's and C140's left unread) and cm-transit-zdo stored ZDO 706 and 709
    # (22 notes, all unread). None governs an encoded value (the blocking
    # check below); the 45 unread were pinned below as NOT YET RULED, a reading
    # job handed to the coordinator, not unread on purpose.
    # 2026-11-30 (rel15-notes): the 45 ruled. 38 are decided in the register
    # (C130 and C140 all 23; ZDO 706's Table 706-1, 706-2, 706-7 and 706-8
    # notes; Table 709-1 notes 3 and 4). Seven stay UNREAD ON PURPOSE, pinned
    # below with the others: the five notes on ZDO 706's disturbance-area
    # Tables 706-3 to 706-5 and Table 709-1 notes 1 and 2, which set the
    # corridor's width -- live conditions on numbers nothing encodes.
    # 2026-11-30 (clack-709-nhd): Table 709-1 notes 1 and 2 read and dismissed
    # once FOLLOWUPS 236 held the table's 200 ft; five stay unread on purpose.
    # 378 -> 402 on 2026-12-23 (clackamas-notes-350b): FOLLOWUPS 350 stored
    # Roadway Standards Drawing R100 (9 notes), the Entrance Permit Matrix (4)
    # and a LUBA opinion whose margin line numbers read as notes (11). Twenty
    # ruled, four unread on purpose and pinned below.
    assert len(ruled) == 402
    unread = sorted((n.doc.rsplit("/", 1)[-1], n.line) for n in ruled if n.state == "unread")
    # Every unread note in this layer is in a dimensional table of a district
    # that refuses the building -- Tables 510-2 and 510-3 of ZDO 510, 513-2
    # and 513-3 of ZDO 513, 602-2 of ZDO 602, 604-2 of ZDO 604 -- and every
    # one of them is unread on purpose. Pinned by document and line rather
    # than by count so that a note going unread ANYWHERE ELSE is a failure,
    # which is the property the old `not unread` assertion had and a bare
    # number would lose.
    assert unread == (
        # 1606/1608 until 2026-11-09, when the county repaired Table 510-2's header (SCMU added,
        # one line above both notes; FOLLOWUPS 166).
        [("510.05.txt", n) for n in (1607, 1609)]
        + [("513.04.txt", n) for n in (313, 318, 321, 323, 325, 327, 329, 331)]
        + [("513.04.txt", n) for n in (346, 349, 352, 355, 357, 359, 361, 363)]
        + [("602.05.txt", n) for n in (415, 418, 420, 422, 424, 426, 430)]
        + [("604.04.txt", n) for n in (177, 180, 187, 189, 191, 193)]
        # Unread on purpose since 2026-11-30 (rel15-notes; see the count above):
        # ZDO 706's maximum disturbance area tables. Table 709-1's notes 1 and 2
        # (zdo.709.txt#L36, #L38) were pinned here too until the same day, when
        # FOLLOWUPS 236 held the table's 200 ft on the federal stream flags and
        # both were read (clack-709-nhd): dismissed, neither widens past 200 ft.
        # zdo.706.txt L543, L545, L554, L573, L575 until 2026-12-06, when the county
        # cut put Table 706-3 to 706-5 in 706/706.10.txt; the same five notes, each
        # opening the same words, split a sentence to a line (rel17 suite fix).
        + [("706.10.txt", n) for n in (18, 21, 30, 50, 53)]
        # Unread on purpose since 2026-12-23: R100's notes 4, 8 and 9 are live
        # conditions on a drive's ground if R100 reaches a fourplex, and wait on
        # Steph's answer about that; the opinion's L66 is a margin number with no
        # words, and a ruling on no words would dismiss any note that extracts empty.
        + [("luba.97-040.tylka-structure.txt", 66)]
        + [("roadway.r100.txt", n) for n in (70, 78, 80)]
    )
    rows = [r for r in qualified_rows() if r.layer == CLACKAMAS]
    # 74 until 2026-09-08, when Table 315-4's four districts were encoded and
    # every value in them fell under that table's sixteen notes. Asserted as a
    # floor rather than an equality from here: what this line is for is a
    # governed value quietly becoming an ungoverned one, and the count rises
    # whenever anybody encodes anything. The note census above stays exact,
    # because that one is a claim about how much of the chapter has been read.
    assert len(rows) >= 107
    assert not any(r.blocking for r in rows)


def test_and_still_not_one_encoded_number_moved() -> None:
    """Thirty-six more notes read than yesterday, and every one of them is
    about another use, another district's table, or a rule this building
    already satisfies. The two on the cell are the one-primary-building rule --
    which bars combining dwelling types, and this is one type -- and the
    pointer to Section 845, which this layer already reads."""
    from flats.rules.loader import load_rules
    from flats.rules.resolver import RuleSet

    rules = RuleSet(load_rules())
    for zone in ("R5", "R7", "R8.5", "R10", "R15", "R20", "R30", "VR57", "VR45"):
        got = rules.resolve(CLACKAMAS, zone)
        assert got.values["max_height_ft"].value == 35, zone
        assert got.values["quadplex_allowed"].value is True, zone
        assert got.values["min_lot_sqft"].value == 7000, zone
