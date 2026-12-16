"""Render one block (or a piece of it) as Markdown with its citation line (rules R1-R4).

Imports `contracts` only. Text is printed as stored; nothing is escaped, joined or summarised,
except `|` inside a table cell. Every rendered block ends with one blank line.
"""

import re

from analyze_document_axi.contracts import Block, Table, region_size

# A citation line: `[p14 b4e1c0a97d21]`, or for a table cell `[p2 b4e1c0a97d21 r4c5]`.
CITATION = re.compile(r"\[p(\d+) (b[0-9a-f]{12})(?: r(\d+)c(\d+))?\]")

_MIN_FENCE = 3
_REBUILT_NOTE = "whitespace rebuilt, verify before quoting"


def cite(block: Block, row: int | None = None, col: int | None = None) -> str:
    """The citation of a block, or of one cell of a table; `row` and `col` are 0-based in."""
    if row is None or col is None:
        return f"[p{block['page']} {block['id']}]"
    return f"[p{block['page']} {block['id']} r{row + 1}c{col + 1}]"


def unit_count(block: Block) -> int:
    """Lines of the block's text (the rows of a table)."""
    return len(block["text"].split("\n"))


def render_block(block: Block, first: int = 0, last: int | None = None) -> str:
    """The citation line and the content of units `[first, last)` of `block` (R1-R4).

    Units are lines, or rows of a table. A piece of a block carries a `lines a-b of n` note.
    A figure block is one line without content and one unit; it is never cut.
    """
    if block["kind"] == "figure":
        return _figure_line(block) + "\n\n"
    lines = block["text"].split("\n")
    count = len(lines)
    stop = count if last is None else min(last, count)
    start = max(first, 0)
    is_table = block["kind"] == "table" and block["table"] is not None
    notes = _note_notes(block)
    caption_note = _caption_note(block)
    if caption_note:
        notes.append(caption_note)
    table = block["table"]
    if is_table and table is not None:
        header = table["header_rows"]
        noun = "header row" if header == 1 else "header rows"
        notes.append(f"table {table['rows']}x{table['cols']}, {header} {noun}")
        notes.extend(_chain_notes(table))
    if (start, stop) != (0, count):
        unit = "rows" if is_table else "lines"
        notes.append(f"{unit} {start + 1}-{stop} of {count}")
    if block["kind"] == "code" and block["whitespace"] == "geometry":
        notes.append(_REBUILT_NOTE)
    citation = cite(block) + (" " + "; ".join(notes) if notes else "")

    if block["kind"] == "code":
        body = _fenced(lines[start:stop])
    elif is_table and table is not None:
        body = _table_lines(block, lines, start, stop)
    else:
        body = lines[start:stop]
    return "\n".join([citation, *body]) + "\n\n"


def _chain_notes(table: Table) -> list[str]:
    """The notes of a part of a table chain: its place, and a first row that is cut."""
    chain = table.get("chain")
    if chain is None:
        return []
    place = f"part {chain['part']} of {chain['parts']}"
    if chain["part"] > 1:
        place += f" of table {chain['head']}"
    notes = [place]
    if chain["split_row"]:
        notes.append("r1 continues the last row of the part before")
    return notes


def _fenced(lines: list[str]) -> list[str]:
    longest = max((len(run) for line in lines for run in re.findall(r"`+", line)), default=0)
    fence = "`" * max(_MIN_FENCE, longest + 1)
    return [fence + "text", *lines, fence]


def _table_lines(block: Block, lines: list[str], start: int, stop: int) -> list[str]:
    table = block["table"]
    if table is None:  # pragma: no cover - callers check
        return []
    cols = table["cols"]
    names = table["columns"]
    heads = [
        f"c{n}: {name}" if name else f"c{n}"
        for n, name in enumerate((" ".join(raw.split()) for raw in names), start=1)
    ]
    heads += [f"c{n}" for n in range(len(heads) + 1, cols + 1)]
    out = ["| " + " | ".join(["row", *heads[:cols]]) + " |", "|" + "---|" * (cols + 1)]
    for row in range(max(start, table["header_rows"]), stop):
        cells = lines[row].split("\t")
        cells = (cells + [""] * cols)[:cols]
        out.append(
            "| " + " | ".join([f"r{row + 1}", *(c.replace("|", "\\|") for c in cells)]) + " |"
        )
    return out


def _figure_line(block: Block) -> str:
    """`[p13 b0f3a2c4d5e6] figure 468x576 pt (image); Figure 1.2, caption [p12 b4e1c0a97d21]`.

    An EPUB figure names its image entry in place of the size: `figure images/a.png (image)`.
    """
    info = block.get("figure")
    loc = block.get("loc")
    place = region_size(block["bbox"]) + " pt" if loc is None else loc.get("src", "")
    if info is None:  # a figure block without its record: only the place is known
        return f"{cite(block)} figure {place}".rstrip()
    head = f"{cite(block)} figure {place + ' ' if place else ''}({info['graphics']}); "
    caption, caption_page = info["caption"], info["caption_page"]
    if caption is None or caption_page is None:
        return head + "no caption"
    return f"{head}{info['name'] or 'figure'}, caption [p{caption_page} {caption}]"


def _note_notes(block: Block) -> list[str]:
    """The notes of a footnote or reference block and of a block with note links, in this order:
    `footnote 6, 7`, `reference 12` or `reference 9-11`, then `note 1 [p3 <footnote block id>]`
    per link. They come first on the citation line."""
    notes: list[str] = []
    footnote = block.get("footnote")
    if block["kind"] == "footnote" and footnote is not None:
        notes.append("footnote " + ", ".join(footnote["markers"]))
    reference = block.get("reference")
    if block["kind"] == "reference" and reference is not None:
        entries = [reference["entry"], *(start["entry"] for start in reference["starts"])]
        first, last = min(entries), max(entries)
        notes.append(f"reference {first}" if first == last else f"reference {first}-{last}")
    notes += [
        f"note {link['marker']} [p{link['target_page']} {link['target']}]"
        for link in block.get("notes", [])
    ]
    return notes


def _caption_note(block: Block) -> str:
    """The first note of a caption's citation line: what it is the caption of."""
    info = block.get("caption")
    if block["kind"] != "caption" or info is None:
        return ""
    if info["target"] is None or info["target_page"] is None:
        return f"caption, {info['type']} not located"
    return f"caption of {info['type']} [p{info['target_page']} {info['target']}]"
