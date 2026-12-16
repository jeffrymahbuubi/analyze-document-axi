"""Build the export pack of a job in memory: `index.md`, the parts and the manifest fields.

Pure: it reads the job's stored artifacts and returns text; `pack.files.write_pack` writes it and
adds the job id and the hash of every file to the manifest. Nothing here holds a date or a path,
so the same job and cap give the same bytes in any folder. Imports `contracts`, `store`,
`pack.parts` and `_version` only.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from analyze_document_axi._version import __version__
from analyze_document_axi.contracts import (
    Block,
    CliError,
    RedactionInfo,
    Section,
    doc_info,
    est_tokens,
    source_format,
)
from analyze_document_axi.output import BIN
from analyze_document_axi.pack.parts import Part, plan_parts
from analyze_document_axi.store import Job

MIN_PART_TOKENS, DEFAULT_PART_TOKENS, MAX_PART_TOKENS = 2000, 8000, 20000
INDEX = "index.md"
_MIN_NUMBER_WIDTH = 3


@dataclass(frozen=True)
class _Scope:
    """One section of a job as a pack scope (rules X1 to X4)."""

    section: Section
    path: str  # titles of the sections above it, ` > `-joined; empty at level 1
    last_page: int
    blocks: list[Block]  # the blocks of the span
    sections: list[Section]  # the section and its subsections, rebased onto `blocks`
    links_out: int


def build_pack(
    job: Job, *, max_part_tokens: int, section: str | None = None
) -> tuple[dict[str, str], dict[str, Any]]:
    """The pack files by path, and the manifest fields from `tool_version` to `parts`.

    With `section` (an id from `toc`) the pack holds that section and its subsections only.
    """
    manifest = job.manifest()
    blocks = job.blocks()
    sections = job.sections()
    scope = None if section is None else _scope(job, blocks, sections, section)
    if scope is not None:
        blocks, sections = scope.blocks, scope.sections
    source = str(manifest["source"]["name"])
    name = source if scope is None else f"{source}, section {scope.section['id']}"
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
        page_count=int(doc_info(manifest)["page_count"]),
        epub=source_format(manifest) == "epub",
        toc_source=str(manifest["toc_source"]),
        tables=sum(1 for b in body if b["kind"] == "table"),
        figures=[b for b in body if b["kind"] == "figure"],
        hidden=hidden,
        blocks=blocks,
        sections=sections,
        parts=parts,
        paths=paths,
        part_tokens=part_tokens,
        max_tokens=max_part_tokens,
        redaction=manifest.get("redaction"),
        scope=scope,
    )
    pack = {INDEX: index, **files}
    fields: dict[str, Any] = {
        "tool_version": __version__,
        "extract_schema": manifest["extract_schema"],
        "source": {
            "name": source,
            "sha256": manifest["source"]["sha256"],
            "pages": doc_info(manifest)["page_count"],
        },
        **({} if scope is None else {"section": _section_entry(scope)}),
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
    epub: bool,
    toc_source: str,
    tables: int,
    figures: Sequence[Block],
    hidden: int,
    blocks: Sequence[Block],
    sections: Sequence[Section],
    parts: Sequence[Part],
    paths: dict[int, str],
    part_tokens: dict[str, int],
    max_tokens: int,
    redaction: RedactionInfo | None = None,
    scope: _Scope | None = None,
) -> str:
    """The text of `index.md`, with the section table cut to fit `max_tokens`."""
    captioned = sum(1 for b in figures if (b.get("figure") or {}).get("caption") is not None)
    head = [
        f"# Source pack: {name}",
        "",
        f"- Job: {job_id}",
        *_section_lines(scope),
        *(_epub_source(page_count) if epub else [f"- Pages: {page_count}"]),
        f"- Sections: {len(sections)} ({toc_source})",
        f"- Tables: {tables}",
        f"- Figures: {len(figures)} ({captioned} with a caption)",
        *([] if epub else [_note_counts(blocks)]),
        f"- Parts: {len(parts)}",
        f"- Tokens: {sum(part_tokens.values())} in the parts",
        f"- Left out: {hidden} running header and footer blocks",
        *_links_out_lines(scope),
        *_redacted_copy(redaction),
        "- Cite a block as `[p<page> <block id>]` and a table cell as "
        "`[p<page> <block id> r<row>c<col>]`; keep the citations in your notes.",
        *_how_to_check(job_id, epub),
        f"- Find words: `{BIN} search {job_id} <term>`.",
        *_what_the_text_is(epub, job_id),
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
    top = 1 if scope is None else scope.section["level"]  # the top level is always kept
    for depth in range(deepest, top - 1, -1):
        text = _with_sections(head, rows, sections, depth, job_id)
        if depth <= top or est_tokens(text) <= max_tokens:
            return text
    return _with_sections(head, rows, sections, top, job_id)  # unreachable, for the type checker


def _epub_source(page_count: int) -> list[str]:
    """The `index.md` lines that say what a citation's `p<n>` is in an EPUB."""
    return [
        f"- Source: EPUB with {page_count} content documents; `p<n>` in a citation is the n-th "
        "content document in reading order, not a printed page.",
    ]


def _how_to_check(job_id: str, epub: bool) -> list[str]:
    last = (
        f"`{BIN} figure {job_id} <block id> --image` copies a figure's image file."
        if epub
        else f"`{BIN} figure {job_id} <block id> --image` renders a figure as a PNG."
    )
    return [
        f"- Check a citation: `{BIN} page {job_id} --page <page>` shows the page, "
        f"`{BIN} table {job_id} <block id>` shows a table with its cells, " + last
    ]


def _note_counts(blocks: Sequence[Block]) -> str:
    """The `Footnotes` line of a PDF job's `index.md`: blocks outside headers and footers."""
    body = [b for b in blocks if not b["furniture"]]
    footnotes = sum(1 for b in body if b["kind"] == "footnote")
    entries = sum(len(b["reference"]["starts"]) for b in body if "reference" in b)
    return f"- Footnotes: {footnotes}, reference entries: {entries}"


def _what_the_text_is(epub: bool, job_id: str) -> list[str]:
    if epub:
        return [
            "- The text is the text of the EPUB's markup, one block per heading, paragraph, list "
            "item or code block, unchanged except that white space runs become one space; code "
            "keeps its characters. A `<!-- printed page <label> -->` line marks where a printed "
            "page starts, when the EPUB has page breaks.",
            "- A `figure` line gives a figure's image file and caption only; the picture is not "
            "described. Copy the image file with `figure --image` and look at it before you "
            "describe it.",
        ]
    return [
        "- The text is the PDF's text layer, one line per printed row, unchanged: words split at "
        "a line end keep their hyphen; code marked `whitespace rebuilt` has its indentation "
        "rebuilt from positions.",
        "- A `figure` line gives a figure's place, size and caption only; the picture is not "
        "described. Look at the rendered PNG before you describe it.",
        "- A footnote number or sign stands bare inside the text (`tokens.1`); "
        "`note 1 [p<page> <block id>]` on the citation line names its footnote block. "
        "`reference <n>` on a citation line marks entry n of a reference list; "
        f"`{BIN} reference {job_id} <citation>` finds the entry behind `[12]` or "
        "`(Author, 2020)`.",
    ]


def _redacted_copy(redaction: RedactionInfo | None) -> list[str]:
    """The `Redacted copy` line of a redacted job's pack; nothing for any other job."""
    if redaction is None:
        return []
    return [
        "- Redacted copy: sensitive values are replaced by placeholders such as <PERSON_1>; "
        "the same placeholder is the same value. "
        f"Detectors: {'+'.join(redaction['detectors'])}. "
        f"Not checked: {'; '.join(redaction['not_checked'])}."
    ]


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
        last = _last_page(s, blocks, last_body)
        title = " ".join(s["title"].split()).replace("|", "\\|")
        rows.append(
            f"| {s['id']} | {s['level']} | {title} | {_span(s['page'], last)} | "
            f"{part_of.get(s['id'], '-')} |"
        )
    return rows


def _last_page(section: Section, blocks: Sequence[Block], last_body: Sequence[int]) -> int:
    """The page of the last body block of the section's span, at least the section's page."""
    index = last_body[min(section["end"], len(blocks))]
    return (
        max(section["page"], blocks[index]["page"])
        if index >= section["start"]
        else section["page"]
    )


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


# --- one section (X1 to X5) ----------------------------------------------------------------------


def _scope(job: Job, blocks: list[Block], sections: list[Section], wanted: str) -> _Scope:
    """X1, X2 and X4: find the section and cut its span out of the job."""
    key = wanted.strip().lower()
    found = next((s for s in sections if s["id"].lower() == key), None)
    if found is None:
        known = f"{len(sections)} sections" if sections else "no sections"
        raise CliError(
            f"no section {wanted} in job {job.id} ({known})",
            help=[f"Run `{BIN} toc {job.id}` to list the section ids"],
        )
    members = {found["id"]}
    grew = True
    while grew:  # the section and every section whose parent chain reaches it
        grew = False
        for s in sections:
            if s["parent"] in members and s["id"] not in members:
                members.add(s["id"])
                grew = True
    base = found["start"]
    span = blocks[base : found["end"]]
    rebased: list[Section] = [
        {**s, "start": s["start"] - base, "end": s["end"] - base}
        for s in sections
        if s["id"] in members
    ]
    by_id = {s["id"]: s for s in sections}
    above: list[str] = []
    seen = {found["id"]}
    parent = found["parent"]
    while parent is not None and parent in by_id and parent not in seen:
        seen.add(parent)
        above.append(" ".join(by_id[parent]["title"].split()))
        parent = by_id[parent]["parent"]
    last = _last_page(rebased[0], span, _last_body_before(span))
    return _Scope(found, " > ".join(reversed(above)), last, span, rebased, _links_out(span))


def _links_out(span: Sequence[Block]) -> int:
    """X4: note, figure and caption citations of the body that name a block outside `span`."""
    inside = {b["id"] for b in span}
    count = 0
    for block in span:
        if block["furniture"]:
            continue
        count += sum(1 for link in block.get("notes", []) if link["target"] not in inside)
        figure = block.get("figure")
        if block["kind"] == "figure" and figure is not None:
            count += figure["caption"] is not None and figure["caption"] not in inside
        caption = block.get("caption")
        if block["kind"] == "caption" and caption is not None:
            count += caption["target"] is not None and caption["target"] not in inside
    return count


def _section_entry(scope: _Scope) -> dict[str, Any]:
    """X5: the `section` entry of the manifest."""
    section = scope.section
    return {
        "id": section["id"],
        "title": section["title"],
        "level": section["level"],
        "pages": [section["page"], scope.last_page],
    }


def _section_lines(scope: _Scope | None) -> list[str]:
    """X3: the `Section` line of a section pack's `index.md`."""
    if scope is None:
        return []
    s = scope.section
    where = f", in {scope.path}" if scope.path else ""
    return [
        f"- Section: {s['id']} {' '.join(s['title'].split())} "
        f"(level {s['level']}, pages {_span(s['page'], scope.last_page)}{where}); "
        "this pack holds this section and its subsections only, not the whole document."
    ]


def _links_out_lines(scope: _Scope | None) -> list[str]:
    """X3: the `Links out` line, after `Left out`."""
    if scope is None:
        return []
    return [
        f"- Links out of this section: {scope.links_out}; a note, figure or caption citation "
        "that names a block outside this section is read with the page command."
    ]
