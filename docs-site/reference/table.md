# table

List the tables of an indexed document, or read one table cell by cell

## Usage

```text
analyze-document-axi table [--cursor C] [--csv FILE] [--raw] [--limit N] [--offset N] [--max-tokens N] [-h] job [block_id]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `block_id` |  | full id of a table block (see `table <job>`) |
| `--cursor C` |  | continue after the rows shown by an earlier output (its `next` value) |
| `--csv FILE` |  | write the table as a CSV file, one record per stored row, instead of printing its cells |
| `--raw` |  | with --csv: write every cell as stored, without the formula guard |
| `--limit N` |  | tables to list (default 200; list form only) |
| `--offset N` |  | tables to skip (default 0; list form only) |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi table 3f2a9c01
analyze-document-axi table 3f2a9c01 b4e1c0a97d21
analyze-document-axi table 3f2a9c01 b4e1c0a97d21 --csv results.csv
```

## Notes

`table <job>` lists the tables of the document with `id`, `page`, `rows`, `cols` and the column names
joined by ` | `. A job without tables says that 0 tables were found and exits 0.

`table <job> <block-id>` returns one table: its `page`, `label`, `bbox`, `size`, `header_rows`, the
`columns`, its `name` (`Table 1`) and `caption` (the block id of the caption block) when a caption
names the table, and `cells`, one entry per non-empty cell in row and column order with its 1-based `row`,
1-based first `col`, `span`, `bbox` and `text`. Header rows are included as rows. An empty cell has
no entry. Cell texts are strings exactly as stored (`12.500.000,00` is text, not a number).

A table is shown in whole rows only. When rows are left, the output says `truncated: true`, holds a
`next` cursor and a `help` line with the command that continues it; `--cursor` continues at the first
row not shown. The block id must be the id of a `table` block; the id of another kind is an error that
points to `page`. `--limit` and `--offset` apply to the list form only, `--cursor` to the one-table form.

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
