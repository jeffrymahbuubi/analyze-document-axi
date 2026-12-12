import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path

import pytest

from analyze_document_axi.contracts import CliError
from analyze_document_axi.skill_install import (
    MANIFEST,
    MANIFEST_SCHEMA,
    Installed,
    install_skill,
)

SKILL = "demo-skill"
FILES = {"SKILL.md": b"# Demo\nsee references/a.md\n", "references/a.md": b"alpha\n"}
FORCE_COMMAND = "analyze-document-axi setup --skill --force"


def _install(target: Path, files: Mapping[str, bytes] = FILES, *, force: bool = False) -> Installed:
    return install_skill(target, SKILL, files, force=force, force_command=FORCE_COMMAND)


def _tree(path: Path) -> dict[str, tuple[bytes, int]]:
    return {
        p.relative_to(path).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def _contents(path: Path) -> dict[str, bytes]:
    return {name: data for name, (data, _) in _tree(path).items()}


def _manifest(target: Path) -> dict[str, object]:
    return json.loads((target / MANIFEST).read_text(encoding="utf-8"))


def _refusal(target: Path, files: Mapping[str, bytes] = FILES) -> CliError:
    with pytest.raises(CliError) as caught:
        _install(target, files)
    assert caught.value.code == 1
    return caught.value


# --- S5, S6: first install and repeat ------------------------------------------------------------


def test_first_install_writes_the_files_and_a_manifest_with_their_hashes(tmp_path: Path) -> None:
    target = tmp_path / "skills" / SKILL
    done = _install(target)
    assert done.status == "installed"
    assert done.written == ["SKILL.md", "references/a.md", MANIFEST]
    assert done.removed == []
    assert _contents(target) == {**FILES, MANIFEST: (target / MANIFEST).read_bytes()}
    manifest = _manifest(target)
    assert manifest["schema"] == MANIFEST_SCHEMA
    assert manifest["skill"] == SKILL
    assert manifest["files"] == {p: hashlib.sha256(d).hexdigest() for p, d in FILES.items()}
    assert (target / MANIFEST).read_bytes().endswith(b"\n")


def test_an_empty_existing_folder_is_installed_into(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    target.mkdir()
    assert _install(target).status == "installed"


def test_second_run_writes_nothing_and_keeps_modification_times(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    _install(target)
    for p in target.rglob("*"):
        if p.is_file():
            os.utime(p, ns=(1_000_000_000, 1_000_000_000))
    before = _tree(target)
    done = _install(target)
    assert done == Installed(status="already installed", written=[], removed=[])
    assert _tree(target) == before


def test_changed_bundle_over_an_unchanged_install_updates_and_removes_a_stale_file(
    tmp_path: Path,
) -> None:
    target = tmp_path / SKILL
    _install(target)
    newer = {"SKILL.md": b"# Demo v2\n", "references/b.md": b"beta\n"}
    done = _install(target, newer)
    assert done.status == "updated"
    assert sorted(done.written) == sorted(["SKILL.md", "references/b.md", MANIFEST])
    assert done.removed == ["references/a.md"]
    assert not (target / "references" / "a.md").exists()
    assert _contents(target)["SKILL.md"] == b"# Demo v2\n"
    assert set(_manifest(target)["files"]) == set(newer)  # type: ignore[arg-type]


def test_deleted_file_is_restored_and_reported_as_updated(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    _install(target)
    (target / "references" / "a.md").unlink()
    done = _install(target)
    assert done.status == "updated"
    assert done.written == ["references/a.md"]
    assert (target / "references" / "a.md").read_bytes() == FILES["references/a.md"]


# --- S3, S4: refusals ----------------------------------------------------------------------------


def test_edited_file_is_refused_and_named_and_nothing_changes(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    _install(target)
    (target / "SKILL.md").write_bytes(b"# My edit\n")
    before = _tree(target)
    error = _refusal(
        target, {"SKILL.md": b"# Demo v2\n", "references/a.md": FILES["references/a.md"]}
    )
    assert "changed since they were installed" in error.message
    assert "SKILL.md" in error.message
    assert f"Run `{FORCE_COMMAND}` to replace them" in error.help
    assert any("copy your edits elsewhere first" in line for line in error.help)
    assert _tree(target) == before


def test_more_than_three_edited_files_show_and_n_more(tmp_path: Path) -> None:
    files = {f"f{n}.md": f"file {n}\n".encode() for n in range(1, 6)}
    target = tmp_path / SKILL
    _install(target, files)
    for name in files:
        (target / name).write_bytes(b"edited\n")
    message = _refusal(target, files).message
    assert message.endswith("f1.md, f2.md, f3.md and 2 more")
    assert "f4.md" not in message


def test_a_file_that_a_new_bundle_stops_shipping_but_was_edited_is_refused(
    tmp_path: Path,
) -> None:
    target = tmp_path / SKILL
    _install(target)
    (target / "references" / "a.md").write_bytes(b"my notes\n")
    error = _refusal(target, {"SKILL.md": FILES["SKILL.md"]})
    assert "references/a.md" in error.message
    assert (target / "references" / "a.md").read_bytes() == b"my notes\n"


def test_an_edit_that_equals_the_new_bundled_bytes_is_not_an_edit(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    _install(target)
    newer = {**FILES, "SKILL.md": b"# Demo v2\n"}
    (target / "SKILL.md").write_bytes(b"# Demo v2\n")
    assert _install(target, newer).status == "updated"  # only the manifest changes


def test_folder_without_a_manifest_is_refused(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    target.mkdir()
    (target / "mine.md").write_bytes(b"keep\n")
    error = _refusal(target)
    assert "is not empty and holds no skill manifest (manifest.json)" in error.message
    assert f"Run `{FORCE_COMMAND}` to replace them" in error.help
    assert _contents(target) == {"mine.md": b"keep\n"}


def test_manifest_of_another_schema_is_foreign(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    target.mkdir()
    other = json.dumps({"schema": "analyze-document-axi/export/v1", "job": "x", "files": {}})
    (target / MANIFEST).write_text(other, encoding="utf-8")
    error = _refusal(target)
    assert "holds no skill manifest" in error.message
    assert (target / MANIFEST).read_text(encoding="utf-8") == other


def test_a_broken_manifest_is_foreign(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    target.mkdir()
    (target / MANIFEST).write_text("{not json", encoding="utf-8")
    assert "holds no skill manifest" in _refusal(target).message


# --- S7: force -----------------------------------------------------------------------------------


def test_force_replaces_edited_files_and_leaves_an_unrelated_file_alone(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    _install(target)
    (target / "SKILL.md").write_bytes(b"# My edit\n")
    (target / "my-notes.md").write_bytes(b"mine\n")
    done = _install(target, force=True)
    assert done.status == "updated"
    assert (target / "SKILL.md").read_bytes() == FILES["SKILL.md"]
    assert (target / "my-notes.md").read_bytes() == b"mine\n"


def test_force_installs_over_a_foreign_folder_and_keeps_its_other_files(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    target.mkdir()
    (target / "mine.md").write_bytes(b"keep\n")
    done = _install(target, force=True)
    assert done.status == "installed"
    assert (target / "mine.md").read_bytes() == b"keep\n"
    assert (target / "SKILL.md").read_bytes() == FILES["SKILL.md"]


# --- S2: paths never leave the folder ------------------------------------------------------------


def _forged_manifest(target: Path, recorded: list[str]) -> None:
    document = {
        "schema": MANIFEST_SCHEMA,
        "skill": SKILL,
        "files": {path: hashlib.sha256(b"outside\n").hexdigest() for path in recorded},
    }
    (target / MANIFEST).write_text(json.dumps(document), encoding="utf-8")


def test_recorded_paths_that_leave_the_folder_are_never_read_or_deleted(tmp_path: Path) -> None:
    target = tmp_path / "skills" / SKILL
    target.mkdir(parents=True)
    outside_relative = tmp_path / "skills" / "outside.md"
    outside_absolute = tmp_path / "absolute.md"
    outside_relative.write_bytes(b"outside\n")
    outside_absolute.write_bytes(b"outside\n")
    _forged_manifest(target, ["../outside.md", str(outside_absolute), "..\\outside.md"])
    done = _install(target)  # no edit is reported: the recorded paths are ignored
    assert done.status == "updated"
    assert done.removed == []
    assert outside_relative.read_bytes() == b"outside\n"
    assert outside_absolute.read_bytes() == b"outside\n"
    assert set(_manifest(target)["files"]) == set(FILES)  # type: ignore[arg-type]


def test_a_forged_manifest_cannot_make_the_installer_delete_outside_with_force(
    tmp_path: Path,
) -> None:
    target = tmp_path / "skills" / SKILL
    target.mkdir(parents=True)
    victim = tmp_path / "victim.md"
    victim.write_bytes(b"outside\n")
    _forged_manifest(target, ["../../victim.md"])
    _install(target, force=True)
    assert victim.read_bytes() == b"outside\n"


def test_a_bundled_path_that_leaves_the_folder_is_an_error(tmp_path: Path) -> None:
    target = tmp_path / "skills" / SKILL
    with pytest.raises(CliError, match="would leave the skill folder"):
        _install(target, {"../escape.md": b"x"})
    assert not (tmp_path / "skills" / "escape.md").exists()
    assert not target.exists()


def test_manifest_cannot_be_a_bundled_file(tmp_path: Path) -> None:
    with pytest.raises(CliError, match="cannot be a skill file"):
        _install(tmp_path / SKILL, {MANIFEST: b"x"})


# --- S1: target is a file ------------------------------------------------------------------------


def test_target_that_is_a_file_fails_and_changes_nothing(tmp_path: Path) -> None:
    target = tmp_path / SKILL
    target.write_bytes(b"a file\n")
    with pytest.raises(CliError) as caught:
        _install(target, force=True)
    assert caught.value.code == 1
    assert caught.value.message == f"{target} is a file, not a folder"
    assert caught.value.help == ["Pass a skills folder with --skill-dir"]
    assert target.read_bytes() == b"a file\n"
