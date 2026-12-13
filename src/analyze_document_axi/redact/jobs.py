"""The redacted job and the redaction map in the store (design D3, D4, D5, D16).

A redacted job is a normal job folder whose artifacts hold placeholders; its manifest says nothing
about the source file. The map from placeholders to values is `redaction.json` in the *source* job
folder, beside the source `blocks.json` that already holds the originals. Standard library,
`contracts`, `store` and `redact.types` only: no `pymupdf`, no `torch`.
"""

import hashlib
import shutil
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from analyze_document_axi.contracts import (
    Block,
    Manifest,
    PageRecord,
    RedactionInfo,
    Section,
    SourceFormat,
    doc_info,
    source_format,
    write_json,
)
from analyze_document_axi.redact.types import MIN_PROPAGATE, REDACTION_SCHEMA, Entity, EntityType
from analyze_document_axi.store import JOB_ID_LENGTH, Job, jobs_root

MAP_FILE = "redaction.json"
_ID_PREFIX = "redact|"
_NAME_CHARACTERS = 8  # characters of the source job id in the redacted file name


def redacted_job_id(source_sha256: str) -> str:
    """The id of the redacted job of a document: 16 hex characters of `sha256("redact|<sha>")`."""
    digest = hashlib.sha256(f"{_ID_PREFIX}{source_sha256}".encode()).hexdigest()
    return digest[:JOB_ID_LENGTH]


def redacted_job(source_sha256: str) -> Job:
    """The redacted job of a document; creates nothing."""
    job_id = redacted_job_id(source_sha256)
    return Job(id=job_id, dir=jobs_root() / job_id)


def redacted_name(source_job_id: str, kind: SourceFormat = "pdf") -> str:
    """`redacted-<first 8 characters of the source job id>.<pdf|epub>`, the only name it shows."""
    return f"redacted-{source_job_id[:_NAME_CHARACTERS]}.{kind}"


def counts_by_type(entities: Sequence[Entity]) -> dict[str, int]:
    """Distinct values per entity type, in order of first appearance."""
    counts: dict[str, int] = {}
    for entity in entities:
        counts[entity.type] = counts.get(entity.type, 0) + 1
    return counts


def checkable_values(entities: Sequence[Entity]) -> tuple[list[tuple[EntityType, str]], int]:
    """The (type, value) pairs a self-check searches for, and the number of short values left
    out: a value of fewer than `MIN_PROPAGATE` letters or digits is replaced only where it was
    found (it would match inside any other text)."""
    values: list[tuple[EntityType, str]] = [
        (e.type, e.value) for e in entities if _long_enough(e.value)
    ]
    return values, len(entities) - len(values)


def _long_enough(value: str) -> bool:
    return sum(char.isalnum() for char in value) >= MIN_PROPAGATE


def redaction_info(
    source_job_id: str,
    entities: Sequence[Entity],
    *,
    detectors: Sequence[str],
    model: dict[str, str] | None,
    not_checked: Sequence[str],
) -> RedactionInfo:
    """The `redaction` record of the redacted manifest."""
    return {
        "schema": REDACTION_SCHEMA,
        "source_job": source_job_id,
        "detectors": list(detectors),
        "model": None if model is None else dict(model),
        "entities": counts_by_type(entities),
        "occurrences": sum(len(entity.occurrences) for entity in entities),
        "not_checked": list(not_checked),
    }


def redacted_manifest(
    source: Manifest, source_job_id: str, info: RedactionInfo, *, seconds: float
) -> Manifest:
    """The manifest of the redacted job: the source's with the file hidden (D4), plus `redaction`.

    No path, no size, no sha256, no title and no author of the source document.
    """
    manifest: Manifest = {
        **source,
        "job": redacted_job_id(str(source["source"]["sha256"])),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seconds": round(seconds, 2),
        "source": {
            "path": "",
            "name": redacted_name(source_job_id, source_format(source)),
            "size_bytes": 0,
            "sha256": "",
        },
        "redaction": info,
    }
    hidden = {**doc_info(source), "title": None, "author": None}
    if source_format(source) == "epub":
        manifest["epub"] = hidden
    else:
        manifest["pdf"] = hidden
    return manifest


def write_redacted_job(
    job: Job,
    manifest: Manifest,
    pages: Sequence[PageRecord],
    blocks: Sequence[Block],
    sections: Sequence[Section],
) -> None:
    """Write the four artifact files of a redacted job, the manifest removed first and written last.

    While the files are replaced the job reads as unfinished. Crops of an older run are removed.
    """
    job.path("manifest").unlink(missing_ok=True)
    shutil.rmtree(job.dir / "figures", ignore_errors=True)
    write_json(job.path("pages"), list(pages))
    write_json(job.path("blocks"), list(blocks))
    write_json(job.path("sections"), list(sections))
    write_json(job.path("manifest"), manifest)  # last


def write_map(
    source_job: Job,
    redacted_id: str,
    entities: Sequence[Entity],
    info: RedactionInfo,
) -> None:
    """Write `redaction.json` into the source job folder: placeholders with their original values.

    No other file holds the values and no command prints this one.
    """
    document: dict[str, Any] = {
        "schema": REDACTION_SCHEMA,
        "source_job": source_job.id,
        "redacted_job": redacted_id,
        "detectors": info["detectors"],
        "model": info["model"],
        "counts": {"entities": info["entities"], "occurrences": info["occurrences"]},
        "entities": [
            {
                "placeholder": entity.placeholder,
                "type": entity.type,
                "value": entity.value,
                "detectors": entity.detectors,
                "score": entity.score,
                "occurrences": len(entity.occurrences),
            }
            for entity in entities
        ],
    }
    write_json(source_job.dir / MAP_FILE, document)
