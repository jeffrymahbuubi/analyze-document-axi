"""Rule R7 (`pdf/references.py`): a labelled reference list keeps to its type size."""

from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.pdf.references import add_references
from helpers import make_block

PAGES: list[PageRecord] = [
    {"page": 1, "label": None, "width": 432.0, "height": 648.0, "rotation": 0, "blocks": 0}
]
LIST_SIZE = 7.5


def block(order: int, text: str, size: float = LIST_SIZE, kind: str = "text") -> Block:
    top = 20 + 12 * order
    return make_block(
        1,
        order,
        text,
        kind=kind,  # pyright: ignore[reportArgumentType]
        bbox=(72, top, 272, top + 10 * (text.count("\n") + 1)),
        size=size,
    )


def head() -> Block:
    return block(0, "REFERENCES", size=12, kind="heading")


def entry_of(b: Block) -> int:
    info = b.get("reference")
    assert info is not None, b["text"]
    return info["entry"]


def starts_of(b: Block) -> list[tuple[int, int, str | None]]:
    info = b.get("reference")
    assert info is not None, b["text"]
    return [(s["line"], s["entry"], s["label"]) for s in info["starts"]]


def test_biographies_after_the_last_entry_stay_text() -> None:
    entries = [block(n, f"[{n}] Author {n}, Title {n}.") for n in range(1, 46)]
    bios = [block(46 + n, f"Author {n} received the degree in 2001.", size=8) for n in range(3)]
    blocks = [head(), *entries, *bios]
    add_references(PAGES, blocks)
    assert [b["kind"] for b in bios] == ["text"] * 3
    assert all("reference" not in b for b in bios)
    assert [b["kind"] for b in entries] == ["reference"] * 45
    assert entry_of(entries[-1]) == 45
    assert starts_of(entries[-1]) == [(0, 45, "45")]


def test_continuation_in_the_lists_size_continues_the_entry() -> None:
    blocks = [
        head(),
        block(1, "[6] Six."),
        block(2, "[7] Seven starts here"),
        block(3, "and goes on without a label."),
        block(4, "[8] Eight."),
    ]
    add_references(PAGES, blocks)
    assert blocks[3]["kind"] == "reference"
    assert entry_of(blocks[3]) == entry_of(blocks[2]) == 2  # "[7]" is the second entry
    assert starts_of(blocks[3]) == []
    assert entry_of(blocks[4]) == 3


def test_list_without_labels_ignores_the_size() -> None:
    blocks = [
        head(),
        block(1, "Smith 2001. Title."),
        block(2, "Jones 2002. Another title.", size=8),
    ]
    add_references(PAGES, blocks)
    assert [b["kind"] for b in blocks[1:]] == ["reference", "reference"]


def test_a_skipped_block_between_two_entry_blocks_does_not_end_the_list() -> None:
    blocks = [
        head(),
        block(1, "[1] One starts here"),
        block(2, "A note in another size.", size=8),
        block(3, "and ends here."),
        block(4, "[2] Two."),
    ]
    add_references(PAGES, blocks)
    assert [b["kind"] for b in blocks[1:]] == ["reference", "text", "reference", "reference"]
    assert entry_of(blocks[3]) == 1
    assert entry_of(blocks[4]) == 2


def test_a_block_of_another_size_with_a_label_line_is_kept() -> None:
    blocks = [head(), block(1, "[1] One."), block(2, "[2] Two.", size=8)]
    add_references(PAGES, blocks)
    assert [b["kind"] for b in blocks[1:]] == ["reference", "reference"]
    assert entry_of(blocks[2]) == 2


def test_sizes_are_compared_in_half_points() -> None:
    blocks = [head(), block(1, "[1] One.", size=7.5), block(2, "tail of one", size=7.6)]
    add_references(PAGES, blocks)
    assert blocks[2]["kind"] == "reference"
