"""Read a born-digital PDF with PyMuPDF: pages, labels, the outline, each page's lines and rules.

This is the only source file that imports `pymupdf` (design D12). It uses the text layer, the
straight lines drawn on a page (`get_cdrawings()`, besides the text), the boxes and content
digests of embedded images (`get_image_info()`), the box of every drawn path, renders one page
region to PNG (`render_region`), writes a redacted copy (`redact_pdf`, D14) and reads it back
(`probe_pdf`, D15): it never imports `pymupdf.layout` or `pymupdf4llm` or calls `to_markdown()`.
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
from analyze_document_axi.pdf.paths import MAX_RULE_THICKNESS as MAX_RULE_THICKNESS
from analyze_document_axi.pdf.paths import MIN_RULE_LENGTH as MIN_RULE_LENGTH
from analyze_document_axi.pdf.paths import Box, clip_box, read_drawings, read_rules
from analyze_document_axi.pdf.paths import Rule as Rule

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
class RawImage:
    """An embedded image shown on a page."""

    bbox: tuple[float, float, float, float]  # clipped to the page, 1 decimal, positive area
    digest: str  # hex hash of the image content


@dataclass
class RawPage:
    page: int  # 1-based physical index
    label: str | None
    width: float
    height: float
    rotation: int
    lines: list[RawLine]
    rules: list[Rule] = field(default_factory=list[Rule])  # empty on a rotated page
    images: list[RawImage] = field(default_factory=list[RawImage])  # empty on a rotated page
    # the box of every drawn path, clipped to the page, 1 decimal; empty on a rotated page
    drawings: list[tuple[float, float, float, float]] = field(
        default_factory=list[tuple[float, float, float, float]]
    )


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
    rules: list[Rule] = []
    images: list[RawImage] = []
    drawings: list[Box] = []
    if rotation == 0:
        paths = cast(Sequence[Mapping[str, Any]], page.get_cdrawings())  # one call per page (D17)
        rules = read_rules(paths, width, height)
        drawings = read_drawings(paths, width, height)
        images = _read_images(page, width, height)
    return RawPage(
        page=number,
        label=clean_text(label) or None,
        width=width,
        height=height,
        rotation=rotation,
        lines=lines,
        rules=rules,
        images=images,
        drawings=drawings,
    )


def _read_images(page: Any, width: float, height: float) -> list[RawImage]:
    """The embedded images shown on an unrotated page, with a hash of their content."""
    images: list[RawImage] = []
    for info in cast(Sequence[Mapping[str, Any]], page.get_image_info(hashes=True)):
        box = clip_box(cast(Sequence[float], info["bbox"]), width, height)
        if box is None or box[2] <= box[0] or box[3] <= box[1]:
            continue
        digest = info.get("digest") or b""
        images.append(RawImage(bbox=box, digest=bytes(digest).hex()))
    return images


def render_region(path: Path, page: int, bbox: Sequence[float], dpi: int) -> tuple[bytes, int, int]:
    """PNG bytes, pixel width and height of `bbox` (points, already padded) on 1-based `page`.

    Raises `CliError` (code 1) for a file that cannot be opened or a page out of range.
    """
    _silence_mupdf()
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise _not_a_pdf(path) from exc
    try:
        total = cast(int, doc.page_count)
        if not 1 <= page <= total:
            raise CliError(
                f"{path.name} has no page {page}",
                help=[f"Use a page from 1 to {total} of {path.name}"],
            )
        try:
            clip = pymupdf.Rect(*(float(v) for v in bbox))
            pix = doc.load_page(page - 1).get_pixmap(dpi=dpi, clip=clip, alpha=False)
            return cast(bytes, pix.tobytes("png")), int(pix.width), int(pix.height)
        except Exception as exc:
            raise CliError(
                f"Could not render page {page} of {path.name}: {exc}",
                help=[f"Run `{BIN} figure <job> <block-id> --image` with the indexed PDF"],
            ) from exc
    finally:
        doc.close()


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


# --- the redacted copy (add-redaction D14, D15) ---------------------------------------------------

INSET = 0.15  # a box loses this share of its height top and bottom: neighbours stay whole
GROW = 2.0  # points a block or cell box grows before a piece is searched inside it
_INFO = ("title", "author", "subject", "keywords", "creator", "producer", "creationDate", "modDate")


@dataclass(frozen=True)
class RedactTarget:
    """One line piece of a found value, as the text layer holds it, and its cell or block."""

    page: int  # 1-based
    text: str
    box: Box  # the fallback when the piece is not found inside it


@dataclass(frozen=True)
class RedactStats:
    pages: int
    boxes: int
    fallback_boxes: int
    metadata: int  # info fields and XML metadata that held something
    bookmarks: int
    links: int
    annotations: int
    form_fields: int
    embedded_files: int


@dataclass(frozen=True)
class PdfProbe:
    """What a written PDF still holds: text per page, metadata and leftover items."""

    pages: list[str]
    metadata: list[str]  # every non-empty info value and the XML metadata
    bookmarks: int
    links: int
    annotations: int
    form_fields: int
    embedded_files: int
    images: int  # embedded images, which no check reads
    object_hits: int  # value groups found in an object, a decompressed stream or the raw bytes


def _open_pdf(path: Path) -> Any:
    _silence_mupdf()
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise _not_a_pdf(path) from exc
    if doc.is_pdf:
        return doc
    doc.close()
    raise _not_a_pdf(path)


def redact_pdf(
    source: Path, out: Path, targets: Sequence[RedactTarget], terms: Sequence[str]
) -> RedactStats:
    """Write a copy of `source` at `out` without the text of `targets` and `terms`, black boxes
    in its place. A piece is searched inside its box, else its whole box is a fallback box; every
    term is searched on the whole page (a rotated page gets only that). Annotations, form fields,
    links, bookmarks, metadata and attachments go too. `source` is only read; `out` is written
    to a temporary file and renamed. `CliError` (code 1) for a file that does not open or is
    encrypted."""
    doc = _open_pdf(source)
    temporary = out.with_name(f".{out.name}.tmp")
    try:
        if doc.needs_pass or doc.is_encrypted:
            raise CliError(
                f"{source.name} is encrypted: a redacted copy would not be a faithful one",
                help=[f"Remove the encryption, then run `{BIN} index <pdf>` again"],
            )
        removed, boxes, fallbacks = _remove_extras(doc), 0, 0
        for number, page in enumerate(doc, start=1):
            found, fell = _boxes(page, [t for t in targets if t.page == number], terms)
            for rect in found:
                page.add_redact_annot(rect, fill=(0, 0, 0), cross_out=False)
            if found:
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                    text=pymupdf.PDF_REDACT_TEXT_REMOVE,
                )
            boxes, fallbacks = boxes + len(found), fallbacks + fell
        doc.scrub(hidden_text=False)
        doc.set_toc([])
        doc.save(temporary, garbage=4, deflate=True, clean=True)
        temporary.replace(out)
        return RedactStats(doc.page_count, boxes, fallbacks, *removed)
    except CliError:
        raise
    except Exception as exc:
        raise CliError(
            f"Could not write the redacted PDF: {exc}",
            help=[f"Run `{BIN} redact <job> --pdf-out <file>.pdf` with a PDF that opens normally"],
        ) from exc
    finally:
        doc.close()
        temporary.unlink(missing_ok=True)


def _info_values(doc: Any) -> list[str]:
    info = cast(Mapping[str, Any], doc.metadata or {})
    return [str(info[key]) for key in _INFO if info.get(key)]


def _remove_extras(doc: Any) -> tuple[int, int, int, int, int, int]:
    """Delete annotations and form fields (`scrub` keeps them); count what the copy loses."""
    xml = 1 if doc.xref_xml_metadata() else 0
    bookmarks, links, annotations, fields = len(doc.get_toc(simple=True)), 0, 0, 0
    for page in doc:
        links += len(page.get_links())
        for widget in list(page.widgets() or []):
            page.delete_widget(widget)
            fields += 1
        for annot in list(page.annots() or []):
            page.delete_annot(annot)
            annotations += 1
    return len(_info_values(doc)) + xml, bookmarks, links, annotations, fields, doc.embfile_count()


def _inset(rect: Any) -> Any:
    margin = INSET * (rect.y1 - rect.y0)
    return pymupdf.Rect(rect.x0, rect.y0 + margin, rect.x1, rect.y1 - margin)


def _search(page: Any, text: str, clip: Any) -> list[Any]:
    spaced = " ".join(text.split())
    return list(page.search_for(spaced, clip=clip)) if spaced else []


def _boxes(
    page: Any, targets: Sequence[RedactTarget], terms: Sequence[str]
) -> tuple[list[Any], int]:
    """The boxes of one page, deduplicated, and how many of them are fallback boxes."""
    found: dict[tuple[int, ...], Any] = {}
    fallbacks: set[tuple[int, ...]] = set()

    def add(rect: Any) -> tuple[int, ...]:
        box = _inset(rect)
        key = tuple(round(v) for v in box)
        found.setdefault(key, box)
        return key

    if page.rotation == 0:
        for target in targets:
            box = pymupdf.Rect(*target.box)
            grown = pymupdf.Rect(box.x0 - GROW, box.y0 - GROW, box.x1 + GROW, box.y1 + GROW)
            hits = _search(page, target.text, grown)
            for rect in hits or [box]:
                key = add(rect)
                if not hits:
                    fallbacks.add(key)
    for term in terms:
        for rect in _search(page, term, None):
            add(rect)
    return list(found.values()), len(fallbacks)


def probe_pdf(path: Path, patterns: Sequence[re.Pattern[bytes]]) -> PdfProbe:
    """Read a written PDF again. A pattern (one value, in its spellings) is an object hit when it
    matches an object, a decompressed stream or the raw file."""
    doc = _open_pdf(path)
    try:
        metadata = _info_values(doc)
        if doc.xref_xml_metadata():
            metadata.append(
                bytes(doc.xref_stream(doc.xref_xml_metadata())).decode("utf-8", "replace")
            )
        hay = [path.read_bytes()] + [
            b for xref in range(-1, doc.xref_length()) for b in _bytes(doc, xref)
        ]
        return PdfProbe(
            pages=[cast(str, page.get_text()) for page in doc],
            metadata=metadata,
            bookmarks=len(doc.get_toc(simple=True)),
            links=sum(len(page.get_links()) for page in doc),
            annotations=sum(len(list(page.annots() or [])) for page in doc),
            form_fields=sum(len(list(page.widgets() or [])) for page in doc),
            embedded_files=doc.embfile_count(),
            images=len({img[0] for page in doc for img in page.get_images(full=True)}),
            object_hits=sum(1 for p in patterns if any(p.search(h) for h in hay)),
        )
    finally:
        doc.close()


def _bytes(doc: Any, xref: int) -> list[bytes]:
    """The source of one object and, for a stream, its decompressed bytes."""
    try:
        stream = (
            bytes(doc.xref_stream(xref) or b"") if xref > 0 and doc.xref_is_stream(xref) else b""
        )
        return [str(doc.xref_object(xref)).encode("utf-8", "replace"), stream]
    except Exception:
        return []  # a broken object holds nothing that can be searched
