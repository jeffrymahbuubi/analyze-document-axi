from typing import Any

import toon_format

from analyze_document_axi.contracts import Payload, est_tokens
from analyze_document_axi.output import (
    BIN,
    command_line,
    render,
    render_data,
    render_error,
)


def _rows(n: int) -> list[dict[str, Any]]:
    return [
        {"id": f"s{i}", "level": 1 + i % 3, "title": f"Section number {i}, with a comma", "page": i}
        for i in range(n)
    ]


def _payload(n: int, **kwargs: Any) -> Payload:
    return Payload(
        data={"job": "3f2a", "sections": _rows(n)}, rows_key="sections", total=n, **kwargs
    )


def test_bin_name() -> None:
    assert BIN == "analyze-document-axi"


def test_render_adds_count_line_and_decodes() -> None:
    out = render(_payload(5, help=["Run `x`"]), argv=["toc", "3f2a"], max_tokens=4000)
    doc = toon_format.loads(out)
    assert doc["count"] == "5 of 5 total"
    assert len(doc["sections"]) == 5
    assert doc["sections"][2]["title"] == "Section number 2, with a comma"
    assert doc["help"] == ["Run `x`"]
    assert list(doc)[:3] == ["job", "count", "sections"]  # count sits before the rows


def test_render_drops_rows_to_budget_and_points_to_offset() -> None:
    out = render(_payload(400), argv=["toc", "3f2a", "--depth", "2"], max_tokens=800)
    doc = toon_format.loads(out)
    shown = len(doc["sections"])
    assert 0 < shown < 400
    assert est_tokens(out + "\n") <= 800
    assert doc["count"] == f"{shown} of 400 total"
    assert doc["help"][0] == (
        f"Run `{BIN} toc 3f2a --depth 2 --offset {shown}` for the next {400 - shown} sections"
    )
    # the rows are the leading ones, in order
    assert [r["id"] for r in doc["sections"]] == [f"s{i}" for i in range(shown)]


def test_render_budget_on_400_rows_for_each_budget() -> None:
    for budget in (500, 1000, 4000, 20000):
        out = render(_payload(400), argv=["toc", "x"], max_tokens=budget)
        toon_format.loads(out)
        assert est_tokens(out + "\n") <= budget  # the CLI adds the final newline


def test_render_fits_every_budget_including_the_final_newline() -> None:
    for budget in range(500, 620):
        out = render(_payload(400), argv=["toc", "x"], max_tokens=budget)
        assert est_tokens(out + "\n") <= budget


def test_offset_replaces_an_earlier_offset_in_the_help_line() -> None:
    payload = Payload(
        data={"sections": _rows(300)[100:]}, rows_key="sections", total=300, offset=100
    )
    out = render(payload, argv=["toc", "3f2a", "--offset", "100", "--limit", "200"], max_tokens=500)
    doc = toon_format.loads(out)
    shown = len(doc["sections"])
    assert doc["count"] == f"{shown} of 300 total"
    assert f"--offset {100 + shown}" in doc["help"][0]
    assert "--offset 100" not in doc["help"][0]
    assert "--limit 200" in doc["help"][0]


def test_offset_goes_before_a_double_dash_separator() -> None:
    payload = Payload(data={"hits": _rows(2)}, rows_key="hits", total=5)
    out = render(payload, argv=["search", "ab12", "--limit", "2", "--", "-x"])
    doc = toon_format.loads(out)
    assert "search ab12 --limit 2 --offset 2 -- -x" in doc["help"][0]


def test_render_keeps_at_least_one_row_even_over_budget() -> None:
    payload = Payload(
        data={"sections": [{"id": "s1", "title": "x" * 5000}]}, rows_key="sections", total=1
    )
    doc = toon_format.loads(render(payload, argv=["toc", "x"], max_tokens=500))
    assert len(doc["sections"]) == 1


def test_render_empty_rows_prints_no_count_line() -> None:
    payload = Payload(data={"message": "0 sections", "sections": []}, rows_key="sections", total=0)
    doc = toon_format.loads(render(payload, argv=["toc", "x"], max_tokens=4000))
    assert "count" not in doc
    assert doc["message"] == "0 sections"


def test_render_caps_help_lines_at_four() -> None:
    payload = Payload(data={"job": "x"}, help=[f"Run `{i}`" for i in range(6)])
    doc = toon_format.loads(render(payload, argv=["x"], max_tokens=4000))
    assert len(doc["help"]) == 4


def test_render_without_rows_key_equals_render_data_plus_help() -> None:
    data = {"job": "x", "blocks": [{"id": "b1", "text": "a\n  b"}]}
    payload = Payload(data=data, help=["Run `a`"])
    assert render(payload, argv=["page"], max_tokens=4000) == render_data(
        {**data, "help": ["Run `a`"]}
    )


def test_render_data_round_trips_multiline_text_and_none() -> None:
    data = {
        "n": 3,
        "flag": True,
        "label": None,
        "blocks": [{"id": "b1", "text": "def f():\n    return 1\n\n    x = 2", "bbox": "1,2,3,4"}],
    }
    assert toon_format.loads(render_data(data)) == data


def test_render_error_shape_and_default_help() -> None:
    doc = toon_format.loads(render_error("no job", ["Run `analyze-document-axi`"]))
    assert doc == {"error": "no job", "help": ["Run `analyze-document-axi`"]}
    fallback = toon_format.loads(render_error("boom"))
    assert fallback["error"] == "boom"
    assert fallback["help"]


def test_command_line_quotes_arguments_with_spaces() -> None:
    assert (
        command_line(["toc", "3f2a", "--depth", "1"]) == "analyze-document-axi toc 3f2a --depth 1"
    )
    assert command_line(["page", "3f2a", "--label", "A 1"]) == (
        'analyze-document-axi page 3f2a --label "A 1"'
    )
