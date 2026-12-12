---
name: analyze-document-axi
description: Understand a local born-digital PDF (a technical book, paper or report) through its sections, pages, tables and code. Use when asked what a PDF says, where something is in it, to cite a page, or to turn a document into cited notes or an Agent Skill. Indexes the PDF once, then answers from small, token-capped lookups.
---

# analyze-document-axi

`analyze-document-axi` indexes a local PDF once and then answers questions from the index. Indexing
reads the PDF's text layer and drawn table borders: no model, no GPU, no network. Lookups read the
job store only, so the PDF may have been moved or deleted since.

Every command prints one TOON document on stdout (a compact table format), keeps its output within a
token budget (`--max-tokens N`, 500 to 20000, default 4000) and ends with `help:` lines that name
the next command. Errors come back as `error:` plus `help:`; the exit code is 1 for an error and 2
for a usage error. Run any command with `--help` for its flags and examples.

## Workflow

1. `analyze-document-axi` (no arguments) shows what is already indexed. The store is
   `./.analyze-document/` in the current folder; `ANALYZE_DOCUMENT_AXI_HOME` moves it.
2. `analyze-document-axi index <pdf>` reads the PDF once and prints a job id. The same file content
   is never indexed twice; `--force` extracts it again. A scan (no text layer) and a
   password-protected PDF are refused with an explanation. A job is its id or a unique prefix of at
   least 4 characters.
3. Read from the top down, and stop as soon as you can answer:
   - `toc <job>` lists the sections (ids `s1`, `s2`, ...) with page and printed label; `--depth N`
     keeps the top levels.
   - `section <job> <id>` reads one section, subsections included.
   - `page <job> --page N` reads a physical page; `page <job> --label L` a printed one.
   - `table <job>` lists the tables; `table <job> <block-id>` reads one cell by cell.
   - `search <job> <term>...` finds the blocks and table rows that hold every term. Terms are
     literal, upper and lower case alike, never stemmed; an argument with spaces is a phrase.
     Filter with `--kind text,heading,code,table` and `--section <id>`; `--exact` keeps whole-token
     hits; `--sort rank|page`. Terms that start with `-` go after `--`.

## Reading the output

- `count: N of M total` says how many rows exist; a `help:` line holds the command with the
  `--offset` that continues the list.
- `truncated: true` comes with a `next` cursor and a `help:` line with the complete command that
  continues. A cursor works only with the command, page or section it came from.
- Running headers and footers are hidden; `hidden_furniture: N` says how many. `--furniture` on
  `page` and `section` includes them.
- `page` is the physical page; `label` is the page number printed on it (`xii`, `3`). Cite the
  physical page.
- A tab inside a line is a column gap. Table cells are text, amounts included (`"21.75"`).
- `source:` names the JSON file the answer was read from, if you need the full data.

## Quote and cite

- Quote only text that a command or a pack file returned. Text the tool did not return is not
  quoted: never quote from memory or from general knowledge of the book.
- Cite every claim as `[p<page> <block id>]`, and a table cell as
  `[p<page> <block id> r<row>c<col>]`.
  A claim without a citation is left out or marked as your inference.
- Copy numbers and code exactly as printed. Code marked `whitespace rebuilt` has rebuilt
  indentation: check it with `page` before you quote it.

## What the tool does not handle yet

Tell the user about such a gap; do not fill it in from memory.

- Scans: a PDF without a text layer is refused (no OCR).
- EPUB and other formats: only PDF files are read.
- Figures, images and charts are not read or described.
- Footnotes and equations are stored as plain text and not recognised as such.
- Redaction: text is stored and exported as printed; names and personal data are not removed.

## Notes or a skill from a document

`export <job> --out <dir>` writes a Markdown source pack: `index.md`, `parts/NNN.md` and
`manifest.json`, with a citation before every block. The tool writes no notes itself: you do.
Follow [the pack-to-notes workflow](references/pack-to-notes.md): notes first, then a skill only
when the user asks for one.

## Installing this skill

`analyze-document-axi setup --skill` copies this skill to `.claude/skills/analyze-document-axi` of
the current folder. Add `--scope user` for your home folder, or `--skill-dir <dir>` for another
skills folder (Codex reads `.agents/skills`). It is safe to repeat and refuses a skill folder with
edited files unless you add `--force`.
