"""EPUB indexing: the container, the package, the content documents and the section tree.

`extract_epub` is the one entry point: it reads the archive in spine order and returns pages,
blocks and sections, with the standard library only.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from analyze_document_axi.contracts import Block, PageRecord, Section, TocSource
from analyze_document_axi.epub.container import Container
from analyze_document_axi.epub.content import DocContext, decode_document, read_document
from analyze_document_axi.epub.package import read_package
from analyze_document_axi.epub.sections import build_epub_sections

PROGRESS_EVERY = 50  # documents between progress calls

__all__ = ["EpubExtraction", "extract_epub"]


@dataclass
class EpubExtraction:
    pages: list[PageRecord]
    blocks: list[Block]
    sections: list[Section]
    toc_source: TocSource
    dropped: int  # navigation entries that start no section
    info: dict[str, Any]  # Manifest.epub
    page_labels: int  # distinct printed page labels on blocks
    hidden: int  # hidden elements left out
    remote: int  # references with a scheme or host, never fetched


def extract_epub(
    path: Path,
    sha256: str,
    progress: Callable[[int, int], None] | None = None,
) -> EpubExtraction:
    """Read the EPUB at `path`; `CliError` (exit 1) for every refusal, before anything is stored.

    `progress(done, total)` is called every `PROGRESS_EVERY` documents and once at the end.
    """
    pages: list[PageRecord] = []
    blocks: list[Block] = []
    starts: dict[int, int] = {}
    anchors: dict[int, dict[str, int]] = {}
    hidden = remote = 0
    with Container.open(path) as container:
        package = read_package(container)
        breaks: dict[str, dict[str, str]] = {}
        for target in package.page_list:
            breaks.setdefault(target.href, {})[target.fragment] = target.label
        total = len(package.spine)
        label: str | None = None
        for done, item in enumerate(package.spine, start=1):
            doc_breaks = dict(breaks.get(item.href, {}))
            label = doc_breaks.pop("", label)  # a target without a fragment labels the document
            context = DocContext(
                sha256=sha256,
                page=item.page,
                href=item.href,
                cfi=item.cfi,
                breaks=doc_breaks,
                images=package.images,
            )
            result = read_document(decode_document(container.read_doc(item.href)), context, label)
            label = result.label
            starts[item.page] = len(blocks)
            anchors[item.page] = result.anchors
            blocks.extend(result.blocks)
            hidden += result.hidden
            remote += result.remote
            pages.append(
                {
                    "page": item.page,
                    "label": None,
                    "width": None,
                    "height": None,
                    "rotation": 0,
                    "blocks": len(result.blocks),
                    "href": item.href,
                }
            )
            if progress is not None and (done % PROGRESS_EVERY == 0 or done == total):
                progress(done, total)
    sections, toc_source, dropped = build_epub_sections(
        package.toc, package.toc_source, package.spine, blocks, starts, anchors
    )
    labels = {label for b in blocks if (label := b.get("loc", {}).get("label")) is not None}
    info: dict[str, Any] = {
        "version": package.version,
        "page_count": len(pages),
        "title": package.title,
        "author": package.author,
        "language": package.language,
        "has_nav": package.has_nav,
        "has_ncx": package.has_ncx,
        "has_page_labels": bool(labels),
    }
    return EpubExtraction(
        pages=pages,
        blocks=blocks,
        sections=sections,
        toc_source=toc_source,
        dropped=dropped,
        info=info,
        page_labels=len(labels),
        hidden=hidden,
        remote=remote,
    )
