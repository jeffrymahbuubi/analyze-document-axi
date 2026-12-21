"""Shared contracts: constants, errors, helpers and the shapes of the stored artifacts.

Imports the standard library only, so every other module (and every unit) may depend on it.
Bounding boxes are `[x0, y0, x1, y1]` in PDF points, origin top-left of the unrotated page.
"""

import contextlib
import hashlib
import json
import math
import os
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict

SCHEMA = "analyze-document-axi/job/v1"
# bumped by any change to extraction flags, block formation or the structure pass
EXTRACT_SCHEMA = 14
# version of the id rule of `block_id`, hashed into every PDF block id; bumped only when that rule
# changes, so that a block that stays in place keeps its id when its job is rebuilt
ID_SCHEMA = 7
# the same for EPUB jobs: bumped by any change to EPUB block formation, ids or sections
EPUB_EXTRACT_SCHEMA = 1
DEFAULT_MAX_TOKENS, MIN_MAX_TOKENS, MAX_MAX_TOKENS = 4000, 500, 20000

BlockKind = Literal[
    "text", "heading", "code", "table", "caption", "figure", "footnote", "reference"
]
Graphics = Literal["image", "drawing", "mixed"]
Furniture = Literal["header", "footer"]
SourceFormat = Literal["pdf", "epub"]
TocSource = Literal[
    "bookmarks", "bookmarks+headings", "heuristic", "none", "nav", "ncx", "headings"
]


class CliError(Exception):
    """A user-facing failure. `code` 1 = error, 2 = usage error."""

    def __init__(self, message: str, *, help: Sequence[str] = (), code: int = 1) -> None:
        super().__init__(message)
        self.message = message
        self.help: list[str] = list(help)
        self.code = code


@dataclass
class Payload:
    """What every command returns; `cli.py` renders it."""

    data: dict[str, Any]  # key order = output order
    rows_key: str | None = None  # key in data holding the list the budget may shorten
    total: int | None = None  # rows matching before --limit/--offset
    offset: int = 0
    help: list[str] = field(default_factory=list[str])
    exit_code: int = 0


# --- stored artifact shapes ----------------------------------------------------------------------


class FontInfo(TypedDict):
    name: str
    size: float
    bold: bool
    mono: bool


# the font of a block that has none: a figure block, every block of an EPUB job
NO_FONT: FontInfo = {"name": "", "size": 0.0, "bold": False, "mono": False}


class PageRecord(TypedDict):
    page: int  # 1-based physical index
    label: str | None  # printed label from the PDF's page-label table
    width: float | None  # None on an EPUB page (no size)
    height: float | None
    rotation: int
    blocks: int
    href: NotRequired[str]  # EPUB: container path of the content document


Edge = Literal["top", "bottom"]


class TableChain(TypedDict):
    """Where a table block stands in a table that continues over page breaks."""

    head: str  # block id of the first part
    part: int  # 1-based
    parts: int
    before: str | None  # block id of the part before
    after: str | None
    split_row: bool  # the first row continues the last row of the part before
    repeated_header: int  # leading rows that repeat the head's header rows; 0 on the head


class TableCell(TypedDict):
    row: int  # 0-based
    col: int  # 0-based
    span: int  # number of columns the cell covers
    bbox: list[float]
    text: str  # never holds a tab or a newline


class Table(TypedDict):
    rows: int
    cols: int
    header_rows: int
    columns: list[str]  # one name per column, "" when none
    col_x: list[list[float]]
    cells: list[TableCell]
    source: Literal["geometry", "rulings", "hrules", "markup"]
    open: NotRequired[list[Edge]]  # ruled table: edges without a closing line; absent when none
    chain: NotRequired[TableChain]  # absent when the table does not continue


class FigureInfo(TypedDict):
    graphics: Graphics
    name: str | None  # "Figure 3"; None without a caption
    caption: str | None  # block id of the caption
    caption_page: int | None


class CaptionInfo(TypedDict):
    type: Literal["figure", "table", "listing"]
    name: str  # "Figure 3"
    number: str  # "3", "2.1", "B.1"
    target: str | None  # block id of the figure or table it names
    target_page: int | None


class FootnoteInfo(TypedDict):
    markers: list[str]  # "1", "†": the marks of the notes in the block, in order


class NoteLink(TypedDict):
    marker: str
    target: str  # id of the footnote block
    target_page: int


class ReferenceStart(TypedDict):
    line: int  # 0-based line of the block's text where the entry starts
    entry: int  # 1-based number of the entry in the document
    label: str | None  # "12" from "[12]" or "12.", "Knu84" from "[Knu84]"


class ReferenceInfo(TypedDict):
    entry: int  # the entry the block's first line belongs to
    starts: list[ReferenceStart]


class Locator(TypedDict):
    """Where a block of an EPUB job stands; a PDF block has its `bbox` instead."""

    href: str  # container path of the content document, "EPUB/ch02.xhtml"
    cfi: str  # "/6/8!/4/2/10"
    label: str | None  # printed page label in force at the start of the block
    src: NotRequired[str]  # figure block: container path of the image entry


class Block(TypedDict):
    id: str
    page: int
    order: int  # index on its page
    kind: BlockKind
    bbox: list[float]  # [] on an EPUB block
    text: str
    lines: int
    font: FontInfo
    furniture: Furniture | None
    level: int | None
    section: str | None
    whitespace: Literal["text-layer", "geometry", "markup"] | None
    table: Table | None  # None unless kind == "table"
    figure: NotRequired[FigureInfo]  # only on a figure block
    caption: NotRequired[CaptionInfo]  # only on a caption block
    footnote: NotRequired[FootnoteInfo]  # only on a footnote block
    notes: NotRequired[list[NoteLink]]  # only on a block that holds a linked mark
    reference: NotRequired[ReferenceInfo]  # only on a reference block
    loc: NotRequired[Locator]  # only on a block of an EPUB job


class OutlineEntry(TypedDict):
    level: int
    title: str
    page: int  # 1-based; below 1 means the bookmark has no target


class Section(TypedDict):
    id: str
    level: int
    title: str
    parent: str | None
    page: int
    label: str | None
    source: Literal["bookmark", "heuristic", "nav", "heading"]
    anchor: Literal["matched", "page", "heading"]
    start: int  # global block indices, subtree span [start, end)
    end: int


class RedactionInfo(TypedDict):
    schema: str  # redact.types.REDACTION_SCHEMA
    source_job: str
    detectors: list[str]  # ["rules"] or ["rules", "model"]
    model: dict[str, str] | None  # {"repo": ..., "sha": ...}
    entities: dict[str, int]  # distinct values per entity type
    occurrences: int
    not_checked: list[str]


class Manifest(TypedDict):
    schema: str
    extract_schema: int
    tool_version: str
    job: str
    status: Literal["done"]
    created_at: str  # UTC ISO 8601
    seconds: float
    source: dict[str, Any]  # path, name, size_bytes, sha256
    format: NotRequired[SourceFormat]  # absent means "pdf"
    pdf: NotRequired[dict[str, Any]]  # page_count, title, author, has_outline, has_page_labels
    # version, page_count, title, author, language, has_nav, has_ncx, has_page_labels
    epub: NotRequired[dict[str, Any]]
    extractor: dict[str, Any]  # name "pymupdf", version, mupdf, text_flags
    toc_source: TocSource
    # pages_without_text, blocks, code_blocks, furniture_blocks, sections, dropped_bookmarks
    counts: dict[str, int]
    redaction: NotRequired[RedactionInfo]  # only on a redacted job


# --- helpers -------------------------------------------------------------------------------------


def block_id(pdf_sha256: str, page: int, order: int, bbox: Sequence[float]) -> str:
    """Stable block id (D5): depends on the file hash, the id version, page, order and box."""
    x0, y0, x1, y1 = bbox
    key = f"{pdf_sha256}|{ID_SCHEMA}|{page}|{order}|{x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}"
    return "b" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def epub_block_id(sha256: str, page: int, order: int, cfi: str) -> str:
    """Stable block id of an EPUB job: depends on file, EPUB schema, page, order and CFI."""
    key = f"{sha256}|epub{EPUB_EXTRACT_SCHEMA}|{page}|{order}|{cfi}"
    return "b" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def source_format(manifest: Manifest) -> SourceFormat:
    """`pdf` or `epub`; a manifest without the key was written for a PDF."""
    return manifest.get("format", "pdf")


def doc_info(manifest: Manifest) -> dict[str, Any]:
    """The record about the source document: the `epub` or the `pdf` record."""
    info = manifest.get("epub") if source_format(manifest) == "epub" else manifest.get("pdf")
    return info if info is not None else {}


def column_keys(table: Table) -> list[str]:
    """A unique, non-empty key per column: its name, else `c<n>`; a repeat gets ` (<n>)`."""
    keys: list[str] = []
    for number, name in enumerate(table["columns"], start=1):
        key = " ".join(name.split()) or f"c{number}"
        keys.append(f"{key} ({number})" if key in keys else key)
    return keys


def est_tokens(text: str) -> int:
    """Token estimate used for the output budget: ceil(chars / 4)."""
    return math.ceil(len(text) / 4)


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, data: Any) -> None:
    """Write `data` atomically: serialise first, write a temp file beside `path`, then replace."""
    payload = json.dumps(data, indent=1, ensure_ascii=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def _replace(src: Path, dst: Path) -> None:
    # Windows refuses to replace a file another process has open for a moment; retry briefly.
    for attempt in range(5):
        try:
            src.replace(dst)
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))
        else:
            return


def region_size(bbox: Sequence[float]) -> str:
    """Width x height of a box in whole points, such as `468x576`."""
    return f"{round(bbox[2] - bbox[0]):g}x{round(bbox[3] - bbox[1]):g}"
