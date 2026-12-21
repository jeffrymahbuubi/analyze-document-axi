# Install

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- Nothing else. `index` reads the PDF's text layer and the lines drawn around tables, so there is no
  GPU requirement, no model to download and no network access at run time. Only `redact --model`
  needs more: see [the model for `redact --model`](#install-the-model-for-redact-model-optional).

## Install the tool

```text
uv tool install "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.8.0"
```

This puts `analyze-document-axi` on your `PATH`. Check it:

```text
analyze-document-axi --version
```

It prints the bare version (`0.8.0`). Running the command with no arguments shows the
[home view](reference/home.md): where the store is and which documents are indexed.

## Upgrade

```text
uv tool install --force "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.8.0"
```

- New in 0.8: [papers numbered the IEEE way](guide/indexing.md#sections) (`I.`, `A.`, `1)`)
  get their sections without bookmarks, with `REFERENCES`, `ACKNOWLEDGMENT` and `APPENDIX` heads;
  `TABLE II` captions are read, a table drawn as a picture is a figure named by its caption, and
  `reference` looks up groups such as `[3, 5-7]` and `[28]–[30]`. Run `index` again on papers to get
  these.
- New in 0.7: [code](guide/indexing.md#code) in a font that is monospaced only by measure is found,
  `Listing` captions name the code below them, captions in another weight of the body font are read,
  and code set with wide line spacing no longer gets a blank line between every two lines. Run
  `index` again on PDFs with code to get these.
- New in 0.6: redaction rules that read more label wordings and the place of a value (in the block
  below its label, in rows of a table the reader did not see, after a label joined by one space); a
  number after `ISBN` is no longer replaced. `redact --model` is now advised for documents with
  [personal data](guide/redaction.md). No job needs a rebuild: run `redact` again for a new redacted
  job.
- New in 0.5: [a table over several pages read as one](reference/table.md#tables-over-page-breaks)
  with `table --chain`, also as one CSV file, and [tables framed by horizontal
  lines](guide/indexing.md#tables), which include tables of words.
- New in 0.4: footnotes linked to their marks and [reference lists](reference/reference.md) in PDFs,
  [the pack of one section](reference/export.md#one-section), [a table as a CSV
  file](reference/table.md#as-a-csv-file), [a SessionStart hook for your
  agent](reference/setup.md#the-session-hook), and redaction rules that know more label wordings.
- Jobs made with an older version stay readable. Run `index` on the PDF again to rebuild its job with
  IEEE-style sections, table pictures and reference groups (0.8), code, listing captions and blank lines in code (0.7), links between the parts of a table over
  several pages and tables framed by horizontal lines (0.5), footnotes and reference lists (0.4),
  figures and captions (0.3) and the tables found from drawn cell borders (0.2). EPUB jobs made
  with 0.3 need no rebuild.
- **Rebuilding a PDF job keeps most block ids.** From 0.5 on, a block that stays at the same place
  keeps its id when the job is rebuilt. Ids change only on pages where the newer version finds
  a table, a caption, a code block or a heading it did not find before; citations to those blocks no longer
  resolve, the page numbers stay right. This holds for jobs made with 0.4: a job made with 0.3 or
  older gets new ids for all its blocks. To keep a job as it is, copy its job folder before you run
  `index` again.
- A redacted copy made with an older version keeps what that version left in. Run `redact` on the
  source job again to apply the new rules, and check the result as before.
- If you installed the [Agent Skill](guide/agents.md), run `analyze-document-axi setup --skill` again
  (with the same `--scope` or `--skill-dir`): it updates a copy you have not edited.

## Supported files

- Born-digital PDFs, that is PDFs that carry a text layer.
- EPUB 2 and 3 files without DRM: see [EPUB files](guide/epub.md).
- A PDF that needs a password is refused. So is a PDF in which no page has a text layer (a scan);
  the error says so, and no job is created. A PDF in which only some pages have no text indexes
  normally, and the summary shows how many pages were empty (`pages_without_text`).

## Install the Agent Skill (optional)

`analyze-document-axi setup --skill` copies an Agent Skill into `.claude/skills/` of the current
folder, so that your agent knows the commands and how to cite. It is not required to use the tool.
See [connect your agent](guide/agents.md).

## Install the model for `redact --model` (optional)

`redact` finds values with rules and needs nothing extra. `redact --model` also runs a local model
that finds names and addresses in running text and under labels the rules do not know. It is advised
for [documents with personal data](guide/redaction.md). It needs two things, both optional and both on your
disk before the run, because the tool never downloads anything:

1. **The extra `redact`** adds PyTorch and Transformers. They take about 3.2 GB installed. From a
   checkout of the project run `uv sync --extra redact` (it picks the CUDA build of PyTorch; without
   a GPU the model runs on the CPU, more slowly). For a tool install, install the extra with the tool:

   ```text
   uv tool install --force "analyze-document-axi[redact] @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.8.0"
   ```

2. **The model files**, about 570 MB, in the folder `redakta-pdp-278m` under the models folder
   (`~/.analyze-document-axi/models` by default, or `ANALYZE_DOCUMENT_AXI_MODELS`, see
   [configuration](guide/configuration.md)). Fetch the pinned revision with the
   Hugging Face CLI (or with your own checked downloader, such as `hf-safe-get`):

   ```text
   hf download nusaterra/redakta-pdp-278m --revision 80aa5febb3a2f8b25065e2fdf03a080126a8391d --include "config.json" "model.safetensors" "tokenizer.json" "tokenizer_config.json" --local-dir ~/.analyze-document-axi/models/redakta-pdp-278m
   ```

   Before every `--model` run the tool compares the SHA-256 of the files it reads with the values
   recorded for that revision and refuses a missing or a changed file. The error names the file and
   shows a fetch command. The model is loaded from disk only, with no network access and without
   running code from the model repository.

Without the extra or without the files, `redact --model` stops with exit code 1 before it writes
anything, and `redact` without `--model` is not affected. See [`redact`](reference/redact.md) and
[redaction](guide/redaction.md).

Next: the [quick start](quickstart.md).
