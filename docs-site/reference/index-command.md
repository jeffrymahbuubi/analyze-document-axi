# index

Index a born-digital PDF into the store (once per file content)

## Usage

```text
analyze-document-axi index [--force] [--max-tokens N] [-h] pdf
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `pdf` |  | path of the PDF to index |
| `--force` |  | extract again even when a finished job of the current schema exists |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi index book.pdf
analyze-document-axi index book.pdf --force
```

## Notes

`index` reads the PDF's text layer and stores pages, blocks and sections in the
[store](../guide/configuration.md). It uses no model, no GPU, no OCR and no network. What it
extracts is described in [what indexing extracts](../guide/indexing.md).

The summary shows the job id, the file name, the page count, `pages_without_text`, the number of
`blocks`, `code_blocks`, `table_blocks` and `furniture_blocks` (running headers and footers), the
number of `sections`, the `toc_source` (`bookmarks`, `bookmarks+headings`, `heuristic` or `none`),
`reused`, the `seconds` it took and the job folder. Progress goes to stderr.

Indexing a file that already has a finished job does no extraction and reports `reused: true`.
`--force` extracts again. A job is identified by the content of the file, so a copy of the PDF in
another folder is the same job.

`index` fails with exit code 1 and leaves no job behind when the path does not exist, the file is not
a PDF, the PDF needs a password, or no page has a text layer (a scanned PDF). A PDF with some pages
without text indexes normally.

```text
$ analyze-document-axi index notes.txt
error: notes.txt is not a readable PDF file
help[1]: Run `analyze-document-axi index <pdf>` with a born-digital PDF file
```
