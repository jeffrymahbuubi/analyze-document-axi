"""What the rules leave of five invented sets, asserted exactly, and the blind guards.

`score_set` runs the real pipeline with the rules only. `fresh` is the set whose labelled values
the rules were first written against, `dev` and `heldout` are the two older sets. The two blind
sets are development sets now: the misses of their recorded runs were used to write the rules,
so they are asserted exactly like the others and their numbers do not show how the rules do on
new documents. The guard is written once for a blind set name and runs for every blind set whose
result has been recorded (it is skipped until then); after that no value may leave the rules that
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
    "blind": ((0, 0, 68), (11, 0, 29), (136, 136), 0, 88),
    "blind2": ((11, 0, 150), (31, 0, 66), (443, 448), 4, 183),
}
RUNNING_TEXT_ONLY = ("dev", "heldout", "fresh", "blind")  # every miss of these is running text
# per `how` code of the second blind set: complete, partial, values
BLIND2_HOW = {
    "label": (7, 0, 94),
    "column": (3, 0, 21),
    "shape": (1, 0, 35),
    "cue": (8, 0, 31),
    "text": (23, 0, 35),
}


def numbers(score: SetScore) -> Row:
    return (score.labelled, score.unlabelled, score.keep, score.extra, score.entities)


@pytest.fixture(scope="module")
def rules_scores(tmp_path_factory: pytest.TempPathFactory) -> dict[str, SetScore]:
    """The rules arm on the four sets, scored once."""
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


def test_the_first_blind_set_is_asserted_like_the_others(
    rules_scores: dict[str, SetScore],
) -> None:
    blind = rules_scores["blind"]
    assert numbers(blind) == RULES["blind"]
    assert blind.labelled[:2] == (0, 0)
    assert blind.unlabelled[:2] == (11, 0)
    assert blind.keep == (136, 136) and blind.lost == ()
    assert blind.extra == 0 and blind.extras == ()
    assert blind.entities == 88


def test_the_second_blind_set_is_asserted_like_the_others(
    rules_scores: dict[str, SetScore],
) -> None:
    blind2 = rules_scores["blind2"]
    assert numbers(blind2) == RULES["blind2"]
    assert blind2.labelled[:2] == (11, 0)
    assert blind2.unlabelled[:2] == (31, 0)
    assert blind2.keep == (443, 448) and len(blind2.lost) == 5
    assert blind2.extra == 4 and len(blind2.extras) == 4
    assert blind2.entities == 183


def test_the_marked_misses_of_the_second_blind_set_per_how_code(
    rules_scores: dict[str, SetScore],
) -> None:
    """Every miss is complete; the marked ones are counted by how their value is introduced."""
    score = rules_scores["blind2"]
    how = redaction_sets.how_of("blind2")
    counts = {code: [0, 0, 0] for code in BLIND2_HOW}
    for code in how.values():
        counts[code][2] += 1
    for miss in score.misses:
        counts[how[(miss.document, miss.type, miss.value)]][
            0 if miss.kind == "complete" else 1
        ] += 1
    assert {code: tuple(found) for code, found in counts.items()} == BLIND2_HOW
    marked = ("label", "column", "shape")
    assert sum(counts[code][0] for code in marked) == score.labelled[0]


@pytest.mark.parametrize("name", RUNNING_TEXT_ONLY)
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


def write_result(path: Path, misses: tuple[Miss, ...], schema: str = "v1") -> dict[str, Any]:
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
    result = {"schema": f"redaction-blind-result/{schema}", "rules": arm, "rules+model": arm}
    path.write_text(json.dumps(result), encoding="utf-8")
    return result


def guard(name: str, folder: Path) -> list[str]:
    """What the rules leave of the blind set `name` now that its recorded run did not leave."""
    result = json.loads(redaction_sets.result_file(name).read_text(encoding="utf-8"))
    patch = pytest.MonkeyPatch()
    patch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(folder / "home"))
    try:
        score = score_set(name, [RulesDetector()], folder)
    finally:
        patch.undo()
    return unrecorded(result, score.misses)


@pytest.mark.parametrize("name", redaction_sets.BLIND_SETS)
def test_the_rules_leak_nothing_that_the_recorded_blind_run_did_not(
    name: str, tmp_path: Path
) -> None:
    if not redaction_sets.result_file(name).exists():
        pytest.skip(f"the result of the blind set {name!r} is not recorded yet")
    assert guard(name, tmp_path) == []


def blind_files_in(tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the files and the result of the blind set `name` at temporary ones; the first
    document of `good_file` goes to the English file, the second to the Indonesian one."""
    result = tmp_path / f"{name}_result.json"
    if name == "blind":
        monkeypatch.setattr(redaction_sets, "BLIND_FILE", write(tmp_path, good_file(), "b.json"))
        monkeypatch.setattr(redaction_sets, "RESULT_FILE", result)
    else:
        documents = good_file()["documents"]
        files = (
            write(tmp_path, {"documents": [documents[1]]}, "b2_id.json"),
            write(tmp_path, {"documents": [documents[0]]}, "b2_en.json"),
        )
        monkeypatch.setattr(redaction_sets, "BLIND2_FILES", files)
        monkeypatch.setattr(redaction_sets, "RESULT2_FILE", result)
    return result


@pytest.mark.parametrize("name", redaction_sets.BLIND_SETS)
def test_the_guard_passes_on_the_recorded_misses_and_names_a_new_one(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = blind_files_in(tmp_path, name, monkeypatch)
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(tmp_path / "home"))
    score = score_set(name, [RulesDetector()], tmp_path)
    assert [m.value for m in score.misses] == ["Boris Venkataraman"]  # running text, no rule
    schema = "v1" if name == "blind" else "v2"
    recorded = write_result(result, score.misses, schema)
    assert unrecorded(recorded, score.misses) == []
    assert guard(name, tmp_path / "again") == []
    write_result(result, (), schema)
    assert guard(name, tmp_path / "third") == [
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
