# home

Show the home view: store location and the newest indexed documents

## Usage

```text
analyze-document-axi home [--limit N] [--offset N] [--quiet-empty] [--max-tokens N] [-h]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `--limit N` | `20` | documents to list |
| `--offset N` | `0` | documents to skip |
| `--quiet-empty` |  | print nothing when no document is indexed (for the session hook) |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi
analyze-document-axi home --offset 20
analyze-document-axi home --quiet-empty
```

## Notes

Running `analyze-document-axi` with no command is the same as `home`. The home view shows the program
path (your home folder shown as `~`), a one-sentence description, the store location, the newest
indexed documents and the next steps. An empty or missing store says `0 documents indexed` and
creates no folder.

```text
$ analyze-document-axi
bin: <path to the program>
description: "Index a PDF or EPUB once, then look up its sections, pages, tables and figures, search it, export a cited Markdown pack and write a redacted copy."
store: "~/.../.analyze-document"
count: 2 of 2 total
jobs[2]{id,file,pages,toc,indexed}:
  205eab539697a31d,logger.pdf,1,heuristic,2026-12-11
  fc7b2cffdce68b36,greenhouse.pdf,3,bookmarks,2026-12-11
help[4]: Run `analyze-document-axi toc 205eab539697a31d` to see the newest document's table of contents,...
```

`toc` in a `jobs` row is the source of the section tree (see [`toc`](toc.md)). A job folder without a
readable manifest is skipped. Where the store is: [configuration](../guide/configuration.md).

## Quiet when empty

`--quiet-empty` is for the [session hook](setup.md#the-session-hook). When at least one document is
indexed, the output is the same as without the flag. When none is, or the store folder does not
exist, nothing is printed at all (not even a help line), the exit code is 0 and no folder is
created. The hook that `setup --agent` installs runs `home --quiet-empty --max-tokens 2000`, so a
session that starts in a folder without documents gets no text from this tool, and one with
documents gets at most 2000 tokens of this view.
