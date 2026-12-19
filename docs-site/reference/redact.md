# redact

Write a redacted copy of an indexed document: sensitive values become placeholders

## Usage

```text
analyze-document-axi redact [--model] [--pdf-out FILE] [--pdf PATH] [--force] [--max-tokens N] [-h] job
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `--model` |  | also run the local model, advised for documents with personal data (needs the extra `redact`) |
| `--pdf-out FILE` |  | also write a redacted PDF (PDF jobs only; text removed, black boxes); ends in .pdf |
| `--pdf PATH` |  | the indexed PDF to read instead of the stored path (needs --pdf-out) |
| `--force` |  | replace an existing --pdf-out file |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi redact 3f2a9c01
analyze-document-axi redact 3f2a9c01 --pdf-out redacted.pdf
analyze-document-axi redact 3f2a9c01 --model
```

## Notes

`redact` reads the stored text of a finished job, finds names, accounts, cards, identity numbers,
phone numbers, e-mail addresses, addresses and birth data, and writes a second job, the **redacted
job**, in which each value is a placeholder such as `<PERSON_1>`. The same value has the same
placeholder everywhere. Every lookup (`toc`, `page`, `section`, `table`, `search`, `export`) works on
the redacted job like on any job and prints placeholders only. The guide
[redacting a document](../guide/redaction.md) explains what is found, what is not and how to use the
result.

Without `--model` the tool uses rules only: no model is loaded, no GPU is used and nothing goes over
the network. Rules find what has a label, a checksum or a fixed shape. **The rules do not find names
and addresses in running text** (a letter, a message, an agreement, the description of a
transaction) nor values under a label they do not know. **`--model` is advised for documents with
personal data**; without it the output ends with a help line that holds the command. **No detector finds everything:** read the `not_checked` lines and review the result
before you share it.

The output holds counts and names, never a detected value:

| Field | Content |
|---|---|
| `job` | the source job |
| `file` | the redacted file name, `redacted-<first 8 characters of the source job id>.pdf` |
| `redacted_job` | the id of the redacted job; one source document has one redacted job, and a new run replaces it |
| `detectors` | `rules`, or `rules+model` with `--model` |
| `entities`, `occurrences` | distinct values, and the places where they were replaced |
| `types` | one row per entity type: `type`, `values`, `occurrences` |
| `checked` | the texts that were searched: blocks, table cells and section titles |
| `not_checked` | what no detector looked at; without `--model` the first line is `names and addresses without a label (the rules do not find them in running text) and values under a label the rules do not know; --model is advised for documents with personal data and needs the extra "redact"`, with it `names and addresses are found by a model, which may miss some`; a last line counts the values of fewer than 4 letters or digits, which are replaced only where they were found: `<n> short values (under 4 letters or digits) replaced only where found` |
| `self_check` | `0 of <n> values found in the redacted job`: every detected value of at least 4 letters or digits was searched in every text of the redacted job, placeholders such as `<PERSON_1000>` left out |
| `fragments_left` | words or digit runs of a found value that remain elsewhere; for information, not an error |
| `map` | the path of `redaction.json` in the source job folder |
| `pdf` | with `--pdf-out` only: see below |
| `note` | `no detector finds everything: review the result before you share it` |
| `help` | at most 4 command lines; without `--model` the last is ``Run `analyze-document-axi redact <source job id> --model`, advised for documents with personal data: it also looks for names and addresses in running text and under other labels (needs the extra "redact")``, and when the output would hold more than 4 lines the one for `page` gives way; with `--model` no line names `--model` |

```text
$ analyze-document-axi redact 6d9eb9b7
job: 6d9eb9b73320cea5
file: redacted-6d9eb9b7.pdf
redacted_job: cbdf2fa2032fb16b
detectors: rules
entities: 7
occurrences: 7
count: 7 of 7 total
types[7]{type,values,occurrences}:
  PERSON,1,1
  ADDRESS,1,1
  ACCOUNT,1,1
  CARD,1,1
  PHONE,1,1
  EMAIL,1,1
  ID,1,1
checked: "text of 11 blocks, 0 table cells and 0 section titles"
not_checked[3]: "names and addresses without a label (the rules do not find them in running text) and values under a label the rules do not know; --model is advised for documents with personal data and needs the extra \"redact\"",text inside images and figures,"amounts, dates, organisation names and transaction descriptions are kept by design"
self_check: 0 of 7 values found in the redacted job
fragments_left: 0
map: <absolute path of the source job folder>/redaction.json
note: no detector finds everything: review the result before you share it
help[4]: Run `analyze-document-axi export cbdf2fa2032fb16b --out <dir>` to write a Markdown pack of it,...
```

The statement also names a second person, only inside a transaction description (`Transfer to Robert
Whitfield`, an invented name). No label stands next to that name, so the rules leave it in place: this
is the case that `not_checked` names first, and that `--model` is for. The fourth help line is the
command for it:

```text
Run `analyze-document-axi redact 6d9eb9b73320cea5 --model`, advised for documents with personal data: it also looks for names and addresses in running text and under other labels (needs the extra "redact")
```

`page` on the redacted job shows the labelled values replaced, the amounts untouched and the name in
the description still there:

```text
$ analyze-document-axi page cbdf --page 1
...
  be5528063ff17,text,"50,68.3,191.5,80.7","Account Holder: <PERSON_1>"
  b477963e8a567,text,"50,86.3,141.6,98.7","Account No: <ACCOUNT_1>"
  bcbffa5e86acc,text,"50,104.3,223.6,116.7","Address: <ADDRESS_1>"
  b3471e0fb4560,text,"50,194.3,158.1,206.7","Opening balance: 3,200.00"
  b7b77c745868f,text,"50,230.3,242.6,242.7",07/12/2026  Transfer to Robert Whitfield  300.00
```

### The redacted job

The redacted job is a normal job folder with a new id: the first 16 characters of the SHA-256 of
`redact|` followed by the full SHA-256 of the source file. It has the same pages, blocks, block ids,
boxes, tables and sections as the source, so a citation from a redacted pack names the same block in
the source job. It does not hold the source file's path, name, SHA-256, title or author. The home view
lists both jobs. While `redact` replaces an older redacted job its manifest is removed, so the job reads
as unfinished; the manifest is written last.

`figure <redacted job> <block-id> --image` is refused, because a crop is rendered from the original
page and would show what was redacted. `figure` without `--image` works.

### The map

`redact` writes `redaction.json` into the **source** job folder: for each placeholder its type, the
original value, the detectors, the score and the number of places, plus the detectors, the model
(when one ran) and the counts. It sits beside the source job's `blocks.json`, which already holds the
originals, so it exposes nothing new, and the redacted job folder holds no such file. No command prints
it and no lookup reads it. The source job is not changed otherwise, and it is not deleted: removing it
is your step.

### Fail closed

Before it writes anything, `redact` searches every text of the redacted job, without its placeholders,
for every detected value of at least 4 letters or digits; a shorter value would match inside any other
text and is only counted in `not_checked`. If one remains, the command exits with code 1, writes no redacted job and no map, and the error
gives a count, not a value. With `--pdf-out`, the order is: detect, self-check, write and verify the
PDF, write the redacted job, write the map; a failure before the last two steps leaves the store as it
was.

### The redacted PDF

`--pdf-out FILE` also writes a copy of the indexed PDF in which the text of every detected value is
removed from the page content and a black box covers its place. The file must end in `.pdf`, must not
be the source PDF, and replaces an existing file only with `--force`. The tool reads the PDF at the
path stored at indexing, or at `--pdf PATH`; its SHA-256 must be the indexed one, so a moved file is
found again with `--pdf`. The source PDF is never changed, and `redact` without `--pdf-out` does not
open it at all.

The redacted PDF holds no document metadata, bookmarks, links, annotations, form fields or embedded
files. After writing, the tool reads the new file again and searches its text layer, its metadata and
every object and stream for every detected value. A hit, or one of those items left, deletes the file
and exits with code 1 with counts only. The `pdf` field of a successful run holds:

| Field | Content |
|---|---|
| `file` | the path written |
| `pages` | the pages of the file |
| `boxes` | the black boxes drawn |
| `fallback_boxes` | boxes that cover a whole cell or block because the exact place was not found |
| `removed` | the metadata fields, bookmarks, links, annotations, form fields and embedded files removed |
| `images_not_inspected` | embedded images: their pixels under a box are blanked, but text inside an image is not read |
| `verify` | `0 of <n> values found in the text layer, metadata and objects of the file` |

From a run on an invented statement:

```text
pdf:
  file: <path>/redacted.pdf
  pages: 2
  boxes: 12
  fallback_boxes: 0
  removed: "metadata 2, bookmarks 1, links 1, annotations 1, form fields 0, embedded files 1"
  images_not_inspected: 0
  verify: "0 of 10 values found in the text layer, metadata and objects of the file"
```

### Errors

| Case | Exit code |
|---|---|
| the job is itself a redacted job (the help line names `redact <source job id>`) | 1 |
| `--pdf` without `--pdf-out`, `--pdf-out` not ending in `.pdf`, or naming the source PDF | 2 |
| `--pdf-out` exists and `--force` is missing (the help line holds the command with `--force`) | 1 |
| the PDF is missing at the stored path, or its SHA-256 differs (the help line holds `--pdf <path>`) | 1 |
| `--model` without the extra `redact` or without the model files | 1 |
| a detected value would remain in the redacted job, or in the redacted PDF | 1 |

### On an EPUB job

`redact` works on an EPUB job with the same placeholders, the same fail-closed self-check and the
same redacted job, and every lookup and `export` answers on it. Two things differ:

- The rules that need a position on the page cannot run: a label beside or above its value (`Name`
  in one block, the name in the next) is not matched, because an EPUB block has no box. The output
  names this in `not_checked` as `labels beside or above a value (an EPUB has no positions)`, the
  second line. A label and its value in the same paragraph (`Email: jane.sample@example.com`) are
  found as before, and so is every value that has a checksum or a fixed shape.
- `--pdf-out` is refused with exit code 1 before anything is written: a redacted PDF needs a PDF
  source. The `help` line gives `redact <job>`.

The redacted manifest holds `format: epub` and no title, author, path, name or SHA-256 of the book;
the entry names of the book (`href`, image entries) stay in the blocks, as structure and not content.
`figure <redacted job> <block-id> --image` is refused, because the image file of the book may show
what was redacted. See [EPUB files](../guide/epub.md).
