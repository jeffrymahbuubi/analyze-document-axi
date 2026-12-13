"""Text rules of an EPUB content document (design D10): decoding, white space, code, captions,
and `BlockSink`, the store the content walker emits blocks into.

The functions work on strings and know no HTML. A line break inside running text travels as `BR`
until `collapse_inline` turns it into a newline.
"""

import codecs
import re
from dataclasses import dataclass, field
from typing import Literal

from analyze_document_axi.contracts import (
    NO_FONT,
    Block,
    BlockKind,
    CaptionInfo,
    FigureInfo,
    Locator,
    Table,
    epub_block_id,
)

BR = "\x00"  # a `<br>` in running text; the decoder removes real NUL characters

_DECLARED_ENCODING = re.compile(rb"""^\s*<\?xml[^>]*encoding=["']([A-Za-z0-9._-]+)["']""")
_SPACES = re.compile(r"[ \t\n\r\f\u00a0]+")
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.DOTALL)
# the label at the start of a caption: `Figure 4-1`, `Table 2.1`, `Fig. A.3`
_LABEL = re.compile(r"^((?i:Figure|Fig\.|Table))\s+((?:[A-Z]\.?)?\d+(?:[.-]\d+)*)")
_SOFT_HYPHEN = "\u00ad"


def normalize_newlines(text: str) -> str:
    """CRLF and CR to LF; NUL characters are dropped (they are no XML characters)."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace(BR, "")


def decode_document(data: bytes) -> str:
    """Text of a content document: BOM, else the XML declaration's encoding, else UTF-8 with
    replacement; line ends become LF."""
    if data.startswith(codecs.BOM_UTF8):
        text = data[len(codecs.BOM_UTF8) :].decode("utf-8", errors="replace")
    elif data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        text = data.decode("utf-16", errors="replace")
    else:
        match = _DECLARED_ENCODING.match(data)
        name = match.group(1).decode("ascii") if match else "utf-8"
        try:
            text = data.decode(name, errors="replace")
        except LookupError:
            text = data.decode("utf-8", errors="replace")
    return normalize_newlines(text.removeprefix("\ufeff"))


def expand_cdata(markup: str) -> str:
    """Replace each `<![CDATA[...]]>` section by its escaped text, so the HTML parser (which
    drops or misreads CDATA, depending on its version) sees plain character data."""
    if "<![CDATA[" not in markup:
        return markup
    return _CDATA.sub(
        lambda m: m.group(1).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
        markup,
    )


def squash(text: str) -> str:
    """White space runs (no-break spaces included) to one space, trimmed, soft hyphens removed."""
    return _SPACES.sub(" ", text.replace(_SOFT_HYPHEN, "")).strip()


def collapse_inline(raw: str) -> str:
    """Running text: each `BR` starts a new line, every line is squashed, empty lines at the ends
    are dropped (an empty line between two lines stays)."""
    lines = [squash(line) for line in raw.split(BR)]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return "\n".join(lines)


def clean_code(raw: str) -> str:
    """The text of a `pre`: exactly as written, apart from no-break spaces (to spaces), one
    leading line break and trailing white space."""
    text = raw.replace("\u00a0", " ")
    return text.removeprefix("\n").rstrip()


def list_marker(ordered: bool, number: int, depth: int) -> str:
    """`- ` or `<number>. `, indented two spaces per nesting level."""
    return "  " * depth + (f"{number}. " if ordered else "- ")


def caption_label(text: str) -> tuple[Literal["figure", "table"], str, str] | None:
    """(type, name, number) of the label that starts a caption, such as `Figure 4-1`; None
    when the text starts with no label."""
    match = _LABEL.match(text)
    if match is None:
        return None
    word, number = match.group(1), match.group(2)
    kind = "table" if word.lower().startswith("tab") else "figure"
    return kind, f"{word} {number}", number


@dataclass
class _Pairs:
    """Figure and caption blocks of one `figure` element that wait for their partner."""

    figs: list[int] = field(default_factory=list[int])
    caps: list[int] = field(default_factory=list[int])


class BlockSink:
    """Blocks of one document in order, the anchors of its element ids, and the links between
    figures or tables and their captions."""

    def __init__(self, sha256: str, page: int, href: str) -> None:
        self.sha256, self.page, self.href = sha256, page, href
        self.blocks: list[Block] = []
        self.anchors: dict[str, int] = {}
        self._pending: list[str] = []
        self._figures: list[_Pairs] = []

    def note_id(self, ident: str) -> None:
        """An element id: it maps to the next block emitted (or past the last one)."""
        self._pending.append(ident)

    def finish(self) -> None:
        for ident in self._pending:
            self.anchors.setdefault(ident, len(self.blocks))
        self._pending = []

    def open_figure(self) -> None:
        self._figures.append(_Pairs())

    def close_figure(self) -> None:
        self._figures.pop()

    def emit(
        self,
        kind: BlockKind,
        text: str,
        cfi: str,
        label: str | None,
        *,
        level: int | None = None,
        markup: bool = False,
        table: Table | None = None,
        src: str | None = None,
    ) -> int:
        index = len(self.blocks)
        loc: Locator = {"href": self.href, "cfi": cfi, "label": label}
        if src is not None:
            loc["src"] = src
        self.blocks.append(
            {
                "id": epub_block_id(self.sha256, self.page, index, cfi),
                "page": self.page,
                "order": index,
                "kind": kind,
                "bbox": [],
                "text": text,
                "lines": table["rows"] if table else text.count("\n") + 1,
                "font": NO_FONT.copy(),
                "furniture": None,
                "level": level,
                "section": None,
                "whitespace": "markup" if markup else None,
                "table": table,
                "loc": loc,
            }
        )
        for ident in self._pending:
            self.anchors.setdefault(ident, index)
        self._pending = []
        return index

    def figure(self, cfi: str, label: str | None, src: str | None) -> None:
        """A figure block: an image entry (`src`) or an inline drawing (`src` None)."""
        info: FigureInfo = {
            "graphics": "image" if src else "drawing",
            "name": None,
            "caption": None,
            "caption_page": None,
        }
        index = self.emit("figure", "", cfi, label, src=src)
        self.blocks[index]["figure"] = info
        if self._figures:
            self._figures[-1].figs.append(index)
            self._pair(self._figures[-1])

    def caption(self, text: str, cfi: str, label: str | None, element: str) -> int:
        """A caption block from a `figcaption` or a table `caption`; returns its index."""
        found = caption_label(text)
        info: CaptionInfo = {
            "type": found[0] if found else ("table" if element == "caption" else "figure"),
            "name": found[1] if found else "",
            "number": found[2] if found else "",
            "target": None,
            "target_page": None,
        }
        index = self.emit("caption", text, cfi, label)
        self.blocks[index]["caption"] = info
        if element == "figcaption" and self._figures:
            self._figures[-1].caps.append(index)
            self._pair(self._figures[-1])
        return index

    def _pair(self, pairs: _Pairs) -> None:
        while pairs.figs and pairs.caps:
            self.link(pairs.figs.pop(0), pairs.caps.pop(0))

    def link(self, target: int, caption: int) -> None:
        """Make the caption block and the figure or table block name each other."""
        block, cap_block = self.blocks[target], self.blocks[caption]
        cap = cap_block.get("caption")
        if cap is None:
            return
        cap["target"], cap["target_page"] = block["id"], block["page"]
        info = block.get("figure")
        if info is not None:
            info["caption"], info["caption_page"] = cap_block["id"], cap_block["page"]
            info["name"] = cap["name"] or None
