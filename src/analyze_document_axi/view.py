"""Shared pieces of the block lookups (`page`, `section`): cursors, furniture filter, token fitting.

A *view* is the ordered list of blocks a command may return (one page, or one section's span).
`fit_view` keeps the largest leading part of the view whose complete output fits the token budget:
whole blocks only, except that the first block may be cut, and then only at a line break (D8).
The cursor `c<global block index>.<line offset>` names the first line not yet shown (D9).
"""

import argparse
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from analyze_document_axi.contracts import Block, CliError, column_keys, est_tokens
from analyze_document_axi.output import BIN, MAX_HELP_LINES, render_data

_CURSOR = re.compile(r"c(\d+)\.(\d+)")

TABLE_POINTER = "table {rows}x{cols}, see tables"


# --- argparse helpers ----------------------------------------------------------------------------


def int_at_least(minimum: int) -> Callable[[str], int]:
    """An argparse `type` accepting integers of `minimum` or more (a bad value is a usage error)."""

    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            value = minimum - 1
        if value < minimum:
            raise argparse.ArgumentTypeError(
                f"must be an integer of {minimum} or more, got {text!r}"
            )
        return value

    return parse


def any_int(text: str) -> int:
    """An argparse `type` accepting any integer; the job decides whether it is in range."""
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be an integer, got {text!r}") from None


# --- cursors -------------------------------------------------------------------------------------


def format_cursor(block_index: int, line: int) -> str:
    return f"c{block_index}.{line}"


def parse_cursor(text: str, command: str) -> tuple[int, int]:
    """(global block index, line offset) of a cursor; a malformed cursor is a usage error."""
    match = _CURSOR.fullmatch(text.strip())
    if match is None:
        raise CliError(
            f"malformed cursor {text!r}: expected c<block>.<line>, for example c211.0",
            help=[f"Use the value of `next` from the previous `{BIN} {command}` output"],
            code=2,
        )
    return int(match.group(1)), int(match.group(2))


# --- views ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """A block of a view with its global index and its lines."""

    index: int
    block: Block
    lines: tuple[str, ...]


def make_entry(index: int, block: Block) -> Entry:
    return Entry(index=index, block=block, lines=tuple(block["text"].split("\n")))


def filter_furniture(entries: Sequence[Entry], furniture: bool) -> tuple[list[Entry], int]:
    """The entries to return and how many header/footer blocks were left out."""
    if furniture:
        return list(entries), 0
    kept = [e for e in entries if e.block["furniture"] is None]
    return kept, len(entries) - len(kept)


def locate(entries: Sequence[Entry], cursor: tuple[int, int], command: str) -> tuple[int, int]:
    """(position in the view, line offset) of a parsed cursor; outside the view is a usage error."""
    index, line = cursor
    for position, entry in enumerate(entries):
        if entry.index == index:
            if line >= len(entry.lines):
                raise CliError(
                    f"cursor {format_cursor(index, line)} points past the {len(entry.lines)} "
                    f"lines of its block",
                    help=[f"Use the value of `next` from the previous `{BIN} {command}` output"],
                    code=2,
                )
            return position, line
    raise CliError(
        f"cursor {format_cursor(index, line)} is not in this view",
        help=[
            f"Use a cursor from an output of the same `{BIN} {command}` arguments, "
            f"or run it without --cursor"
        ],
        code=2,
    )


# --- fitting -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Shown:
    """Lines `first` to `last` (exclusive) of one block."""

    entry: Entry
    first: int
    last: int

    @property
    def whole(self) -> bool:
        return self.first == 0 and self.last == len(self.entry.lines)

    @property
    def text(self) -> str:
        return "\n".join(self.entry.lines[self.first : self.last])


@dataclass(frozen=True)
class Fit:
    """What one output holds: leading blocks of the view, and where the next output starts."""

    shown: list[Shown]
    view_size: int  # blocks in the whole view
    next: str | None  # cursor of the first line not shown

    @property
    def truncated(self) -> bool:
        return self.next is not None

    @property
    def count(self) -> str:
        return f"{len(self.shown)} of {self.view_size} total"

    @property
    def partial(self) -> dict[str, str] | None:
        """The first block when only some of its lines are shown (1-based, inclusive range)."""
        head = self.shown[0] if self.shown else None
        if head is None or head.whole:
            return None
        total = len(head.entry.lines)
        return {
            "block": head.entry.block["id"],
            "lines": f"{head.first + 1}-{head.last} of {total}",
        }

    @property
    def rebuilt_whitespace(self) -> list[str]:
        return [
            s.entry.block["id"] for s in self.shown if s.entry.block["whitespace"] == "geometry"
        ]


Build = Callable[[Fit], tuple[dict[str, Any], list[str]]]


def view_fields(fit: Fit, rows: list[dict[str, Any]], hidden_furniture: int) -> dict[str, Any]:
    """`count` .. `partial` of the output, in the frozen order; empty ones are left out."""
    fields: dict[str, Any] = {"count": fit.count, "truncated": fit.truncated}
    if fit.next is not None:
        fields["next"] = fit.next
    if hidden_furniture:
        fields["hidden_furniture"] = hidden_furniture
    fields["blocks"] = rows
    tables = table_entries(fit)
    if tables:
        fields["tables"] = tables
    if fit.rebuilt_whitespace:
        fields["rebuilt_whitespace"] = fit.rebuilt_whitespace
    if fit.partial is not None:
        fields["partial"] = fit.partial
    return fields


def empty_view_fields(message: str, hidden_furniture: int) -> dict[str, Any]:
    """Fields of an empty view: the counts of a full view, then `message` in place of rows."""
    fields: dict[str, Any] = {"count": "0 of 0 total", "truncated": False}
    if hidden_furniture:
        fields["hidden_furniture"] = hidden_furniture
    fields["message"] = message
    return fields


def document(data: Mapping[str, Any], help_lines: Sequence[str]) -> str:
    """The text `output.render` prints for a payload without `rows_key`."""
    doc = dict(data)
    if help_lines:
        doc["help"] = list(help_lines[:MAX_HELP_LINES])
    return render_data(doc)


def _first_cut_floor(entry: Entry, line: int) -> int:
    """The fewest lines of the first block a cut shows: one, and for a table that starts in its
    header rows, those rows and one data row, so that a cut table shows data."""
    table = entry.block.get("table")
    if table is None or line >= table["header_rows"]:
        return 1
    return table["header_rows"] - line + 1


def fit_view(
    entries: Sequence[Entry],
    build: Build,
    max_tokens: int,
    start: tuple[int, int] = (0, 0),
) -> Fit:
    """The largest leading part of `entries[start:]` whose complete output fits `max_tokens`.

    `build(fit)` returns the full output data and help lines for that part; it is measured as the
    text `render` will print, plus its final newline. Whole blocks are kept in order. When not even
    the first block fits, that block is cut after the largest number of whole lines that fit (at
    least one, or for a table its header rows and one data row: a single line larger than the
    budget is shown whole).
    """
    position, line = start
    available = len(entries) - position

    def make(blocks: int, cut: int | None = None) -> Fit:
        shown: list[Shown] = []
        for k in range(blocks):
            entry = entries[position + k]
            first = line if k == 0 else 0
            last = cut if k == 0 and cut is not None else len(entry.lines)
            shown.append(Shown(entry=entry, first=first, last=last))
        if cut is not None:
            following: str | None = format_cursor(shown[0].entry.index, cut)
        elif position + blocks < len(entries):
            following = format_cursor(entries[position + blocks].index, 0)
        else:
            following = None
        return Fit(shown=shown, view_size=len(entries), next=following)

    def fits(fit: Fit) -> bool:
        data, help_lines = build(fit)
        return est_tokens(document(data, help_lines) + "\n") <= max_tokens

    everything = make(available)
    if fits(everything):
        return everything

    low, high = 0, available - 1  # largest number of leading whole blocks that fit
    while low < high:
        mid = (low + high + 1) // 2
        if fits(make(mid)):
            low = mid
        else:
            high = mid - 1
    if low >= 1:
        return make(low)

    remaining = len(entries[position].lines) - line
    floor = _first_cut_floor(entries[position], line)
    if remaining <= floor:
        return make(1)  # the least a cut may show is all that is left: shown whole
    low, high = floor, remaining - 1  # largest number of whole lines of the first block that fit
    while low < high:
        mid = (low + high + 1) // 2
        if fits(make(1, cut=line + mid)):
            low = mid
        else:
            high = mid - 1
    return make(1, cut=line + low)


# --- output pieces -------------------------------------------------------------------------------


def bbox_text(bbox: Sequence[float]) -> str:
    """`x0,y0,x1,y1` with at most one decimal, so block rows stay a TOON table."""
    return ",".join(f"{round(v, 1):g}" for v in bbox)


def row_kind(block: Block) -> str:
    """The block's kind; a furniture block shows its mark (`header` or `footer`) instead."""
    return block["furniture"] or block["kind"]


# --- tables --------------------------------------------------------------------------------------


def block_text(shown: Shown) -> str:
    """The `text` of a block row: the shown lines, or the pointer for a table (its cells are in
    `tables`). The table is read with `get`, so a block of an older job reads as text."""
    table = shown.entry.block.get("table")
    if table is None:
        return shown.text
    return TABLE_POINTER.format(rows=table["rows"], cols=table["cols"])


def table_entries(fit: Fit) -> list[dict[str, Any]]:
    """One `tables` item per shown table block: its data rows among the lines shown.

    Header rows are the field names, so they are not repeated as rows. The fields come from
    `column_keys` and repeat in every output that continues a cut table.
    """
    entries: list[dict[str, Any]] = []
    for shown in fit.shown:
        table = shown.entry.block.get("table")
        if table is None:
            continue
        keys = column_keys(table)
        rows: list[dict[str, str]] = []
        for line in range(max(shown.first, table["header_rows"]), shown.last):
            cells = shown.entry.lines[line].split("\t")
            cells += [""] * (len(keys) - len(cells))
            rows.append(dict(zip(keys, cells, strict=False)))
        entries.append(
            {
                "id": shown.entry.block["id"],
                "size": f"{table['rows']}x{table['cols']}",
                "header_rows": table["header_rows"],
                "rows_shown": f"{shown.first + 1}-{shown.last} of {table['rows']}",
                "rows": rows,
            }
        )
    return entries


def table_help(job_id: str, fit: Fit) -> list[str]:
    """The help line that leads to the cell boxes of the first shown table, if one is shown."""
    for shown in fit.shown:
        if shown.entry.block.get("table") is not None:
            return [f"Run `{BIN} table {job_id} {shown.entry.block['id']}` for a box per cell"]
    return []
