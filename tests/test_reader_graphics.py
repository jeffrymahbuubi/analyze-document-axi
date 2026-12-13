"""The reader's images, drawing boxes and region crop (add-figures-captions, unit U1)."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false

from pathlib import Path

import pymupdf
import pytest

from analyze_document_axi.contracts import CliError
from analyze_document_axi.pdf.reader import read_pdf, render_region
from helpers import Picture, Text, make_pdf

_TEXT = [Text(72, 60, "Heading line")]
_PNG = b"\x89PNG\r\n\x1a\n"


def _page(tmp_path: Path, **kwargs: object):
    path = make_pdf(tmp_path / "g.pdf", [_TEXT], **kwargs)  # type: ignore[arg-type]
    return read_pdf(path).pages[0]


def test_picture_gives_one_image_with_its_box(tmp_path: Path) -> None:
    page = _page(tmp_path, images=[[Picture(100, 150, 300, 300)]])
    assert len(page.images) == 1
    for got, want in zip(page.images[0].bbox, (100, 150, 300, 300), strict=True):
        assert got == pytest.approx(want, abs=0.1)
    assert page.images[0].digest


def test_digest_follows_content(tmp_path: Path) -> None:
    page = _page(
        tmp_path,
        images=[
            [
                Picture(50, 150, 150, 250, shade=40),
                Picture(200, 150, 300, 250, shade=200),
                Picture(50, 300, 150, 400, shade=40),
            ]
        ],
    )
    first, second, third = (image.digest for image in page.images)
    assert first != second
    assert first == third


def test_shape_gives_a_drawing_box_and_its_rules(tmp_path: Path) -> None:
    page = _page(tmp_path, rects=[[(100, 150, 300, 300)]])
    assert len(page.drawings) == 1
    for got, want in zip(page.drawings[0], (100, 150, 300, 300), strict=True):
        assert got == pytest.approx(want, abs=1.0)
    assert len(page.rules) == 4


def test_picture_left_of_the_page_is_clipped(tmp_path: Path) -> None:
    page = _page(tmp_path, images=[[Picture(-20, 150, 200, 300)]])
    assert len(page.images) == 1
    assert page.images[0].bbox[0] == 0.0
    assert page.images[0].bbox[2] == pytest.approx(200, abs=0.1)


def test_picture_outside_the_page_is_dropped(tmp_path: Path) -> None:
    page = _page(tmp_path, images=[[Picture(500, 150, 600, 300)]])
    assert page.images == []


def test_rotated_page_has_no_images_or_drawings(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=432, height=648)
    page.insert_text((72, 100), "hello", fontname="helv", fontsize=10)
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 8, 8))
    page.insert_image(pymupdf.Rect(100, 150, 300, 300), pixmap=pix)
    page.draw_rect(pymupdf.Rect(100, 350, 300, 450), color=(0, 0, 0))
    page.set_rotation(90)
    path = tmp_path / "rotated.pdf"
    path.write_bytes(doc.tobytes())
    doc.close()
    raw = read_pdf(path).pages[0]
    assert raw.images == []
    assert raw.drawings == []
    assert raw.rules == []


def test_text_only_page_has_neither(tmp_path: Path) -> None:
    page = _page(tmp_path)
    assert page.images == []
    assert page.drawings == []


def test_reading_twice_gives_equal_lists(tmp_path: Path) -> None:
    path = make_pdf(
        tmp_path / "g.pdf",
        [_TEXT],
        images=[[Picture(100, 150, 300, 300)]],
        rects=[[(100, 350, 300, 450)]],
    )
    first, second = read_pdf(path).pages[0], read_pdf(path).pages[0]
    assert first.images == second.images
    assert first.drawings == second.drawings


def test_one_cdrawings_call_per_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = make_pdf(tmp_path / "g.pdf", [_TEXT], rects=[[(100, 350, 300, 450)]])
    calls: list[int] = []
    original = pymupdf.Page.get_cdrawings

    def counting(self: pymupdf.Page, *args: object, **kwargs: object):
        calls.append(1)
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(pymupdf.Page, "get_cdrawings", counting)
    read_pdf(path)
    assert len(calls) == 1


def test_render_region_gives_png_of_the_expected_size(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "g.pdf", [_TEXT], images=[[Picture(100, 150, 300, 300)]])
    data, width, height = render_region(path, 1, (96, 146, 304, 304), 150)
    assert data.startswith(_PNG)
    assert width == pytest.approx(434, abs=1)
    assert height == pytest.approx(330, abs=1)


def test_render_region_is_deterministic(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "g.pdf", [_TEXT], images=[[Picture(100, 150, 300, 300)]])
    box = (96, 146, 304, 304)
    assert render_region(path, 1, box, 150) == render_region(path, 1, box, 150)


def test_render_region_page_out_of_range(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "g.pdf", [_TEXT])
    with pytest.raises(CliError) as err:
        render_region(path, 99, (0, 0, 100, 100), 150)
    assert err.value.code == 1
    assert err.value.help


def test_render_region_unreadable_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(CliError) as err:
        render_region(bad, 1, (0, 0, 100, 100), 150)
    assert err.value.code == 1
    assert err.value.help
    with pytest.raises(CliError):
        render_region(tmp_path / "missing.pdf", 1, (0, 0, 100, 100), 150)
