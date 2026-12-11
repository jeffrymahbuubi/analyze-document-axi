"""Build the export pack of a job in memory: `index.md`, the parts and the manifest fields.

Pure: it reads the job's stored artifacts and returns text; `pack.files.write_pack` writes it and
adds the job id and the hash of every file to the manifest. Nothing here holds a date or a path,
so the same job and cap give the same bytes in any folder. Imports `contracts`, `store`,
`pack.parts` and `_version` only.
"""

from collections.abc import Sequence
from typing import Any

from analyze_document_axi._version import __version__
from analyze_document_axi.contracts import Block, Section, est_tokens
from analyze_document_axi.output import BIN
from analyze_document_axi.pack.parts import Part, plan_parts
from analyze_document_axi.store import Job

MIN_PART_TOKENS, DEFAULT_PART_TOKENS, MAX_PART_TOKENS = 2000, 8000, 20000
INDEX = "index.md"
_MIN_NUMBER_WIDTH = 3


def build_pack(job: Job, *, max_part_tokens: int) -> tuple[dict[str, str], dict[str, Any]]:
    """The pack files by path, and the manifest fields from `tool_version` to `parts`."""
    manifest = job.manifest()
    blocks = job.blocks()
    sections = job.sections()
    name = str(manifest["source"]["name"])
    parts = plan_parts(
        blocks, sections, job.pages(), job_id=job.id, name=name, max_tokens=max_part_tokens
    )
    width = max(_MIN_NUMBER_WIDTH, len(str(len(parts))))
    paths = {part.number: f"parts/{part.number:0{width}d}.md" for part in parts}
    files = {paths[part.number]: part.text for part in parts}

    body = [b for b in blocks if not b["furniture"]]
    hidden = len(blocks) - len(body)
    part_tokens = {paths[part.number]: est_tokens(part.text) for part in parts}
    index = _index(
        job.id,
        name,
        page_count=int(manifest["pdf"]["page_count"]),
        toc_source=str(manifest["toc_source"]),
        tables=sum(1 for b in body if b["kind"] == "table"),
        hidden=hidden,
        blocks=blocks,
        sections=sections,
        parts=parts,
        paths=paths,
        part_tokens=part_tokens,
        max_tokens=max_part_tokens,
    )
    pack = {INDEX: index, **files}
    fields: dict[str, Any] = {
        "tool_version": __version__,
        "extract_schema": manifest["extract_schema"],
        "source": {
            "name": name,
            "sha256": manifest["source"]["sha256"],
            "pages": manifest["pdf"]["page_count"],
        },
        "max_part_tokens": max_part_tokens,
        "counts": {
            "parts": len(parts),
            "blocks": sum(part.blocks for part in parts),
            "tables": sum(1 for b in body if b["kind"] == "table"),
            "citations": sum(part.citations for part in parts),
            "hidden_furniture": hidden,
            "tokens": sum(est_tokens(text) for text in pack.values()),
            "largest_part": max(part_tokens.values(), default=0),
        },
        "parts": [
            {
                "file": paths[part.number],
                "pages": [part.first_page, part.last_page],
                "sections": list(part.sections),
                "blocks": part.blocks,
                "tokens": part_tokens[paths[part.number]],
            }
            for part in parts
        ],
    }
    return pack, fields


# --- index.md ------------------------------------------------------------------------------------


def _index(
    job_id: str,
    name: str,
    *,
    page_count: int,
    toc_source: str,
    tables: int,
    hidden: int,
    blocks: Sequence[Block],
    sections: Sequence[Section],
    parts: Sequence[Part],
    paths: dict[int, str],
    part_tokens: dict[str, int],
    max_tokens: int,
) -> str:
    """The text of `index.md`, with the section table cut to fit `max_tokens`."""
    head = [
        f"# Source pack: {name}",
        "",
        f"- Job: {job_id}",
        f"- Pages: {page_count}",
        f"- Sections: {len(sections)} ({toc_source})",
        f"- Tables: {tables}",
        f"- Parts: {len(parts)}",
        f"- Tokens: {sum(part_tokens.values())} in the parts",
        f"- Left out: {hidden} running header and footer blocks",
        "- Cite a block as `[p<page> <block id>]` and a table cell as "
        "`[p<page> <block id> r<row>c<col>]`; keep the citations in your notes.",
        f"- Check a citation: `{BIN} page {job_id} --page <page>` shows the page, "
        f"`{BIN} table {job_id} <block id>` shows a table with its cells.",
        f"- Find words: `{BIN} search {job_id} <term>`.",
        "- The text is the PDF's text layer, one line per printed row, unchanged: words split at "
        "a line end keep their hyphen; code marked `whitespace rebuilt` has its indentation "
        "rebuilt from positions.",
        "- Leave the names and personal details of private people out of your notes.",
        "",
        "## Parts",
        "",
        "| part | pages | sections | tokens |",
        "|---|---|---|---|",
    ]
    for part in parts:
        file = paths[part.number]
        head.append(
            f"| {file} | {_span(part.first_page, part.last_page)} | "
            f"{_section_span(part.sections)} | {part_tokens[file]} |"
        )
    if not parts:
        head.append("| - | - | - | 0 |")
    head += ["", "## Sections", ""]

    rows = _section_rows(blocks, sections, parts, paths)
    deepest = max((s["level"] for s in sections), default=1)
    for depth in range(deepest, 0, -1):
        text = _with_sections(head, rows, sections, depth, job_id)
        if depth == 1 or est_tokens(text) <= max_tokens:  # level 1 is always kept
            return text
    return _with_sections(head, rows, sections, 1, job_id)  # unreachable, for the type checker


def _with_sections(
    head: Sequence[str],
    rows: Sequence[str],
    sections: Sequence[Section],
    depth: int,
    job_id: str,
) -> str:
    lines = [*head, "| id | level | title | pages | part |", "|---|---|---|---|---|"]
    lines += [row for row, s in zip(rows, sections, strict=True) if s["level"] <= depth]
    if not sections:
        lines.append("| - | - | no sections in this document | - | - |")
    left_out = sum(1 for s in sections if s["level"] > depth)
    if left_out:
        lines += [
            "",
            f"Sections below level {depth} are left out ({left_out}); "
            f"run `{BIN} toc {job_id}` for all.",
        ]
    return "\n".join(lines) + "\n"


def _section_rows(
    blocks: Sequence[Block],
    sections: Sequence[Section],
    parts: Sequence[Part],
    paths: dict[int, str],
) -> list[str]:
    """One table row per section: id, level, title, pages and the part with its heading line."""
    part_of = {sid: paths[part.number] for part in parts for sid in part.sections}
    last_body = _last_body_before(blocks)
    rows: list[str] = []
    for s in sections:
        index = last_body[min(s["end"], len(blocks))]
        last = max(s["page"], blocks[index]["page"]) if index >= s["start"] else s["page"]
        title = " ".join(s["title"].split()).replace("|", "\\|")
        rows.append(
            f"| {s['id']} | {s['level']} | {title} | {_span(s['page'], last)} | "
            f"{part_of.get(s['id'], '-')} |"
        )
    return rows


def _last_body_before(blocks: Sequence[Block]) -> list[int]:
    """`result[i]` = index of the last block below `i` without a header or footer mark, else -1."""
    result = [-1] * (len(blocks) + 1)
    for index, block in enumerate(blocks):
        result[index + 1] = result[index] if block["furniture"] else index
    return result


def _span(first: int, last: int) -> str:
    return str(first) if first == last else f"{first}-{last}"


def _section_span(ids: Sequence[str]) -> str:
    if not ids:
        return "-"
    return ids[0] if len(ids) == 1 else f"{ids[0]}-{ids[-1]}"
