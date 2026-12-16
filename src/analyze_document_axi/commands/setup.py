"""`setup`: install the bundled Agent Skill (`--skill`) and the SessionStart hook (`--agent`)."""

import argparse
import sys
from pathlib import Path
from typing import Any

from analyze_document_axi import agent_hooks, skill_files
from analyze_document_axi.contracts import CliError, Payload
from analyze_document_axi.output import BIN
from analyze_document_axi.skill_install import install_skill

SUMMARY = "Install the bundled Agent Skill and the SessionStart hook for your agent"

_EXAMPLES = f"""\
examples:
  {BIN} setup --skill
  {BIN} setup --agent claude
  {BIN} setup --skill --agent claude,codex --scope user
"""

_AGENT_NAMES = ", ".join(agent_hooks.AGENTS)


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Copy the Agent Skill that ships with this tool into <skills folder>/analyze-document-axi "
        "so your agent knows the commands, how to cite and how to turn a pack into notes, and add "
        "a SessionStart hook that lists the indexed documents when a session starts."
    )
    parser.add_argument(
        "--skill",
        action="store_true",
        help="copy the bundled Agent Skill into the skills folder",
    )
    parser.add_argument(
        "--agent",
        action="append",
        metavar="NAMES",
        help=f"add the SessionStart hook for: {_AGENT_NAMES} (comma separated or repeated)",
    )
    parser.add_argument(
        "--scope",
        choices=("project", "user"),
        default=None,
        help="project = this folder (default), user = your home folder",
    )
    parser.add_argument(
        "--skill-dir",
        metavar="DIR",
        help="skills folder to use instead, for example .agents/skills",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace edited skill files, a skill folder without a manifest, or an edited hook "
        "entry",
    )


def _quoted(text: str) -> str:
    return f'"{text}"' if any(char.isspace() for char in text) else text


def _agents(values: list[str]) -> list[str]:
    """The agent names of every `--agent`, in the order given and without repeats."""
    names: list[str] = []
    for value in values:
        for part in value.split(","):
            name = part.strip()
            if not name:
                raise CliError(
                    f"--agent needs a name: {_AGENT_NAMES}",
                    help=[f"Run `{BIN} setup --agent claude` to add the SessionStart hook"],
                    code=2,
                )
            if name not in agent_hooks.AGENTS:
                raise CliError(
                    f"unknown agent {name!r}; valid: {_AGENT_NAMES}",
                    help=[f"Run `{BIN} setup --agent claude` to add the SessionStart hook"],
                    code=2,
                )
            if name not in names:
                names.append(name)
    return names


def run(args: argparse.Namespace) -> Payload:
    if not args.skill and args.agent is None:
        raise CliError(
            "setup needs --skill or --agent",
            help=[
                f"Run `{BIN} setup --skill` to install the Agent Skill",
                f"Run `{BIN} setup --agent claude` to add the SessionStart hook",
            ],
            code=2,
        )
    agents = _agents(args.agent) if args.agent is not None else []
    if args.skill_dir is not None and not args.skill:
        raise CliError(
            "--skill-dir needs --skill",
            help=[f"Run `{BIN} setup --skill --skill-dir {_quoted(args.skill_dir)}` to use it"],
            code=2,
        )
    if args.scope is not None and args.skill_dir is not None:
        raise CliError(
            "--scope and --skill-dir cannot be combined",
            help=[
                f"Run `{BIN} setup --skill --scope {args.scope}` for a project or user folder",
                f"Run `{BIN} setup --skill --skill-dir {_quoted(args.skill_dir)}` for another one",
            ],
            code=2,
        )

    command = f"{BIN} setup"
    if args.skill:
        command += " --skill"
    if agents:
        command += f" --agent {','.join(agents)}"
    scope = "user" if args.scope == "user" else "project"
    skills = (Path.home() if scope == "user" else Path.cwd()) / ".claude" / "skills"
    if args.skill_dir is not None:
        scope_name = "custom"
        skills = Path(args.skill_dir).expanduser().resolve()
        command += f" --skill-dir {_quoted(args.skill_dir)}"
    else:
        scope_name = scope
        if scope == "user":
            command += " --scope user"

    # Every check comes before the first write: the settings files are read and planned, then the
    # skill is installed (it may refuse), then the settings are written.
    root = Path.home() if scope == "user" else Path.cwd()
    hook = agent_hooks.hook_command(sys.argv[0])
    plans = [
        agent_hooks.plan_hook(
            agent,
            root,
            hook,
            force=args.force,
            retry_command=command,
            force_command=f"{command} --force",
        )
        for agent in agents
    ]

    data: dict[str, Any] = {}
    statuses: list[str] = []
    if args.skill:
        files = skill_files.bundled_skill()
        target = (skills / skill_files.SKILL_NAME).resolve()
        done = install_skill(
            target,
            skill_files.SKILL_NAME,
            files,
            force=args.force,
            force_command=f"{command} --force",
        )
        statuses.append(done.status)
        data = {
            "skill": skill_files.SKILL_NAME,
            "scope": scope_name,
            "path": str(target),
            "status": done.status,
            "files": len(files),
            "written": len(done.written),
            "removed": len(done.removed),
        }
    else:
        data = {"scope": scope_name}
    for plan in plans:
        agent_hooks.write_hook(plan)
        statuses.append(plan.status)
    if plans:
        data["hooks"] = [
            {"agent": plan.agent, "path": str(plan.path), "status": plan.status} for plan in plans
        ]

    help_lines = [f"Run `{BIN} index <pdf>` to index a PDF"]
    if args.skill:
        help_lines.append(
            f"Run `{BIN} export <job> --out <dir>` to write the pack the skill's notes workflow "
            "starts from"
        )
    if any(plan.agent == "codex" and plan.status != "already installed" for plan in plans):
        help_lines.append(
            "Codex runs a new or changed hook only after you trust it: open /hooks in Codex"
        )
    if any(status != "already installed" for status in statuses):
        loads = "so it loads the skill"
        runs = "so the hook runs"
        both = "so it loads the skill and runs the hook"
        what = both if args.skill and plans else loads if args.skill else runs
        help_lines.append(f"Start a new agent session {what}")
    return Payload(data=data, help=help_lines)
