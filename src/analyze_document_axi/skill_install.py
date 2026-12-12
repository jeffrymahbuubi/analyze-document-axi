"""Installs the bundled Agent Skill into a skills folder and never touches anything outside it.

The installer follows rules S1-S7 of the add-agent-skill design: every path stays inside the skill
folder, a folder that holds no manifest of this tool or files changed since they were installed is
refused unless `force`, and an install that is already there is not rewritten (same bytes, same
modification times). `manifest.json` records a sha256 per skill file; it is written last and tells
the next run which files are the tool's own. Imports `contracts`, `safe_files` and the standard
library only.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from analyze_document_axi.contracts import CliError
from analyze_document_axi.safe_files import (
    inside,
    is_relative_posix,
    remove_file,
    write_if_changed,
)

MANIFEST = "manifest.json"
MANIFEST_SCHEMA = "analyze-document-axi/skill/v1"
_NAMED_FILES = 3  # a refusal names at most this many edited files


@dataclass(frozen=True)
class Installed:
    """What an install did, as skill paths; `manifest.json` is listed when it was rewritten."""

    status: Literal["installed", "updated", "already installed"]
    written: list[str]
    removed: list[str]


def install_skill(
    target: Path, skill: str, files: Mapping[str, bytes], *, force: bool, force_command: str
) -> Installed:
    """Write `files` and `manifest.json` into `target` (already resolved); rules S1 to S7."""
    if target.exists() and not target.is_dir():
        raise CliError(
            f"{target} is a file, not a folder", help=["Pass a skills folder with --skill-dir"]
        )
    for path in files:
        if not is_relative_posix(path) or not inside(target, path):
            raise CliError(f"Skill path {path!r} would leave the skill folder {target}")
    if MANIFEST in files or not inside(target, MANIFEST):
        raise CliError(f"{MANIFEST} cannot be a skill file or a link to outside {target}")

    old = _read_old_manifest(target)
    old_files = _old_files(target, old)
    if not force:
        _refuse_unless_own_install(target, files, old, old_files, force_command)

    written = [path for path, data in files.items() if write_if_changed(target / path, data)]
    removed = [path for path in old_files if path not in files and remove_file(target / path)]

    document = {
        "schema": MANIFEST_SCHEMA,
        "skill": skill,
        "files": {path: hashlib.sha256(data).hexdigest() for path, data in files.items()},
    }
    text = json.dumps(document, indent=1, ensure_ascii=False) + "\n"
    if write_if_changed(target / MANIFEST, text.encode("utf-8")):
        written.append(MANIFEST)

    status: Literal["installed", "updated", "already installed"]
    if not written and not removed:
        status = "already installed"
    elif old is not None:
        status = "updated"
    else:
        status = "installed"
    return Installed(status=status, written=written, removed=removed)


# --- the old install -----------------------------------------------------------------------------


def _read_old_manifest(target: Path) -> dict[str, Any] | None:
    """The manifest in `target` when it is a valid one (right schema and a `files` mapping)."""
    path = target / MANIFEST
    if not path.is_file() or not inside(target, MANIFEST):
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


def _old_files(target: Path, old: dict[str, Any] | None) -> dict[str, str]:
    """Recorded path to sha256 of the old install, without bad paths (S2) and `manifest.json`."""
    if old is None:
        return {}
    kept: dict[str, str] = {}
    for path, digest in old["files"].items():
        if (
            isinstance(path, str)
            and isinstance(digest, str)
            and path != MANIFEST
            and is_relative_posix(path)
            and inside(target, path)
        ):
            kept[path] = digest
    return kept


def _refuse_unless_own_install(
    target: Path,
    files: Mapping[str, bytes],
    old: dict[str, Any] | None,
    old_files: Mapping[str, str],
    force_command: str,
) -> None:
    """S3 and S4: only an empty folder or an unchanged install of this tool may be written to."""
    force_help = [
        f"Run `{force_command}` to replace them",
        "--force replaces the skill's own files only; copy your edits elsewhere first",
    ]
    if old is None:
        if target.is_dir() and any(target.iterdir()):
            raise CliError(
                f"{target} is not empty and holds no skill manifest ({MANIFEST})", help=force_help
            )
        return
    edited = sorted(
        path
        for path in {*old_files, *files}
        if _edited(target / path, old_files.get(path), files.get(path))
    )
    if edited:
        shown = ", ".join(edited[:_NAMED_FILES])
        more = len(edited) - _NAMED_FILES
        names = f"{shown} and {more} more" if more > 0 else shown
        raise CliError(
            f"{target} holds skill files changed since they were installed: {names}",
            help=force_help,
        )


def _edited(path: Path, recorded: str | None, bundled: bytes | None) -> bool:
    """True when `path` exists and holds neither the recorded bytes nor the bundled bytes."""
    if not path.exists():
        return False
    try:
        data = path.read_bytes()
    except OSError:
        return True
    if bundled is not None and data == bundled:
        return False
    return recorded is None or hashlib.sha256(data).hexdigest() != recorded
