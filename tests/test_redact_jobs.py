"""The redacted job id, manifest, writer and map (add-redaction, U4)."""

import hashlib
import shutil
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import (
    CliError,
    Manifest,
    PageRecord,
    RedactionInfo,
    doc_info,
    read_json,
)
from analyze_document_axi.redact import jobs
from analyze_document_axi.redact.jobs import (
    MAP_FILE,
    counts_by_type,
    redacted_job,
    redacted_job_id,
    redacted_manifest,
    redacted_name,
    redaction_info,
    write_map,
    write_redacted_job,
)
from analyze_document_axi.redact.types import REDACTION_SCHEMA, Entity, Occurrence
from analyze_document_axi.store import open_job
from helpers import make_block, make_job, make_table_block

JOB = "0123456789abcdef"
SOURCE_SHA = (JOB * 4)[:64]
ARTIFACTS = ("pages", "blocks", "sections", "manifest")


REDACTED = redacted_job_id(SOURCE_SHA)
NAME = "Budi Contoh"
ACCOUNT = "123-456-7890"


@pytest.fixture(autouse=True)
def _redact_registered(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setitem(COMMANDS, "redact", "analyze_document_axi.commands.redact")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    """Exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    raw = capsys.readouterr().out
    return code, raw, toon_format.loads(raw.strip())


def _statement(home: Path, *, file: str = "statement.pdf") -> None:
    table = make_table_block(
        1,
        3,
        [["Tanggal", "Keterangan", "Saldo"], ["01/12", "TRANSFER KE BUDI CONTOH", "1.250.000,00"]],
        header_rows=1,
        top=200,
    )
    blocks = [
        make_block(1, 0, "Laporan Rekening", kind="heading"),
        make_block(1, 1, f"Nasabah: {NAME}"),
        make_block(1, 2, f"No. Rekening: {ACCOUNT}"),
        table,
    ]
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 4}
    ]
    make_job(home, pages=pages, blocks=blocks, job_id=JOB, file=file)


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _entities() -> list[Entity]:
    return [
        Entity(
            "<PERSON_1>",
            "PERSON",
            "Budi Contoh",
            ["rules"],
            0.85,
            [Occurrence("block", 0, -1, 9, 20), Occurrence("block", 2, -1, 3, 14)],
        ),
        Entity(
            "<ACCOUNT_1>",
            "ACCOUNT",
            "123-456-7890",
            ["model", "rules"],
            0.9,
            [Occurrence("block", 1, -1, 5, 17)],
        ),
        Entity("<PERSON_2>", "PERSON", "Rina Teladan", ["rules"], 0.6, []),
    ]


def _info(*, model: dict[str, str] | None = None) -> RedactionInfo:
    return redaction_info(
        JOB,
        _entities(),
        detectors=["rules"] if model is None else ["rules", "model"],
        model=model,
        not_checked=["text inside images and figures"],
    )


PAGES: list[PageRecord] = [
    {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 1}
]


def _source(home: Path) -> Manifest:
    blocks = [make_block(1, 0, "Nasabah: Budi Contoh")]
    job = make_job(home, pages=PAGES, blocks=blocks, job_id=JOB, file="statement_Budi_Contoh.pdf")
    manifest = job.manifest()
    doc_info(manifest)["title"] = "Statement of Budi Contoh"
    doc_info(manifest)["author"] = "Budi Contoh"
    return manifest


# --- the id ------------------------------------------------------------------------------------


def test_the_id_is_16_hex_characters_and_differs_from_the_source() -> None:
    job_id = redacted_job_id(SOURCE_SHA)
    assert len(job_id) == 16 and all(c in "0123456789abcdef" for c in job_id)
    assert job_id != SOURCE_SHA[:16]
    assert job_id == hashlib.sha256(f"redact|{SOURCE_SHA}".encode()).hexdigest()[:16]


def test_two_runs_give_the_same_id_and_another_document_another_id() -> None:
    assert redacted_job_id(SOURCE_SHA) == redacted_job_id(SOURCE_SHA)
    assert redacted_job_id(SOURCE_SHA) != redacted_job_id("f" * 64)


def test_the_job_lives_in_the_store_under_its_id(home: Path) -> None:
    job = redacted_job(SOURCE_SHA)
    assert job.id == redacted_job_id(SOURCE_SHA)
    assert job.dir == home / "jobs" / job.id
    assert not job.dir.exists()  # creates nothing


def test_the_file_name_holds_the_first_eight_characters_of_the_source_id() -> None:
    assert redacted_name(JOB) == "redacted-01234567.pdf"


# --- the manifest ------------------------------------------------------------------------------


def test_the_manifest_hides_the_source_document(home: Path) -> None:
    source = _source(home)
    manifest = redacted_manifest(source, JOB, _info(), seconds=1.234)
    assert manifest["job"] == redacted_job_id(SOURCE_SHA)
    assert manifest["source"] == {
        "path": "",
        "name": "redacted-01234567.pdf",
        "size_bytes": 0,
        "sha256": "",
    }
    assert doc_info(manifest)["title"] is None and doc_info(manifest)["author"] is None
    assert doc_info(manifest)["page_count"] == 1
    assert manifest["seconds"] == 1.23 and manifest["status"] == "done"
    assert manifest.get("redaction") == _info()
    for key in ("schema", "extract_schema", "tool_version", "toc_source", "counts", "extractor"):
        assert manifest[key] == source[key]  # pyright: ignore[reportTypedDictNotRequiredAccess]
    assert "Budi" not in str(manifest) and "statement_" not in str(manifest)
    assert source["source"]["sha256"] == SOURCE_SHA  # the source manifest is not changed
    assert doc_info(source)["author"] == "Budi Contoh"


def test_the_info_counts_values_and_occurrences() -> None:
    info = redaction_info(
        JOB,
        _entities(),
        detectors=["rules", "model"],
        model={"repo": "example/model", "sha": "b" * 40},
        not_checked=["a", "b"],
    )
    assert info == {
        "schema": REDACTION_SCHEMA,
        "source_job": JOB,
        "detectors": ["rules", "model"],
        "model": {"repo": "example/model", "sha": "b" * 40},
        "entities": {"PERSON": 2, "ACCOUNT": 1},
        "occurrences": 3,
        "not_checked": ["a", "b"],
    }
    assert counts_by_type(_entities()) == {"PERSON": 2, "ACCOUNT": 1}
    assert counts_by_type([]) == {}


# --- the writer --------------------------------------------------------------------------------


def _write(home: Path) -> tuple[Manifest, Path]:
    source = _source(home)
    target = redacted_job(SOURCE_SHA)
    manifest = redacted_manifest(source, JOB, _info(), seconds=0.0)
    blocks = [make_block(1, 0, "Nasabah: <PERSON_1>")]
    write_redacted_job(target, manifest, PAGES, blocks, [])
    return manifest, target.dir


def test_the_writer_writes_the_four_files(home: Path) -> None:
    manifest, folder = _write(home)
    assert sorted(p.name for p in folder.iterdir()) == sorted(f"{n}.json" for n in ARTIFACTS)
    assert read_json(folder / "manifest.json") == manifest
    assert read_json(folder / "blocks.json")[0]["text"] == "Nasabah: <PERSON_1>"


def test_the_manifest_is_removed_first_and_written_last(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(home)
    order: list[str] = []
    real_unlink = Path.unlink
    real_write = jobs.write_json

    def unlink(self: Path, missing_ok: bool = False) -> None:
        order.append(f"unlink {self.name}")
        real_unlink(self, missing_ok=missing_ok)

    def write(path: Path, data: object) -> None:
        order.append(f"write {path.name}")
        real_write(path, data)

    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(jobs, "write_json", write)
    _write(home)
    assert order[0] == "unlink manifest.json"
    assert order[-1] == "write manifest.json"
    assert sorted(order[1:-1]) == ["write blocks.json", "write pages.json", "write sections.json"]


def test_a_figures_folder_of_an_older_run_is_removed(home: Path) -> None:
    _, folder = _write(home)
    (folder / "figures").mkdir()
    (folder / "figures" / "b1.png").write_bytes(b"png")
    _write(home)
    assert not (folder / "figures").exists()


def test_an_unfinished_job_cannot_be_opened_while_it_is_replaced(home: Path) -> None:
    _, folder = _write(home)
    assert open_job(folder.name).id == folder.name
    (folder / "manifest.json").unlink()
    with pytest.raises(CliError, match="not finished"):
        open_job(folder.name)


# --- the map -----------------------------------------------------------------------------------


def test_the_map_is_written_beside_the_source_artifacts(home: Path) -> None:
    source = _source(home)
    source_job = make_job(home, pages=[], blocks=[], job_id=JOB)
    _, folder = _write(home)
    before = {n: (source_job.dir / f"{n}.json").read_bytes() for n in ARTIFACTS if n != "manifest"}
    info = _info(model={"repo": "example/model", "sha": "c" * 40})
    write_map(source_job, redacted_job_id(source["source"]["sha256"]), _entities(), info)
    mapping = read_json(source_job.dir / MAP_FILE)
    assert mapping["schema"] == REDACTION_SCHEMA == "analyze-document-axi/redaction/v1"
    assert mapping["source_job"] == JOB and mapping["redacted_job"] == folder.name
    assert mapping["detectors"] == ["rules", "model"]
    assert mapping["model"] == {"repo": "example/model", "sha": "c" * 40}
    assert mapping["counts"] == {"entities": {"PERSON": 2, "ACCOUNT": 1}, "occurrences": 3}
    assert mapping["entities"][0] == {
        "placeholder": "<PERSON_1>",
        "type": "PERSON",
        "value": "Budi Contoh",
        "detectors": ["rules"],
        "score": 0.85,
        "occurrences": 2,
    }
    assert mapping["entities"][1]["detectors"] == ["model", "rules"]
    assert not (folder / MAP_FILE).exists()  # the redacted folder holds no map
    assert before == {
        n: (source_job.dir / f"{n}.json").read_bytes() for n in ARTIFACTS if n != "manifest"
    }
    assert sorted(p.name for p in source_job.dir.iterdir()) == sorted(
        [*(f"{n}.json" for n in ARTIFACTS), MAP_FILE]
    )


def test_a_second_map_replaces_the_first(home: Path) -> None:
    source_job = make_job(home, pages=[], blocks=[], job_id=JOB)
    write_map(source_job, "x" * 16, _entities(), _info())
    write_map(source_job, "x" * 16, _entities()[:1], _info())
    assert len(read_json(source_job.dir / MAP_FILE)["entities"]) == 1


# --- the redacted job in the store -------------------------------------------------------------


def test_files_are_created_only_in_the_redacted_job_and_as_the_map(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    before = _tree(home)
    _run(["redact", JOB], capsys)
    after = _tree(home)
    assert {k: v for k, v in after.items() if k in before} == before  # nothing changed
    new = sorted(set(after) - set(before))
    assert new == sorted(
        [
            f"jobs/{JOB}/redaction.json",
            *(f"jobs/{REDACTED}/{n}.json" for n in ("blocks", "manifest", "pages", "sections")),
        ]
    )


def test_the_map_names_the_values_only_in_the_source_job_folder(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _, raw, data = _run(["redact", JOB], capsys)
    path = Path(data["map"])
    assert path == (home / "jobs" / JOB / "redaction.json").absolute()
    mapping = read_json(path)
    assert mapping["schema"] == "analyze-document-axi/redaction/v1"
    held = {e["placeholder"]: e["value"] for e in mapping["entities"]}
    assert held == {"<PERSON_1>": NAME, "<ACCOUNT_1>": ACCOUNT}
    assert not (home / "jobs" / REDACTED / "redaction.json").exists()
    for file in (home / "jobs" / REDACTED).iterdir():
        assert NAME not in file.read_text(encoding="utf-8")
        assert ACCOUNT not in file.read_text(encoding="utf-8")
    assert NAME not in raw and ACCOUNT not in raw


def test_the_redacted_job_is_listed_like_any_job(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _run(["redact", JOB], capsys)
    _, _, data = _run(["home"], capsys)
    rows = {row["id"]: row for row in data["jobs"]}
    assert set(rows) == {JOB, REDACTED}
    assert rows[REDACTED]["file"] == f"redacted-{JOB[:8]}.pdf"
    assert rows[REDACTED]["pages"] == rows[JOB]["pages"] == 1


def test_the_manifest_records_the_redaction(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _statement(home)
    _run(["redact", JOB], capsys)
    info = read_json(home / "jobs" / REDACTED / "manifest.json")["redaction"]
    assert info["source_job"] == JOB
    assert info["detectors"] == ["rules"]
    assert info["entities"] == {"PERSON": 1, "ACCOUNT": 1}
    assert info["occurrences"] == 3


def test_lookups_still_work_when_the_source_job_is_removed(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _run(["redact", JOB], capsys)
    shutil.rmtree(home / "jobs" / JOB)
    for argv in (["page", REDACTED, "--page", "1"], ["table", REDACTED], ["toc", REDACTED]):
        code, raw, _ = _run(argv, capsys)
        assert code == 0
        assert NAME not in raw and ACCOUNT not in raw
    for file in (home / "jobs").rglob("*"):
        if file.is_file():
            assert NAME not in file.read_text(encoding="utf-8")


def test_the_redacted_job_hides_the_source_document(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home, file="statement_Budi_Contoh.pdf")
    code, raw, data = _run(["redact", JOB], capsys)
    assert code == 0
    assert "Budi_Contoh" not in raw and data["file"] == f"redacted-{JOB[:8]}.pdf"
    manifest = read_json(home / "jobs" / REDACTED / "manifest.json")
    assert manifest["source"] == {
        "path": "",
        "name": f"redacted-{JOB[:8]}.pdf",
        "size_bytes": 0,
        "sha256": "",
    }
    for argv in (["page", REDACTED, "--page", "1"], ["toc", REDACTED], ["table", REDACTED]):
        _, text, shown = _run(argv, capsys)
        assert shown["file"] == f"redacted-{JOB[:8]}.pdf"
        assert "Budi_Contoh" not in text
    for file in (home / "jobs" / REDACTED).iterdir():
        assert "Budi_Contoh" not in file.read_text(encoding="utf-8")
