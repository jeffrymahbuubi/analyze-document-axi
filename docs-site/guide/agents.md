# Connect your agent

Your own agent session (Claude Code, Codex or another) runs the commands and does the reading and
writing. The tool does no synthesis: it calls no model and no cloud API.

## Nothing is required

An agent can use `analyze-document-axi` as it is: it is a command on your `PATH`, every answer ends
with `help:` lines that name the next command, and `--help` lists the flags. `setup --skill` only
helps the agent find the tool and use it well from the first message.

## The session hook

An agent only uses an indexed document if it knows it is there. A SessionStart hook tells it at
the start of every session:

```text
analyze-document-axi setup --agent claude
```

The hook runs `analyze-document-axi home --quiet-empty --max-tokens 2000` when a session starts and
adds the [home view](../reference/home.md) to the session: the file names and ids of the newest
indexed documents and the commands to read them. In a folder without indexed documents it prints
nothing. Targets:

| Agent | Command | Settings file |
|---|---|---|
| Claude Code, this project | `analyze-document-axi setup --agent claude` | `.claude/settings.json` |
| Claude Code, all projects | `analyze-document-axi setup --agent claude --scope user` | `~/.claude/settings.json` |
| Codex | `analyze-document-axi setup --agent codex` | `.codex/hooks.json` |

`--agent claude,codex` installs both, and `--skill --agent claude` installs the skill and the hook
in one call. Start a new agent session afterwards. Claude Code runs a hook once you trust the
workspace; Codex runs a new or changed hook only after you trust it with `/hooks`.

The hook is opt-in and changes nothing else. The settings file is edited, never replaced: your
permissions, other hooks and other settings stay as they are, in the same order and with the same
indentation. A second run says `already installed` and writes nothing. A file that cannot be read
safely (a comment, a repeated key, a `hooks` value of the wrong type) is refused and left alone, and
an entry of this tool that you changed by hand is refused unless you add `--force`, which replaces
that entry only. The session sees the file names of your indexed documents, so leave the hook out
of a shared project file if those names are private. Details and how to remove it:
[`setup`](../reference/setup.md#the-session-hook).

## Install the skill

```text
analyze-document-axi setup --skill
```

This copies an Agent Skill into `.claude/skills/analyze-document-axi` of
the current folder. Start a new agent session afterwards so that it loads the skill. There are three
targets:

| Agent | Command | Skill folder |
|---|---|---|
| Claude Code, this project | `analyze-document-axi setup --skill` | `.claude/skills/analyze-document-axi` |
| Claude Code, all projects | `analyze-document-axi setup --skill --scope user` | `~/.claude/skills/analyze-document-axi` |
| Codex | `analyze-document-axi setup --skill --skill-dir .agents/skills` | `.agents/skills/analyze-document-axi` |

The skill is safe to install again. A second run says `already installed` and writes nothing; a newer
version of the tool updates the files it installed earlier. The installer records a sha256 per file
in a `manifest.json`, so it can tell an older install from a file you edited: it refuses to replace
edited files and a non-empty folder that holds no manifest of its own unless you add `--force`, and
even then it only replaces its own skill files. All options:
[`setup`](../reference/setup.md).

## What the skill holds

- **`SKILL.md`:** what the tool is for, the commands in the order to use them, how to read the output
  (the token budget, cursors, `help:` lines, page labels), the rules for quoting and citing, and what
  the tool does not handle yet.
- **`references/pack-to-notes.md`:** the workflow that turns a PDF into cited notes with an
  [export pack](notes.md), and, only when you ask for it, into an Agent Skill of your own.

Nothing in the skill is specific to a document: it holds no document text and no job id.

## How an agent should work

The skill tells the agent to work in this order:

1. **Check what is indexed.** Run `analyze-document-axi` with no arguments before anything else. The
   store is `./.analyze-document/` of the current folder.
2. **Index once.** `index <pdf>` reads the PDF a single time and prints a job id; the same file is
   never indexed twice. A scan or a password-protected PDF is refused: the agent tells you and does
   not guess what the document says.
3. **Read top down.** `toc`, then `section` or `page`, then `table` or `figure`; `reference` for the
   entry behind a citation such as `[12]` or `(Author, 2020)`; `search` when it does not know where
   to look. Every command shows the next step in its `help:` lines. See
   [lookups](lookups.md).
4. **Stop early.** As soon as the question can be answered, the agent stops reading.
5. **Cite.** Every claim carries `[p<page> <block id>]` and a table cell
   `[p<page> <block id> r<row>c<col>]`, so that you can check it with `page` or `table`.
6. **Quote only what the tool returned.** Text the tool did not return is not quoted, never from
   memory. Numbers and code are copied exactly as printed, and code marked `whitespace rebuilt` is
   checked with `page` first. A claim without a citation is left out or marked as the agent's own
   inference. A footnote mark stands as a bare number inside the text (`tokens.1`); the agent leaves
   it out of a quote (`tokens.`) and cites the footnote and a reference entry by their own blocks.
7. **Look at a figure before describing it.** `figure <job> <block-id> --image` writes a PNG of the
   figure; an agent that can read images opens it. What a figure shows comes from its caption or
   from the PNG, never from memory.
8. **Name the gaps.** Scans, DRM-protected EPUBs, other formats, the content of figures (figures are located
   with their captions, their content is not read or described), equations, footnotes and reference
   lists outside their limits (PDF only, same-page notes only, a list needs a `References` or
   `Bibliography` type of heading) and redaction are
   [not handled yet](../index.md#what-it-does-not-do-yet). The agent tells you about such a gap
   and does not fill it in.

## Notes and skills from a document

For notes, the agent runs `export` and follows the workflow in the skill: it reads `index.md`, then
the parts one at a time, writes one note per topic with the citations copied from the pack, and
reviews the notes with you. A skill of your own is written only when you ask for it, from the
reviewed notes and never straight from the pack, and it is installed only after you have read it.
Names and personal details of private people stay out of the notes. The pack format and the habits
behind the workflow are in [notes from an export](notes.md).
