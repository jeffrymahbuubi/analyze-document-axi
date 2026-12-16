# section

Read the blocks of one section, subsections included

## Usage

```text
analyze-document-axi section [--cursor C] [--furniture] [--max-tokens N] [-h] job section
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `section` |  | section id from `toc`, for example s4 |
| `--cursor C` |  | continue after the lines shown by an earlier output (its `next` value) |
| `--furniture` |  | include running headers and footers |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi section 3f2a9c01 s4
analyze-document-axi section 3f2a9c01 s4 --cursor c211.0
analyze-document-axi section 3f2a9c01 s4 --furniture --max-tokens 1500
```

## Notes

`section <job> <section-id>` returns the section's `id`, `title`, `level`, the titles of its ancestors
(`path`), its page range (`pages`), its direct child sections as `children` (`id`, `title`, `page`) and
the blocks it covers, subsections included, in document order. Each block row holds `id`, `page`,
`label`, `kind`, `bbox` and `text`. Get the section ids from [`toc`](toc.md); an unknown id is an
error with a `help` line holding the `toc` command.

Figure and caption blocks show as in [`page`](page.md): a figure block holds a pointer, its caption
is a block of kind `caption` with its text.

Footnote and reference blocks show with the kinds `footnote` and `reference`, and a `notes` list
(`block`, `marker`, `note`) after `blocks` names the footnote block of every mark that a shown block
holds, as in [`page`](page.md). The output has no `notes` field when no shown block holds a linked
mark, and a cut output counts `notes` in its budget.

Tables, hidden headers and footers (`hidden_furniture`, `--furniture`), `truncated` and the `next`
cursor work as in [`page`](page.md).

```text
$ analyze-document-axi section fc7b s3
section: s3
title: 2. Results
level: 1
pages: 2-3
toc_source: bookmarks
children[1]{id,title,page}:
  s4,2.1 Learning rate of the fertiliser model,2
count: 5 of 5 total
truncated: false
hidden_furniture: 2
blocks[5]{id,page,label,kind,bbox,text}:
  b627ffd3e4838,2,"1",heading,"72,78.6,166.5,106.1",2. Results
  ...
```

(The output is trimmed; the blocks of the section are followed by a `tables` list with the rows of its
table.)
