"""The texts of a job that a detector reads (design D9).

One unit per non-table block with text, one per table cell and one per section title, in
document order: blocks first (a table's cells row by row), then the section titles.
A block also carries the headings of its cells when it is a row of a text table (`Unit.columns`)
and a flag per line that stands next to a field row (`Unit.stacked`), both from its position.
Standard library, `contracts` and `redact` modules only.
"""

from collections.abc import Sequence

from analyze_document_axi.contracts import Block, Section
from analyze_document_axi.redact.layout import beside_of
from analyze_document_axi.redact.text_rows import stacked_lines, table_rows
from analyze_document_axi.redact.types import Unit


def units_of(blocks: Sequence[Block], sections: Sequence[Section]) -> list[Unit]:
    """The units of a document; a body cell has its column name as context, a header cell none,
    a block line has the label beside or above it (`Unit.beside`, only when there is one)."""
    units: list[Unit] = []
    beside = beside_of(blocks)
    rows = table_rows(blocks)
    stacked = stacked_lines(blocks)
    for index, block in enumerate(blocks):
        table = block["table"]
        if table is None:
            if block["text"]:
                units.append(
                    Unit(
                        "block",
                        index,
                        -1,
                        block["text"],
                        "",
                        beside.get(index, ()),
                        rows.get(index, ()),
                        stacked.get(index, ()),
                    )
                )
            continue
        columns = table["columns"]
        for number, cell in enumerate(table["cells"]):
            body = cell["row"] >= table["header_rows"] and 0 <= cell["col"] < len(columns)
            context = columns[cell["col"]] if body else ""
            units.append(Unit("cell", index, number, cell["text"], context))
    units.extend(
        Unit("section", index, -1, section["title"]) for index, section in enumerate(sections)
    )
    return units
