"""`figure --image`: the crop of a figure from the indexed PDF (invented data only)."""

import shutil
import struct
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block
from analyze_document_axi.store import open_job
from helpers import Picture, Text, make_pdf

BIN = "analyze-document-axi"


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> None:
    """The lead registers `figure` in `commands/__init__.py` later; tests do it for themselves."""
    monkeypatch.setitem(COMMANDS, "figure", "analyze_document_axi.commands.figure")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


# --- the crop, on an indexed PDF ---


def _paper_pdf(path: Path) -> Path:
    """Page 1: a sentence, a 300x200 image, the caption `Figure 3: Fine tuning`, more text."""
    return make_pdf(
        path,
        [
            [
                Text(72, 60, "An invented opening sentence about the topic."),
                Text(72, 330, "Figure 3: Fine tuning"),
                Text(72, 400, "More invented body words follow here."),
            ]
        ],
        images=[[Picture(66, 100, 366, 300)]],
    )


def _index(pdf: Path, capsys: pytest.CaptureFixture[str]) -> tuple[str, Block]:
    code, _, summary = _run(["index", str(pdf)], capsys)
    assert code == 0
    job = open_job(str(summary["job"]))
    (figure,) = [b for b in job.blocks() if b["kind"] == "figure"]
    return job.id, figure


def _png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def test_crop_of_a_figure(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    job, figure = _index(_paper_pdf(tmp_path / "paper.pdf"), capsys)
    assert figure["bbox"] == [66, 100, 366, 300]
    code, _, doc = _run(["figure", job, figure["id"], "--image"], capsys)
    assert code == 0
    target = home / "jobs" / job / "figures" / f"{figure['id']}.png"
    assert doc["image"] == str(target)
    assert target.is_file()
    width, height = _png_size(target.read_bytes())
    assert abs(width - 642) <= 2 and abs(height - 433) <= 2
    assert doc["image_size"] == f"{width}x{height}"
    assert doc["dpi"] == 150
    keys = list(doc)
    assert (
        keys.index("caption") < keys.index("image") < keys.index("image_size") < keys.index("dpi")
    )
    assert keys.index("dpi") < keys.index("source")
    assert not any("--image" in line and "to render" in line for line in doc["help"])


def test_the_same_crop_twice_writes_the_same_bytes(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, figure = _index(_paper_pdf(tmp_path / "paper.pdf"), capsys)
    _run(["figure", job, figure["id"], "--image"], capsys)
    target = home / "jobs" / job / "figures" / f"{figure['id']}.png"
    first = target.read_bytes()
    code, _, _ = _run(["figure", job, figure["id"], "--image"], capsys)
    assert code == 0
    assert target.read_bytes() == first


def test_crop_to_a_chosen_file_and_resolution(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    job, figure = _index(_paper_pdf(tmp_path / "paper.pdf"), capsys)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    argv = ["figure", job, figure["id"], "--image", "--out", "shots/fig3.png", "--dpi", "100"]
    code, _, doc = _run(argv, capsys)
    assert code == 0
    written = work / "shots" / "fig3.png"
    assert doc["image"] == str(written)
    assert doc["dpi"] == 100
    width, height = _png_size(written.read_bytes())
    assert abs(width - 428) <= 2 and abs(height - 289) <= 2
    assert not (home / "jobs" / job / "figures").exists()


def test_crop_is_clipped_to_the_page(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = make_pdf(
        tmp_path / "cover.pdf",
        [[Text(72, 600, "Only words down here.")]],
        images=[[Picture(0, 0, 432, 300)]],
    )
    job, figure = _index(pdf, capsys)
    _, _, doc = _run(["figure", job, figure["id"], "--image", "--dpi", "72"], capsys)
    assert doc["image_size"] == "432x304"  # 4 pt margin below only


def test_output_that_is_not_a_png_path(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, figure = _index(_paper_pdf(tmp_path / "paper.pdf"), capsys)
    target = tmp_path / "fig3.txt"
    code, _, doc = _run(["figure", job, figure["id"], "--image", "--out", str(target)], capsys)
    assert code == 2
    assert ".png" in doc["error"]
    assert not target.exists()


@pytest.mark.parametrize("dpi", ["600", "71", "0"])
def test_resolution_out_of_range(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], dpi: str
) -> None:
    job, figure = _index(_paper_pdf(tmp_path / "paper.pdf"), capsys)
    code, _, _ = _run(["figure", job, figure["id"], "--image", "--dpi", dpi], capsys)
    assert code == 2
    assert not (home / "jobs" / job / "figures").exists()


def test_lookup_without_image_leaves_the_pdf_alone(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _paper_pdf(tmp_path / "paper.pdf")
    job, figure = _index(pdf, capsys)
    before = [_run(["figure", job], capsys)[1], _run(["figure", job, figure["id"]], capsys)[1]]
    pdf.unlink()
    after = [_run(["figure", job], capsys)[1], _run(["figure", job, figure["id"]], capsys)[1]]
    assert after == before
    assert not (home / "jobs" / job / "figures").exists()


def test_moved_pdf_is_named_and_found_again_with_pdf(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _paper_pdf(tmp_path / "paper.pdf")
    job, figure = _index(pdf, capsys)
    moved = tmp_path / "elsewhere" / "paper.pdf"
    moved.parent.mkdir()
    shutil.move(pdf, moved)
    code, _, doc = _run(["figure", job, figure["id"], "--image"], capsys)
    assert code == 1
    assert str(pdf) in doc["error"]
    assert f"Run `{BIN} figure {job} {figure['id']} --image --pdf <path>`" in " ".join(doc["help"])
    assert not (home / "jobs" / job / "figures").exists()
    code, _, doc = _run(["figure", job, figure["id"], "--image", "--pdf", str(moved)], capsys)
    assert code == 0
    assert Path(doc["image"]).is_file()


def test_another_file_at_the_path_is_refused(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _paper_pdf(tmp_path / "paper.pdf")
    job, figure = _index(pdf, capsys)
    make_pdf(pdf, [[Text(72, 100, "A different document.")]])
    code, _, doc = _run(["figure", job, figure["id"], "--image"], capsys)
    assert code == 1
    assert "differs from the indexed one" in doc["error"]
    assert str(pdf) in doc["error"]
    assert any(f"{BIN} index " in line for line in doc["help"])
    assert not (home / "jobs" / job / "figures").exists()
