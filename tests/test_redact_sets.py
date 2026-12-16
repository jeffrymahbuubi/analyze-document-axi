"""What the rules leave of the three invented sets, asserted exactly, and the blind guard.

`score_set` runs the real pipeline with the rules only. `fresh` is the set whose labelled values
the rules were first written against, `dev` and `heldout` are the two older sets. The blind guard
is skipped until a blind result has been recorded; after that no value may leave the rules that
did not leave them in the recorded run.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import json
from pathlib import Path
from typing import Any

import pytest

import redaction_sets
from analyze_document_axi.redact.rules import RulesDetector
from redaction_sets import Miss, SetScore, score_set
from test_redaction_fixtures_fresh import good_file, write

# complete, partial, values of the labelled values; the same of the unlabelled ones;
# strings kept and to keep; replaced values that are no gold value; entities replaced
Row = tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int], int, int]

RULES: dict[str, Row] = {
    "dev": ((0, 0, 34), (6, 0, 6), (160, 160), 0, 34),
    "heldout": ((0, 0, 34), (6, 0, 6), (173, 173), 0, 35),
    "fresh": ((0, 0, 22), (12, 0, 12), (56, 56), 0, 22),
}


def numbers(score: SetScore) -> Row:
    return (score.labelled, score.unlabelled, score.keep, score.extra, score.entities)


@pytest.fixture(scope="module")
def rules_scores(tmp_path_factory: pytest.TempPathFactory) -> dict[str, SetScore]:
    """The rules arm on the three sets, scored once."""
    folder = tmp_path_factory.mktemp("sets")
    patch = pytest.MonkeyPatch()
    patch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(folder / "home"))
    try:
        return {name: score_set(name, [RulesDetector()], folder) for name in RULES}
    finally:
        patch.undo()


# --- A1 and A2: the rows of the table -------------------------------------------------------------


def test_a1_fresh_leaves_no_labelled_value_and_keeps_every_string(
    rules_scores: dict[str, SetScore],
) -> None:
    fresh = rules_scores["fresh"]
    assert numbers(fresh) == RULES["fresh"]
    assert fresh.labelled[:2] == (0, 0)
    assert fresh.keep == (56, 56) and fresh.lost == ()
    assert fresh.extra == 0 and fresh.extras == ()
    assert fresh.entities == 22


@pytest.mark.parametrize("name", ["dev", "heldout"])
def test_a2_the_older_sets_stay_as_they_were(rules_scores: dict[str, SetScore], name: str) -> None:
    score = rules_scores[name]
    assert numbers(score) == RULES[name]
    assert score.lost == () and score.extras == ()


@pytest.mark.parametrize("name", list(RULES))
def test_what_the_rules_leave_is_running_text_only(
    rules_scores: dict[str, SetScore], name: str
) -> None:
    """Every miss is a value without a label, and none is left in part."""
    score = rules_scores[name]
    assert [m.labelled for m in score.misses] == [False] * len(score.misses)
    assert {m.kind for m in score.misses} <= {"complete"}
    assert len(score.misses) == score.unlabelled[0]


# --- the blind guard ----------------------------------------------------------------------------


def unrecorded(result: dict[str, Any], misses: tuple[Miss, ...]) -> list[str]:
    """The misses of now that the recorded rules arm did not have (a recorded partial miss may
    not turn complete)."""
    recorded = {
        (m["document"], m["type"], m["value"]): m["kind"] for m in result["rules"]["misses"]
    }
    found: list[str] = []
    for miss in misses:
        before = recorded.get((miss.document, miss.type, miss.value))
        if before is None or (before == "partial" and miss.kind == "complete"):
            found.append(f"{miss.document}: {miss.type} {miss.value} ({miss.kind})")
    return found


def write_result(path: Path, misses: tuple[Miss, ...]) -> dict[str, Any]:
    arm = {
        "misses": [
            {
                "document": m.document,
                "type": m.type,
                "value": m.value,
                "how": "text",
                "kind": m.kind,
            }
            for m in misses
        ]
    }
    result = {"schema": "redaction-blind-result/v1", "rules": arm, "rules+model": arm}
    path.write_text(json.dumps(result), encoding="utf-8")
    return result


@pytest.mark.skipif(
    not redaction_sets.RESULT_FILE.exists(), reason="the blind result is not recorded yet"
)
def test_the_rules_leak_nothing_that_the_recorded_blind_run_did_not(tmp_path: Path) -> None:
    patch = pytest.MonkeyPatch()
    patch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(tmp_path / "home"))
    try:
        score = score_set("blind", [RulesDetector()], tmp_path)
    finally:
        patch.undo()
    result = json.loads(redaction_sets.RESULT_FILE.read_text(encoding="utf-8"))
    assert unrecorded(result, score.misses) == []


def test_the_guard_passes_on_the_recorded_misses_and_names_a_new_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blind = write(tmp_path, good_file(), "blind.json")
    monkeypatch.setattr(redaction_sets, "BLIND_FILE", blind)
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(tmp_path / "home"))
    score = score_set("blind", [RulesDetector()], tmp_path)
    assert [m.value for m in score.misses] == ["Boris Venkataraman"]  # running text, no rule
    recorded = write_result(tmp_path / "result.json", score.misses)
    assert unrecorded(recorded, score.misses) == []
    nothing = write_result(tmp_path / "none.json", ())
    assert unrecorded(nothing, score.misses) == [
        "blind-form-en: PERSON Boris Venkataraman (complete)"
    ]


def test_a_recorded_partial_miss_may_not_turn_complete() -> None:
    now = (Miss("doc", False, "ADDRESS", "Jalan Kenanga 5", "complete"),)
    part = (Miss("doc", False, "ADDRESS", "Jalan Kenanga 5", "partial"),)
    result = {
        "rules": {"misses": [{"document": "doc", "type": "ADDRESS", "value": "Jalan Kenanga 5"}]}
    }
    result["rules"]["misses"][0]["kind"] = "partial"
    assert unrecorded(result, part) == []
    assert unrecorded(result, now) == ["doc: ADDRESS Jalan Kenanga 5 (complete)"]
