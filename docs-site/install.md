# Install

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- Nothing else. `index` reads the PDF's text layer and the lines drawn around tables, so there is no
  GPU requirement, no model to download and no network access at run time.

## Install the tool

```text
uv tool install "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.2.0"
```

This puts `analyze-document-axi` on your `PATH`. Check it:

```text
analyze-document-axi --version
```

It prints the bare version (`0.2.0`). Running the command with no arguments shows the
[home view](reference/home.md): where the store is and which documents are indexed.

## Upgrade

```text
uv tool install --force "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.2.0"
```

- The [Agent Skill](guide/agents.md) is new in 0.2: `analyze-document-axi setup --skill` installs it.
  After a later upgrade, run the same command again: it updates a copy you have not edited.
- Documents indexed with 0.1 stay readable. Run `index` on a PDF again to rebuild its job with the
  tables found from drawn cell borders, new in 0.2.

## Supported files

- Born-digital PDFs, that is PDFs that carry a text layer.
- A PDF that needs a password is refused. So is a PDF in which no page has a text layer (a scan);
  the error says so, and no job is created. A PDF in which only some pages have no text indexes
  normally, and the summary shows how many pages were empty (`pages_without_text`).

## Install the Agent Skill (optional)

`analyze-document-axi setup --skill` copies an Agent Skill into `.claude/skills/` of the current
folder, so that your agent knows the commands and how to cite. It is not required to use the tool.
See [connect your agent](guide/agents.md).

Next: the [quick start](quickstart.md).
