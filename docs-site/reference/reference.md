# reference

List the reference entries of an indexed document, or find the entry a citation names

## Usage

```text
analyze-document-axi reference [--limit N] [--offset N] [--max-tokens N] [-h] job [citation ...]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `citation` |  | a label such as `[12]`, or author names with a year such as `(Author, 2020)` |
| `--limit N` |  | entries to list (default 200) |
| `--offset N` |  | entries to skip (default 0) |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi reference 3f2a9c01
analyze-document-axi reference 3f2a9c01 "[12]"
analyze-document-axi reference 3f2a9c01 "(Lewis et al., 2019)" --limit 5
```

## Notes

A reference list is the run of entries under a heading such as `References` or `Bibliography`. The
tool marks those paragraphs with the block kind `reference` and records where each entry starts.
`reference` reads that record from the job folder: it does not open the PDF, and it shows stored
text only. It parses no author, title or year field. See
[what indexing extracts](../guide/indexing.md#footnotes-and-reference-lists).

### List the entries

`reference <job>` lists the entries in document order with `count: N of M total`, paged like the other
lists (`--limit`, `--offset`, and a `help` line with the `--offset` that continues). A row holds:

| Field | Meaning |
|---|---|
| `n` | the number of the entry in the document, from 1 |
| `label` | the label the entry carries (`12` for `[12]` or `12.`), empty without one |
| `page` | the physical page of the block in which the entry starts |
| `id` | that block, to cite as `[p<page> <id>]` |
| `text` | the lines of the entry, over all its blocks, joined by one space |

An entry can be spread over several blocks (the first line apart from the indented rest, or a column
or page break in between), and one block can hold several entries; the row is always one entry.

```text
$ analyze-document-axi reference 49ff --limit 2
job: 49ff02d084ce7d92
file: paper.pdf
count: 2 of 5 total
entries[2]{n,label,page,id,text}:
  1,"",2,b8dfdf5923257,Anna Berg and Carl Dahl. 2019. Counting tokens. In Proceedings.
  2,"",2,b6fb4d62c85eb,Dana Evers. 2020. Merging corpora. Journal of Invented Results.
help[3]: Run `analyze-document-axi reference 49ff02d084ce7d92 --limit 2 --offset 2` for the next 3 entries,...
```

(The output is trimmed.)

### Find the entry a citation names

`reference <job> <citation>...` returns the entries the citation names, as rows of the same form, with
`query` (the words joined by one space) and `by`. The words need no quotes: `reference <job> Devlin
2019` and `reference <job> "(Devlin et al., 2019)"` ask the same thing.

- **By label** (`by: label`). One to three digits, with or without square brackets (`12`, `[12]`), or
  text without white space inside square brackets (`[Knu84]`). The entries with that label.
  Several numbers are looked up together: `[13], [14]`, `[28]-[30]` (every number from 28 to 30)
  or `[3, 5-7]`.
- **By author and year** (`by: author-year`). Any other citation. Its names are the words that start
  with a capital letter, except `et`, `al`, `and`, `the`, `in`, `see`, `eg`, `ie` and `cf`; its year is
  its last four-digit number from 1500 to 2099, with a following lower-case letter when it has one.
  An entry matches when it holds the year, its leading part (the text before its first `, `, ` and `,
  ` & ` or `. `) holds the first name as a whole word, and its text holds every other name.

The match is tolerant: letter case and accents do not matter, a name that a line end split with a
hyphen matches, a year without a letter also matches the same year with a letter (`2023` finds
`2023a`) and a year with a letter only that letter. When some entries have the first name as the last
word of their leading part (its surname), only those are returned: `Yang et al. 2019` finds the entry
of `Zhilin Yang` and not the one of `Yang Liu`. Two entries can still fit (two first authors named
`Liu` in the same year); both rows are returned, in document order.

```text
$ analyze-document-axi reference 49ff "(Berg et al., 2019)"
job: 49ff02d084ce7d92
file: paper.pdf
query: "(Berg et al., 2019)"
by: author-year
count: 1 of 1 total
entries[1]{n,label,page,id,text}:
  1,"",2,b8dfdf5923257,Anna Berg and Carl Dahl. 2019. Counting tokens. In Proceedings.
help[2]: Run `analyze-document-axi page 49ff02d084ce7d92 --page 2` to read the page of the first row,...
```

In a list with labels the row holds the label, and the text starts with it:

```text
$ analyze-document-axi reference 6201 "[2]"
job: 62014eddd5d11635
file: labelled.pdf
query: "[2]"
by: label
count: 1 of 1 total
entries[1]{n,label,page,id,text}:
  2,"2",1,ba77807ec7e53,"[2] Dana Evers. 2020. Merging corpora. Nowhere Press."
help[2]: Run `analyze-document-axi page 62014eddd5d11635 --page 1` to read the page of the first row,...
```

A citation with neither a label nor a name (`reference <job> "see below"`) is a usage error, exit code
2, with a `help` line that shows a citation such as `(Author, 2020)` or `[12]`.

### Empty states

A valid request that finds nothing exits 0 and says why in `message`:

| Case | Message |
|---|---|
| The document holds no reference list | `0 reference entries found (no reference list was recognised in this document)`; a `help` line holds `search <job> References` |
| A citation matches no entry | `0 of 5 reference entries match Knuth 1984`; `help` lines hold the `reference <job>` list command and `search <job> Knuth` |
| A number on a list without labels | the same, with ` (the entries of this document have no labels)` |
| `--offset` beyond the last entry | `0 reference entries from offset 9 (5 in total)` |
| A job of an older extraction | a `help` line holds `index <pdf> --force` |
| An EPUB job | a `help` line says that reference lists are recognised in PDF files only |

```text
$ analyze-document-axi reference 49ff Knuth 1984
job: 49ff02d084ce7d92
file: paper.pdf
query: Knuth 1984
by: author-year
message: 0 of 5 reference entries match Knuth 1984
help[2]: Run `analyze-document-axi reference 49ff02d084ce7d92` to list the 5 entries,Run `analyze-document-axi search 49ff02d084ce7d92 Knuth` to search the text for it
```

### Limits

- A list is recognised only in a PDF, and only under a heading (or a one-line paragraph) whose text
  is `References`, `Bibliography`, `Works cited` or `Literature cited`; a section number in front is
  allowed. A list without such
  a heading, or under another one (`Further reading`, `Notes`), stays plain text, and so do the notes
  at the end of a chapter. An EPUB has no recognised reference list.
- The tool does not link a citation in the text to its entry: you look it up with this command. A
  corporate author cited by an acronym, or a citation whose names the entry does not spell the same
  way, is not found; the output then says so and does not guess.
- A list without labels and without a hanging indent, in which several entries share one block, gives
  one row that holds several entries.
- On a [redacted job](../guide/redaction.md) the entries are the redacted text, so a name that was
  replaced by a placeholder cannot be looked up.
