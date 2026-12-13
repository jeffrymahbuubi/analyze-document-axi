"""`pdf/reader.py` writes a redacted PDF copy and reads it back (add-redaction U5, D14 and D15).

Invented PDFs only. The text layer is read with PyMuPDF directly, as an agent's viewer would.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import hashlib
import re
from pathlib import Path

import pymupdf
import pytest

from analyze_document_axi.contracts import CliError
from analyze_document_axi.pdf import reader
from analyze_document_axi.pdf.reader import RedactTarget, probe_pdf, redact_pdf
from helpers import Picture, Text, make_pdf

NAME = "Budi Contoh"
LINES = (
    "Rekening koran periode Desember",
    f"Nasabah: {NAME}",
    "Saldo akhir tercatat pada sistem",
)


def _text(path: Path) -> str:
    with pymupdf.open(path) as doc:
        return "\n".join(str(page.get_text()) for page in doc)


def _box(path: Path, needle: str, page: int = 1) -> reader.Box:
    with pymupdf.open(path) as doc:
        rect = doc[page - 1].search_for(needle)[0]
    return (rect.x0, rect.y0, rect.x1, rect.y1)


def _pattern(value: str) -> re.Pattern[bytes]:
    return re.compile(re.escape(value.encode()), re.IGNORECASE)


def _page(path: Path, lines: tuple[str, ...] = LINES, leading: float = 24.0) -> Path:
    runs = [Text(60, 100 + leading * n, line) for n, line in enumerate(lines)]
    return make_pdf(path, [runs])


def _with_extras(path: Path) -> Path:
    """The holder's name in a title, an author, a bookmark, a link, a comment, a form field and an
    attachment, as a real export might carry it."""
    doc = pymupdf.open(path)
    doc.set_metadata({"title": f"Statement of {NAME}", "author": NAME})
    doc.set_toc([[1, f"Account of {NAME}", 1]])
    page = doc[0]
    rect = pymupdf.Rect(60, 20, 200, 32)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": rect, "uri": f"mailto:{NAME}@example.com"})
    page.add_text_annot((300, 20), f"Check the file of {NAME}")
    widget = pymupdf.Widget()
    for name, value in (
        ("field_name", "holder"),
        ("field_type", pymupdf.PDF_WIDGET_TYPE_TEXT),
        ("field_value", NAME),
        ("rect", pymupdf.Rect(60, 300, 260, 320)),
    ):
        setattr(widget, name, value)
    page.add_widget(widget)
    doc.embfile_add("notes.txt", f"Notes about {NAME}".encode())
    path.write_bytes(doc.tobytes())
    doc.close()
    return path


def _redact(source: Path, out: Path, pieces: tuple[str, ...], terms: tuple[str, ...] = ()):
    targets = [RedactTarget(1, piece, _box(source, piece)) for piece in pieces]
    return redact_pdf(source, out, targets, terms)


def test_the_value_is_gone_and_its_label_is_kept(tmp_path: Path) -> None:
    source = _page(tmp_path / "in.pdf")
    stats = _redact(source, tmp_path / "out.pdf", (NAME,))
    text = _text(tmp_path / "out.pdf")
    assert NAME not in text and "Budi" not in text and "Contoh" not in text
    assert "Nasabah:" in text
    assert (stats.pages, stats.boxes, stats.fallback_boxes) == (1, 1, 0)


@pytest.mark.parametrize("leading", [10.5, 11.0, 14.0])
def test_lines_above_and_below_keep_their_full_text(tmp_path: Path, leading: float) -> None:
    source = _page(tmp_path / "in.pdf", leading=leading)
    assert _redact(source, tmp_path / "out.pdf", (NAME,)).boxes == 1
    text = _text(tmp_path / "out.pdf")
    assert LINES[0] in text and LINES[2] in text and "Nasabah:" in text
    assert NAME not in text


def test_a_piece_that_is_not_found_gives_one_fallback_box(tmp_path: Path) -> None:
    source = _page(tmp_path / "in.pdf")
    box = _box(source, "Saldo akhir tercatat")
    stats = redact_pdf(source, tmp_path / "out.pdf", [RedactTarget(1, "Sitti Nurbaya", box)], [])
    text = _text(tmp_path / "out.pdf")
    assert (stats.boxes, stats.fallback_boxes) == (1, 1)
    assert "Saldo akhir" not in text and LINES[0] in text and "Nasabah:" in text


def test_a_value_in_upper_case_elsewhere_on_the_page_is_removed(tmp_path: Path) -> None:
    lines = (*LINES, "TRANSFER KE BUDI CONTOH")
    source = _page(tmp_path / "in.pdf", lines)
    stats = _redact(source, tmp_path / "out.pdf", (NAME,), terms=(NAME,))
    text = _text(tmp_path / "out.pdf")
    assert "CONTOH" not in text.upper() and "TRANSFER KE" in text
    assert stats.boxes == 2


def test_a_page_rotated_by_90_degrees_is_redacted(tmp_path: Path) -> None:
    source = _page(tmp_path / "plain.pdf")
    doc = pymupdf.open(source)
    doc[0].set_rotation(90)
    (tmp_path / "in.pdf").write_bytes(doc.tobytes())
    doc.close()
    box = _box(tmp_path / "in.pdf", NAME)
    stats = redact_pdf(
        tmp_path / "in.pdf", tmp_path / "out.pdf", [RedactTarget(1, NAME, box)], [NAME]
    )
    text = _text(tmp_path / "out.pdf")
    assert NAME not in text and "Nasabah:" in text and LINES[2] in text
    assert stats.boxes == 1


def test_everything_else_that_holds_the_name_is_removed_and_counted(tmp_path: Path) -> None:
    source = _with_extras(_page(tmp_path / "in.pdf"))
    stats = _redact(source, tmp_path / "out.pdf", (NAME,))
    assert (stats.bookmarks, stats.links, stats.annotations) == (1, 1, 1)
    assert (stats.form_fields, stats.embedded_files, stats.metadata >= 2) == (1, 1, True)
    probe = probe_pdf(tmp_path / "out.pdf", [_pattern(NAME), _pattern("Budi"), _pattern("Contoh")])
    assert probe.metadata == []
    assert (probe.bookmarks, probe.links, probe.annotations) == (0, 0, 0)
    assert (probe.form_fields, probe.embedded_files, probe.object_hits) == (0, 0, 0)
    assert NAME not in "".join(probe.pages)
    raw = (tmp_path / "out.pdf").read_bytes()
    assert b"Budi" not in raw and "Budi".encode("utf-16-be") not in raw


def test_the_source_file_is_never_changed(tmp_path: Path) -> None:
    source = _with_extras(_page(tmp_path / "in.pdf"))
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    _redact(source, tmp_path / "out.pdf", (NAME,))
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    assert NAME in _text(source)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["in.pdf", "out.pdf"]  # no temporary file


def test_an_existing_output_is_replaced(tmp_path: Path) -> None:
    source = _page(tmp_path / "in.pdf")
    (tmp_path / "out.pdf").write_bytes(b"old")
    _redact(source, tmp_path / "out.pdf", (NAME,))
    assert NAME not in _text(tmp_path / "out.pdf")


def test_an_encrypted_source_is_refused(tmp_path: Path) -> None:
    doc = pymupdf.open(_page(tmp_path / "plain.pdf"))
    doc.save(tmp_path / "in.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="a", owner_pw="b")
    doc.close()
    with pytest.raises(CliError) as error:
        redact_pdf(tmp_path / "in.pdf", tmp_path / "out.pdf", [], [NAME])
    assert error.value.code == 1 and "encrypted" in error.value.message
    assert not (tmp_path / "out.pdf").exists()


def test_a_file_that_is_no_pdf_is_refused(tmp_path: Path) -> None:
    (tmp_path / "in.pdf").write_bytes(b"not a pdf")
    with pytest.raises(CliError):
        redact_pdf(tmp_path / "in.pdf", tmp_path / "out.pdf", [], [])
    with pytest.raises(CliError):
        probe_pdf(tmp_path / "in.pdf", [])


def test_probe_of_an_uncleaned_copy_finds_a_value_planted_in_a_comment(tmp_path: Path) -> None:
    source = _with_extras(_page(tmp_path / "in.pdf"))
    probe = probe_pdf(source, [_pattern("Check the file of Budi"), _pattern("Nobody Here")])
    assert probe.object_hits == 1  # the planted comment, not the absent value
    assert (probe.bookmarks, probe.links, probe.annotations) == (1, 1, 1)
    assert (probe.form_fields, probe.embedded_files) == (1, 1)
    assert any(NAME in value for value in probe.metadata)


def test_probe_reads_the_text_of_every_page_and_counts_the_images(tmp_path: Path) -> None:
    pages = [[Text(60, 100, "Halaman satu")], [Text(60, 100, "Halaman dua")]]
    pictures = [[Picture(60, 200, 100, 240, 100), Picture(120, 200, 160, 240, 200)], []]
    path = make_pdf(tmp_path / "in.pdf", pages, images=pictures)
    probe = probe_pdf(path, [])
    assert [text.strip() for text in probe.pages] == ["Halaman satu", "Halaman dua"]
    assert probe.images == 2
