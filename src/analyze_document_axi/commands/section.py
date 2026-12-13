"""`section <job> <id>`: the blocks of one section, subsections included, with citations."""

import argparse
from typing import Any

from analyze_document_axi.contracts import DEFAULT_MAX_TOKENS, CliError, Payload, Section
from analyze_document_axi.output import BIN, command_line
from analyze_document_axi.store import Job, open_job
from analyze_document_axi.view import (
    Fit,
    block_label,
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

SUMMARY = "Read the blocks of one section, subsections included"
MAX_CHILDREN = 20

_EXAMPLES = f"""\
examples:
  {BIN} section 3f2a9c01 s4
  {BIN} section 3f2a9c01 s4 --cursor c211.0
  {BIN} section 3f2a9c01 s4 --furniture --max-tokens 1500
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Read a section's blocks from its start to the next section that is not below it, "
        "with its path, page range and direct subsections."
    )
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument("section", help="section id from `toc`, for example s4")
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


def _path(section: Section, by_id: dict[str, Section]) -> str:
    """Titles of the section's ancestors, outermost first, joined by ` > `."""
    titles: list[str] = []
    seen = {section["id"]}
    parent = section["parent"]
    while parent is not None and parent in by_id and parent not in seen:
        seen.add(parent)
        titles.append(by_id[parent]["title"])
        parent = by_id[parent]["parent"]
    return " > ".join(reversed(titles))


def _command(job: Job, args: argparse.Namespace, section_id: str, cursor: str | None) -> str:
    argv = ["section", job.id, section_id]
    if cursor is not None:
        argv += ["--cursor", cursor]
    if args.furniture:
        argv.append("--furniture")
    if args.max_tokens != DEFAULT_MAX_TOKENS:
        argv += ["--max-tokens", str(args.max_tokens)]
    return command_line(argv)


def run(args: argparse.Namespace) -> Payload:
    cursor = parse_cursor(args.cursor, "section") if args.cursor is not None else None
    job = open_job(args.job)
    manifest = job.manifest()
    sections = job.sections()
    wanted = str(args.section).strip().lower()
    section = next((s for s in sections if s["id"].lower() == wanted), None)
    if section is None:
        known = f"{len(sections)} sections" if sections else "no sections"
        raise CliError(
            f"no section {args.section} in job {job.id} ({known})",
            help=[f"Run `{BIN} toc {job.id}` to list the section ids"],
        )

    by_id = {s["id"]: s for s in sections}
    blocks = job.blocks()
    span = blocks[section["start"] : section["end"]]
    labels = {p["page"]: p["label"] for p in job.pages()}
    entries, hidden = filter_furniture(
        [make_entry(section["start"] + i, b) for i, b in enumerate(span)], args.furniture
    )

    last_page = max((b["page"] for b in span), default=section["page"])
    first_page = section["page"]
    pages = str(first_page) if last_page <= first_page else f"{first_page}-{last_page}"

    head: dict[str, Any] = {
        "job": job.id,
        "file": manifest["source"]["name"],
        "section": section["id"],
        "title": section["title"],
        "level": section["level"],
    }
    path = _path(section, by_id)
    if path:
        head["path"] = path
    head["pages"] = pages
    head["toc_source"] = manifest["toc_source"]
    head["source"] = str(job.path("blocks").absolute())
    children = [s for s in sections if s["parent"] == section["id"]]
    if children:
        head["children"] = [
            {"id": c["id"], "title": c["title"], "page": c["page"]} for c in children[:MAX_CHILDREN]
        ]
        if len(children) > MAX_CHILDREN:
            head["children_more"] = len(children) - MAX_CHILDREN

    if not entries:
        if cursor is not None:
            locate(entries, cursor, "section")  # raises: no cursor can point into an empty view
        message = f"section {section['id']} holds 0 text blocks"
        data = {**head, **empty_view_fields(message, hidden)}
        help_lines = [f"Run `{BIN} toc {job.id}` for the table of contents"]
        if hidden:
            help_lines.insert(0, f"Run `{_command(job, args, section['id'], None)} --furniture`")
        return Payload(data=data, help=help_lines)

    start = locate(entries, cursor, "section") if cursor is not None else (0, 0)

    def build(fit: Fit) -> tuple[dict[str, Any], list[str]]:
        rows = [
            {
                "id": s.entry.block["id"],
                "page": s.entry.block["page"],
                "label": block_label(s.entry.block, labels),
                "kind": row_kind(s.entry.block),
                **locator_fields(s.entry.block),
                "text": block_text(s),
            }
            for s in fit.shown
        ]
        return {**head, **view_fields(fit, rows, hidden)}, _help(job, args, section, children, fit)

    fit = fit_view(entries, build, args.max_tokens, start)
    data, help_lines = build(fit)
    return Payload(data=data, help=help_lines)


def _help(
    job: Job, args: argparse.Namespace, section: Section, children: list[Section], fit: Fit
) -> list[str]:
    lines: list[str] = []
    if fit.next is not None:
        lines.append(
            f"Run `{_command(job, args, section['id'], fit.next)}` to continue this section"
        )
    if children:
        lines.append(
            f"Run `{BIN} section {job.id} {children[0]['id']}` to read its first subsection"
        )
    if section["parent"] is not None:
        lines.append(f"Run `{BIN} section {job.id} {section['parent']}` to read the parent section")
    lines.extend(table_help(job.id, fit))
    lines.append(f"Run `{BIN} toc {job.id}` for the table of contents")
    return lines
