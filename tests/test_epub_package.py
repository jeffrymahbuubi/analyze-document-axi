"""EPUB package: spine and CFI steps, metadata, navigation data (nav, NCX, page list), DRM check."""

import socket
from pathlib import Path

import pytest

from analyze_document_axi.contracts import CliError
from analyze_document_axi.epub.container import Container
from analyze_document_axi.epub.package import (
    NavEntry,
    Package,
    PageTarget,
    read_package,
)
from epub_helpers import (
    ADOBE_FONT_ALGORITHM,
    AES_ALGORITHM,
    IDPF_FONT_ALGORITHM,
    encryption_xml,
    make_epub,
    write_zip,
    xhtml,
)

OPF_HEAD = '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
CONTAINER_XML = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="OEBPS/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles></container>'
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the package reader opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def package(path: Path) -> Package:
    with Container.open(path) as c:
        return read_package(c)


def refusal(path: Path) -> CliError:
    with pytest.raises(CliError) as info:
        package(path)
    assert info.value.code == 1
    return info.value


def raw_epub(path: Path, opf: str, entries: dict[str, bytes] | None = None) -> Path:
    """An EPUB with a hand-written package and extra entries (container paths)."""
    items = [
        ("mimetype", b"application/epub+zip"),
        ("META-INF/container.xml", CONTAINER_XML.encode()),
        ("OEBPS/content.opf", opf.encode()),
        ("OEBPS/ch1.xhtml", xhtml("<p>One</p>").encode()),
        ("OEBPS/ch2.xhtml", xhtml("<p>Two</p>").encode()),
    ]
    items.extend((entries or {}).items())
    return write_zip(path, items)


def item(item_id: str, href: str, media: str = "application/xhtml+xml", props: str = "") -> str:
    extra = f' properties="{props}"' if props else ""
    return f'<item id="{item_id}" href="{href}" media-type="{media}"{extra}/>'


# --- package, spine, metadata ---------------------------------------------------------------------


def test_epub3_package(tmp_path: Path) -> None:
    pkg = package(
        make_epub(tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>", "ch2.xhtml": "<p>2</p>"})
    )
    assert pkg.version == "3.0"
    assert (pkg.title, pkg.author, pkg.language) == ("Test Book", "A. Writer", "en")
    assert [(s.page, s.href) for s in pkg.spine] == [(1, "OEBPS/ch1.xhtml"), (2, "OEBPS/ch2.xhtml")]
    assert all(s.media_type == "application/xhtml+xml" for s in pkg.spine)
    assert (pkg.has_nav, pkg.has_ncx, pkg.toc_source) == (True, False, "nav")


def test_epub2_package(tmp_path: Path) -> None:
    pkg = package(make_epub(tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>"}, version="2.0"))
    assert pkg.version == "2.0"
    assert (pkg.has_nav, pkg.has_ncx, pkg.toc_source) == (False, True, "ncx")
    assert [e.title for e in pkg.toc] == ["Chapter 1"]


def test_cfi_of_the_second_itemref_of_a_standard_package(tmp_path: Path) -> None:
    pkg = package(make_epub(tmp_path / "b.epub", {"a.xhtml": "<p>1</p>", "b.xhtml": "<p>2</p>"}))
    assert [s.cfi for s in pkg.spine] == ["/6/2", "/6/4"]


def test_cfi_follows_the_spine_position_in_the_package(tmp_path: Path) -> None:
    opf = (
        f"{OPF_HEAD}<manifest>{item('a', 'ch1.xhtml')}</manifest>"
        '<spine><itemref idref="a"/></spine><metadata/></package>'
    )
    assert package(raw_epub(tmp_path / "b.epub", opf)).spine[0].cfi == "/4/2"


def test_cfi_counts_skipped_itemrefs_but_pages_do_not(tmp_path: Path) -> None:
    opf = (
        f"{OPF_HEAD}<metadata/><manifest>{item('a', 'ch1.xhtml')}{item('b', 'ch2.xhtml')}"
        f"{item('c', 's.css', 'text/css')}</manifest>"
        '<spine><itemref idref="c"/><itemref idref="zz"/><itemref idref="a"/>'
        '<itemref idref="b" linear="no"/></spine></package>'
    )
    pkg = package(raw_epub(tmp_path / "b.epub", opf, {"OEBPS/s.css": b"p{}"}))
    assert [(s.page, s.href, s.cfi) for s in pkg.spine] == [
        (1, "OEBPS/ch1.xhtml", "/6/6"),
        (2, "OEBPS/ch2.xhtml", "/6/8"),  # linear="no" is a page too
    ]


def test_spine_href_that_leaves_the_archive_is_skipped(tmp_path: Path) -> None:
    path = make_epub(
        tmp_path / "b.epub",
        {"ch1.xhtml": "<p>1</p>", "ch2.xhtml": "<p>2</p>"},
        spine=["ch1.xhtml", "../../outside.xhtml", "ch2.xhtml"],
        files={"../outside.xhtml": xhtml("<p>no</p>").encode()},
    )
    pkg = package(path)
    assert [(s.page, s.href, s.cfi) for s in pkg.spine] == [
        (1, "OEBPS/ch1.xhtml", "/6/2"),
        (2, "OEBPS/ch2.xhtml", "/6/6"),
    ]


def test_spine_item_missing_from_the_archive_is_skipped(tmp_path: Path) -> None:
    path = make_epub(
        tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>"}, spine=["ch1.xhtml", "gone.xhtml"]
    )
    assert [s.href for s in package(path).spine] == ["OEBPS/ch1.xhtml"]


def test_metadata_takes_the_first_of_each(tmp_path: Path) -> None:
    opf = (
        f'{OPF_HEAD}<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>  First\n  Title </dc:title><dc:title>Second</dc:title>"
        "<dc:creator>Ann</dc:creator><dc:creator>Bob</dc:creator></metadata>"
        f"<manifest>{item('a', 'ch1.xhtml')}</manifest>"
        '<spine><itemref idref="a"/></spine></package>'
    )
    pkg = package(raw_epub(tmp_path / "b.epub", opf))
    assert (pkg.title, pkg.author, pkg.language) == ("First Title", "Ann", None)


def test_images_map_path_to_media_type(tmp_path: Path) -> None:
    opf = (
        f"{OPF_HEAD}<metadata/><manifest>{item('a', 'ch1.xhtml')}"
        f"{item('p', 'img/a.png', 'image/png')}{item('g', 'img/gone.png', 'image/png')}"
        f"{item('r', 'https://example.com/r.png', 'image/png')}"
        f"{item('c', 'cover.jpg', 'image/jpeg')}</manifest>"
        '<spine><itemref idref="a"/></spine></package>'
    )
    pkg = package(
        raw_epub(
            tmp_path / "b.epub",
            opf,
            {"OEBPS/img/a.png": b"\x89PNG", "OEBPS/cover.jpg": b"\xff\xd8"},
        )
    )
    assert pkg.images == {"OEBPS/img/a.png": "image/png", "OEBPS/cover.jpg": "image/jpeg"}


@pytest.mark.parametrize(
    ("spine", "message"),
    [
        ("<spine/>", "empty spine"),
        ('<spine><itemref idref="nope"/></spine>', "empty spine"),
        ('<spine><itemref idref="c"/></spine>', "empty spine"),
        ("", "no spine"),
    ],
)
def test_empty_spine_is_refused(tmp_path: Path, spine: str, message: str) -> None:
    opf = (
        f"{OPF_HEAD}<metadata/><manifest>{item('a', 'ch1.xhtml')}"
        f"{item('c', 's.css', 'text/css')}</manifest>{spine}</package>"
    )
    error = refusal(raw_epub(tmp_path / "b.epub", opf, {"OEBPS/s.css": b""}))
    assert message in error.message


def test_missing_package_entry_names_the_path(tmp_path: Path) -> None:
    path = write_zip(
        tmp_path / "b.epub",
        [("mimetype", b"application/epub+zip"), ("META-INF/container.xml", CONTAINER_XML.encode())],
    )
    error = refusal(path)
    assert "OEBPS/content.opf" in error.message
    assert error.help


@pytest.mark.parametrize(
    "container_xml",
    [
        "<container><rootfiles/></container>",
        '<container><rootfiles><rootfile media-type="x"/></rootfiles></container>',
    ],
)
def test_container_xml_without_a_package_document(tmp_path: Path, container_xml: str) -> None:
    path = write_zip(tmp_path / "b.epub", [("META-INF/container.xml", container_xml.encode())])
    assert "names no package document" in refusal(path).message


def test_package_document_outside_the_archive_is_refused(tmp_path: Path) -> None:
    xml = CONTAINER_XML.replace("OEBPS/content.opf", "../content.opf")
    path = write_zip(tmp_path / "b.epub", [("META-INF/container.xml", xml.encode())])
    assert "outside the archive" in refusal(path).message


def test_malformed_package_is_refused(tmp_path: Path) -> None:
    assert (
        "not well-formed" in refusal(raw_epub(tmp_path / "b.epub", "<package><manifest>")).message
    )


def test_a_root_that_is_no_package_is_refused(tmp_path: Path) -> None:
    assert "not an EPUB package" in refusal(raw_epub(tmp_path / "b.epub", "<html/>")).message


def test_entity_declaration_in_the_package_is_refused(tmp_path: Path) -> None:
    opf = '<?xml version="1.0"?><!DOCTYPE package [<!ENTITY a "aaaa">]><package/>'
    error = refusal(raw_epub(tmp_path / "b.epub", opf))
    assert error.message == (
        "OEBPS/content.opf declares an XML entity; entity declarations are not accepted"
    )


def test_package_reading_writes_nothing(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    path = make_epub(work / "b.epub", {"ch1.xhtml": "<p>1</p>"})
    before = sorted(p.name for p in tmp_path.rglob("*"))
    package(path)
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


# --- navigation: nav document ---------------------------------------------------------------------

NESTED_NAV = (
    '<nav epub:type="toc"><h1>Contents</h1><ol>'
    '<li><a href="ch1.xhtml">One</a><ol>'
    '<li><a href="ch1.xhtml#s1">Section&nbsp;1.1</a><ol>'
    '<li><a href="ch1.xhtml#s11">Sub 1.1.1</a></li></ol></li>'
    '<li><a href="ch1.xhtml#s2">  Section\n 1.2 </a></li></ol></li>'
    '<li><span>Part heading</span><ol><li><a href="ch2.xhtml">Two</a></li></ol></li>'
    "</ol></nav>"
)


def test_nested_nav_gives_levels(tmp_path: Path) -> None:
    pkg = package(
        make_epub(
            tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>", "ch2.xhtml": "<p>2</p>"}, nav=NESTED_NAV
        )
    )
    assert pkg.toc_source == "nav"
    assert pkg.toc == [
        NavEntry(1, "One", "OEBPS/ch1.xhtml", None),
        NavEntry(2, "Section 1.1", "OEBPS/ch1.xhtml", "s1"),
        NavEntry(3, "Sub 1.1.1", "OEBPS/ch1.xhtml", "s11"),
        NavEntry(2, "Section 1.2", "OEBPS/ch1.xhtml", "s2"),
        NavEntry(2, "Two", "OEBPS/ch2.xhtml", None),  # the span heading has no entry of its own
    ]


def test_only_the_toc_nav_is_the_table_of_contents(tmp_path: Path) -> None:
    nav = (
        '<nav epub:type="landmarks"><ol><li><a href="ch2.xhtml">Start</a></li></ol></nav>'
        '<nav epub:type="toc"><ol><li><a href="ch1.xhtml">One</a></li></ol></nav>'
    )
    pkg = package(
        make_epub(tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>", "ch2.xhtml": "<p>2</p>"}, nav=nav)
    )
    assert [e.title for e in pkg.toc] == ["One"]


def test_nav_entries_resolve_relative_to_the_nav_document(tmp_path: Path) -> None:
    nav = xhtml(
        '<nav epub:type="toc"><ol><li><a href="../text/c1.xhtml#a%20b">One</a></li>'
        '<li><a href="https://example.com/x">Away</a></li>'
        '<li><a href="../../../out.xhtml">Out</a></li></ol></nav>'
    )
    opf = (
        f"{OPF_HEAD}<metadata/><manifest>{item('c', 'text/c1.xhtml')}"
        f"{item('n', 'nav/n.xhtml', props='nav')}</manifest>"
        '<spine><itemref idref="c"/></spine></package>'
    )
    path = raw_epub(
        tmp_path / "b.epub",
        opf,
        {"OEBPS/text/c1.xhtml": xhtml("<p>x</p>").encode(), "OEBPS/nav/n.xhtml": nav.encode()},
    )
    assert package(path).toc == [
        NavEntry(1, "One", "OEBPS/text/c1.xhtml", "a b"),
        NavEntry(1, "Away", None, None),
        NavEntry(1, "Out", None, None),
    ]


def test_nav_without_a_toc_falls_back_to_the_ncx(tmp_path: Path) -> None:
    ncx = (
        '<navMap><navPoint id="a"><navLabel><text>From NCX</text></navLabel>'
        '<content src="ch1.xhtml"/></navPoint></navMap>'
    )
    nav = '<nav epub:type="landmarks"><ol><li><a href="ch1.xhtml">Start</a></li></ol></nav>'
    pkg = package(make_epub(tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>"}, nav=nav, ncx=ncx))
    assert (pkg.toc_source, pkg.has_nav, pkg.has_ncx) == ("ncx", True, True)
    assert pkg.toc == [NavEntry(1, "From NCX", "OEBPS/ch1.xhtml", None)]


def test_nav_wins_over_the_ncx(tmp_path: Path) -> None:
    ncx = (
        '<navMap><navPoint id="a"><navLabel><text>N</text></navLabel>'
        '<content src="ch1.xhtml"/></navPoint></navMap>'
    )
    pkg = package(make_epub(tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>"}, ncx=ncx))
    assert pkg.toc_source == "nav"
    assert pkg.toc[0].title == "Chapter 1"


def test_no_navigation_data(tmp_path: Path) -> None:
    pkg = package(make_epub(tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>"}, nav=""))
    assert (pkg.toc, pkg.toc_source, pkg.page_list) == ([], "none", [])
    assert (pkg.has_nav, pkg.has_ncx) == (False, False)


def test_page_list_from_the_nav(tmp_path: Path) -> None:
    nav = (
        '<nav epub:type="toc"><ol><li><a href="ch1.xhtml">One</a></li></ol></nav>'
        '<nav epub:type="page-list" hidden=""><ol>'
        '<li><a href="ch1.xhtml#p1">1</a></li><li><a href="ch1.xhtml#p2">ii</a></li>'
        '<li><a href="https://example.com/p">far</a></li></ol></nav>'
    )
    pkg = package(make_epub(tmp_path / "b.epub", {"ch1.xhtml": "<p>1</p>"}, nav=nav))
    assert pkg.page_list == [
        PageTarget("1", "OEBPS/ch1.xhtml", "p1"),
        PageTarget("ii", "OEBPS/ch1.xhtml", "p2"),
    ]
    assert [e.title for e in pkg.toc] == ["One"]  # page-list links are no sections


# --- navigation: NCX ------------------------------------------------------------------------------

NCX = (
    '<navMap><navPoint id="a"><navLabel><text>Part  One</text></navLabel>'
    '<content src="ch1.xhtml"/>'
    '<navPoint id="b"><navLabel><text>Chapter</text></navLabel><content src="ch1.xhtml#c"/>'
    '<navPoint id="c"><navLabel><text>Deep</text></navLabel><content src="ch2.xhtml"/></navPoint>'
    "</navPoint></navPoint></navMap>"
    "<pageList><navLabel><text>Pages</text></navLabel>"
    '<pageTarget id="p1" type="normal" value="1"><navLabel><text>1</text></navLabel>'
    '<content src="ch1.xhtml#pg1"/></pageTarget>'
    '<pageTarget id="p2"><navLabel><text>2</text></navLabel>'
    '<content src="../../x.xhtml"/></pageTarget>'
    "</pageList>"
)


def test_ncx_nested_points_are_levels_and_page_targets(tmp_path: Path) -> None:
    pkg = package(
        make_epub(
            tmp_path / "b.epub",
            {"ch1.xhtml": "<p>1</p>", "ch2.xhtml": "<p>2</p>"},
            version="2.0",
            ncx=NCX,
        )
    )
    assert pkg.toc_source == "ncx"
    assert pkg.toc == [
        NavEntry(1, "Part One", "OEBPS/ch1.xhtml", None),
        NavEntry(2, "Chapter", "OEBPS/ch1.xhtml", "c"),
        NavEntry(3, "Deep", "OEBPS/ch2.xhtml", None),
    ]
    assert pkg.page_list == [PageTarget("1", "OEBPS/ch1.xhtml", "pg1")]  # the outside one is gone


def test_ncx_page_list_when_the_nav_has_none(tmp_path: Path) -> None:
    nav = '<nav epub:type="toc"><ol><li><a href="ch1.xhtml">One</a></li></ol></nav>'
    pkg = package(
        make_epub(
            tmp_path / "b.epub",
            {"ch1.xhtml": "<p>1</p>", "ch2.xhtml": "<p>2</p>"},
            nav=nav,
            ncx=NCX,
        )
    )
    assert pkg.toc_source == "nav"
    assert pkg.page_list == [PageTarget("1", "OEBPS/ch1.xhtml", "pg1")]


def test_ncx_with_a_doctype_parses(tmp_path: Path) -> None:
    ncx_doc = (
        '<?xml version="1.0"?><!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" '
        '"http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><navMap>'
        '<navPoint id="a"><navLabel><text>T</text></navLabel><content src="ch1.xhtml"/>'
        "</navPoint></navMap></ncx>"
    )
    opf = (
        f"{OPF_HEAD.replace('3.0', '2.0')}<metadata/><manifest>{item('a', 'ch1.xhtml')}"
        f"{item('ncx', 'toc.ncx', 'application/x-dtbncx+xml')}</manifest>"
        '<spine toc="ncx"><itemref idref="a"/></spine></package>'
    )
    pkg = package(raw_epub(tmp_path / "b.epub", opf, {"OEBPS/toc.ncx": ncx_doc.encode()}))
    assert pkg.toc == [NavEntry(1, "T", "OEBPS/ch1.xhtml", None)]


def test_entity_declaration_in_the_ncx_is_refused(tmp_path: Path) -> None:
    ncx_doc = '<?xml version="1.0"?><!DOCTYPE ncx [<!ENTITY a "x">]><ncx><navMap/></ncx>'
    opf = (
        f"{OPF_HEAD}<metadata/><manifest>{item('a', 'ch1.xhtml')}"
        f"{item('ncx', 'toc.ncx', 'application/x-dtbncx+xml')}</manifest>"
        '<spine toc="ncx"><itemref idref="a"/></spine></package>'
    )
    error = refusal(raw_epub(tmp_path / "b.epub", opf, {"OEBPS/toc.ncx": ncx_doc.encode()}))
    assert error.message == (
        "OEBPS/toc.ncx declares an XML entity; entity declarations are not accepted"
    )


# --- DRM ------------------------------------------------------------------------------------------


def drm_book(tmp_path: Path, resources: list[tuple[str, str]], files: dict[str, bytes]) -> Path:
    return make_epub(
        tmp_path / "b.epub",
        {"ch01.xhtml": "<p>1</p>"},
        files=files,
        encryption=encryption_xml(resources),
    )


def test_encrypted_chapter_is_refused_as_drm(tmp_path: Path) -> None:
    path = drm_book(tmp_path, [("OEBPS/ch01.xhtml", AES_ALGORITHM)], {})
    error = refusal(path)
    assert error.message == (
        f"this EPUB is DRM-protected (1 encrypted resources, {AES_ALGORITHM}); "
        "the tool does not remove DRM"
    )
    assert error.help


@pytest.mark.parametrize("algorithm", [IDPF_FONT_ALGORITHM, ADOBE_FONT_ALGORITHM])
def test_obfuscated_fonts_are_accepted(tmp_path: Path, algorithm: str) -> None:
    path = drm_book(tmp_path, [("OEBPS/fonts/a.otf", algorithm)], {"OEBPS/fonts/a.otf": b"OTTO"})
    assert [s.href for s in package(path).spine] == ["OEBPS/ch01.xhtml"]


def test_obfuscation_named_on_a_content_document_is_refused(tmp_path: Path) -> None:
    assert (
        "DRM-protected"
        in refusal(drm_book(tmp_path, [("OEBPS/ch01.xhtml", IDPF_FONT_ALGORITHM)], {})).message
    )


def test_obfuscation_named_on_the_nav_or_an_image_is_refused(tmp_path: Path) -> None:
    on_nav = drm_book(tmp_path, [("OEBPS/nav.xhtml", ADOBE_FONT_ALGORITHM)], {})
    assert "DRM-protected" in refusal(on_nav).message
    on_image = make_epub(
        tmp_path / "i.epub",
        {"c.xhtml": "<p>x</p>"},
        files={"OEBPS/a.png": b"\x89PNG"},
        encryption=encryption_xml([("OEBPS/a.png", IDPF_FONT_ALGORITHM)]),
    )
    assert "DRM-protected" in refusal(on_image).message


def test_drm_message_counts_only_the_refused_resources(tmp_path: Path) -> None:
    resources = [
        ("OEBPS/fonts/a.otf", IDPF_FONT_ALGORITHM),
        ("OEBPS/ch01.xhtml", AES_ALGORITHM),
        ("OEBPS/fonts/b.otf", AES_ALGORITHM),
    ]
    files = {"OEBPS/fonts/a.otf": b"x", "OEBPS/fonts/b.otf": b"x"}
    assert (
        f"(2 encrypted resources, {AES_ALGORITHM})"
        in refusal(drm_book(tmp_path, resources, files)).message
    )


def test_encryption_xml_with_an_entity_is_refused(tmp_path: Path) -> None:
    path = make_epub(
        tmp_path / "b.epub",
        {"c.xhtml": "<p>x</p>"},
        encryption='<?xml version="1.0"?><!DOCTYPE e [<!ENTITY a "b">]><encryption/>',
    )
    assert "declares an XML entity" in refusal(path).message
