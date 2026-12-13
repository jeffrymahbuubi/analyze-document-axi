"""The EPUB zip container: bounded reads by exact name, safe href resolution, safe XML parsing.

Nothing here writes a file or opens a connection. An entry is read only by the exact name the
archive lists; a name taken from the archive is never used as a path on disk.
"""

import posixpath
import re
import zipfile
import zlib
from collections import Counter
from collections.abc import Collection
from pathlib import Path
from types import TracebackType
from typing import Self
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree
from xml.parsers import expat

from analyze_document_axi.contracts import CliError

MAX_ENTRIES, MAX_DOC_BYTES, MAX_TOTAL_DOC_BYTES, MAX_IMAGE_BYTES = (
    10_000,
    16 << 20,
    256 << 20,
    64 << 20,
)
IMAGE_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/svg+xml": "svg",
    "image/webp": "webp",
}
CONTAINER_ENTRY = "META-INF/container.xml"
ENCRYPTION_ENTRY = "META-INF/encryption.xml"
OBFUSCATION_ALGORITHMS = frozenset(
    {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}
)
_SPACES = re.compile(r"\s+")


def _mib(n: int) -> int:
    return n >> 20


class Container:
    """A context manager over one `zipfile.ZipFile`, validated when it is opened."""

    def __init__(self, zf: zipfile.ZipFile, names: set[str]) -> None:
        self._zf = zf
        self._names = names
        self._counted: set[str] = set()
        self._total = 0

    @classmethod
    def open(cls, path: Path) -> "Container":
        """Open `path`; CliError (exit 1) when it is no EPUB zip or breaks a limit."""
        try:
            zf = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as error:
            raise CliError(
                "not an EPUB: the file is not a readable zip archive",
                help=["EPUB 2 and 3 files are zip archives with META-INF/container.xml"],
            ) from error
        try:
            infos = zf.infolist()
            if len(infos) > MAX_ENTRIES:
                raise CliError(
                    f"this EPUB holds {len(infos)} entries; the limit is {MAX_ENTRIES}",
                    help=["the archive is refused before anything is read"],
                )
            for name, count in Counter(info.filename for info in infos).items():
                if count > 1:
                    raise CliError(
                        f"this EPUB holds {count} entries named {name}; "
                        "duplicate entry names are not accepted"
                    )
            for info in infos:
                if info.flag_bits & 0x1:
                    raise CliError(
                        f"{info.filename} is an encrypted zip entry; "
                        "encrypted archives are not accepted"
                    )
            names = {info.filename for info in infos}
            if CONTAINER_ENTRY not in names:
                raise CliError(
                    f"not an EPUB: the archive has no {CONTAINER_ENTRY}",
                    help=["an EPUB names its package document in META-INF/container.xml"],
                )
        except BaseException:
            zf.close()
            raise
        return cls(zf, names)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._zf.close()

    def has(self, name: str) -> bool:
        return name in self._names

    def size(self, name: str) -> int:
        """The uncompressed size the archive declares (not trusted by any read)."""
        return self._zf.getinfo(name).file_size

    def _read(self, name: str, limit: int, too_big: str) -> bytes:
        if name not in self._names:
            raise CliError(f"{name} is not in the EPUB archive")
        try:
            with self._zf.open(name) as stream:
                data = stream.read(limit + 1)
        except (
            zipfile.BadZipFile,
            zlib.error,
            EOFError,
            NotImplementedError,
            RuntimeError,
        ) as error:
            raise CliError(f"{name} cannot be read from the EPUB archive ({error})") from error
        if len(data) > limit:
            raise CliError(too_big, help=["the entry is never decompressed beyond its limit"])
        return data

    def read_doc(self, name: str) -> bytes:
        """A package, navigation or content document, at most `MAX_DOC_BYTES`; the sum over the
        distinct documents read is at most `MAX_TOTAL_DOC_BYTES`."""
        data = self._read(
            name,
            MAX_DOC_BYTES,
            f"{name} is larger than the limit of {_mib(MAX_DOC_BYTES)} MiB "
            "for a document inside an EPUB",
        )
        if name not in self._counted:
            self._counted.add(name)
            self._total += len(data)
            if self._total > MAX_TOTAL_DOC_BYTES:
                raise CliError(
                    "the documents of this EPUB add up to more than "
                    f"{_mib(MAX_TOTAL_DOC_BYTES)} MiB (reached at {name})",
                    help=["the limit counts package, navigation and content documents"],
                )
        return data

    def read_image(self, name: str) -> bytes:
        """An image entry, at most `MAX_IMAGE_BYTES`."""
        return self._read(
            name,
            MAX_IMAGE_BYTES,
            f"{name} is larger than the limit of {_mib(MAX_IMAGE_BYTES)} MiB "
            "for an image inside an EPUB",
        )


def resolve_href(base: str, href: str) -> tuple[str | None, str | None]:
    """(container path, fragment) of `href` seen from the entry `base`; (None, None) when it has
    a scheme or host, is absolute, or leaves the root. Percent-decoded, POSIX-normalised."""
    try:
        parts = urlsplit(href.strip())
    except ValueError:
        return None, None
    if parts.scheme or parts.netloc:
        return None, None
    path = unquote(parts.path)
    if "\\" in path or "\x00" in path or path.startswith("/"):
        return None, None
    fragment = unquote(parts.fragment) or None
    if not path:
        return (base, fragment) if base else (None, None)
    segments = [s for s in posixpath.dirname(base).split("/") if s]
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not segments:
                return None, None
            segments.pop()
        else:
            segments.append(part)
    if not segments or path.endswith("/"):
        return None, None
    return "/".join(segments), fragment


def collapse(text: str) -> str:
    """White space runs to one space, trimmed."""
    return _SPACES.sub(" ", text).strip()


def _name(raw: str) -> str:
    """expat gives `uri}local` with the separator set below; ElementTree writes `{uri}local`."""
    return "{" + raw if "}" in raw else raw


def parse_xml(data: bytes, entry: str) -> ElementTree.Element:
    """Parse `entry`'s bytes; CliError on an entity declaration or malformed XML. External DTDs
    are never loaded (no external-entity handler is set)."""
    builder = ElementTree.TreeBuilder()
    parser = expat.ParserCreate(namespace_separator="}")

    def refuse_entity(*_args: object) -> None:
        raise CliError(
            f"{entry} declares an XML entity; entity declarations are not accepted",
            help=["a DOCTYPE with <!ENTITY is refused, whatever the entity holds"],
        )

    def start(tag: str, attrs: dict[str, str]) -> None:
        builder.start(_name(tag), {_name(k): v for k, v in attrs.items()})

    def end(tag: str) -> None:
        builder.end(_name(tag))

    parser.EntityDeclHandler = refuse_entity
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = builder.data
    try:
        parser.Parse(data, True)
        return builder.close()
    except expat.ExpatError as error:
        reason = expat.ErrorString(error.code)
        raise CliError(f"{entry} is not well-formed XML ({reason})") from error


def local_name(tag: object) -> str:
    """An ElementTree tag without its `{namespace}`."""
    return str(tag).rsplit("}", 1)[-1]


def check_drm(container: Container, protected: Collection[str]) -> None:
    """Refuse (CliError, exit 1) an EPUB whose `encryption.xml` lists an encrypted resource, unless
    each one is a font-obfuscation entry outside `protected` (content, navigation, images)."""
    if not container.has(ENCRYPTION_ENTRY):
        return
    root = parse_xml(container.read_doc(ENCRYPTION_ENTRY), ENCRYPTION_ENTRY)
    refused = 0
    algorithms: list[str] = []
    for data in root.iter():
        if local_name(data.tag) != "EncryptedData":
            continue
        algorithm, uri = "", ""
        for element in data.iter():
            if local_name(element.tag) == "EncryptionMethod":
                algorithm = element.get("Algorithm") or algorithm
            elif local_name(element.tag) == "CipherReference":
                uri = element.get("URI") or uri
        if not uri and not algorithm:
            continue
        path = resolve_href("", uri)[0] if uri else None
        if algorithm in OBFUSCATION_ALGORITHMS and path not in protected:
            continue
        refused += 1
        if (algorithm or "unknown algorithm") not in algorithms:
            algorithms.append(algorithm or "unknown algorithm")
    if refused:
        raise CliError(
            f"this EPUB is DRM-protected ({refused} encrypted resources, {', '.join(algorithms)}); "
            "the tool does not remove DRM",
            help=["only unprotected EPUBs can be indexed; font obfuscation alone is accepted"],
        )
