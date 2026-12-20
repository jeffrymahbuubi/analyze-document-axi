"""Fixed pitch through `read_pdf` on drawn PDFs (fix-book-captions-listings-code, unit U1)."""

from pathlib import Path

import pymupdf
import pytest

from analyze_document_axi.pdf import reader
from analyze_document_axi.pdf.reader import RawLine, read_pdf
from helpers import Text, make_pdf

_CODE = [
    "def add(a, b):",
    "    total = a + b",
    "    return total",
    "result = add(1, 2)",
    "print(result)",
    "value = result * 3",
]


def _pdf(tmp_path: Path, font: str, lines: list[str] = _CODE) -> Path:
    runs = [Text(72, 100 + 14 * i, line, font=font) for i, line in enumerate(lines)]
    return make_pdf(tmp_path / "p.pdf", [runs])


def _lines(path: Path) -> list[RawLine]:
    return read_pdf(path).pages[0].lines


def _never(font: str, flags: int) -> bool:
    return False


def test_unnamed_fixed_pitch_font_gives_mono_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reader, "is_mono", _never)
    lines = _lines(_pdf(tmp_path, "cour"))
    assert len(lines) == 6
    assert all(line.mono for line in lines)


def test_proportional_font_stays_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reader, "is_mono", _never)
    lines = _lines(_pdf(tmp_path, "helv"))
    assert len(lines) == 6
    assert not any(line.mono for line in lines)


def test_five_lines_are_enough_and_four_are_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reader, "is_mono", _never)
    assert all(line.mono for line in _lines(_pdf(tmp_path, "cour", _CODE[:5])))
    assert not any(line.mono for line in _lines(_pdf(tmp_path, "cour", _CODE[:4])))


def test_real_is_mono_gives_the_same_result(tmp_path: Path) -> None:
    lines = _lines(_pdf(tmp_path, "cour"))
    assert len(lines) == 6
    assert all(line.mono for line in lines)


def test_real_is_mono_leaves_helv_text(tmp_path: Path) -> None:
    assert not any(line.mono for line in _lines(_pdf(tmp_path, "helv")))


def test_short_symbol_inside_a_fixed_pitch_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reader, "is_mono", _never)
    runs = [Text(72, 100 + 14 * i, line, font="cour") for i, line in enumerate(_CODE)]
    runs.append(Text(72, 100 + 14 * 6, "x = 1 ", font="cour"))
    runs.append(Text(72 + 6 * 0.6 * 10, 100 + 14 * 6, "->", font="helv"))
    lines = _lines(make_pdf(tmp_path / "s.pdf", [runs]))
    assert len(lines) == 7
    assert all(line.mono for line in lines)


def test_prose_with_an_inline_fixed_word_stays_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reader, "is_mono", _never)
    runs = [Text(72, 100 + 14 * i, line, font="cour") for i, line in enumerate(_CODE)]
    runs.append(Text(72, 250, "Call the helper named ", font="helv"))
    start = 72 + pymupdf.get_text_length("Call the helper named ", fontname="helv", fontsize=10)
    runs.append(Text(start, 250, "add_numbers_now", font="cour"))
    lines = _lines(make_pdf(tmp_path / "w.pdf", [runs]))
    prose = [line for line in lines if "Call the helper" in line.text]
    assert len(prose) == 1 and "add_numbers_now" in prose[0].text and not prose[0].mono
    assert sum(line.mono for line in lines) == 6
