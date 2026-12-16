"""`agent_hooks`: reading, merging and writing an agent's settings file, with invented settings.

Nothing here touches a real `.claude` or `.codex` folder: every file lives under `tmp_path`.
"""

# pyright: reportUnknownVariableType=false, reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi import agent_hooks
from analyze_document_axi.agent_hooks import HOOK_ARGS, HookPlan
from analyze_document_axi.contracts import CliError

CMD = f"analyze-document-axi {HOOK_ARGS}"
WANTED = {"type": "command", "command": CMD, "timeout": 10}
RETRY = "analyze-document-axi setup --agent claude"
FORCE = f"{RETRY} --force"
OTHER_HOOK = {"hooks": [{"type": "command", "command": "echo hello-from-another-tool"}]}
RICH: dict[str, Any] = {
    "permissions": {"allow": ["Bash(ls:*)"], "deny": ["Read(./secrets/**)"]},
    "env": {"FOO": "bar", "BAZ": "1"},
    "model": "demo",
    "hooks": {
        "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "check.sh"}]}],
        "SessionStart": [OTHER_HOOK],
    },
    "zzz": [1, 2, {"deep": None}],
}


def _ours(entry: Any) -> bool:
    command = entry.get("command") if isinstance(entry, dict) else None
    return (
        isinstance(command, str)
        and "--quiet-empty" in command
        and ("analyze-document-axi" in command or "analyze_document_axi" in command)
    )


def strip_ours(document: dict[str, Any]) -> str:
    """H8: the settings without this tool's entries (and groups they emptied), key order kept."""
    doc = copy.deepcopy(document)
    hooks = doc.get("hooks")
    if isinstance(hooks, dict) and isinstance(hooks.get("SessionStart"), list):
        kept: list[Any] = []
        for group in hooks["SessionStart"]:
            inner = group.get("hooks") if isinstance(group, dict) else None
            if isinstance(inner, list):
                rest = [entry for entry in inner if not _ours(entry)]
                if len(rest) != len(inner) and not rest:
                    continue
                group = {**group, "hooks": rest}
            kept.append(group)
        hooks["SessionStart"] = kept
        if not kept:
            del hooks["SessionStart"]
        if not hooks:
            del doc["hooks"]
    return json.dumps(doc)


def plan(root: Path, *, agent: str = "claude", command: str = CMD, force: bool = False) -> HookPlan:
    return agent_hooks.plan_hook(
        agent, root, command, force=force, retry_command=RETRY, force_command=FORCE
    )


def settings(root: Path) -> Path:
    return agent_hooks.settings_path("claude", root)


def put(root: Path, content: str | bytes) -> Path:
    path = settings(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def put_json(root: Path, document: Any, **dumps: Any) -> Path:
    return put(root, json.dumps(document, **dumps))


def apply(root: Path, **kwargs: Any) -> tuple[HookPlan, dict[str, Any]]:
    """Plan, write and read back; asserts H8 against the file as it was."""
    path = settings(root)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    before = json.loads(text) if text.strip() else {}
    done = plan(root, **kwargs)
    agent_hooks.write_hook(done)
    after = json.loads(path.read_text(encoding="utf-8"))
    assert strip_ours(after) == strip_ours(before)  # H8
    return done, after


def ours_in(document: dict[str, Any]) -> list[Any]:
    return [
        entry
        for group in document["hooks"]["SessionStart"]
        for entry in group.get("hooks", [])
        if _ours(entry)
    ]


# --- fresh install, merge, formatting ----------------------------------------------------------


def test_settings_path_per_agent(tmp_path: Path) -> None:
    assert agent_hooks.settings_path("claude", tmp_path) == tmp_path / ".claude" / "settings.json"
    assert agent_hooks.settings_path("codex", tmp_path) == tmp_path / ".codex" / "hooks.json"


def test_fresh_install_creates_the_folder_and_the_file(tmp_path: Path) -> None:
    done, after = apply(tmp_path)
    assert done.status == "installed"
    assert done.path == (tmp_path / ".claude" / "settings.json").resolve()
    assert after == {"hooks": {"SessionStart": [{"hooks": [WANTED]}]}}
    text = settings(tmp_path).read_text(encoding="utf-8")
    assert text.endswith("}\n")
    assert text.startswith('{\n  "hooks"')  # two spaces for a new file


def test_codex_file(tmp_path: Path) -> None:
    done = plan(tmp_path, agent="codex")
    agent_hooks.write_hook(done)
    path = tmp_path / ".codex" / "hooks.json"
    assert done.path == path.resolve()
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "hooks": {"SessionStart": [{"hooks": [WANTED]}]}
    }


def test_planning_writes_nothing(tmp_path: Path) -> None:
    plan(tmp_path)
    assert not (tmp_path / ".claude").exists()


def test_rich_settings_keep_everything_and_the_other_hook_stays_first(tmp_path: Path) -> None:
    put_json(tmp_path, RICH, indent=2)
    done, after = apply(tmp_path)
    assert done.status == "installed"
    assert list(after) == list(RICH)
    assert list(after["hooks"]) == ["PreToolUse", "SessionStart"]
    assert after["hooks"]["SessionStart"] == [OTHER_HOOK, {"hooks": [WANTED]}]
    assert after["hooks"]["PreToolUse"] == RICH["hooks"]["PreToolUse"]
    assert after["permissions"] == RICH["permissions"]


def test_hooks_added_at_the_end_when_the_file_has_none(tmp_path: Path) -> None:
    put_json(tmp_path, {"env": {"A": "1"}, "model": "demo"}, indent=2)
    _, after = apply(tmp_path)
    assert list(after) == ["env", "model", "hooks"]


def test_a_matcher_group_is_kept_as_it_is(tmp_path: Path) -> None:
    group = {"matcher": "startup", "hooks": [{"type": "command", "command": "x"}]}
    put_json(tmp_path, {"hooks": {"SessionStart": [group]}}, indent=2)
    _, after = apply(tmp_path)
    assert after["hooks"]["SessionStart"][0] == group


def test_the_users_own_home_command_is_not_this_tools_entry(tmp_path: Path) -> None:
    mine = {"hooks": [{"type": "command", "command": "analyze-document-axi home"}]}
    put_json(tmp_path, {"hooks": {"SessionStart": [mine]}}, indent=2)
    done, after = apply(tmp_path)
    assert done.status == "installed"
    assert after["hooks"]["SessionStart"] == [mine, {"hooks": [WANTED]}]


@pytest.mark.parametrize("indent", [4, "\t", 1])
def test_indentation_is_kept(tmp_path: Path, indent: int | str) -> None:
    put_json(tmp_path, RICH, indent=indent)
    apply(tmp_path)
    text = settings(tmp_path).read_text(encoding="utf-8")
    unit = indent if isinstance(indent, str) else " " * indent
    assert text.splitlines()[1] == f'{unit}"permissions": {{'
    assert text.endswith("}")  # json.dumps(indent=...) had no final newline


def test_final_newline_is_kept_or_absent_as_before(tmp_path: Path) -> None:
    put(tmp_path, json.dumps(RICH, indent=2) + "\n")
    apply(tmp_path)
    assert settings(tmp_path).read_text(encoding="utf-8").endswith("}\n")
    put(tmp_path, json.dumps(RICH, indent=2))
    apply(tmp_path)
    assert settings(tmp_path).read_text(encoding="utf-8").endswith("}")
    assert not settings(tmp_path).read_text(encoding="utf-8").endswith("\n")


def test_windows_line_ends_are_kept(tmp_path: Path) -> None:
    put(tmp_path, json.dumps(RICH, indent=2).replace("\n", "\r\n") + "\r\n")
    apply(tmp_path)
    data = settings(tmp_path).read_bytes()
    assert data.endswith(b"}\r\n")
    assert data.count(b"\n") == data.count(b"\r\n")


def test_a_one_line_file_gets_two_spaces(tmp_path: Path) -> None:
    put(tmp_path, '{"env": {"A": "1"}}')
    apply(tmp_path)
    assert settings(tmp_path).read_text(encoding="utf-8").splitlines()[1] == '  "env": {'


def test_non_ascii_text_is_written_as_it_is(tmp_path: Path) -> None:
    put_json(tmp_path, {"note": "caf\u00e9 \u65e5\u672c"}, indent=2, ensure_ascii=False)
    apply(tmp_path)
    assert "caf\u00e9 \u65e5\u672c" in settings(tmp_path).read_text(encoding="utf-8")


@pytest.mark.parametrize("content", ["", "  \n\t\n"])
def test_an_empty_file_is_a_file_without_settings(tmp_path: Path, content: str) -> None:
    put(tmp_path, content)
    done, after = apply(tmp_path)
    assert done.status == "installed"
    assert after == {"hooks": {"SessionStart": [{"hooks": [WANTED]}]}}


# --- files that cannot be read safely (H2, H3) -------------------------------------------------

DUPLICATE_DEPTH_1 = '{"env": {"A": "1"}, "env": {"B": "2"}}'
DUPLICATE_DEPTH_3 = '{"a": {"b": {"c": 1, "c": 2}}}'


@pytest.mark.parametrize(
    ("content", "cause"),
    [
        (b'{\n  // a comment\n  "env": {}\n}\n', "Expecting"),
        (b'["not", "an", "object"]\n', "JSON object"),
        (b"null", "JSON object"),
        (b'{"env": {"A": "1"},}', "Expecting"),
        (DUPLICATE_DEPTH_1.encode(), "occurs twice"),
        (DUPLICATE_DEPTH_3.encode(), "occurs twice"),
        (b'{"name": "caf\xe9"}', "utf-8"),
        (b"\xef\xbb\xbf{}", "BOM"),
    ],
)
@pytest.mark.parametrize("force", [False, True])
def test_a_file_that_cannot_be_read_is_refused_and_left_alone(
    tmp_path: Path, content: bytes, cause: str, force: bool
) -> None:
    path = put(tmp_path, content)
    with pytest.raises(CliError) as caught:
        plan(tmp_path, force=force)
    assert caught.value.code == 1
    assert caught.value.message.startswith(f"cannot read {path.resolve()}:")
    assert cause in caught.value.message
    assert caught.value.help == [f"Fix the file by hand, then run `{RETRY}` again"]
    assert path.read_bytes() == content


@pytest.mark.parametrize(
    ("document", "what"),
    [
        ({"hooks": []}, "`hooks` is not an object"),
        ({"hooks": None}, "`hooks` is not an object"),
        ({"hooks": "x"}, "`hooks` is not an object"),
        ({"hooks": {"SessionStart": {"hooks": []}}}, "`hooks.SessionStart` is not a list"),
        ({"hooks": {"SessionStart": None}}, "`hooks.SessionStart` is not a list"),
    ],
)
@pytest.mark.parametrize("force", [False, True])
def test_hooks_of_a_wrong_type_are_refused(
    tmp_path: Path, document: dict[str, Any], what: str, force: bool
) -> None:
    path = put_json(tmp_path, document, indent=2)
    before = path.read_bytes()
    with pytest.raises(CliError) as caught:
        plan(tmp_path, force=force)
    assert caught.value.code == 1
    assert caught.value.message == f"cannot update {path.resolve()}: {what}"
    assert caught.value.help == [f"Fix the file by hand, then run `{RETRY}` again"]
    assert path.read_bytes() == before


def test_a_group_that_is_not_an_object_is_left_alone(tmp_path: Path) -> None:
    groups = ["text", 3, None, {"matcher": "x"}, {"hooks": "no"}, {"hooks": [None, "y", 4]}]
    put_json(tmp_path, {"hooks": {"SessionStart": groups}}, indent=2)
    done, after = apply(tmp_path)
    assert done.status == "installed"
    assert after["hooks"]["SessionStart"] == [*groups, {"hooks": [WANTED]}]


def test_a_settings_path_that_is_a_folder_or_under_a_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / ".claude" / "settings.json").mkdir(parents=True)
    with pytest.raises(CliError, match="not a file"):
        plan(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    (other / ".claude").write_text("a file where the folder should be", encoding="utf-8")
    with pytest.raises(CliError, match="is not a folder"):
        plan(other)


# --- repeat, update, edited entries (H5, H6) ---------------------------------------------------


def test_a_second_plan_is_already_installed_and_has_no_data(tmp_path: Path) -> None:
    apply(tmp_path)
    before = settings(tmp_path).read_bytes()
    again = plan(tmp_path)
    assert again.status == "already installed"
    assert again.data is None
    agent_hooks.write_hook(again)
    assert settings(tmp_path).read_bytes() == before


def test_another_executable_path_updates_the_one_entry(tmp_path: Path) -> None:
    put_json(tmp_path, RICH, indent=2)
    apply(tmp_path, command=f"C:/old/analyze-document-axi.exe {HOOK_ARGS}")
    done, after = apply(tmp_path)
    assert done.status == "updated"
    assert ours_in(after) == [WANTED]
    assert len(after["hooks"]["SessionStart"]) == 2


@pytest.mark.parametrize(
    "program",
    [
        "C:/old/analyze-document-axi.exe",
        '"C:/my tools/analyze-document-axi.exe"',
        "/usr/bin/python3 /opt/analyze_document_axi/cli.py",
        '"C:/my py/python.exe" "C:/my src/analyze_document_axi/cli.py"',
    ],
)
def test_every_form_an_install_writes_is_updated(tmp_path: Path, program: str) -> None:
    entry = {**WANTED, "command": f"{program} {HOOK_ARGS}"}
    path = settings(tmp_path)
    path.parent.mkdir()
    path.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [entry]}]}}), "utf-8")
    assert plan(tmp_path).status == "updated"


@pytest.mark.parametrize(
    "program",
    [
        "ANALYZE_DOCUMENT_AXI_HOME=D:/store analyze-document-axi",
        "cd docs && analyze-document-axi",
        "cd docs;analyze-document-axi",
        "uvx analyze-document-axi",
    ],
)
def test_a_command_with_something_before_the_tool_is_an_edit(tmp_path: Path, program: str) -> None:
    entry = {**WANTED, "command": f"{program} {HOOK_ARGS}"}
    path = settings(tmp_path)
    path.parent.mkdir()
    path.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [entry]}]}}), "utf-8")
    before = path.read_bytes()
    with pytest.raises(CliError, match="was changed since it was installed"):
        plan(tmp_path)
    assert path.read_bytes() == before
    assert plan(tmp_path, force=True).status == "updated"


def test_an_unchanged_older_install_with_another_name_is_updated(tmp_path: Path) -> None:
    old = f"python C:/x/analyze_document_axi/cli.py {HOOK_ARGS}"
    put_json(
        tmp_path,
        {
            "hooks": {
                "SessionStart": [{"hooks": [{"type": "command", "command": old, "timeout": 10}]}]
            }
        },
        indent=2,
    )
    done, after = apply(tmp_path)
    assert done.status == "updated"
    assert ours_in(after) == [WANTED]


def entry_file(tmp_path: Path, entries: list[dict[str, Any]], groups: int = 1) -> Path:
    """One group per entry (`groups` > 1) or all entries in one group, plus another tool's hook."""
    session = [{"hooks": [entry]} for entry in entries] if groups > 1 else [{"hooks": entries}]
    return put_json(tmp_path, {"hooks": {"SessionStart": [OTHER_HOOK, *session]}}, indent=2)


@pytest.mark.parametrize(
    "entry",
    [
        {**WANTED, "timeout": 30},
        {**WANTED, "statusMessage": "loading"},
        {**WANTED, "command": f"{CMD} --extra"},
        {**WANTED, "command": f"{CMD.replace('2000', '3000')}"},
        {"type": "command", "command": CMD},
        {**WANTED, "type": "prompt"},
    ],
)
def test_an_edited_entry_is_refused_without_force_and_replaced_with_it(
    tmp_path: Path, entry: dict[str, Any]
) -> None:
    path = entry_file(tmp_path, [entry])
    before = path.read_bytes()
    with pytest.raises(CliError) as caught:
        plan(tmp_path)
    assert caught.value.code == 1
    assert caught.value.message == (
        f"{path.resolve()} holds a SessionStart hook of analyze-document-axi "
        "that was changed since it was installed"
    )
    assert caught.value.help == [
        f"Run `{FORCE}` to replace it",
        "--force replaces this tool's hook entry only; every other setting stays as it is",
    ]
    assert path.read_bytes() == before
    done, after = apply(tmp_path, force=True)
    assert done.status == "updated"
    assert ours_in(after) == [WANTED]
    assert after["hooks"]["SessionStart"] == [OTHER_HOOK, {"hooks": [WANTED]}]


@pytest.mark.parametrize("groups", [1, 2])
def test_two_entries_are_refused_without_force_and_become_one_with_it(
    tmp_path: Path, groups: int
) -> None:
    path = entry_file(tmp_path, [WANTED, dict(WANTED)], groups)
    before = path.read_bytes()
    with pytest.raises(CliError) as caught:
        plan(tmp_path)
    assert caught.value.message == (
        f"{path.resolve()} holds 2 SessionStart hooks of analyze-document-axi"
    )
    assert caught.value.help[0] == f"Run `{FORCE}` to replace it"
    assert path.read_bytes() == before
    done, after = apply(tmp_path, force=True)
    assert done.status == "updated"
    assert ours_in(after) == [WANTED]
    assert after["hooks"]["SessionStart"] == [OTHER_HOOK, {"hooks": [WANTED]}]


def test_force_removes_an_emptied_group_and_keeps_the_others(tmp_path: Path) -> None:
    shared = {"hooks": [WANTED, {"type": "command", "command": "keep-me"}], "matcher": "m"}
    put_json(
        tmp_path,
        {
            "hooks": {
                "SessionStart": [
                    {"hooks": [{**WANTED, "timeout": 99}]},
                    OTHER_HOOK,
                    {"hooks": [dict(WANTED)]},
                    shared,
                    {"hooks": []},
                ]
            }
        },
        indent=2,
    )
    done, after = apply(tmp_path, force=True)
    assert done.status == "updated"
    assert after["hooks"]["SessionStart"] == [
        {"hooks": [WANTED]},
        OTHER_HOOK,
        {"hooks": [{"type": "command", "command": "keep-me"}], "matcher": "m"},
        {"hooks": []},
    ]


def test_force_on_a_good_install_changes_nothing(tmp_path: Path) -> None:
    apply(tmp_path)
    again = plan(tmp_path, force=True)
    assert again.status == "already installed"
    assert again.data is None


# --- hook_command (H1) -------------------------------------------------------------------------


def tools(tmp_path: Path, *parts: str) -> Path:
    return Path(tmp_path.anchor).joinpath("tools", *parts)


def test_the_name_is_used_when_it_resolves_to_the_running_executable(tmp_path: Path) -> None:
    exe = tools(tmp_path, "analyze-document-axi")
    assert agent_hooks.hook_command(str(exe), lambda _name: str(exe)) == CMD


def test_the_name_matches_with_or_without_exe(tmp_path: Path) -> None:
    exe = tools(tmp_path, "analyze-document-axi.exe")
    assert agent_hooks.hook_command(str(exe.with_suffix("")), lambda _n: str(exe)) == CMD


def test_a_bare_name_is_the_name(tmp_path: Path) -> None:
    assert agent_hooks.hook_command("analyze-document-axi", lambda _n: "/bin/x") == CMD


def test_the_absolute_path_is_used_when_the_name_is_not_on_path(tmp_path: Path) -> None:
    exe = tools(tmp_path, "bin", "analyze-document-axi.exe")
    command = agent_hooks.hook_command(str(exe), lambda _name: None)
    assert command == f"{exe.as_posix()} {HOOK_ARGS}"
    assert "\\" not in command


def test_another_executable_on_path_does_not_count(tmp_path: Path) -> None:
    exe = tools(tmp_path, "mine", "analyze-document-axi")
    other = tools(tmp_path, "other", "analyze-document-axi")
    command = agent_hooks.hook_command(str(exe), lambda _name: str(other))
    assert command == f"{exe.as_posix()} {HOOK_ARGS}"


def test_a_path_with_a_space_is_quoted(tmp_path: Path) -> None:
    exe = tools(tmp_path, "my tools", "analyze-document-axi")
    command = agent_hooks.hook_command(str(exe), lambda _name: None)
    assert command == f'"{exe.as_posix()}" {HOOK_ARGS}'


def test_a_python_script_runs_through_the_interpreter(tmp_path: Path) -> None:
    script = tools(tmp_path, "src", "run.py")
    command = agent_hooks.hook_command(str(script), lambda _name: "/bin/analyze-document-axi")
    python = Path(sys.executable).as_posix()
    python = f'"{python}"' if " " in python else python
    assert command == f"{python} {script.as_posix()} {HOOK_ARGS}"
    spaced = tools(tmp_path, "my src", "run.py")
    assert f'"{spaced.as_posix()}" {HOOK_ARGS}' in agent_hooks.hook_command(str(spaced))


def test_the_default_lookup_is_the_real_path(tmp_path: Path) -> None:
    exe = tools(tmp_path, "nowhere", "analyze-document-axi")
    command = agent_hooks.hook_command(str(exe))
    assert command.endswith(HOOK_ARGS)
    assert "analyze-document-axi" in command


# --- links and write_hook ----------------------------------------------------------------------


def test_a_linked_settings_file_stays_a_link(tmp_path: Path) -> None:
    real = tmp_path / "dotfiles" / "claude-settings.json"
    real.parent.mkdir()
    real.write_text(json.dumps(RICH, indent=2) + "\n", encoding="utf-8")
    root = tmp_path / "project"
    (root / ".claude").mkdir(parents=True)
    link = root / ".claude" / "settings.json"
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create links")
    done, after = apply(root)
    assert done.path == real.resolve()
    assert link.is_symlink()
    assert json.loads(real.read_text(encoding="utf-8")) == after
    assert ours_in(after) == [WANTED]


def test_write_hook_without_data_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / ".claude" / "settings.json"
    agent_hooks.write_hook(HookPlan("claude", path, "already installed", None))
    assert not path.parent.exists()
