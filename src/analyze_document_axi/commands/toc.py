"""`toc <job>`: the section tree of an indexed PDF."""

import argparse
from typing import Any

from analyze_document_axi.contracts import CliError, Payload, Section
from analyze_document_axi.output import BIN
from analyze_document_axi.store import open_job
from analyze_document_axi.view import int_at_least

SUMMARY = "List the sections of an indexed document with their pages and labels"
DEFAULT_LIMIT = 200
OPTIONAL_FIELDS = ("parent", "anchor", "blocks")

_EXAMPLES = f"""\
examples:
  {BIN} toc 3f2a9c01
  {BIN} toc 3f2a9c01 --depth 1
  {BIN} toc 3f2a9c01 --fields parent,blocks --limit 50
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = "List the sections in document order, with the source of the tree."
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument(
        "--depth",
        type=int_at_least(1),
        default=None,
        metavar="N",
        help="keep sections up to level N (all levels when omitted)",
    )
    parser.add_argument(
        "--fields",
        default="",
        metavar="A,B",
        help=f"extra columns, any of: {', '.join(OPTIONAL_FIELDS)}",
    )
    parser.add_argument(
        "--limit",
        type=int_at_least(1),
        default=DEFAULT_LIMIT,
        metavar="N",
        help="sections to list",
    )
    parser.add_argument(
        "--offset",
        type=int_at_least(0),
        default=0,
        metavar="N",
        help="sections to skip",
    )


def _parse_fields(text: str) -> list[str]:
    asked = [name.strip().lower() for name in text.split(",") if name.strip()]
    unknown = [name for name in asked if name not in OPTIONAL_FIELDS]
    if unknown:
        raise CliError(
            f"unknown field {', '.join(unknown)} for toc; valid fields: "
            f"{', '.join(OPTIONAL_FIELDS)}",
            help=[f"Run `{BIN} toc <job> --fields {','.join(OPTIONAL_FIELDS)}` to see them all"],
            code=2,
        )
    return [name for name in OPTIONAL_FIELDS if name in asked]  # canonical order, no duplicates


def _row(section: Section, extra: list[str]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": section["id"],
        "level": section["level"],
        "title": section["title"],
        "page": section["page"],
        "label": section["label"],
    }
    if "parent" in extra:
        row["parent"] = section["parent"]
    if "anchor" in extra:
        row["anchor"] = section["anchor"]
    if "blocks" in extra:
        row["blocks"] = section["end"] - section["start"]  # the section's whole subtree span
    return row


def run(args: argparse.Namespace) -> Payload:
    extra = _parse_fields(args.fields)
    job = open_job(args.job)
    manifest = job.manifest()
    sections = job.sections()
    depth: int | None = args.depth
    offset: int = args.offset
    limit: int = args.limit

    data: dict[str, Any] = {
        "job": job.id,
        "file": manifest["source"]["name"],
        "toc_source": manifest["toc_source"],
        "source": str(job.path("sections").absolute()),
    }
    if not sections:
        data["message"] = "0 sections found (this document has no bookmarks or detectable headings)"
        return Payload(
            data=data, help=[f"Run `{BIN} page {job.id} --page 1` to read the first page"]
        )

    chosen = [s for s in sections if depth is None or s["level"] <= depth]
    if not chosen:
        data["message"] = f"0 sections at level {depth} or above ({len(sections)} in total)"
        return Payload(data=data, help=[f"Run `{BIN} toc {job.id}` to list every level"])
    page = chosen[offset : offset + limit]
    if not page:
        data["message"] = f"0 sections from offset {offset} ({len(chosen)} in total)"
        return Payload(
            data=data, help=[f"Run `{BIN} toc {job.id}` to start from the first section"]
        )

    data["sections"] = [_row(s, extra) for s in page]
    help_lines = [
        f"Run `{BIN} section {job.id} {page[0]['id']}` to read that section",
        f"Run `{BIN} page {job.id} --page {page[0]['page']}` to read its first page",
    ]
    if depth is None and any(s["level"] > 1 for s in chosen):
        help_lines.append(f"Run `{BIN} toc {job.id} --depth 1` for the top level only")
    return Payload(
        data=data, rows_key="sections", total=len(chosen), offset=offset, help=help_lines
    )
