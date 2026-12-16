# Lookups

After [indexing](indexing.md), an agent reads the document in small steps. Every lookup answers from
the job folder alone. It does not open the PDF and it loads no model, so it is fast and the PDF may
have been moved or deleted.

| Command | Use it to |
|---|---|
| [`toc`](../reference/toc.md) | see the section tree: id, level, title, page and printed label |
| [`section`](../reference/section.md) | read one section, subsections included |
| [`page`](../reference/page.md) | read one page, by physical number or printed label |
| [`table`](../reference/table.md) | list the tables, read one table cell by cell, or write one as a CSV file |
| [`figure`](../reference/figure.md) | list the figures, or read one with its caption and render it as a PNG |
| [`reference`](../reference/reference.md) | list the reference entries, or find the entry a citation names |
| [`search`](../reference/search.md) | find the blocks and table rows that hold every term |

A good order is top down: `toc`, then `section` or `page`, then `table` for a number you need to
cite, or `figure` for a figure and its caption, and `reference` for the entry behind a citation. Use `search` when you know a word, an identifier or a value but not where it is.

## TOON output

Every command prints one [TOON](https://github.com/toon-format/toon) document on stdout, and nothing
else. Lists are tables with a header line, for example `blocks[5]{id,kind,bbox,text}:`. Strings that
could be read as numbers or that hold special characters are quoted: the page label `"1"` is the text
`1`, and a table cell `"21.75"` is the text `21.75`, not a number. A line break inside a text is
written `\n`.

Errors are TOON too: an `error` line and `help` lines that name a command that fixes the problem.
Exit codes are 0 for success (also for a search without hits), 1 for an error and 2 for a usage
error such as an unknown flag.

```text
$ analyze-document-axi page fc7b --page 9
error: "page 9 is out of range: this document has pages 1 to 3"
help[1]: Run `analyze-document-axi page fc7b2cffdce68b36 --page 1` to read the first page

$ analyze-document-axi page fc7b --pgae 5
error: unknown flag --pgae for page
help[2]: "Valid flags for page: --page, --label, --cursor, --furniture, --max-tokens, -h, --help",Run `analyze-document-axi page --help` for usage and examples
```

Progress messages go to stderr, never to stdout. Every lookup also prints a `source:` line with the
absolute path of the JSON file it read (`blocks.json` or `sections.json`), so an agent can read or
`grep` the full data directly. The examples in these pages show that path shortened.

## Citations

A block row holds the block `id`, the `kind`, the `bbox` and the `text`. `section` rows also hold the
physical `page` and the page `label`; `page` states them once for the whole output. These fields are
what a note needs to cite a claim, for example `[p2 bd24c3aca7477]`.

A table block shows as `table 4x4, see tables` among the blocks, and its cells follow in a separate
`tables` list:

```text
tables[1]:
  - id: bfaa3da4a0868
    size: 4x4
    header_rows: 1
    rows_shown: 1-4 of 4
    rows[3]{Interval,Plots,"Yield (kg)","Water (l)"}:
      Daily,"4","18.40","310.5"
      Every two days,"4","21.75","182.0"
      Weekly,"4","12.10","96.5"
```

The fields of `rows` are the column names; a column without a name is `c1`, `c2`, and so on. For a
box per cell, run `table <job> <block-id>`. To load a table in a spreadsheet or a data library, run
`table <job> <block-id> --csv <file>`: it writes one record per stored row, so record n, field m is the
cell `r<n>c<m>`, and a cell that a spreadsheet would run as a formula gets a leading apostrophe (`--raw`
writes it as stored). See [as a CSV file](../reference/table.md#as-a-csv-file).

A figure block shows as a pointer, `figure 200x160 pt (image), Figure 1` (size in points, what it is
drawn with and the name its caption gives, or `no caption`), and its caption follows as a block of
kind `caption` with the caption text. `figure <job> <block-id> --image` writes a PNG of the figure
for an agent that can read images; it is the only lookup that opens the PDF.

A footnote at the foot of a page is a block of kind `footnote`, and the paragraphs of a reference
list are blocks of kind `reference`. A footnote mark stays in the text as a bare number or sign
(`tokens.1`); a block that holds the mark of a footnote on its page has a row in the `notes` list of
`page` and `section` (`block`, `marker`, `note`), where `note` is the id of the footnote block. Quote
`tokens.1` as `tokens.` and cite the footnote by its own block. `reference <job> <citation>` returns
the entry behind `[12]` or `(Author, 2020)` as one row, from the stored text:

```text
$ analyze-document-axi reference 49ff "(Berg et al., 2019)"
...
entries[1]{n,label,page,id,text}:
  1,"",2,b8dfdf5923257,Anna Berg and Carl Dahl. 2019. Counting tokens. In Proceedings.
```

Footnotes and reference lists are recognised in PDF files only, with the limits listed in
[what indexing extracts](indexing.md#footnotes-and-reference-lists).

## Token budget

Every output stays within `--max-tokens N`, estimated as characters divided by 4. The default is 4000;
the valid range is 500 to 20000. A value outside the range is a usage error. The only output allowed
to exceed the budget is one that holds a single row or text line that is larger than the budget by
itself.

## Lists and paging

`toc`, `table <job>`, `figure <job>`, `reference <job>` and `search` print `count: N of M total`, and drop trailing rows that do not fit
the budget. `--limit` and `--offset` page through a list. A shortened list ends with a `help` line
that holds the same command with the `--offset` that continues it.

## Cut outputs and cursors

`page`, `section` and `table <job> <block-id>` always say `truncated: true` or `truncated: false`.
A block is shown whole when it fits. Only the first block of an output may be shown in part, and then
only up to a line break (or a whole table row): no line of text, code line or identifier is ever
cut. When something is left, the output holds a `next` cursor and a `help` line with the complete
command that continues it. This is a real output at `--max-tokens 500`, on a page that holds a
heading and a 55-line code listing:

```text
$ analyze-document-axi page 205e --page 1 --max-tokens 500
page: 1
pages: 1
label: null
count: 1 of 2 total
truncated: true
next: c1.0
blocks[1]{id,kind,bbox,text}:
  bd5e0f8ef3dc5,heading,"72,50.7,297,75.5",Appendix A. Logger script
help[3]: Run `analyze-document-axi page 205eab539697a31d --page 1 --cursor c1.0 --max-tokens 500` to continue this page,...
```

Running the command from the `help` line shows the next piece. The code block is shown in part, and
the output names it:

```text
count: 1 of 2 total
truncated: true
next: c1.31
blocks[1]{id,kind,bbox,text}:
  b383e199efb03,code,"72,90.7,312,805.2","    reading_0 = sensor.read(channel=0)\n    reading_1 = ..."
partial:
  block: b383e199efb03
  lines: 1-31 of 55
```

Following the cursors until `truncated: false` returns every block, every line and every table row
exactly once. A cursor only works with the command, page or section it came from; a cursor from
another view is a usage error.

## Headers and footers

`page`, `section` and `search` hide blocks marked as running headers and footers and print how many
they hid as `hidden_furniture`. `page` and `section` take `--furniture` to include them; their kind is
then `header` or `footer`.

## Search

`search <job> <term>...` finds the blocks that hold **every** term.

- Each argument is one term. An argument with white space is a phrase, and a run of white space
  matches any run of white space, a line break included. `"learning rate"` matches a line that ends in
  `learning` followed by a line that starts with `rate`.
- Terms are compared literally, upper and lower case alike. `max_seq_length` and `torch.nn.Linear` are
  never split at punctuation, stemmed or spell-corrected, and a number such as `1.234.567,89` matches
  only that text.
- A word split by a hyphen at a line end is also found without the hyphen (`tokenization` finds
  `tokeni-` plus `zation`) in text, headings, captions, footnotes and reference entries, not in code or table cells.
- Terms that start with `-` go after `--`, for example `search <job> -- -225.000,00`.
- In a table, each row is searched on its own: a row is a hit when every term occurs in one of its
  cells. The hit names the leftmost cell holding a term (`cell: r4c2`, 1-based as in `table`) and its
  box.

Each hit has the block `id`, `kind`, `page`, `label`, the innermost `section`, the `bbox`, the `cell`
(only for a table row) and a `snippet` of about 160 characters around the first match, cut only at
white space. `matches` gives the number of hits per kind. `help` lines point to the section, page and
table of the first hits.

Filters and order:

| Flag | Effect |
|---|---|
| `--kind text,heading,code,table,caption,footnote,reference` | keep only hits of these kinds (any of them) |
| `--section s4` | keep only hits in that section, subsections included |
| `--exact` | keep hits where every term occurs as a whole token in the typed case (`user` is not found inside `get_user_id`) |
| `--sort rank` (default) | best first: more whole-token terms, then headings, then more occurrences, then document order |
| `--sort page` | document order |

A search without hits exits 0 and says `0 matches for <terms>`. When a phrase has no hit but its words
do, a `help` line holds the command with the words as separate terms. Header and footer blocks are
never hits; when they hold every term, `hidden_furniture` says how many.

```text
$ analyze-document-axi search fc7b yield --sort page --limit 1
terms[1]: yield
matches:
  text: 3
  heading: 0
  code: 0
  table: 1
hidden_furniture: 3
count: 1 of 4 total
hits[1]{id,kind,page,label,section,bbox,cell,snippet}:
  b1373d4c205f6,text,1,i,s1,"72,130,517.1,210.1","",...studies how watering schedules affect tomato yield in a small greenhouse. ...
help[3]: Run `analyze-document-axi search fc7b yield --sort page --limit 1 --offset 1` for the next 3 hits,...
```

Here the running head "Field Notes on Greenhouse Yields" also holds the term, which is why
`hidden_furniture` is 3: it is on three pages and is not a hit.

Next: [turn an export into notes](notes.md).
