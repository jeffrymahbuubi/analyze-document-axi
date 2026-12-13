"""The job store: `<home>/jobs/<job id>/{manifest,pages,blocks,sections}.json`.

A job id is the first 16 hex characters of the sha256 of the PDF's bytes. Lookups read these files
only; the PDF itself is never copied into the store.
"""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from analyze_document_axi.contracts import (
    Block,
    CliError,
    Manifest,
    PageRecord,
    Section,
    read_json,
)
from analyze_document_axi.output import BIN

MIN_PREFIX = 4
JOB_ID_LENGTH = 16
_HOME_HELP = f"Run `{BIN}` to see the indexed documents"
_INDEX_HELP = f"Run `{BIN} index <pdf>` to index the document again"


def home_dir() -> Path:
    """`ANALYZE_DOCUMENT_AXI_HOME` when set, else `.analyze-document` in the current directory."""
    env = os.environ.get("ANALYZE_DOCUMENT_AXI_HOME")
    if env:
        return Path(env).expanduser().absolute()
    return Path.cwd() / ".analyze-document"


def jobs_root() -> Path:
    return home_dir() / "jobs"


def models_root() -> Path:
    """`ANALYZE_DOCUMENT_AXI_MODELS` when set, else `~/.analyze-document-axi/models`."""
    env = os.environ.get("ANALYZE_DOCUMENT_AXI_MODELS")
    if env:
        return Path(env).expanduser().absolute()
    return Path.home() / ".analyze-document-axi" / "models"


def file_sha256(path: Path) -> str:
    """Full hex sha256 of the file's bytes, streamed; `CliError` when it cannot be read."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(1 << 20):
                digest.update(chunk)
    except OSError as exc:
        raise CliError(
            f"cannot read {path}: {exc.strerror or exc}",
            help=[f"Run `{BIN} index <pdf>` with the path of a readable PDF"],
        ) from exc
    return digest.hexdigest()


@dataclass(frozen=True)
class Job:
    id: str
    dir: Path

    def path(self, name: Literal["manifest", "pages", "blocks", "sections"]) -> Path:
        return self.dir / f"{name}.json"

    def manifest(self) -> Manifest:
        return cast(Manifest, read_json(self.path("manifest")))

    def pages(self) -> list[PageRecord]:
        return cast(list[PageRecord], read_json(self.path("pages")))

    def blocks(self) -> list[Block]:
        return cast(list[Block], read_json(self.path("blocks")))

    def sections(self) -> list[Section]:
        return cast(list[Section], read_json(self.path("sections")))


def job_for(sha256: str) -> Job:
    """The job of a file with this sha256; creates nothing."""
    job_id = sha256[:JOB_ID_LENGTH]
    return Job(id=job_id, dir=jobs_root() / job_id)


def _job_dirs() -> list[Path]:
    root = jobs_root()
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir())


def _finished(directory: Path) -> bool:
    try:
        manifest = read_json(directory / "manifest.json")
    except (OSError, ValueError):
        return False
    return isinstance(manifest, dict) and cast(dict[str, object], manifest).get("status") == "done"


def open_job(prefix: str) -> Job:
    """Open a finished job by id or by a unique prefix of at least 4 characters."""
    ref = prefix.strip().lower()
    if len(ref) < MIN_PREFIX:
        raise CliError(
            f"job reference {ref!r} is too short: use at least {MIN_PREFIX} characters",
            help=[_HOME_HELP],
            code=2,
        )
    matches = [p for p in _job_dirs() if p.name.startswith(ref)]
    exact = [p for p in matches if p.name == ref]
    if exact:
        matches = exact
    if not matches:
        raise CliError(f"no job id starts with {ref}", help=[_HOME_HELP])
    if len(matches) > 1:
        ids = ", ".join(p.name for p in matches)
        raise CliError(
            f"job reference {ref} is ambiguous, it matches: {ids}",
            help=[
                f"Use a longer prefix of one of: {ids}",
                f"Run `{BIN}` to see the indexed documents",
            ],
        )
    directory = matches[0]
    if not _finished(directory):
        raise CliError(
            f"job {directory.name} is not finished (indexing was interrupted)",
            help=[_INDEX_HELP],
        )
    return Job(id=directory.name, dir=directory)


def _listable(manifest: object) -> bool:
    """A finished manifest that holds every field the home view reads."""
    if not isinstance(manifest, dict):
        return False
    fields = cast(dict[str, object], manifest)
    source = fields.get("source")
    info = fields.get("epub" if fields.get("format") == "epub" else "pdf")
    return (
        fields.get("status") == "done"
        and isinstance(fields.get("job"), str)
        and isinstance(fields.get("created_at"), str)
        and isinstance(fields.get("toc_source"), str)
        and isinstance(source, dict)
        and "name" in cast(dict[str, object], source)
        and isinstance(info, dict)
        and "page_count" in cast(dict[str, object], info)
    )


def list_jobs() -> list[Manifest]:
    """Manifests of finished jobs, newest `created_at` first; other folders are skipped."""
    found: list[Manifest] = []
    for directory in _job_dirs():
        try:
            manifest = read_json(directory / "manifest.json")
        except (OSError, ValueError):
            continue
        if _listable(manifest):
            found.append(cast(Manifest, manifest))
    found.sort(key=lambda m: (str(m["created_at"]), str(m["job"])), reverse=True)
    return found
