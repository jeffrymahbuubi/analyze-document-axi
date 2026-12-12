"""The reader's drawn rules: lines and thin rectangles of `get_cdrawings()` (add-table-rulings)."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from analyze_document_axi.pdf.reader import (
    MAX_RULE_THICKNESS,
    MIN_RULE_LENGTH,
    RawPage,
    Rule,
    read_pdf,
)

Draw = Callable[[Any], None]


def _read(tmp_path: Path, draw: Draw, rotation: int = 0) -> RawPage:
    """One page with one line of text and the drawings of `draw`."""
    doc = pymupdf.open()
    page = doc.new_page(width=432, height=648)
    page.insert_text((72, 40), "text", fontname="helv", fontsize=10)
    draw(page)
    if rotation:
        page.set_rotation(rotation)
    path = tmp_path / "drawn.pdf"
    path.write_bytes(doc.tobytes())
    doc.close()
    return read_pdf(path).pages[0]


def _line(p1: tuple[float, float], p2: tuple[float, float]) -> Draw:
    return lambda page: page.draw_line(p1, p2, width=0.5)


def _filled(rect: tuple[float, float, float, float]) -> Draw:
    return lambda page: page.draw_rect(rect, color=None, fill=(0, 0, 0), width=0)


def _stroked(rect: tuple[float, float, float, float]) -> Draw:
    return lambda page: page.draw_rect(rect, color=(0, 0, 0), width=0.5)


def test_constants() -> None:
    assert (MIN_RULE_LENGTH, MAX_RULE_THICKNESS) == (8.0, 2.0)


def test_horizontal_and_vertical_lines_give_one_rule_each(tmp_path: Path) -> None:
    def draw(page: Any) -> None:
        page.draw_line((50, 100), (250, 100), width=0.5)
        page.draw_line((60, 120), (60, 300), width=0.5)

    page = _read(tmp_path, draw)
    assert len(page.lines) == 1
    assert page.rules == [Rule(50.0, 100.0, 250.0, 100.0), Rule(60.0, 120.0, 60.0, 300.0)]


def test_thin_filled_rectangle_is_one_rule_on_its_middle(tmp_path: Path) -> None:
    page = _read(tmp_path, _filled((50, 100, 250, 100.75)))
    assert page.rules == [Rule(50.0, 100.4, 250.0, 100.4)]


def test_thin_tall_rectangle_is_a_vertical_rule(tmp_path: Path) -> None:
    page = _read(tmp_path, _filled((80, 100, 80.75, 300)))
    assert page.rules == [Rule(80.4, 100.0, 80.4, 300.0)]


def test_stroked_rectangle_gives_its_four_sides(tmp_path: Path) -> None:
    page = _read(tmp_path, _stroked((50, 100, 150, 140)))
    assert len(page.rules) == 4
    horizontal = [r for r in page.rules if r.y0 == r.y1]
    vertical = [r for r in page.rules if r.x0 == r.x1]
    assert sorted((r.x0, r.y0, r.x1) for r in horizontal) == [(50, 100, 150), (50, 140, 150)]
    assert sorted((r.x0, r.y0, r.y1) for r in vertical) == [(50, 100, 140), (150, 100, 140)]


def test_filled_rectangle_without_stroke_gives_no_rule(tmp_path: Path) -> None:
    assert _read(tmp_path, _filled((50, 100, 150, 140))).rules == []


def test_line_of_7_points_is_not_a_rule_and_one_of_9_is(tmp_path: Path) -> None:
    assert _read(tmp_path, _line((50, 100), (57, 100))).rules == []
    assert _read(tmp_path, _line((50, 100), (59, 100))).rules == [Rule(50.0, 100.0, 59.0, 100.0)]


def test_rectangle_thickness_limit(tmp_path: Path) -> None:
    assert len(_read(tmp_path, _filled((50, 100, 250, 101.5))).rules) == 1
    assert _read(tmp_path, _filled((50, 100, 250, 103))).rules == []


def test_slanted_line_and_curves_give_no_rule(tmp_path: Path) -> None:
    assert _read(tmp_path, _line((50, 200), (150, 190))).rules == []

    def bezier(page: Any) -> None:
        page.draw_bezier((50, 100), (100, 50), (150, 150), (200, 100))

    def circle(page: Any) -> None:
        page.draw_circle((100, 100), 30)

    assert _read(tmp_path, bezier).rules == []
    assert _read(tmp_path, circle).rules == []


def test_line_above_the_page_is_clipped_to_the_page(tmp_path: Path) -> None:
    page = _read(tmp_path, _line((100, -20), (100, 100)))
    assert page.rules == [Rule(100.0, 0.0, 100.0, 100.0)]


def test_rotated_page_has_no_rules(tmp_path: Path) -> None:
    page = _read(tmp_path, _line((50, 100), (250, 100)), rotation=90)
    assert page.rotation == 90
    assert page.rules == []


def test_page_without_drawings_has_no_rules(tmp_path: Path) -> None:
    assert _read(tmp_path, lambda page: None).rules == []


def test_rules_keep_drawing_order_and_are_stable(tmp_path: Path) -> None:
    def draw(page: Any) -> None:
        page.draw_line((50, 300), (250, 300), width=0.5)
        page.draw_line((50, 100), (250, 100), width=0.5)
        page.draw_line((70, 100), (70, 300), width=0.5)

    first = _read(tmp_path, draw)
    second = _read(tmp_path, draw)
    assert [r.y0 for r in first.rules[:2]] == [300.0, 100.0]
    assert first.rules == second.rules


@pytest.mark.parametrize("rotation", [0, 90])
def test_text_lines_are_unchanged_by_rules(tmp_path: Path, rotation: int) -> None:
    plain = _read(tmp_path, lambda page: None, rotation)
    ruled = _read(tmp_path, _line((50, 100), (250, 100)), rotation)
    assert plain.lines == ruled.lines
