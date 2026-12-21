"""`reference <job> [citation...]`: list the reference entries, or find the ones a citation names.

Reads the job store only: the original file is never opened and the PDF library is not imported.
"""

import argparse
from typing import Any

from analyze_document_axi.contracts import EXTRACT_SCHEMA, Payload, source_format
from analyze_document_axi.output import BIN, command_line
from analyze_document_axi.refs import BY_LABEL, Entry, entries, find_entries, parse_citation
from analyze_document_axi.store import open_job
from analyze_document_axi.view import int_at_least

SUMMARY = "List the reference entries of an indexed document, or find the entry a citation names"
DEFAULT_LIMIT = 200

_EXAMPLES = f"""\
examples:
  {BIN} reference 3f2a9c01
  {BIN} reference 3f2a9c01 "[12]"
  {BIN} reference 3f2a9c01 "(Lewis et al., 2019)" --limit 5
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Without a citation: list the reference entries in document order. With a citation: the "
        "entries it names. One to three digits, with or without square brackets, or a label in "
        "square brackets is looked up by label; so is a group of such numbers joined by commas, "
        '`and` or a dash, for example "[13], [14]" or "[3, 5-7]" (a dash stands for every '
        "number in between). Any other citation is looked up by the author names and the year it "
        "holds, for example (Lewis et al., 2019) or Devlin 2019. Only stored text is shown, and "
        "the original file is not read."
    )
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument(
        "citation",
        nargs="*",
        help="a label such as [12], or author names with a year such as (Author, 2020)",
    )
    parser.add_argument(
        "--limit",
        type=int_at_least(1),
        default=None,
        metavar="N",
        help=f"entries to list (default {DEFAULT_LIMIT})",
    )
    parser.add_argument(
        "--offset",
        type=int_at_least(0),
        default=None,
        metavar="N",
        help="entries to skip (default 0)",
    )


def run(args: argparse.Namespace) -> Payload:
    job = open_job(args.job)
    manifest = job.manifest()
    limit: int = DEFAULT_LIMIT if args.limit is None else args.limit
    offset: int = 0 if args.offset is None else args.offset
    words: list[str] = list(args.citation)
    found = entries(job.blocks())
    data: dict[str, Any] = {"job": job.id, "file": manifest["source"]["name"]}
    if not words:
        chosen, total, term, by = found, len(found), None, None
    else:
        query = " ".join(words)
        asked = parse_citation(query)  # a usage error comes before anything else
        by, chosen = find_entries(found, query)
        total = len(chosen)
        term = query if len(asked.labels) > 1 else asked.q if by == BY_LABEL else asked.names[0]
        data["query"] = query
        data["by"] = by
    if not found:
        data["message"] = (
            "0 reference entries found (no reference list was recognised in this document)"
        )
        help_lines = [
            f"Run `{command_line(['search', job.id, 'References'])}` to look for the list"
        ]
        if source_format(manifest) == "epub":
            help_lines.append("Reference lists are recognised in PDF files only")
        elif manifest["extract_schema"] < EXTRACT_SCHEMA:
            help_lines.append(
                f"Run `{BIN} index <pdf> --force` to extract it again with reference lists"
            )
        return Payload(data=data, help=help_lines)
    if not chosen and words:
        data["message"] = f"0 of {len(found)} reference entries match {data['query']}"
        if by == BY_LABEL and not any(e.label for e in found):
            data["message"] += " (the entries of this document have no labels)"
        return Payload(
            data=data,
            help=[
                f"Run `{BIN} reference {job.id}` to list the {len(found)} entries",
                f"Run `{command_line(['search', job.id, str(term)])}` to search the text for it",
            ],
        )
    page = chosen[offset : offset + limit]
    if not page:
        data["message"] = f"0 reference entries from offset {offset} ({total} in total)"
        start = command_line(["reference", job.id, *words])
        return Payload(data=data, help=[f"Run `{start}` to start from the first entry"])
    data["entries"] = [_row(entry) for entry in page]
    first = page[0]
    help_lines = [
        f"Run `{BIN} page {job.id} --page {first.page}` to read the page of the first row"
    ]
    if words:
        help_lines.append(f"Run `{BIN} reference {job.id}` to list all {len(found)} entries")
    else:
        help_lines.append(
            f'Run `{BIN} reference {job.id} "[12]"` or `{BIN} reference {job.id} '
            f'"(Author, 2020)"` to find the entry a citation names'
        )
    return Payload(data=data, rows_key="entries", total=total, offset=offset, help=help_lines)


def _row(entry: Entry) -> dict[str, Any]:
    return {
        "n": entry.number,
        "label": entry.label or "",
        "page": entry.page,
        "id": entry.block,
        "text": entry.text,
    }
