"""EPUB container: bounded reads, exact names, href resolution, safe XML. Built-in test books."""

import socket
import time
import zipfile
from pathlib import Path

import pytest

from analyze_document_axi.contracts import CliError
from analyze_document_axi.epub import container as container_module
from analyze_document_axi.epub.container import (
    IMAGE_EXT,
    MAX_DOC_BYTES,
    MAX_ENTRIES,
    MAX_IMAGE_BYTES,
    MAX_TOTAL_DOC_BYTES,
    Container,
    parse_xml,
    resolve_href,
)
from epub_helpers import (
    PACKAGE_ENTRY,
    append_bomb,
    append_entries,
    make_epub,
    write_zip,
    xhtml,
)

EPUB_SRC = Path(container_module.__file__).parent


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any socket use in these tests is a failure."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the container opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def book(path: Path) -> Path:
    return make_epub(path / "book.epub", {"ch1.xhtml": "<p>One</p>", "ch2.xhtml": "<p>Two</p>"})


# --- the builder ----------------------------------------------------------------------------------


def test_make_epub_writes_the_entries_of_an_epub(tmp_path: Path) -> None:
    path = book(tmp_path)
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        assert names[0] == "mimetype"
        assert zf.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        assert zf.read("mimetype") == b"application/epub+zip"
        assert "META-INF/container.xml" in names
        assert PACKAGE_ENTRY in names
        assert "OEBPS/ch1.xhtml" in names


def test_xhtml_wraps_the_body_and_escapes_the_title() -> None:
    doc = xhtml("<p>x</p>", "a<b")
    assert "<body><p>x</p></body>" in doc
    assert "<title>a&lt;b</title>" in doc


# --- opening --------------------------------------------------------------------------------------


def test_open_reads_exact_names(tmp_path: Path) -> None:
    with Container.open(book(tmp_path)) as c:
        assert c.has("OEBPS/ch1.xhtml")
        assert not c.has("oebps/ch1.xhtml")
        assert not c.has("OEBPS/./ch1.xhtml")
        assert b"One" in c.read_doc("OEBPS/ch1.xhtml")
        assert c.size("OEBPS/ch1.xhtml") > 0


def test_a_missing_entry_is_a_cli_error(tmp_path: Path) -> None:
    with Container.open(book(tmp_path)) as c, pytest.raises(CliError, match="not in the EPUB"):
        c.read_doc("OEBPS/none.xhtml")


def test_file_that_is_no_zip_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.epub"
    path.write_bytes(b"%PDF-1.7 not a zip")
    with pytest.raises(CliError, match=r"^not an EPUB") as info:
        Container.open(path)
    assert info.value.code == 1


def test_zip_without_container_xml_is_refused_with_the_frozen_message(tmp_path: Path) -> None:
    path = write_zip(tmp_path / "report.docx", [("word/document.xml", b"<x/>")])
    with pytest.raises(CliError) as info:
        Container.open(path)
    assert info.value.message == "not an EPUB: the archive has no META-INF/container.xml"
    assert info.value.help


def test_more_than_max_entries_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(container_module, "MAX_ENTRIES", 4)
    with pytest.raises(CliError, match="entries"):
        Container.open(book(tmp_path))
    assert MAX_ENTRIES == 10_000


def test_the_entry_limit_holds_for_a_real_count(tmp_path: Path) -> None:
    files = {f"OEBPS/f{i}.txt": b"" for i in range(MAX_ENTRIES + 1)}
    path = make_epub(tmp_path / "many.epub", {"c.xhtml": "<p>x</p>"}, files=files)
    with pytest.raises(CliError, match="10000"):
        Container.open(path)


def test_encrypted_zip_entry_is_refused(tmp_path: Path) -> None:
    path = make_epub(tmp_path / "b.epub", {"c.xhtml": "<p>x</p>"})
    append_entries(path, [("OEBPS/secret.xhtml", b"x")], encrypted=["OEBPS/secret.xhtml"])
    with pytest.raises(CliError, match="encrypted zip entry"):
        Container.open(path)


def test_duplicate_entry_names_are_refused(tmp_path: Path) -> None:
    path = make_epub(tmp_path / "b.epub", {"c.xhtml": "<p>x</p>"})
    append_entries(path, [("OEBPS/c.xhtml", b"<p>other</p>")])
    with pytest.raises(CliError, match=r"OEBPS/c.xhtml"):
        Container.open(path)


# --- limits ---------------------------------------------------------------------------------------


def test_zip_bomb_is_refused_fast_and_reads_at_most_the_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_epub(tmp_path / "bomb.epub", {"c.xhtml": "<p>x</p>"})
    append_bomb(path, "OEBPS/bomb.xhtml", 64 << 20)
    assert path.stat().st_size < 1 << 20  # a small file that inflates to 64 MiB
    sizes: list[int] = []
    original = zipfile.ZipExtFile.read

    def spy(self: zipfile.ZipExtFile, n: int | None = -1) -> bytes:
        sizes.append(-1 if n is None else n)
        return original(self, n)

    monkeypatch.setattr(zipfile.ZipExtFile, "read", spy)
    start = time.monotonic()
    with Container.open(path) as c, pytest.raises(CliError) as info:
        c.read_doc("OEBPS/bomb.xhtml")
    assert time.monotonic() - start < 5
    assert info.value.code == 1
    assert info.value.message == (
        "OEBPS/bomb.xhtml is larger than the limit of 16 MiB for a document inside an EPUB"
    )
    assert sizes == [MAX_DOC_BYTES + 1]


def test_a_document_at_the_limit_is_read(tmp_path: Path) -> None:
    path = make_epub(tmp_path / "b.epub", {"c.xhtml": "<p>x</p>"})
    append_bomb(path, "OEBPS/exact.xhtml", MAX_DOC_BYTES)
    with Container.open(path) as c:
        assert len(c.read_doc("OEBPS/exact.xhtml")) == MAX_DOC_BYTES


def test_total_document_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = book(tmp_path)
    with Container.open(path) as c:
        one = len(c.read_doc("OEBPS/ch1.xhtml"))
    monkeypatch.setattr(container_module, "MAX_TOTAL_DOC_BYTES", one + one // 2)
    with Container.open(path) as c:
        c.read_doc("OEBPS/ch1.xhtml")
        c.read_doc("OEBPS/ch1.xhtml")  # a document read twice counts once
        with pytest.raises(CliError, match="add up to more than"):
            c.read_doc("OEBPS/ch2.xhtml")
    assert MAX_TOTAL_DOC_BYTES == 256 << 20


def test_image_limit_is_separate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = {"OEBPS/a.png": b"\x89PNG" + bytes(200)}
    path = make_epub(tmp_path / "b.epub", {"c.xhtml": "<p>x</p>"}, files=files)
    with Container.open(path) as c:
        assert len(c.read_image("OEBPS/a.png")) == 204
    monkeypatch.setattr(container_module, "MAX_IMAGE_BYTES", 100)
    with Container.open(path) as c, pytest.raises(CliError, match="for an image inside an EPUB"):
        c.read_image("OEBPS/a.png")
    assert MAX_IMAGE_BYTES == 64 << 20


def test_image_extensions() -> None:
    assert IMAGE_EXT["image/jpeg"] == "jpg"
    assert set(IMAGE_EXT.values()) == {"png", "jpg", "gif", "svg", "webp"}


# --- nothing leaves the archive -------------------------------------------------------------------


def test_traversal_names_write_and_read_nothing_outside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    outside = tmp_path / "evil.txt"
    path = make_epub(
        work / "b.epub",
        {"c.xhtml": "<p>x</p>"},
        files={"../evil.txt": b"x", "OEBPS/../../evil2.txt": b"x"},
    )

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("an entry was extracted")

    monkeypatch.setattr(zipfile.ZipFile, "extract", refuse)
    monkeypatch.setattr(zipfile.ZipFile, "extractall", refuse)
    before = sorted(p.name for p in tmp_path.rglob("*"))
    with Container.open(path) as c:
        assert c.has(
            "../evil.txt"
        )  # exact names only: the archive lists it, nothing resolves to it
        assert b"x" in c.read_doc("../evil.txt")
    assert not outside.exists()
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


def test_epub_source_has_no_network_or_pdf_imports() -> None:
    forbidden = ("pymupdf", "socket", "urllib.request", "http.client", "lxml", "import http")
    for source in EPUB_SRC.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        for word in forbidden:
            assert word not in text, f"{source.name} mentions {word}"


# --- resolve_href ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("base", "href", "expected"),
    [
        ("OEBPS/ch1.xhtml", "ch2.xhtml", ("OEBPS/ch2.xhtml", None)),
        ("OEBPS/ch1.xhtml", "ch2.xhtml#sec", ("OEBPS/ch2.xhtml", "sec")),
        ("OEBPS/ch1.xhtml", "#top", ("OEBPS/ch1.xhtml", "top")),
        ("OEBPS/ch1.xhtml", "../images/a.png", ("images/a.png", None)),
        ("OEBPS/text/ch1.xhtml", "../../META-INF/x", ("META-INF/x", None)),
        ("OEBPS/ch1.xhtml", "./sub/./a.xhtml", ("OEBPS/sub/a.xhtml", None)),
        ("OEBPS/ch1.xhtml", "my%20file.xhtml", ("OEBPS/my file.xhtml", None)),
        ("OEBPS/ch1.xhtml", "a.xhtml#a%20b", ("OEBPS/a.xhtml", "a b")),
        ("content.opf", "ch.xhtml", ("ch.xhtml", None)),
        ("", "OEBPS/content.opf", ("OEBPS/content.opf", None)),
        ("OEBPS/ch1.xhtml", "a/../b.xhtml", ("OEBPS/b.xhtml", None)),
    ],
)
def test_resolve_href_inside(base: str, href: str, expected: tuple[str | None, str | None]) -> None:
    assert resolve_href(base, href) == expected


@pytest.mark.parametrize(
    "href",
    [
        "../../x",
        "../../outside.xhtml",
        "/etc/passwd",
        "/OEBPS/ch.xhtml",
        "https://example.com/a",
        "http://example.com/a.png",
        "//example.com/a.png",
        "mailto:a@example.com",
        "file:///etc/passwd",
        "data:image/png;base64,AAAA",
        "C:/Windows/x",
        "..\\x.xhtml",
        "a\\b.xhtml",
        "%2e%2e/%2e%2e/x",
        "..%5Cx",
        "sub/",
        "a\x00b",
    ],
)
def test_resolve_href_outside_is_none(href: str) -> None:
    assert resolve_href("OEBPS/ch1.xhtml", href) == (None, None)


def test_resolve_href_from_a_root_entry_cannot_leave() -> None:
    assert resolve_href("ch.xhtml", "../x") == (None, None)
    assert resolve_href("", "#x") == (None, None)


# --- parse_xml ------------------------------------------------------------------------------------


def test_parse_xml_reads_namespaced_documents() -> None:
    root = parse_xml(
        b'<?xml version="1.0"?><a xmlns="urn:x" xmlns:q="urn:q" q:k="v"><b>t</b><!-- c --></a>',
        "x.xml",
    )
    assert root.tag == "{urn:x}a"
    assert root.get("{urn:q}k") == "v"
    assert [child.tag for child in root] == ["{urn:x}b"]


def test_parse_xml_accepts_a_doctype_without_entities() -> None:
    ncx = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" '
        b'"http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">'
        b'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap/></ncx>'
    )
    assert parse_xml(ncx, "toc.ncx").tag.endswith("}ncx")


def test_parse_xml_honours_the_declared_encoding() -> None:
    data = '<?xml version="1.0" encoding="ISO-8859-1"?><a>caf\xe9</a>'.encode("latin-1")
    assert parse_xml(data, "x.xml").text == "caf\xe9"


@pytest.mark.parametrize(
    "doctype",
    [
        '<!DOCTYPE a [<!ENTITY e "aaaa">]>',
        '<!DOCTYPE a [<!ENTITY % p "x">]>',
        '<!DOCTYPE a [<!ENTITY e SYSTEM "file:///etc/passwd">]>',
        '<!DOCTYPE a SYSTEM "http://example.com/a.dtd" [<!ENTITY e "a">]>',
    ],
)
def test_parse_xml_refuses_entity_declarations(doctype: str) -> None:
    with pytest.raises(CliError) as info:
        parse_xml(f"<?xml version='1.0'?>{doctype}<a>&e;</a>".encode(), "OEBPS/content.opf")
    assert info.value.code == 1
    assert info.value.message == (
        "OEBPS/content.opf declares an XML entity; entity declarations are not accepted"
    )


def test_entity_expansion_bomb_is_refused_fast() -> None:
    lol = "".join(f'<!ENTITY l{i} "&l{i - 1};&l{i - 1};&l{i - 1};">' for i in range(1, 12))
    data = f'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY l0 "lol">{lol}]><a>&l11;</a>'.encode()
    start = time.monotonic()
    with pytest.raises(CliError, match="entity"):
        parse_xml(data, "x.xml")
    assert time.monotonic() - start < 1


def test_external_dtd_is_never_loaded() -> None:
    data = b'<?xml version="1.0"?><!DOCTYPE a SYSTEM "http://example.com/a.dtd"><a>x</a>'
    assert parse_xml(data, "x.xml").text == "x"  # the autouse fixture fails on any socket use


@pytest.mark.parametrize("data", [b"<a><b></a>", b"", b"not xml", b"<a>&undefined;</a>"])
def test_malformed_xml_is_a_cli_error(data: bytes) -> None:
    with pytest.raises(CliError, match="not well-formed XML"):
        parse_xml(data, "x.xml")
