# table

List the tables of an indexed document, or read one table cell by cell

## Usage

```text
analyze-document-axi table [--cursor C] [--limit N] [--offset N] [--max-tokens N] [-h] job [block_id]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `block_id` |  | full id of a table block (see `table <job>`) |
| `--cursor C` |  | continue after the rows shown by an earlier output (its `next` value) |
| `--limit N` |  | tables to list (default 200; list form only) |
| `--offset N` |  | tables to skip (default 0; list form only) |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi table 3f2a9c01
analyze-document-axi table 3f2a9c01 b4e1c0a97d21
analyze-document-axi table 3f2a9c01 b4e1c0a97d21 --cursor c212.15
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
