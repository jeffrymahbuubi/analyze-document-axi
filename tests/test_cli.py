import argparse
import importlib.util
import sys
import types
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi._version import __version__
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import CliError, Payload, est_tokens
from analyze_document_axi.output import BIN
from helpers import run_cli


def _fake_module(calls: list[str]) -> types.ModuleType:
    module = types.ModuleType("fake_rows")

    def configure(parser: argparse.ArgumentParser) -> None:
        parser.epilog = f"examples:\n  {BIN} fake 3f2a\n  {BIN} fake 3f2a --count 5\n"
        parser.add_argument("job")
        parser.add_argument("--count", type=int, default=3, metavar="N", help="rows")

    def run(args: argparse.Namespace) -> Payload:
        calls.append(args.job)
        n: int = args.count
        if args.job == "boom":
            raise RuntimeError("something\nbroke")
        if args.job == "fail":
            raise CliError("no such thing", help=[f"Run `{BIN}` to start"])
        rows = [{"id": f"r{i}", "text": "x" * 40} for i in range(n)]
        return Payload(data={"job": args.job, "rows": rows}, rows_key="rows", total=n)

    module.SUMMARY = "A fake command"  # pyright: ignore[reportAttributeAccessIssue]
    module.configure = configure  # pyright: ignore[reportAttributeAccessIssue]
    module.run = run  # pyright: ignore[reportAttributeAccessIssue]
    return module


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Registers a `fake` command that records the jobs it was run with."""
    seen: list[str] = []
    monkeypatch.setitem(sys.modules, "fake_rows", _fake_module(seen))
    monkeypatch.setitem(COMMANDS, "fake", "fake_rows")
    return seen


def test_version_flags(capsys: pytest.CaptureFixture[str]) -> None:
    for flag in ("-v", "-V", "--version"):
        assert cli.run([flag]) == 0
        assert capsys.readouterr().out == f"{__version__}\n"


def test_top_help_lists_commands(capsys: pytest.CaptureFixture[str], calls: list[str]) -> None:
    code, doc = run_cli(["--help"], capsys)
    assert code == 0
    names = [row["name"] for row in doc["commands"]]
    assert names == list(COMMANDS)
    fake = next(row for row in doc["commands"] if row["name"] == "fake")
    assert fake["summary"] == "A fake command"
    assert doc["description"]
    assert calls == []


def test_command_help_shows_only_its_flags_and_examples(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code, doc = run_cli(["fake", "--help"], capsys)
    assert code == 0
    assert doc["command"] == "fake"
    flags = {row["flag"]: row for row in doc["flags"]}
    assert "--count N" in flags
    assert flags["--count N"]["default"] == "3"
    assert "--max-tokens N" in flags
    assert flags["--max-tokens N"]["default"] == "4000"
    assert "-h, --help" in flags
    assert 1 <= len(doc["examples"]) <= 3
    assert all(line.startswith(BIN) for line in doc["examples"])
    assert calls == []  # help never runs the command


def test_real_commands_have_one_to_three_examples(capsys: pytest.CaptureFixture[str]) -> None:
    for name, module in COMMANDS.items():
        if importlib.util.find_spec(module) is None:
            continue  # a command of a later unit that is not merged yet
        code, doc = run_cli([name, "--help"], capsys)
        assert code == 0
        assert 1 <= len(doc["examples"]) <= 3
        assert all(line.startswith(BIN) for line in doc["examples"])


def test_result_is_one_toon_document_within_budget(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code, doc = run_cli(["fake", "3f2a", "--count", "400", "--max-tokens", "800"], capsys)
    assert code == 0
    shown = len(doc["rows"])
    assert 0 < shown < 400
    assert doc["count"] == f"{shown} of 400 total"
    assert f"--offset {shown}" in doc["help"][0]
    assert calls == ["3f2a"]


def test_output_budget_applies_to_stdout(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    assert cli.run(["fake", "x", "--count", "400", "--max-tokens", "500"]) == 0
    out = capsys.readouterr().out
    assert out.endswith("\n")
    assert est_tokens(out) <= 500


@pytest.mark.parametrize("value", ["100", "20001", "abc", "-5"])
def test_budget_out_of_range_is_usage_error(
    value: str, capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code, doc = run_cli(["fake", "x", "--max-tokens", value], capsys)
    assert code == 2
    assert "--max-tokens" in doc["error"]
    assert doc["help"]
    assert calls == []


def test_budget_bounds_are_accepted(capsys: pytest.CaptureFixture[str], calls: list[str]) -> None:
    assert run_cli(["fake", "x", "--max-tokens", "500"], capsys)[0] == 0
    assert run_cli(["fake", "x", "--max-tokens", "20000"], capsys)[0] == 0


def test_unknown_command(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["serach", "x"], capsys)
    assert code == 2
    assert "serach" in doc["error"]
    assert any(name in doc["help"][0] for name in COMMANDS)


def test_unknown_top_level_flag(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["--bogus"], capsys)
    assert code == 2
    assert doc["error"] == "unknown flag --bogus"


def test_misspelled_flag_names_it_and_lists_valid_flags(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code, doc = run_cli(["fake", "3f2a", "--cuont", "5"], capsys)
    assert code == 2
    assert doc["error"] == "unknown flag --cuont for fake"
    assert "--count" in doc["help"][0]
    assert calls == []  # rejected before the command ran


def test_misspelled_flag_with_equals_value(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code, doc = run_cli(["fake", "3f2a", "--cuont=5"], capsys)
    assert code == 2
    assert doc["error"] == "unknown flag --cuont for fake"


def test_flag_abbreviations_are_not_accepted(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code, doc = run_cli(["fake", "3f2a", "--cou", "5"], capsys)
    assert code == 2
    assert "--cou" in doc["error"]


def test_extra_argument(capsys: pytest.CaptureFixture[str], calls: list[str]) -> None:
    code, doc = run_cli(["fake", "3f2a", "extra"], capsys)
    assert code == 2
    assert doc["error"] == "unexpected argument extra for fake"


def test_missing_argument(capsys: pytest.CaptureFixture[str], calls: list[str]) -> None:
    code, doc = run_cli(["fake"], capsys)
    assert code == 2
    assert "job" in doc["error"]


def test_bad_option_value_is_usage_error(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code, _ = run_cli(["fake", "x", "--count", "many"], capsys)
    assert code == 2


def test_cli_error_becomes_error_document(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code, doc = run_cli(["fake", "fail"], capsys)
    assert code == 1
    assert doc == {"error": "no such thing", "help": [f"Run `{BIN}` to start"]}


def test_unexpected_exception_is_one_line_without_trace(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    code = cli.run(["fake", "boom"])
    captured = capsys.readouterr()
    doc = toon_format.loads(captured.out.strip())
    assert code == 1
    assert doc["error"] == "RuntimeError: something broke"
    assert doc["help"]
    assert "Traceback" not in captured.out + captured.err


def test_debug_env_prints_traceback_to_stderr(
    capsys: pytest.CaptureFixture[str], calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_DEBUG", "1")
    assert cli.run(["fake", "boom"]) == 1
    captured = capsys.readouterr()
    assert "Traceback" in captured.err
    assert "Traceback" not in captured.out


def test_no_arguments_opens_the_home_view(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli([], capsys)
    assert code == 0
    assert doc["message"] == "0 documents indexed"


def test_stdout_is_utf8_even_for_odd_text(
    capsys: pytest.CaptureFixture[str], calls: list[str]
) -> None:
    assert cli.run(["fake", "café-✓"]) == 0
    doc: dict[str, Any] = toon_format.loads(capsys.readouterr().out.strip())
    assert doc["job"] == "café-✓"


def test_misspelled_flag_on_the_page_command(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # the store is empty: the flag is rejected before any job lookup
    code, doc = run_cli(["page", "3f2a", "--pgae", "3"], capsys)
    assert code == 2
    assert doc["error"] == "unknown flag --pgae for page"
    for flag in ("--page", "--label", "--cursor", "--furniture"):
        assert flag in doc["help"][0]
    assert "--depth" not in doc["help"][0]


def test_page_help_lists_no_flag_of_another_command(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["page", "--help"], capsys)
    assert code == 0
    listed = " ".join(row["flag"] for row in doc["flags"])
    assert "--page" in listed
    for other in ("--depth", "--fields", "--force"):
        assert other not in listed
