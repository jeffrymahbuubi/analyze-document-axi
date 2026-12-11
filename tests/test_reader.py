# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import os
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest
import toon_format

from analyze_document_axi.contracts import CliError
from analyze_document_axi.pdf.reader import (
    MONO_FONT_PATTERN,
    TEXT_FLAGS,
    clean_text,
    is_mono,
    read_pdf,
)
from helpers import Text, make_pdf

ROMAN_THEN_ARABIC = [
    {"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
    {"startpage": 2, "prefix": "", "style": "D", "firstpagenum": 1},
]
ARIAL = Path("C:/Windows/Fonts/arial.ttf")


def _pages(count: int) -> list[list[Text]]:
    return [[Text(72, 100, f"Page text {n}")] for n in range(1, count + 1)]


def _names_a_command(error: CliError) -> None:
    assert any("`analyze-document-axi " in line for line in error.help), error.help


def test_page_labels_roman_then_arabic(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "b.pdf", _pages(4), labels=ROMAN_THEN_ARABIC)
    content = read_pdf(pdf)
    assert [p.label for p in content.pages] == ["i", "ii", "1", "2"]
    assert [p.page for p in content.pages] == [1, 2, 3, 4]
    assert content.pdf["has_page_labels"] is True


def test_no_page_labels(tmp_path: Path) -> None:
    content = read_pdf(make_pdf(tmp_path / "b.pdf", _pages(3)))
    assert [p.label for p in content.pages] == [None, None, None]
    assert content.pdf["has_page_labels"] is False


def test_outline_with_and_without_targets(tmp_path: Path) -> None:
    toc = [(1, "Chapter One", 1), (2, "Scope", 2), (2, "Detached", -1)]
    content = read_pdf(make_pdf(tmp_path / "b.pdf", _pages(3), toc=toc))
    assert content.outline == [
        {"level": 1, "title": "Chapter One", "page": 1},
        {"level": 2, "title": "Scope", "page": 2},
        {"level": 2, "title": "Detached", "page": -1},
    ]
    assert content.pdf["has_outline"] is True


def test_no_outline(tmp_path: Path) -> None:
    content = read_pdf(make_pdf(tmp_path / "b.pdf", _pages(2)))
    assert content.outline == []
    assert content.pdf["has_outline"] is False
    assert content.pdf["page_count"] == 2
    assert content.pdf["title"] is None


def test_line_facts_size_bold_and_mono(tmp_path: Path) -> None:
    runs = [
        Text(72, 100, "Body line", "helv", 10),
        Text(72, 130, "Heading", "hebo", 14),
        Text(72, 160, "x = 1", "cour", 9),
    ]
    page = read_pdf(make_pdf(tmp_path / "b.pdf", [runs])).pages[0]
    body, heading, code = page.lines
    assert (body.text, body.size, body.bold, body.mono) == ("Body line", 10.0, False, False)
    assert (heading.size, heading.bold, heading.mono) == (14.0, True, False)
    assert (code.size, code.bold, code.mono) == (9.0, False, True)
    assert "Courier" in code.font
    assert page.width == 432
    assert page.height == 648
    assert page.rotation == 0


def test_text_layer_spaces_are_kept(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "b.pdf", [[Text(72, 100, "        return  x   + 1", "cour")]])
    assert read_pdf(pdf).pages[0].lines[0].text == "        return  x   + 1"


def test_rotated_page_keeps_unrotated_size_and_boxes(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=432, height=648)
    page.insert_text((72, 100), "hello", fontname="helv", fontsize=10)
    page.set_rotation(90)
    path = tmp_path / "rotated.pdf"
    path.write_bytes(doc.tobytes())
    doc.close()
    raw = read_pdf(path).pages[0]
    assert raw.rotation == 90
    assert (raw.width, raw.height) == (432, 648)
    assert raw.lines[0].bbox[0] == pytest.approx(72, abs=1)
    assert raw.lines[0].bbox[1] == pytest.approx(90, abs=3)


def test_progress_is_reported_per_page(tmp_path: Path) -> None:
    seen: list[tuple[int, int]] = []
    read_pdf(
        make_pdf(tmp_path / "b.pdf", _pages(3)), lambda done, total: seen.append((done, total))
    )
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_page_without_text_is_read_with_no_lines(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "b.pdf", [[Text(72, 100, "text")], [], [Text(72, 100, "more")]])
    pages = read_pdf(pdf).pages
    assert [len(p.lines) for p in pages] == [1, 0, 1]


def test_mupdf_diagnostics_never_reach_stdout(tmp_path: Path, home: Path) -> None:
    pdf = make_pdf(tmp_path / "damaged.pdf", _pages(2), toc=[(1, "A", 1), (1, "B", 2)])
    data = bytearray(pdf.read_bytes())
    start = data.index(b"stream\n")  # a content stream keyword; the object is no longer a stream
    data[start : start + 6] = b"xxxxxx"
    pdf.write_bytes(bytes(data))
    # a fresh process: PyMuPDF binds its message output to the real stdout when it is imported
    script = (
        "import sys\n"
        "from analyze_document_axi import cli\n"
        "sys.exit(cli.run(['index', sys.argv[1]]))\n"
    )
    env = {**os.environ, "ANALYZE_DOCUMENT_AXI_HOME": str(home)}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script, str(pdf)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "MuPDF" not in result.stdout
    assert toon_format.loads(result.stdout.strip())["pages"] == 2


def test_garbage_bytes_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "junk.pdf"
    path.write_bytes(b"this is not a pdf at all, just some bytes")
    with pytest.raises(CliError) as err:
        read_pdf(path)
    assert err.value.code == 1
    assert "not a readable PDF" in err.value.message
    _names_a_command(err.value)


def test_non_pdf_document_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("plain text that MuPDF can open but is not a PDF\n", encoding="utf-8")
    with pytest.raises(CliError, match="not a readable PDF"):
        read_pdf(path)


def test_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(CliError, match="File not found") as err:
        read_pdf(tmp_path / "missing.pdf")
    _names_a_command(err.value)


def test_password_protected_pdf_is_refused(tmp_path: Path) -> None:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "secret", fontname="helv")
    path = tmp_path / "locked.pdf"
    path.write_bytes(
        doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="user", owner_pw="owner")
    )
    doc.close()
    with pytest.raises(CliError) as err:
        read_pdf(path)
    assert err.value.code == 1
    assert "password-protected" in err.value.message
    _names_a_command(err.value)


def test_pdf_without_any_text_is_refused(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "scan.pdf", [[], []])
    with pytest.raises(CliError) as err:
        read_pdf(pdf)
    assert err.value.code == 1
    assert "no text layer" in err.value.message
    assert "scanned PDFs are not supported yet" in err.value.message
    _names_a_command(err.value)


def test_unreadable_pdf_content_error_names_a_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("page tree is broken")

    monkeypatch.setattr("analyze_document_axi.pdf.reader._read_open_pdf", broken)
    with pytest.raises(CliError, match="Could not read") as err:
        read_pdf(make_pdf(tmp_path / "b.pdf", _pages(1)))
    _names_a_command(err.value)


@pytest.mark.skipif(not ARIAL.exists(), reason="needs a system TrueType font with ligatures")
def test_ligatures_are_expanded_to_plain_letters(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname="arial", fontfile=str(ARIAL))
    page.insert_text((72, 100), "\ufb01nal \ufb02ow \ufb03x", fontname="arial", fontsize=10)
    path = tmp_path / "lig.pdf"
    path.write_bytes(doc.tobytes())
    doc.close()
    text = read_pdf(path).pages[0].lines[0].text.replace("\xa0", " ")
    assert text == "final flow ffix"


def test_surrogates_are_replaced() -> None:
    cleaned = clean_text("a\ud800b\udfffc")
    assert cleaned == "a\ufffdb\ufffdc"
    cleaned.encode("utf-8")  # must not raise


def test_text_flags_keep_whitespace_and_clip_to_the_media_box() -> None:
    assert TEXT_FLAGS & pymupdf.TEXT_PRESERVE_WHITESPACE
    assert TEXT_FLAGS & pymupdf.TEXT_MEDIABOX_CLIP
    assert not TEXT_FLAGS & pymupdf.TEXT_PRESERVE_LIGATURES


@pytest.mark.parametrize(
    "name",
    ["Courier", "ABCDEF+Consolas-Bold", "Menlo-Regular", "DejaVuSansMono", "LucidaConsole"],
)
def test_mono_font_names(name: str) -> None:
    assert MONO_FONT_PATTERN.search(name)
    assert is_mono(name, 0)


@pytest.mark.parametrize("name", ["Helvetica", "ArialUnicodeMS", "TimesNewRomanPSMT"])
def test_proportional_font_names_are_not_mono(name: str) -> None:
    assert not is_mono(name, 0)


def test_fixed_pitch_flag_makes_a_font_mono() -> None:
    assert is_mono("SomeUnknownFont", int(pymupdf.TEXT_FONT_MONOSPACED))
