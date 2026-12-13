"""Content documents to blocks (design D3, D9 to D13): one pass over the markup.

`html.parser` never resolves entities or DTDs and tolerates sloppy XHTML. The walker keeps an
element stack with child counts (the CFI steps), buffers running text until a block boundary and
emits blocks in document order. No network, no file access: a resource named by the markup is
only looked up in `DocContext.images`.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urlsplit

from analyze_document_axi.contracts import Block, BlockKind, CliError
from analyze_document_axi.epub.container import resolve_href
from analyze_document_axi.epub.tables import TableBuilder
from analyze_document_axi.epub.text import (
    BR,
    BlockSink,
    clean_code,
    collapse_inline,
    decode_document,
    expand_cdata,
    list_marker,
    normalize_newlines,
    squash,
)

__all__ = ["MAX_DEPTH", "DocContext", "DocResult", "decode_document", "read_document"]

_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_BLOCKS = _HEADINGS | {"p", "li", "dt", "dd", "pre", "figcaption", "caption"}
_CONTAINERS = frozenset(
    {"body", "div", "section", "article", "aside", "blockquote", "ul", "ol", "dl", "figure"}
    | {"main", "header", "footer", "nav", "details", "summary", "address", "form", "fieldset"}
    | {"center", "table"}
)
_SKIPPED = frozenset({"head", "script", "style", "template", "audio", "video", "object", "iframe"})
_VOID = frozenset(
    {"br", "hr", "img", "meta", "link", "input", "col", "wbr", "area", "base", "source", "embed"}
    | {"track", "param"}
)
MAX_DEPTH = 256  # elements nested deeper make a CFI of unbounded length: the document is refused
_BREAK_TYPES = frozenset({"pagebreak", "doc-pagebreak"})
_NOTE_TYPES = frozenset({"noteref", "doc-noteref"})


@dataclass(frozen=True)
class DocContext:
    sha256: str
    page: int
    href: str  # container path of the document
    cfi: str  # CFI of its spine item, "/6/4"
    breaks: Mapping[str, str]  # element id -> printed page label (from the page list)
    images: Mapping[str, str]  # container path -> media type of the image manifest items


@dataclass
class DocResult:
    blocks: list[Block]  # order, id, loc, level set; section None
    anchors: dict[str, int]  # element id -> index in blocks of the first block at or after it
    label: str | None  # label in force at the end of the document
    hidden: int  # hidden elements (not nested in another hidden one)
    remote: int  # resources named by a URL with a scheme or host (never fetched)


@dataclass
class _Image:
    """An image or inline drawing inside the text buffer."""

    cfi: str
    path: str | None  # image entry; None for an inline `svg`
    alt: str
    drawing: bool = False


@dataclass
class _Buf:
    """Running text waiting for the end of its block."""

    cfi: str
    kind: BlockKind
    tag: str  # the block element, "" for text directly inside a container
    label: str | None
    level: int | None
    items: list[str | _Image] = field(default_factory=list[str | _Image])


@dataclass(slots=True)
class _El:
    tag: str
    cfi: str
    children: int = 0
    list_no: int = 0  # ol: items so far
    active: bool = False  # went through a start handler (not hidden, not skipped)
    hidden: bool = False  # raised the hidden counter
    skip: bool = False  # raised the skip counter
    marker: bool = False  # page-break marker whose text is its label
    block: bool = False  # flush the text buffer when it closes
    # what its end must undo: figure, li, noteref, table (the one being built), nested (a table
    # inside a cell), cell, thead, caption (of the table being built)
    role: str = ""


def _types(attrs: Mapping[str, str]) -> set[str]:
    return set(attrs.get("epub:type", "").split()) | set(attrs.get("role", "").split())


def _is_hidden(attrs: Mapping[str, str]) -> bool:
    style = "".join(attrs.get("style", "").lower().split())
    return (
        "hidden" in attrs
        or attrs.get("aria-hidden", "").lower() == "true"
        or ("display:none" in style)
    )


class _Walker(HTMLParser):
    def __init__(self, ctx: DocContext, label: str | None) -> None:
        super().__init__(convert_charrefs=True)
        self.ctx = ctx
        self.label = label
        self.sink = BlockSink(ctx.sha256, ctx.page, ctx.href)
        self.hidden_roots = 0
        self.remote = 0
        self.stack: list[_El] = []
        self.open: Counter[str] = Counter()  # open elements by tag, so a stray end tag is O(1)
        self.lists: list[_El] = []  # the open ul and ol elements
        self.hidden = 0
        self.skip = 0
        self.pending_marker: str | None = None
        self.marker_text: list[str] | None = None
        self.table: TableBuilder | None = None
        self.nested = 0
        self.caption_open = False
        self.buf: _Buf | None = None

    # ---- tokens ---------------------------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if len(self.stack) >= MAX_DEPTH:
            raise CliError(
                f"{self.ctx.href} nests elements deeper than {MAX_DEPTH} levels; "
                "the document is not read"
            )
        a = {k: v or "" for k, v in attrs}
        cfi = self._child_cfi()
        if tag in _VOID:
            self._void(tag, a, cfi)
            return
        el = _El(tag, cfi)
        self.stack.append(el)
        self.open[tag] += 1
        self._classify(el, a)
        quiet = bool(self.hidden or self.skip)
        in_cells = self._in_cells()
        if not quiet and not in_cells and (tag in _BLOCKS or tag in _CONTAINERS):
            self._flush()
        if "id" in a:
            self.sink.note_id(a["id"])
        if quiet:
            return
        el.active = True
        if in_cells:
            self._start_in_table(el, a)
        else:
            self._start(el, a)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in _VOID or not self.open[tag]:
            return
        while True:
            el = self.stack.pop()
            self.open[el.tag] -= 1
            self._close(el)
            if el.tag == tag:
                return

    def handle_data(self, data: str) -> None:
        if self.marker_text is not None:
            self.marker_text.append(data)
        elif self.hidden or self.skip or not self.stack:
            return
        elif self._in_cells():
            if self.table is not None:
                self.table.add(data)
        elif self.buf is not None or data.strip():
            self._add(data)

    def finish(self) -> DocResult:
        self.close()
        while self.stack:
            self._close(self.stack.pop())
        self._flush()
        self.sink.finish()
        return DocResult(
            self.sink.blocks, self.sink.anchors, self.label, self.hidden_roots, self.remote
        )

    # ---- element start and end ------------------------------------------------------------

    def _child_cfi(self) -> str:
        if not self.stack:
            return f"{self.ctx.cfi}!"
        parent = self.stack[-1]
        parent.children += 1
        return f"{parent.cfi}/{parent.children * 2}"

    def _classify(self, el: _El, a: Mapping[str, str]) -> None:
        """Label from the page list, page-break markers, hidden and skipped elements."""
        if a.get("id") in self.ctx.breaks:
            self.label = self.ctx.breaks[a["id"]]
        quiet = bool(self.hidden or self.skip)
        if _types(a) & _BREAK_TYPES and not quiet:
            title = squash(a.get("title") or a.get("aria-label") or "")
            if title:
                self.label = title
            else:
                self.marker_text, el.marker = [], True
            el.skip = True
            self.skip += 1
        elif _is_hidden(a):
            if not quiet:
                self.hidden_roots += 1
            el.hidden = True
            self.hidden += 1
        elif el.tag in _SKIPPED or el.tag in ("svg", "math"):
            el.skip = True
            self.skip += 1
            if not quiet:
                self._inline_replacement(el, a)

    def _inline_replacement(self, el: _El, a: Mapping[str, str]) -> None:
        if el.tag == "svg" and not self._in_cells():
            self._add(_Image(el.cfi, None, "", drawing=True))
        elif el.tag == "math" and a.get("alttext"):
            self._add(a["alttext"])

    def _start(self, el: _El, a: Mapping[str, str]) -> None:
        tag = el.tag
        el.block = tag in _BLOCKS or tag in _CONTAINERS
        if tag == "table":
            self.table = TableBuilder(el.cfi, self.label)
            el.role = "table"
        elif tag == "figure":
            el.role = "figure"
            self.sink.open_figure()
        elif tag in ("ul", "ol"):
            el.role = "list"
            el.list_no = _int(a.get("start"), 1) - 1
            self.lists.append(el)
        elif tag in _BLOCKS:
            self._begin(el)
        elif tag == "a" and _types(a) & _NOTE_TYPES:
            el.role = "noteref"
            self._add("[^")

    def _begin(self, el: _El) -> None:
        tag = el.tag
        kind: BlockKind = "text"
        if tag in _HEADINGS:
            kind = "heading"
        elif tag == "pre":
            kind = "code"
        elif tag in ("figcaption", "caption"):
            kind = "caption"
        level = int(tag[1]) if tag in _HEADINGS else None
        self.buf = _Buf(el.cfi, kind, tag, self.label, level)
        if tag == "caption" and self.table is not None:
            el.role = "caption"
            self.caption_open = True
        if tag == "li":
            el.role = "li"
            owner = self.lists[-1] if self.lists else None
            if owner is not None and owner.tag == "ol":
                owner.list_no += 1
            self.pending_marker = list_marker(
                owner is not None and owner.tag == "ol",
                owner.list_no if owner is not None else 0,
                max(len(self.lists) - 1, 0),
            )

    def _start_in_table(self, el: _El, a: Mapping[str, str]) -> None:
        table, tag = self.table, el.tag
        if table is None:
            return
        if tag == "table":
            el.role = "nested"
            self.nested += 1
        elif self.nested:
            if tag in ("tr", "td", "th", "caption"):
                table.add(" ")
        elif tag == "caption":
            el.block = True
            self._begin(el)
        elif tag == "thead":
            el.role = "thead"
            table.set_head(True)
        elif tag == "tr":
            table.start_row(el.cfi)
        elif tag in ("td", "th"):
            el.role = "cell"
            table.start_cell(header=tag == "th", colspan=a.get("colspan"), rowspan=a.get("rowspan"))
        elif tag in _BLOCKS or tag in _CONTAINERS:
            el.role = "cellblock"  # block content inside a cell is one line: a space around it
            table.add(" ")

    def _close(self, el: _El) -> None:
        if el.hidden:
            self.hidden -= 1
        if el.skip:
            self.skip -= 1
        if el.marker and self.marker_text is not None:
            title = squash("".join(self.marker_text))
            self.marker_text = None
            if title:
                self.label = title
        if not el.active:
            return
        role = el.role
        if role == "nested":
            self.nested -= 1
        elif role == "cell" and self.table is not None:
            self.table.end_cell()
        elif role == "thead" and self.table is not None:
            self.table.set_head(False)
        elif role == "caption":
            self._flush()
            self.caption_open = False
        elif role == "cellblock" and self.table is not None:
            self.table.add(" ")
        elif role == "table":
            self._end_table(el)
        elif el.block:
            self._flush()
        if role == "noteref":
            self._add("]")
        elif role == "li":
            self.pending_marker = None
        elif role == "figure":
            self.sink.close_figure()
        elif role == "list":
            self.lists.pop()

    def _void(self, tag: str, a: Mapping[str, str], cfi: str) -> None:
        if not self.stack:
            return
        if "id" in a:
            self.sink.note_id(a["id"])
        if self.hidden or self.skip:
            return
        if _is_hidden(a):
            self.hidden_roots += 1
        elif tag == "br":
            if self._in_cells():
                self._add(" ")
            elif self.buf is not None:
                self._add("\n" if self.buf.kind == "code" else BR)
        elif tag == "img":
            self._image(a, cfi)

    def _image(self, a: Mapping[str, str], cfi: str) -> None:
        src, alt = a.get("src", "").strip(), a.get("alt", "")
        path = None
        if src:
            parts = urlsplit(src)
            if parts.scheme or parts.netloc:
                self.remote += 1
            else:
                resolved = resolve_href(self.ctx.href, src)[0]
                path = resolved if resolved in self.ctx.images else None
        if self._in_cells():
            self._add(alt)
        else:
            self._add(_Image(cfi, path, alt))

    # ---- the text buffer ------------------------------------------------------------------

    def _in_cells(self) -> bool:
        return self.table is not None and not self.caption_open

    def _add(self, item: str | _Image) -> None:
        if self._in_cells():
            if self.table is not None and isinstance(item, str):
                self.table.add(item)
            return
        if self.buf is None:  # text directly inside a container: the container's block
            self.buf = _Buf(self._container_cfi(), "text", "", self.label, None)
        self.buf.items.append(item)

    def _container_cfi(self) -> str:
        for el in reversed(self.stack):
            if el.tag in _BLOCKS or el.tag in _CONTAINERS or el.tag == "html":
                return el.cfi
        return self.stack[-1].cfi

    def _flush(self) -> None:
        buf, self.buf = self.buf, None
        if buf is None:
            return
        cfi, kind, label, items = buf.cfi, buf.kind, buf.label, buf.items
        raw = "".join(i for i in items if isinstance(i, str))
        if kind == "code":
            text = clean_code(raw)
            if text:
                self.sink.emit("code", text, cfi, label, markup=True)
            return
        images = [i for i in items if isinstance(i, _Image)]
        if kind == "text" and images and not collapse_inline(raw):
            for image in images:
                if image.path is not None or image.drawing:
                    self.sink.figure(image.cfi, label, image.path)
            return
        text = collapse_inline("".join(i if isinstance(i, str) else i.alt for i in items))
        if not text:
            return
        if kind == "text" and self.pending_marker:
            text, self.pending_marker = self.pending_marker + text, None
        if kind == "caption":
            index = self.sink.caption(text, cfi, label, buf.tag)
            if buf.tag == "caption" and self.table is not None:
                self.table.captions.append(index)
        else:
            self.sink.emit(kind, text, cfi, label, level=buf.level)

    def _end_table(self, el: _El) -> None:
        builder, self.table = self.table, None
        if builder is None:
            return
        built = builder.build()
        if built.table is not None:
            index = self.sink.emit("table", built.text, el.cfi, builder.label, table=built.table)
            for caption in builder.captions:
                self.sink.link(index, caption)
        else:
            for cfi, text in built.rows:
                self.sink.emit("text", text, cfi, builder.label)


def _int(value: str | None, default: int) -> int:
    try:
        return int(value or "")
    except ValueError:
        return default


def read_document(xhtml: str, ctx: DocContext, label: str | None) -> DocResult:
    """Blocks of one content document. `label` is the printed page label in force when the
    document starts (carried over from the previous one)."""
    walker = _Walker(ctx, label)
    walker.feed(expand_cdata(normalize_newlines(xhtml)))
    return walker.finish()
