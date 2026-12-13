# Configuration

`analyze-document-axi` has no configuration file. Where it keeps things is set with one environment
variable, and everything else is a flag of the command (see the
[command reference](../reference/index.md)).

## Environment variables

| Variable | Default | Effect |
|---|---|---|
| `ANALYZE_DOCUMENT_AXI_HOME` | `.analyze-document` in the folder you run the tool in | The store: jobs live in `<home>/jobs/<job id>/`. Set it to share one store between folders or to keep it elsewhere. |
| `ANALYZE_DOCUMENT_AXI_MODELS` | `~/.analyze-document-axi/models` | The models folder. Only `redact --model` reads it, from the subfolder `redakta-pdp-278m`; the tool never writes there or downloads into it (see [install](../install.md)). |
| `ANALYZE_DOCUMENT_AXI_DEBUG` | unset | When set to any non-empty value, an unexpected internal error also prints its Python traceback on stderr. Stdout stays a clean TOON document. |

Set a variable for one command, or in your shell profile for all of them:

```text
ANALYZE_DOCUMENT_AXI_HOME=~/doc-index analyze-document-axi toc <job>
```

## Where jobs are stored

Each PDF becomes one job folder, `<home>/jobs/<job id>/`. The job id is the first 16 hexadecimal
characters of the SHA-256 of the file's bytes, so the same content has the same id wherever the file
lives, and a copy of a PDF in another folder is the same job. Every command accepts any unique prefix
of at least 4 characters.

A job folder holds:

| File | Content |
|---|---|
| `manifest.json` | the source file's name, size and hash, the page count, the extractor and its version, the schema version, the table-of-contents source, the counts and the status |
| `pages.json` | one entry per page: physical index, printed label, size, rotation |
| `blocks.json` | every block with its id, kind, page, box and text, and every table with its cells |
| `sections.json` | the section tree |

Files are written atomically (a temporary file is renamed into place), and the manifest is written last
with status `done`. A killed run therefore leaves complete files or none, never half a file, and
lookups on an unfinished job fail with an error that names the `index` command. The original PDF is
not copied into the store.

The `source:` line of every lookup names the file the answer came from, so you can read or search the
full data directly.

## The redacted job and the map

`redact <job>` writes a second job folder next to the source job, with the same four files. Its
id is the first 16 hexadecimal characters of the SHA-256 of `redact|` plus the source file's hash,
so one document has one redacted job, replaced by every later run. Its manifest holds no file path,
no hash of the file, no title and no author (the file is named `redacted-<8 characters>.pdf`) and has
a `redaction` entry: the source job, the detectors, the model repository and revision when `--model`
ran, the counts and what was not checked.

The map `redaction.json` is written into the **source** job folder, beside its `blocks.json`, which
already holds the original text. It lists each placeholder with the original value, its type, the
detectors, the score and the number of places. No command prints it, and the redacted job folder
holds no such file, so the redacted folder can be copied away without the originals. Delete the
source job when you no longer need it: `redact` never does. See [redaction](redaction.md).

## What is written where

- `index` writes only under the store.
- `toc`, `page`, `section`, `table` and `search` write nothing.
- `export` writes only into the folder given with `--out`.
- `redact` writes the redacted job and the map `redaction.json` under the store, and a redacted PDF
  only to the file given with `--pdf-out`. It never changes the source PDF.
- Nothing is sent over the network. No model is loaded unless you pass `redact --model`, which
  reads the model folder and nothing else.

Add `.analyze-document/` to your `.gitignore` if you run the tool inside a repository.

## The home view

Running the tool with no arguments prints the home view: the store location (with your home folder
shown as `~`), and the newest indexed documents with id, file name, page count, table-of-contents
source and index date. With an empty or missing store it says `0 documents indexed` and creates no
folder. A folder in the store without a readable manifest is skipped. See [`home`](../reference/home.md).
