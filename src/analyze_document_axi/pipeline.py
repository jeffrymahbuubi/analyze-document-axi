"""The index pipeline: hash, reuse or extract, structure, store (design D7).

Files are written atomically, the manifest last, so a job folder either is finished or reads as
unfinished. A refused file raises before anything is written and leaves no job folder.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Literal, cast, get_args

from analyze_document_axi._version import __version__
from analyze_document_axi.contracts import (
    EXTRACT_SCHEMA,
    SCHEMA,
    CliError,
    Manifest,
    read_json,
    write_json,
)
from analyze_document_axi.output import BIN
from analyze_document_axi.pdf import extract_pdf
from analyze_document_axi.store import Job, file_sha256, job_for
from analyze_document_axi.structure import build_structure

_ArtifactName = Literal["manifest", "pages", "blocks", "sections"]
_ARTIFACTS: tuple[_ArtifactName, ...] = get_args(_ArtifactName)


def index_pdf(
    path: Path,
    *,
    force: bool = False,
    progress: Callable[[int, int], None] | None = None,
) -> tuple[Job, Manifest, bool]:
    """Index `path` into the store; returns the job, its manifest and whether it was reused.

    A finished job of the current `EXTRACT_SCHEMA` is reused unchanged unless `force` is set.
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

    extraction = extract_pdf(source, sha, progress)  # refusals raise here, before any write
    sections, toc_source, dropped = build_structure(
        extraction.pages, extraction.blocks, extraction.outline
    )
    blocks = extraction.blocks
    manifest: Manifest = {
        "schema": SCHEMA,
        "extract_schema": EXTRACT_SCHEMA,
        "tool_version": __version__,
        "job": job.id,
        "status": "done",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seconds": 0.0,
        "source": {
            "path": str(source),
            "name": source.name,
            "size_bytes": source.stat().st_size,
            "sha256": sha,
        },
        "pdf": extraction.pdf,
        "extractor": extraction.extractor,
        "toc_source": toc_source,
        "counts": {
            "pages_without_text": sum(1 for p in extraction.pages if p["blocks"] == 0),
            "blocks": len(blocks),
            "code_blocks": sum(1 for b in blocks if b["kind"] == "code"),
            "table_blocks": sum(1 for b in blocks if b["kind"] == "table"),
            "furniture_blocks": sum(1 for b in blocks if b["furniture"]),
            "sections": len(sections),
            "dropped_bookmarks": dropped,
        },
    }
    # An older or forced job must read as unfinished while its files are being replaced.
    job.path("manifest").unlink(missing_ok=True)
    write_json(job.path("pages"), extraction.pages)
    write_json(job.path("blocks"), blocks)
    write_json(job.path("sections"), sections)
    manifest["seconds"] = round(perf_counter() - started, 2)
    write_json(job.path("manifest"), manifest)  # last
    return job, manifest, False


def _check_file(path: Path) -> Path:
    source = path.expanduser().absolute()
    if not source.exists():
        raise CliError(
            f"file not found: {path}",
            help=[f"Run `{BIN} index <pdf>` with the path of an existing PDF"],
        )
    if not source.is_file():
        raise CliError(
            f"not a file: {path}",
            help=[f"Run `{BIN} index <pdf>` with the path of a PDF file, not a folder"],
        )
    return source


def _reusable(job: Job) -> Manifest | None:
    """The manifest of a finished job written by the current extraction schema, else None."""
    try:
        raw = read_json(job.path("manifest"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    manifest = cast(Manifest, raw)
    if manifest.get("status") != "done" or manifest.get("extract_schema") != EXTRACT_SCHEMA:
        return None
    if not all(job.path(name).is_file() for name in _ARTIFACTS):
        return None
    return manifest
