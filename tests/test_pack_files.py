"""The pack writer: paths stay inside the folder, refusals change nothing, repeats write nothing."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.contracts import CliError
from analyze_document_axi.pack.files import MANIFEST, MANIFEST_SCHEMA, Written, write_pack

JOB = "20260101-abcdef"
FILES = {"index.md": "# Pack\n", "parts/001.md": "one\ntwo\n", "parts/002.md": "three\n"}
FIELDS: dict[str, Any] = {"tool_version": "0.0.1", "counts": {"parts": 2}}
OLD_TIME = 1_000_000_000  # seconds; far from "now", so a rewrite shows


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    """Every file under `root` with its bytes and modification time."""
    return {
        path.relative_to(root).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def age(out: Path) -> None:
    """Give every file an old modification time, so that a later write changes it."""
    for path in out.rglob("*"):
        if path.is_file():
            os.utime(path, (OLD_TIME, OLD_TIME))


def put(out: Path, files: dict[str, str] | None = None, *, force: bool = False) -> Written:
    return write_pack(out, JOB, FILES if files is None else files, FIELDS, force=force)


def manifest(out: Path) -> dict[str, Any]:
    return json.loads((out / MANIFEST).read_text(encoding="utf-8"))


def make_link(link: Path, target: Path) -> None:
    """A directory link to `target`; skips the test when the platform cannot create one."""
    try:
        link.symlink_to(target, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if sys.platform == "win32":
        done = subprocess.run(  # noqa: S603
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],  # noqa: S607
            capture_output=True,
            check=False,
        )
        if done.returncode == 0:
            return
    pytest.skip("cannot create a symlink or junction here")


# --- first write (W1, W2, W6) ----------------------------------------------------------------


def test_first_write_into_new_folder(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    result = put(out)
    assert result == Written(written=[*FILES, MANIFEST], removed=[])
    for path, text in FILES.items():
        assert (out / path).read_text(encoding="utf-8") == text
    assert list(out.rglob("*.tmp")) == []


def test_manifest_fields_and_hashes(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    document = manifest(out)
    assert list(document) == ["schema", "job", "tool_version", "counts", "files"]
    assert document["schema"] == MANIFEST_SCHEMA
    assert document["job"] == JOB
    assert document["files"] == {path: sha(text) for path, text in FILES.items()}
    raw = (out / MANIFEST).read_bytes()
    assert raw.endswith(b"\n") and b"\r" not in raw
    assert raw.decode("utf-8") == json.dumps(document, indent=1, ensure_ascii=False) + "\n"


def test_given_fields_cannot_override_the_writers(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    fields = {"schema": "x", "job": "y", "files": {"z": "0"}, "tool_version": "1"}
    write_pack(out, JOB, FILES, fields, force=False)
    document = manifest(out)
    assert document["schema"] == MANIFEST_SCHEMA and document["job"] == JOB
    assert set(document["files"]) == set(FILES)


def test_bytes_are_utf8_with_newline_only(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    text = "caf\u00e9 \u2014 \u20ac\nline\n"
    put(out, {"index.md": text})
    assert (out / "index.md").read_bytes() == text.encode("utf-8")


def test_empty_existing_folder_is_accepted(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    out.mkdir()
    assert put(out).written


def test_out_is_a_file(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    out.write_text("x", encoding="utf-8")
    with pytest.raises(CliError) as err:
        put(out)
    assert err.value.code == 1
    assert out.read_text(encoding="utf-8") == "x"


@pytest.mark.parametrize(
    "bad",
    [
        "../x.md",
        "parts/../../x.md",
        "/abs.md",
        "C:/x.md",
        "C:x.md",
        "a\\b.md",
        "",
        "./x.md",
        "a//b.md",
        "parts/",
        "manifest.json",
    ],
)
def test_bad_paths_are_refused_before_any_write(tmp_path: Path, bad: str) -> None:
    out = tmp_path / "pack"
    with pytest.raises(CliError) as err:
        put(out, {"index.md": "ok\n", bad: "evil\n"})
    assert err.value.code == 1
    assert not out.exists()
    assert not (tmp_path / "x.md").exists()


def test_parts_folder_linking_outside_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    outside = tmp_path / "outside"
    out.mkdir()
    outside.mkdir()
    make_link(out / "parts", outside)
    with pytest.raises(CliError) as err:
        put(out)
    assert err.value.code == 1
    assert list(outside.iterdir()) == []
    assert not (out / "index.md").exists()


def test_manifest_linking_outside_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    outside = tmp_path / "outside"
    out.mkdir()
    outside.mkdir()
    make_link(out / MANIFEST, outside)
    with pytest.raises(CliError):
        put(out, force=True)
    assert list(outside.iterdir()) == []


# --- repeat and rewrite (W6) ---------------------------------------------------------------------


def test_identical_second_write_changes_nothing(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    age(out)
    before = snapshot(out)
    assert put(out) == Written([], [])
    assert snapshot(out) == before


def test_two_folders_hold_identical_bytes(tmp_path: Path) -> None:
    put(tmp_path / "a")
    put(tmp_path / "b")
    a, b = snapshot(tmp_path / "a"), snapshot(tmp_path / "b")
    assert {k: v[0] for k, v in a.items()} == {k: v[0] for k, v in b.items()}


def test_changed_file_is_rewritten_alone(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    age(out)
    before = snapshot(out)
    result = put(out, {**FILES, "parts/001.md": "new text\n"})
    assert result == Written(["parts/001.md", MANIFEST], [])
    after = snapshot(out)
    assert after["index.md"] == before["index.md"]
    assert after["parts/002.md"] == before["parts/002.md"]
    assert after["parts/001.md"][0] == b"new text\n"
    assert manifest(out)["files"]["parts/001.md"] == sha("new text\n")


def test_stale_pack_files_are_removed_and_listed(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    result = put(out, {"index.md": FILES["index.md"], "parts/001.md": FILES["parts/001.md"]})
    assert result == Written([MANIFEST], ["parts/002.md"])
    assert not (out / "parts" / "002.md").exists()
    assert set(manifest(out)["files"]) == {"index.md", "parts/001.md"}


def test_smaller_cap_then_back(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    twelve = {"index.md": "i\n", **{f"parts/{n:03d}.md": f"p{n}\n" for n in range(1, 13)}}
    thirty = {"index.md": "i\n", **{f"parts/{n:03d}.md": f"q{n}\n" for n in range(1, 31)}}
    put(out, twelve)
    assert put(out, thirty).removed == []
    assert len(put(out, twelve).removed) == 18
    assert len(list((out / "parts").iterdir())) == 12


def test_file_not_in_old_manifest_is_never_touched(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    (out / "notes.md").write_text("mine\n", encoding="utf-8")
    (out / "parts" / "extra.md").write_text("mine too\n", encoding="utf-8")
    put(out, {"index.md": FILES["index.md"]})
    assert (out / "notes.md").read_text(encoding="utf-8") == "mine\n"
    assert (out / "parts" / "extra.md").read_text(encoding="utf-8") == "mine too\n"


def test_missing_pack_file_is_rewritten_without_refusal(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    (out / "parts" / "001.md").unlink()
    assert put(out) == Written(["parts/001.md"], [])


# --- refusals (W3 to W5) ----------------------------------------------------------------------


def assert_refused(out: Path, *, names: tuple[str, ...] = ()) -> CliError:
    before = snapshot(out)
    with pytest.raises(CliError) as err:
        put(out)
    assert err.value.code == 1
    assert any(f"export {JOB} --out" in line and "--force" in line for line in err.value.help)
    for name in names:
        assert name in err.value.message
    assert snapshot(out) == before
    return err.value


def test_foreign_folder_is_refused_and_force_keeps_its_files(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    out.mkdir()
    (out / "notes.md").write_text("mine\n", encoding="utf-8")
    assert_refused(out)
    result = put(out, force=True)
    assert MANIFEST in result.written and result.removed == []
    assert (out / "notes.md").read_text(encoding="utf-8") == "mine\n"
    assert (out / "index.md").exists()


def test_invalid_manifests_count_as_foreign(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    out.mkdir()
    (out / "a.md").write_text("keep\n", encoding="utf-8")
    other = json.dumps({"schema": "other/v1", "job": JOB, "files": {"a.md": "0"}})
    broken_files = json.dumps({"schema": MANIFEST_SCHEMA, "job": JOB, "files": []})
    for text in (other, "not json", "[]", broken_files):
        (out / MANIFEST).write_text(text, encoding="utf-8")
        assert_refused(out)
    put(out, force=True)
    assert (out / "a.md").read_text(encoding="utf-8") == "keep\n"


def test_pack_of_another_job_names_both_ids(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    write_pack(out, "other-job", FILES, FIELDS, force=False)
    err = assert_refused(out, names=("other-job", JOB))
    assert "other-job" in err.message
    assert MANIFEST in put(out, force=True).written
    assert manifest(out)["job"] == JOB


def test_edited_pack_file_is_named(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    (out / "parts" / "002.md").write_text("edited by hand\n", encoding="utf-8")
    assert_refused(out, names=("parts/002.md",))
    assert "parts/002.md" in put(out, force=True).written
    assert (out / "parts" / "002.md").read_text(encoding="utf-8") == "three\n"


def test_edited_file_leaving_the_pack_is_refused_then_removed_with_force(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    (out / "parts" / "002.md").write_text("edited\n", encoding="utf-8")
    keep = {"index.md": FILES["index.md"], "parts/001.md": FILES["parts/001.md"]}
    with pytest.raises(CliError):
        put(out, keep)
    assert put(out, keep, force=True).removed == ["parts/002.md"]


def test_many_edited_files_are_counted(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    files = {f"parts/{n:03d}.md": f"p{n}\n" for n in range(1, 7)}
    put(out, files)
    for path in files:
        (out / path).write_text("edited\n", encoding="utf-8")
    err = assert_refused_with(out, files)
    assert "parts/001.md" in err.message and "and 3 more" in err.message


def assert_refused_with(out: Path, files: dict[str, str]) -> CliError:
    with pytest.raises(CliError) as err:
        put(out, files)
    return err.value


def test_force_never_touches_files_outside_the_pack(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put(out)
    (out / "notes.md").write_text("mine\n", encoding="utf-8")
    (out / "index.md").write_text("edited\n", encoding="utf-8")
    write_pack(out, "x-job", {"index.md": "new\n"}, FIELDS, force=True)
    assert (out / "notes.md").read_text(encoding="utf-8") == "mine\n"
    assert not (out / "parts" / "001.md").exists()
    assert (out / "index.md").read_text(encoding="utf-8") == "new\n"


def test_help_line_quotes_a_path_with_spaces(tmp_path: Path) -> None:
    out = tmp_path / "my pack"
    out.mkdir()
    (out / "notes.md").write_text("mine\n", encoding="utf-8")
    with pytest.raises(CliError) as err:
        put(out)
    assert f'--out "{out}" --force' in err.value.help[0]


# --- the scope of a pack: the whole document or one section (W6) ----------------------------


def put_scope(
    out: Path, section_id: str | None, files: dict[str, str] | None = None, *, force: bool = False
) -> Written:
    fields = dict(FIELDS)
    if section_id is not None:
        fields["section"] = {"id": section_id, "title": "T", "level": 1, "pages": [1, 2]}
    return write_pack(out, JOB, FILES if files is None else files, fields, force=force)


def refused_scope(out: Path, section_id: str | None, old: str, new: str) -> CliError:
    """The refusal of a write of another scope: its text, its two help lines and no change."""
    before = snapshot(out)
    with pytest.raises(CliError) as err:
        put_scope(out, section_id)
    assert err.value.code == 1
    assert err.value.message == f"{out} holds the pack of {old} of job {JOB}, not of {new}"
    assert len(err.value.help) == 2
    assert err.value.help[1] == "Pass another folder with --out to keep both packs"
    assert snapshot(out) == before
    return err.value


def test_whole_pack_is_refused_in_a_section_folder(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put_scope(out, "s3")
    err = refused_scope(out, None, "section s3", "the whole document")
    assert (
        err.help[0]
        == f"Run `analyze-document-axi export {JOB} --out {out} --force` to write into it anyway"
    )


def test_section_pack_is_refused_in_the_whole_folder(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put_scope(out, None)
    err = refused_scope(out, "s4", "the whole document", "section s4")
    assert f"--out {out} --section s4 --force`" in err.help[0]


def test_section_pack_is_refused_in_another_sections_folder(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put_scope(out, "s3")
    err = refused_scope(out, "s4", "section s3", "section s4")
    assert err.help[0].startswith(
        f"Run `analyze-document-axi export {JOB} --out {out} --section s4"
    )
    assert err.help[0].endswith("--force` to write into it anyway")


def test_force_replaces_the_other_scope_and_removes_its_stale_parts(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    put_scope(out, None)
    section_only = {"index.md": "# Section pack\n", "parts/001.md": "one\n"}
    result = put_scope(out, "s4", section_only, force=True)
    assert result.removed == ["parts/002.md"]
    assert sorted(snapshot(out)) == ["index.md", MANIFEST, "parts/001.md"]
    assert manifest(out)["section"]["id"] == "s4"
    again = put_scope(out, "s4", section_only)  # now the same scope: no force needed
    assert again == Written([], [])


def test_the_same_scope_is_rewritten_without_force(tmp_path: Path) -> None:
    for section_id in (None, "s3"):
        out = tmp_path / f"pack-{section_id}"
        put_scope(out, section_id)
        age(out)
        changed = {**FILES, "parts/002.md": "changed\n"}
        assert put_scope(out, section_id, changed).written == ["parts/002.md", MANIFEST]


@pytest.mark.parametrize("entry", ["s4", ["s4"], {"title": "T"}, {"id": 4}, None])
def test_a_section_entry_of_another_shape_is_a_scope_that_equals_nothing(
    tmp_path: Path, entry: Any
) -> None:
    out = tmp_path / "pack"
    write_pack(out, JOB, FILES, {**FIELDS, "section": entry}, force=False)
    for section_id in (None, "s4"):
        before = snapshot(out)
        with pytest.raises(CliError) as err:
            put_scope(out, section_id)
        assert "an unreadable scope" in err.value.message
        assert snapshot(out) == before
    put_scope(out, "s4", force=True)
    assert manifest(out)["section"]["id"] == "s4"


def test_every_force_command_holds_the_section_before_force(tmp_path: Path) -> None:
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "notes.md").write_text("mine\n", encoding="utf-8")
    with pytest.raises(CliError) as err:
        put_scope(foreign, "s4")
    assert f"--out {foreign} --section s4 --force`" in err.value.help[0]
    edited = tmp_path / "edited"
    put_scope(edited, "s4")
    (edited / "parts" / "001.md").write_text("edited\n", encoding="utf-8")
    with pytest.raises(CliError) as err2:
        put_scope(edited, "s4")
    assert f"--out {edited} --section s4 --force`" in err2.value.help[0]
    other = tmp_path / "other"
    write_pack(other, "other-job", FILES, FIELDS, force=False)
    with pytest.raises(CliError) as err3:
        put_scope(other, "s4")
    assert f"--out {other} --section s4 --force`" in err3.value.help[0]


def test_a_manifest_path_with_dots_is_still_never_touched_in_a_section_pack(
    tmp_path: Path,
) -> None:
    out = tmp_path / "pack"
    out.mkdir()
    victim = tmp_path / "victim.md"
    victim.write_text("keep\n", encoding="utf-8")
    planted = {
        "schema": MANIFEST_SCHEMA,
        "job": JOB,
        "section": {"id": "s3"},
        "files": {"../victim.md": sha("keep\n")},
    }
    (out / MANIFEST).write_text(json.dumps(planted), encoding="utf-8")
    put_scope(out, "s3", force=True)
    assert victim.read_text(encoding="utf-8") == "keep\n"


# --- a planted manifest ------------------------------------------------------------------------


def test_planted_manifest_cannot_reach_outside(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    out.mkdir()
    victim = tmp_path / "x"
    victim.write_text("precious\n", encoding="utf-8")
    absolute = tmp_path / "abs.txt"
    absolute.write_text("precious too\n", encoding="utf-8")
    planted = {
        "schema": MANIFEST_SCHEMA,
        "job": JOB,
        "files": {
            "../x": sha("precious\n"),
            str(absolute): sha("precious too\n"),
            "a\\..\\..\\x": "0",
            "ok.md": sha("pack file\n"),
            "manifest.json": "0",
            "bad-digest.md": 7,
        },
    }
    (out / MANIFEST).write_text(json.dumps(planted), encoding="utf-8")
    (out / "ok.md").write_bytes(b"pack file\n")
    (out / "bad-digest.md").write_text("not a pack file\n", encoding="utf-8")
    result = put(out, {"index.md": "i\n"})
    assert result.removed == ["ok.md"]
    assert victim.read_text(encoding="utf-8") == "precious\n"
    assert absolute.read_text(encoding="utf-8") == "precious too\n"
    assert (out / "bad-digest.md").exists()


def test_planted_manifest_naming_a_link_to_outside_is_ignored(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    outside = tmp_path / "outside"
    out.mkdir()
    outside.mkdir()
    (outside / "keep.md").write_text("keep\n", encoding="utf-8")
    make_link(out / "parts", outside)
    planted = {"schema": MANIFEST_SCHEMA, "job": JOB, "files": {"parts/keep.md": sha("keep\n")}}
    (out / MANIFEST).write_text(json.dumps(planted), encoding="utf-8")
    put(out, {"index.md": "i\n"})
    assert (outside / "keep.md").read_text(encoding="utf-8") == "keep\n"
