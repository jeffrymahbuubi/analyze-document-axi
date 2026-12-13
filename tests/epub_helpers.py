"""Test builders for EPUB files: invented content only, no real books, no network.

`make_epub` writes a valid EPUB 2 (NCX) or EPUB 3 (nav) file; the other functions write odd zips
(non-EPUB archives, duplicate or traversal names, the encrypted flag, a decompression bomb) and
the XML of `encryption.xml`.
"""

import struct
import warnings
import zipfile
from collections.abc import Collection, Mapping, Sequence
from html import escape
from pathlib import Path, PurePosixPath

XHTML_NS = "http://www.w3.org/1999/xhtml"
OPS_NS = "http://www.idpf.org/2007/ops"
IDPF_FONT_ALGORITHM = "http://www.idpf.org/2008/embedding"
ADOBE_FONT_ALGORITHM = "http://ns.adobe.com/pdf/enc#RC"
AES_ALGORITHM = "http://www.w3.org/2001/04/xmlenc#aes256-cbc"

PACKAGE_ENTRY = "OEBPS/content.opf"
_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".otf": "font/otf",
    ".ttf": "font/ttf",
    ".woff": "font/woff",
    ".css": "text/css",
    ".xhtml": "application/xhtml+xml",
}


def xhtml(body: str, title: str = "t") -> str:
    """A complete XHTML content document around `body` markup."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html xmlns="{XHTML_NS}" xmlns:epub="{OPS_NS}">'
        f"<head><title>{escape(title)}</title></head><body>{body}</body></html>"
    )


def encryption_xml(resources: Sequence[tuple[str, str]]) -> str:
    """`META-INF/encryption.xml` listing (container path, algorithm) pairs."""
    items = "".join(
        f'<enc:EncryptedData xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
        f'<enc:EncryptionMethod Algorithm="{algorithm}"/>'
        f'<enc:CipherData><enc:CipherReference URI="{uri}"/></enc:CipherData>'
        f"</enc:EncryptedData>"
        for uri, algorithm in resources
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        f"{items}</encryption>"
    )


def media_type(name: str) -> str:
    return _MEDIA_TYPES.get(PurePosixPath(name).suffix.lower(), "application/octet-stream")


def _container_xml(opf_entry: str) -> str:
    return (
        '<?xml version="1.0"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        f'<rootfiles><rootfile full-path="{opf_entry}" '
        'media-type="application/oebps-package+xml"/></rootfiles></container>'
    )


def _default_nav(names: Sequence[str]) -> str:
    items = "".join(f'<li><a href="{n}">Chapter {i + 1}</a></li>' for i, n in enumerate(names))
    return f'<nav epub:type="toc"><h1>Contents</h1><ol>{items}</ol></nav>'


def _nav_document(inner: str) -> str:
    return xhtml(inner, "Contents")


def _default_ncx_body(names: Sequence[str]) -> str:
    points = "".join(
        f'<navPoint id="n{i}" playOrder="{i + 1}"><navLabel><text>Chapter {i + 1}</text></navLabel>'
        f'<content src="{n}"/></navPoint>'
        for i, n in enumerate(names)
    )
    return f"<navMap>{points}</navMap>"


def _ncx_document(inner: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        '<head><meta name="dtb:uid" content="urn:uuid:test"/></head>'
        f"<docTitle><text>Test Book</text></docTitle>{inner}</ncx>"
    )


def _package(
    version: str,
    names: Sequence[str],
    spine: Sequence[str],
    extra: Sequence[str],
    *,
    has_nav: bool,
    has_ncx: bool,
) -> str:
    items = [
        f'<item id="i{i}" href="{n}" media-type="application/xhtml+xml"/>'
        for i, n in enumerate(names)
    ]
    if has_nav:
        items.append(
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        )
    if has_ncx:
        items.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
    for i, entry in enumerate(extra):
        rel = entry.removeprefix("OEBPS/")
        items.append(f'<item id="f{i}" href="{rel}" media-type="{media_type(entry)}"/>')
    ids = {n: f"i{i}" for i, n in enumerate(names)}
    refs = "".join(f'<itemref idref="{ids[n]}"/>' for n in spine)
    toc_attr = ' toc="ncx"' if has_ncx else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<package xmlns="http://www.idpf.org/2007/opf" version="{version}" '
        'unique-identifier="uid">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<dc:identifier id="uid">urn:uuid:test-book</dc:identifier>'
        "<dc:title>Test Book</dc:title><dc:creator>A. Writer</dc:creator>"
        "<dc:language>en</dc:language></metadata>"
        f"<manifest>{''.join(items)}</manifest><spine{toc_attr}>{refs}</spine></package>"
    )


def write_zip(
    path: Path,
    entries: Sequence[tuple[str, bytes]],
    *,
    encrypted: Collection[str] = (),
    stored: Collection[str] = (),
) -> Path:
    """Write `entries` in order, duplicates and `../` names included; `encrypted` names get the
    zip encryption flag (the bytes stay plain, the reader must refuse the entry anyway)."""
    with warnings.catch_warnings(), zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        warnings.simplefilter("ignore")
        for name, data in entries:
            info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    _flag_encrypted(path, encrypted)
    return path


def _flag_encrypted(path: Path, names: Collection[str]) -> None:
    """Set the zip encryption flag in the central directory of the named entries (the bytes stay
    plain; zipfile resets the flag when it writes, so the header is patched afterwards)."""
    if not names:
        return
    with zipfile.ZipFile(path) as zf:
        offset = zf.start_dir
    data = bytearray(path.read_bytes())
    while bytes(data[offset : offset + 4]) == b"PK\x01\x02":
        name_len, extra_len, comment_len = struct.unpack_from("<HHH", data, offset + 28)
        name = bytes(data[offset + 46 : offset + 46 + name_len]).decode()
        if name in names:
            data[offset + 8] |= 0x1
        offset += 46 + name_len + extra_len + comment_len
    path.write_bytes(bytes(data))


def append_entries(
    path: Path, entries: Sequence[tuple[str, bytes]], *, encrypted: Collection[str] = ()
) -> Path:
    """Append entries to an existing zip (a duplicate name, a traversal name, an encrypted one)."""
    with warnings.catch_warnings(), zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as zf:
        warnings.simplefilter("ignore")
        for name, data in entries:
            info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    _flag_encrypted(path, encrypted)
    return path


def append_bomb(path: Path, name: str, size: int) -> Path:
    """Append an entry that inflates to `size` zero bytes; it compresses to about size/1000."""
    chunk = bytes(1 << 20)
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        with zf.open(info, "w", force_zip64=True) as out:
            left = size
            while left > 0:
                out.write(chunk[: min(left, len(chunk))])
                left -= len(chunk)
    return path


def make_epub(
    path: Path,
    docs: Mapping[str, str],
    *,
    version: str = "3.0",
    nav: str | None = None,
    ncx: str | None = None,
    files: Mapping[str, bytes] = {},
    spine: Sequence[str] | None = None,
    encryption: str | None = None,
    opf: str | None = None,
) -> Path:
    """Write an EPUB at `path` and return it.

    `docs`: entry name under `OEBPS/` to XHTML body markup (wrapped by `xhtml`). `nav`: body markup
    of the navigation document (`<nav epub:type="toc">...`); None = a generated list of the docs,
    "" = no navigation document. `ncx`: markup inside the `<ncx>` root after the head (`<navMap>`
    and `<pageList>`); None = generated for `version` 2.x only, "" = no NCX. `files`: extra
    entries by full container path, written as they are (an entry under `OEBPS/` is also
    listed in the manifest). `spine`: names in reading order (default: the docs); a name that is
    no key of `docs` is listed in the manifest without an entry. `encryption`: the text of
    `META-INF/encryption.xml`. `opf` replaces the generated package, which is
    `OEBPS/content.opf`.
    """
    names = list(docs)
    spine_names = list(spine) if spine is not None else names
    manifest_names = names + [n for n in spine_names if n not in docs]
    is_v3 = version.startswith("3")
    nav_inner = _default_nav(names) if nav is None and is_v3 else (nav or "")
    ncx_inner = _default_ncx_body(names) if ncx is None and not is_v3 else (ncx or "")
    extra = [n for n in files if n.startswith("OEBPS/") and n != PACKAGE_ENTRY]
    package = opf or _package(
        version,
        manifest_names,
        spine_names,
        extra,
        has_nav=bool(nav_inner),
        has_ncx=bool(ncx_inner),
    )
    entries: list[tuple[str, bytes]] = [
        ("mimetype", b"application/epub+zip"),
        ("META-INF/container.xml", _container_xml(PACKAGE_ENTRY).encode()),
        (PACKAGE_ENTRY, package.encode()),
    ]
    if nav_inner:
        entries.append(("OEBPS/nav.xhtml", _nav_document(nav_inner).encode()))
    if ncx_inner:
        entries.append(("OEBPS/toc.ncx", _ncx_document(ncx_inner).encode()))
    entries.extend((f"OEBPS/{name}", xhtml(body).encode()) for name, body in docs.items())
    entries.extend((name, data) for name, data in files.items())
    if encryption is not None:
        entries.append(("META-INF/encryption.xml", encryption.encode()))
    return write_zip(path, entries, stored=("mimetype",))
