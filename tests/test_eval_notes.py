"""The eval script's label-citation columns and its drawn-table figure count (invented data)."""

import importlib
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import toon_format

from analyze_document_axi.contracts import Block
from analyze_document_axi.store import Job
from helpers import (
    make_block,
    make_caption_block,
    make_figure_block,
    make_reference_block,
)

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
needs_scripts = pytest.mark.skipif(
    not (SCRIPTS / "eval_notes.py").is_file(), reason="the dev scripts are not in this tree"
)
JOB = Job(id="0123456789abcdef", dir=Path("unused"))
BUDGET = 3000


def _load(name: str) -> ModuleType:
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module(name)


def _list(count: int, *, labelled: bool) -> list[Block]:
    """A reference list of `count` entries, one block each, with labels or without."""
    return [
        make_reference_block(
            9,
            i,
            f"[{i + 1}] Entry {i + 1}." if labelled else f"Entry {i + 1}.",
            entry=i + 1,
            starts=[{"line": 0, "entry": i + 1, "label": str(i + 1) if labelled else None}],
        )
        for i in range(count)
    ]


class _Reference:
    """A stand-in for the `reference` command: `rows[query]` rows, none for an unknown query."""

    def __init__(self, rows: dict[str, int]) -> None:
        self.rows = rows
        self.queries: list[str] = []

    def __call__(self, argv: list[str]) -> tuple[int, str]:
        assert argv[:2] == ["reference", JOB.id]
        if not argv[2].startswith("--"):  # `reference <job> --offset ...` is the listing check
            self.queries.append(argv[2])
        count = self.rows.get(argv[2], 0)
        entries: list[dict[str, Any]] = [{"n": i + 1} for i in range(count)]
        return 0, toon_format.dumps({"count": f"{count} of 9 total", "entries": entries})


def _counts(blocks: list[Block], call: Callable[[list[str]], tuple[int, str]]) -> dict[str, Any]:
    return _load("eval_notes").note_counts(JOB, blocks, BUDGET, call)


@needs_scripts
def test_unlabelled_list_gives_zero_label_columns() -> None:
    body = make_block(1, 0, "As shown in [3] and [4]-[6], see [7], [8].")
    call = _Reference({"[3]": 1})
    counts = _counts([body, *_list(3, labelled=False)], call)
    keys = ("cite_lab_seen", "cite_lab_one", "cite_grp_seen", "cite_grp_ok")
    assert [counts[k] for k in keys] == [0, 0, 0, 0]
    assert "[3]" not in call.queries


@needs_scripts
def test_column_order_puts_the_label_columns_between_cite_multi_and_note_ok() -> None:
    keys = list(_counts(_list(2, labelled=True), _Reference({})))
    assert keys[keys.index("cite_multi") :] == [
        "cite_multi",
        "cite_lab_seen",
        "cite_lab_one",
        "cite_grp_seen",
        "cite_grp_ok",
        "note_ok",
    ]


@needs_scripts
def test_labelled_list_counts_distinct_labels_and_the_ones_that_resolve() -> None:
    blocks = [
        make_block(1, 0, "Methods are in [1], again [1], and [2]. Also [3]\n[12]."),
        make_block(1, 1, "Caption text [5]", kind="caption"),
        make_block(2, 2, "Footer [99]", furniture="footer"),  # furniture: left out
        make_block(2, 3, "Code [88]", kind="code", mono=True),  # not a body kind
        *_list(5, labelled=True),
    ]
    call = _Reference({"[1]": 1, "[2]": 1, "[3]": 2, "[5]": 1})  # [12] is not in the list
    counts = _counts(blocks, call)
    assert counts["cite_lab_seen"] == 5  # 1, 2, 3, 12, 5
    assert counts["cite_lab_one"] == 3  # 3 gives two rows, 12 none
    assert counts["cite_seen"] == counts["cite_one"] == counts["cite_multi"] == 0
    assert sorted(call.queries) == sorted(["[1]", "[2]", "[3]", "[5]", "[12]"])


@needs_scripts
def test_group_citations_are_counted_and_checked_against_the_labels_they_name() -> None:
    text = "Both [13], [14]; also [28]\u2013[30] agree; see [3, 5-7] and again [13], [14] now."
    blocks = [make_block(1, 0, text), make_block(1, 1, "Results", kind="heading")]
    blocks += _list(2, labelled=True)
    call = _Reference({"[13], [14]": 2, "[28]\u2013[30]": 2, "[3, 5-7]": 4})
    counts = _counts(blocks, call)
    assert counts["cite_grp_seen"] == 3  # the repeated group counts once
    assert counts["cite_grp_ok"] == 2  # [28]-[30] names 3 labels and gives 2 rows


@needs_scripts
def test_group_text_across_a_line_break_is_found_and_a_dash_group_is_not_cut() -> None:
    blocks = [make_block(1, 0, "as in [10],\n[11]; see [20]\u2014[22]."), *_list(2, labelled=True)]
    call = _Reference({"[10], [11]": 2})
    counts = _counts(blocks, call)
    assert counts["cite_grp_seen"] == 2
    assert counts["cite_grp_ok"] == 1  # [20]-[22] names 3 labels and gives 0 rows
    assert "[10], [11]" in call.queries  # flattened, one line
    assert "[20]\u2014[22]" in call.queries


@needs_scripts
def test_failed_lookup_counts_as_not_ok() -> None:
    blocks = [make_block(1, 0, "see [1], [2]"), *_list(2, labelled=True)]
    counts = _counts(blocks, lambda argv: (2, "error: bad citation"))
    assert counts["cite_grp_seen"] == 1
    assert counts["cite_grp_ok"] == 0
    assert counts["cite_lab_one"] == 0


@needs_scripts
@pytest.mark.parametrize(
    ("group", "labels"),
    [
        ("[13], [14]", ["13", "14"]),
        ("[28]\u2013[30]", ["28", "29", "30"]),
        ("[3, 5-7]", ["3", "5", "6", "7"]),
        ("[1], [2] and [3]", ["1", "2", "3"]),
        ("[5]-[5]", ["5"]),  # not an increasing range: one label
        ("[9]-[3]", ["9", "3"]),  # a falling range adds nothing between
        ("[1]-[200]", ["1", "200"]),  # a range over 100 is not expanded
        ("[1]-[101]", [str(n) for n in range(1, 102)]),
        ("[4], [4]", ["4"]),
    ],
)
def test_group_labels_follow_the_range_rule(group: str, labels: list[str]) -> None:
    assert _load("eval_notes").group_labels(group) == labels


@needs_scripts
def test_group_pattern_reads_both_forms_and_nothing_else() -> None:
    pattern = _load("eval_notes").GROUP
    text = "[13], [14] x [28]\u2013[30] y [3, 5-7] z [6] w [7] and [8]"
    assert [m.group() for m in pattern.finditer(text)] == [
        "[13], [14]",
        "[28]\u2013[30]",
        "[3, 5-7]",
        "[7] and [8]",
    ]


def _drawn_table_blocks(*, caption_type: str) -> list[Block]:
    caption = make_caption_block(
        3,
        1,
        "TABLE 1. Settings",
        type="table",  # replaced below for the `figure` caption
        name="TABLE 1",
        number="1",
        bbox=(72, 300, 360, 312),
    )
    figure = make_figure_block(
        3,
        0,
        bbox=(72, 200, 360, 290),
        graphics="drawing",
        name="TABLE 1",
        caption=caption["id"],
        caption_page=3,
    )
    info = caption.get("caption")
    assert info is not None
    info["type"] = caption_type  # type: ignore[typeddict-item]
    info["target"] = figure["id"]
    info["target_page"] = 3
    return [figure, caption]


@needs_scripts
def test_fig_table_counts_figures_named_by_a_table_caption_and_is_the_last_key() -> None:
    module = _load("eval_figures")
    counts = module.figure_counts(_drawn_table_blocks(caption_type="table"))
    assert counts["fig_table"] == 1
    assert list(counts)[-1] == "fig_table"
    assert counts["figures"] == 1 and counts["fig_drawing"] == 1
    assert counts["cap_table"] == 1 and counts["cap_linked"] == 1


@needs_scripts
def test_fig_table_is_zero_for_a_figure_caption_and_for_a_figure_without_caption() -> None:
    module = _load("eval_figures")
    assert module.figure_counts(_drawn_table_blocks(caption_type="figure"))["fig_table"] == 0
    bare = make_figure_block(1, 0, bbox=(72, 100, 300, 200))
    assert module.figure_counts([bare])["fig_table"] == 0
    assert list(module.figure_counts([]).values()) == [0] * 11


@needs_scripts
def test_links_ok_lets_a_table_caption_name_a_figure_block() -> None:
    module = _load("eval_figures")
    assert module._links_ok(_drawn_table_blocks(caption_type="table"))  # pyright: ignore[reportPrivateUsage]


@needs_scripts
def test_links_ok_still_rejects_a_figure_caption_naming_a_table_or_a_code_block() -> None:
    module = _load("eval_figures")
    links_ok = module._links_ok  # pyright: ignore[reportPrivateUsage]
    assert links_ok(_drawn_table_blocks(caption_type="figure"))  # a figure naming a figure: fine
    table = make_block(3, 5, "a | b", kind="table", bbox=(72, 100, 300, 150))
    other = make_caption_block(
        3, 6, "Figure 2. x", name="Figure 2", number="2", target=table["id"], target_page=3
    )
    assert not links_ok([table, other])  # a figure caption must not name a table
    code = make_block(3, 7, "x = 1", kind="code", mono=True, bbox=(72, 160, 300, 180))
    listing = make_caption_block(
        3,
        8,
        "Listing 1. x",
        type="table",
        name="Table 9",
        number="9",
        target=code["id"],
        target_page=3,
    )
    assert not links_ok([code, listing])  # a table caption must not name a code block


@needs_scripts
def test_links_ok_still_accepts_a_table_caption_naming_a_table() -> None:
    table = make_block(3, 0, "a | b", kind="table", bbox=(72, 100, 300, 150))
    caption = make_caption_block(
        3,
        1,
        "Table 1. x",
        type="table",
        name="Table 1",
        number="1",
        target=table["id"],
        target_page=3,
    )
    assert _load("eval_figures")._links_ok([table, caption])  # pyright: ignore[reportPrivateUsage]
