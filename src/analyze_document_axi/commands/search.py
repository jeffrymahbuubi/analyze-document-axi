"""`search <job> <term>...`: find the blocks and table rows that hold every term, with citations."""

import argparse
from collections.abc import Sequence
from typing import Any

from analyze_document_axi.contracts import DEFAULT_MAX_TOKENS, Block, CliError, Payload
from analyze_document_axi.output import BIN, command_line
from analyze_document_axi.search import (
    SEARCH_KINDS,
    Found,
    Hit,
    Term,
    parse_terms,
    ranked,
    search_blocks,
)
from analyze_document_axi.store import Job, open_job
from analyze_document_axi.view import block_label, int_at_least, is_epub_block, locator_fields

SUMMARY = "Find the blocks and table rows that hold every search term"
DEFAULT_LIMIT = 20

_EXAMPLES = f"""\
examples:
  {BIN} search 3f2a9c01 gradient clipping
  {BIN} search 3f2a9c01 "learning rate" --kind text,code --section s4
  {BIN} search 3f2a9c01 --exact --limit 5 -- -225.000,00
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Find the blocks, and the rows of tables, that hold every term. One argument is one term; "
        "an argument with spaces is a phrase. Matching is literal and ignores case. Put `--` "
        "before terms that start with a dash."
    )
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument("terms", nargs="+", metavar="term", help="a word or a quoted phrase")
    parser.add_argument(
        "--kind",
        default=None,
        metavar="KINDS",
        help=f"comma-separated block kinds to search (default all: {','.join(SEARCH_KINDS)})",
    )
    parser.add_argument(
        "--section",
        default=None,
        metavar="ID",
        help="search only this section, subsections included (id from `toc`)",
    )
    parser.add_argument(
        "--exact",
        action="store_true",
        help="keep only hits with every term as a whole token in the typed case",
    )
    parser.add_argument(
        "--sort",
        choices=("rank", "page"),
        default="rank",
        help="rank (best first, default) or page (document order)",
    )
    parser.add_argument(
        "--limit",
        type=int_at_least(1),
        default=DEFAULT_LIMIT,
        metavar="N",
        help="hits to list (default %(default)s)",
    )
    parser.add_argument(
        "--offset",
        type=int_at_least(0),
        default=0,
        metavar="N",
        help="hits to skip (default %(default)s)",
    )


def _kinds(text: str | None, job: str) -> tuple[str, ...]:
    """The searched kinds in canonical order; an unknown or empty list is a usage error.

    `job` is the job argument as typed; it fills the `figure` help line of `--kind figure`.
    """
    if text is None:
        return SEARCH_KINDS
    names = [name.strip().lower() for name in text.split(",") if name.strip()]
    valid = ", ".join(SEARCH_KINDS)
    for name in names:
        if name not in SEARCH_KINDS:
            help_lines = [f"Run `{BIN} search --help` for usage and examples"]
            if name == "figure":
                help_lines.append(
                    f"Run `{BIN} figure {job}` to list the figures (a figure holds no text)"
                )
            raise CliError(
                f"unknown kind {name!r} for --kind; valid kinds: {valid}",
                help=help_lines,
                code=2,
            )
    if not names:
        raise CliError(
            f"--kind names no kind; valid kinds: {valid}",
            help=[f"Run `{BIN} search --help` for usage and examples"],
            code=2,
        )
    return tuple(kind for kind in SEARCH_KINDS if kind in names)


def _command(job: Job, args: argparse.Namespace, texts: Sequence[str]) -> str:
    """A `search` command for `texts` with this run's filters and budget, without paging."""
    argv = ["search", job.id]
    if args.kind is not None:
        argv += ["--kind", str(args.kind)]
    if args.section is not None:
        argv += ["--section", str(args.section)]
    if args.exact:
        argv.append("--exact")
    if args.sort != "rank":
        argv += ["--sort", str(args.sort)]
    if args.max_tokens != DEFAULT_MAX_TOKENS:
        argv += ["--max-tokens", str(args.max_tokens)]
    if any(text.startswith("-") for text in texts):
        argv.append("--")
    return command_line([*argv, *texts])


def _row(hit: Hit, labels: dict[int, str | None]) -> dict[str, Any]:
    block = hit.block
    cell = "" if hit.row is None or hit.col is None else f"r{hit.row + 1}c{hit.col + 1}"
    return {
        "id": block["id"],
        "kind": block["kind"],
        "page": block["page"],
        "label": block_label(block, labels),
        "section": block["section"] or "",
        **locator_fields(block, hit.bbox),
        "cell": cell,
        "snippet": hit.snippet,
    }


def _counts(found: Found, kinds: Sequence[str]) -> dict[str, int]:
    counts = dict.fromkeys(kinds, 0)
    for hit in found.hits:
        counts[hit.block["kind"]] += 1
    return counts


def _as_words(terms: Sequence[Term]) -> list[Term] | None:
    """The terms with every phrase split into its words; None when there is no phrase."""
    if not any(" " in term.text for term in terms):
        return None
    return parse_terms([word for term in terms for word in term.text.split()])


def run(args: argparse.Namespace) -> Payload:
    terms = parse_terms(args.terms)
    kinds = _kinds(args.kind, str(args.job))
    job = open_job(args.job)
    manifest = job.manifest()
    blocks = job.blocks()
    span: tuple[int, int] | None = None
    if args.section is not None:
        wanted = str(args.section).strip().lower()
        sections = job.sections()
        section = next((s for s in sections if s["id"].lower() == wanted), None)
        if section is None:
            known = f"{len(sections)} sections" if sections else "no sections"
            raise CliError(
                f"no section {args.section} in job {job.id} ({known})",
                help=[f"Run `{BIN} toc {job.id}` to list the section ids"],
            )
        span = (section["start"], section["end"])

    found = search_blocks(blocks, terms, exact=args.exact, kinds=kinds, span=span)
    hits = found.hits if args.sort == "page" else ranked(found.hits)
    texts = [term.text for term in terms]
    data: dict[str, Any] = {
        "job": job.id,
        "file": manifest["source"]["name"],
        "terms": texts,
        "matches": _counts(found, kinds),
    }
    if found.hidden_furniture > 0:
        data["hidden_furniture"] = found.hidden_furniture
    data["source"] = str(job.path("blocks").absolute())

    if not hits:
        data["message"] = f"0 matches for {', '.join(texts)}"
        help_lines: list[str] = []
        words = _as_words(terms)
        if words is not None:
            again = search_blocks(blocks, words, exact=args.exact, kinds=kinds, span=span)
            if again.hits:
                as_words = _command(job, args, [word.text for word in words])
                help_lines.append(f"Run `{as_words}` to search the words separately")
        help_lines.append(f"Run `{BIN} toc {job.id}` for the table of contents")
        return Payload(data=data, help=help_lines)

    shown = hits[args.offset : args.offset + args.limit]
    if not shown:
        data["message"] = f"0 hits from offset {args.offset} ({len(hits)} in total)"
        start = _command(job, args, texts)
        return Payload(data=data, help=[f"Run `{start}` to start from the first hit"])

    labels = {p["page"]: p["label"] for p in job.pages()}
    data["hits"] = [_row(hit, labels) for hit in shown]
    return Payload(
        data=data,
        rows_key="hits",
        total=len(hits),
        offset=args.offset,
        help=_help(job, shown, blocks),
    )


def _help(job: Job, shown: Sequence[Hit], blocks: Sequence[Block]) -> list[str]:
    """Lookups for the first hit: its section and page, then the first table and the first
    figure caption among the hits."""
    first = shown[0].block
    lines: list[str] = []
    if first["section"] is not None:
        lines.append(f"Run `{BIN} section {job.id} {first['section']}` to read its section")
    lines.append(f"Run `{BIN} page {job.id} --page {first['page']}` to read its page")
    table = next((hit.block for hit in shown if hit.row is not None), None)
    if table is not None:
        what = "its cells" if is_epub_block(table) else "a box per cell"
        lines.append(f"Run `{BIN} table {job.id} {table['id']}` for {what}")
    kinds = {b["id"]: b["kind"] for b in blocks}
    targets = (_figure_target(hit.block, kinds) for hit in shown)
    figure = next((target for target in targets if target is not None), None)
    if figure is not None:
        lines.append(f"Run `{BIN} figure {job.id} {figure}` for the figure of that caption")
    return lines


def _figure_target(block: Block, kinds: dict[str, str]) -> str | None:
    """The id of the figure block that a caption block names, or None. The target's own kind
    decides, so the caption of a table picture (a figure block) counts as well; a target that is
    not in `kinds` is judged by the caption's type."""
    info = block.get("caption")
    if block["kind"] != "caption" or info is None or info["target"] is None:
        return None
    kind = kinds.get(info["target"], info["type"])
    return info["target"] if kind == "figure" else None
