"""Block formation (design D4): pure functions over the reader's lines, no PDF library.

Rules, applied per page to MuPDF's lines in order:
1. whitespace-only lines are dropped;
2. each MuPDF block is split into runs of lines with the same mono-ness; a non-mono run is a block;
3. adjacent mono runs merge into one code block when they overlap horizontally and the gap is at
   most `MAX_CODE_GAP` line heights; empty lines are rebuilt from the vertical steps, counted in
   the block's line pitch (the usual smallest step from one line to the next), or in line heights
   when the block shows no pitch;
4. code indentation is rebuilt from the line's x position;
5. a code block is marked "geometry" when 3 or 4 added anything or any of its lines was joined
   from several fragments with gaps rebuilt from positions (`RawLine.rebuilt`), else "text-layer";
6. `order` is the block's index on its page; `font` is the dominant line font by characters;
7. a line whose `group` is a key of `tables` is a marker for a table found by `pdf/tables.py`: it
   forms a block of its own, kind "table", with `text` = the marker's text (one row per line, cells
   split by tabs), `lines` = the rows and `table` = the mapping's value. It never merges with a
   neighbouring run, so a table between two code runs keeps them two code blocks;
8. lead lines (H1): inside a MuPDF block, 1 to `MAX_LEAD_LINES` lines that share one font key
   (font name, size rounded to 0.5 pt) and either whose first line starts with an outline label
   (`OUTLINE_LABEL`) or that read as an unnumbered primary heading (`unnumbered_head`: `REFERENCES`,
   `ACKNOWLEDGMENT`, `APPENDIX A ...`) form a block of their own when the next line has another
   key. The check holds only in the lead zone (the start of a MuPDF block, after a table marker,
   after a lead split); mono lines never split.

Rows of fragments on one baseline are joined before this module, by `pdf/rows.py`; a mixed row of
mono and other fragments arrives here as one non-mono line and stays inside its text block.
"""

import itertools
import math
import re
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from analyze_document_axi.contracts import Block, FontInfo, Table, block_id
from analyze_document_axi.pdf.reader import RawLine
from analyze_document_axi.structure.headings import unnumbered_head

MAX_CODE_GAP = 2.5  # line heights between two mono runs that still form one code block
MIN_STEP = 0.5  # line heights: a smaller step down is not a new row
MAX_PITCH = 2.0  # line heights: a block whose smallest step is larger shows no single pitch
PITCH_BAND = 1.5  # steps up to this many times the smallest one count as one line pitch
MAX_LEAD_LINES = 3  # a heading above its paragraph: at most this many lines (rule 8)
SIZE_STEP = 0.5  # pt: font sizes compare in steps of this size
OUTLINE_LABEL = re.compile(r"^\s*(?:[IVXLCDM]+\.|[A-Z]\.|\d{1,2}\)|[a-z][:)])\s+\S")


@dataclass(frozen=True)
class _Run:
    mono: bool
    lines: tuple[RawLine, ...]
    table: Table | None = None  # set for the run of a table marker line


def form_blocks(
    page: int,
    lines: Sequence[RawLine],
    pdf_sha256: str,
    tables: Mapping[int, Table] | None = None,
) -> list[Block]:
    """Blocks of one page in order, with ids from `contracts.block_id`.

    `tables` maps the `group` of a marker line to its table (see rule 7); `None` means no tables.
    """
    kept = [line for line in lines if line.text.strip()]
    runs = _merge_code_runs(_split_runs(kept, tables or {}))
    blocks: list[Block] = []
    for order, run in enumerate(runs):
        if run.table is not None:
            text, whitespace = run.lines[0].text, None
        elif run.mono:
            text, whitespace = _code_text(run.lines)
        else:
            text, whitespace = "\n".join(line.text for line in run.lines), None
        bbox = _union(run.lines)
        blocks.append(
            {
                "id": block_id(pdf_sha256, page, order, bbox),
                "page": page,
                "order": order,
                "kind": "table" if run.table is not None else "code" if run.mono else "text",
                "bbox": bbox,
                "text": text,
                "lines": text.count("\n") + 1,
                "font": _dominant_font(run.lines),
                "furniture": None,
                "level": None,
                "section": None,
                "whitespace": whitespace,
                "table": run.table,
            }
        )
    return blocks


def _split_runs(lines: Sequence[RawLine], tables: Mapping[int, Table]) -> list[_Run]:
    """Rule 2: a new run starts when the MuPDF block or the mono-ness changes; rule 7: a marker
    line is a run of its own; rule 8: lead lines with an outline label split off."""
    runs: list[_Run] = []
    current: list[RawLine] = []
    lead_zone = True
    for line in lines:
        if line.group in tables:
            if current:
                runs.append(_Run(current[-1].mono, tuple(current)))
                current = []
            runs.append(_Run(False, (line,), tables[line.group]))
            lead_zone = True
            continue
        if current and (line.group != current[-1].group or line.mono != current[-1].mono):
            runs.append(_Run(current[-1].mono, tuple(current)))
            current = []
            lead_zone = True
        elif current and not line.mono and _font_key(line) != _font_key(current[-1]):
            if lead_zone and _is_lead(current):
                runs.append(_Run(False, tuple(current)))
                current = []
            else:
                lead_zone = False
        current.append(line)
    if current:
        runs.append(_Run(current[-1].mono, tuple(current)))
    return runs


def _font_key(line: RawLine) -> tuple[str, float]:
    return line.font, round(line.size / SIZE_STEP) * SIZE_STEP


def _is_lead(run: Sequence[RawLine]) -> bool:
    """Rule 8: 1 to `MAX_LEAD_LINES` lines of one font key that start with a label or read as an
    unnumbered primary heading."""
    if not 1 <= len(run) <= MAX_LEAD_LINES:
        return False
    key = _font_key(run[0])
    if any(_font_key(line) != key for line in run):
        return False
    if OUTLINE_LABEL.match(run[0].text):
        return True
    return unnumbered_head("\n".join(line.text for line in run)) is not None


def _merge_code_runs(runs: Sequence[_Run]) -> list[_Run]:
    """Rule 3: merge neighbouring mono runs that overlap horizontally and sit close together."""
    merged: list[_Run] = []
    for run in runs:
        if merged and merged[-1].mono and run.mono and _belong_together(merged[-1], run):
            merged[-1] = _Run(True, merged[-1].lines + run.lines)
        else:
            merged.append(run)
    return merged


def _belong_together(previous: _Run, run: _Run) -> bool:
    last, first = previous.lines[-1], run.lines[0]
    px0, _, px1, _ = _union(previous.lines)
    nx0, _, nx1, _ = _union(run.lines)
    if min(px1, nx1) <= max(px0, nx0):
        return False
    if first.bbox[1] <= last.bbox[1]:  # not below the previous line: another column or a re-start
        return False
    height = _line_height(previous.lines + run.lines)
    return first.bbox[1] - last.bbox[3] <= MAX_CODE_GAP * height


def _code_text(lines: Sequence[RawLine]) -> tuple[str, Literal["text-layer", "geometry"]]:
    """Rules 3-5: join code lines, rebuilding blank lines and indentation from geometry."""
    height = _line_height(lines)
    pitch = _line_pitch(lines, height)
    width = statistics.median((ln.bbox[2] - ln.bbox[0]) / len(ln.text) for ln in lines)
    left = min(ln.bbox[0] for ln in lines)
    rebuilt = any(line.rebuilt for line in lines)
    out: list[str] = []
    previous: RawLine | None = None
    for line in lines:
        if previous is not None:
            if pitch is not None:
                blanks = max(0, _round_half_up((line.bbox[1] - previous.bbox[1]) / pitch) - 1)
            else:
                blanks = max(0, _round_half_up((line.bbox[1] - previous.bbox[3]) / height))
            if blanks:
                rebuilt = True
                out.extend([""] * blanks)
        indent = _round_half_up((line.bbox[0] - left) / width) if width > 0 else 0
        if indent > 0:
            rebuilt = True
        out.append(" " * max(0, indent) + line.text)
        previous = line
    return "\n".join(out), "geometry" if rebuilt else "text-layer"


def _line_pitch(lines: Sequence[RawLine], height: float) -> float | None:
    """The block's line pitch: the median of its steps up to `PITCH_BAND` times the smallest one.

    A step is the distance from the top of a line to the top of the next. Steps under `MIN_STEP`
    line heights are not candidates. None when no step is a candidate or the smallest one is
    `MAX_PITCH` line heights or more: a block in which every step holds an empty line has no
    pitch of its own.
    """
    steps = [b.bbox[1] - a.bbox[1] for a, b in itertools.pairwise(lines)]
    candidates = [step for step in steps if step >= MIN_STEP * height]
    if not candidates or min(candidates) >= MAX_PITCH * height:
        return None
    smallest = min(candidates)
    return statistics.median(step for step in candidates if step <= PITCH_BAND * smallest)


def _round_half_up(value: float) -> int:
    return math.floor(value + 0.5)


def _line_height(lines: Sequence[RawLine]) -> float:
    return statistics.median(ln.bbox[3] - ln.bbox[1] for ln in lines) or 1.0


def _union(lines: Sequence[RawLine]) -> list[float]:
    """Bounding box of the lines in PDF points, rounded to 1 decimal (D3)."""
    return [
        round(min(ln.bbox[0] for ln in lines), 1),
        round(min(ln.bbox[1] for ln in lines), 1),
        round(max(ln.bbox[2] for ln in lines), 1),
        round(max(ln.bbox[3] for ln in lines), 1),
    ]


def _dominant_font(lines: Sequence[RawLine]) -> FontInfo:
    """The (name, size, bold, mono) holding the most characters; the first wins a tie."""
    weight: dict[tuple[str, float, bool, bool], int] = {}
    for ln in lines:
        key = (ln.font, ln.size, ln.bold, ln.mono)
        weight[key] = weight.get(key, 0) + len(ln.text.strip())
    name, size, bold, mono = max(weight, key=lambda key: weight[key])
    return {"name": name, "size": size, "bold": bold, "mono": mono}
