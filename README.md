# analyze-document-axi

An AXI-style CLI that lets AI agents understand documents beyond their plain text. Work in progress.

It indexes a born-digital PDF once, locally (no cloud APIs, no model), then answers small, token-capped lookups in [TOON](https://github.com/toon-format/toon). Every block carries a citation: physical page, printed page label and bounding box.

User guide: https://jeffrymahbuubi.github.io/analyze-document-axi/

## Install

```bash
uv tool install "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.2.0"
```

Python 3.12; no GPU, model or network needed.

## Usage

```bash
analyze-document-axi index book.pdf            # process once; prints the job id
analyze-document-axi toc <job>                 # section tree (bookmarks plus numbered headings below them, else headings)
analyze-document-axi page <job> --page 12      # one page by physical number
analyze-document-axi page <job> --label xii    # one page by its printed label
analyze-document-axi section <job> s3          # one section, with a cursor to continue
analyze-document-axi table <job>               # tables of the document
analyze-document-axi table <job> <block-id>    # one table: every cell with row, column and box
analyze-document-axi search <job> learning_rate "weight decay"   # blocks and table rows that hold every term
analyze-document-axi export <job> --out notes-src           # cited Markdown pack: index.md, parts/, manifest.json
analyze-document-axi setup --skill              # install the bundled Agent Skill into .claude/skills/
analyze-document-axi                           # indexed documents
```

The job store is `./.analyze-document/` in the current directory (set `ANALYZE_DOCUMENT_AXI_HOME` to move it). Output is capped with `--max-tokens` (default 4000); a cut output prints the command that continues it. Running headers and footers are hidden unless `--furniture` is given. Each line of a block is one printed row; a tab inside a line marks a column gap (table cell or tab stop). Tables are stored as table blocks (rows, columns, header rows, a box per cell), found without a model in two ways: from the text layer's geometry when a column holds numbers, and from drawn cell borders when the table is a ruled grid; other tables stay text. `search` compares terms literally (identifiers and numbers are never split; one argument is one term, an argument with spaces a phrase). `export` writes the whole text in parts of at most 8000 tokens with a citation `[p<page> <block id>]` before each block.

`setup --skill` copies an Agent Skill into `.claude/skills/` (`--scope user` for all projects, `--skill-dir` for another agent's folder): it tells your agent how to use the commands, how to cite, and how to turn an export pack into notes.

Scanned PDFs (no text layer) and EPUB are not supported yet.

## Licence

Licence: AGPL-3.0-only. Built on PyMuPDF (AGPL-3.0).
