"""The set scorer (`redaction_sets`) and the dev script that prints its table.

The scorer runs the real pipeline on the documents of a set with the detectors it is given. The
rules rows asserted here are the baseline of the rules before the label grammar; the script tests
use a fake model and temporary blind and result files, never the real ones.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import hashlib
import importlib
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

import redaction_sets
from analyze_document_axi.contracts import CliError
from analyze_document_axi.redact.rules import RulesDetector
from analyze_document_axi.redact.types import EntityType, Span, Unit
from redaction_sets import SetScore, fixtures_of, score_set, set_names, table
from test_redaction_fixtures_fresh import full_set, good_file, write

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
SCRIPT = SCRIPTS / "score_redaction_sets.py"
needs_script = pytest.mark.skipif(not SCRIPT.is_file(), reason="the dev script is not in this tree")


class NoSpans:
    """A detector that finds nothing."""

    name = "model"
    pin: dict[str, str] | None = None

    def detect(self, units: Sequence[Unit]) -> list[list[Span]]:
        return [[] for _ in units]


class Finder:
    """A detector that marks every place of one string."""

    name = "model"
    pin: dict[str, str] | None = None

    def __init__(self, text: str, type: EntityType) -> None:
        self.text: str = text
        self.type: EntityType = type

    def detect(self, units: Sequence[Unit]) -> list[list[Span]]:
        found: list[list[Span]] = []
        for unit in units:
            spans: list[Span] = []
            start = unit.text.find(self.text)
            while start >= 0:
                spans.append(Span(start, start + len(self.text), self.type, 0.9, self.name))
                start = unit.text.find(self.text, start + len(self.text))
            found.append(spans)
        return found


# --- the scorer ----------------------------------------------------------------------------------


def numbers(score: SetScore) -> tuple[Any, ...]:
    return (score.labelled, score.unlabelled, score.keep, score.extra, score.entities)


def test_rules_on_dev_and_heldout_give_the_baseline(home: Path, tmp_path: Path) -> None:
    dev = score_set("dev", [RulesDetector()], tmp_path)
    assert numbers(dev) == ((0, 0, 34), (6, 0, 6), (160, 160), 0, 34)
    held = score_set("heldout", [RulesDetector()], tmp_path)
    assert numbers(held) == ((0, 0, 34), (6, 0, 6), (173, 173), 0, 35)
    assert [m.labelled for m in dev.misses] == [False] * 6
    assert {m.kind for m in dev.misses} == {"complete"}
    assert dev.lost == () and dev.extras == ()


def test_a_detector_that_finds_nothing_leaves_every_value_and_keeps_every_string(
    home: Path, tmp_path: Path
) -> None:
    score = score_set("dev", [NoSpans()], tmp_path)
    assert numbers(score) == ((34, 0, 34), (6, 0, 6), (160, 160), 0, 0)
    assert len(score.misses) == 40 and score.lost == () and score.extras == ()


def test_a_replaced_value_is_no_miss_and_a_replaced_keep_string_is_lost_and_extra(
    home: Path, tmp_path: Path
) -> None:
    base = score_set("fresh", [NoSpans()], tmp_path)
    assert numbers(base) == ((22, 0, 22), (12, 0, 12), (56, 56), 0, 0)
    person = score_set("fresh", [Finder("Helena Markovic", "PERSON")], tmp_path)
    assert numbers(person) == ((22, 0, 22), (11, 0, 12), (56, 56), 0, 1)
    assert [m.value for m in base.misses if m not in person.misses] == ["Helena Markovic"]
    word = score_set("fresh", [Finder("Head of People", "ID")], tmp_path)
    assert word.keep == (55, 56) and word.lost == (("fresh-hr-en", "Head of People"),)
    assert word.extra == 1 and word.extras == (("fresh-hr-en", "ID", "Head of People"),)


def test_half_a_name_replaced_is_a_partial_leak_and_no_extra(home: Path, tmp_path: Path) -> None:
    score = score_set("fresh", [Finder("Helena", "PERSON")], tmp_path)
    assert score.unlabelled == (11, 1, 12) and score.extra == 0 and score.entities == 1
    part = [m for m in score.misses if m.kind == "partial"]
    assert [(m.document, m.value, m.labelled) for m in part] == [
        ("fresh-hr-en", "Helena Markovic", False)
    ]


def test_detectors_are_joined_in_order(home: Path, tmp_path: Path) -> None:
    both = [Finder("Helena Markovic", "PERSON"), Finder("Priya Raman", "PERSON")]
    score = score_set("fresh", both, tmp_path)
    assert score.unlabelled == (10, 0, 12) and score.entities == 2


def test_set_names_list_blind_only_while_its_file_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(redaction_sets, "BLIND_FILE", tmp_path / "none.json")
    assert set_names() == ["dev", "heldout", "fresh"]
    path = write(tmp_path, good_file(), "blind.json")
    monkeypatch.setattr(redaction_sets, "BLIND_FILE", path)
    assert set_names() == ["dev", "heldout", "fresh", "blind"]
    assert [f.name for f in fixtures_of("blind")] == ["blind-form-en", "blind-statement-id"]
    assert [len(fixtures_of(name)) for name in ("dev", "heldout", "fresh")] == [4, 4, 6]
    with pytest.raises(ValueError, match="unknown set"):
        fixtures_of("other")


def test_the_real_file_names_are_beside_the_tests() -> None:
    assert redaction_sets.BLIND_FILE.name == "redaction_blind.json"
    assert redaction_sets.RESULT_FILE.name == "redaction_blind_result.json"
    assert redaction_sets.BLIND_FILE.parent == redaction_sets.RESULT_FILE.parent
    assert redaction_sets.BLIND_FILE.parent.name == "data"


def test_the_table_has_a_header_and_one_row_per_arm_and_set() -> None:
    score = SetScore("fresh", (8, 0, 22), (12, 0, 12), (55, 56), 1, 15, (), (), ())
    lines = table([("rules", score), ("rules+model", score)]).splitlines()
    assert lines[0] == "arm set lab unl keep extra ents"
    assert (
        lines[1]
        == f"{'rules':14}{'fresh':9}{'8/0 of 22':>15}{'12/0 of 12':>15}{'55/56':>9}{1:>7}{15:>6}"
    )
    assert lines[2].startswith("rules+model   fresh")
    assert len(lines) == 3


# --- the script ----------------------------------------------------------------------------------


class Script:
    """`score_redaction_sets.main` run inside a temporary folder, with its output captured."""

    def __init__(self, module: Any, capsys: pytest.CaptureFixture[str]) -> None:
        self.module, self.capsys = module, capsys

    def run(self, *argv: str) -> tuple[int, str, str]:
        code = self.module.main(list(argv))
        captured = self.capsys.readouterr()
        return code, captured.out, captured.err


@pytest.fixture
def script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Script:
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.chdir(tmp_path)
    module = importlib.import_module("score_redaction_sets")
    monkeypatch.setattr(module, "load_model", lambda: NoSpans())
    monkeypatch.setattr(module, "_commit", lambda: "0" * 40)
    monkeypatch.setattr(redaction_sets, "BLIND_FILE", tmp_path / "blind.json")
    monkeypatch.setattr(redaction_sets, "RESULT_FILE", tmp_path / "result.json")
    return Script(module, capsys)


@needs_script
def test_one_set_prints_the_header_and_one_rules_row(script: Script, tmp_path: Path) -> None:
    code, out, _ = script.run("--set", "dev")
    lines = out.splitlines()
    assert code == 0 and len(lines) == 2
    assert lines[0] == "arm set lab unl keep extra ents"
    assert lines[1].split()[:2] == ["rules", "dev"] and "0/0 of 34" in lines[1]
    assert lines[1].split()[-2:] == ["0", "34"]
    assert not (tmp_path / "runs").exists()  # the scratch folder is removed


@needs_script
def test_a_model_adds_the_second_arm_and_detail_lists_the_misses(script: Script) -> None:
    code, out, _ = script.run("--set", "fresh", "--model", "--detail")
    rows = [line for line in out.splitlines() if not line.startswith("  ")]
    assert code == 0 and [row.split()[0] for row in rows] == ["arm", "rules", "rules+model"]
    assert "  miss complete unl PERSON [fresh-email-en] Trevor Lindqvist" in out


@needs_script
def test_detail_lists_lost_strings_and_extras(script: Script) -> None:
    lost, extras = (("doc-a", "Nama  Bank"),), (("doc-b", "PERSON", "Walk-in"),)
    score = SetScore("fresh", (0, 0, 1), (0, 0, 1), (0, 1), 1, 1, (), lost, extras)
    assert script.module._detail(score, None) == [
        "  lost [doc-a] Nama Bank",
        "  extra PERSON [doc-b] Walk-in",
    ]


@needs_script
def test_an_unknown_set_is_a_usage_error(script: Script) -> None:
    code, out, err = script.run("--set", "blind")
    assert (code, out) == (2, "") and "unknown set" in err


@needs_script
def test_a_model_that_cannot_load_is_an_error(
    script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse() -> None:
        raise CliError("the extra is missing")

    monkeypatch.setattr(script.module, "load_model", refuse)
    code, out, err = script.run("--set", "dev", "--model")
    assert (code, out) == (1, "") and "the extra is missing" in err


def blind_file(tmp_path: Path) -> Path:
    return write(tmp_path, good_file(), "blind.json")


@needs_script
def test_blind_detail_has_one_line_per_how_code(script: Script, tmp_path: Path) -> None:
    blind_file(tmp_path)
    code, out, _ = script.run("--set", "blind", "--detail")
    assert code == 0
    how = [line for line in out.splitlines() if line.startswith("  how ")]
    assert [line.split()[1] for line in how] == ["label", "column", "shape", "text"]
    assert [line.split()[-1] for line in how] == ["2", "1", "1", "1"]


@needs_script
def test_record_needs_the_model_and_the_blind_file(script: Script, tmp_path: Path) -> None:
    code, _, err = script.run("--record")
    assert code == 2 and "--model" in err
    code, _, err = script.run("--record", "--model")  # no blind file yet
    assert code == 2 and "blind" in err
    blind_file(tmp_path)
    code, _, err = script.run("--record", "--model", "--set", "dev")
    assert code == 2 and "blind" in err
    assert not redaction_sets.RESULT_FILE.exists()


@needs_script
def test_record_keeps_an_existing_result_file(script: Script, tmp_path: Path) -> None:
    blind_file(tmp_path)
    redaction_sets.RESULT_FILE.write_bytes(b"first result\n")
    code, out, err = script.run("--record", "--model", "--set", "blind")
    assert (code, out) == (1, "") and "never overwritten" in err
    assert redaction_sets.RESULT_FILE.read_bytes() == b"first result\n"


@needs_script
def test_record_writes_both_arms_once(script: Script, tmp_path: Path) -> None:
    path = blind_file(tmp_path)
    code, out, _ = script.run("--record", "--model", "--set", "blind")
    assert code == 0 and "recorded" in out
    text = redaction_sets.RESULT_FILE.read_text(encoding="utf-8")
    assert "\r" not in text and str(tmp_path) not in text and "\\\\" not in text
    result = json.loads(text)
    assert result["schema"] == "redaction-blind-result/v1"
    assert result["rules_commit"] == "0" * 40 and len(result["fixture_sha256"]) == 64
    assert result["fixture_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert set(result) >= {"date", "rules", "rules+model"}
    rules, model = result["rules"], result["rules+model"]
    assert rules["labelled"]["values"] == 4
    assert rules["unlabelled"]["values"] == 1 and rules["keep"]["total"] > 0
    assert model["labelled"] == rules["labelled"] and model["entities"] == rules["entities"]
    assert sorted(rules["how"]) == ["column", "label", "shape", "text"]
    assert {m["how"] for m in rules["misses"]} <= {"label", "column", "shape", "text"}
    assert set(rules["misses"][0]) == {"document", "type", "value", "how", "kind"}
    before = redaction_sets.RESULT_FILE.read_bytes()
    assert script.run("--record", "--model", "--set", "blind")[0] == 1
    assert redaction_sets.RESULT_FILE.read_bytes() == before


@needs_script
def test_check_reports_errors_and_ok(script: Script, tmp_path: Path) -> None:
    code, out, _ = script.run("--check", str(write(tmp_path, full_set(), "good.json")))
    assert (code, out) == (0, "ok\n")
    broken = good_file()
    broken["documents"][0]["lines"][2]["values"][0]["value"] = "4111 1111 1111 1112"
    broken["documents"][0]["lines"][2]["text"] = "Card: 4111 1111 1111 1112"
    code, out, _ = script.run("--check", str(write(tmp_path, broken, "broken.json")))
    assert code == 1 and "blind-form-en" in out and "Luhn" in out


@needs_script
def test_check_imports_no_detector(tmp_path: Path) -> None:
    path = write(tmp_path, full_set(), "good.json")
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
        "import score_redaction_sets as script\n"
        f"status = script.main(['--check', {str(path)!r}])\n"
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
