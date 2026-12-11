"""Render command results as TOON: count line, token budget and paging hints."""

from collections.abc import Mapping, Sequence
from typing import Any, cast

import toon_format

from analyze_document_axi.contracts import DEFAULT_MAX_TOKENS, Payload, est_tokens

BIN = "analyze-document-axi"
MAX_HELP_LINES = 4  # help lines of an output (generated lines come first)
_DEFAULT_ERROR_HELP = f"Run `{BIN} --help` to list the commands"


def render(payload: Payload, *, argv: Sequence[str], max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
    """One TOON document for `payload`; `argv` is the invocation (command name first).

    Without `rows_key` the document is the data plus the first four help lines, so a command that
    fits its own output measures it with `render_data` and gets the same text here.
    """
    data = cast(dict[str, Any], _plain(payload.data))
    key = payload.rows_key
    rows = data.get(key) if key is not None else None
    if key is None or not isinstance(rows, list):
        return _document(data, None, [], 0, 0, payload.help, argv)
    all_rows = cast(list[Any], rows)
    total = payload.total if payload.total is not None else payload.offset + len(all_rows)

    def build(shown: int) -> str:
        return _document(data, key, all_rows[:shown], total, payload.offset, payload.help, argv)

    # Largest number of leading rows whose document fits the budget; at least one row is kept
    # so that paging always advances.
    low, high = min(1, len(all_rows)), len(all_rows)
    while low < high:
        mid = (low + high + 1) // 2
        if est_tokens(build(mid) + "\n") <= max_tokens:  # `cli._write` adds the newline
            low = mid
        else:
            high = mid - 1
    return build(low)


def render_error(message: str, help: Sequence[str] = ()) -> str:
    """`error` plus `help[]`; an error always carries at least one help line."""
    return toon_format.dumps({"error": message, "help": list(help) or [_DEFAULT_ERROR_HELP]})


def render_data(data: Mapping[str, Any]) -> str:
    """A plain mapping as TOON, with no budget and no help handling (help, version, measuring)."""
    return toon_format.dumps(_plain(data))


def command_line(argv: Sequence[str]) -> str:
    """`analyze-document-axi toc 3f2a --depth 1`, quoting arguments that hold spaces."""
    return " ".join([BIN, *(_quote(arg) for arg in argv)])


def _document(
    data: dict[str, Any],
    rows_key: str | None,
    shown: list[Any],
    total: int,
    offset: int,
    command_help: Sequence[str],
    argv: Sequence[str],
) -> str:
    doc: dict[str, Any] = {}
    for key, value in data.items():
        if key == rows_key:
            if total > 0:  # an empty result says so itself (a `message` field), no count line
                doc["count"] = f"{len(shown)} of {total} total"
            doc[key] = shown
        else:
            doc[key] = value
    generated: list[str] = []
    remaining = total - offset - len(shown)
    if rows_key is not None and remaining > 0:
        next_cmd = command_line(_with_option(argv, "--offset", str(offset + len(shown))))
        generated.append(f"Run `{next_cmd}` for the next {remaining} {rows_key}")
    help_lines = [*generated, *command_help][:MAX_HELP_LINES]
    if help_lines:
        doc["help"] = help_lines
    return toon_format.dumps(doc)


def _with_option(argv: Sequence[str], flag: str, value: str) -> list[str]:
    """`argv` with `flag value` set, replacing an earlier `flag value` or `flag=value`.

    Arguments from a `--` separator on are positional: they stay last and untouched.
    """
    args = list(argv)
    cut = args.index("--") if "--" in args else len(args)
    out: list[str] = []
    skip = False
    for arg in args[:cut]:
        if skip:
            skip = False
        elif arg == flag:
            skip = True
        elif not arg.startswith(f"{flag}="):
            out.append(arg)
    return [*out, flag, value, *args[cut:]]


def _quote(arg: str) -> str:
    if arg and not any(ch.isspace() or ch in "\"'" for ch in arg):
        return arg
    return '"' + arg.replace('"', '\\"') + '"'


def _plain(value: object) -> Any:
    """Reduce `value` to what TOON can hold: scalars, lists and string-keyed mappings."""
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in cast(Mapping[object, object], value).items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in cast(Sequence[object], value)]
    return str(value)
