from pathlib import Path

import pytest

from analyze_document_axi import contracts
from analyze_document_axi.contracts import CliError, block_id, est_tokens, read_json, write_json

SHA = "ab" * 32
BBOX = (72.0, 100.0, 360.0, 112.0)


def test_block_id_is_deterministic_and_shaped() -> None:
    first = block_id(SHA, 3, 2, BBOX)
    assert first == block_id(SHA, 3, 2, list(BBOX))
    assert first.startswith("b")
    assert len(first) == 13
    int(first[1:], 16)  # hex digits only


@pytest.mark.parametrize(
    ("sha", "page", "order", "bbox"),
    [
        ("cd" * 32, 3, 2, BBOX),
        (SHA, 4, 2, BBOX),
        (SHA, 3, 3, BBOX),
        (SHA, 3, 2, (72.1, 100.0, 360.0, 112.0)),
        (SHA, 3, 2, (72.0, 100.1, 360.0, 112.0)),
        (SHA, 3, 2, (72.0, 100.0, 360.1, 112.0)),
        (SHA, 3, 2, (72.0, 100.0, 360.0, 112.1)),
    ],
)
def test_block_id_changes_with_each_input(
    sha: str, page: int, order: int, bbox: tuple[float, float, float, float]
) -> None:
    assert block_id(sha, page, order, bbox) != block_id(SHA, 3, 2, BBOX)


def test_block_id_changes_with_the_id_version(monkeypatch: pytest.MonkeyPatch) -> None:
    before = block_id(SHA, 1, 0, BBOX)
    monkeypatch.setattr(contracts, "ID_SCHEMA", contracts.ID_SCHEMA + 1)
    assert block_id(SHA, 1, 0, BBOX) != before


def test_block_id_does_not_change_with_extract_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    before = block_id(SHA, 1, 0, BBOX)
    monkeypatch.setattr(contracts, "EXTRACT_SCHEMA", contracts.EXTRACT_SCHEMA + 1)
    assert block_id(SHA, 1, 0, BBOX) == before


def test_block_id_rounds_to_one_decimal() -> None:
    assert block_id(SHA, 1, 0, (72.01, 100.0, 360.0, 112.0)) == block_id(SHA, 1, 0, BBOX)


def test_est_tokens_rounds_up() -> None:
    assert est_tokens("") == 0
    assert est_tokens("abcd") == 1
    assert est_tokens("abcde") == 2


def test_cli_error_carries_message_help_and_code() -> None:
    err = CliError("boom", help=["Run `x`"], code=2)
    assert (err.message, err.help, err.code) == ("boom", ["Run `x`"], 2)
    assert str(err) == "boom"
    assert CliError("plain").code == 1


def test_write_json_round_trips_and_leaves_no_temp_file(tmp_path: Path) -> None:
    target = tmp_path / "deep" / "blocks.json"
    write_json(target, {"text": "café ✓", "n": [1, 2]})
    assert read_json(target) == {"text": "café ✓", "n": [1, 2]}
    assert [p.name for p in target.parent.iterdir()] == ["blocks.json"]


def test_write_json_replaces_an_existing_file_completely(tmp_path: Path) -> None:
    target = tmp_path / "a.json"
    write_json(target, {"big": "x" * 1000})
    write_json(target, {"small": 1})
    assert read_json(target) == {"small": 1}


def test_write_json_failure_keeps_old_file_and_leaves_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "a.json"
    write_json(target, {"old": True})
    with pytest.raises(TypeError):
        write_json(target, {"bad": object()})  # not serialisable
    assert read_json(target) == {"old": True}
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]


def test_write_json_failed_replace_removes_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "a.json"
    write_json(target, {"old": True})

    def fail(src: Path, dst: Path) -> None:
        raise OSError("disk gone")

    monkeypatch.setattr(contracts, "_replace", fail)
    with pytest.raises(OSError, match="disk gone"):
        write_json(target, {"new": True})
    assert read_json(target) == {"old": True}
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]
