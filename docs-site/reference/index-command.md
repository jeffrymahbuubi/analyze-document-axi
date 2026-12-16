# index

Index a born-digital PDF or an EPUB into the store (once per file content)

## Usage

```text
analyze-document-axi index [--force] [--max-tokens N] [-h] file
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `file` |  | path of the PDF or EPUB to index |
| `--force` |  | extract again even when a finished job of the current schema exists |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi index book.pdf
analyze-document-axi index book.pdf --force
analyze-document-axi index book.epub
```

## Notes

`index` reads a PDF's text layer or an EPUB's markup and stores pages, blocks and sections in the
[store](../guide/configuration.md). The format is decided from the file's content (a zip archive
is read as an EPUB), not from its name. It uses no model, no GPU, no OCR and no network. What it
extracts is described in [what indexing extracts](../guide/indexing.md).

The summary shows the job id, the file name, the page count, `pages_without_text`, the number of
`blocks`, `code_blocks`, `table_blocks`, `figure_blocks`, `caption_blocks`, `footnote_blocks`,
`reference_entries` and `furniture_blocks` (running headers and footers), the
number of `sections`, the `toc_source` (`bookmarks`, `bookmarks+headings`, `heuristic` or `none`),
`reused`, the `seconds` it took and the job folder. `footnote_blocks` counts the paragraphs recognised
as footnotes and `reference_entries` the entries of the reference lists found (see
[footnotes and reference lists](../guide/indexing.md#footnotes-and-reference-lists)); both are 0 for
a document without them and for an EPUB. When figures were found, a `help` line names
`figure <job>`. A page that holds only a picture counts in
`pages_without_text`. Progress goes to stderr.

Indexing a file that already has a finished job does no extraction and reports `reused: true`.
`--force` extracts again. A job is identified by the content of the file, so a copy of the PDF or
EPUB in another folder, or under another name, is the same job.

`index` fails with exit code 1 and leaves no job behind when the path does not exist, the file is not
a PDF or an EPUB, the PDF needs a password, or no page has a text layer (a scanned PDF). A PDF with
some pages without text indexes normally.

```text
$ analyze-document-axi index notes.txt
error: notes.txt is not a readable PDF file
help[1]: Run `analyze-document-axi index <pdf>` with a born-digital PDF file
```

## EPUB

`index` reads EPUB 2 and EPUB 3 files with the standard library only: it never loads the PDF
library and never fetches a resource the book names. A page of an EPUB job is one content document
of the book, in spine order, numbered from 1 (documents marked `linear="no"` included). Printed page
labels, when the book marks page breaks, are kept per block. Sections come from the navigation
document (`toc_source: nav`), else the NCX (`ncx`), else the headings (`headings`), else there are
none (`none`).

For an EPUB the summary also shows `format: epub` after `file`, and `page_labels` (distinct printed
page labels), `hidden_elements` (elements marked `hidden`, `aria-hidden="true"` or `display:none`,
left out) and `remote_resources` (references with a URL scheme or host, skipped) after `toc_source`.
`furniture_blocks` is always 0: an EPUB has no running headers. `pages_without_text` counts the
documents that hold no text block, such as a cover that is only a picture.

`index` refuses an EPUB, with exit code 1 and no job, in these cases:

| Case | Message starts with |
|---|---|
| The archive is no EPUB (no `META-INF/container.xml`, not a zip) | `not an EPUB` |
| `container.xml` names no package document, or the package is missing or malformed | `the package document ... is not in the archive`, or the entry name |
| The spine is empty | `this EPUB has an empty spine` |
| DRM: `encryption.xml` lists an encrypted chapter, navigation file or image | `this EPUB is DRM-protected` |
| An XML entity is declared in `container.xml`, the package, the NCX or `encryption.xml` | `... declares an XML entity` |
| An archive entry is encrypted, or two entries share a name | the entry name |
| More than 10000 entries | `this EPUB holds ... entries` |
| A document larger than 16 MiB, or more than 256 MiB of documents in total | `... is larger than the limit` |
| A content document nested deeper than 256 elements | the document path and `nests elements deeper` |

Font obfuscation (IDPF or Adobe) is not DRM and is accepted. Limits are enforced on the bytes
actually decompressed, never on the size the archive declares. A reference that leaves the archive
(an absolute path or `..` above the root) is skipped, and nothing is written under a name taken
from the archive. The EPUB file is not copied into the store.
