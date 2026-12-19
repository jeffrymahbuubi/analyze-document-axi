"""The checker of the second blind check (`check_round2_file`) and its call from the dev script.

A good file of twelve small documents is built here (invented values, no detector is run); each
rule of the checker is then broken once in a copy and must give at least one line that starts with
the name of the document or `set:`.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import copy
import importlib
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import pytest

from redaction_fixtures_lines import (
    HOW_CODES,
    KINDS,
    MARKED,
    check_fixture_file,
    load_fixtures,
    load_how,
)
from redaction_fixtures_round2 import ROUND2_TYPES, check_round2_file
from test_redaction_fixtures_fresh import invented, write

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
SCRIPT = SCRIPTS / "score_redaction_sets.py"
needs_script = pytest.mark.skipif(not SCRIPT.is_file(), reason="the dev script is not in this tree")

Lang = Literal["id", "en"]
Data = dict[str, Any]


def value_of(type: str, text: str, how: str = "label") -> dict[str, Any]:
    return {"type": type, "value": text, "how": how, "labelled": how in MARKED}


def document(d: int, kind: str, number: int, lang: Lang) -> dict[str, Any]:
    """A small document: 8 values (4 label, 1 shape, 1 column, 1 cue, 1 text), 17 printed lines."""
    window = [t for t in ROUND2_TYPES[lang] if t not in ("PERSON", "EMAIL")]
    types = [window[(d * 6 + j) % len(window)] for j in range(6)]
    value = [invented(types[j], d, j) for j in range(6)]
    person, email = invented("PERSON", d, 6), invented("EMAIL", d, 7)
    title = f"TITLE OF {kind.upper()} {number}"
    lines: list[dict[str, Any]] = [{"text": title, "keep": [title]}]
    for j in range(4):
        lines.append(
            {
                "text": f"Field {j}: {value[j]}",
                "values": [value_of(types[j], value[j], "label")],
                "keep": [f"Field {j}:"],
            }
        )
    lines += [
        {
            "text": f"Mail: {email}",
            "values": [value_of("EMAIL", email, "shape")],
            "keep": ["Mail:"],
        },
        {
            "text": f"Please ask about the item {value[4]} later",
            "values": [value_of(types[4], value[4], "cue")],
            "keep": ["Please ask about the item"],
        },
        {
            "text": f"Please contact {value[5]} soon",
            "values": [value_of(types[5], value[5], "text")],
            "keep": ["Please contact"],
        },
        {"text": "Total due: 1.250.000", "keep": ["Total due: 1.250.000"]},
        {"text": "Fee: 12.50 only", "keep": ["Fee: 12.50"]},
        *({"text": f"Plain note {n} for the file", "keep": [f"Plain note {n}"]} for n in range(3)),
    ]
    rows = [("Date", "Item", "Amount"), ("01/12", "Coffee", "45.000")]
    rows += [("02/12", "Books", "80.000"), ("03/12", "Fuel", "60.000")]
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            line: dict[str, Any] = {"text": cell, "x": 50 + 120 * c, "same_row": c > 0}
            if (r, c) == (1, 0):
                line["text"] = person
                line["values"] = [value_of("PERSON", person, "column")]
            else:
                line["keep"] = [cell]
            lines.append(line)
    return {
        "name": f"blind2-{kind}-{lang}-{number}",
        "lang": lang,
        "kind": kind,
        "public_words": [],
        "lines": lines,
    }


def good_round2(lang: Lang = "id") -> Data:
    docs = [document(d, kind, number, lang) for d, (kind, number) in enumerate(_order())]
    return {"documents": docs}


def _order() -> list[tuple[str, int]]:
    return [(kind, number) for kind in KINDS for number in (1, 2)]


def doc(data: Data, kind: str = "form", number: int = 1) -> dict[str, Any]:
    return next(
        d for d in data["documents"] if d["kind"] == kind and d["name"].endswith(f"-{number}")
    )


def find(d: dict[str, Any], start: str) -> dict[str, Any]:
    """The line of a document whose text starts with `start`."""
    return next(line for line in d["lines"] if line["text"].startswith(start))


def values_of(d: dict[str, Any]) -> list[dict[str, Any]]:
    return [v for line in d["lines"] for v in line.get("values", [])]


# --- the good files ------------------------------------------------------------------------------


@pytest.mark.parametrize("lang", ["id", "en"])
def test_a_good_file_of_twelve_documents_passes(lang: Lang, tmp_path: Path) -> None:
    path = write(tmp_path, good_round2(lang))
    assert check_round2_file(path, tmp_path / "work", lang) == []
    assert len(load_fixtures(path)) == 12
    assert len(load_how(path)) == 96
    assert check_round2_file(path, tmp_path / "work", lang) == []  # the folder can be reused


def test_the_round_1_checker_does_not_ask_for_the_round_2_composition(tmp_path: Path) -> None:
    path = write(tmp_path, good_round2())
    errors = check_fixture_file(path, tmp_path / "work", composition=False)
    assert errors == []
    assert any("12 documents" in e for e in check_fixture_file(path, tmp_path / "other"))


def test_the_five_how_codes_and_the_labelled_rule(tmp_path: Path) -> None:
    assert HOW_CODES == ("label", "column", "shape", "cue", "text")
    assert MARKED == ("label", "column", "shape")
    data = good_round2()
    cue = next(v for v in values_of(doc(data)) if v["how"] == "cue")
    path = write(tmp_path, data)
    assert check_fixture_file(path, tmp_path / "work", composition=False) == []
    cue["labelled"] = True  # a cue value is not marked
    errors = check_fixture_file(
        write(tmp_path, data, "a.json"), tmp_path / "work", composition=False
    )
    assert len(errors) == 1 and errors[0].startswith("blind2-form-id-1:")
    assert "`labelled` must be False" in errors[0]
    cue.update(labelled=False)
    label = next(v for v in values_of(doc(data)) if v["how"] == "label")
    label["labelled"] = False
    errors = check_fixture_file(
        write(tmp_path, data, "b.json"), tmp_path / "work", composition=False
    )
    assert len(errors) == 1 and "`labelled` must be True" in errors[0]
    label.update(how="guess")
    errors = check_fixture_file(
        write(tmp_path, data, "c.json"), tmp_path / "work", composition=False
    )
    assert any("label, column, shape, cue, text" in e for e in errors)


def test_round_2_types_follow_the_language() -> None:
    assert "NIK" in ROUND2_TYPES["id"] and "NPWP" in ROUND2_TYPES["id"]
    assert "NIK" not in ROUND2_TYPES["en"] and "NPWP" not in ROUND2_TYPES["en"]
    assert len(ROUND2_TYPES["id"]) == 11 and len(ROUND2_TYPES["en"]) == 9


def test_a_file_of_the_other_language_is_reported_for_every_document(tmp_path: Path) -> None:
    errors = check_round2_file(write(tmp_path, good_round2("en")), tmp_path / "work", "id")
    assert sum("`lang` must be id" in e for e in errors) == 12
    assert any(e.startswith("set:") for e in errors)


def test_a_file_that_cannot_be_read_is_reported(tmp_path: Path) -> None:
    assert check_round2_file(tmp_path / "none.json", tmp_path / "work", "en") != []
    errors = check_round2_file(write(tmp_path, "[]"), tmp_path / "work", "en")
    assert errors and all(e.startswith("file:") for e in errors)


# --- one broken copy per rule --------------------------------------------------------------------


def drop_document(data: Data) -> None:
    data["documents"].pop()


def other_language(data: Data) -> None:
    doc(data)["lang"] = "en"


def wrong_name(data: Data) -> None:
    doc(data, "form", 2)["name"] = "blind2-form-id-3"


def wrong_kind(data: Data) -> None:
    doc(data, "letter", 1)["kind"] = "form"


def no_nik(data: Data) -> None:
    for d in data["documents"]:
        for line in d["lines"]:
            line["values"] = [v for v in line.get("values", []) if v["type"] != "NIK"]


def no_cue(data: Data) -> None:
    for v in (v for d in data["documents"] for v in values_of(d) if v["how"] == "cue"):
        v.update(how="text", labelled=False)


def no_column(data: Data) -> None:
    for d in data["documents"][:7]:
        for v in (v for v in values_of(d) if v["how"] == "column"):
            v.update(how="text", labelled=False)


def few_marked(data: Data) -> None:
    for v in values_of(doc(data, "invoice", 1)):
        if v["how"] == "label":
            v.update(how="text", labelled=False)


def few_values(data: Data) -> None:
    for line in doc(data, "record", 2)["lines"]:
        if line["text"].startswith(("Field 0", "Field 1")):
            line["values"] = []


def few_keep(data: Data) -> None:
    for line in doc(data, "message", 1)["lines"]:
        line["keep"] = []


def few_amounts(data: Data) -> None:
    for line in doc(data, "message", 2)["lines"]:
        if re.search(r"\d[.,]\d", line["text"]):
            line["keep"] = []


def long_page(data: Data) -> None:
    doc(data)["lines"].extend({"text": f"Filler {n}", "keep": [f"Filler {n}"]} for n in range(14))


def tail_after_label(data: Data) -> None:
    find(doc(data), "Field 0")["text"] += " and then some more words"


def long_before_label(data: Data) -> None:
    line = find(doc(data), "Field 1")
    line["text"] = "one two three four five six seven " + line["text"]


def sentence_before_label(data: Data) -> None:
    line = find(doc(data), "Field 2")
    line["text"] = "Finished. " + line["text"]


def label_on_first_line(data: Data) -> None:
    first = doc(data)["lines"][0]
    first.update(text="Zorro Quillan", values=[value_of("PERSON", "Zorro Quillan", "label")])
    first["keep"] = []


def label_below_a_value(data: Data) -> None:
    lines = doc(data)["lines"]
    lines.insert(2, {"text": "Zorro Quillan", "values": [value_of("PERSON", "Zorro Quillan")]})


def column_with_more_text(data: Data) -> None:
    d = doc(data, "statement", 1)
    person = next(v for v in values_of(d) if v["how"] == "column")
    cell = next(line for line in d["lines"] if line["text"] == person["value"])
    cell["text"] = "Mr " + cell["text"]


def column_outside_a_row(data: Data) -> None:
    d = doc(data, "statement", 2)
    person = next(v for v in values_of(d) if v["how"] == "column")
    at = next(n for n, line in enumerate(d["lines"]) if line["text"] == person["value"])
    d["lines"][at + 1]["same_row"] = False


def shape_of_the_wrong_type(data: Data) -> None:
    next(v for v in values_of(doc(data, "letter", 2)) if v["type"] == "EMAIL")["type"] = "ACCOUNT"


def cue_without_a_sentence(data: Data) -> None:
    d = doc(data, "form", 2)
    line = next(line for line in d["lines"] if line["text"].startswith("Please ask"))
    value = line["values"][0]["value"]
    line.update(text=f"Ask {value}", keep=[])


BROKEN: dict[str, tuple[Callable[[Data], None], str]] = {
    "a document is missing": (drop_document, "set: need 12 documents"),
    "a document in another language": (other_language, "`lang` must be"),
    "a name outside the pattern": (wrong_name, "the name must be"),
    "a kind that does not fit the name": (wrong_kind, "the name must be"),
    "a type that never appears": (no_nik, "NIK stands 0 times"),
    "no cue value": (no_cue, "set: 0 `cue` values"),
    "too few column values": (no_column, "set: 5 `column` values"),
    "too few marked values in a document": (few_marked, "marked values (label"),
    "too few values in a document": (few_values, "need 7 to 10"),
    "too few keep strings": (few_keep, "keep strings, need at least 8"),
    "too few amounts": (few_amounts, "fewer than 2 keep strings with an amount"),
    "too many printed lines": (long_page, "printed lines, need 12 to 30"),
    "text after a label value": (tail_after_label, "more text follows it"),
    "a long run of words before a label": (long_before_label, "words or a sentence end"),
    "a sentence end before a label": (sentence_before_label, "words or a sentence end"),
    "a label value on the first line": (label_on_first_line, "it is the first line"),
    "a label value below a value": (label_below_a_value, "no plain label"),
    "a column value that is not the whole line": (column_with_more_text, "not the whole line"),
    "a column value outside a table row": (column_outside_a_row, "no cell of a table row"),
    "a shape value of a type without a shape": (shape_of_the_wrong_type, "no telling shape"),
    "a cue value without a sentence": (cue_without_a_sentence, "stand outside it"),
}


@pytest.mark.parametrize("case", list(BROKEN), ids=list(BROKEN))
def test_each_rule_gives_a_line_that_names_its_document_or_the_set(
    case: str, tmp_path: Path
) -> None:
    mutate, expected = BROKEN[case]
    data = good_round2()
    before = copy.deepcopy(data)
    mutate(data)
    assert data != before
    errors = check_round2_file(write(tmp_path, data), tmp_path / "work", "id")
    hits = [e for e in errors if expected in e]
    assert hits, errors
    names = {d["name"] for d in data["documents"]} | {"blind2-form-id-3"}
    assert all(e.startswith("set:") or e.split(":")[0] in names for e in hits), hits


# --- the dev script ------------------------------------------------------------------------------


@pytest.fixture
def script_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.chdir(tmp_path)
    return importlib.import_module("score_redaction_sets")


@needs_script
def test_check_with_round2_prints_ok_or_the_errors(
    script_module: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = write(tmp_path, good_round2("en"), "good.json")
    assert script_module.main(["--check", str(good), "--round2", "en"]) == 0
    assert capsys.readouterr().out == "ok\n"
    broken = good_round2("en")
    tail_after_label(broken)
    path = write(tmp_path, broken, "broken.json")
    assert script_module.main(["--check", str(path), "--round2", "en"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("blind2-form-en-1: line ") and "more text follows it" in out
    assert script_module.main(["--check", str(good), "--round2", "id"]) == 1  # wrong language
    assert "`lang` must be id" in capsys.readouterr().out
    assert not (tmp_path / "runs").exists()  # the scratch folder is removed


@needs_script
def test_check_with_round2_imports_no_detector(tmp_path: Path) -> None:
    path = write(tmp_path, good_round2(), "good.json")
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
        "import score_redaction_sets as script\n"
        f"status = script.main(['--check', {str(path)!r}, '--round2', 'id'])\n"
        "banned = {'rules', 'labels', 'patterns', 'model', 'layout', 'units', 'resolve', 'apply'}\n"
        "loaded = sorted(n for n in sys.modules if n.startswith('analyze_document_axi.redact.')\n"
        "                and n.rsplit('.', 1)[1] in banned | {'fields', 'field_rules'})\n"
        "print(status, loaded)\n"
    )
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", code],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["ok", "0 []"]


@pytest.mark.parametrize("label", ["No. HP : ", "3. Nama lengkap : ", "No. Rek. Tujuan : "])
def test_an_abbreviated_or_numbered_label_is_no_sentence_end(tmp_path: Path, label: str) -> None:
    data = good_round2()
    line = find(doc(data), "Field 2")
    line["text"] = label + line["values"][0]["value"]
    line["keep"] = []
    errors = check_round2_file(write(tmp_path, data, "label.json"), tmp_path, "id")
    assert not [e for e in errors if "stand before it" in e]
