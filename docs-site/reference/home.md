# home

Show the home view: store location and the newest indexed documents

## Usage

```text
analyze-document-axi home [--limit N] [--offset N] [--max-tokens N] [-h]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `--limit N` | `20` | documents to list |
| `--offset N` | `0` | documents to skip |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi
analyze-document-axi home --offset 20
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
