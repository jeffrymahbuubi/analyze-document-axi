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
from typing import Any, Literal, TypedDict

SCHEMA = "analyze-document-axi/job/v1"
# bumped by any change to extraction flags, block formation, block ids or the structure pass
EXTRACT_SCHEMA = 5
DEFAULT_MAX_TOKENS, MIN_MAX_TOKENS, MAX_MAX_TOKENS = 4000, 500, 20000

BlockKind = Literal["text", "heading", "code", "table"]
Furniture = Literal["header", "footer"]
TocSource = Literal["bookmarks", "bookmarks+headings", "heuristic", "none"]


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


class PageRecord(TypedDict):
    page: int  # 1-based physical index
    label: str | None  # printed label from the PDF's page-label table
    width: float
    height: float
    rotation: int
    blocks: int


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
    source: Literal["geometry", "rulings"]


class Block(TypedDict):
    id: str
    page: int
    order: int  # index on its page
    kind: BlockKind
    bbox: list[float]
    text: str
    lines: int
    font: FontInfo
    furniture: Furniture | None
    level: int | None
    section: str | None
    whitespace: Literal["text-layer", "geometry"] | None
    table: Table | None  # None unless kind == "table"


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
    source: Literal["bookmark", "heuristic"]
    anchor: Literal["matched", "page", "heading"]
    start: int  # global block indices, subtree span [start, end)
    end: int


class Manifest(TypedDict):
    schema: str
    extract_schema: int
    tool_version: str
    job: str
    status: Literal["done"]
    created_at: str  # UTC ISO 8601
    seconds: float
    source: dict[str, Any]  # path, name, size_bytes, sha256
    pdf: dict[str, Any]  # page_count, title, author, has_outline, has_page_labels
    extractor: dict[str, Any]  # name "pymupdf", version, mupdf, text_flags
    toc_source: TocSource
    # pages_without_text, blocks, code_blocks, furniture_blocks, sections, dropped_bookmarks
    counts: dict[str, int]


# --- helpers -------------------------------------------------------------------------------------


def block_id(pdf_sha256: str, page: int, order: int, bbox: Sequence[float]) -> str:
    """Stable block id (D5): depends on the file hash, extraction schema, page, order and box."""
    x0, y0, x1, y1 = bbox
    key = f"{pdf_sha256}|{EXTRACT_SCHEMA}|{page}|{order}|{x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}"
    return "b" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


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
