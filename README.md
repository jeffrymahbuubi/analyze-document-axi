# analyze-document-axi

An AXI-style CLI that lets AI agents understand documents beyond their plain text. Work in progress.

It indexes a born-digital PDF or an EPUB once, locally (no cloud APIs, no model unless you ask for one), then answers small, token-capped lookups in [TOON](https://github.com/toon-format/toon). Every block carries a citation: physical page, printed page label and bounding box.

User guide: https://jeffrymahbuubi.github.io/analyze-document-axi/

## Install

```bash
uv tool install "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.6.0"
```

Python 3.12; no GPU, model or network needed.

## Usage

```bash
analyze-document-axi index book.pdf            # process once (PDF or EPUB); prints the job id
analyze-document-axi toc <job>                 # section tree (bookmarks plus numbered headings below them, else headings)
analyze-document-axi page <job> --page 12      # one page by physical number
analyze-document-axi page <job> --label xii    # one page by its printed label
analyze-document-axi section <job> s3          # one section, with a cursor to continue
analyze-document-axi table <job>               # tables of the document
analyze-document-axi table <job> <block-id>    # one table: every cell with row, column and box
analyze-document-axi table <job> <block-id> --csv t.csv   # the same table as a CSV file
analyze-document-axi table <job> <block-id> --chain       # a table over several pages, read as one
analyze-document-axi figure <job>              # figures with their captions
analyze-document-axi figure <job> <block-id> --image   # render one figure as a PNG
analyze-document-axi reference <job> "[12]"   # the reference entry behind a citation
analyze-document-axi search <job> learning_rate "weight decay"   # blocks and table rows that hold every term
analyze-document-axi export <job> --out notes-src           # cited Markdown pack: index.md, parts/, manifest.json
analyze-document-axi export <job> --out notes-s3 --section s3   # the pack of one section
analyze-document-axi redact <job>              # a redacted copy: names, accounts, IDs, phones become placeholders
analyze-document-axi redact <job> --pdf-out redacted.pdf   # also a PDF with the values removed under black boxes
analyze-document-axi setup --skill              # install the bundled Agent Skill into .claude/skills/
analyze-document-axi setup --agent claude       # SessionStart hook: each session starts with the indexed documents
analyze-document-axi                           # indexed documents
```

The job store is `./.analyze-document/` in the current directory (set `ANALYZE_DOCUMENT_AXI_HOME` to move it). Output is capped with `--max-tokens` (default 4000); a cut output prints the command that continues it. Running headers and footers are hidden unless `--furniture` is given. Each line of a block is one printed row; a tab inside a line marks a column gap (table cell or tab stop). Tables are stored as table blocks (rows, columns, header rows, a box per cell), found without a model in three ways: from the text layer's geometry when a column holds numbers, from drawn cell borders when the table is a ruled grid, and from frames of horizontal lines beside a table caption; other tables stay text. A table that continues on the next page is stored as one table per page, linked to its parts, so every cell keeps the page it is printed on. Figures are located with their captions (page, box, number); their content is not read or described, but `figure --image` renders one as a PNG for an agent that can see. In PDFs, footnotes are linked to their mark on the same page, and the entries of a reference list are found by label (`[12]`) or by author and year; chapter endnotes and equations stay plain text. `search` compares terms literally (identifiers and numbers are never split; one argument is one term, an argument with spaces a phrase). `export` writes the whole text in parts of at most 8000 tokens with a citation `[p<page> <block id>]` before each block. `--section <id>` writes the pack of one section, subsections included. `table <job> <block-id> --csv <file>` writes a table as CSV, one record per stored row; cells a spreadsheet would run as a formula get a leading apostrophe (`--raw` writes them as stored).

`redact` writes a redacted job whose text holds placeholders such as `<PERSON_1>` (same value, same placeholder), so `page`, `search` and `export` on it never show the original. Rules find values with a label, a checksum or a fixed shape (NIK, NPWP, account and card numbers, phones, e-mail, names and addresses after a label); `--model` adds a local model for names and addresses in free text (extra `redact`). For documents with personal data `--model` is advised: rules alone do not find names and addresses in running text, nor values under a label they do not know. No detector finds everything: the output says what was not checked.

`setup --skill` copies an Agent Skill into `.claude/skills/` (`--scope user` for all projects, `--skill-dir` for another agent's folder): it tells your agent how to use the commands, how to cite, and how to turn an export pack into notes. `setup --agent claude` (or `codex`) adds a SessionStart hook that lists the indexed documents; it changes nothing else in the settings file.

EPUB 2 and 3 files are indexed with the same commands: a page is one content document of the book, a block shows a `cfi` in place of a box, the printed page is the `label` when the EPUB marks page breaks, and `figure --image` copies the image file.

Scanned PDFs (no text layer) and DRM-protected EPUBs are not supported.

## Licence

Licence: AGPL-3.0-only. Built on PyMuPDF (AGPL-3.0).
