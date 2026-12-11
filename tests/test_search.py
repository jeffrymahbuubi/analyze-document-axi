"""Search core on hand-built blocks (invented data only)."""

from collections.abc import Collection, Sequence

import pytest

from analyze_document_axi.contracts import Block, BlockKind, CliError
from analyze_document_axi.search import (
    SEARCH_KINDS,
    SNIPPET_MAX,
    Found,
    Hit,
    fold,
    parse_terms,
    ranked,
    search_blocks,
)
from helpers import make_block, make_table_block


def find(
    blocks: Sequence[Block],
    *words: str,
    exact: bool = False,
    kinds: Collection[str] = SEARCH_KINDS,
    span: tuple[int, int] | None = None,
) -> Found:
    return search_blocks(blocks, parse_terms(words), exact=exact, kinds=kinds, span=span)


def ids(found: Found) -> list[int]:
    return [hit.index for hit in found.hits]


def para(text: str, order: int = 0, kind: BlockKind = "text") -> Block:
    return make_block(1, order, text, kind=kind)


# --- S1 terms ------------------------------------------------------------------------------------


def test_terms_collapse_white_space_and_strip() -> None:
    (term,) = parse_terms(["  Learning \n\t rate  "])
    assert term.text == "Learning rate"
    assert term.folded == "learning rate"


def test_blank_and_repeated_terms_are_dropped() -> None:
    terms = parse_terms(["Token", "  ", "", "token", "TOKEN ", "other"])
    assert [t.text for t in terms] == ["Token", "other"]


@pytest.mark.parametrize("args", [[], [""], ["  ", "\n\t"]])
def test_no_term_is_a_usage_error(args: list[str]) -> None:
    with pytest.raises(CliError) as caught:
        parse_terms(args)
    assert caught.value.code == 2


def test_fold_keeps_the_length() -> None:
    for text in ("İstanbul", "Straße", "ΟΔΟΣ", "ABC def"):
        assert len(fold(text)) == len(text)
    assert fold("ABC def") == "abc def"
    assert fold("Straße") == "straße"


# --- S2, S3 and the search scenarios -------------------------------------------------------------


def test_two_terms_need_both_in_one_block() -> None:
    blocks = [para("clip the gradient, gradient clipping works", 0), para("only gradient", 1)]
    assert ids(find(blocks, "gradient", "clipping")) == [0]


def test_phrase_is_contiguous_and_case_insensitive() -> None:
    blocks = [para("rate of learning", 0), para("Learning rate", 1)]
    assert ids(find(blocks, "learning rate")) == [1]


def test_phrase_matches_over_a_line_break_and_extra_space() -> None:
    blocks = [para("a small learning\nrate helps", 0), para("learning   rate", 1)]
    assert ids(find(blocks, "learning rate")) == [0, 1]
    assert ids(find(blocks, "  learning \n rate ")) == [0, 1]


def test_term_with_a_leading_dash_is_a_term() -> None:
    blocks = [make_table_block(1, 0, [["Saham", "-225.000,00"], ["Obligasi", "150.000,00"]])]
    found = find(blocks, "-225.000,00")
    assert [(h.row, h.col) for h in found.hits] == [(0, 1)]


def test_snake_case_matches_only_itself() -> None:
    blocks = [para("max_seq_length = 8", 0, "code"), para("the max seq length", 1)]
    assert ids(find(blocks, "max_seq_length")) == [0]


def test_dotted_name_is_literal() -> None:
    blocks = [para("layer = torch.nn.Linear(4, 4)", 0, "code")]
    assert ids(find(blocks, "torch.nn.Linear")) == [0]
    assert ids(find(blocks, "torch-nn-Linear")) == []


def test_number_with_separators_is_literal() -> None:
    blocks = [make_table_block(1, 0, [["a", "1.234.567,89"], ["b", "1,234,567.89"]])]
    found = find(blocks, "1.234.567,89")
    assert [h.row for h in found.hits] == [0]


def test_hyphenated_word_is_found_joined_and_as_written() -> None:
    block = para("a long tokeni-\nzation step")
    assert ids(find([block], "tokenization")) == [0]
    assert ids(find([block], "tokeni-")) == [0]
    assert block["text"] == "a long tokeni-\nzation step"


def test_hyphen_join_limits() -> None:
    blocks = [
        para("ends in a-\nbc", 0, "code"),  # code is not joined
        para("see tokeni-\nZation", 1),  # upper-case line start
        para("item 3-\nzation", 2),  # a digit before the hyphen
    ]
    assert ids(find(blocks, "abc")) == []
    assert ids(find(blocks, "tokenization")) == []
    assert ids(find(blocks, "3zation")) == []
    assert ids(find([para("a-\nbcd", 0, "code")], "abcd")) == []
    heading = para("Normali-\nzation", 0, "heading")
    assert ids(find([heading], "normalization")) == [0]


def test_whole_token_rules() -> None:
    def whole(text: str, term: str) -> int:
        (hit,) = find([para(text)], term).hits
        return hit.whole

    assert whole("get_user_id", "user") == 0
    assert whole("a user.", "user") == 1
    assert whole("11.234,00", "1.234") == 0
    assert whole("1.234,00", "1.234") == 0
    assert whole("about 1.234.", "1.234") == 1
    assert whole("(1.234)", "1.234") == 1
    assert whole("x1.234", "1.234") == 0
    assert whole("pre,1.234 end", "1.234") == 1  # a comma not next to a further digit


def test_exact_needs_a_whole_same_case_token() -> None:
    blocks = [para("get_user_id", 0), para("the user here", 1)]
    assert ids(find(blocks, "user")) == [0, 1]
    assert ids(find(blocks, "user", exact=True)) == [1]
    cell = [make_table_block(1, 0, [["11.234,00"]])]
    assert ids(find(cell, "1.234")) == [0]
    assert ids(find(cell, "1.234", exact=True)) == []
    cased = [para("Path", 0), para("path", 1)]
    assert ids(find(cased, "Path")) == [0, 1]
    assert ids(find(cased, "Path", exact=True)) == [0]


def test_exact_mixed_occurrences_use_any_whole_same_case() -> None:
    blocks = [para("tokens and token", 0), para("Token only tokens", 1)]
    assert ids(find(blocks, "token", exact=True)) == [0]


# --- table rows ----------------------------------------------------------------------------------


def table() -> Block:
    return make_table_block(
        2,
        0,
        [
            ["Tanggal", "Keterangan", "Debit", "Kredit"],
            ["03/12", "Pembelian Melati", "2,00", "0,00"],
            ["05/12", "Bunga deposito", "0,00", "104.166,67"],
            ["08/12", "Biaya admin", "0,00", "0,00"],
            ["09/12", "", "0,00", "7,00"],
        ],
        header_rows=1,
    )


def test_row_hit_names_the_leftmost_cell_and_its_box() -> None:
    block = table()
    (hit,) = find([block], "bunga", "104.166,67").hits
    assert (hit.row, hit.col) == (2, 1)
    assert block["table"] is not None
    cell = next(c for c in block["table"]["cells"] if (c["row"], c["col"]) == (2, 1))
    assert hit.bbox == cell["bbox"]
    assert hit.snippet == "05/12 | Bunga deposito | 0,00 | 104.166,67"


def test_terms_in_different_rows_give_no_hit() -> None:
    assert find([table()], "melati", "104.166,67").hits == []


def test_several_rows_match_with_different_cells() -> None:
    hits = find([table()], "0,00").hits
    assert [(h.index, h.row) for h in hits] == [(0, 1), (0, 2), (0, 3), (0, 4)]
    assert [h.col for h in hits] == [3, 2, 2, 2]
    assert {h.block["id"] for h in hits} == {table()["id"]}


def test_header_row_is_a_row() -> None:
    (hit,) = find([table()], "debit").hits
    assert (hit.row, hit.col) == (0, 2)


def test_phrase_must_lie_in_one_cell() -> None:
    block = make_table_block(1, 0, [["learning", "rate"], ["learning rate", "x"]])
    assert [h.row for h in find([block], "learning rate").hits] == [1]


def test_empty_cells_are_skipped_in_the_snippet() -> None:
    (hit,) = find([table()], "09/12").hits
    assert hit.snippet == "09/12 | 0,00 | 7,00"


# --- scope: kinds, span, furniture ---------------------------------------------------------------


def test_kinds_and_span() -> None:
    blocks = [
        para("alpha", 0),
        para("alpha", 1, "code"),
        para("alpha", 2, "heading"),
        para("alpha", 3),
    ]
    assert ids(find(blocks, "alpha", kinds={"code"})) == [1]
    assert ids(find(blocks, "alpha", kinds=["text", "heading"])) == [0, 2, 3]
    assert ids(find(blocks, "alpha", span=(1, 3))) == [1, 2]
    assert ids(find(blocks, "alpha", span=(3, 99))) == [3]
    assert ids(find([table(), *blocks], "debit", kinds={"text"})) == []


def test_furniture_is_counted_not_returned() -> None:
    head = make_block(1, 0, "Chapter One", furniture="header")
    foot = make_block(2, 0, "Chapter One", furniture="footer")
    title = make_block(1, 1, "Chapter One", kind="heading")
    other = make_block(2, 1, "unrelated", furniture="header")
    found = find([head, foot, title, other], "chapter")
    assert ids(found) == [2]
    assert found.hidden_furniture == 2


def test_furniture_outside_span_or_kinds_is_not_counted() -> None:
    head = make_block(1, 0, "Chapter One", furniture="header")
    assert find([head], "chapter", span=(1, 1)).hidden_furniture == 0
    assert find([head], "chapter", kinds={"code"}).hidden_furniture == 0


# --- S7 snippet ----------------------------------------------------------------------------------


def test_short_block_snippet_is_the_whole_text_on_one_line() -> None:
    text = "first line of the paragraph\nsecond line with the needle in it"
    (hit,) = find([para(text)], "needle").hits
    assert hit.snippet == " ".join(text.split())
    assert len(text) < SNIPPET_MAX


def test_long_paragraph_snippet_is_a_window_on_word_boundaries() -> None:
    words = [f"w{i:03d}" for i in range(400)]
    words[180] = "needle"
    text = " ".join(words)
    assert len(text) > 2000
    (hit,) = find([para(text)], "needle").hits
    snippet = hit.snippet
    assert "needle" in snippet
    assert snippet.startswith("...") and snippet.endswith("...")
    assert len(snippet) <= SNIPPET_MAX + 6
    core = snippet[3:-3]
    assert core in text
    at = text.index(core)
    assert text[at - 1] == " " and text[at + len(core)] == " "


def test_snippet_near_the_start_has_no_leading_marker() -> None:
    text = "needle " + " ".join(f"w{i:03d}" for i in range(100))
    (hit,) = find([para(text)], "needle").hits
    assert not hit.snippet.startswith("...") and hit.snippet.endswith("...")


def test_snippet_near_the_end_has_no_trailing_marker() -> None:
    text = " ".join(f"w{i:03d}" for i in range(100)) + " needle"
    (hit,) = find([para(text)], "needle").hits
    assert hit.snippet.startswith("...") and not hit.snippet.endswith("...")
    assert hit.snippet.endswith("needle")


def test_long_identifier_is_shown_whole() -> None:
    token = "x" * 90 + "needle" + "y" * 104
    text = "before " + token + " after"
    (hit,) = find([para(text, kind="code")], "needle").hits
    assert token in hit.snippet
    only = find([para(token * 3 + " tail", kind="code")], "needle").hits[0]
    assert (token * 3) in only.snippet


def test_long_table_row_snippet_keeps_cells_whole_words() -> None:
    row = ["alpha " * 30, "needle", "omega " * 30]
    (hit,) = find([make_table_block(1, 0, [row])], "needle").hits
    assert "needle" in hit.snippet and len(hit.snippet) <= SNIPPET_MAX + 6


# --- S8 order ------------------------------------------------------------------------------------


def test_whole_word_ranks_before_part_of_a_word() -> None:
    blocks = [para("tokens tokens", 0), para("a token", 1)]
    assert [h.index for h in ranked(find(blocks, "token").hits)] == [1, 0]


def test_more_whole_terms_rank_first() -> None:
    blocks = [para("alphas and beta", 0), para("alpha and beta", 1)]
    found = find(blocks, "alpha", "beta")
    assert [h.whole for h in found.hits] == [1, 2]
    assert [h.index for h in ranked(found.hits)] == [1, 0]


def test_heading_ranks_before_paragraph_however_often_the_paragraph_matches() -> None:
    blocks = [para("Attention Attention Attention", 0), para("Attention", 1, "heading")]
    assert [h.index for h in ranked(find(blocks, "attention").hits)] == [1, 0]


def test_occurrences_then_document_order() -> None:
    blocks = [para("note", 0), para("note note", 1), para("note", 2)]
    assert [h.index for h in ranked(find(blocks, "note").hits)] == [1, 0, 2]


def test_page_order_is_search_order_and_rows_follow_row_order() -> None:
    blocks = [para("zeta", 0), table(), para("0,00 end", 2)]
    hits = find(blocks, "0,00").hits
    assert [(h.index, h.row) for h in hits] == [(1, 1), (1, 2), (1, 3), (1, 4), (2, None)]


def test_same_input_twice_gives_the_same_output() -> None:
    blocks = [para("token", 0), para("tokens", 1), table(), para("Token token", 3, "heading")]
    first, second = find(blocks, "token"), find(blocks, "token")
    assert first == second
    assert ranked(first.hits) == ranked(second.hits)
    assert ranked(list(reversed(first.hits))) == ranked(first.hits)


def test_hit_fields() -> None:
    block = para("one two one")
    (hit,) = find([block], "one", "two").hits
    assert isinstance(hit, Hit)
    assert (hit.index, hit.row, hit.col, hit.bbox) == (0, None, None, block["bbox"])
    assert (hit.whole, hit.occurrences) == (2, 3)
    assert hit.bbox is not block["bbox"]
