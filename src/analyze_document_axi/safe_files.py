"""File helpers shared by the writers that must never touch anything outside their folder.

Used by the export pack writer and the skill installer: relative POSIX path checks, an inside-the-
root check on the resolved path, a sha256 comparison, an atomic write that skips equal bytes and a
removal that only deletes a file or a link. Imports the standard library only.
"""

import contextlib
import hashlib
import os
import tempfile
import time
from pathlib import Path


def is_relative_posix(path: str) -> bool:
    """True for `a/b.md`; False for an empty, absolute, backslash, drive or `..` path."""
    if not path or "\\" in path or path.startswith("/"):
        return False
    return all(part not in ("", ".", "..") and ":" not in part for part in path.split("/"))


def inside(root: Path, path: str) -> bool:
    """True when `root / path`, resolved (links followed), lies inside the resolved `root`."""
    base = root.resolve()
    return (base / path).resolve().is_relative_to(base)


def differs(path: Path, digest: str) -> bool:
    """True when `path` exists but does not hold the recorded bytes (a missing file is no edit)."""
    if not path.exists():
        return False
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() != digest
    except OSError:
        return True


def write_if_changed(path: Path, data: bytes) -> bool:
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


def remove_file(path: Path) -> bool:
    """Delete a stale file (or a link to one); False when it is not there."""
    if path.is_symlink() or path.is_file():
        path.unlink()
        return True
    return False
