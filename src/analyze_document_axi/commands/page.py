"""`page <job> --page N | --label L`: the blocks of one page, with citations."""

import argparse
from typing import Any

from analyze_document_axi.contracts import (
    DEFAULT_MAX_TOKENS,
    Block,
    CliError,
    PageRecord,
    Payload,
    source_format,
)
from analyze_document_axi.output import BIN, command_line
from analyze_document_axi.store import Job, open_job
from analyze_document_axi.view import (
    Fit,
    any_int,
    block_text,
    empty_view_fields,
    filter_furniture,
    fit_view,
    locate,
    locator_fields,
    make_entry,
    parse_cursor,
    row_kind,
    table_help,
    view_fields,
)

SUMMARY = "Read the blocks of one page, by physical index or printed label"

_EXAMPLES = f"""\
examples:
  {BIN} page 3f2a9c01 --page 3
  {BIN} page 3f2a9c01 --label 1 --max-tokens 1500
  {BIN} page 3f2a9c01 --page 14 --cursor c211.0
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Read the blocks of one page. Give exactly one of --page (physical, 1-based) and "
        "--label (the printed page label)."
    )
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument("--page", type=any_int, default=None, metavar="N", help="physical page")
    parser.add_argument("--label", default=None, metavar="L", help="printed page label")
    parser.add_argument(
        "--cursor",
        default=None,
        metavar="C",
        help="continue after the lines shown by an earlier output (its `next` value)",
    )
    parser.add_argument(
        "--furniture",
        action="store_true",
        help="include running headers and footers",
    )


def _resolve(job: Job, pages: list[PageRecord], args: argparse.Namespace) -> PageRecord:
    """The page record the arguments name; a value the job does not hold is an error (1)."""
    count = len(pages)
    if args.page is not None:
        number: int = args.page
        found = next((p for p in pages if p["page"] == number), None)
        if found is None:
            raise CliError(
                f"page {number} is out of range: this document has pages 1 to {count}",
                help=[f"Run `{BIN} page {job.id} --page 1` to read the first page"],
            )
        return found
    label = str(args.label)
    if all(p["label"] is None for p in pages):
        raise CliError(
            f"this PDF defines no page labels, so --label {label} cannot match",
            help=[f"Run `{BIN} page {job.id} --page <n>` with a physical page from 1 to {count}"],
        )
    matches = [p for p in pages if p["label"] == label]
    if not matches:
        raise CliError(
            f"no page has the label {label}",
            help=[
                f"Run `{BIN} toc {job.id}` to see page labels next to the sections",
                f"Run `{BIN} page {job.id} --page <n>` to address a physical page instead",
            ],
        )
    if len(matches) > 1:
        numbers = [p["page"] for p in matches]
        raise CliError(
            f"label {label} is on several pages: physical pages {', '.join(map(str, numbers))}",
            help=[
                f"Run `{BIN} page {job.id} --page {n}` to read physical page {n}" for n in numbers
            ][:4],
        )
    return matches[0]


def _printed(job: Job, pages: list[PageRecord], blocks: list[Block], label: str) -> list[int]:
    """Global indices of the blocks of an EPUB job whose printed page label is `label`; an EPUB
    without page labels, or without that label, is an error (1)."""
    labels = [(i, b["loc"]["label"]) for i, b in enumerate(blocks) if "loc" in b]
    if all(found is None for _, found in labels):
        raise CliError(
            f"this EPUB has no printed page labels, so --label {label} cannot match",
            help=[
                f"Run `{BIN} page {job.id} --page <n>` with a content document from 1 to "
                f"{len(pages)}"
            ],
        )
    indices = [i for i, found in labels if found == label]
    if not indices:
        raise CliError(
            f"no printed page has the label {label}",
            help=[
                f"Run `{BIN} toc {job.id}` to see page labels next to the sections",
                f"Run `{BIN} page {job.id} --page <n>` to address a content document instead",
            ],
        )
    return indices


def _command(job: Job, args: argparse.Namespace, page: int, cursor: str | None = None) -> str:
    """The `page` command line that repeats this request, optionally continuing at `cursor`."""
    argv = (
        ["page", job.id, "--page", str(page)]
        if args.page is not None
        else [
            "page",
            job.id,
            "--label",
            str(args.label),
        ]
    )
    if cursor is not None:
        argv += ["--cursor", cursor]
    if args.furniture:
        argv.append("--furniture")
    if args.max_tokens != DEFAULT_MAX_TOKENS:
        argv += ["--max-tokens", str(args.max_tokens)]
    return command_line(argv)


def run(args: argparse.Namespace) -> Payload:
    if (args.page is None) == (args.label is None):
        raise CliError(
            "give exactly one of --page and --label",
            help=[
                f"Run `{BIN} page <job> --page 1` for a physical page",
                f"Run `{BIN} page <job> --label <label>` for a printed page label",
            ],
            code=2,
        )
    cursor = parse_cursor(args.cursor, "page") if args.cursor is not None else None
    job = open_job(args.job)
    manifest = job.manifest()
    pages = job.pages()
    blocks = job.blocks()
    epub = source_format(manifest) == "epub"
    by_label = epub and args.label is not None  # a printed page of an EPUB spans documents
    if by_label:
        view = [make_entry(i, blocks[i]) for i in _printed(job, pages, blocks, str(args.label))]
        record = next(p for p in pages if p["page"] == view[0].block["page"])
    else:
        record = _resolve(job, pages, args)
        view = [make_entry(i, b) for i, b in enumerate(blocks) if b["page"] == record["page"]]
    number = record["page"]
    entries, hidden = filter_furniture(view, args.furniture)

    head: dict[str, Any] = {
        "job": job.id,
        "file": manifest["source"]["name"],
        "page": number,
        "pages": len(pages),
        "label": str(args.label) if by_label else record["label"],
    }
    if epub:
        head["href"] = record.get("href", "")
    else:
        head["size"] = f"{round(record['width'] or 0.0, 1):g}x{round(record['height'] or 0.0, 1):g}"
    if record["rotation"]:
        head["rotation"] = record["rotation"]
    head["source"] = str(job.path("blocks").absolute())

    last = view[-1].block["page"] if view else number
    following = (
        [f"Run `{command_line(['page', job.id, '--page', str(last + 1)])}` for the next page"]
        if last < len(pages)
        else []
    )

    if not entries:
        if cursor is not None:
            locate(entries, cursor, "page")  # raises: no cursor can point into an empty view
        data = {**head, **empty_view_fields(f"page {number} holds 0 text blocks", hidden)}
        help_lines: list[str] = []
        if hidden:
            help_lines.append(f"Run `{_command(job, args, number)} --furniture` to include them")
        return Payload(data=data, help=[*help_lines, *following])

    start = locate(entries, cursor, "page") if cursor is not None else (0, 0)

    def build(fit: Fit) -> tuple[dict[str, Any], list[str]]:
        rows = [
            {
                "id": s.entry.block["id"],
                **({"page": s.entry.block["page"]} if by_label else {}),
                "kind": row_kind(s.entry.block),
                **locator_fields(s.entry.block),
                "text": block_text(s),
            }
            for s in fit.shown
        ]
        data = {**head, **view_fields(fit, rows, hidden)}
        return data, _help(job, args, fit, hidden, following)

    fit = fit_view(entries, build, args.max_tokens, start)
    data, help_lines = build(fit)
    return Payload(data=data, help=help_lines)


def _help(
    job: Job,
    args: argparse.Namespace,
    fit: Fit,
    hidden: int,
    following: list[str],
) -> list[str]:
    number = fit.shown[0].entry.block["page"]
    lines: list[str] = []
    if fit.next is not None:
        lines.append(f"Run `{_command(job, args, number, fit.next)}` to continue this page")
    else:
        lines.extend(following)
    section_id = fit.shown[0].entry.block["section"]
    if section_id is not None:
        lines.append(f"Run `{BIN} section {job.id} {section_id}` to read the section of this page")
    if hidden and not args.furniture:
        lines.append(
            f"Run `{_command(job, args, number)} --furniture` to include {hidden} headers/footers"
        )
    lines.extend(table_help(job.id, fit))
    lines.append(f"Run `{BIN} toc {job.id}` for the table of contents")
    return lines
