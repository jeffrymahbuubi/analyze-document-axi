"""EPUB content documents: blocks, text rules, page breaks, hidden elements, figures, ids.

The XHTML is written in each test (`read` wraps a body in a complete document); the walker never
touches a file or a socket.
"""

import socket
from collections.abc import Mapping

import pytest

from analyze_document_axi.contracts import NO_FONT, Block, CliError, Locator
from analyze_document_axi.epub.content import (
    MAX_DEPTH,
    DocContext,
    DocResult,
    decode_document,
    read_document,
)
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


def read(
    body: str,
    *,
    label: str | None = None,
    breaks: Mapping[str, str] | None = None,
    images: Mapping[str, str] = IMAGES,
    page: int = 2,
) -> DocResult:
    ctx = DocContext(SHA, page, HREF, "/6/4", breaks or {}, images)
    return read_document(xhtml(body), ctx, label)


def loc_of(block: Block) -> Locator:
    value = block.get("loc")
    assert value is not None
    return value


def texts(result: DocResult) -> list[str]:
    return [b["text"] for b in result.blocks]


def kinds(result: DocResult) -> list[str]:
    return [b["kind"] for b in result.blocks]


def labels(result: DocResult) -> list[str | None]:
    return [loc_of(b)["label"] for b in result.blocks]


def cfis(result: DocResult) -> list[str]:
    return [loc_of(b)["cfi"] for b in result.blocks]


# ---- blocks, lists, locators ----------------------------------------------------------------


def test_heading_paragraph_and_list() -> None:
    result = read(
        "<h2>Setup</h2><p>Run it.</p><ol><li>One</li><li>Two<ul><li>Deep</li></ul></li></ol>"
    )
    assert texts(result) == ["Setup", "Run it.", "1. One", "2. Two", "  - Deep"]
    assert kinds(result) == ["heading", "text", "text", "text", "text"]
    assert [b["level"] for b in result.blocks] == [2, None, None, None, None]


@pytest.mark.parametrize("level", [1, 2, 3, 4, 5, 6])
def test_heading_level_is_the_tag_number(level: int) -> None:
    block = read(f"<h{level}>Title</h{level}>").blocks[0]
    assert (block["kind"], block["level"]) == ("heading", level)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "<ol><li>a<ol><li>b</li><li>c</li></ol></li><li>d</li></ol><ol><li>x</li></ol>",
            ["1. a", "  1. b", "  2. c", "2. d", "1. x"],
        ),
        ('<ol start="4"><li>x</li><li>y</li></ol>', ["4. x", "5. y"]),
        ('<ol start="oops"><li>x</li></ol>', ["1. x"]),
        ("<ul><li>a<ul><li>b<ul><li>c</li></ul></li></ul></li></ul>", ["- a", "  - b", "    - c"]),
        ("<li>stray</li>", ["- stray"]),
        (
            "<ul><li><p>First</p><p>Second</p></li><li>Next</li></ul>",
            ["- First", "Second", "- Next"],
        ),
        ("<ul><li><h3>Head</h3><p>Body</p></li></ul>", ["Head", "- Body"]),
        ("<ul><li><pre>x = 1</pre><p>then</p></li></ul>", ["x = 1", "- then"]),
        ("<ul><li><ul><li>in</li></ul></li></ul><p>after</p>", ["  - in", "after"]),
        ("<dl><dt>Term</dt><dd>Meaning</dd></dl>", ["Term", "Meaning"]),
    ],
)
def test_lists_and_definitions(body: str, expected: list[str]) -> None:
    assert texts(read(body)) == expected


def test_footnote_aside_is_a_text_block_at_its_place() -> None:
    result = read('<p>Body.</p><aside epub:type="footnote" id="n1"><p>A note.</p></aside>')
    assert texts(result) == ["Body.", "A note."]
    assert result.anchors["n1"] == 1


def test_cfi_of_a_paragraph() -> None:
    result = read("<p>One</p><p>Two</p><p>Three</p>")
    assert cfis(result) == ["/6/4!/4/2", "/6/4!/4/4", "/6/4!/4/6"]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('<div><br/><hr/><span id="s"></span><p>Here</p></div>', ["/6/4!/4/2/8"]),
        ("<div><section><p>a</p><p>b</p></section></div>", ["/6/4!/4/2/2/2", "/6/4!/4/2/2/4"]),
        (
            "<div>Loose <b>bold</b> x<p>Para</p>tail</div>",
            ["/6/4!/4/2", "/6/4!/4/2/4", "/6/4!/4/2"],
        ),
    ],
)
def test_cfi_counts_every_element_child(body: str, expected: list[str]) -> None:
    assert cfis(read(body)) == expected


def test_loc_holds_href_cfi_and_label() -> None:
    block = read("<p>Text</p>", label="iv").blocks[0]
    assert loc_of(block) == {"href": HREF, "cfi": "/6/4!/4/2", "label": "iv"}


def test_text_directly_inside_a_container_is_a_block() -> None:
    result = read("<div>Loose text <b>bold</b> here<p>Then a paragraph</p>tail</div>")
    assert texts(result) == ["Loose text bold here", "Then a paragraph", "tail"]


@pytest.mark.parametrize("body", ["", "<p></p><p>   </p><div/>", "<div>\n  \n</div>\n"])
def test_nothing_to_read_makes_no_block(body: str) -> None:
    assert read(body).blocks == []


def test_skipped_elements_leave_no_text() -> None:
    result = read(
        "<p>Keep</p><script>var x = 1;</script><style>p { color: red }</style>"
        "<audio>sound</audio><video>movie</video><object>obj</object><iframe>frame</iframe>"
        "<template><p>tpl</p></template><p>Also</p>"
    )
    assert texts(result) == ["Keep", "Also"]


def test_head_title_and_script_self_closing_leave_the_body_intact() -> None:
    doc = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title/><script src="a.js"/>'
        '<style/><meta charset="utf-8"/></head><body><p>Hello</p><p>World</p></body></html>'
    )
    result = read_document(doc, DocContext(SHA, 1, HREF, "/6/2", {}, {}), None)
    assert texts(result) == ["Hello", "World"]
    assert cfis(result)[0] == "/6/2!/4/2"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('<p>Let <math alttext="x squared"><mi>x</mi></math> be.</p>', "Let x squared be."),
        ("<p>Let <math><mi>x</mi></math> be.</p>", "Let be."),
        ('<p>Claim<a epub:type="noteref" href="#n1">1</a> stands.</p>', "Claim[^1] stands."),
        ('<p>Claim<a role="doc-noteref" href="#n1">2</a>.</p>', "Claim[^2]."),
        ('<p>See <a href="x.xhtml">the chapter</a>.</p>', "See the chapter."),
        ("<p>Chart: <svg><text>axis</text></svg> end.</p>", "Chart: end."),
        ('<p>Press <img src="k.png" alt="Enter"/> twice</p>', "Press Enter twice"),
        ('<p>Press <img src="images/a.png"/> twice</p>', "Press twice"),
    ],
)
def test_inline_replacements(body: str, expected: str) -> None:
    result = read(body)
    assert texts(result) == [expected]
    assert kinds(result) == ["text"]


def test_stray_end_tags_and_unclosed_elements_do_not_break_the_walk() -> None:
    result = read("</p><p>One<p>Two</div><b>bold</p>" + "</i>" * 200_000 + "<p>b</p>")
    assert texts(result)[0] == "One"
    assert texts(result)[-1] == "b"


def test_nesting_beyond_the_limit_is_refused_and_up_to_it_is_read() -> None:
    with pytest.raises(CliError, match="deeper than"):
        read("<span>" * (MAX_DEPTH + 5) + "x")
    assert texts(read("<div>" * (MAX_DEPTH - 3) + "<p>x</p>")) == ["x"]


# ---- anchors --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "anchors"),
    [
        (
            '<p>Before</p><section id="s"><h2>Setup</h2><p>T</p></section><p id="p3">A</p>',
            {"s": 1, "p3": 3},
        ),
        ('<h1 id="t">Title</h1><p id="a">One</p>', {"t": 0, "a": 1}),
        ('<p>One</p><p>Two</p><div id="end"></div><span id="tail"/>', {"end": 2, "tail": 2}),
        ('<p>One</p><p>Two <span id="mid">in</span> the middle</p>', {"mid": 1}),
        ('<p>One</p><hr id="rule"/><p>Two</p>', {"rule": 1}),
        ('<p>One</p><div hidden="" id="h"><p>gone</p></div><p>Two</p>', {"h": 1}),
        ('<p id="a">One</p><p id="a">Two</p>', {"a": 0}),
    ],
)
def test_anchors_map_an_id_to_the_first_block_at_or_after_it(
    body: str, anchors: dict[str, int]
) -> None:
    assert read(body).anchors == anchors


# ---- text rules -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("<p>a&nbsp;b &mdash; c</p>", "a b \u2014 c"),
        ("<p>&#65;&#x42; &lt;tag&gt; &amp;</p>", "AB <tag> &"),
        (
            "<p>\n    The <em>one</em>\n    <code>two</code>\n      and\n   more.\n  </p>",
            "The one two and more.",
        ),
        ("<p>\n   <em>one</em> <code>two</code>\n  </p>", "one two"),
        ("<p>a\t\tb\u00a0\u00a0c</p>", "a b c"),
        ("<p>con\u00adsider&shy;ation</p>", "consideration"),
        ("<p>first<br/>second<br>third</p>", "first\nsecond\nthird"),
        ("<p>a  <br/>  b</p>", "a\nb"),
        ("<p><br/>x<br/></p>", "x"),
        ("<p>a\x00b</p>", "ab"),
        ("<h1>The <i>Big</i> Idea</h1>", "The Big Idea"),
        ("<p><![CDATA[1 < 2 & 3]]></p>", "1 < 2 & 3"),
        ("<p>a\r\nb</p>", "a b"),
    ],
)
def test_text_rules(body: str, expected: str) -> None:
    assert texts(read(body)) == [expected]


def test_br_lines_are_counted() -> None:
    assert read("<p>first<br/>second<br>third</p>").blocks[0]["lines"] == 3


def test_no_text_heading_or_caption_block_holds_a_tab() -> None:
    result = read(
        "<h2>a\tb</h2><p>c\td\u00a0\te</p>" + FIG.format("Figure 1. x\ty") + "<ul><li>\tz</li></ul>"
    )
    assert kinds(result) == ["heading", "text", "figure", "caption", "text"]
    assert all("\t" not in b["text"] for b in result.blocks)


# ---- code -----------------------------------------------------------------------------------


def test_highlighted_code_keeps_indentation() -> None:
    block = read('<pre>def f():\n    <span class="k">return</span> 1</pre>').blocks[0]
    assert block["kind"] == "code"
    assert block["text"] == "def f():\n    return 1"
    assert block["whitespace"] == "markup"
    assert block["lines"] == 2


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("<pre>\n\n  a\n    b\n\n  \n</pre>", "\n  a\n    b"),
        ("<pre>a\t b  \n\n\tc</pre>", "a\t b  \n\n\tc"),
        ("<pre>one\r\ntwo\r\n  three\rfour</pre>", "one\ntwo\n  three\nfour"),
        (
            "<pre><![CDATA[if (a < b && c > d) {\n  x();\n}]]></pre>",
            "if (a < b && c > d) {\n  x();\n}",
        ),
        ("<pre>a &lt; b &amp;&amp; c &amp;lt; d</pre>", "a < b && c &lt; d"),
        ("<pre>a\u00a0\u00a0b</pre>", "a  b"),
        ("<pre>a<br/>b</pre>", "a\nb"),
        ("<pre>con\u00adsider</pre>", "con\u00adsider"),
    ],
)
def test_code_text_is_kept_exactly(body: str, expected: str) -> None:
    assert read(body).blocks[0]["text"] == expected


def test_whitespace_only_code_makes_no_block() -> None:
    assert read("<pre>\n   \n</pre>").blocks == []


def test_only_code_is_marked_markup_whitespace() -> None:
    result = read("<p>text</p><pre>code</pre><h2>h</h2>")
    assert [b["whitespace"] for b in result.blocks] == [None, "markup", None]


# ---- page breaks and labels -----------------------------------------------------------------


def test_page_break_inside_a_chapter() -> None:
    result = read(
        '<p>Before</p><span epub:type="pagebreak" title="170" id="Page_170">170</span>'
        "<h2>After</h2>"
    )
    assert texts(result) == ["Before", "After"]
    assert labels(result) == [None, "170"]
    assert result.label == "170"


@pytest.mark.parametrize(
    "marker",
    [
        '<span epub:type="pagebreak" id="p9">ix</span>',
        '<div role="doc-pagebreak" aria-label="ix"></div>',
        '<span epub:type="pagebreak" title="ix"/>',
        '<span epub:type="x pagebreak y" title="ix"></span>',
        '<span epub:type="pagebreak"> i\n x </span>'.replace(" i\n x ", "ix"),
    ],
)
def test_marker_label_comes_from_title_aria_label_or_text(marker: str) -> None:
    result = read(f"<p>a</p>{marker}<p>b</p>")
    assert labels(result) == [None, "ix"]
    assert texts(result) == ["a", "b"]


def test_marker_inside_a_paragraph_labels_the_next_block() -> None:
    result = read(
        '<p>Starts here <span epub:type="pagebreak" title="8"/> and goes on</p><p>Next</p>'
    )
    assert texts(result) == ["Starts here and goes on", "Next"]
    assert labels(result) == [None, "8"]


def test_label_given_to_read_document_is_on_the_first_block() -> None:
    result = read("<p>a</p><p>b</p>", label="vii")
    assert labels(result) == ["vii", "vii"]
    assert result.label == "vii"


def test_label_leaves_the_document_and_carries_to_the_next() -> None:
    first = read('<p>a</p><span epub:type="pagebreak" title="7"/><p>b</p>')
    assert first.label == "7"
    assert labels(read("<p>c</p>", label=first.label)) == ["7"]
    assert read("<p>a</p>").label is None


def test_page_list_target_labels_from_its_element() -> None:
    result = read(
        '<p>a</p><h2 id="p169">Heading</h2><p>b</p><p id="p170">c</p>',
        breaks={"p169": "169", "p170": "170"},
    )
    assert labels(result) == [None, "169", "169", "170"]
    assert result.label == "170"
    assert "Heading" in texts(result)


def test_page_list_target_on_an_empty_anchor() -> None:
    assert labels(read('<p>a</p><a id="x"/><p>b</p>', breaks={"x": "iv"})) == [None, "iv"]


# ---- hidden elements ------------------------------------------------------------------------


def test_hidden_page_list_adds_no_block() -> None:
    result = read(
        '<nav epub:type="toc"><ol><li><a href="a.xhtml">Chapter</a></li></ol></nav>'
        '<nav epub:type="page-list" hidden=""><ol><li><a href="a.xhtml#p1">1</a></li></ol></nav>'
    )
    assert texts(result) == ["1. Chapter"]
    assert result.hidden == 1


@pytest.mark.parametrize(
    "attrs",
    [
        'hidden=""',
        "hidden",
        'aria-hidden="true"',
        'aria-hidden="TRUE"',
        'style="display:none"',
        'style="color: red; display : none ;"',
    ],
)
def test_hidden_elements_are_dropped_and_counted(attrs: str) -> None:
    result = read(f"<p>Shown</p><div {attrs}><p>Secret</p></div><p>Also shown</p>")
    assert texts(result) == ["Shown", "Also shown"]
    assert result.hidden == 1


@pytest.mark.parametrize(
    ("body", "shown", "hidden"),
    [
        ('<p aria-hidden="false">Shown</p>', ["Shown"], 0),
        (
            '<div hidden=""><p hidden="">a</p><p aria-hidden="true">b</p></div><p hidden="">c</p>',
            [],
            2,
        ),
        ('<p>a<br hidden=""/>b <img src="images/a.png" alt="X" hidden=""/>c</p>', ["ab c"], 2),
        ('<p>a <span hidden="">secret</span>b</p>', ["a b"], 1),
        ('<p>a</p><span epub:type="pagebreak" title="1"/>', ["a"], 0),
        ("<header><p>Running head</p></header>", ["Running head"], 0),
    ],
)
def test_hidden_counts_roots_only(body: str, shown: list[str], hidden: int) -> None:
    result = read(body)
    assert texts(result) == shown
    assert result.hidden == hidden
    assert all(b["furniture"] is None for b in result.blocks)


def test_hidden_image_makes_no_figure_and_is_not_remote() -> None:
    result = read('<div hidden=""><img src="https://x.org/a.png"/></div>')
    assert result.blocks == []
    assert result.remote == 0


# ---- ids and determinism --------------------------------------------------------------------


def test_block_fields_of_an_epub_block() -> None:
    result = read("<h1>T</h1><p>p</p><pre>c</pre>", page=5)
    for index, block in enumerate(result.blocks):
        assert block["page"] == 5
        assert block["order"] == index
        assert block["bbox"] == []
        assert block["font"] == NO_FONT
        assert block["furniture"] is None
        assert block["section"] is None
        assert block["table"] is None
        assert block["id"].startswith("b") and len(block["id"]) == 13


def test_font_is_a_copy_not_the_shared_constant() -> None:
    result = read("<p>a</p><p>b</p>")
    result.blocks[0]["font"]["bold"] = True
    assert NO_FONT["bold"] is False
    assert result.blocks[1]["font"]["bold"] is False


def test_two_reads_give_equal_blocks_and_unique_ids() -> None:
    body = (
        "<h1>T</h1><p>a</p><p>a</p><ul><li>x</li><li>x</li></ul>"
        + FIG.format("Figure 1. c")
        + "<pre>c</pre><table><tr><td>1</td><td>2</td></tr><tr><td>3</td><td>4</td></tr></table>"
    )
    first, second = read(body), read(body)
    assert first.blocks == second.blocks
    assert first.anchors == second.anchors
    ids = [b["id"] for b in first.blocks]
    assert len(set(ids)) == len(ids)


def test_ids_depend_on_the_file_the_page_and_the_cfi_not_on_the_text() -> None:
    body = "<p>a</p><p>b</p>"
    other_file = DocContext("cd" * 32, 2, HREF, "/6/4", {}, IMAGES)
    other_cfi = DocContext(SHA, 2, HREF, "/6/6", {}, IMAGES)
    runs = [read(body), read(body, page=3)]
    runs += [read_document(xhtml(body), ctx, None) for ctx in (other_file, other_cfi)]
    assert len({b["id"] for r in runs for b in r.blocks}) == 8
    assert read("<p>one</p>").blocks[0]["id"] == read("<p>two</p>").blocks[0]["id"]


# ---- decoding -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"\xef\xbb\xbf<p>caf\xc3\xa9</p>", "<p>caf\u00e9</p>"),
        ("<p>hi\u00e9</p>".encode("utf-16"), "<p>hi\u00e9</p>"),
        (b'<?xml version="1.0" encoding="iso-8859-1"?><p>caf\xe9</p>', "<p>caf\u00e9</p>"),
        (
            b"  <?xml version='1.0' encoding='windows-1252'?><p>\x93q\x94</p>",
            "<p>\u201cq\u201d</p>",
        ),
        (b'<?xml version="1.0" encoding="no-such-enc"?><p>caf\xc3\xa9</p>', "<p>caf\u00e9</p>"),
        (b"<p>a\xffb</p>", "<p>a\ufffdb</p>"),
        ("<p>\u00e9\u4e2d</p>".encode(), "<p>\u00e9\u4e2d</p>"),
        (b"<p>a\r\nb\rc\x00d</p>", "<p>a\nb\ncd</p>"),
    ],
)
def test_decode_document(data: bytes, expected: str) -> None:
    assert decode_document(data).endswith(expected)
