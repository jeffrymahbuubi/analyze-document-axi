"""Write a redacted PDF: black boxes, real removal, then a check of the file that was written.

The boxes come from the stored blocks and the found occurrences (one target per line piece, with
its cell or block box as the fallback) and from every value searched on the whole page (design
D14). The written file is read again (D15): its text layer, its metadata, every object and stream
must be free of every value and hold no bookmark, link, annotation, form field or attachment; if
not, the file is deleted and the error gives counts only, never a value.
"""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from analyze_document_axi.contracts import Block, CliError, PageRecord
from analyze_document_axi.output import BIN
from analyze_document_axi.pdf import reader
from analyze_document_axi.redact.jobs import checkable_values
from analyze_document_axi.redact.leak import measure
from analyze_document_axi.redact.types import MIN_PROPAGATE, TEXT_TYPES, Entity

_SEPARATORS = re.compile(r"[ .\-/()]")


def write_redacted_pdf(
    source_pdf: Path,
    out: Path,
    pages: Sequence[PageRecord],
    blocks: Sequence[Block],
    entities: Sequence[Entity],
) -> dict[str, Any]:
    """Write `out`, verify it and return the fields of the `pdf` output. A failed check deletes
    `out` and raises `CliError` (1)."""
    targets, terms = _plan(blocks, entities)
    stats = reader.redact_pdf(source_pdf, out, targets, terms)
    values, _ = checkable_values(entities)  # a short value is only boxed where it was found
    try:
        probe = reader.probe_pdf(out, [_pattern(e) for e in entities if _searchable(e.value)])
        leaks = measure([*probe.pages, *probe.metadata], values)
        left = (
            probe.bookmarks
            + probe.links
            + probe.annotations
            + probe.form_fields
            + probe.embedded_files
        )
        failed = leaks.complete + probe.object_hits + left
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    if failed:
        out.unlink(missing_ok=True)
        raise CliError(
            f"the redacted PDF failed its check: {leaks.complete} of {len(values)} values still "
            f"in its text layer or metadata, {probe.object_hits} in its objects, {left} "
            f"bookmarks, links, annotations, form fields or embedded files left",
            help=[
                "The file was deleted and nothing else was written: the store is as it was",
                f"Run `{BIN} redact <job>` without --pdf-out to write the redacted job only",
            ],
        )
    return {
        "pages": len(pages),
        "boxes": stats.boxes,
        "fallback_boxes": stats.fallback_boxes,
        "removed": (
            f"metadata {stats.metadata}, bookmarks {stats.bookmarks}, links {stats.links}, "
            f"annotations {stats.annotations}, form fields {stats.form_fields}, "
            f"embedded files {stats.embedded_files}"
        ),
        "images_not_inspected": probe.images,
        "verify": (
            f"0 of {len(values)} values found in the text layer, metadata and objects of the file"
        ),
    }


def _plan(
    blocks: Sequence[Block], entities: Sequence[Entity]
) -> tuple[list[reader.RedactTarget], list[str]]:
    """The targets (one per line piece of an occurrence) and the terms searched on every page."""
    targets: list[reader.RedactTarget] = []
    terms: dict[str, str] = {}
    for entity in entities:
        pieces = [entity.value]
        for place in entity.occurrences:
            if place.kind == "section":
                continue  # a title is also a heading block, found by its text on the page
            block = blocks[place.index]
            table = block["table"]
            if place.kind == "cell" and table is not None:
                cell = table["cells"][place.cell]
                text, box = cell["text"], cell["bbox"]
            else:
                text, box = block["text"], block["bbox"]
            piece = text[place.start : place.end].strip()
            pieces.append(piece)
            targets.append(
                reader.RedactTarget(
                    block["page"],
                    piece,
                    (float(box[0]), float(box[1]), float(box[2]), float(box[3])),
                )
            )
        for piece in pieces:
            spaced = " ".join(piece.split())
            if _searchable(spaced):
                terms.setdefault(spaced.casefold(), spaced)
    return targets, list(terms.values())


def _searchable(text: str) -> bool:
    """A value with enough letters and digits to be searched in raw bytes (and on every page)."""
    return sum(char.isalnum() for char in text) >= MIN_PROPAGATE


def _pattern(entity: Entity) -> re.Pattern[bytes]:
    """One pattern for a value in the spellings an object may hold: as written, with white space
    collapsed and, for a number or an identifier, without separators; as UTF-8, UTF-16-BE,
    Latin-1 or hex."""
    spellings = {entity.value, " ".join(entity.value.split())}
    if entity.type not in TEXT_TYPES:
        spellings.add(_SEPARATORS.sub("", entity.value))
    options: set[bytes] = set()
    for text in spellings:
        for encoding in ("utf-8", "utf-16-be", "latin-1"):
            try:
                raw = text.encode(encoding)
            except UnicodeEncodeError:
                continue
            options.update({raw, raw.hex().encode()})
    return re.compile(b"|".join(re.escape(option) for option in options), re.IGNORECASE)
