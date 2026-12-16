"""The parts of a table that continues over page breaks, and the rows they make together.

A chain is stored as links between table blocks (`Table["chain"]`, see `contracts.TableChain`);
this module follows the links and joins the rows. Imports `contracts` and `table_csv` only.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from analyze_document_axi.contracts import Block, Table
from analyze_document_axi.table_csv import table_grid


@dataclass(frozen=True)
class Part:
    index: int  # global block index
    block: Block
    table: Table


def chain_parts(blocks: Sequence[Block], block: Block) -> list[Part]:
    """The parts of the chain of `block` in order, found by following `before` and `after`.

    A block without a chain gives `[that block]`. A neighbour id that is no table block of the
    job, or a link back to a part already met, ends the walk on that side.
    """
    known: dict[str, Part] = {}
    for index, other in enumerate(blocks):
        table = other.get("table")
        if other["kind"] == "table" and table is not None:
            known.setdefault(other["id"], Part(index, other, table))
    start = known.get(block["id"])
    if start is None:
        raise ValueError(f"block {block['id']} is no table block of this job")
    seen = {start.block["id"]}

    def walk(backwards: bool) -> list[Part]:
        found: list[Part] = []
        current = start
        while True:
            chain = current.table.get("chain")
            link = None if chain is None else chain["before" if backwards else "after"]
            neighbour = None if link is None else known.get(link)
            if neighbour is None or neighbour.block["id"] in seen:
                return found
            seen.add(neighbour.block["id"])
            found.append(neighbour)
            current = neighbour

    before = walk(True)
    after = walk(False)
    return [*reversed(before), start, *after]


def _join(left: list[str], right: list[str]) -> list[str]:
    """Column by column: both non-empty -> one space between, else the non-empty one."""
    width = max(len(left), len(right))
    left = left + [""] * (width - len(left))
    right = right + [""] * (width - len(right))
    return [f"{a} {b}" if a and b else a or b for a, b in zip(left, right, strict=True)]


def logical_rows(tables: Sequence[Table]) -> tuple[list[list[str]], int, int]:
    """(grid, joined_rows, dropped_header_rows) of the tables read as one.

    The grid is `table_grid` of each part in order, the first `repeated_header` rows of a later
    part dropped; when the part has `split_row`, its first row is then joined into the last row
    so far.
    """
    grid: list[list[str]] = []
    joined = dropped = 0
    for position, table in enumerate(tables):
        rows = table_grid(table)
        chain = table.get("chain")
        if position > 0 and chain is not None:
            drop = min(chain["repeated_header"], len(rows))
            rows = rows[drop:]
            dropped += drop
            if chain["split_row"] and rows and grid:
                grid[-1] = _join(grid[-1], rows[0])
                rows = rows[1:]
                joined += 1
        grid.extend(rows)
    return grid, joined, dropped


def part_short(table: Table) -> str:
    """`2/3` for a part of a chain, `""` for a table that does not continue."""
    chain = table.get("chain")
    return "" if chain is None else f"{chain['part']}/{chain['parts']}"


def chain_fields(table: Table) -> dict[str, Any]:
    """The fields that name a part in `table <job> <id>`; empty without a chain."""
    chain = table.get("chain")
    if chain is None:
        return {}
    fields: dict[str, Any] = {"part": f"{chain['part']} of {chain['parts']}", "head": chain["head"]}
    if chain["before"] is not None:
        fields["before"] = chain["before"]
    if chain["after"] is not None:
        fields["after"] = chain["after"]
    if chain["split_row"]:
        fields["split_row"] = True
    return fields


def pages_text(parts: Sequence[Part]) -> str:
    """`442-444`, or `442` when all parts lie on one page."""
    pages = [p.block["page"] for p in parts]
    low, high = min(pages), max(pages)
    return str(low) if low == high else f"{low}-{high}"
