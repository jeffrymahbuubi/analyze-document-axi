"""`setup --skill`: copy the bundled Agent Skill into a skills folder."""

import argparse
from pathlib import Path
from typing import Any

from analyze_document_axi import skill_files
from analyze_document_axi.contracts import CliError, Payload
from analyze_document_axi.output import BIN
from analyze_document_axi.skill_install import install_skill

SUMMARY = "Install the bundled Agent Skill into a skills folder"

_EXAMPLES = f"""\
examples:
  {BIN} setup --skill
  {BIN} setup --skill --scope user
  {BIN} setup --skill --skill-dir .agents/skills
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Copy the Agent Skill that ships with this tool into <skills folder>/analyze-document-axi "
        "so your agent knows the commands, how to cite and how to turn a pack into notes."
    )
    parser.add_argument(
        "--skill",
        action="store_true",
        help="copy the bundled Agent Skill into the skills folder",
    )
    parser.add_argument(
        "--scope",
        choices=("project", "user"),
        default=None,
        help="project = .claude/skills here (default), user = .claude/skills in your home folder",
    )
    parser.add_argument(
        "--skill-dir",
        metavar="DIR",
        help="skills folder to use instead, for example .agents/skills",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace a skill folder that holds edited skill files or no manifest",
    )


def _quoted(text: str) -> str:
    return f'"{text}"' if any(char.isspace() for char in text) else text


def run(args: argparse.Namespace) -> Payload:
    if not args.skill:
        raise CliError(
            "setup needs --skill",
            help=[f"Run `{BIN} setup --skill` to install the Agent Skill"],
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

    command = f"{BIN} setup --skill"
    if args.skill_dir is not None:
        scope = "custom"
        skills = Path(args.skill_dir).expanduser().resolve()
        command += f" --skill-dir {_quoted(args.skill_dir)}"
    elif args.scope == "user":
        scope = "user"
        skills = Path.home() / ".claude" / "skills"
        command += " --scope user"
    else:
        scope = "project"
        skills = Path.cwd() / ".claude" / "skills"

    files = skill_files.bundled_skill()
    target = (skills / skill_files.SKILL_NAME).resolve()
    done = install_skill(
        target, skill_files.SKILL_NAME, files, force=args.force, force_command=f"{command} --force"
    )
    data: dict[str, Any] = {
        "skill": skill_files.SKILL_NAME,
        "scope": scope,
        "path": str(target),
        "status": done.status,
        "files": len(files),
        "written": len(done.written),
        "removed": len(done.removed),
    }
    help_lines = [
        f"Run `{BIN} index <pdf>` to index a PDF",
        f"Run `{BIN} export <job> --out <dir>` to write the pack the skill's notes workflow "
        "starts from",
    ]
    if done.status != "already installed":
        help_lines.append("Start a new agent session so it loads the skill")
    return Payload(data=data, help=help_lines)
