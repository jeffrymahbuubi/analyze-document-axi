"""Reference entries and the lookup of a citation (design rule Q), on invented entries only."""

import pytest

from analyze_document_axi.contracts import Block, CliError, ReferenceStart
from analyze_document_axi.refs import Entry, entries, find_entries, parse_citation
from helpers import make_block, make_reference_block


def _start(line: int, entry: int, label: str | None = None) -> ReferenceStart:
    return {"line": line, "entry": entry, "label": label}


def _listed(*texts: str, labels: bool = False) -> list[Entry]:
    """One entry per text, each in a block of its own (a label is the entry's number)."""
    blocks: list[Block] = [
        make_reference_block(
            1 + i // 20,
            i % 20,
            text,
            entry=i + 1,
            starts=[_start(0, i + 1, str(i + 1) if labels else None)],
        )
        for i, text in enumerate(texts)
    ]
    return entries(blocks)


def _numbers(found: list[Entry]) -> list[int]:
    return [e.number for e in found]


# --- Q1: entries -------------------------------------------------------------------------------


def test_one_block_one_entry() -> None:
    block = make_reference_block(
        4, 2, "Anna Example. 2020.\nA made-up title.", entry=1, starts=[_start(0, 1)]
    )
    [entry] = entries([block])
    assert entry == Entry(
        1, None, "Anna Example. 2020. A made-up title.", entry.joined, 4, block["id"]
    )


def test_entry_over_two_blocks_starts_in_the_first() -> None:
    one = make_reference_block(2, 0, "Anna Example. 2020.", entry=3, starts=[_start(0, 3)])
    two = make_reference_block(2, 1, "A made-up title\nof four\nshort\nlines.", entry=3)
    [entry] = entries([one, two])
    assert entry.text == "Anna Example. 2020. A made-up title of four short lines."
    assert (entry.page, entry.block) == (2, one["id"])


def test_entry_over_three_blocks_and_a_page_break() -> None:
    one = make_reference_block(2, 5, "Anna Example. 2020.", entry=7, starts=[_start(0, 7)])
    two = make_reference_block(2, 6, "A title that goes on", entry=7)
    three = make_reference_block(3, 0, "and ends here.", entry=7)
    after = make_reference_block(3, 1, "Bodo Sample. 2021.", entry=8, starts=[_start(0, 8)])
    found = entries([one, two, three, after])
    assert _numbers(found) == [7, 8]
    assert found[0].text == "Anna Example. 2020. A title that goes on and ends here."
    assert (found[0].page, found[0].block) == (2, one["id"])
    assert (found[1].page, found[1].block) == (3, after["id"])


def test_two_entries_in_one_block() -> None:
    block = make_reference_block(
        5,
        0,
        "[10] Anna Example. 2020.\nA first title.\n[11] Bodo Sample. 2021.\nA second title.",
        entry=10,
        starts=[_start(0, 10, "10"), _start(2, 11, "11")],
    )
    first, second = entries([block])
    assert (first.number, first.label, second.number, second.label) == (10, "10", 11, "11")
    assert first.text == "[10] Anna Example. 2020. A first title."
    assert second.text == "[11] Bodo Sample. 2021. A second title."
    assert first.block == second.block == block["id"]


def test_lines_before_the_first_start_continue_the_entry_of_the_block() -> None:
    one = make_reference_block(2, 0, "[1] Anna Example.", entry=1, starts=[_start(0, 1, "1")])
    two = make_reference_block(
        2,
        1,
        "2020. A title.\n[2] Bodo Sample. 2021.",
        entry=1,
        starts=[_start(1, 2, "2")],
    )
    first, second = entries([one, two])
    assert first.text == "[1] Anna Example. 2020. A title."
    assert second.text == "[2] Bodo Sample. 2021."
    assert second.block == two["id"]


def test_blocks_of_other_kinds_are_no_entries() -> None:
    blocks = [
        make_block(1, 0, "References", kind="heading"),
        make_block(1, 1, "A paragraph.", kind="text"),
        make_reference_block(1, 2, "Anna Example. 2020.", entry=1, starts=[_start(0, 1)]),
        make_block(1, 3, "A caption", kind="caption"),
    ]
    assert _numbers(entries(blocks)) == [1]
    assert entries([blocks[0], blocks[1]]) == []


def test_text_collapses_white_space_and_joined_drops_line_end_hyphens() -> None:
    block = make_reference_block(
        1,
        0,
        "Bow-\nman  and   Nan-\ngia. 2017. An  entail-\nment study of Foo-Bar.",
        entry=1,
        starts=[_start(0, 1)],
    )
    [entry] = entries([block])
    assert entry.text == "Bow- man and Nan- gia. 2017. An entail- ment study of Foo-Bar."
    assert entry.joined == "Bowman and Nangia. 2017. An entailment study of Foo-Bar."


# --- Q2: label or author --------------------------------------------------------------------------


@pytest.mark.parametrize("typed", ["12", "[12]", "( [12] )", "012"])
def test_digits_are_a_label_query(typed: str) -> None:
    assert parse_citation(typed).by == "label"


def test_a_bracketed_word_without_white_space_is_a_label_query() -> None:
    asked = parse_citation("[Knu84]")
    assert (asked.by, asked.q) == ("label", "Knu84")


def test_label_lookup_finds_the_entry_with_that_label() -> None:
    found = _listed("[1] A. 2020.", "[2] B. 2021.", "[3] C. 2022.", labels=True)
    by, rows = find_entries(found, "[2]")
    assert (by, _numbers(rows)) == ("label", [2])
    assert find_entries(found, "2")[1] == rows
    assert find_entries(found, "[7]") == ("label", [])


def test_label_lookup_ignores_case_and_accents() -> None:
    block = make_reference_block(
        1, 0, "[Märq84] Anna Example. 1984.", entry=1, starts=[_start(0, 1, "Märq84")]
    )
    assert _numbers(find_entries(entries([block]), "[marq84]")[1]) == [1]


def test_a_label_query_on_unlabelled_entries_finds_nothing() -> None:
    found = _listed("Anna Example. 2020.", "Bodo Sample. 2021.")
    assert find_entries(found, "2") == ("label", [])


@pytest.mark.parametrize("typed", ["see below", "[see below]", "lower case only 2020", "", "  "])
def test_a_citation_without_label_or_name_is_a_usage_error(typed: str) -> None:
    with pytest.raises(CliError) as caught:
        find_entries(_listed("Anna Example. 2020."), typed)
    assert caught.value.code == 2
    assert caught.value.message == f"cannot read a citation from {typed!r}"
    assert caught.value.help == [
        "Give a label such as `[12]` or an author with a year such as `(Author, 2020)`"
    ]


# --- Q3: names and year ---------------------------------------------------------------------------


def test_names_are_the_capitalised_words_except_the_stop_words() -> None:
    asked = parse_citation("(See Lewis et al., 2019)")
    assert (asked.by, asked.names, asked.year, asked.letter) == (
        "author-year",
        ("Lewis",),
        "2019",
        "",
    )
    two = parse_citation("Dolan and Brockett (2005)")
    assert (two.names, two.year) == (("Dolan", "Brockett"), "2005")


def test_the_year_is_the_last_four_digit_number_with_its_letter() -> None:
    asked = parse_citation("Lo 2023b")
    assert (asked.year, asked.letter) == ("2023", "b")
    assert parse_citation("Lo 1999, 2023a").year == "2023"
    assert parse_citation("Lo 1499").year is None
    assert parse_citation("Lo 2100").year is None


def test_a_number_inside_a_longer_number_is_no_year() -> None:
    assert parse_citation("Smith 12019").year is None
    assert parse_citation("Smith 20195").year is None
    assert parse_citation("Smith 2019").year == "2019"


def test_a_lower_case_word_is_no_name() -> None:
    assert parse_citation("Lewis and others 2019").names == ("Lewis",)
    with pytest.raises(CliError):
        parse_citation("lewis 2019")


def test_a_name_may_hold_accents_hyphens_and_apostrophes() -> None:
    assert parse_citation("Màrquez, O\u2019Neil and Martin-Löf 2001").names == (
        "Màrquez",
        "O\u2019Neil",
        "Martin-Löf",
    )


# --- Q4 to Q6: matching ---------------------------------------------------------------------------

LEWIS = "Mike Lewis, Yinhan Liu, Naman Goyal. 2019. A made-up model for text. arXiv preprint 2019."
DEVLIN = "Jacob Devlin, Ming-Wei Chang. 2019. A made-up encoder. In Proceedings of a Venue."


def test_author_and_year_in_parentheses() -> None:
    found = _listed("Anna Example. 2018. Other.", LEWIS, DEVLIN)
    by, rows = find_entries(found, "(Lewis et al., 2019)")
    assert (by, _numbers(rows)) == ("author-year", [2])


def test_author_and_year_as_separate_words() -> None:
    found = _listed(LEWIS, DEVLIN)
    assert _numbers(find_entries(found, "Devlin 2019")[1]) == [2]


def test_the_year_must_match() -> None:
    found = _listed(LEWIS)
    assert find_entries(found, "Lewis 2018") == ("author-year", [])
    # "20190" holds no year, so only the name counts
    assert _numbers(find_entries(found, "Lewis 20190")[1]) == [1]


def test_without_a_year_the_name_alone_matches() -> None:
    found = _listed(LEWIS, DEVLIN)
    assert _numbers(find_entries(found, "Devlin")[1]) == [2]


def test_the_year_is_not_part_of_a_longer_number_in_the_entry() -> None:
    found = _listed("Anna Example. Report 120190. A title.", "Bodo Example. 2019xy. A title.")
    assert find_entries(found, "Example 2019") == ("author-year", [])


def test_given_name_equal_to_a_surname_loses_to_the_surname() -> None:
    found = _listed(
        "Yang Liu and Mirella Lapata. 2019. Text summarization with a made-up encoder.",
        "Zhilin Yang, Zihang Dai, Yiming Yang. 2019. A made-up network. Yang.",
        "Anna Example. 2019. No such name.",
    )
    assert _numbers(find_entries(found, "Yang et al. 2019")[1]) == [2]


def test_given_name_hits_when_no_surname_does() -> None:
    found = _listed("Yang Liu and Mirella Lapata. 2019. A title.", "Anna Example. 2019. Other.")
    assert _numbers(find_entries(found, "Yang 2019")[1]) == [1]


def test_two_authors() -> None:
    found = _listed(
        "William B Dolan and Chris Brockett. 2005. Automatically constructing a corpus.",
        "Chris Brockett and Anna Other. 2005. Another title.",
    )
    assert _numbers(find_entries(found, "Dolan and Brockett (2005)")[1]) == [1]


def test_two_entries_fit_and_come_in_document_order() -> None:
    found = _listed(
        "Yinhan Liu, Myle Ott. 2019. A made-up model.",
        "Anna Example. 2019. Other.",
        "Zhuang Liu, Anna Example. 2019. Another made-up model.",
        "Liu Zhuang. 2019. Given-name case.",
    )
    by, rows = find_entries(found, "Liu et al. 2019")
    assert (by, _numbers(rows)) == ("author-year", [1, 3])


def test_year_with_a_letter_matches_only_that_letter() -> None:
    found = _listed(
        "Kai Lo. 2023a. A first made-up paper.",
        "Kai Lo. 2023b. A second made-up paper.",
        "Kai Lo. 2023. A third made-up paper.",
    )
    assert _numbers(find_entries(found, "Lo 2023b")[1]) == [2]
    assert _numbers(find_entries(found, "Lo 2023a")[1]) == [1]
    # a year without a letter matches the year with and without a letter
    assert _numbers(find_entries(found, "Lo 2023")[1]) == [1, 2, 3]


def test_a_name_split_at_a_line_end_matches() -> None:
    block = make_reference_block(
        1,
        0,
        "Adina Williams, Nikita Nan-\ngia, and Samuel R. Bow-\nman. 2017. A made-up corpus.",
        entry=1,
        starts=[_start(0, 1)],
    )
    found = entries([block])
    assert _numbers(find_entries(found, "Williams, Nangia and Bowman 2017")[1]) == [1]
    assert _numbers(find_entries(found, "Williams et al. 2017")[1]) == [1]


def test_a_first_name_split_at_a_line_end_matches() -> None:
    split = "Samuel R Bow- man and Anna Sample. 2017. A made-up corpus."
    given = "Bowman Example. 2017. Another made-up title."
    found = _listed(given, split)
    assert _numbers(find_entries(found, "Bowman et al. 2017")[1]) == [2]


@pytest.mark.parametrize("typed", ["[]", "[ ]", "()"])
def test_empty_brackets_are_a_usage_error(typed: str) -> None:
    with pytest.raises(CliError) as caught:
        parse_citation(typed)
    assert caught.value.code == 2


def test_case_and_accents_do_not_matter() -> None:
    found = _listed("Lluís Màrquez, Anna Example. 2008. A made-up task.")
    assert _numbers(find_entries(found, "Marquez 2008")[1]) == [1]
    assert _numbers(find_entries(found, "MÀRQUEZ and Example 2008")[1]) == [1]
    assert find_entries(found, "MÀRQUEZ and Other 2008") == ("author-year", [])


def test_a_name_matches_whole_words_only() -> None:
    found = _listed("Anna Liuzzi. 2019. A title.", "Bodo Sample Liu. 2019. Other.")
    assert _numbers(find_entries(found, "Liu 2019")[1]) == [2]


def test_the_first_name_must_be_in_the_leading_part() -> None:
    found = _listed("Anna Example. 2019. A title by Lewis on Lewis.")
    assert find_entries(found, "Lewis 2019") == ("author-year", [])
    assert _numbers(find_entries(found, "Example and Lewis 2019")[1]) == [1]


def test_the_leading_part_ends_at_a_comma_and_or_ampersand_or_sentence_end() -> None:
    found = _listed(
        "Lewis M. 2019. A title.",
        "Anna Example & Lewis. 2019. A title.",
        "Anna Example and Lewis. 2019. A title.",
        "Anna Example, Lewis. 2019. A title.",
    )
    assert _numbers(find_entries(found, "Example 2019")[1]) == [2, 3, 4]
    assert _numbers(find_entries(found, "Lewis 2019")[1]) == [1]


def test_no_entries_is_no_match() -> None:
    assert find_entries([], "Lewis 2019") == ("author-year", [])
    assert find_entries([], "[1]") == ("label", [])
