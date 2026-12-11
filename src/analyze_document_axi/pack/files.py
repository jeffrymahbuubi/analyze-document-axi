"""Writes an export pack into a folder and never touches anything outside it.

The writer owns three rules (design W1-W6): every path stays inside the output folder, a folder
that is not this job's own unchanged pack is refused unless `force`, and a pack that is already
there is not rewritten (same bytes, same modification times). `manifest.json` records a sha256 per
pack file; it is written last and doubles as the marker that tells the next run which files are
the tool's own. Imports `contracts` and the standard library only.
"""

import contextlib
import hashlib
import json
import os
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from analyze_document_axi.contracts import CliError

MANIFEST = "manifest.json"
MANIFEST_SCHEMA = "analyze-document-axi/export/v1"
_BIN = "analyze-document-axi"
_NAMED_FILES = 3  # a refusal names at most this many edited files


@dataclass(frozen=True)
class Written:
    """What a write changed, as pack paths; `manifest.json` is listed when it was rewritten."""

    written: list[str]
    removed: list[str]


def write_pack(
    out: Path,
    job_id: str,
    files: Mapping[str, str],
    manifest: Mapping[str, Any],
    *,
    force: bool,
) -> Written:
    """Write `files` and `manifest.json` into `out` (already resolved); see W1-W6 in the design."""
    if out.exists() and not out.is_dir():
        raise CliError(f"{out} is a file, not a folder", help=["Pass a folder with --out"])
    for path in files:
        _check_path(out, path)
    if MANIFEST in files or not _inside(out, MANIFEST):
        raise CliError(f"{MANIFEST} cannot be a pack file or a link to outside {out}")

    old = _read_old_manifest(out)
    old_files = _old_files(out, old)
    if not force:
        _refuse_unless_own_pack(out, job_id, old, old_files)

    out.mkdir(parents=True, exist_ok=True)
    blobs = {path: text.encode("utf-8") for path, text in files.items()}
    written = [path for path, data in blobs.items() if _write_if_changed(out / path, data)]
    removed = [path for path in old_files if path not in blobs and _remove(out / path)]

    document = {
        "schema": MANIFEST_SCHEMA,
        "job": job_id,
        **{key: value for key, value in manifest.items() if key not in ("schema", "job", "files")},
        "files": {path: hashlib.sha256(data).hexdigest() for path, data in blobs.items()},
    }
    text = json.dumps(document, indent=1, ensure_ascii=False) + "\n"
    if _write_if_changed(out / MANIFEST, text.encode("utf-8")):
        written.append(MANIFEST)
    return Written(written=written, removed=removed)


# --- paths ---------------------------------------------------------------------------------------


def _check_path(out: Path, path: str) -> None:
    """W2: a POSIX relative path whose resolved location lies inside `out`."""
    if not _is_relative_posix(path) or not _inside(out, path):
        raise CliError(f"Pack path {path!r} would leave the output folder {out}")


def _is_relative_posix(path: str) -> bool:
    if not path or "\\" in path or path.startswith("/"):
        return False
    return all(part not in ("", ".", "..") and ":" not in part for part in path.split("/"))


def _inside(out: Path, path: str) -> bool:
    root = out.resolve()
    return (root / path).resolve().is_relative_to(root)


# --- the old pack --------------------------------------------------------------------------------


def _read_old_manifest(out: Path) -> dict[str, Any] | None:
    """The manifest in `out` when it is a valid one (right schema and a `files` mapping)."""
    path = out / MANIFEST
    if not path.is_file() or not _inside(out, MANIFEST):
        return None
    try:
        document: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict):
        return None
    found: dict[str, Any] = {str(key): value for key, value in document.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if found.get("schema") != MANIFEST_SCHEMA or not isinstance(found.get("files"), dict):
        return None
    return found


def _old_files(out: Path, old: dict[str, Any] | None) -> dict[str, str]:
    """Recorded path to sha256 of the old pack, without bad paths (W2) and `manifest.json`."""
    if old is None:
        return {}
    kept: dict[str, str] = {}
    for path, digest in old["files"].items():
        if (
            isinstance(path, str)
            and isinstance(digest, str)
            and path != MANIFEST
            and _is_relative_posix(path)
            and _inside(out, path)
        ):
            kept[path] = digest
    return kept


def _refuse_unless_own_pack(
    out: Path, job_id: str, old: dict[str, Any] | None, old_files: Mapping[str, str]
) -> None:
    """W3 to W5: only an empty folder or an unchanged pack of this job may be written to."""
    force_help = [f"Run `{_export_command(job_id, out)}` to write into it anyway"]
    if old is None:
        if out.is_dir() and any(out.iterdir()):
            raise CliError(
                f"{out} is not empty and holds no pack manifest ({MANIFEST})", help=force_help
            )
        return
    other = old.get("job")
    if other != job_id:
        raise CliError(f"{out} holds the pack of job {other}, not job {job_id}", help=force_help)
    edited = sorted(path for path, digest in old_files.items() if _differs(out / path, digest))
    if edited:
        shown = ", ".join(edited[:_NAMED_FILES])
        more = len(edited) - _NAMED_FILES
        names = f"{shown} and {more} more" if more > 0 else shown
        raise CliError(
            f"{out} holds pack files changed since they were written: {names}", help=force_help
        )


def _differs(path: Path, digest: str) -> bool:
    """True when `path` exists but does not hold the recorded bytes (a missing file is no edit)."""
    if not path.exists():
        return False
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() != digest
    except OSError:
        return True


def _export_command(job_id: str, out: Path) -> str:
    target = f'"{out}"' if any(char.isspace() or char == '"' for char in str(out)) else str(out)
    return f"{_BIN} export {job_id} --out {target} --force"


# --- writing -------------------------------------------------------------------------------------


def _write_if_changed(path: Path, data: bytes) -> bool:
    """Write `data` to `path` through a temporary file beside it; False when the bytes are equal."""
    if path.is_file() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    return True


def _replace(src: Path, dst: Path) -> None:
    # Windows refuses to replace a file another process has open for a moment; retry briefly.
    for attempt in range(5):
        try:
            src.replace(dst)
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))
        else:
            return


def _remove(path: Path) -> bool:
    """Delete a stale pack file (or a link to one); False when it is not there."""
    if path.is_symlink() or path.is_file():
        path.unlink()
        return True
    return False
