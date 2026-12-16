"""`index <file>`: extract a born-digital PDF or an EPUB once into the store, print a summary."""

import argparse
import sys
from pathlib import Path
from time import perf_counter
from typing import Any

from analyze_document_axi.contracts import Payload, doc_info, source_format
from analyze_document_axi.output import BIN
from analyze_document_axi.pipeline import index_pdf

SUMMARY = "Index a born-digital PDF or an EPUB into the store (once per file content)"

_EXAMPLES = f"""\
examples:
  {BIN} index book.pdf
  {BIN} index book.pdf --force
  {BIN} index book.epub
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Read a PDF's text layer or an EPUB's markup into the store: pages, labels, blocks, code "
        "whitespace and the section tree. The format is read from the file's content. "
        "No model, no GPU, no network. A file already indexed is reused."
    )
    parser.add_argument("file", type=Path, help="path of the PDF or EPUB to index")
    parser.add_argument(
        "--force",
        action="store_true",
        help="extract again even when a finished job of the current schema exists",
    )


def _progress(done: int, total: int) -> None:
    print(f"indexing: page {done}/{total}", file=sys.stderr, flush=True)


def run(args: argparse.Namespace) -> Payload:
    started = perf_counter()
    job, manifest, reused = index_pdf(args.file, force=args.force, progress=_progress)
    counts = manifest["counts"]
    is_epub = source_format(manifest) == "epub"
    data: dict[str, Any] = {"job": job.id, "file": manifest["source"]["name"]}
    if is_epub:
        data["format"] = "epub"
    data |= {
        "pages": doc_info(manifest)["page_count"],
        "pages_without_text": counts["pages_without_text"],
        "blocks": counts["blocks"],
        "code_blocks": counts["code_blocks"],
        "table_blocks": counts["table_blocks"],
        "figure_blocks": counts["figure_blocks"],
        "caption_blocks": counts["caption_blocks"],
        "footnote_blocks": counts.get("footnote_blocks", 0),  # an EPUB job counts neither
        "reference_entries": counts.get("reference_entries", 0),
        "furniture_blocks": counts["furniture_blocks"],
        "sections": counts["sections"],
        "toc_source": manifest["toc_source"],
    }
    if is_epub:
        data["page_labels"] = counts["page_labels"]
        data["hidden_elements"] = counts["hidden_elements"]
        data["remote_resources"] = counts["remote_resources"]
    data |= {
        "reused": reused,
        "seconds": round(perf_counter() - started, 2),
        "store": str(job.dir),
    }
    help_lines = [
        f"Run `{BIN} toc {job.id}` to see the table of contents",
        f"Run `{BIN} page {job.id} --page 1` to read the first page",
    ]
    if counts["table_blocks"]:
        help_lines.append(f"Run `{BIN} table {job.id}` to list the tables")
    if counts["figure_blocks"]:
        help_lines.append(f"Run `{BIN} figure {job.id}` to list the figures")
    if reused:
        kind = "file" if is_epub else "pdf"
        help_lines.append(f"Run `{BIN} index <{kind}> --force` to extract it again")
    return Payload(data=data, help=help_lines)
