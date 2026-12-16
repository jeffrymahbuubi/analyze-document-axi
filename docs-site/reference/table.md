# table

List the tables of an indexed document, or read one table cell by cell

## Usage

```text
analyze-document-axi table [--cursor C] [--csv FILE] [--chain] [--raw] [--limit N] [--offset N] [--max-tokens N] [-h] job [block_id]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `block_id` |  | full id of a table block (see `table <job>`) |
| `--cursor C` |  | continue after the rows shown by an earlier output (its `next` value) |
| `--csv FILE` |  | write the table as a CSV file, one record per stored row, instead of printing its cells |
| `--chain` |  | read all parts of a table that continues over pages as one table, whichever part the id names; with --csv: write them as one file |
| `--raw` |  | with --csv: write every cell as stored, without the formula guard |
| `--limit N` |  | tables to list (default 200; list form only) |
| `--offset N` |  | tables to skip (default 0; list form only) |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi table 3f2a9c01
analyze-document-axi table 3f2a9c01 b4e1c0a97d21 --chain
analyze-document-axi table 3f2a9c01 b4e1c0a97d21 --csv results.csv
```

## Notes

`table <job>` lists the tables of the document with `id`, `page`, `rows`, `cols` and the column names
joined by ` | `. When the document holds a table that continues over a page break, the rows also have a `part`
column (`1/2`, `2/2`; empty for a table that does not continue). A job without tables says that 0
tables were found and exits 0.

`table <job> <block-id>` returns one table: its `page`, `label`, `bbox`, `size`, `header_rows`, the
`columns`, its `name` (`Table 1`) and `caption` (the block id of the caption block) when a caption
names the table, and `cells`, one entry per non-empty cell in row and column order with its 1-based `row`,
1-based first `col`, `span`, `bbox` and `text`. Header rows are included as rows. An empty cell has
no entry. Cell texts are strings exactly as stored (`12.500.000,00` is text, not a number).

A table is shown in whole rows only. When rows are left, the output says `truncated: true`, holds a
`next` cursor and a `help` line with the command that continues it; `--cursor` continues at the first
row not shown. The block id must be the id of a `table` block; the id of another kind is an error that
points to `page`. `--limit` and `--offset` apply to the list form only, `--cursor` to the one-table form.

A part of a table that continues over a page break also shows `part`, `head`, `before`, `after` and
`split_row` (see "Tables over page breaks" below); a table that does not continue shows none of them.

```text
$ analyze-document-axi table fc7b b1a4cbf98302c
table: b1a4cbf98302c
page: 2
label: "1"
bbox: "72,198.2,444,267.3"
size: 4x4
header_rows: 1
columns[4]: Interval,Plots,Yield (kg),Water (l)
count: 4 of 4 total
truncated: false
cells[16]{row,col,span,bbox,text}:
  1,1,1,"72,198.2,111.1,213.4",Interval
  ...
  3,3,1,"300,234.2,327.5,249.3","21.75"
  ...
```

(The output is trimmed.) A value is cited by the page, the table's block id and the row and column of
its cell: the yield of "Every two days" is row 3, column 3 of table `b1a4cbf98302c` on page 2.

## Tables over page breaks

A table that runs over a page break is stored as one table block per page, linked as a chain (see
"What indexing extracts"). `table <job> <block-id>` still shows the one block it is asked for, so a
citation of a cell resolves to the same row and column as before. For a part of a chain it adds, after
the caption fields:

- `part`: `2 of 3`;
- `head`: the block id of the first part;
- `before` and `after`: the block ids of the neighbouring parts, where they exist;
- `split_row: true` when the first row of this part continues the last row of the part before
  (a cell that runs over the break in a table with drawn lines);

and a help line with the command that reads the whole chain.

```text
$ analyze-document-axi table 230ee73a0279a911 b94d4de6d4d90 --max-tokens 500
job: 230ee73a0279a911
file: statement.pdf
table: b94d4de6d4d90
page: 3
label: null
bbox: "40,109.4,540,679.4"
size: 44x4
header_rows: 0
columns[4]: Tanggal,Keterangan,No. Rekening Tujuan,Jumlah
part: 2 of 2
head: ba13b6312841c
before: ba13b6312841c
source: "<store>/jobs/230ee73a0279a911/blocks.json"
count: 6 of 44 total
truncated: true
next: c8.6
cells[24]{row,col,span,bbox,text}:
  1,1,1,"40,109.4,80,120.4",15/12/2026
  ...
```

The later part holds the column names of the first part (`columns`) although it prints no header row,
and its `header_rows` is 0.

`table <job> <block-id> --chain`, given the id of any part, returns the whole chain as one table:

- `table` (the id of the first part) and `pages` (`442-444`, or one page);
- `parts`, one row per part: `part`, `id`, `page`, `label`, `rows`, `header_rows`, `split_row`;
- `size` (all rows by the columns), and `header_rows`, `columns`, `name` and `caption` of the first
  part;
- `count` (rows shown out of the rows of all parts), `truncated` and `next`;
- `cells`, one entry per non-empty cell of every part in order: `part`, the 1-based `row` and `col`
  in that part, `span`, `bbox` and `text`.

A cell is cited by the part that prints it. A cell entry with `part: 2`, `row: 3`, `col: 2` is cited
with the page and block id of the second `parts` row, as `[p3 <id of part 2> r3c2]`. The view shows
whole rows only. `next` continues at the first row not shown, in whichever part it lies, so following
the cursors returns every cell of every part once. A cursor that points outside the chain, `--chain`
without a block id, and `--chain` with `--limit` or `--offset` are usage errors (exit code 2). A table
that does not continue is a chain of one part.

```text
$ analyze-document-axi table d0ae2f3cdfa75977 bb68e6dcc6f0a --chain --max-tokens 500
job: d0ae2f3cdfa75977
file: tools.pdf
table: b7474031dc148
pages: 2-3
parts[2]{part,id,page,label,rows,header_rows,split_row}:
  1,b7474031dc148,2,null,17,0,false
  2,bb68e6dcc6f0a,3,null,8,0,true
size: 25x3
header_rows: 0
columns[3]: c1,c2,c3
source: "<store>/jobs/d0ae2f3cdfa75977/blocks.json"
count: 8 of 25 total
truncated: true
next: c5.8
cells[24]{part,row,col,span,bbox,text}:
  ...
```

## As a CSV file

`table <job> <block-id> --csv <file>` writes that one table to `<file>` and prints a short summary in
place of the cells. It reads the job store only, so it works after the original document was moved or
deleted, and on an EPUB job or a redacted job (the file of a redacted job holds its placeholders, never
the values that were replaced). The file name must end in `.csv`; missing folders are created, an
existing file of that name is replaced, and no other file is written. A folder as the target is an
error (exit code 1). `--csv` needs a table block id and cannot be combined with `--cursor`; `--raw`
needs `--csv`; these are usage errors (exit code 2) and nothing is written.

The file is the table as stored: one record per stored row, header rows included and first, not merged,
and one field per column, so record n, field m is the cell cited as `r<n>c<m>`. No header record is
added. A row or column without a cell gives an empty field; a cell that spans several columns stands in
its first column and the columns it covers are empty. A field holds the stored text, so `12.500.000,00`
stays text. The encoding is UTF-8 without a byte order mark, with a comma between fields and `\r\n`
after every record, the last included; a field with a comma, a double quote or a line break is
enclosed in double quotes and its quotes are doubled. The same table gives the same bytes, and a second
run prints `status: already up to date` and leaves the file alone. Load it with every field as text:

```python
import pandas as pd

table = pd.read_csv("transactions.csv", header=None, dtype=str, keep_default_na=False)
```

The output holds the job, file, table block id, page, label, box, `size`, `header_rows` and `columns`,
the `name` and `caption` when a caption names the table, then `csv` (the absolute path), `status`
(`written` or `already up to date`), `records`, `fields` (rows times columns) and `guarded`.

A `.csv` file opens in a spreadsheet on a double click, and the text of a document is not trusted. A
cell that starts with `=`, `+`, `-`, `@`, a tab, a carriage return, a line feed or the full-width form of
`=`, `+`, `-` or `@` is therefore written with an apostrophe before it, and `guarded` counts those cells.
A cell that starts with `+` or `-` and holds nothing but digits, spaces, `.`, `,`, `%`, `+` and `-` is
written as stored (`-1.250,00`, `-`, `+62 812-0000-0000`). Excel can drop the apostrophe when the file
is saved and opened again, so treat a saved file with the same care as the document. `--raw` writes
every cell as stored and `guarded` is 0; when cells were guarded, a help line holds the same command
with `--raw`.

```text
$ analyze-document-axi table a3b9db6385cb03bf b1a9e78b41884 --csv out/transactions.csv
job: a3b9db6385cb03bf
file: statement.pdf
table: b1a9e78b41884
page: 2
label: null
bbox: "40,81.4,516.7,158.4"
size: 6x5
header_rows: 1
columns[5]: Tanggal,Keterangan,Debit,Kredit,Saldo
csv: "<folder>/out/transactions.csv"
status: written
records: 6
fields: 30
guarded: 0
source: "<store>/jobs/a3b9db6385cb03bf/blocks.json"
help[3]: Run `analyze-document-axi table a3b9db6385cb03bf b1a9e78b41884` to read the cells with their boxes,Run `analyze-document-axi page a3b9db6385cb03bf --page 2` to read its page,Run `analyze-document-axi table a3b9db6385cb03bf` to list the tables
```

The first lines of `out/transactions.csv`:

```text
Tanggal,Keterangan,Debit,Kredit,Saldo
01/12/2026,Setoran tunai,"0,00","5.000.000,00","5.000.000,00"
03/12/2026,Pembelian Melati,"2.500.000,00","0,00","2.500.000,00"
```

### A chain as one CSV file

`table <job> <block-id> --csv <file> --chain` writes the rows of all parts, in order, as one file. The
repeated header rows of later parts are left out (the first part's header rows stay), and a first row
that continues the row before (`split_row`) is joined to that record, column by column with one space.
Without `--chain` the file holds the named part only. The output is that of the first part, with
`size` as `<records>x<columns>`, and after `fields` three more fields: `parts`, `joined_rows` and
`dropped_header_rows`. The records are the rows of all parts minus `joined_rows` and
`dropped_header_rows`. The same table of the example above, written with `--chain`, joins the cell
that runs over the break:

```text
$ analyze-document-axi table d0ae2f3cdfa75977 b7474031dc148 --csv out/tools.csv --chain
job: d0ae2f3cdfa75977
file: tools.pdf
table: b7474031dc148
page: 2
label: null
bbox: "66,115.4,448.7,700.4"
size: 24x3
header_rows: 0
columns[3]: c1,c2,c3
csv: "<folder>/out/tools.csv"
status: written
records: 24
fields: 72
parts: 2
joined_rows: 1
dropped_header_rows: 0
guarded: 0
source: "<store>/jobs/d0ae2f3cdfa75977/blocks.json"
help[3]: ...
```

The record that holds the cut row, from `out/tools.csv`:

```text
Alat 16,Tahan lama dan mudah dipasang di ruang terbuka,Mahal
```
