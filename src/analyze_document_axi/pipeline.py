"""The index pipeline: hash, reuse or extract, structure, store (design D7).

Files are written atomically, the manifest last, so a job folder either is finished or reads as
unfinished. A refused file raises before anything is written and leaves no job folder. The format
is decided from the file's first bytes (a zip archive is an EPUB, anything else is a PDF); each
extractor is imported when its format is indexed, so an EPUB never loads the PDF library.
"""

import platform
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Literal, cast, get_args

from analyze_document_axi._version import __version__
from analyze_document_axi.contracts import (
    EPUB_EXTRACT_SCHEMA,
    EXTRACT_SCHEMA,
    SCHEMA,
    Block,
    CliError,
    Manifest,
    PageRecord,
    Section,
    read_json,
    source_format,
    write_json,
)
from analyze_document_axi.output import BIN
from analyze_document_axi.store import Job, file_sha256, job_for

_ArtifactName = Literal["manifest", "pages", "blocks", "sections"]
_ARTIFACTS: tuple[_ArtifactName, ...] = get_args(_ArtifactName)
_ZIP_MAGIC = b"PK\x03\x04"


def index_pdf(
    path: Path,
    *,
    force: bool = False,
    progress: Callable[[int, int], None] | None = None,
) -> tuple[Job, Manifest, bool]:
    """Index a PDF or an EPUB into the store; returns the job, its manifest and whether reused.

    A finished job of the current extraction schema of its format (`EXTRACT_SCHEMA` for a PDF,
    `EPUB_EXTRACT_SCHEMA` for an EPUB) is reused unchanged unless `force` is set.
    `progress(done, total)` is called while pages are read (never when a job is reused).
    """
    started = perf_counter()
    source = _check_file(path)
    sha = file_sha256(source)
    job = job_for(sha)
    if not force:
        existing = _reusable(job)
        if existing is not None:
            return job, existing, True

    source_info: dict[str, Any] = {
        "path": str(source),
        "name": source.name,
        "size_bytes": source.stat().st_size,
        "sha256": sha,
    }
    if _is_zip(source):
        pages, blocks, sections, manifest = _extract_epub(source, sha, job, source_info, progress)
    else:
        pages, blocks, sections, manifest = _extract_pdf(source, sha, job, source_info, progress)
    # An older or forced job must read as unfinished while its files are being replaced.
    job.path("manifest").unlink(missing_ok=True)
    shutil.rmtree(job.dir / "figures", ignore_errors=True)  # crops of the older extraction
    write_json(job.path("pages"), pages)
    write_json(job.path("blocks"), blocks)
    write_json(job.path("sections"), sections)
    manifest["seconds"] = round(perf_counter() - started, 2)
    write_json(job.path("manifest"), manifest)  # last
    return job, manifest, False


def _is_zip(path: Path) -> bool:
    """True when the file starts like a zip archive (D8): it is read as an EPUB, never as a PDF."""
    try:
        with path.open("rb") as handle:
            return handle.read(len(_ZIP_MAGIC)) == _ZIP_MAGIC
    except OSError:
        return False


def _extract_pdf(
    source: Path,
    sha: str,
    job: Job,
    source_info: dict[str, Any],
    progress: Callable[[int, int], None] | None,
) -> tuple[list[PageRecord], list[Block], list[Section], Manifest]:
    from analyze_document_axi.pdf import extract_pdf
    from analyze_document_axi.pdf.footnotes import add_footnotes
    from analyze_document_axi.pdf.references import add_references
    from analyze_document_axi.pdf.table_chains import link_chains
    from analyze_document_axi.structure import build_structure

    extraction = extract_pdf(source, sha, progress)  # refusals raise here, before any write
    sections, toc_source, dropped = build_structure(
        extraction.pages, extraction.blocks, extraction.outline
    )
    add_footnotes(extraction.blocks, extraction.marks)
    add_references(extraction.pages, extraction.blocks)  # needs the heading kinds
    link_chains(extraction.blocks)  # needs furniture marks, footnotes and caption targets
    blocks = extraction.blocks
    with_text = {b["page"] for b in blocks if b["kind"] != "figure"}
    manifest: Manifest = {
        "schema": SCHEMA,
        "extract_schema": EXTRACT_SCHEMA,
        "tool_version": __version__,
        "job": job.id,
        "status": "done",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seconds": 0.0,
        "source": source_info,
        "pdf": extraction.pdf,
        "extractor": extraction.extractor,
        "toc_source": toc_source,
        "counts": {
            "pages_without_text": sum(1 for p in extraction.pages if p["page"] not in with_text),
            "blocks": len(blocks),
            "code_blocks": sum(1 for b in blocks if b["kind"] == "code"),
            "table_blocks": sum(1 for b in blocks if b["kind"] == "table"),
            "figure_blocks": sum(1 for b in blocks if b["kind"] == "figure"),
            "caption_blocks": sum(1 for b in blocks if b["kind"] == "caption"),
            "footnote_blocks": sum(1 for b in blocks if b["kind"] == "footnote"),
            "reference_entries": sum(
                len(b["reference"]["starts"]) for b in blocks if "reference" in b
            ),
            "furniture_blocks": sum(1 for b in blocks if b["furniture"]),
            "sections": len(sections),
            "dropped_bookmarks": dropped,
        },
    }
    return extraction.pages, blocks, sections, manifest


def _extract_epub(
    source: Path,
    sha: str,
    job: Job,
    source_info: dict[str, Any],
    progress: Callable[[int, int], None] | None,
) -> tuple[list[PageRecord], list[Block], list[Section], Manifest]:
    from analyze_document_axi.epub import extract_epub

    extraction = extract_epub(source, sha, progress)  # refusals raise here, before any write
    blocks = extraction.blocks
    with_text = {b["page"] for b in blocks if b["kind"] != "figure"}
    manifest: Manifest = {
        "schema": SCHEMA,
        "extract_schema": EPUB_EXTRACT_SCHEMA,
        "tool_version": __version__,
        "job": job.id,
        "status": "done",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seconds": 0.0,
        "source": source_info,
        "format": "epub",
        "epub": extraction.info,
        "extractor": {"name": "stdlib", "python": platform.python_version()},
        "toc_source": extraction.toc_source,
        "counts": {
            "pages_without_text": sum(1 for p in extraction.pages if p["page"] not in with_text),
            "blocks": len(blocks),
            "code_blocks": sum(1 for b in blocks if b["kind"] == "code"),
            "table_blocks": sum(1 for b in blocks if b["kind"] == "table"),
            "figure_blocks": sum(1 for b in blocks if b["kind"] == "figure"),
            "caption_blocks": sum(1 for b in blocks if b["kind"] == "caption"),
            "furniture_blocks": 0,
            "sections": len(extraction.sections),
            "dropped_bookmarks": extraction.dropped,
            "page_labels": extraction.page_labels,
            "hidden_elements": extraction.hidden,
            "remote_resources": extraction.remote,
        },
    }
    return extraction.pages, blocks, extraction.sections, manifest


def _check_file(path: Path) -> Path:
    source = path.expanduser().absolute()
    if not source.exists():
        raise CliError(
            f"file not found: {path}",
            help=[f"Run `{BIN} index <file>` with the path of an existing PDF or EPUB file"],
        )
    if not source.is_file():
        raise CliError(
            f"not a file: {path}",
            help=[f"Run `{BIN} index <file>` with the path of a PDF or EPUB file, not a folder"],
        )
    return source


def _reusable(job: Job) -> Manifest | None:
    """The manifest of a finished job written by the current extraction schema of its format."""
    try:
        raw = read_json(job.path("manifest"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    manifest = cast(Manifest, raw)
    current = EPUB_EXTRACT_SCHEMA if source_format(manifest) == "epub" else EXTRACT_SCHEMA
    if manifest.get("status") != "done" or manifest.get("extract_schema") != current:
        return None
    if not all(job.path(name).is_file() for name in _ARTIFACTS):
        return None
    return manifest
