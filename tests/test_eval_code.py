"""The eval script's code-line counts and their place in `_measure` (invented data only)."""

import importlib
import inspect
import sys
from pathlib import Path
from types import ModuleType

import pytest

from analyze_document_axi.contracts import Block
from helpers import make_block

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
needs_scripts = pytest.mark.skipif(
    not (SCRIPTS / "eval_code.py").is_file(), reason="the dev scripts are not in this tree"
)


def _load(name: str) -> ModuleType:
    monkey_path = str(SCRIPTS)
    if monkey_path not in sys.path:
        sys.path.insert(0, monkey_path)
    return importlib.import_module(name)


def _code(order: int, text: str) -> Block:
    return make_block(1, order, text, kind="code", mono=True)


@needs_scripts
def test_counts_empty_and_whitespace_only_lines_of_code_blocks() -> None:
    blocks = [
        _code(0, "a = 1\n\nb = 2\n   \nc = 3"),  # 5 lines, 2 blank (one holds spaces)
        _code(1, "x\n\t\n\ny"),  # 4 lines, 2 blank (a tab, an empty one)
    ]
    assert _load("eval_code").code_counts(blocks) == {"code_lines": 9, "code_blank": 4}


@needs_scripts
def test_one_line_block_and_trailing_empty_line() -> None:
    blocks = [_code(0, "x = 1"), _code(1, "y = 2\n")]
    assert _load("eval_code").code_counts(blocks) == {"code_lines": 3, "code_blank": 1}


@needs_scripts
def test_other_kinds_are_ignored() -> None:
    blocks = [
        make_block(1, 0, "plain\n\ntext", kind="text"),
        make_block(1, 1, "Heading", kind="heading"),
        _code(2, "a\n\nb"),
    ]
    assert _load("eval_code").code_counts(blocks) == {"code_lines": 3, "code_blank": 1}


@needs_scripts
def test_no_code_gives_zero_counts_with_both_keys() -> None:
    module = _load("eval_code")
    assert module.code_counts([]) == {"code_lines": 0, "code_blank": 0}
    assert module.code_counts([make_block(1, 0, "a\n\nb")]) == {"code_lines": 0, "code_blank": 0}


@needs_scripts
def test_key_order_is_the_column_order() -> None:
    counts = _load("eval_code").code_counts([_code(0, "a\n\nb")])
    assert list(counts) == ["code_lines", "code_blank"]


@needs_scripts
def test_measure_puts_the_columns_right_after_code() -> None:
    source = inspect.getsource(_load("eval_books")._measure)  # pyright: ignore[reportPrivateUsage]
    assert '"code": counts["code_blocks"],\n            **code_counts(blocks),\n' in source
