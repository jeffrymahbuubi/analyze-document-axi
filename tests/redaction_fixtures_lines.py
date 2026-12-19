"""Documents written as lines: the builder, the JSON loader and the mechanical checker.

A `Line` is one text run of a one-page document; `line_fixture` draws the lines the way the
earlier fixtures of this suite do (Helvetica 9 pt, first baseline at 60, a row advances by
`12 * n + 6` where `n` is the largest number of printed lines of its cells) and returns a
`Fixture`. `load_fixtures` reads the same documents from a JSON file, `load_how` the way each
value is introduced, and `check_fixture_file` reports mechanical errors of such a file (shape,
values inside their lines, number structures, composition, text layer after `index`). It runs
no detector and says nothing about what a detector would find. Every value is invented.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import contextlib
import json
import os
import re
from collections import Counter
from collections.abc import Generator, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.leak import measure, normalize
from analyze_document_axi.redact.types import ENTITY_TYPES, TEXT_TYPES
from helpers import Text
from redaction_fixtures import Fixture, Gold, Mark, fixture_pdf, gold_values

FIRST_BASELINE = 60.0
LAST_BASELINE_MAX = 620.0
HOW_CODES = ("label", "column", "shape", "cue", "text")
MARKED = ("label", "column", "shape")  # a value is `labelled` exactly when it is introduced so
KINDS = ("form", "statement", "invoice", "letter", "message", "record")
LANGS = ("id", "en")
MAIN_TYPES = (
    *("PERSON", "ADDRESS", "BIRTH", "NIK", "NPWP", "PASSPORT"),
    *("ACCOUNT", "CARD", "PHONE", "EMAIL", "ID"),
)
HOME_ENV = "ANALYZE_DOCUMENT_AXI_HOME"
_AMOUNT = re.compile(r"\d[.,]\d{2,3}(?!\d)")


@dataclass(frozen=True)
class Line:
    text: str  # may hold "\n"
    marks: tuple[Mark, ...] = ()  # (type, value, labelled), each value inside text
    keep: tuple[str, ...] = ()  # each inside text
    x: float = 50.0
    same_row: bool = False  # drawn on the row of the line before it


# --- drawing -------------------------------------------------------------------------------------


def _rows(lines: Sequence[Line]) -> list[list[Line]]:
    rows: list[list[Line]] = []
    for line in lines:
        if line.same_row and rows:
            rows[-1].append(line)
        else:
            rows.append([line])
    return rows


def _printed(row: Sequence[Line]) -> int:
    return max(line.text.count("\n") + 1 for line in row)


def _baselines(rows: Sequence[Sequence[Line]]) -> list[float]:
    y = FIRST_BASELINE
    found: list[float] = []
    for row in rows:
        found.append(y)
        y += 12 * _printed(row) + 6
    return found


def line_fixture(
    name: str, lang: Literal["id", "en"], lines: Sequence[Line], public: Iterable[str] = ()
) -> Fixture:
    """A one-page document (kind `letter`) from its lines; every value and keep string must
    stand inside its line."""
    rows = _rows(lines)
    runs: list[Text] = []
    gold: list[Gold] = []
    keep: list[str] = []
    for y, row in zip(_baselines(rows), rows, strict=True):
        for line in row:
            runs.append(Text(line.x, y, line.text, "helv", 9))
            for type, value, labelled in line.marks:
                if value not in line.text:
                    raise ValueError(f"{name}: value {value!r} is not in its line")
                gold.append(Gold(type, value, 1, labelled, line.text))
            for piece in line.keep:
                if piece not in line.text:
                    raise ValueError(f"{name}: keep string {piece!r} is not in its line")
                keep.append(piece)
    return Fixture(name, lang, "letter", [runs], gold, keep, frozenset(public))


def line_fixture_pdf(folder: Path, fixture: Fixture) -> Path:
    return fixture_pdf(folder, fixture, extras=False)


# --- the JSON file -------------------------------------------------------------------------------


def _shape_errors(data: Any) -> list[str]:
    docs = data.get("documents") if isinstance(data, dict) else None
    if not isinstance(docs, list) or not docs:
        return ["file: expected an object with a non-empty list `documents`"]
    errors: list[str] = []
    names: list[str] = []
    for number, doc in enumerate(docs, start=1):
        name = doc.get("name") if isinstance(doc, dict) else None
        label = name if isinstance(name, str) and name else f"document {number}"
        names.append(label)
        errors.extend(_document_shape(label, doc))
    errors.extend(f"{n}: the name is used twice" for n, c in Counter(names).items() if c > 1)
    return errors


def _document_shape(label: str, doc: Any) -> list[str]:
    if not isinstance(doc, dict):
        return [f"{label}: a document must be an object"]
    errors: list[str] = []
    if not isinstance(doc.get("name"), str) or not doc["name"]:
        errors.append(f"{label}: `name` must be a non-empty string")
    if doc.get("lang") not in LANGS:
        errors.append(f"{label}: `lang` must be one of {', '.join(LANGS)}")
    if doc.get("kind") not in KINDS:
        errors.append(f"{label}: `kind` must be one of {', '.join(KINDS)}")
    words = doc.get("public_words", [])
    if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
        errors.append(f"{label}: `public_words` must be a list of strings")
    lines = doc.get("lines")
    if not isinstance(lines, list) or not lines:
        return [*errors, f"{label}: `lines` must be a non-empty list"]
    for number, line in enumerate(lines, start=1):
        errors.extend(_line_shape(f"{label}: line {number}", line, first=number == 1))
    return errors


def _line_shape(where: str, line: Any, *, first: bool) -> list[str]:
    if not isinstance(line, dict):
        return [f"{where}: a line must be an object"]
    errors: list[str] = []
    if not isinstance(line.get("text"), str) or not line["text"]:
        errors.append(f"{where}: `text` must be a non-empty string")
    keep = line.get("keep", [])
    if not isinstance(keep, list) or not all(isinstance(k, str) and k for k in keep):
        errors.append(f"{where}: `keep` must be a list of non-empty strings")
    x = line.get("x", 50)
    if isinstance(x, bool) or not isinstance(x, int | float):
        errors.append(f"{where}: `x` must be a number")
    same_row = line.get("same_row", False)
    if not isinstance(same_row, bool):
        errors.append(f"{where}: `same_row` must be true or false")
    elif same_row and first:
        errors.append(f"{where}: the first line cannot be `same_row`")
    values = line.get("values", [])
    if not isinstance(values, list):
        return [*errors, f"{where}: `values` must be a list"]
    for item in values:
        if not isinstance(item, dict):
            errors.append(f"{where}: a value must be an object")
            continue
        if item.get("type") not in ENTITY_TYPES:
            errors.append(f"{where}: value type {item.get('type')!r} is not a known type")
        if not isinstance(item.get("value"), str) or not item["value"]:
            errors.append(f"{where}: a value needs a non-empty `value` string")
        if item.get("how") not in HOW_CODES:
            errors.append(f"{where}: `how` must be one of {', '.join(HOW_CODES)}")
        if not isinstance(item.get("labelled"), bool):
            errors.append(f"{where}: a value needs `labelled` true or false")
    return errors


def _to_lines(doc: dict[str, Any]) -> list[Line]:
    return [
        Line(
            text=line["text"],
            marks=tuple((v["type"], v["value"], v["labelled"]) for v in line.get("values", [])),
            keep=tuple(line.get("keep", [])),
            x=float(line.get("x", 50)),
            same_row=bool(line.get("same_row", False)),
        )
        for line in doc["lines"]
    ]


def _read(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """The documents of the file and its shape errors (no documents when there are any)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [], [f"file: cannot read it as JSON ({type(exc).__name__})"]
    errors = _shape_errors(data)
    return ([] if errors else list(data["documents"])), errors


def load_fixtures(path: Path) -> list[Fixture]:
    docs, errors = _read(path)
    if errors:
        raise ValueError("; ".join(errors[:3]))
    return [
        line_fixture(doc["name"], doc["lang"], _to_lines(doc), doc.get("public_words", []))
        for doc in docs
    ]


def load_how(path: Path) -> dict[tuple[str, str, str], str]:
    """(document, type, value) -> how the value is introduced."""
    docs, errors = _read(path)
    if errors:
        raise ValueError("; ".join(errors[:3]))
    return {
        (doc["name"], v["type"], v["value"]): v["how"]
        for doc in docs
        for line in doc["lines"]
        for v in line.get("values", [])
    }


# --- the checker ---------------------------------------------------------------------------------


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, char in enumerate(reversed(digits)):
        n = int(char) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _nik_ok(digits: str) -> bool:
    return (
        len(digits) == 16
        and 11 <= int(digits[0:2]) <= 97
        and (1 <= int(digits[6:8]) <= 31 or 41 <= int(digits[6:8]) <= 71)
        and 1 <= int(digits[8:10]) <= 12
        and digits[12:] != "0000"
    )


def _iban_ok(value: str) -> bool:
    text = "".join(value.split()).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", text):
        return False
    return int("".join(str(int(char, 36)) for char in text[4:] + text[:4])) % 97 == 1


def _structure_error(type: str, value: str) -> str | None:
    digits = re.sub(r"\D", "", value)
    if type == "CARD" and not (13 <= len(digits) <= 19 and _luhn_ok(digits)):
        return "13 to 19 digits that pass the Luhn check"
    if type == "NIK" and not _nik_ok(digits):
        return "16 digits: region 11 to 97, birth date DDMMYY (day + 40 for a woman), no 0000 end"
    if type == "IBAN" and not _iban_ok(value):
        return "an IBAN that passes the mod-97 check"
    if type == "NPWP" and len(digits) not in (15, 16):
        return "15 or 16 digits"
    if type == "KK" and len(digits) != 16:
        return "16 digits"
    if type == "NIP" and len(digits) != 18:
        return "18 digits"
    return None


def _document_errors(label: str, doc: dict[str, Any]) -> tuple[list[str], bool]:
    """Errors of one document that need no page; and whether its lines hold all its strings."""
    errors: list[str] = []
    inside = True
    marks: list[tuple[str, str, bool, str]] = []  # type, value, labelled, how
    for number, line in enumerate(doc["lines"], start=1):
        for piece in line.get("keep", []):
            if piece not in line["text"]:
                errors.append(f"{label}: line {number}: keep string {piece!r} is not in the line")
                inside = False
        for item in line.get("values", []):
            if item["value"] not in line["text"]:
                errors.append(f"{label}: line {number}: value {item['value']!r} is not in the line")
                inside = False
            marks.append((item["type"], item["value"], item["labelled"], item["how"]))
    pairs = [(type, value) for type, value, _, _ in marks]
    errors.extend(
        f"{label}: {type} value {value!r} is listed twice"
        for (type, value), count in Counter(pairs).items()
        if count > 1
    )
    for type, value, labelled, how in marks:
        if labelled != (how in MARKED):
            errors.append(f"{label}: {type} value {value!r}: `labelled` must be {how in MARKED}")
        wanted = _structure_error(type, value)
        if wanted:
            errors.append(f"{label}: {type} value {value!r} must be {wanted}")
    errors.extend(_sharing_errors(label, list(dict.fromkeys(pairs)), doc.get("public_words", [])))
    keep = [piece for line in doc["lines"] for piece in line.get("keep", [])]
    leaks = measure(keep, list(dict.fromkeys(pairs)), doc.get("public_words", []))  # pyright: ignore[reportArgumentType]
    if leaks.complete or leaks.partial:
        errors.append(
            f"{label}: text to keep holds a value or a part of one "
            f"({leaks.complete} complete, {leaks.partial} in part)"
        )
    rows = _rows(_to_lines(doc))
    last = _baselines(rows)[-1] + 12 * (_printed(rows[-1]) - 1)
    if last > LAST_BASELINE_MAX:
        errors.append(f"{label}: the last baseline is at {last:g}, at most {LAST_BASELINE_MAX:g}")
    return errors, inside


def _sharing_errors(label: str, pairs: list[tuple[str, str]], public: Sequence[str]) -> list[str]:
    allowed = {word.casefold() for word in public}
    words: Counter[str] = Counter()
    runs: Counter[str] = Counter()
    for type, value in pairs:
        norm = normalize(value, type)  # pyright: ignore[reportArgumentType]
        if type in TEXT_TYPES:
            words.update({w for w in re.findall(r"[^\W\d_]{4,}", norm) if w not in allowed})
        else:
            runs.update({norm[i : i + 6] for i in range(len(norm) - 5)})
    return [
        *(
            f"{label}: the word {w!r} stands in more than one value"
            for w, n in words.items()
            if n > 1
        ),
        *(
            f"{label}: the digit run {r!r} stands in more than one value"
            for r, n in runs.items()
            if n > 1
        ),
    ]


def _composition_errors(docs: Sequence[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    totals: Counter[str] = Counter()
    labelled = text = values = 0
    for doc in docs:
        label = doc["name"]
        marks = [v for line in doc["lines"] for v in line.get("values", [])]
        keep = [piece for line in doc["lines"] for piece in line.get("keep", [])]
        rows = _rows(_to_lines(doc))
        page_lines = sum(_printed(row) for row in rows)
        found_labelled = sum(m["labelled"] for m in marks)
        found_text = sum(m["how"] == "text" for m in marks)
        if label != f"blind-{doc['kind']}-{doc['lang']}":
            errors.append(f"{label}: the name must be blind-{doc['kind']}-{doc['lang']}")
        if not 12 <= page_lines <= 30:
            errors.append(f"{label}: {page_lines} printed lines, need 12 to 30")
        if not 6 <= len(marks) <= 9:
            errors.append(f"{label}: {len(marks)} values, need 6 to 9")
        if found_labelled < 4:
            errors.append(f"{label}: {found_labelled} labelled values, need at least 4")
        if found_text < 2:
            errors.append(f"{label}: {found_text} values in running text, need at least 2")
        if len(keep) < 8:
            errors.append(f"{label}: {len(keep)} keep strings, need at least 8")
        if sum(bool(_AMOUNT.search(piece)) for piece in keep) < 2:
            errors.append(f"{label}: fewer than 2 keep strings with an amount of money")
        totals.update(m["type"] for m in marks)
        values += len(marks)
        labelled += found_labelled
        text += found_text
    combos = Counter((doc["kind"], doc["lang"]) for doc in docs)
    wanted = {(kind, lang) for kind in KINDS for lang in LANGS}
    if len(docs) != 12 or set(combos) != wanted or max(combos.values()) > 1:
        errors.append("set: need 12 documents, each kind once in `id` and once in `en`")
    for message, found, need in (
        ("values", values, 84),
        ("labelled values", labelled, 54),
        ("values in running text", text, 24),
    ):
        if found < need:
            errors.append(f"set: {found} {message}, need at least {need}")
    errors.extend(
        f"set: {kind} stands {totals[kind]} times, need at least 3"
        for kind in MAIN_TYPES
        if totals[kind] < 3
    )
    return errors


@contextlib.contextmanager
def _store_at(path: Path) -> Generator[None]:
    previous = os.environ.get(HOME_ENV)
    path.mkdir(parents=True, exist_ok=True)
    os.environ[HOME_ENV] = str(path)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(HOME_ENV, None)
        else:
            os.environ[HOME_ENV] = previous


def _page_errors(doc: dict[str, Any], folder: Path) -> list[str]:
    """Draw and index one document: every value must stand complete in the stored text."""
    label = doc["name"]
    fixture = line_fixture(label, doc["lang"], _to_lines(doc), doc.get("public_words", []))
    job, _, _ = index_pdf(line_fixture_pdf(folder, fixture))
    blocks = job.blocks()
    texts: list[str] = []
    for block in blocks:
        texts.append(block["text"])
        table = block["table"]
        if table is not None:
            texts.extend(cell["text"] for cell in table["cells"])
    errors = [
        f"{label}: after index the text layer lacks the {type} value {value!r} as one piece"
        for type, value in gold_values(fixture)
        if measure(texts, [(type, value)]).complete == 0
    ]
    tables = sum(block["kind"] == "table" for block in blocks)
    if doc["kind"] == "statement" and tables != 1:
        errors.append(f"{label}: the page reader sees {tables} tables, a statement needs exactly 1")
    return errors


def check_fixture_file(path: Path, folder: Path, *, composition: bool = True) -> list[str]:
    """Mechanical errors of a fixture file, each naming its document; `[]` means ok.

    `folder` receives the drawn pages and a scratch store for `index`. No detector is run.
    """
    docs, errors = _read(path)
    if errors:
        return errors
    drawable: list[dict[str, Any]] = []
    for doc in docs:
        found, inside = _document_errors(doc["name"], doc)
        errors.extend(found)
        if inside:
            drawable.append(doc)
    if composition:
        errors.extend(_composition_errors(docs))
    with _store_at(folder / "store"):
        for doc in drawable:
            errors.extend(_page_errors(doc, folder / "pages"))
    return errors
