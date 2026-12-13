"""The EPUB package: container.xml, the OPF, navigation data (nav or NCX) and the DRM check."""

import codecs
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal
from xml.etree import ElementTree

from analyze_document_axi.contracts import CliError
from analyze_document_axi.epub.container import (
    CONTAINER_ENTRY,
    Container,
    check_drm,
    collapse,
    local_name,
    parse_xml,
    resolve_href,
)

_CONTENT_TYPES = frozenset({"application/xhtml+xml", "text/html"})
_NCX_TYPE = "application/x-dtbncx+xml"
_DECLARED_ENCODING = re.compile(rb"""^\s*<\?xml[^>]*encoding=["']([A-Za-z0-9._-]+)["']""")


@dataclass(frozen=True)
class SpineItem:
    page: int
    href: str
    media_type: str
    cfi: str


@dataclass(frozen=True)
class NavEntry:
    level: int
    title: str
    href: str | None
    fragment: str | None


@dataclass(frozen=True)
class PageTarget:
    label: str
    href: str
    fragment: str


@dataclass(frozen=True)
class Package:
    version: str
    title: str | None
    author: str | None
    language: str | None
    spine: list[SpineItem]
    images: dict[str, str]
    toc: list[NavEntry]
    toc_source: Literal["nav", "ncx", "none"]
    page_list: list[PageTarget]
    has_nav: bool
    has_ncx: bool


@dataclass(frozen=True)
class _Item:
    href: str
    media_type: str
    properties: frozenset[str]


@dataclass
class _Navigation:
    toc: list[NavEntry]
    pages: list[PageTarget]


def _children(element: ElementTree.Element, name: str) -> list[ElementTree.Element]:
    return [child for child in element if local_name(child.tag) == name]


def _text(element: ElementTree.Element) -> str:
    return collapse("".join(element.itertext()))


def _decode(data: bytes) -> str:
    """BOM, else the XML declaration's encoding, else UTF-8 with replacement."""
    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig", errors="replace")
    match = _DECLARED_ENCODING.match(data)
    try:
        return data.decode(match.group(1).decode("ascii") if match else "utf-8", errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


# --- navigation document (EPUB 3) -----------------------------------------------------------------


class _NavParser(HTMLParser):
    """Collects the `toc` and `page-list` navs: links with their list depth, in document order."""

    def __init__(self, entry: str) -> None:
        super().__init__(convert_charrefs=True)
        self.entry = entry
        self.toc: list[NavEntry] = []
        self.pages: list[PageTarget] = []
        self.has_toc = False
        self._kind: str | None = None
        self._nav_depth = 0
        self._depth = 0
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "nav":
            self._nav_depth += 1
            kinds = (values.get("epub:type") or values.get("role") or "").lower().split()
            if self._kind is None:
                for kind in ("toc", "page-list", "doc-toc", "doc-pagelist"):
                    if kind in kinds:
                        self._kind = "toc" if kind in ("toc", "doc-toc") else "page-list"
                        self._depth = 0
                        self.has_toc = self.has_toc or self._kind == "toc"
                        break
        elif self._kind is not None and tag in ("ol", "ul"):
            self._depth += 1
        elif self._kind is not None and tag == "a" and values.get("href") is not None:
            self._href = values["href"] or ""
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "nav":
            self._nav_depth -= 1
            if self._nav_depth <= 0:
                self._kind = None
                self._nav_depth = 0
        elif self._kind is not None and tag in ("ol", "ul"):
            self._depth = max(self._depth - 1, 0)
        elif self._kind is not None and tag == "a" and self._href is not None:
            self._emit(self._href, collapse("".join(self._text)))
            self._href = None

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def _emit(self, href: str, title: str) -> None:
        path, fragment = resolve_href(self.entry, href)
        if self._kind == "toc":
            self.toc.append(NavEntry(max(self._depth, 1), title, path, fragment))
        elif path is not None:
            self.pages.append(PageTarget(title, path, fragment or ""))


def _read_nav(container: Container, entry: str) -> tuple[_Navigation, bool]:
    parser = _NavParser(entry)
    parser.feed(_decode(container.read_doc(entry)))
    parser.close()
    return _Navigation(parser.toc, parser.pages), parser.has_toc


# --- NCX (EPUB 2) ---------------------------------------------------------------------------------


def _ncx_label(element: ElementTree.Element) -> str:
    for label in _children(element, "navLabel"):
        return _text(label)
    return ""


def _ncx_src(element: ElementTree.Element) -> str | None:
    for content in _children(element, "content"):
        return content.get("src")
    return None


def _walk_points(point: ElementTree.Element, level: int, entry: str, out: list[NavEntry]) -> None:
    src = _ncx_src(point)
    if src is not None:
        path, fragment = resolve_href(entry, src)
        out.append(NavEntry(level, _ncx_label(point), path, fragment))
    for child in _children(point, "navPoint"):
        _walk_points(child, level + 1, entry, out)


def _read_ncx(container: Container, entry: str) -> _Navigation:
    root = parse_xml(container.read_doc(entry), entry)
    toc: list[NavEntry] = []
    pages: list[PageTarget] = []
    for nav_map in _children(root, "navMap"):
        for point in _children(nav_map, "navPoint"):
            _walk_points(point, 1, entry, toc)
    for page_list in _children(root, "pageList"):
        for target in _children(page_list, "pageTarget"):
            src = _ncx_src(target)
            path, fragment = resolve_href(entry, src) if src is not None else (None, None)
            if path is not None:
                pages.append(PageTarget(_ncx_label(target), path, fragment or ""))
    return _Navigation(toc, pages)


# --- package document -----------------------------------------------------------------------------


def _package_path(container: Container) -> str:
    root = parse_xml(container.read_doc(CONTAINER_ENTRY), CONTAINER_ENTRY)
    for element in root.iter():
        if local_name(element.tag) != "rootfile":
            continue
        full_path = element.get("full-path")
        if not full_path:
            continue
        path, _ = resolve_href("", full_path)
        if path is None:
            raise CliError(
                f"{CONTAINER_ENTRY} names a package document outside the archive: {full_path}"
            )
        if not container.has(path):
            raise CliError(
                f"the package document {path} named in {CONTAINER_ENTRY} is not in the archive",
                help=["the EPUB is damaged or incomplete"],
            )
        return path
    raise CliError(f"{CONTAINER_ENTRY} names no package document")


def _metadata(root: ElementTree.Element, name: str) -> str | None:
    for metadata in _children(root, "metadata"):
        for child in _children(metadata, name):
            text = _text(child)
            if text:
                return text
    return None


def _manifest(container: Container, root: ElementTree.Element, opf: str) -> dict[str, _Item]:
    items: dict[str, _Item] = {}
    for manifest in _children(root, "manifest"):
        for item in _children(manifest, "item"):
            item_id, href = item.get("id"), item.get("href")
            if not item_id or href is None:
                continue
            path, _ = resolve_href(opf, href)
            if path is None or not container.has(path):
                continue
            properties = frozenset((item.get("properties") or "").split())
            items[item_id] = _Item(path, (item.get("media-type") or "").lower(), properties)
    return items


def _spine(root: ElementTree.Element, items: dict[str, _Item]) -> list[SpineItem]:
    children = list(root)
    spines = [(i, el) for i, el in enumerate(children, 1) if local_name(el.tag) == "spine"]
    if not spines:
        raise CliError("this EPUB has no spine in its package document")
    spine_index, spine = spines[0]
    out: list[SpineItem] = []
    for position, ref in enumerate(spine, 1):
        item = items.get(ref.get("idref") or "") if local_name(ref.tag) == "itemref" else None
        if item is None or item.media_type not in _CONTENT_TYPES:
            continue
        cfi = f"/{2 * spine_index}/{2 * position}"
        out.append(SpineItem(len(out) + 1, item.href, item.media_type, cfi))
    if not out:
        raise CliError(
            "this EPUB has an empty spine: no content document is listed",
            help=["the package document must list at least one XHTML item in its spine"],
        )
    return out


def _protected_paths(items: dict[str, _Item]) -> set[str]:
    """Entries that must stay readable: content documents, navigation files and images."""
    return {
        item.href
        for item in items.values()
        if item.media_type in _CONTENT_TYPES
        or item.media_type == _NCX_TYPE
        or item.media_type.startswith("image/")
        or "nav" in item.properties
    }


def read_package(container: Container) -> Package:
    """The package of an open container; CliError (exit 1) for the refusals of the spec."""
    opf = _package_path(container)
    root = parse_xml(container.read_doc(opf), opf)
    if local_name(root.tag) != "package":
        raise CliError(f"{opf} is not an EPUB package document")
    items = _manifest(container, root, opf)
    check_drm(container, _protected_paths(items))
    spine = _spine(root, items)
    images = {i.href: i.media_type for i in items.values() if i.media_type.startswith("image/")}

    nav_item = next((i for i in items.values() if "nav" in i.properties), None)
    ncx_id = next((s.get("toc") for s in _children(root, "spine") if s.get("toc")), None)
    ncx_item = items.get(ncx_id or "") or next(
        (i for i in items.values() if i.media_type == _NCX_TYPE), None
    )
    navigation = _Navigation([], [])
    toc_source: Literal["nav", "ncx", "none"] = "none"
    if nav_item is not None:
        navigation, has_toc = _read_nav(container, nav_item.href)
        if has_toc and navigation.toc:
            toc_source = "nav"
    if ncx_item is not None and (toc_source == "none" or not navigation.pages):
        ncx = _read_ncx(container, ncx_item.href)
        if toc_source == "none" and ncx.toc:
            navigation.toc, toc_source = ncx.toc, "ncx"
        if not navigation.pages:
            navigation.pages = ncx.pages
    return Package(
        version=root.get("version") or "2.0",
        title=_metadata(root, "title"),
        author=_metadata(root, "creator"),
        language=_metadata(root, "language"),
        spine=spine,
        images=images,
        toc=navigation.toc if toc_source != "none" else [],
        toc_source=toc_source,
        page_list=navigation.pages,
        has_nav=nav_item is not None,
        has_ncx=ncx_item is not None,
    )
