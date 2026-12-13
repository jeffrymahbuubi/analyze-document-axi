"""`export <job> --out DIR`: write the document as a Markdown pack with a citation per block."""

import argparse
import re
from pathlib import Path
from typing import Any

from analyze_document_axi.contracts import CliError, Payload
from analyze_document_axi.output import BIN
from analyze_document_axi.pack.build import (
    DEFAULT_PART_TOKENS,
    MAX_PART_TOKENS,
    MIN_PART_TOKENS,
    build_pack,
)
from analyze_document_axi.pack.files import write_pack
from analyze_document_axi.store import open_job

SUMMARY = "Write an indexed document as a Markdown pack with a citation per block"

_EXAMPLES = f"""\
examples:
  {BIN} export 3f2a9c01 --out notes-src
  {BIN} export 3f2a9c01 --out notes-src --max-part-tokens 4000
  {BIN} export 3f2a9c01 --out notes-src --force
"""


def _part_tokens(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = MIN_PART_TOKENS - 1
    if not MIN_PART_TOKENS <= value <= MAX_PART_TOKENS:
        raise argparse.ArgumentTypeError(
            f"must be an integer from {MIN_PART_TOKENS} to {MAX_PART_TOKENS}, got {text!r}"
        )
    return value


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Write index.md, parts/NNN.md and manifest.json: the text of every block with a citation "
        "before it, for notes or an Agent Skill that you write yourself."
    )
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument("--out", required=True, metavar="DIR", help="folder to write the pack into")
    parser.add_argument(
        "--max-part-tokens",
        type=_part_tokens,
        default=DEFAULT_PART_TOKENS,
        metavar="N",
        help=f"largest part in tokens, {MIN_PART_TOKENS}-{MAX_PART_TOKENS}",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="write into a folder that holds other files, another job's pack or edited pack files",
    )


def _refusal_with_cap(error: CliError, cap: int) -> CliError:
    """A refusal whose `--force` command also carries a cap that is not the default."""
    if cap == DEFAULT_PART_TOKENS:
        return error
    help_lines = [
        re.sub(r" --force`", f" --max-part-tokens {cap} --force`", line) for line in error.help
    ]
    return CliError(error.message, help=help_lines, code=error.code)


def run(args: argparse.Namespace) -> Payload:
    job = open_job(args.job)
    cap: int = args.max_part_tokens
    files, fields = build_pack(job, max_part_tokens=cap)
    out = Path(args.out).expanduser().resolve()
    try:
        written = write_pack(out, job.id, files, fields, force=args.force)
    except CliError as exc:
        raise _refusal_with_cap(exc, cap) from exc
    counts = fields["counts"]
    unchanged = not written.written and not written.removed
    data: dict[str, Any] = {
        "job": job.id,
        "file": fields["source"]["name"],
        "out": str(out),
        "status": "already up to date" if unchanged else "written",
        "parts": counts["parts"],
        "written": len(written.written),
        "removed": len(written.removed),
        "tokens": counts["tokens"],
        "largest_part": counts["largest_part"],
        "blocks": counts["blocks"],
        "tables": counts["tables"],
        "citations": counts["citations"],
        "hidden_furniture": counts["hidden_furniture"],
    }
    return Payload(
        data=data,
        help=[
            f"Read {_typed_index(args.out)} first: it lists the parts and the sections",
            f"Run `{BIN} search {job.id} <term>` to find a place in the document",
            f"Run `{BIN} toc {job.id}` for the full section list",
        ],
    )


def _typed_index(out: str) -> str:
    """`index.md` under `--out` as typed (relative stays relative), with forward slashes."""
    base = out.replace("\\", "/").rstrip("/")
    return f"{base}/index.md" if base else "index.md"
