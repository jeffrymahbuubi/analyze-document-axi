---
name: analyze-document-axi
description: Understand a local born-digital PDF or EPUB (a technical book, paper or report) through its sections, pages, tables, figures and code. Use when asked what a PDF says, where something is in it, to cite a page, or to turn a document into cited notes or an Agent Skill. Indexes the PDF once, then answers from small, token-capped lookups.
---

# analyze-document-axi

`analyze-document-axi` indexes a local PDF once and then answers questions from the index. Indexing
reads the PDF's text layer, drawn table borders and the places of pictures and drawings: no model,
no GPU, no network. Lookups read the job store only, so the PDF may have been moved or deleted since;
only rendering a figure with `--image` or writing a redacted PDF opens the PDF again.

Every command prints one TOON document on stdout (a compact table format), keeps its output within a
token budget (`--max-tokens N`, 500 to 20000, default 4000) and ends with `help:` lines that name
the next command. Errors come back as `error:` plus `help:`; the exit code is 1 for an error and 2
for a usage error. Run any command with `--help` for its flags and examples.

## Workflow

1. `analyze-document-axi` (no arguments) shows what is already indexed. The store is
   `./.analyze-document/` in the current folder; `ANALYZE_DOCUMENT_AXI_HOME` moves it.
2. `analyze-document-axi index <file>` reads the PDF or EPUB once and prints a job id. The same file content
   is never indexed twice; `--force` extracts it again. A scan (no text layer) and a
   password-protected PDF are refused with an explanation. A job is its id or a unique prefix of at
   least 4 characters.
3. Read from the top down, and stop as soon as you can answer:
   - `toc <job>` lists the sections (ids `s1`, `s2`, ...) with page and printed label; `--depth N`
     keeps the top levels.
   - `section <job> <id>` reads one section, subsections included.
   - `page <job> --page N` reads a physical page; `page <job> --label L` a printed one.
   - `table <job>` lists the tables; `table <job> <block-id>` reads one cell by cell.
   - `figure <job>` lists the figures with their captions; `figure <job> <block-id>` reads one.
     `figure <job> <block-id> --image` writes a PNG of the figure (`--out`, `--dpi`): open that file
     with your image tool before you say what the figure shows.
   - `search <job> <term>...` finds the blocks and table rows that hold every term. Terms are
     literal, upper and lower case alike, never stemmed; an argument with spaces is a phrase.
     Filter with `--kind text,heading,code,table,caption` and `--section <id>`; `--exact` keeps whole-token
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
- A `figure` row (`figure 200x160 pt (image), Figure 1`) is the place of a picture or drawing, with
  no text; its caption is the next block, of kind `caption`. `help:` names `figure` for it.
- A tab inside a line is a column gap. Table cells are text, amounts included (`"21.75"`).
- `source:` names the JSON file the answer was read from, if you need the full data.

## Quote and cite

- Quote only text that a command or a pack file returned. Text the tool did not return is not
  quoted: never quote from memory or from general knowledge of the book.
- Cite every claim as `[p<page> <block id>]`, and a table cell as
  `[p<page> <block id> r<row>c<col>]`.
  A claim without a citation is left out or marked as your inference.
- What a figure shows comes from its caption or from the PNG that `figure <job> <block-id> --image`
  writes, never from memory. A figure you did not look at is named by its caption only.
- Copy numbers and code exactly as printed. Code marked `whitespace rebuilt` has rebuilt
  indentation: check it with `page` before you quote it.

## EPUB

An EPUB is indexed with the same commands. The differences:

- `p<n>` in a citation is the n-th content document of the book, not a printed page. Cite
  `[p<page> <block id>]` as always, and add the printed page only when the block shows a `label`.
- A block shows a `cfi` (its place in the book) instead of a box.
- `page <job> --label 42` reads a printed page when the EPUB marks page breaks.
- `figure <job> <block-id> --image` copies the image file of the figure unchanged.

## What the tool does not handle yet

Tell the user about such a gap; do not fill it in from memory.

- Scans: a PDF without a text layer is refused (no OCR).
- DRM-protected EPUBs are refused; formats other than PDF and EPUB are not read.
- Figures are located with their captions, but their content is not read or described: render the
  figure with `--image` and look at it, or say that you did not.
- Footnotes and equations are stored as plain text and not recognised as such.
- Redaction is not complete: text inside images is not redacted, and names and addresses without a
  label are found only with the optional model.

## Notes or a skill from a document

`export <job> --out <dir>` writes a Markdown source pack: `index.md`, `parts/NNN.md` and
`manifest.json`, with a citation before every block. The tool writes no notes itself: you do.
Follow [the pack-to-notes workflow](references/pack-to-notes.md): notes first, then a skill only
when the user asks for one.

## Documents with personal data

Run `redact <job>` before you read a document that holds names, accounts, cards or other personal
data, and read only the redacted job it names: `page`, `search`, `export` and the other lookups on
it show placeholders such as `<PERSON_1>` where the values were. The same placeholder is the same
value everywhere. Keep placeholders as they are in your notes and never guess the value behind one.

- Never open the map file (`redaction.json`) or any file of the source job of a redacted document:
  they hold the original values. Do not read the source job with the lookups either.
- Pass the `not_checked` lines of the output on to the user. No detector finds everything: names
  and addresses without a label need `--model`, and text inside images is never checked.
- `redact <job> --pdf-out <file>.pdf` also writes a redacted PDF (text removed, black boxes); it
  reads the original PDF. `figure <redacted job> <block-id> --image` is refused.

## Installing this skill

`analyze-document-axi setup --skill` copies this skill to `.claude/skills/analyze-document-axi` of
the current folder. Add `--scope user` for your home folder, or `--skill-dir <dir>` for another
skills folder (Codex reads `.agents/skills`). It is safe to repeat and refuses a skill folder with
edited files unless you add `--force`.
