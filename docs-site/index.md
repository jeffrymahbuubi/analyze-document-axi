# analyze-document-axi

Index a PDF once, on your own machine, then let an AI agent look up its sections, pages and tables,
search it and export a cited Markdown pack. Output is [TOON](https://github.com/toon-format/toon) (a
compact table format) with a token budget, following the AXI principles.

Plain text extraction loses the structure of a document. analyze-document-axi keeps:

- **Where every piece of text sits:** each block of text has a physical page, the page label printed
  on that page (`xii`, `3`) and a bounding box, so a note can cite it.
- **The shape of the document:** a section tree built from the PDF's bookmarks and its headings.
- **Code exactly as printed:** monospaced lines keep their indentation.
- **Tables:** found from the geometry of the text layer and from drawn cell borders, with a row, a column and a box for every cell.
- **What to leave out:** running headers and footers are marked and hidden unless you ask for them.

Your own agent session (Claude Code, Codex) does the reading and writing. The tool does no
synthesis: it uses no cloud API and no machine-learning model, and it needs no GPU.

## How it works

`index` turns one PDF into one job folder in `./.analyze-document/`. It reads the PDF's text layer,
stores the blocks, pages and sections as JSON and prints a job id. The same file is never indexed
twice, because a job is identified by the content of the file.

After that, every lookup reads the job folder alone. The PDF is not opened again, so you can move or
delete it. An agent reads top down: the table of contents, then one section or page, then one table.
`search` finds a word, identifier or number when the agent does not know where to look, and `export`
writes the whole document as a Markdown pack that the agent turns into notes.

Every answer ends with `help:` lines that name the next command, and every answer fits a token budget
(`--max-tokens`, 4000 by default). When an answer is cut, it prints the command that continues it.

## What it does not do yet

- **Scanned PDFs.** A PDF without a text layer is refused with an explanation. There is no OCR.
- **EPUB and other formats.** Only PDF files are read.
- **Figures.** Images and charts are not read or described.
- **Footnotes and equations.** They are stored as the text the PDF holds, like any other text, and
  are not recognised as footnotes or equations.
- **Redaction.** The tool stores and exports the text as printed. It does not remove names or
  personal data; keep that in mind when you share a job folder or an exported pack.

## Start here

1. [Install](install.md): one command, no model to download.
2. [Quick start](quickstart.md): index one PDF and read it, command by command.
3. [Guides](guide/indexing.md): what `index` extracts, how lookups work, how to turn an export into
   notes, and where things are stored.
4. [Connect your agent](guide/agents.md): install the Agent Skill that tells Claude Code or Codex how
   to use the commands and how to cite.
5. [Command reference](reference/index.md): every command with its flags and examples.

## Licence

AGPL-3.0-only. The tool is built on [PyMuPDF](https://pymupdf.readthedocs.io/), which is also
AGPL-3.0.
