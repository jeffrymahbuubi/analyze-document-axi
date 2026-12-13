"""Plan the parts of the pack: which blocks go into which file (rules P1-P6).

Imports `contracts` and `pack.render` only. A part's size is `est_tokens` (characters / 4, rounded
up) of its whole file text, which ends with one newline instead of the blank line every item ends
with; the planner counts characters and drops that one character when it tests a size.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from analyze_document_axi.contracts import Block, PageRecord, Section
from analyze_document_axi.pack.render import render_block, unit_count

MAX_HEADING_HASHES = 6


@dataclass(frozen=True)
class Part:
    number: int
    text: str
    first_page: int
    last_page: int
    sections: tuple[str, ...]  # ids whose heading line is in this part
    blocks: int  # body blocks that start in this part
    citations: int  # citation lines in this part


@dataclass(frozen=True)
class _Item:
    """Lead lines plus a block, or a piece of one (P3)."""

    block: Block
    first: int
    last: int
    lead: str
    section_ids: tuple[str, ...]
    level_one: bool
    starts_block: bool
    text: str  # lead lines plus the rendered block or piece


def _item(
    block: Block,
    first: int,
    last: int,
    *,
    lead: str = "",
    section_ids: tuple[str, ...] = (),
    level_one: bool = False,
    starts_block: bool = True,
) -> _Item:
    text = lead + render_block(block, first, last)
    return _Item(block, first, last, lead, section_ids, level_one, starts_block, text)


def plan_parts(
    blocks: Sequence[Block],
    sections: Sequence[Section],
    pages: Sequence[PageRecord],
    *,
    job_id: str,
    name: str,
    max_tokens: int,
) -> list[Part]:
    """Cut the body of the document into parts of at most `max_tokens` tokens (P1-P6).

    A document without body blocks gives no part.
    """
    items = _items(blocks, sections, pages)
    runs = _runs(items)
    planner = _Planner(job_id, name, max_tokens)
    for index, item in enumerate(items):
        planner.place(item, runs.get(index))
    planner.close()
    return planner.parts


def _items(
    blocks: Sequence[Block], sections: Sequence[Section], pages: Sequence[PageRecord]
) -> list[_Item]:
    """P1 and P2: the body blocks in stored order, each with its lead lines."""
    labels = {p["page"]: p["label"] for p in pages}
    out: list[_Item] = []
    next_section = 0
    previous_page: int | None = None
    previous_label: str | None = None
    for index, block in enumerate(blocks):
        if block["furniture"]:
            continue
        lead: list[str] = []
        ids: list[str] = []
        level_one = False
        while next_section < len(sections) and sections[next_section]["start"] <= index:
            section = sections[next_section]
            next_section += 1
            hashes = "#" * min(section["level"] + 1, MAX_HEADING_HASHES)
            title = " ".join(section["title"].split())
            lead.append(f"{hashes} {section['id']} {title}\n\n")
            ids.append(section["id"])
            level_one = level_one or section["level"] == 1
        loc = block.get("loc")
        if loc is not None:  # an EPUB block: the printed page changes where its label changes
            if loc["label"] is not None and loc["label"] != previous_label:
                lead.append(f"<!-- printed page {loc['label']} -->\n")
            previous_label = loc["label"]
        else:
            label = labels.get(block["page"])
            if label and block["page"] != previous_page:
                lead.append(f"<!-- p{block['page']} = printed page {label} -->\n")
        previous_page = block["page"]
        out.append(
            _item(
                block,
                0,
                unit_count(block),
                lead="".join(lead),
                section_ids=tuple(ids),
                level_one=level_one,
            )
        )
    return out


def _runs(items: list[_Item]) -> dict[int, int]:
    """For each item with a heading line: characters from it up to the next such item."""
    runs: dict[int, int] = {}
    total = 0
    for index in range(len(items) - 1, -1, -1):
        total += len(items[index].text)
        if items[index].section_ids:
            runs[index] = total
            total = 0
    return runs


def _header(number: int, job_id: str, name: str) -> str:
    """P6."""
    return (
        f"# Part {number}: {name}\n\n"
        f"Job {job_id}. Cite a block as [p<page> <block id>] and a table cell as "
        f"[p<page> <block id> r<row>c<col>].\n"
        f"Check a citation with `analyze-document-axi page {job_id} --page <page>`.\n\n"
    )


class _Planner:
    def __init__(self, job_id: str, name: str, max_tokens: int) -> None:
        self.job_id = job_id
        self.name = name
        self.max_tokens = max_tokens
        self.parts: list[Part] = []
        self.current: list[_Item] = []
        self.chars = len(self._header())  # header plus the items of the current part

    def _header(self) -> str:
        return _header(len(self.parts) + 1, self.job_id, self.name)

    def _fits(self, chars: int) -> bool:
        return chars - 1 <= 4 * self.max_tokens  # est_tokens of the file text, minus the blank

    def place(self, item: _Item, run: int | None) -> None:
        """P4 and P5: put an item into the current part, or into new ones."""
        pending: _Item | None = item
        while pending is not None:
            item, pending = pending, None
            if self.current and self._breaks(item, run):
                self.close()
            run = None  # a run belongs to the first piece only
            if not self._fits(self.chars + len(item.text)):  # an empty part, see `_breaks` (c)
                item, pending = self._cut(item)
            self.current.append(item)
            self.chars += len(item.text)

    def _breaks(self, item: _Item, run: int | None) -> bool:
        half_full = -(-(self.chars - 1) // 4) * 2 >= self.max_tokens
        if item.level_one and half_full:  # (a)
            return True
        if (  # (b): the run does not fit the room left but fits an empty part
            run is not None
            and not self._fits(self.chars + run)
            and self._fits(len(self._header()) + run)
        ):
            return True
        return not self._fits(self.chars + len(item.text))  # (c)

    def _cut(self, item: _Item) -> tuple[_Item, _Item | None]:
        """P5: the most leading units that fit an empty part, at least one; and the rest."""
        block, count = item.block, item.last
        table = block["table"]
        least = item.first + 1
        if table is not None and item.first < table["header_rows"]:
            least = table["header_rows"] + 1  # the header rows and one data row
        low, high = min(least, count), count
        while low < high:  # the largest `last` in [least, count] that fits, else `least`
            mid = (low + high + 1) // 2
            piece = _item(block, item.first, mid, lead=item.lead)
            if self._fits(len(self._header()) + len(piece.text)):
                low = mid
            else:
                high = mid - 1
        if low == count:
            return item, None
        head = _item(
            block,
            item.first,
            low,
            lead=item.lead,
            section_ids=item.section_ids,
            level_one=item.level_one,
            starts_block=item.starts_block,
        )
        return head, _item(block, low, count, starts_block=False)

    def close(self) -> None:
        if self.current:
            number = len(self.parts) + 1
            text = (self._header() + "".join(i.text for i in self.current))[:-1]
            self.parts.append(
                Part(
                    number=number,
                    text=text,  # one newline at the end instead of a blank line
                    first_page=self.current[0].block["page"],
                    last_page=self.current[-1].block["page"],
                    sections=tuple(s for i in self.current for s in i.section_ids),
                    blocks=sum(1 for i in self.current if i.starts_block),
                    citations=len(self.current),
                )
            )
        self.current = []
        self.chars = len(self._header())
