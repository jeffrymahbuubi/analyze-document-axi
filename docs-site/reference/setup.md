# setup

Install the bundled Agent Skill into a skills folder

## Usage

```text
analyze-document-axi setup [--skill] [--scope {project,user}] [--skill-dir DIR] [--force] [--max-tokens N] [-h]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `--skill` |  | copy the bundled Agent Skill into the skills folder |
| `--scope SCOPE` | `project` | project = .claude/skills here (default), user = .claude/skills in your home folder |
| `--skill-dir DIR` |  | skills folder to use instead, for example .agents/skills |
| `--force` |  | replace a skill folder that holds edited skill files or no manifest |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi setup --skill
analyze-document-axi setup --skill --scope user
analyze-document-axi setup --skill --skill-dir .agents/skills
```

## Notes

`setup --skill` copies the Agent Skill that ships inside the package into a folder called
`analyze-document-axi` in a skills folder. The skill tells an agent how to use the commands, how to
quote and cite, and how to turn an [export pack](../guide/notes.md) into notes. How an agent uses it:
[connect your agent](../guide/agents.md). `setup` without `--skill` is a usage error (exit code 2).

Where the skill goes:

| Option | Skills folder | Skill folder |
|---|---|---|
| `--scope project` (default) | `.claude/skills` of the current folder | `.claude/skills/analyze-document-axi` |
| `--scope user` | `.claude/skills` of your home folder | `~/.claude/skills/analyze-document-axi` |
| `--skill-dir DIR` | `DIR` | `DIR/analyze-document-axi` |

`--scope` and `--skill-dir` together are a usage error. `--scope user` does not follow
`CLAUDE_CONFIG_DIR`; give that folder with `--skill-dir`. Codex reads `.agents/skills`, so use
`--skill-dir .agents/skills` for it.

The skill folder holds `SKILL.md`, `references/pack-to-notes.md` and a `manifest.json` that records
a sha256 per installed file. The output holds the skill name, the `scope` (`project`, `user` or
`custom` for `--skill-dir`), the absolute `path` of the skill folder, the `status`, the number of
skill `files` (the manifest not counted) and the numbers of files `written` (the manifest included)
and `removed`.

```text
$ analyze-document-axi setup --skill
skill: analyze-document-axi
scope: project
path: <absolute path of .claude/skills/analyze-document-axi>
status: installed
files: 2
written: 3
removed: 0
help[3]: Run `analyze-document-axi index <pdf>` to index a PDF,Run `analyze-document-axi export <job> --out <dir>` to write the pack the skill's notes workflow starts from,Start a new agent session so it loads the skill
```

The status is one of:

- `installed`: the skill folder did not hold this tool's manifest and its files were written.
- `already installed`: every file is identical to the bundled one. Nothing is written, so it is safe
  to run again (`written: 0`).
- `updated`: the install was unchanged since it was written and a file differs from the bundled one,
  or a file was deleted. The files that differ are rewritten, files the new version no longer ships
  are removed, and a deleted file is written again.

`setup` needs no job store, no PDF library and no network: the skill files come from the installed
package, and no `.analyze-document` folder is created. It writes only inside the skill folder, and a
manifest never makes it read, change or delete a file outside it.

It refuses (exit code 1, nothing changed) a skill folder that holds files but no manifest of this
tool, a skill folder that is a file, and an install in which a skill file was edited since it was
written. The error names the cause (at most three edited files, then `and N more`) and a help line
holds the same command with `--force`. `--force` replaces the skill's own files only: files that are
not skill files, such as your own notes in the same folder, are never changed or deleted. Copy your
edits elsewhere before you use it.
