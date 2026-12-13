"""Replace the entities of a document in its stored artifacts (design D9).

`redact_artifacts` returns new blocks and sections; the inputs stay as they are. A text that was a
unit (block text, table cell, section title) is replaced by the offsets of the occurrences, from
the end. A string derived from them (a table block's text, the column names, the names of caption
and figure records) is rebuilt from the replaced cells or gets the value replacement of
`leak.find`. Ids, boxes, line counts and the table shape are untouched.
Standard library and `redact` modules only.
"""

import copy
from collections.abc import Iterator, Sequence

from analyze_document_axi.contracts import Block, Section, Table
from analyze_document_axi.redact.leak import find
from analyze_document_axi.redact.types import MIN_PROPAGATE, Entity, EntityType

Mark = tuple[int, int, str]  # start, end, placeholder
Marks = dict[tuple[str, int, int], list[Mark]]  # (kind, index, cell) -> marks
Values = list[tuple[str, EntityType, str]]  # value, type, placeholder


def redact_artifacts(
    blocks: Sequence[Block], sections: Sequence[Section], entities: Sequence[Entity]
) -> tuple[list[Block], list[Section]]:
    """New blocks and sections with every occurrence of every entity replaced."""
    marks: Marks = {}
    for entity in entities:
        for place in entity.occurrences:
            marks.setdefault((place.kind, place.index, place.cell), []).append(
                (place.start, place.end, entity.placeholder)
            )
    values: Values = [
        (e.value, e.type, e.placeholder)
        for e in entities
        if sum(char.isalnum() for char in e.value) >= MIN_PROPAGATE
    ]
    new_blocks = [_block(i, b, marks, values) for i, b in enumerate(blocks)]
    new_sections = [_section(i, s, marks) for i, s in enumerate(sections)]
    return new_blocks, new_sections


def strings_of(blocks: Sequence[Block], sections: Sequence[Section]) -> Iterator[str]:
    """Every string of the artifacts that a lookup can print: block texts, table cell texts and
    column names, section titles, and the names of caption and figure records."""
    for block in blocks:
        yield block["text"]
        table = block["table"]
        if table is not None:
            yield from (cell["text"] for cell in table["cells"])
            yield from table["columns"]
        if "caption" in block:
            yield block["caption"]["name"]
        if "figure" in block:
            name = block["figure"]["name"]
            if name is not None:
                yield name
    for section in sections:
        yield section["title"]


def _block(index: int, block: Block, marks: Marks, values: Values) -> Block:
    out = copy.deepcopy(block)
    table = out["table"]
    if table is None:
        out["text"] = _replace(block["text"], marks.get(("block", index, -1), []))
    else:
        for number, cell in enumerate(table["cells"]):
            cell["text"] = _replace(cell["text"], marks.get(("cell", index, number), []))
        out["text"] = _table_text(block["text"], block["table"], table, values)
        table["columns"] = [_by_value(name, values) for name in table["columns"]]
    if "caption" in out:
        out["caption"]["name"] = _by_value(out["caption"]["name"], values)
    if "figure" in out:
        name = out["figure"]["name"]
        out["figure"]["name"] = None if name is None else _by_value(name, values)
    return out


def _section(index: int, section: Section, marks: Marks) -> Section:
    out = section.copy()
    out["title"] = _replace(section["title"], marks.get(("section", index, -1), []))
    return out


def _table_text(text: str, old_table: Table | None, new_table: Table, values: Values) -> str:
    """The text of a table block (rows by newline, cells by tab) from its replaced cells; a piece
    that no cell explains gets the value replacement."""
    texts = {
        (cell["row"], cell["col"]): (cell["text"], new_cell["text"])
        for cell, new_cell in zip(
            old_table["cells"] if old_table else [], new_table["cells"], strict=True
        )
    }
    rows: list[str] = []
    for number, line in enumerate(text.split("\n")):
        pieces: list[str] = []
        for col, piece in enumerate(line.split("\t")):
            before, after = texts.get((number, col), (None, None))
            pieces.append(
                after if before == piece and after is not None else _by_value(piece, values)
            )
        rows.append("\t".join(pieces))
    return "\n".join(rows)


def _by_value(text: str, values: Values) -> str:
    """Replace every place that holds a known value; the longest match wins an overlap."""
    hits = sorted(
        (
            (start, end, placeholder)
            for value, type, placeholder in values
            for start, end in find(text, value, type)
        ),
        key=lambda hit: (hit[0] - hit[1], hit[0]),
    )
    taken: list[Mark] = []
    for hit in hits:
        if all(hit[1] <= other[0] or other[1] <= hit[0] for other in taken):
            taken.append(hit)
    return _replace(text, taken)


def _replace(text: str, marks: Sequence[Mark]) -> str:
    """Replace the marked ranges of `text`, from the end so offsets stay valid."""
    end = len(text)
    for start, stop, placeholder in sorted(marks, key=lambda m: m[0], reverse=True):
        if stop > end:
            continue  # overlaps the mark after it: keep the later one
        text = text[:start] + placeholder + text[stop:]
        end = start
    return text
