import importlib
from pathlib import Path

import pytest

from analyze_document_axi.contracts import CliError, PageRecord, doc_info, write_json
from analyze_document_axi.store import (
    file_sha256,
    home_dir,
    job_for,
    jobs_root,
    list_jobs,
    open_job,
)
from helpers import Text, make_block, make_job, make_pdf

PAGE: PageRecord = {
    "page": 1,
    "label": None,
    "width": 432,
    "height": 648,
    "rotation": 0,
    "blocks": 1,
}


def _job(home: Path, job_id: str, created_at: str = "2026-01-01T00:00:00+00:00") -> None:
    make_job(
        home,
        pages=[PAGE],
        blocks=[make_block(1, 0, "hello")],
        job_id=job_id,
        created_at=created_at,
    )


def test_home_from_env(home: Path) -> None:
    assert home_dir() == home
    assert jobs_root() == home / "jobs"


def test_home_default_is_in_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANALYZE_DOCUMENT_AXI_HOME", raising=False)
    monkeypatch.chdir(tmp_path)
    assert home_dir() == tmp_path / ".analyze-document"
    assert jobs_root() == tmp_path / ".analyze-document" / "jobs"


def test_file_sha256_and_job_for(tmp_path: Path, home: Path) -> None:
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"abc")
    digest = file_sha256(pdf)
    assert digest == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    job = job_for(digest)
    assert job.id == digest[:16]
    assert job.dir == home / "jobs" / digest[:16]
    assert not (home / "jobs").exists()  # creates nothing


def test_file_sha256_unreadable_file(tmp_path: Path) -> None:
    with pytest.raises(CliError) as caught:
        file_sha256(tmp_path / "missing.pdf")
    assert caught.value.code == 1
    assert caught.value.help


def test_open_job_by_full_id_and_prefix(home: Path) -> None:
    _job(home, "3f2a9c0d11223344")
    assert open_job("3f2a9c0d11223344").id == "3f2a9c0d11223344"
    job = open_job("3F2A")  # case-insensitive prefix
    assert job.id == "3f2a9c0d11223344"
    assert job.manifest()["job"] == "3f2a9c0d11223344"
    assert job.pages() == [PAGE]
    assert job.blocks()[0]["text"] == "hello"
    assert job.sections() == []
    assert job.path("blocks") == job.dir / "blocks.json"


def test_open_job_prefix_too_short_is_usage_error(home: Path) -> None:
    _job(home, "abcd000000000000")
    with pytest.raises(CliError) as caught:
        open_job("ab")
    assert caught.value.code == 2
    assert "4" in caught.value.message


def test_open_job_unknown_prefix(home: Path) -> None:
    with pytest.raises(CliError) as caught:
        open_job("deadbeef")
    assert caught.value.code == 1
    assert caught.value.help == ["Run `analyze-document-axi` to see the indexed documents"]


def test_open_job_ambiguous_prefix_lists_matches(home: Path) -> None:
    _job(home, "abcd000000000001")
    _job(home, "abcd000000000002")
    with pytest.raises(CliError) as caught:
        open_job("abcd")
    assert caught.value.code == 1
    assert "abcd000000000001" in caught.value.message
    assert "abcd000000000002" in caught.value.message
    assert open_job("abcd000000000002").id == "abcd000000000002"
    assert any("`analyze-document-axi" in line for line in caught.value.help)


def test_open_job_unfinished_points_to_index(home: Path) -> None:
    folder = home / "jobs" / "aaaa000000000000"
    write_json(folder / "blocks.json", [])  # artifacts written, manifest never was
    with pytest.raises(CliError) as caught:
        open_job("aaaa")
    assert caught.value.code == 1
    assert "index" in caught.value.help[0]


def test_open_job_with_unfinished_manifest_status_is_refused(home: Path) -> None:
    folder = home / "jobs" / "bbbb000000000000"
    write_json(folder / "manifest.json", {"job": "bbbb000000000000", "status": "running"})
    with pytest.raises(CliError) as caught:
        open_job("bbbb")
    assert "index" in caught.value.help[0]


def test_list_jobs_newest_first_and_skips_broken_folder(home: Path) -> None:
    _job(home, "1111000000000000", "2026-01-01T00:00:00+00:00")
    _job(home, "2222000000000000", "2026-03-01T00:00:00+00:00")
    _job(home, "3333000000000000", "2026-02-01T00:00:00+00:00")
    (home / "jobs" / "4444000000000000").mkdir()  # no manifest
    corrupt = home / "jobs" / "5555000000000000"
    corrupt.mkdir()
    (corrupt / "manifest.json").write_text("{not json", encoding="utf-8")
    assert [m["job"] for m in list_jobs()] == [
        "2222000000000000",
        "3333000000000000",
        "1111000000000000",
    ]


def test_list_jobs_skips_manifests_the_home_view_cannot_read(home: Path) -> None:
    _job(home, "1111000000000000")
    odd: dict[str, dict[str, object]] = {
        "6666000000000000": {"job": "6666000000000000", "created_at": "2026-05-01T00:00:00+00:00"},
        "7777000000000000": {
            "job": "7777000000000000",
            "created_at": "2026-05-01T00:00:00+00:00",
            "status": "done",
            "toc_source": "none",
        },
        "8888000000000000": {
            "job": "8888000000000000",
            "created_at": "2026-05-01T00:00:00+00:00",
            "status": "running",
            "toc_source": "none",
            "source": {"name": "a.pdf"},
            "pdf": {"page_count": 1},
        },
    }
    for job_id, manifest in odd.items():
        write_json(home / "jobs" / job_id / "manifest.json", manifest)
    assert [m["job"] for m in list_jobs()] == ["1111000000000000"]


def test_list_jobs_without_store_folder(home: Path) -> None:
    assert list_jobs() == []
    assert not (home / "jobs").exists()


def test_make_job_output_opens_with_open_job(home: Path) -> None:
    pages: list[PageRecord] = [{**PAGE, "label": "i"}, {**PAGE, "page": 2, "blocks": 0}]
    blocks = [make_block(1, 0, "def f():\n    pass", kind="code", mono=True)]
    make_job(home, pages=pages, blocks=blocks, job_id="9999000000000000", file="x.pdf")
    job = open_job("9999")
    manifest = job.manifest()
    assert manifest["source"]["name"] == "x.pdf"
    assert manifest["status"] == "done"
    assert doc_info(manifest)["page_count"] == 2
    assert doc_info(manifest)["has_page_labels"] is True
    assert manifest["counts"]["blocks"] == 1
    assert manifest["counts"]["code_blocks"] == 1
    assert manifest["counts"]["pages_without_text"] == 1
    assert job.blocks() == blocks
    assert job.blocks()[0]["lines"] == 2
    assert job.pages() == pages


def test_make_pdf_builds_four_pages_with_bookmarks_and_labels(tmp_path: Path) -> None:
    pymupdf = importlib.import_module("pymupdf")  # only helpers and reader tests use the library
    runs = [[Text(72, 100, f"    page {i} body  text")] for i in range(1, 5)]
    labels = [
        {"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
        {"startpage": 2, "prefix": "", "style": "D", "firstpagenum": 1},
    ]
    toc = [(1, "Part", 1), (2, "Chapter", 3)]
    path = make_pdf(tmp_path / "book.pdf", runs, toc=toc, labels=labels)
    first = path.read_bytes()
    with pymupdf.open(path) as doc:
        assert doc.page_count == 4
        assert [page.get_label() for page in doc] == ["i", "ii", "1", "2"]
        assert doc.get_toc() == [[1, "Part", 1], [2, "Chapter", 3]]
        assert doc[0].get_text() == "    page 1 body  text\n"  # spaces survive
        assert (doc[0].rect.width, doc[0].rect.height) == (432, 648)
    assert make_pdf(tmp_path / "again.pdf", runs, toc=toc, labels=labels).read_bytes() == first
