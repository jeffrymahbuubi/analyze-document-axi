"""The SessionStart hook of `setup --agent`: plan a change to a settings file, then write it.

A settings file belongs to the user and to other tools, so it is merged, never regenerated: every
other key, hook and value keeps its value and its place, and the indentation and line ends of the
file are kept. A file that cannot be read safely (not UTF-8 JSON, not an object, a key twice,
`hooks` of the wrong type) is refused and left as it is, with or without `--force`.
Imports `contracts`, `safe_files` and the standard library only.
"""

import json
import os
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from analyze_document_axi import safe_files
from analyze_document_axi.contracts import CliError

AGENTS = ("claude", "codex")
HOOK_ARGS = "home --quiet-empty --max-tokens 2000"
KNOWN_HOOK_ARGS = (HOOK_ARGS,)  # every argument string a version of this tool wrote
HOOK_TIMEOUT = 10  # seconds

_BIN = "analyze-document-axi"
_NAMES = (_BIN, "analyze_document_axi")
_QUIET = "--quiet-empty"
_FILES = {"claude": (".claude", "settings.json"), "codex": (".codex", "hooks.json")}
_EXE_SUFFIXES = ("", ".exe")
# What `hook_command` writes before the arguments: one executable, or an interpreter and a `.py`
# script. `NAME=value` or `cd x &&` in front of the tool is the user's edit, not an install.
_PROGRAM = re.compile(r"""(?:"[^"]+"|[^\s"=&|;]+)(?: (?:"[^"]+\.py"|[^\s"]+\.py))? """)

Status = Literal["installed", "updated", "already installed"]
Entry = dict[str, Any]


@dataclass(frozen=True)
class HookPlan:
    agent: str
    path: Path  # resolved: links followed
    status: Status
    data: bytes | None  # the new file bytes; None when nothing is written


def hook_command(argv0: str, which: Callable[[str], str | None] | None = None) -> str:
    """The command line the hook runs, built from how this tool was started (`sys.argv[0]`)."""
    find = which if which is not None else shutil.which
    path = Path(argv0).absolute()
    if path.suffix.lower() == ".py":
        return f"{_path_text(Path(sys.executable))} {_path_text(path)} {HOOK_ARGS}"
    found = find(_BIN)
    if found is not None:
        bare = Path(argv0).name == argv0 and Path(argv0).stem.lower() == _BIN
        if bare or _same_executable(Path(found), path):
            return f"{_BIN} {HOOK_ARGS}"
    return f"{_path_text(path)} {HOOK_ARGS}"


def settings_path(agent: str, root: Path) -> Path:
    """`.claude/settings.json` or `.codex/hooks.json` below `root`."""
    folder, name = _FILES[agent]
    return root / folder / name


def plan_hook(
    agent: str,
    root: Path,
    command: str,
    *,
    force: bool,
    retry_command: str,
    force_command: str,
) -> HookPlan:
    """Read the settings file of `agent` below `root` and decide what to write; writes nothing."""
    path = settings_path(agent, root).resolve()
    text = _read(path, retry_command)
    document = _parse(path, text, retry_command)
    session = _session_list(path, document, retry_command)
    ours = [
        (group, index) for group in session for index, entry in _entries(group) if _is_ours(entry)
    ]
    wanted: Entry = {"type": "command", "command": command, "timeout": HOOK_TIMEOUT}

    if not ours:
        status: Status = "installed"
        session.append({"hooks": [wanted]})
    elif len(ours) == 1 and _entry_of(ours[0]) == wanted:
        return HookPlan(agent, path, "already installed", None)
    elif len(ours) == 1 and _is_unchanged_install(_entry_of(ours[0])):
        status = "updated"
        _entry_of(ours[0])["command"] = command
    elif force:
        status = "updated"
        _replace_ours(session, ours, wanted)
    else:
        raise _edited(path, len(ours), retry_command, force_command)

    return HookPlan(agent, path, status, _dump(document, text).encode("utf-8"))


def write_hook(plan: HookPlan) -> None:
    """Write the planned bytes (atomically, through a link if the file is one)."""
    if plan.data is not None:
        safe_files.write_if_changed(plan.path, plan.data)


# --- reading ---------------------------------------------------------------------------------


def _fix(retry_command: str) -> list[str]:
    return [f"Fix the file by hand, then run `{retry_command}` again"]


def _read(path: Path, retry_command: str) -> str:
    if path.parent.exists() and not path.parent.is_dir():
        raise CliError(
            f"cannot write {path}: {path.parent} is not a folder", help=_fix(retry_command)
        )
    if not path.exists():
        return ""
    if not path.is_file():
        raise CliError(f"cannot read {path}: not a file", help=_fix(retry_command))
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CliError(f"cannot read {path}: {_cause(exc)}", help=_fix(retry_command)) from exc


def _cause(exc: Exception) -> str:
    return " ".join(str(exc).split()) or type(exc).__name__


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys: set[str] = set()
    for key, _ in pairs:
        if key in keys:
            raise ValueError(f"the key {key!r} occurs twice in one object")
        keys.add(key)
    return dict(pairs)


def _parse(path: Path, text: str, retry_command: str) -> dict[str, Any]:
    if not text.strip():
        return {}
    try:
        value = json.loads(text, object_pairs_hook=_no_duplicates)
    except (ValueError, RecursionError) as exc:
        raise CliError(f"cannot read {path}: {_cause(exc)}", help=_fix(retry_command)) from exc
    if not isinstance(value, dict):
        raise CliError(
            f"cannot read {path}: the file does not hold a JSON object", help=_fix(retry_command)
        )
    return cast(dict[str, Any], value)


def _session_list(path: Path, document: dict[str, Any], retry_command: str) -> list[Any]:
    """The `hooks.SessionStart` list, created in `document` when it is not there yet."""
    if "hooks" not in document:
        document["hooks"] = {}
    if not isinstance(document["hooks"], dict):
        raise CliError(f"cannot update {path}: `hooks` is not an object", help=_fix(retry_command))
    hooks = cast(dict[str, Any], document["hooks"])
    if "SessionStart" not in hooks:
        hooks["SessionStart"] = []
    if not isinstance(hooks["SessionStart"], list):
        raise CliError(
            f"cannot update {path}: `hooks.SessionStart` is not a list", help=_fix(retry_command)
        )
    return cast(list[Any], hooks["SessionStart"])


# --- this tool's entries -----------------------------------------------------------------------


def _entries(group: Any) -> list[tuple[int, Any]]:
    """The (index, entry) pairs of a group; none for a group that is not `{"hooks": [...]}`."""
    if not isinstance(group, dict):
        return []
    inner = cast(dict[str, Any], group).get("hooks")
    if not isinstance(inner, list):
        return []
    return list(enumerate(cast(list[Any], inner)))


def _is_ours(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    command = cast(dict[str, Any], entry).get("command")
    return isinstance(command, str) and _QUIET in command and any(n in command for n in _NAMES)


def _is_unchanged_install(entry: Entry) -> bool:
    """A hook entry as an older install wrote it: only the executable path can differ."""
    command = entry.get("command")
    return (
        set(entry) == {"type", "command", "timeout"}
        and entry["type"] == "command"
        and entry["timeout"] == HOOK_TIMEOUT
        and isinstance(command, str)
        and any(
            command.endswith(args) and _PROGRAM.fullmatch(command.removesuffix(args)) is not None
            for args in KNOWN_HOOK_ARGS
        )
    )


def _entry_of(found: tuple[Any, int]) -> Entry:
    group, index = found
    return cast(Entry, cast(dict[str, Any], group)["hooks"][index])


def _replace_ours(session: list[Any], ours: list[tuple[Any, int]], wanted: Entry) -> None:
    """First entry of this tool becomes `wanted` in place; the others go, emptied groups too."""
    first_group, first_index = ours[0]
    cast(dict[str, Any], first_group)["hooks"][first_index] = wanted
    drop = {(id(group), index) for group, index in ours[1:]}
    emptied: list[Any] = []
    for group in {id(group): group for group, _ in ours[1:]}.values():
        inner = cast(list[Any], cast(dict[str, Any], group)["hooks"])
        inner[:] = [entry for i, entry in enumerate(inner) if (id(group), i) not in drop]
        if not inner:
            emptied.append(group)
    session[:] = [group for group in session if not any(group is gone for gone in emptied)]


def _edited(path: Path, count: int, retry_command: str, force_command: str) -> CliError:
    if count == 1:
        message = (
            f"{path} holds a SessionStart hook of {_BIN} that was changed since it was installed"
        )
    else:
        message = f"{path} holds {count} SessionStart hooks of {_BIN}"
    return CliError(
        message,
        help=[
            f"Run `{force_command}` to replace it",
            "--force replaces this tool's hook entry only; every other setting stays as it is",
        ],
    )


# --- writing -----------------------------------------------------------------------------------


def _indent_of(old: str) -> str:
    for line in old.splitlines():
        if line.strip() and line[:1] in (" ", "\t"):
            stripped = line.lstrip(" \t")
            lead = line[: len(line) - len(stripped)]
            return "\t" if lead.startswith("\t") else lead
    return "  "


def _dump(document: dict[str, Any], old: str) -> str:
    body = json.dumps(document, ensure_ascii=False, indent=_indent_of(old))
    eol = "\r\n" if "\r\n" in old else "\n"
    if eol == "\r\n":
        body = body.replace("\n", eol)
    if not old.strip() or old.endswith(("\n", "\r")):
        body += eol
    return body


# --- the command line --------------------------------------------------------------------------


def _path_text(path: Path) -> str:
    text = path.as_posix()
    return f'"{text}"' if any(char.isspace() for char in text) else text


def _same_executable(found: Path, running: Path) -> bool:
    """The same file, ignoring a missing `.exe` (an installed script may be started without it)."""
    a, b = found.resolve(), running.resolve()
    if os.path.normcase(str(a)) == os.path.normcase(str(b)):
        return True
    return (
        a.suffix.lower() in _EXE_SUFFIXES
        and b.suffix.lower() in _EXE_SUFFIXES
        and os.path.normcase(str(a.with_suffix(""))) == os.path.normcase(str(b.with_suffix("")))
    )
