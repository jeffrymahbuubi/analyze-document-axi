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
`table <rows>x<columns>, see tables` and its data rows follow in a `tables` list. A figure block shows
`figure 200x160 pt (image), Figure 1` (its size in points, `image`, `drawing` or `mixed`, and the
name its caption gives, or `no caption`); its caption is the next block, of kind `caption`, with its
text. The `help` lines then name `figure <job> <block-id> --image` to render the first figure shown. Running headers and
footers are hidden and counted as `hidden_furniture`; `--furniture` includes them with the kind
`header` or `footer`.

A footnote at the foot of a page is a block of kind `footnote`, and the paragraphs of a reference
list are blocks of kind `reference`; both show their text whole, as stored. When a block holds the
mark of a footnote on the same page, the output has a `notes` list after `blocks` (after `tables`
when there is one) with one row per mark: `block` (the block that holds the mark), `marker` and `note`
(the footnote block). The mark itself stays in the text (`tokens.1`), so a quote leaves it out. A page
without such a mark has no `notes` field. See
[footnotes and reference lists](../guide/indexing.md#footnotes-and-reference-lists).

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

(The output is trimmed.) A page with a footnote:

```text
$ analyze-document-axi page 49ff --page 1
...
blocks[5]{id,kind,bbox,text}:
  b18e512590e47,heading,"72,45,153.7,64.3",Introduction
  ...
  bd8b7040e2938,text,"72,159,265.5,185","Tokens were counted twice.1 Then merged.\nCosts rose by a third2 in the second year."
  ...
  ba700e4521e64,footnote,"72,551.1,177.9,580.4","1The count excludes padding.\nIt was checked by hand.\n2Costs are given in euros."
notes[2]{block,marker,note}:
  bd8b7040e2938,"1",ba700e4521e64
  bd8b7040e2938,"2",ba700e4521e64
```

More on cursors and the token budget: [lookups](../guide/lookups.md).

### On an EPUB job

A page of an EPUB job is one content document of the book, in reading order (see
[EPUB files](../guide/epub.md)). The head holds `href`, the path of that document in the book, in
place of `size`, and each block row holds `cfi` (a path to its element, such as `/6/4!/4/6`) in place
of `bbox`; a block has no box and the tool never invents one. `label` in the head is `null`: the
printed page is a property of a block, not of a page.

`--label L` returns the blocks whose printed page label is `L`, in document order, with `page` set to
the content document of the first one. Such a view can run on into the next document, so its rows
also hold `page`. Cursors and `--max-tokens` work as for `--page`. The command fails with exit code 1
when the book has no printed page labels (`this EPUB has no printed page labels, so --label 5 cannot
match`) or none equals `L`; the `help` line gives `page <job> --page <n>`.

```text
$ analyze-document-axi page 7c1e --page 2
job: 7c1e0b94a2f35d68
file: book.epub
page: 2
pages: 12
label: null
href: OEBPS/ch02.xhtml
count: 3 of 3 total
truncated: false
blocks[3]{id,kind,cfi,text}:
  b1d2c9f40a7e3,heading,/6/4!/4/2,Setup
  b8e07a5c3d916,text,/6/4!/4/4,Run it twice.
  b4a9d7e21c0f5,code,/6/4!/4/6,"def f():\n    return 1"
```
