"""The mechanical checker of a document file of the second blind check.

`check_round2_file` is `check_fixture_file` of round 1 without its composition, plus the counts of
the second check (one file per language, twelve documents, the six kinds twice) and one placement
rule per `how` code, so that the way a value is introduced can be read off the line it stands in.
Each error is one line that starts with the document name or `set:`. It runs no detector and says
nothing about what a detector would find. Every value is invented.
"""

# pyright: reportPrivateUsage=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import re
from collections import Counter
from pathlib import Path
from typing import Any, Literal

from redaction_fixtures_lines import (
    _AMOUNT,
    KINDS,
    MARKED,
    _printed,
    _read,
    _rows,
    _to_lines,
    check_fixture_file,
)

ROUND2_TYPES: dict[str, tuple[str, ...]] = {
    "id": (
        *("PERSON", "ADDRESS", "BIRTH", "NIK", "NPWP", "PASSPORT"),
        *("ACCOUNT", "CARD", "PHONE", "EMAIL", "ID"),
    ),
    "en": (
        *("PERSON", "ADDRESS", "BIRTH", "PASSPORT", "ACCOUNT"),
        *("CARD", "PHONE", "EMAIL", "ID"),
    ),
}
SHAPE_TYPES = ("EMAIL", "CARD", "IBAN", "NIK", "NPWP", "PHONE")
LABEL_WORDS = 6  # a label (or the line that is only a label) has at most this many words
CUE_WORDS = 4  # a cue value stands in a sentence: this many words of the line are outside it
# a full stop after a short word or a number is no sentence end (`No. HP`, `3. Nama`)
SENTENCE_END = re.compile(r"[?!] |(?:[^\W\d_]{5}|\))\. ")

# (message, key of the count, least number): the totals of a file over its twelve documents
_TOTALS = (
    ("values", "values", 90),
    ("marked values", "marked", 66),
    ("`cue` values", "cue", 12),
    ("`text` values", "text", 12),
    ("`column` values", "column", 6),
    ("`shape` values", "shape", 8),
)


def check_round2_file(path: Path, folder: Path, lang: Literal["id", "en"]) -> list[str]:
    """Mechanical errors of a round 2 file of `lang`, each naming its document; `[]` means ok.

    `folder` receives the drawn pages and a scratch store for `index`. No detector is run.
    """
    errors = check_fixture_file(path, folder, composition=False)
    docs, shape_errors = _read(path)
    if shape_errors:
        return errors
    errors.extend(_set_errors(docs, lang))
    for doc in docs:
        errors.extend(_document_errors(doc))
        errors.extend(_placement_errors(doc))
    return errors


# --- the set -------------------------------------------------------------------------------------


def _how_counts(docs: list[dict[str, Any]]) -> Counter[str]:
    counts: Counter[str] = Counter()
    for doc in docs:
        for line in doc["lines"]:
            counts.update(v["how"] for v in line.get("values", []))
    return counts


def _set_errors(docs: list[dict[str, Any]], lang: str) -> list[str]:
    errors: list[str] = []
    wanted = {f"blind2-{kind}-{lang}-{n}" for kind in KINDS for n in (1, 2)}
    names = [doc["name"] for doc in docs]
    if len(docs) != 12 or set(names) != wanted:
        errors.append(
            f"set: need 12 documents, each kind twice, named blind2-<kind>-{lang}-1 and -2 "
            f"(found {len(docs)})"
        )
    for doc in docs:
        label = doc["name"]
        if doc["lang"] != lang:
            errors.append(f"{label}: `lang` must be {lang}")
        if label not in wanted or label[:-1] != f"blind2-{doc['kind']}-{lang}-":
            errors.append(f"{label}: the name must be blind2-{doc['kind']}-{lang}-1 or -2")
    kinds = Counter(doc["kind"] for doc in docs)
    errors.extend(
        f"set: {kind} stands {kinds[kind]} times, need 2" for kind in KINDS if kinds[kind] != 2
    )
    how = _how_counts(docs)
    found = {
        "values": sum(how.values()),
        "marked": sum(how[code] for code in MARKED),
        "cue": how["cue"],
        "text": how["text"],
        "column": how["column"],
        "shape": how["shape"],
    }
    errors.extend(
        f"set: {found[key]} {message}, need at least {need}"
        for message, key, need in _TOTALS
        if found[key] < need
    )
    types = Counter(
        v["type"] for doc in docs for line in doc["lines"] for v in line.get("values", [])
    )
    errors.extend(
        f"set: {kind} stands {types[kind]} times, need at least 3"
        for kind in ROUND2_TYPES[lang]
        if types[kind] < 3
    )
    return errors


# --- one document --------------------------------------------------------------------------------


def _document_errors(doc: dict[str, Any]) -> list[str]:
    label = doc["name"]
    marks = [v for line in doc["lines"] for v in line.get("values", [])]
    keep = [piece for line in doc["lines"] for piece in line.get("keep", [])]
    how = Counter(m["how"] for m in marks)
    marked = sum(how[code] for code in MARKED)
    page_lines = sum(_printed(row) for row in _rows(_to_lines(doc)))
    errors: list[str] = []
    if not 12 <= page_lines <= 30:
        errors.append(f"{label}: {page_lines} printed lines, need 12 to 30")
    if not 7 <= len(marks) <= 10:
        errors.append(f"{label}: {len(marks)} values, need 7 to 10")
    if marked < 5:
        errors.append(f"{label}: {marked} marked values (label, column or shape), need at least 5")
    if how["cue"] < 1:
        errors.append(f"{label}: no `cue` value, need at least 1")
    if how["text"] < 1:
        errors.append(f"{label}: no `text` value, need at least 1")
    if len(keep) < 8:
        errors.append(f"{label}: {len(keep)} keep strings, need at least 8")
    if sum(bool(_AMOUNT.search(piece)) for piece in keep) < 2:
        errors.append(f"{label}: fewer than 2 keep strings with an amount of money")
    return errors


# --- where a value stands ------------------------------------------------------------------------


def _words(text: str) -> int:
    return len(text.split())


def _placement_errors(doc: dict[str, Any]) -> list[str]:
    label = doc["name"]
    lines: list[dict[str, Any]] = doc["lines"]
    errors: list[str] = []
    for number, line in enumerate(lines, start=1):
        text: str = line["text"]
        for item in line.get("values", []):
            value: str = item["value"]
            start = text.find(value)
            if start < 0:
                continue  # reported by the round 1 checker
            before, after = text[:start], text[start + len(value) :]
            where = f"{label}: line {number}: {item['type']} value {value!r}"
            problem = _placement(item, text, before, after, lines, number)
            if problem:
                errors.append(f"{where} is `{item['how']}` but {problem}")
    return errors


def _placement(
    item: dict[str, Any],
    text: str,
    before: str,
    after: str,
    lines: list[dict[str, Any]],
    number: int,
) -> str | None:
    how = item["how"]
    if how == "label":
        return _label_problem(before, after, lines, number)
    if how == "column":
        if text.strip() != item["value"].strip():
            return "it is not the whole line"
        following = lines[number] if number < len(lines) else {}
        if not (lines[number - 1].get("same_row", False) or following.get("same_row", False)):
            return "its line is no cell of a table row (no `same_row` on it or the next line)"
    if how == "shape" and item["type"] not in SHAPE_TYPES:
        return f"a {item['type']} has no telling shape (only {', '.join(SHAPE_TYPES)})"
    if how == "cue" and _words(before) + _words(after) < CUE_WORDS:
        return f"fewer than {CUE_WORDS} words of its line stand outside it, so it is no sentence"
    return None


def _label_problem(before: str, after: str, lines: list[dict[str, Any]], number: int) -> str | None:
    if after.strip(" .,;") and not after.lstrip().startswith(("<", "(", ",")):
        return "more text follows it on its line"
    if _words(before) > LABEL_WORDS or SENTENCE_END.search(before):
        return f"more than {LABEL_WORDS} words or a sentence end stand before it"
    if re.search(r"\S", before):
        return None
    if number == 1:
        return "it is the first line, so no label stands before it"
    previous = lines[number - 2]
    if previous.get("values") or _words(previous["text"]) > LABEL_WORDS:
        return "the line before it is no plain label (it holds a value or is long)"
    return None
