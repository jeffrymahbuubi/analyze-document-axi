# setup

Install the bundled Agent Skill and the SessionStart hook for your agent

## Usage

```text
analyze-document-axi setup [--skill] [--agent NAMES] [--scope {project,user}] [--skill-dir DIR] [--force] [--max-tokens N] [-h]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `--skill` |  | copy the bundled Agent Skill into the skills folder |
| `--agent NAMES` |  | add the SessionStart hook for: claude, codex (comma separated or repeated) |
| `--scope SCOPE` | `project` | project = this folder (default), user = your home folder |
| `--skill-dir DIR` |  | skills folder to use instead, for example .agents/skills |
| `--force` |  | replace edited skill files, a skill folder without a manifest, or an edited hook entry |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi setup --skill
analyze-document-axi setup --agent claude
analyze-document-axi setup --skill --agent claude,codex --scope user
```

## Notes

`setup` installs one or both of two things. `--skill` copies the Agent Skill that ships inside the
package into a folder called `analyze-document-axi` in a skills folder; `--agent` adds a
[SessionStart hook](#the-session-hook) to the settings of your agent. The skill tells an agent how
to use the commands, how to quote and cite, and how to turn an [export pack](../guide/notes.md) into notes. How an agent uses it:
[connect your agent](../guide/agents.md). `setup` without `--skill` and without `--agent` is a usage
error (exit code 2); so are `--skill-dir` without `--skill` and a name other than `claude` or
`codex` after `--agent`. Nothing is written after a usage error.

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

## The session hook

`setup --agent claude` (or `codex`, or `claude,codex`; the flag may also be repeated) adds one
SessionStart command hook to the settings of that agent. When a session starts, the agent runs
`analyze-document-axi home --quiet-empty --max-tokens 2000` and adds what it prints to the session,
so the agent starts out knowing which documents are indexed. It prints nothing in a folder
without indexed documents, so a hook installed with `--scope user` stays silent there. What it
prints is the [home view](home.md), at most 2000 tokens: the file names and ids of the newest
indexed documents. Nothing else is read or sent.

| Agent | `--scope project` (default) | `--scope user` |
|---|---|---|
| `claude` | `.claude/settings.json` of the current folder | `.claude/settings.json` of your home folder |
| `codex` | `.codex/hooks.json` of the current folder | `.codex/hooks.json` of your home folder |

```text
$ analyze-document-axi setup --agent claude
scope: project
hooks[1]{agent,path,status}:
  claude,<absolute path of .claude/settings.json>,installed
help[2]: Run `analyze-document-axi index <pdf>` to index a PDF,Start a new agent session so the hook runs
```

The `hooks` rows hold the agent, the absolute path of the settings file that was written and the
status. With `--skill` as well, the output holds the seven skill fields first and the `hooks` rows
after them. The status is one of:

- `installed`: the file had no hook of this tool. One entry (`type: command`, the command, a
  `timeout` of 10 seconds) was added to `hooks.SessionStart`. A missing file and its folder are
  created.
- `already installed`: the file already holds exactly that entry. Nothing is written, so it is safe
  to run again.
- `updated`: the file held this tool's entry as an earlier install wrote it, but with another
  executable path (the tool was installed somewhere else). The command in that one entry is
  replaced; no second entry is added. `--force` also gives `updated`, see below.

What stays as it is: every other key, hook and value of the settings file, in the same key order,
with the same indentation and the same final line end. Another tool's SessionStart hook stays
where it was. A settings file that is a link is written through the link, so the link stays. The
command writes no file other than the one settings file of each agent you name: `.claude/settings.local.json`
is never touched.

What is refused (exit code 1, the file unchanged, with and without `--force`): a file that is not
UTF-8 JSON (a comment counts, so does a trailing comma), a file that is not a JSON object, an
object that holds the same key twice, `hooks` that is not an object and `hooks.SessionStart` that
is not a list. The error names the file and the cause; fix the file by hand and run the command
again. An empty file is treated as a file without settings.

What is refused without `--force`: a hook entry of this tool that was changed since it was
installed (another timeout, other arguments, an added key, a variable or command in front of the
tool), and two or more entries of this tool.
A help line holds the same command with `--force`. `--force` replaces this tool's entry only: the
first one becomes the entry a fresh install writes, further ones are removed (a group left empty by
that is removed too) and every other setting stays as it is.

With `--skill` and `--agent` in one call, every settings file is read and the skill folder is
checked before anything is written: if either is refused, nothing at all is written.

Things to know:

- **Trust.** Claude Code holds hooks back until you trust the workspace. Codex runs a new or changed
  hook only after you trust it: open `/hooks` in Codex. When `setup` installs or changes the Codex
  hook, a help line says so.
- **Where the settings live.** `--scope user` does not follow `CLAUDE_CONFIG_DIR` or `CODEX_HOME`;
  the hook goes to `.claude` or `.codex` in your home folder. A project `.claude/settings.json` is
  a file that projects usually share through version control: commit it only when the people you
  share it with also use this tool.
- **The command.** The hook runs `analyze-document-axi` by name when that name on your `PATH` is
  the running tool, and otherwise the absolute path of the running executable (forward slashes,
  in double quotes when it holds a space). Keep the tool on your `PATH`: a quoted path with a space
  does not run in the PowerShell shell that Claude Code falls back to when Git Bash is missing.
- **What the session sees.** The hook shows the file names of your indexed documents to the agent
  session, and so to the model behind it.
- **Remove the hook.** Delete the entry of this tool from `hooks.SessionStart` in the settings file
  by hand (the entry whose command ends with `home --quiet-empty --max-tokens 2000`); there is no
  `setup --remove`.

Like `--skill`, `--agent` needs no job store, no PDF library and no network, and creates no
`.analyze-document` folder.
