import hashlib
import os
from pathlib import Path

import pytest

from analyze_document_axi.safe_files import (
    differs,
    inside,
    is_relative_posix,
    remove_file,
    write_if_changed,
)


@pytest.mark.parametrize("path", ["a.md", "a/b.md", "references/pack-to-notes.md", "a/b/c.txt"])
def test_relative_posix_paths_are_accepted(path: str) -> None:
    assert is_relative_posix(path)


@pytest.mark.parametrize(
    "path",
    [
        "",
        "..",
        "../x.md",
        "a/../x.md",
        "a/..",
        ".",
        "./a.md",
        "a//b.md",
        "a/",
        "/etc/x",
        "/a.md",
        "a\\b.md",
        "..\\x.md",
        "C:/x.md",
        "C:x.md",
        "a/C:/x.md",
        "a:b/x.md",
    ],
)
def test_other_paths_are_rejected(path: str) -> None:
    assert not is_relative_posix(path)


def test_inside_accepts_a_path_below_the_root(tmp_path: Path) -> None:
    assert inside(tmp_path, "a/b.md")
    assert inside(tmp_path, "a/../b.md")  # resolves to a file still in the root


def test_inside_rejects_a_path_that_leaves_the_root(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    assert not inside(root, "../outside.md")
    assert not inside(root, "a/../../outside.md")


def test_inside_follows_a_link_that_leaves_the_root(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    assert not inside(root, "link/x.md")


def test_write_if_changed_creates_parents_and_writes_the_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a" / "b.md"
    assert write_if_changed(path, b"one\n")
    assert path.read_bytes() == b"one\n"
    assert [p.name for p in path.parent.iterdir()] == ["b.md"]  # no temp file left behind


def test_write_if_changed_returns_false_and_keeps_the_mtime_for_equal_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    assert write_if_changed(path, b"same")
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    before = path.stat().st_mtime_ns
    assert not write_if_changed(path, b"same")
    assert path.stat().st_mtime_ns == before


def test_write_if_changed_replaces_different_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_bytes(b"old")
    assert write_if_changed(path, b"new")
    assert path.read_bytes() == b"new"


def test_differs_compares_the_sha256(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_bytes(b"text")
    assert not differs(path, hashlib.sha256(b"text").hexdigest())
    assert differs(path, hashlib.sha256(b"other").hexdigest())


def test_differs_on_a_missing_file_is_false(tmp_path: Path) -> None:
    assert not differs(tmp_path / "missing.md", "0" * 64)


def test_differs_on_an_unreadable_path_is_true(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    assert differs(folder, "0" * 64)


def test_remove_file_deletes_a_file_and_reports_it(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_bytes(b"x")
    assert remove_file(path)
    assert not path.exists()


def test_remove_file_returns_false_for_a_missing_path_and_keeps_a_folder(tmp_path: Path) -> None:
    assert not remove_file(tmp_path / "missing.md")
    folder = tmp_path / "folder"
    folder.mkdir()
    assert not remove_file(folder)
    assert folder.is_dir()
