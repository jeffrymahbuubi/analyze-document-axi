"""EPUB figures and captions: image entries, inline drawings, labels, links, remote references.

The XHTML is written in each test; the walker never touches a file or a socket.
"""

import socket
from collections.abc import Mapping

import pytest

from analyze_document_axi.contracts import Block, CaptionInfo, FigureInfo, Locator
from analyze_document_axi.epub.content import DocContext, DocResult, read_document
from epub_helpers import xhtml

SHA = "ab" * 32
HREF = "OEBPS/ch02.xhtml"
IMAGES = {"OEBPS/images/a.png": "image/png", "OEBPS/images/b.jpg": "image/jpeg"}
FIG = '<figure><img src="images/a.png"/><figcaption>{}</figcaption></figure>'


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the content reader opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)


def read(body: str, *, images: Mapping[str, str] = IMAGES) -> DocResult:
    return read_document(xhtml(body), DocContext(SHA, 2, HREF, "/6/4", {}, images), None)


def loc_of(block: Block) -> Locator:
    value = block.get("loc")
    assert value is not None
    return value


def caption_of(block: Block) -> CaptionInfo:
    value = block.get("caption")
    assert value is not None
    return value


def figure_of(block: Block) -> FigureInfo:
    value = block.get("figure")
    assert value is not None
    return value


def texts(result: DocResult) -> list[str]:
    return [b["text"] for b in result.blocks]


def kinds(result: DocResult) -> list[str]:
    return [b["kind"] for b in result.blocks]


def test_figure_with_caption() -> None:
    result = read(
        '<figure><img src="images/a.png" alt=""/><figcaption>Figure 4-1. A cover</figcaption>'
        "</figure>"
    )
    figure, caption = result.blocks
    assert figure["kind"] == "figure"
    assert loc_of(figure).get("src") == "OEBPS/images/a.png"
    assert loc_of(figure)["cfi"] == "/6/4!/4/2/2"
    assert figure["text"] == ""
    assert figure_of(figure) == {
        "graphics": "image",
        "name": "Figure 4-1",
        "caption": caption["id"],
        "caption_page": 2,
    }
    assert caption["kind"] == "caption"
    assert caption_of(caption) == {
        "type": "figure",
        "name": "Figure 4-1",
        "number": "4-1",
        "target": figure["id"],
        "target_page": 2,
    }


def test_figure_with_the_caption_above_it() -> None:
    result = read(
        '<figure><figcaption>Figure 2. Top</figcaption><img src="images/a.png"/></figure>'
    )
    caption, figure = result.blocks
    assert figure_of(figure)["caption"] == caption["id"]
    assert caption_of(caption)["target"] == figure["id"]


def test_caption_without_a_label_has_an_empty_name() -> None:
    figure, caption = read(FIG.format("A plain caption")).blocks
    assert caption_of(caption)["name"] == ""
    assert caption_of(caption)["number"] == ""
    assert caption_of(caption)["target"] == figure["id"]
    assert figure_of(figure)["name"] is None
    assert figure_of(figure)["caption"] == caption["id"]


@pytest.mark.parametrize(
    ("caption", "name", "number"),
    [
        ("Figure 3. Text", "Figure 3", "3"),
        ("Figure 4-1: Text", "Figure 4-1", "4-1"),
        ("Fig. 2.1 Text", "Fig. 2.1", "2.1"),
        ("Figure B.2 Text", "Figure B.2", "B.2"),
        ("FIGURE 7", "FIGURE 7", "7"),
        ("See Figure 3 above", "", ""),
        ("Figure without number", "", ""),
    ],
)
def test_caption_label_name_and_number(caption: str, name: str, number: str) -> None:
    figure, cap = read(FIG.format(caption)).blocks
    assert (caption_of(cap)["name"], caption_of(cap)["number"]) == (name, number)
    assert figure_of(figure)["name"] == (name or None)


def test_two_figures_with_two_captions_pair_in_order() -> None:
    result = read(
        '<figure><img src="images/a.png"/><figcaption>Figure 1. a</figcaption></figure>'
        '<figure><img src="images/b.jpg"/><figcaption>Figure 2. b</figcaption></figure>'
    )
    f1, c1, f2, c2 = result.blocks
    assert figure_of(f1)["caption"] == c1["id"] and caption_of(c1)["target"] == f1["id"]
    assert figure_of(f2)["caption"] == c2["id"] and caption_of(c2)["target"] == f2["id"]
    assert loc_of(f2).get("src") == "OEBPS/images/b.jpg"


def test_figure_without_caption_is_unlinked() -> None:
    figure = read('<p>Text</p><div><img src="images/a.png" alt="Photo"/></div>').blocks[1]
    assert figure["kind"] == "figure"
    assert figure_of(figure) == {
        "graphics": "image",
        "name": None,
        "caption": None,
        "caption_page": None,
    }


@pytest.mark.parametrize(
    "body",
    [
        '<p><img src="images/a.png" alt="Alt text"/><img src="images/b.jpg"/></p>',
        '<p><a href="x"><img src="images/a.png"/></a></p><div><img src="images/b.jpg"/></div>',
        '<div><img src="images/a.png"/> <img src="images/b.jpg"/></div>',
    ],
)
def test_image_alone_in_its_block_is_a_figure(body: str) -> None:
    result = read(body)
    assert kinds(result) == ["figure", "figure"]
    assert [b["order"] for b in result.blocks] == [0, 1]


def test_inline_svg_alone_is_a_drawing_figure() -> None:
    block = read('<div><svg xmlns="http://www.w3.org/2000/svg"><text>in</text></svg></div>').blocks[
        0
    ]
    assert block["kind"] == "figure"
    assert figure_of(block)["graphics"] == "drawing"
    assert "src" not in loc_of(block)
    assert loc_of(block)["cfi"] == "/6/4!/4/2/2"


def test_inline_svg_with_caption() -> None:
    result = read("<figure><svg><rect/></svg><figcaption>Figure 9. Plot</figcaption></figure>")
    assert figure_of(result.blocks[0])["name"] == "Figure 9"
    assert figure_of(result.blocks[0])["graphics"] == "drawing"


def test_remote_image_is_counted_and_never_a_figure() -> None:
    result = read('<p><img src="https://example.com/a.png" alt=""/></p><p>After</p>')
    assert result.remote == 1
    assert kinds(result) == ["text"]


@pytest.mark.parametrize(
    "src",
    ["http://e.com/a.png", "//cdn.e.com/a.png", "data:image/png;base64,AAAA", "ftp://h/a.png"],
)
def test_every_scheme_or_host_reference_is_remote(src: str) -> None:
    result = read(f'<div><img src="{src}"/></div>')
    assert result.remote == 1
    assert result.blocks == []


def test_remote_image_in_running_text_keeps_its_alt_and_is_counted() -> None:
    result = read('<p>See <img src="https://example.com/a.png" alt="the logo"/> here</p>')
    assert texts(result) == ["See the logo here"]
    assert result.remote == 1


@pytest.mark.parametrize(
    "src", ["images/missing.png", "../../outside.png", "", "../OEBPS/images/../x.png"]
)
def test_image_missing_or_outside_the_archive_makes_no_figure(src: str) -> None:
    result = read(f'<div><img src="{src}"/></div><p>x</p>', images={"outside.png": "image/png"})
    assert kinds(result) == ["text"]
    assert result.remote == 0


def test_image_path_resolves_relative_to_the_document() -> None:
    result = read('<div><img src="../OEBPS/images/a.png"/><img src="images/%61.png"/></div>')
    assert [loc_of(b).get("src") for b in result.blocks] == ["OEBPS/images/a.png"] * 2
