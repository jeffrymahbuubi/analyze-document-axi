"""`table <job> [block-id]`: list the tables of an indexed PDF, or read one with a box per cell."""

import argparse
from pathlib import Path
from typing import Any

from analyze_document_axi.contracts import (
    DEFAULT_MAX_TOKENS,
    EXTRACT_SCHEMA,
    Block,
    CliError,
    Manifest,
    Payload,
    Table,
    TableCell,
    column_keys,
    est_tokens,
    source_format,
)
from analyze_document_axi.output import BIN, command_line
from analyze_document_axi.safe_files import write_if_changed
from analyze_document_axi.store import Job, open_job
from analyze_document_axi.table_csv import csv_bytes
from analyze_document_axi.view import (
    block_label,
    cell_box_fields,
    document,
    format_cursor,
    int_at_least,
    locator_fields,
    parse_cursor,
)

SUMMARY = "List the tables of an indexed document, or read one table cell by cell"
DEFAULT_LIMIT = 200
COLUMNS_WIDTH = 60  # characters of the `columns` field in the list

_EXAMPLES = f"""\
examples:
  {BIN} table 3f2a9c01
  {BIN} table 3f2a9c01 b4e1c0a97d21
  {BIN} table 3f2a9c01 b4e1c0a97d21 --csv results.csv
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Without a block id: list the tables in document order. With the full block id of a "
        "table: its cells, one row per header or data row, each with row, column, box and text. "
        "With --csv FILE: that table written as a CSV file instead."
    )
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument(
        "block_id", nargs="?", default=None, help="full id of a table block (see `table <job>`)"
    )
    parser.add_argument(
        "--cursor",
        default=None,
        metavar="C",
        help="continue after the rows shown by an earlier output (its `next` value)",
    )
    parser.add_argument(
        "--csv",
        default=None,
        metavar="FILE",
        help=(
            "write the table as a CSV file, one record per stored row, "
            "instead of printing its cells"
        ),
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="with --csv: write every cell as stored, without the formula guard",
    )
    parser.add_argument(
        "--limit",
        type=int_at_least(1),
        default=None,
        metavar="N",
        help=f"tables to list (default {DEFAULT_LIMIT}; list form only)",
    )
    parser.add_argument(
        "--offset",
        type=int_at_least(0),
        default=None,
        metavar="N",
        help="tables to skip (default 0; list form only)",
    )


def _check_csv_usage(args: argparse.Namespace) -> None:
    """The usage errors of `--csv` and `--raw` (code 2); nothing is read or written yet."""
    csv_file: str | None = args.csv
    if csv_file is None:
        if args.raw:
            raise CliError(
                "--raw needs --csv",
                help=[f"Run `{BIN} table {args.job} <block-id> --csv <file> --raw` to write a CSV"],
                code=2,
            )
        return
    if args.block_id is None:
        raise CliError(
            "--csv needs a table block id",
            help=[f"Run `{BIN} table {args.job}` to list the tables and their ids"],
            code=2,
        )
    if args.cursor is not None:
        raise CliError(
            "--csv and --cursor cannot be combined",
            help=[f"Run `{BIN} table {args.job} {args.block_id} --csv <file>` to write the table"],
            code=2,
        )
    if not csv_file.lower().endswith(".csv"):
        raise CliError(
            f"--csv must name a .csv file, got {csv_file!r}",
            help=[f"Run `{BIN} table {args.job} {args.block_id} --csv table.csv` to write one"],
            code=2,
        )


def run(args: argparse.Namespace) -> Payload:
    _check_csv_usage(args)
    block_id: str | None = args.block_id
    if block_id is None:
        if args.cursor is not None:
            raise CliError(
                "--cursor needs a table block id",
                help=[f"Run `{BIN} table {args.job}` to list the tables and their ids"],
                code=2,
            )
        return _list(args)
    if args.limit is not None or args.offset is not None:
        raise CliError(
            "--limit and --offset page the list of tables; they cannot be combined with a block id",
            help=[f"Run `{BIN} table {args.job} --limit 10` to page the list of tables"],
            code=2,
        )
    if args.csv is not None:
        return _csv(args, block_id)
    cursor = parse_cursor(args.cursor, "table") if args.cursor is not None else None
    return _one(args, block_id, cursor)


# --- list form -----------------------------------------------------------------------------------


def _columns_text(table: Table) -> str:
    text = " | ".join(column_keys(table))
    return text if len(text) <= COLUMNS_WIDTH else text[: COLUMNS_WIDTH - 3] + "..."


def _list(args: argparse.Namespace) -> Payload:
    job = open_job(args.job)
    manifest = job.manifest()
    limit: int = DEFAULT_LIMIT if args.limit is None else args.limit
    offset: int = 0 if args.offset is None else args.offset
    found = [
        (b, t) for b in job.blocks() if b["kind"] == "table" and (t := b.get("table")) is not None
    ]
    data: dict[str, Any] = {
        "job": job.id,
        "file": manifest["source"]["name"],
        "source": str(job.path("blocks").absolute()),
    }
    if not found:
        data["message"] = "0 tables found (no block of this document is a table)"
        help_lines = [f"Run `{BIN} page {job.id} --page 1` to read the first page"]
        if source_format(manifest) == "pdf" and manifest["extract_schema"] < EXTRACT_SCHEMA:
            help_lines.append(
                f"Run `{BIN} index <pdf> --force` to extract it again with table detection"
            )
        return Payload(data=data, help=help_lines)
    chosen = found[offset : offset + limit]
    if not chosen:
        data["message"] = f"0 tables from offset {offset} ({len(found)} in total)"
        return Payload(
            data=data, help=[f"Run `{BIN} table {job.id}` to start from the first table"]
        )
    data["tables"] = [
        {
            "id": b["id"],
            "page": b["page"],
            "rows": t["rows"],
            "cols": t["cols"],
            "columns": _columns_text(t),
        }
        for b, t in chosen
    ]
    first = chosen[0][0]
    help_lines = [
        f"Run `{BIN} table {job.id} {first['id']}` to read that table cell by cell",
        f"Run `{BIN} page {job.id} --page {first['page']}` to read its page",
    ]
    return Payload(data=data, rows_key="tables", total=len(found), offset=offset, help=help_lines)


# --- one table -----------------------------------------------------------------------------------


def _find(job: Job, block_id: str) -> tuple[int, Block, Table]:
    """(global block index, block, table) of a table block; anything else is an error (1)."""
    for index, block in enumerate(job.blocks()):
        if block["id"] != block_id:
            continue
        table = block.get("table")
        if block["kind"] != "table" or table is None:
            raise CliError(
                f"block {block_id} is a {block['kind']} block, not a table",
                help=[
                    f"Run `{BIN} page {job.id} --page {block['page']}` to read its page",
                    f"Run `{BIN} table {job.id}` to list the tables",
                ],
            )
        return index, block, table
    raise CliError(
        f"no block with the id {block_id} in job {job.id} (the whole id is needed)",
        help=[f"Run `{BIN} table {job.id}` to list the tables and their ids"],
    )


def _caption_of(job: Job, block: Block) -> tuple[str, str] | None:
    """(name, block id) of the caption that names this table, if one does."""
    for other in job.blocks():
        info = other.get("caption")
        if other["kind"] == "caption" and info is not None and info["target"] == block["id"]:
            return info["name"], other["id"]
    return None


def _rows_of(table: Table) -> list[list[TableCell]]:
    """The cells of each row, in column order; a row without cells is an empty list."""
    rows: list[list[TableCell]] = [[] for _ in range(table["rows"])]
    for cell in table["cells"]:
        rows[cell["row"]].append(cell)
    for cells in rows:
        cells.sort(key=lambda c: c["col"])
    return rows


def _head(job: Job, manifest: Manifest, block: Block, table: Table) -> dict[str, Any]:
    """The fields that name a table, from `job` to `columns` and the caption; no `source`."""
    record = next(p for p in job.pages() if p["page"] == block["page"])
    head: dict[str, Any] = {
        "job": job.id,
        "file": manifest["source"]["name"],
        "table": block["id"],
        "page": block["page"],
        "label": block_label(block, {record["page"]: record["label"]}),
        **locator_fields(block),
        "size": f"{table['rows']}x{table['cols']}",
        "header_rows": table["header_rows"],
        "columns": column_keys(table),
    }
    caption = _caption_of(job, block)
    if caption is not None:
        head["name"], head["caption"] = caption
    return head


def _one(args: argparse.Namespace, block_id: str, cursor: tuple[int, int] | None) -> Payload:
    job = open_job(args.job)
    manifest = job.manifest()
    index, block, table = _find(job, block_id)
    total = table["rows"]
    start = 0
    if cursor is not None:
        at, start = cursor
        if at != index:
            raise CliError(
                f"cursor {format_cursor(at, start)} points into another block, not into "
                f"table {block_id}",
                help=[f"Use the value of `next` from the previous `{BIN} table` output"],
                code=2,
            )
        if start >= total:
            raise CliError(
                f"cursor {format_cursor(at, start)} points past the {total} rows of its table",
                help=[f"Use the value of `next` from the previous `{BIN} table` output"],
                code=2,
            )
    rows = _rows_of(table)
    head = _head(job, manifest, block, table)
    head["source"] = str(job.path("blocks").absolute())

    def build(shown: int) -> tuple[dict[str, Any], list[str]]:
        end = start + shown
        following = format_cursor(index, end) if end < total else None
        data = {**head, "count": f"{shown} of {total} total", "truncated": following is not None}
        if following is not None:
            data["next"] = following
        data["cells"] = [
            {
                "row": c["row"] + 1,
                "col": c["col"] + 1,
                "span": c["span"],
                **cell_box_fields(block, c["bbox"]),
                "text": c["text"],
            }
            for r in range(start, end)
            for c in rows[r]
        ]
        return data, _help(job, args, block, following)

    def fits(shown: int) -> bool:
        data, help_lines = build(shown)
        return est_tokens(document(data, help_lines) + "\n") <= args.max_tokens

    shown = total - start
    if not fits(shown):
        low, high = 1, shown - 1  # leading whole rows that fit; at least one is shown
        while low < high:
            mid = (low + high + 1) // 2
            if fits(mid):
                low = mid
            else:
                high = mid - 1
        shown = low
    data, help_lines = build(shown)
    return Payload(data=data, help=help_lines)


# --- one table as a CSV file ---------------------------------------------------------------------


def _csv(args: argparse.Namespace, block_id: str) -> Payload:
    job = open_job(args.job)
    manifest = job.manifest()
    _, block, table = _find(job, block_id)
    content, guarded = csv_bytes(table, guard=not args.raw)
    target = Path(args.csv).expanduser().absolute()
    if target.is_dir():
        raise CliError(
            f"{target} is a folder, not a file",
            help=[f"Run `{BIN} table {job.id} {block['id']} --csv <file>.csv` to name a file"],
        )
    try:
        changed = write_if_changed(target, content)
    except OSError as error:
        raise CliError(
            f"cannot write {target}: {error.strerror or error}",
            help=[f"Run `{BIN} table {job.id} {block['id']} --csv <file>` with a writable folder"],
        ) from error
    data = _head(job, manifest, block, table)
    data["csv"] = str(target)
    data["status"] = "written" if changed else "already up to date"
    data["records"] = table["rows"]
    data["fields"] = table["rows"] * table["cols"]
    data["guarded"] = guarded
    data["source"] = str(job.path("blocks").absolute())
    help_lines: list[str] = []
    if guarded > 0:
        again = command_line(["table", job.id, block["id"], "--csv", args.csv, "--raw"])
        help_lines.append(f"Run `{again}` to write the {guarded} guarded cells as stored")
    help_lines += [
        f"Run `{BIN} table {job.id} {block['id']}` to read the cells with their boxes",
        f"Run `{BIN} page {job.id} --page {block['page']}` to read its page",
        f"Run `{BIN} table {job.id}` to list the tables",
    ]
    return Payload(data=data, help=help_lines)


def _help(job: Job, args: argparse.Namespace, block: Block, following: str | None) -> list[str]:
    lines: list[str] = []
    if following is not None:
        argv = ["table", job.id, block["id"], "--cursor", following]
        if args.max_tokens != DEFAULT_MAX_TOKENS:
            argv += ["--max-tokens", str(args.max_tokens)]
        lines.append(f"Run `{command_line(argv)}` to continue this table")
    lines.append(f"Run `{BIN} page {job.id} --page {block['page']}` to read its page")
    lines.append(f"Run `{BIN} table {job.id}` to list the tables")
    return lines
