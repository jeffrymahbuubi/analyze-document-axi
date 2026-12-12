"""Read a born-digital PDF with PyMuPDF: pages, labels, the outline, each page's lines and rules.

This is the only source file that imports `pymupdf` (design D12). It uses the text layer and the
straight lines drawn on a page (`get_cdrawings()`, besides the text): it never imports
`pymupdf.layout` or `pymupdf4llm` and never calls `to_markdown()`.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pymupdf

from analyze_document_axi.contracts import CliError, OutlineEntry
from analyze_document_axi.output import BIN

# D2: keep runs of spaces and clip to the media box; no dehyphenation, no images, creator order.
# Ligatures are expanded because TEXT_PRESERVE_LIGATURES is off.
TEXT_FLAGS = cast(int, pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP)
_FLAG_MONO = cast(int, pymupdf.TEXT_FONT_MONOSPACED)
_FLAG_BOLD = cast(int, pymupdf.TEXT_FONT_BOLD)

# D4 rule 1, plus: "code" must not match "Unicode"; "console" covers Lucida Console.
MONO_FONT_PATTERN = re.compile(r"mono|courier|consolas|menlo|typewriter|console|(?<!uni)code", re.I)
_BOLD_NAME = re.compile(r"bold|black|heavy", re.I)
_SURROGATES = re.compile("[\ud800-\udfff]")


@dataclass(frozen=True)
class RawLine:
    """One text line as MuPDF gives it; `group` is the index of its MuPDF block on the page."""

    text: str
    bbox: tuple[float, float, float, float]
    font: str
    size: float
    bold: bool
    mono: bool
    group: int
    rebuilt: bool = False  # gaps inside this mono row were rebuilt from positions (pdf/rows.py)


# Two lines of one MuPDF block share a row when their boxes overlap vertically by at least
# this share of the lower box.
SAME_ROW_OVERLAP = 0.5


def same_row(a: RawLine, b: RawLine) -> bool:
    """True when two lines of one MuPDF block sit on the same text row (geometry only)."""
    if a.group != b.group:
        return False
    overlap = min(a.bbox[3], b.bbox[3]) - max(a.bbox[1], b.bbox[1])
    lower = min(a.bbox[3] - a.bbox[1], b.bbox[3] - b.bbox[1])
    return lower > 0 and overlap >= SAME_ROW_OVERLAP * lower


@dataclass(frozen=True)
class Rule:
    """A drawn straight line, horizontal (`y0 == y1`) or vertical (`x0 == x1`), in page points."""

    x0: float
    y0: float
    x1: float
    y1: float


# A drawn line is a rule when it is straight, axis-parallel, at least this long (pt) and at most
# this thick (pt); add-table-rulings, "Reader rule".
MIN_RULE_LENGTH = 8.0
MAX_RULE_THICKNESS = 2.0


@dataclass
class RawPage:
    page: int  # 1-based physical index
    label: str | None
    width: float
    height: float
    rotation: int
    lines: list[RawLine]
    rules: list[Rule] = field(default_factory=list[Rule])  # empty on a rotated page


@dataclass
class PdfContent:
    pages: list[RawPage]
    outline: list[OutlineEntry]
    pdf: dict[str, Any]  # page_count, title, author, has_outline, has_page_labels
    extractor: dict[str, Any]  # name, version, mupdf, text_flags


def clean_text(text: str) -> str:
    """Replace lone surrogates, which a UTF-8 write cannot encode, with U+FFFD."""
    return _SURROGATES.sub("�", text)


def is_mono(font: str, flags: int) -> bool:
    return bool(flags & _FLAG_MONO) or MONO_FONT_PATTERN.search(font) is not None


def is_bold(font: str, flags: int) -> bool:
    return bool(flags & _FLAG_BOLD) or _BOLD_NAME.search(font) is not None


def read_pdf(path: Path, on_page: Callable[[int, int], None] | None = None) -> PdfContent:
    """Read the whole text layer. `on_page(done, total)` is called after each page.

    Raises `CliError` (code 1) for a missing file, a non-PDF, a password-protected PDF and a PDF
    without any text layer.
    """
    if not path.is_file():
        raise CliError(
            f"File not found: {path.name}",
            help=[f"Run `{BIN} index <pdf>` with the path of an existing PDF"],
        )
    _silence_mupdf()
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise _not_a_pdf(path) from exc
    try:
        if not doc.is_pdf:
            raise _not_a_pdf(path)
        if doc.needs_pass:
            raise CliError(
                f"{path.name} is password-protected",
                help=[
                    "Remove the password, then run the command again",
                    f"Run `{BIN} index <pdf>` with the unlocked PDF",
                ],
            )
        try:
            return _read_open_pdf(doc, path, on_page)
        except CliError:
            raise
        except Exception as exc:
            raise CliError(
                f"Could not read {path.name}: {exc}",
                help=[f"Run `{BIN} index <pdf>` with a PDF that opens in a PDF viewer"],
            ) from exc
    finally:
        doc.close()


def _not_a_pdf(path: Path) -> CliError:
    return CliError(
        f"{path.name} is not a readable PDF file",
        help=[f"Run `{BIN} index <pdf>` with a born-digital PDF file"],
    )


def _silence_mupdf() -> None:
    """MuPDF prints its own diagnostics to stdout by default; stdout holds only TOON."""
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_display_warnings(False)


def _read_open_pdf(doc: Any, path: Path, on_page: Callable[[int, int], None] | None) -> PdfContent:
    total = cast(int, doc.page_count)
    pages: list[RawPage] = []
    for index in range(total):
        pages.append(_read_page(doc.load_page(index), index + 1))
        if on_page is not None:
            on_page(index + 1, total)
    if not any(line.text.strip() for page in pages for line in page.lines):
        raise CliError(
            f"{path.name} has no text layer; scanned PDFs are not supported yet",
            help=[
                "Only PDFs whose text can be selected can be indexed for now",
                f"Run `{BIN} index <pdf>` with a PDF whose text can be selected",
            ],
        )
    outline = _read_outline(doc)
    metadata = cast(Mapping[str, Any], doc.metadata or {})
    pdf: dict[str, Any] = {
        "page_count": total,
        "title": clean_text(str(metadata.get("title") or "")) or None,
        "author": clean_text(str(metadata.get("author") or "")) or None,
        "has_outline": bool(outline),
        "has_page_labels": any(page.label for page in pages),
    }
    extractor: dict[str, Any] = {
        "name": "pymupdf",
        "version": str(pymupdf.__version__),
        "mupdf": str(pymupdf.mupdf_version),
        "text_flags": TEXT_FLAGS,
    }
    return PdfContent(pages=pages, outline=outline, pdf=pdf, extractor=extractor)


def _read_outline(doc: Any) -> list[OutlineEntry]:
    rows = cast(Sequence[Sequence[Any]], doc.get_toc(simple=True))
    return [
        {"level": int(row[0]), "title": clean_text(str(row[1])), "page": int(row[2])}
        for row in rows
    ]


def _read_page(page: Any, number: int) -> RawPage:
    data = cast(Mapping[str, Any], page.get_text("dict", flags=TEXT_FLAGS, sort=False))
    lines: list[RawLine] = []
    for group, block in enumerate(cast(Sequence[Mapping[str, Any]], data["blocks"])):
        if block.get("type") != 0:
            continue
        for line in cast(Sequence[Mapping[str, Any]], block["lines"]):
            raw = _read_line(line, group)
            if raw is not None:
                lines.append(raw)
    label = str(page.get_label() or "")
    width = round(float(data["width"]), 1)
    height = round(float(data["height"]), 1)
    rotation = int(page.rotation)
    return RawPage(
        page=number,
        label=clean_text(label) or None,
        width=width,
        height=height,
        rotation=rotation,
        lines=lines,
        rules=_read_rules(page, width, height) if rotation == 0 else [],
    )


_Box = tuple[float, float, float, float]


def _read_rules(page: Any, width: float, height: float) -> list[Rule]:
    """The straight, axis-parallel lines drawn on an unrotated page, in drawing order."""
    rules: list[Rule] = []
    for path in cast(Sequence[Mapping[str, Any]], page.get_cdrawings()):
        stroked = "s" in str(path.get("type", ""))
        for item in cast(Sequence[Sequence[Any]], path.get("items", ())):
            for box in _candidate_boxes(item, stroked):
                rule = _as_rule(box, width, height)
                if rule is not None:
                    rules.append(rule)
    return rules


def _candidate_boxes(item: Sequence[Any], stroked: bool) -> list[_Box]:
    kind = item[0]
    if kind == "l":
        (ax, ay), (bx, by) = item[1], item[2]
        return [(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))]
    if kind != "re":
        return []
    x0, y0, x1, y1 = (float(v) for v in item[1])
    x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    if min(x1 - x0, y1 - y0) <= MAX_RULE_THICKNESS:
        return [(x0, y0, x1, y1)]
    if stroked:
        return [(x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)]
    return []


def _as_rule(box: _Box, width: float, height: float) -> Rule | None:
    x0, y0, x1, y1 = max(box[0], 0.0), max(box[1], 0.0), min(box[2], width), min(box[3], height)
    if x1 < x0 or y1 < y0:
        return None
    if y1 - y0 <= MAX_RULE_THICKNESS and x1 - x0 >= MIN_RULE_LENGTH:
        y = round((y0 + y1) / 2, 1)
        return Rule(round(x0, 1), y, round(x1, 1), y)
    if x1 - x0 <= MAX_RULE_THICKNESS and y1 - y0 >= MIN_RULE_LENGTH:
        x = round((x0 + x1) / 2, 1)
        return Rule(x, round(y0, 1), x, round(y1, 1))
    return None


def _read_line(line: Mapping[str, Any], group: int) -> RawLine | None:
    spans = cast(Sequence[Mapping[str, Any]], line["spans"])
    if not spans:
        return None
    text = clean_text("".join(str(span["text"]) for span in spans))
    inked = [s for s in spans if str(s["text"]).strip()] or list(spans)
    mono = bool(str(text).strip()) and all(is_mono(str(s["font"]), int(s["flags"])) for s in inked)
    main = max(inked, key=lambda s: len(str(s["text"]).strip()))  # first span wins a tie
    x0, y0, x1, y1 = (float(v) for v in cast(Sequence[float], line["bbox"]))
    return RawLine(
        text=text,
        bbox=(x0, y0, x1, y1),
        font=str(main["font"]),
        size=round(float(main["size"]), 2),
        bold=is_bold(str(main["font"]), int(main["flags"])),
        mono=mono,
        group=group,
    )
