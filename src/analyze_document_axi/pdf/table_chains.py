"""Rule K of link-tables-across-pages: table blocks that continue each other over a page break.

`link_chains` runs on the stored blocks after the structure pass (furniture marks, footnote kinds
and caption targets exist by then). It adds and removes no block and changes nothing but the
`chain` record of table blocks, plus the column names of later parts. A wrong link is worse than a
missed one, so every test of the rule must hold. Pure functions over blocks: no PDF library.
"""

import re

from analyze_document_axi.contracts import Block, Table, TableChain

# K: each column of the later part overlaps the same column of the earlier part by this share
# of the narrower of the two.
MIN_COLUMN_OVERLAP = 0.5
# K: a caption above the later part that says the table goes on.
# K: a line that stands at the same height on both pages runs through them (pt).
TWIN_TOLERANCE = 2.0
# K: leading rows of a later part that may repeat the first part's, when neither has header rows.
MAX_REPEATED_ROWS = 3
_RUNNING_KINDS = ("text", "heading", "code")
CONTINUED = re.compile(r"(?i)\bcont(?:inued|\.|['\u2019]d)|\blanjutan\b")


def link_chains(blocks: list[Block]) -> int:
    """Rule K: record the chain of every table that continues on the next page; chains made.

    Running it again on the same blocks gives the same records and the same count.
    """
    for block in blocks:
        if block["table"] is not None:
            block["table"].pop("chain", None)
    pages = _by_page(blocks)
    numbers = _caption_numbers(blocks)
    chains: list[list[Block]] = []
    chain_of: dict[str, list[Block]] = {}
    for page in sorted(pages):
        if page + 1 not in pages:
            continue
        here, there = pages[page], pages[page + 1]
        last, first = _last_table(here, there), _first_table(there, here)
        if last is None or first is None:
            continue
        chain = chain_of.get(last["id"]) or [last]
        if not _continues(chain[0], last, first, there, numbers):
            continue
        if len(chain) == 1:
            chains.append(chain)
            chain_of[last["id"]] = chain
        chain.append(first)
        chain_of[first["id"]] = chain
    for chain in chains:
        _record(chain)
    return len(chains)


def _is_table(block: Block) -> bool:
    return block["kind"] == "table" and block["table"] is not None


def _by_page(blocks: list[Block]) -> dict[int, list[Block]]:
    pages: dict[int, list[Block]] = {}
    for block in blocks:
        pages.setdefault(block["page"], []).append(block)
    return pages


def _caption_numbers(blocks: list[Block]) -> dict[str, str]:
    """Block id of a table -> the number of the caption that names it."""
    numbers: dict[str, str] = {}
    for block in blocks:
        info = block.get("caption")
        if info is not None and info["type"] == "table" and info["target"] is not None:
            numbers.setdefault(info["target"], info["number"])
    return numbers


def _runs_through(block: Block, facing: list[Block]) -> bool:
    """Whether `block` stands on the facing page too: same text but for its digits, same height.

    The furniture marks need three pages, so in a document of two pages its running head and its
    page number carry none. Used for the link only; the block stays unmarked.
    """
    if block["kind"] not in _RUNNING_KINDS or not block["text"].strip():
        return False
    text = re.sub(r"\d+", "#", block["text"])
    return any(
        other["kind"] in _RUNNING_KINDS
        and re.sub(r"\d+", "#", other["text"]) == text
        and abs(other["bbox"][1] - block["bbox"][1]) <= TWIN_TOLERANCE
        and abs(other["bbox"][3] - block["bbox"][3]) <= TWIN_TOLERANCE
        for other in facing
    )


def _skippable(block: Block, beside: Block, facing: list[Block]) -> bool:
    """Between two parts may stand running heads and feet, footnotes and a caption of the table."""
    if block["furniture"] is not None or block["kind"] == "footnote":
        return True
    if _runs_through(block, facing):
        return True
    info = block.get("caption")
    return block["kind"] == "caption" and info is not None and info["target"] == beside["id"]


def _last_table(page: list[Block], facing: list[Block]) -> Block | None:
    """The last table block of the page, when only skippable blocks follow it."""
    for index in range(len(page) - 1, -1, -1):
        if _is_table(page[index]):
            if all(_skippable(other, page[index], facing) for other in page[index + 1 :]):
                return page[index]
            return None
    return None


def _first_table(page: list[Block], facing: list[Block]) -> Block | None:
    """The first table block of the page, when only skippable blocks stand before it."""
    for index, block in enumerate(page):
        if _is_table(block):
            if all(_skippable(other, block, facing) for other in page[:index]):
                return block
            return None
    return None


def _continues(
    head: Block, before: Block, later: Block, page: list[Block], numbers: dict[str, str]
) -> bool:
    """Rule K: does `later`, first table of the next page, go on from `before` in `head`'s chain?

    Columns are compared with the part before, because text columns drift a little per page; the
    header text and the caption number with the first part, which holds them.
    """
    first = _table(before)
    second = _table(later)
    if first["source"] != second["source"] or first["cols"] != second["cols"]:
        return False
    if not _same_columns(first, second):
        return False
    if not _same_header(head, later, _table(head), second):
        return False
    return _captions_agree(page, later, numbers.get(head["id"]))


def _table(block: Block) -> Table:
    table = block["table"]
    if table is None:  # `_is_table` was checked by the caller
        raise ValueError(f"block {block['id']} holds no table")
    return table


def _same_columns(first: Table, second: Table) -> bool:
    ranges_a, ranges_b = first["col_x"], second["col_x"]
    if len(ranges_a) != first["cols"] or len(ranges_b) != second["cols"]:
        return False
    for (a0, a1), (b0, b1) in zip(ranges_a, ranges_b, strict=True):
        narrower = min(a1 - a0, b1 - b0)
        overlap = min(a1, b1) - max(a0, b0)
        if overlap <= 0 or overlap < MIN_COLUMN_OVERLAP * narrower:
            return False
    return True


def _same_header(head: Block, later: Block, first: Table, second: Table) -> bool:
    """No header rows on the later part, or the same header text as the first part."""
    count = second["header_rows"]
    if count == 0:
        return True
    return later["text"].split("\n")[:count] == head["text"].split("\n")[: first["header_rows"]]


def _repeated_rows(head: Block, later: Block, first: Table, second: Table) -> int:
    """Leading rows of a later part that print the header of the first part again.

    A drawn table of words has no header rows, so there its first rows are compared: the same words
    in at least two cells at the top of both parts are the header, and data rows must follow it.
    """
    if second["header_rows"] > 0 or first["header_rows"] > 0:
        return second["header_rows"]
    mine, theirs = later["text"].split("\n"), head["text"].split("\n")
    count = 0
    for row, other in zip(mine, theirs, strict=False):
        if _words(row) != _words(other):
            break
        count += 1
    if count > MAX_REPEATED_ROWS or count >= second["rows"]:
        return 0
    if count == 0 or sum(1 for cell in mine[0].split("\t") if cell.strip()) < 2:
        return 0
    return count


def _words(row: str) -> list[list[str]]:
    """The words of each cell, sorted: a PDF may print a cell's lines in another order."""
    return [sorted(cell.split()) for cell in row.split("\t")]


def _captions_agree(page: list[Block], later: Block, head_number: str | None) -> bool:
    """Every caption above `later` holds the head's caption number or says it goes on."""
    for block in page:
        if block is later:
            break
        if block["kind"] != "caption":
            continue
        info = block.get("caption")
        number = info["number"] if info is not None else None
        if CONTINUED.search(block["text"]):
            continue
        if number is None or head_number is None or number != head_number:
            return False
    return True


def _record(chain: list[Block]) -> None:
    """Write the chain record on every part; later parts take the head's column names."""
    head = chain[0]
    head_table = _table(head)
    names = list(head_table["columns"])
    for index, block in enumerate(chain):
        table = _table(block)
        previous = _table(chain[index - 1]) if index > 0 else None
        record: TableChain = {
            "head": head["id"],
            "part": index + 1,
            "parts": len(chain),
            "before": chain[index - 1]["id"] if index > 0 else None,
            "after": chain[index + 1]["id"] if index + 1 < len(chain) else None,
            "split_row": (
                previous is not None
                and "bottom" in previous.get("open", [])
                and "top" in table.get("open", [])
            ),
            "repeated_header": (_repeated_rows(head, block, head_table, table) if index > 0 else 0),
        }
        table["chain"] = record
        if index > 0 and any(names):
            table["columns"] = list(names)
