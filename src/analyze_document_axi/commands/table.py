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
from analyze_document_axi.table_chain import (
    Part,
    chain_fields,
    chain_parts,
    logical_rows,
    pages_text,
    part_short,
)
from analyze_document_axi.table_csv import csv_bytes, grid_csv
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
  {BIN} table 3f2a9c01 b4e1c0a97d21 --chain
  {BIN} table 3f2a9c01 b4e1c0a97d21 --csv results.csv
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Without a block id: list the tables in document order. With the full block id of a "
        "table: its cells, one row per header or data row, each with row, column, box and text. "
        "With --csv FILE: that table written as a CSV file instead. A table that continues over "
        "page breaks is stored as one table per page: its output names the part, and --chain "
        "reads all parts as one table (with --csv: as one file)."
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
        "--chain",
        action="store_true",
        help=(
            "read all parts of a table that continues over pages as one table, "
            "whichever part the id names; with --csv: write them as one file"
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
        if args.chain:
            raise CliError(
                "--chain needs a table block id",
                help=[f"Run `{BIN} table {args.job}` to list the tables and their ids"],
                code=2,
            )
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
    return _read(args, block_id, cursor, args.chain)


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
    with_parts = any("chain" in t for _, t in found)
    data["tables"] = [
        {
            "id": b["id"],
            "page": b["page"],
            "rows": t["rows"],
            "cols": t["cols"],
            **({"part": part_short(t)} if with_parts else {}),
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


def _read(
    args: argparse.Namespace, block_id: str, cursor: tuple[int, int] | None, chain: bool
) -> Payload:
    """The cells of one table, or with `chain` of all parts of its chain, as whole rows."""
    job = open_job(args.job)
    manifest = job.manifest()
    index, block, table = _find(job, block_id)
    parts = chain_parts(job.blocks(), block) if chain else [Part(index, block, table)]
    first = parts[0]
    flat = [(n, r) for n, p in enumerate(parts) for r in range(p.table["rows"])]  # (part, row)
    total, start = len(flat), 0
    if cursor is not None:
        at, row = cursor
        n = next((n for n, p in enumerate(parts) if p.index == at), len(parts))
        if n == len(parts) or row >= parts[n].table["rows"]:
            raise CliError(
                f"cursor {format_cursor(at, row)} does not point at a row of "
                f"{'the chain of ' if chain else ''}table {first.block['id']}",
                help=[f"Use the value of `next` from the previous `{BIN} table` output"],
                code=2,
            )
        start = flat.index((n, row))
    rows = [_rows_of(p.table) for p in parts]
    head = _head(job, manifest, first.block, first.table)
    chain_n = 0
    if chain:
        labels = {p["page"]: p["label"] for p in job.pages()}
        for key in ("page", "label", "bbox", "cfi", "size"):
            head.pop(key, None)
        head = {
            **{k: v for k, v in head.items() if k in ("job", "file", "table")},
            "pages": pages_text(parts),
            "parts": [
                {
                    "part": n + 1,
                    "id": p.block["id"],
                    "page": p.block["page"],
                    "label": block_label(p.block, labels),
                    "rows": p.table["rows"],
                    "header_rows": p.table["header_rows"],
                    "split_row": p.table.get("chain", {}).get("split_row", False),
                }
                for n, p in enumerate(parts)
            ],
            "size": f"{total}x{first.table['cols']}",
            **{k: v for k, v in head.items() if k not in ("job", "file", "table")},
        }
    elif "chain" in table:
        head.update(chain_fields(table))
        chain_n = len(chain_parts(job.blocks(), block))
    head["source"] = str(job.path("blocks").absolute())

    def build(shown: int) -> tuple[dict[str, Any], list[str]]:
        end = start + shown
        following = format_cursor(parts[flat[end][0]].index, flat[end][1]) if end < total else None
        data = {**head, "count": f"{shown} of {total} total", "truncated": following is not None}
        if following is not None:
            data["next"] = following
        data["cells"] = [
            {
                **({"part": n + 1} if chain else {}),
                "row": c["row"] + 1,
                "col": c["col"] + 1,
                "span": c["span"],
                **cell_box_fields(parts[n].block, c["bbox"]),
                "text": c["text"],
            }
            for n, r in flat[start:end]
            for c in rows[n][r]
        ]
        return data, _help(job, args, first.block, following, chain_n, chain)

    def fits(shown: int) -> bool:
        data, help_lines = build(shown)
        return est_tokens(document(data, help_lines) + "\n") <= args.max_tokens

    shown = total - start
    if shown > 1 and not fits(shown):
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
    guard = not args.raw
    parts = chain_parts(job.blocks(), block)
    data: dict[str, Any]
    joined = dropped = 0
    if args.chain:
        block, table = parts[0].block, parts[0].table  # the first part names the file
        grid, joined, dropped = logical_rows([p.table for p in parts])
        content, guarded = grid_csv(grid, guard=guard)
        data = _head(job, manifest, block, table)
        data["size"] = f"{len(grid)}x{table['cols']}"
        records, fields = len(grid), len(grid) * table["cols"]
    else:
        content, guarded = csv_bytes(table, guard=guard)
        data = _head(job, manifest, block, table)
        records, fields = table["rows"], table["rows"] * table["cols"]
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
    data["csv"] = str(target)
    data["status"] = "written" if changed else "already up to date"
    data["records"], data["fields"] = records, fields
    if args.chain:
        data["parts"], data["joined_rows"], data["dropped_header_rows"] = (
            len(parts),
            joined,
            dropped,
        )
    data["guarded"] = guarded
    data["source"] = str(job.path("blocks").absolute())
    flag = ["--chain"] if args.chain else []
    help_lines: list[str] = []
    if guarded > 0:
        again = command_line(["table", job.id, block["id"], "--csv", args.csv, "--raw", *flag])
        help_lines.append(f"Run `{again}` to write the {guarded} guarded cells as stored")
    on_chain = "chain" in table and not args.chain
    if on_chain:
        help_lines.append(_chain_line(job, block, len(parts)))
    cells_line = command_line(["table", job.id, block["id"], *flag])
    help_lines += [
        f"Run `{cells_line}` to read the cells with their boxes",
        f"Run `{BIN} page {job.id} --page {block['page']}` to read its page",
    ]
    if not on_chain:  # the chain line takes the place of the list line
        help_lines.append(f"Run `{BIN} table {job.id}` to list the tables")
    return Payload(data=data, help=help_lines)


def _chain_line(job: Job, block: Block, parts: int) -> str:
    return (
        f"Run `{BIN} table {job.id} {block['id']} --chain` to read all {parts} parts as one table"
    )


def _help(
    job: Job,
    args: argparse.Namespace,
    block: Block,
    following: str | None,
    parts: int = 0,
    chain: bool = False,
) -> list[str]:
    lines: list[str] = []
    if following is not None:
        argv = [
            "table",
            job.id,
            block["id"],
            *(["--chain"] if chain else []),
            "--cursor",
            following,
        ]
        if args.max_tokens != DEFAULT_MAX_TOKENS:
            argv += ["--max-tokens", str(args.max_tokens)]
        lines.append(f"Run `{command_line(argv)}` to continue this table")
    if parts > 0:
        lines.append(_chain_line(job, block, parts))
    lines.append(f"Run `{BIN} page {job.id} --page {block['page']}` to read its page")
    lines.append(f"Run `{BIN} table {job.id}` to list the tables")
    return lines
