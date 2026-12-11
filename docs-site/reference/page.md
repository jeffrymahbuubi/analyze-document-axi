# page

Read the blocks of one page, by physical index or printed label

## Usage

```text
analyze-document-axi page [--page N] [--label L] [--cursor C] [--furniture] [--max-tokens N] [-h] job
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `--page N` |  | physical page |
| `--label L` |  | printed page label |
| `--cursor C` |  | continue after the lines shown by an earlier output (its `next` value) |
| `--furniture` |  | include running headers and footers |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi page 3f2a9c01 --page 3
analyze-document-axi page 3f2a9c01 --label 1 --max-tokens 1500
analyze-document-axi page 3f2a9c01 --page 14 --cursor c211.0
```

## Notes

Give exactly one of `--page` (the physical page, 1 for the first page of the file) or `--label` (the
page label printed on the page). The output states the physical `page`, the page count `pages` and the
`label` as separate fields. A page out of range, a label that matches no page or that the PDF does not
define, and a label that matches several pages are errors (exit code 1) that say what is wrong.

`page` returns the blocks of the page, each with `id`, `kind`, `bbox` and `text`. A table block shows
`table <rows>x<columns>, see tables` and its data rows follow in a `tables` list. Running headers and
footers are hidden and counted as `hidden_furniture`; `--furniture` includes them with the kind
`header` or `footer`.

The output always says `truncated: true` or `truncated: false`. A cut output holds a `next` cursor and
a `help` line with the command that continues it; pass the cursor with `--cursor`. A page without a
text layer says that it holds 0 text blocks and exits 0.

```text
$ analyze-document-axi page fc7b --label 1 --furniture
page: 2
pages: 3
label: "1"
count: 7 of 7 total
truncated: false
blocks[7]{id,kind,bbox,text}:
  bc59257ba51a9,header,"72,30.3,209.1,42.7",Field Notes on Greenhouse Yields
  b627ffd3e4838,heading,"72,78.6,166.5,106.1",2. Results
  ...
  bb64e62067094,footer,"292.5,792.3,297.5,804.7","2"
```

(The output is trimmed.) More on cursors and the token budget: [lookups](../guide/lookups.md).
