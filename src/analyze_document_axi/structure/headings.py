"""Step 2 of the structure pass (D6): find heading candidates by size, weight and numbering."""

import re
from itertools import pairwise
from typing import Literal

from analyze_document_axi.contracts import Block

# Sizes are compared after rounding to this step (points).
SIZE_STEP = 0.5
# A block at least this many times the body size is a heading by size alone.
SIZE_RATIO = 1.15
# Headings are at most this long.
MAX_LINES = 3
MAX_CHARS = 200
# Levels from size rank or numbering never exceed this.
MAX_LEVEL = 6

# "1 Intro", "1.2 Scope", "1.2.3. Detail": the group is the number itself.
NUMBER_PATTERN = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")
# "Chapter 3", "Appendix A", "Part II": keyword in any case, the number as digits or capitals.
WORD_NUMBER = re.compile(r"^(?i:chapter|appendix|part)\s+(?:\d+|[IVXLCDM]+|[A-Z])\b")

# A line that is only a heading number or letter label: "1", "1.3", "1.3.", "A", "A.2".
# Used with `fullmatch` on a stripped line.
LABEL_LINE = re.compile(r"(?:\d+(?:\.\d+)*|[A-Z](?:\.\d+)*)\.?")
# A block of at least this many single-character tokens, forming most of its tokens, is a figure.
MIN_SINGLE_TOKENS = 4
_WORD = re.compile(r"[^\W\d_]{2,}")

# Outline labels (rule H2): "I. ", "A. ", "1) ", "a: " or "a) " before the title.
_ROMAN_LABEL = re.compile(r"^([IVXLCDM]+)\.\s+\S")
_LETTER_LABEL = re.compile(r"^([A-Z])\.\s+\S")
_NUMBER_LABEL = re.compile(r"^(\d{1,2})\)\s+\S")
_LOWER_LABEL = re.compile(r"^([a-z])[:)]\s+\S")
_ROMAN_VALUES = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)
# Levels of outline headings.
LEVEL_ROMAN, LEVEL_LETTER, LEVEL_NUMBER, LEVEL_LOWER = 1, 2, 3, 4

# Unnumbered primary headings (rule U1): a closed list of words, matched with `fullmatch`.
_APPENDIX = r"appendi(?:x|xes|ces)(?:\s+(?:[IVXLCDM]+|[A-Z]|\d{1,2}))?[.:]?"
REFERENCE_HEAD = re.compile(r"(?:references|bibliography)[.:]?", re.IGNORECASE)
WORD_HEAD = re.compile(r"(?:acknowledge?ments?|nomenclature|biograph(?:y|ies))[.:]?", re.IGNORECASE)
APPENDIX_LINE = re.compile(_APPENDIX, re.IGNORECASE)
APPENDIX_TITLED = re.compile(_APPENDIX + r"\s+\S.*", re.IGNORECASE)
HeadWord = Literal["references", "appendix", "word"]


def _round_size(size: float) -> float:
    return round(size / SIZE_STEP) * SIZE_STEP


def heading_depth(text: str) -> int | None:
    """Depth of a leading number pattern (`1` is 1, `1.2` is 2, `Chapter 3` is 1), else None."""
    flat = " ".join(text.split())
    match = NUMBER_PATTERN.match(flat)
    if match:
        return min(len(match.group(1).split(".")), MAX_LEVEL)
    if WORD_NUMBER.match(flat):
        return 1
    return None


def body_size(blocks: list[Block]) -> float | None:
    """Rounded font size holding the most characters among non-code, non-furniture blocks."""
    chars: dict[float, int] = {}
    for block in blocks:
        if block["kind"] == "code" or block["font"]["mono"] or block["furniture"]:
            continue
        size = _round_size(block["font"]["size"])
        chars[size] = chars.get(size, 0) + len(block["text"])
    if not chars:
        return None
    # Ties go to the smaller size: body text is rarely the larger of two equals.
    return max(chars.items(), key=lambda item: (item[1], -item[0]))[0]


def body_font(blocks: list[Block], body: float) -> str | None:
    """Font name with the most characters among non-code, non-furniture blocks of size `body`."""
    chars: dict[str, int] = {}
    for block in blocks:
        if block["kind"] == "code" or block["font"]["mono"] or block["furniture"]:
            continue
        if _round_size(block["font"]["size"]) != body:
            continue
        name = block["font"]["name"]
        chars[name] = chars.get(name, 0) + len(block["text"])
    if not chars:
        return None
    return max(chars.items(), key=lambda item: item[1])[0]


def _roman(number: int) -> str:
    """Canonical roman numeral of a positive number."""
    out: list[str] = []
    for value, letters in _ROMAN_VALUES:
        while number >= value:
            out.append(letters)
            number -= value
    return "".join(out)


def is_heading_text(text: str) -> bool:
    """True when text can be a heading: it has a word of 2+ letters and is not figure labels."""
    if not _WORD.search(text):
        return False
    tokens = text.split()
    single = sum(1 for token in tokens if len(token) == 1)
    return not (single >= MIN_SINGLE_TOKENS and single * 2 > len(tokens))


def _is_candidate(block: Block, body: float) -> bool:
    if block["kind"] != "text" or block["furniture"] or block["font"]["mono"]:
        return False
    if block["lines"] > MAX_LINES or len(block["text"]) > MAX_CHARS or not block["text"].strip():
        return False
    if not is_heading_text(block["text"]):
        return False
    size = _round_size(block["font"]["size"])
    if size >= body * SIZE_RATIO - 1e-9:
        return True
    return block["font"]["bold"] and size >= body and heading_depth(block["text"]) is not None


def _font_key(block: Block) -> tuple[str, float]:
    font = block["font"]
    return (font["name"], _round_size(font["size"]))


def _is_outline_candidate(block: Block, body: float, name: str | None) -> bool:
    if block["kind"] not in ("text", "heading") or block["furniture"] or block["font"]["mono"]:
        return False
    if block["lines"] > MAX_LINES or len(block["text"]) > MAX_CHARS or not block["text"].strip():
        return False
    if not is_heading_text(block["text"]):
        return False
    font = block["font"]
    if font["bold"] or _round_size(font["size"]) != body:
        return True
    return name is not None and font["name"] != name


def _label(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.match(text)
    return match.group(1) if match else None


_ROMAN_VALUE = {_roman(n): n for n in range(1, 100)}


def _is_flow_text(block: Block, body: float, name: str | None) -> bool:
    """True for body text that runs in the page flow: a text block at body size or larger (F1)."""
    if block["kind"] != "text" or block["furniture"] or block["font"]["mono"]:
        return False
    if not block["text"].strip() or _round_size(block["font"]["size"]) < body:
        return False
    return not _is_outline_candidate(block, body, name)


def _listed_labels(
    blocks: list[Block], candidates: list[tuple[int, str]], body: float, name: str | None
) -> set[int]:
    """Indices of roman labels that follow each other with no body text between them (F2).

    Two neighbouring candidates that read `n.` and `(n + 1).` with no flow-text block between
    them are figure labels or list items, not headings; both indices are returned.
    """
    flow = [i for i, block in enumerate(blocks) if _is_flow_text(block, body, name)]
    romans: list[tuple[int, int]] = []
    for index, text in candidates:
        label = _label(_ROMAN_LABEL, text)
        if label in _ROMAN_VALUE:
            romans.append((index, _ROMAN_VALUE[label]))
    listed: set[int] = set()
    for (i, a), (j, b) in pairwise(romans):
        if b == a + 1 and not any(i < k < j for k in flow):
            listed.update((i, j))
    return listed


def unnumbered_head(text: str) -> HeadWord | None:
    """Kind of unnumbered primary heading a block's text reads as (rule U1), else None.

    `"references"` for `REFERENCES` or `BIBLIOGRAPHY`, `"word"` for an acknowledgment,
    nomenclature or biography heading, `"appendix"` for `APPENDIX` with an optional label (and a
    title line below it, or an all-capital title on the same line). Letter case is ignored.
    """
    lines = [" ".join(line.split()) for line in text.split("\n")]
    if APPENDIX_LINE.fullmatch(lines[0]):
        return "appendix"
    if len(lines) > 1:
        return None
    line = lines[0]
    if REFERENCE_HEAD.fullmatch(line):
        return "references"
    if WORD_HEAD.fullmatch(line):
        return "word"
    if APPENDIX_TITLED.fullmatch(line) and not any(char.islower() for char in line):
        return "appendix"
    return None


def outline_levels(blocks: list[Block], body: float) -> dict[int, int]:
    """Levels of outline-numbered headings (`I.`, `A.`, `1)`, `a:`) by index in `blocks` (rule H2).

    Pure: nothing is changed. Without a series `I.`, `II.`, ... of at least two members the
    result is empty. A block in the head font that reads as an unnumbered heading
    (`unnumbered_head`) is level 1. After `REFERENCES` no label makes a heading, until an
    `APPENDIX` heading (rule U2). Roman labels in a row with no body text between them (figure
    labels, list items) are dropped before the series is built (rule F).
    """
    name = body_font(blocks, body)
    candidates: list[tuple[int, str]] = []  # (index, flattened text)
    for index, block in enumerate(blocks):
        if _is_outline_candidate(block, body, name):
            candidates.append((index, " ".join(block["text"].split())))
    listed = _listed_labels(blocks, candidates, body, name)
    candidates = [c for c in candidates if c[0] not in listed]
    series: list[int] = []
    for index, text in candidates:
        if _label(_ROMAN_LABEL, text) == _roman(len(series) + 1):
            series.append(index)
    if len(series) < 2:
        return {}
    shared: dict[tuple[str, float], int] = {}
    for index in series:
        key = _font_key(blocks[index])
        shared[key] = shared.get(key, 0) + 1
    head = max(shared, key=lambda key: shared[key])  # first on a tie
    members = set(series)
    levels: dict[int, int] = {}
    letter = number = lower = 0
    closed = False
    for index, text in candidates:
        if index < series[0]:
            continue
        word = unnumbered_head(blocks[index]["text"]) if _font_key(blocks[index]) == head else None
        if word is not None:
            levels[index] = LEVEL_ROMAN
            letter = number = lower = 0
            closed = word == "references" or (closed and word != "appendix")
        elif closed:
            continue
        elif index in members:
            levels[index] = LEVEL_ROMAN
            letter = number = lower = 0
        elif _label(_LETTER_LABEL, text) == chr(ord("A") + letter) and letter < 26:
            levels[index] = LEVEL_LETTER
            letter, number, lower = letter + 1, 0, 0
        elif _label(_NUMBER_LABEL, text) == str(number + 1):
            levels[index] = LEVEL_NUMBER
            number, lower = number + 1, 0
        elif _label(_LOWER_LABEL, text) == chr(ord("a") + lower) and lower < 26:
            levels[index] = LEVEL_LOWER
            lower += 1
    return levels


def detect_headings(blocks: list[Block]) -> int:
    """Turn heading candidates into `heading` blocks with a level; returns how many."""
    for block in blocks:  # makes a second run give the same result
        if block["kind"] == "heading":
            block["kind"] = "text"
            block["level"] = None
    body = body_size(blocks)
    if body is None:
        return 0
    found = [b for b in blocks if _is_candidate(b, body)]
    sizes = sorted({_round_size(b["font"]["size"]) for b in found}, reverse=True)
    rank = {size: min(i + 1, MAX_LEVEL) for i, size in enumerate(sizes)}
    for block in found:
        depth = heading_depth(block["text"])
        block["kind"] = "heading"
        block["level"] = depth if depth is not None else rank[_round_size(block["font"]["size"])]
    outline = outline_levels(blocks, body)
    for index, level in outline.items():
        blocks[index]["kind"] = "heading"
        blocks[index]["level"] = level
    return len({id(b) for b in found} | {id(blocks[i]) for i in outline})


def join_label_line(text: str) -> str:
    """Join a leading number or letter label line to the title line below it (one space)."""
    first, sep, rest = text.partition("\n")
    if not sep or not LABEL_LINE.fullmatch(first.strip()):
        return text
    return f"{first.strip()} {rest}"


def join_heading_labels(blocks: list[Block]) -> int:
    """Rewrite `heading` blocks whose first line is only a label; returns how many changed."""
    changed = 0
    for block in blocks:
        if block["kind"] != "heading":
            continue
        joined = join_label_line(block["text"])
        if joined != block["text"]:
            block["text"] = joined
            block["lines"] = joined.count("\n") + 1
            changed += 1
    return changed
