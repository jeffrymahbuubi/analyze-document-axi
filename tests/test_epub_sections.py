"""EPUB sections: navigation entries and their anchors, else heading blocks (design D14)."""

from collections.abc import Mapping
from pathlib import Path

import pytest

from analyze_document_axi.contracts import Block, Section
from analyze_document_axi.epub import EpubExtraction, extract_epub
from analyze_document_axi.epub.package import NavEntry, SpineItem
from analyze_document_axi.epub.sections import build_epub_sections
from epub_helpers import make_epub

SHA = "ab" * 32


def extract(
    path: Path,
    docs: Mapping[str, str],
    *,
    nav: str | None = None,
    ncx: str | None = None,
    version: str = "3.0",
) -> EpubExtraction:
    return extract_epub(make_epub(path, docs, nav=nav, ncx=ncx, version=version), SHA)


def nav(*entries: str) -> str:
    return f'<nav epub:type="toc"><ol>{"".join(entries)}</ol></nav>'


def link(href: str, title: str, children: str = "") -> str:
    inner = f"<ol>{children}</ol>" if children else ""
    return f'<li><a href="{href}">{title}</a>{inner}</li>'


def titles(sections: list[Section]) -> list[str]:
    return [s["title"] for s in sections]


def starts_on(extraction: EpubExtraction, section: Section) -> Block:
    return extraction.blocks[section["start"]]


# --- the five scenarios --------------------------------------------------------------------------


def test_anchor_on_a_section_element_starts_at_its_heading(tmp_path: Path) -> None:
    docs = {
        "ch02.xhtml": '<p>Intro</p><section id="setup"><h2>Setup</h2><p>Run it.</p></section>',
    }
    ex = extract(tmp_path / "a.epub", docs, nav=nav(link("ch02.xhtml#setup", "Setup")))
    (section,) = ex.sections
    assert (section["source"], section["anchor"]) == ("nav", "matched")
    assert starts_on(ex, section)["text"] == "Setup"
    assert starts_on(ex, section)["kind"] == "heading"
    assert ex.toc_source == "nav"


def test_entry_without_a_fragment_starts_at_the_first_block_of_the_document(
    tmp_path: Path,
) -> None:
    docs = {"pr01.xhtml": "<p>First words</p><p>More</p>", "ch01.xhtml": "<p>Other</p>"}
    ex = extract(tmp_path / "a.epub", docs, nav=nav(link("pr01.xhtml", "Preface")))
    (section,) = ex.sections
    assert section["anchor"] == "page"
    assert starts_on(ex, section)["text"] == "First words"
    assert section["page"] == 1


def test_entry_outside_the_spine_is_dropped_and_counted(tmp_path: Path) -> None:
    docs = {"ch01.xhtml": "<h1>One</h1><p>x</p>"}
    entries = nav(link("ch01.xhtml", "One"), link("gone.xhtml", "Gone"))
    ex = extract(tmp_path / "a.epub", docs, nav=entries)
    assert titles(ex.sections) == ["One"]
    assert ex.dropped == 1


def test_epub_2_with_ncx_only_gives_nested_sections(tmp_path: Path) -> None:
    ncx = (
        '<navMap><navPoint id="a" playOrder="1"><navLabel><text>Part</text></navLabel>'
        '<content src="ch1.xhtml"/>'
        '<navPoint id="b" playOrder="2"><navLabel><text>Chapter</text></navLabel>'
        '<content src="ch1.xhtml#c"/></navPoint></navPoint></navMap>'
    )
    docs = {"ch1.xhtml": '<h1>Part</h1><h2 id="c">Chapter</h2><p>Text</p>'}
    ex = extract(tmp_path / "a.epub", docs, version="2.0", ncx=ncx)
    assert ex.toc_source == "ncx"
    assert [(s["title"], s["level"], s["parent"]) for s in ex.sections] == [
        ("Part", 1, None),
        ("Chapter", 2, "s1"),
    ]
    assert all(s["source"] == "nav" for s in ex.sections)


def test_without_navigation_data_headings_are_the_sections(tmp_path: Path) -> None:
    docs = {"ch1.xhtml": "<h1>One</h1><p>a</p><h2>Two</h2><p>b</p><h2>Three</h2>"}
    ex = extract(tmp_path / "a.epub", docs, nav="")
    assert ex.toc_source == "headings"
    assert [(s["title"], s["level"], s["parent"]) for s in ex.sections] == [
        ("One", 1, None),
        ("Two", 2, "s1"),
        ("Three", 2, "s1"),
    ]
    assert {(s["source"], s["anchor"]) for s in ex.sections} == {("heading", "heading")}
    assert ex.dropped == 0


# --- tree, spans and block assignment ------------------------------------------------------------


@pytest.fixture
def nested(tmp_path: Path) -> EpubExtraction:
    docs = {
        "a.xhtml": '<h1>Alpha</h1><p>a1</p><h2 id="a2">Alpha two</h2><p>a2 text</p>',
        "b.xhtml": "<h1>Beta</h1><p>b1</p>",
    }
    entries = nav(
        link("a.xhtml", "Alpha", link("a.xhtml#a2", "Alpha two")),
        link("b.xhtml", "Beta"),
    )
    return extract(tmp_path / "n.epub", docs, nav=entries)


def test_ids_follow_document_order_and_parents_follow_levels(nested: EpubExtraction) -> None:
    assert [s["id"] for s in nested.sections] == ["s1", "s2", "s3"]
    assert [s["parent"] for s in nested.sections] == [None, "s1", None]
    assert [s["level"] for s in nested.sections] == [1, 2, 1]


def test_spans_cover_the_subtree(nested: EpubExtraction) -> None:
    s1, s2, s3 = nested.sections
    assert (s1["start"], s1["end"]) == (0, 4)
    assert (s2["start"], s2["end"]) == (2, 4)
    assert (s3["start"], s3["end"]) == (4, len(nested.blocks))


def test_every_block_belongs_to_the_innermost_section(nested: EpubExtraction) -> None:
    assert [b["section"] for b in nested.blocks] == ["s1", "s1", "s2", "s2", "s3", "s3"]


def test_section_page_is_the_page_of_its_start_block(nested: EpubExtraction) -> None:
    assert [s["page"] for s in nested.sections] == [1, 1, 2]
    for section in nested.sections:
        assert section["page"] == nested.blocks[section["start"]]["page"]


def test_section_label_comes_from_its_start_block(tmp_path: Path) -> None:
    docs = {
        "a.xhtml": (
            '<h1>One</h1><p>x</p><span epub:type="pagebreak" title="12" id="p12"/>'
            '<h2 id="two">Two</h2><p>y</p>'
        )
    }
    entries = nav(link("a.xhtml", "One", link("a.xhtml#two", "Two")))
    ex = extract(tmp_path / "a.epub", docs, nav=entries)
    assert [s["label"] for s in ex.sections] == [None, "12"]


def test_a_fragment_that_is_not_found_falls_back_to_the_page(tmp_path: Path) -> None:
    docs = {"a.xhtml": "<p>one</p><p>two</p>"}
    ex = extract(tmp_path / "a.epub", docs, nav=nav(link("a.xhtml#missing", "Lost")))
    (section,) = ex.sections
    assert (section["anchor"], section["start"]) == ("page", 0)


def test_an_id_after_the_last_block_starts_at_the_next_document(tmp_path: Path) -> None:
    docs = {"a.xhtml": '<p>one</p><div id="end"></div>', "b.xhtml": "<p>two</p>"}
    entries = nav(link("a.xhtml", "A"), link("a.xhtml#end", "End"))
    ex = extract(tmp_path / "a.epub", docs, nav=entries)
    end = ex.sections[1]
    assert (end["anchor"], end["start"]) == ("matched", 1)
    assert end["page"] == 2


def test_an_entry_before_the_previous_start_is_dropped(tmp_path: Path) -> None:
    docs = {"a.xhtml": "<p>a</p>", "b.xhtml": "<p>b</p>"}
    entries = nav(link("b.xhtml", "B"), link("a.xhtml", "A"), link("b.xhtml", "B again"))
    ex = extract(tmp_path / "a.epub", docs, nav=entries)
    assert titles(ex.sections) == ["B", "B again"]
    assert ex.dropped == 1


def test_two_entries_on_one_block_are_both_sections(tmp_path: Path) -> None:
    docs = {"a.xhtml": '<h1 id="x">Same</h1><p>t</p>'}
    entries = nav(link("a.xhtml", "Book", link("a.xhtml#x", "Same")))
    ex = extract(tmp_path / "a.epub", docs, nav=entries)
    assert [s["start"] for s in ex.sections] == [0, 0]
    assert [b["section"] for b in ex.blocks] == ["s2", "s2"]


def test_an_entry_without_a_title_is_dropped(tmp_path: Path) -> None:
    docs = {"a.xhtml": "<p>a</p>"}
    entries = nav(link("a.xhtml", "  "), link("a.xhtml", "Named"))
    ex = extract(tmp_path / "a.epub", docs, nav=entries)
    assert titles(ex.sections) == ["Named"]


def test_blocks_before_the_first_section_have_none(tmp_path: Path) -> None:
    docs = {"a.xhtml": "<p>cover</p>", "b.xhtml": "<h1>B</h1><p>b</p>"}
    ex = extract(tmp_path / "a.epub", docs, nav=nav(link("b.xhtml", "B")))
    assert [b["section"] for b in ex.blocks] == [None, "s1", "s1"]


def test_navigation_without_a_usable_entry_falls_back_to_headings(tmp_path: Path) -> None:
    docs = {"a.xhtml": "<h1>Real</h1><p>t</p>"}
    ex = extract(tmp_path / "a.epub", docs, nav=nav(link("gone.xhtml", "Gone")))
    assert (ex.toc_source, titles(ex.sections), ex.dropped) == ("headings", ["Real"], 1)


def test_no_headings_and_no_navigation_gives_no_sections(tmp_path: Path) -> None:
    ex = extract(tmp_path / "a.epub", {"a.xhtml": "<p>plain</p>"}, nav="")
    assert (ex.sections, ex.toc_source) == ([], "none")
    assert [b["section"] for b in ex.blocks] == [None]


def test_headings_without_a_level_jump_keep_each_heading_level(tmp_path: Path) -> None:
    docs = {"a.xhtml": "<h1>A</h1><h3>C</h3><h2>B</h2>"}
    ex = extract(tmp_path / "a.epub", docs, nav="")
    assert [(s["title"], s["level"], s["parent"]) for s in ex.sections] == [
        ("A", 1, None),
        ("C", 3, "s1"),
        ("B", 2, "s1"),
    ]


def test_blocks_are_not_changed_except_for_their_section(tmp_path: Path) -> None:
    docs = {"a.xhtml": "<p>Intro line</p><p>More</p>"}
    ex = extract(tmp_path / "a.epub", docs, nav=nav(link("a.xhtml", "Whole")))
    assert [b["kind"] for b in ex.blocks] == ["text", "text"]


# --- build_epub_sections on its own --------------------------------------------------------------


def test_a_nav_entry_without_an_href_is_dropped() -> None:
    spine = [SpineItem(1, "a.xhtml", "application/xhtml+xml", "/6/2")]
    toc = [NavEntry(1, "Dead", None, None), NavEntry(1, "Live", "a.xhtml", None)]
    sections, source, dropped = build_epub_sections(toc, "nav", spine, [], {1: 0}, {1: {}})
    assert (source, dropped, titles(sections)) == ("nav", 1, ["Live"])
    assert sections[0]["start"] == 0 and sections[0]["page"] == 1


def test_nothing_at_all_gives_none() -> None:
    assert build_epub_sections([], "none", [], [], {}, {}) == ([], "none", 0)
