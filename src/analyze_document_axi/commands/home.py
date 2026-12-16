"""Home view: executable, store and the newest indexed documents."""

import argparse
import shutil
import sys
from pathlib import Path
from typing import Any

from analyze_document_axi.contracts import Payload, doc_info
from analyze_document_axi.output import BIN
from analyze_document_axi.store import home_dir, list_jobs

SUMMARY = "Show the home view: store location and the newest indexed documents"
DESCRIPTION = (
    "Index a PDF or EPUB once, then look up its sections, pages, tables and figures, search it,"
    " export a cited Markdown pack and write a redacted copy."
)
HOME_LIMIT = 20

_EXAMPLES = f"""\
examples:
  {BIN}
  {BIN} home --offset 20
  {BIN} home --quiet-empty
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = "Show the executable, the store and the newest indexed documents."
    parser.add_argument(
        "--limit",
        type=_non_negative,
        default=HOME_LIMIT,
        metavar="N",
        help="documents to list",
    )
    parser.add_argument(
        "--offset",
        type=_non_negative,
        default=0,
        metavar="N",
        help="documents to skip",
    )
    parser.add_argument(
        "--quiet-empty",
        action="store_true",
        help="print nothing when no document is indexed (for the session hook)",
    )


def _non_negative(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = -1
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be an integer of 0 or more, got {text!r}")
    return value


def _collapse_home(path: str) -> str:
    try:
        rest = Path(path).relative_to(Path.home())
    except ValueError:
        return path
    return str(Path("~") / rest)


def run(args: argparse.Namespace) -> Payload:
    limit: int = args.limit
    offset: int = args.offset
    jobs = list_jobs()  # reads only; an empty or missing store creates nothing
    exe = shutil.which(BIN) or str(Path(sys.argv[0]).absolute())
    data: dict[str, Any] = {
        "bin": _collapse_home(exe),
        "description": DESCRIPTION,
        "store": _collapse_home(str(home_dir())),
    }
    if not jobs and args.quiet_empty:
        return Payload(data={})
    if not jobs:
        data["message"] = "0 documents indexed"
        return Payload(data=data, help=[f"Run `{BIN} index <pdf>` to index a PDF"])

    data["jobs"] = [
        {
            "id": job["job"],
            "file": job["source"]["name"],
            "pages": doc_info(job)["page_count"],
            "toc": job["toc_source"],
            "indexed": job["created_at"][:10],
        }
        for job in jobs[offset : offset + limit]
    ]
    first = jobs[0]["job"]
    help_lines = [
        f"Run `{BIN} toc {first}` to see the newest document's table of contents",
        f"Run `{BIN} page {first} --page 1` to read its first page",
        f"Run `{BIN} search {first} <term>` to find a word, identifier or number in it",
        f"Run `{BIN} index <pdf>` to index another PDF",
    ]
    return Payload(data=data, rows_key="jobs", total=len(jobs), offset=offset, help=help_lines)
