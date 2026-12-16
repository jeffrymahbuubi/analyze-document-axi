# search

Find the blocks and table rows that hold every search term

## Usage

```text
analyze-document-axi search [--kind KINDS] [--section ID] [--exact] [--sort {rank,page}] [--limit N] [--offset N] [--max-tokens N] [-h] job term [term ...]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `terms` |  | a word or a quoted phrase |
| `--kind KINDS` |  | comma-separated block kinds to search (default all: text,heading,code,table,caption,footnote,reference) |
| `--section ID` |  | search only this section, subsections included (id from `toc`) |
| `--exact` |  | keep only hits with every term as a whole token in the typed case |
| `--sort SORT` | `rank` | rank (best first, default) or page (document order) |
| `--limit N` | `20` | hits to list (default 20) |
| `--offset N` | `0` | hits to skip (default 0) |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi search 3f2a9c01 gradient clipping
analyze-document-axi search 3f2a9c01 "learning rate" --kind text,code --section s4
analyze-document-axi search 3f2a9c01 --exact --limit 5 -- -225.000,00
```

## Notes

`search` finds the blocks that hold **every** term. Each argument is one term; an argument with white
space is a phrase. Terms are compared literally and upper and lower case alike: identifiers and
numbers are never split, stemmed or read as numbers. In a table, each row is searched on its own and a
hit names its cell (`cell: r4c2`). Terms that start with `-` go after `--`. The full rules, with
examples, are in [lookups](../guide/lookups.md#search).

The output holds the `terms`, `matches` (the number of hits per kind), `hidden_furniture` when running
headers and footers hold every term, the `source` path, `count` and `hits` with `id`, `kind`, `page`,
`label`, `section`, `bbox`, `cell` and `snippet`. Hits are ranked unless you give `--sort page`.
Without hits the output says `0 matches for <terms>` and the exit code is 0. `--kind` takes a
comma-separated list of `text`, `heading`, `code`, `table`, `caption`, `footnote` and `reference`; an unknown kind is a usage
error and an unknown section is an error with a `help` line holding `toc`. A caption is searched like
text (`--kind caption` finds only captions) and its first hit with a figure gets a `help` line with
`figure <job> <block-id>`. `figure` is not a search kind: a figure block holds no text, so search it
through its caption. A footnote and a reference entry are searched like text, with a word split at a
line end found whole; `--kind footnote` finds only footnotes and `--kind reference` only reference
entries. The same word in a paragraph, a footnote and a reference entry gives three hits of three
kinds.

```text
$ analyze-document-axi search fc7b interval --kind table
terms[1]: interval
matches:
  table: 1
count: 1 of 1 total
hits[1]{id,kind,page,label,section,bbox,cell,snippet}:
  b1a4cbf98302c,table,2,"1",s3,"72,198.2,111.1,213.4",r1c1,Interval | Plots | Yield (kg) | Water (l)
help[3]: Run `analyze-document-axi section fc7b2cffdce68b36 s3` to read its section,...
```

```text
$ analyze-document-axi search 49ff costs --kind footnote
terms[1]: costs
matches:
  footnote: 1
count: 1 of 1 total
hits[1]{id,kind,page,label,section,bbox,cell,snippet}:
  ba700e4521e64,footnote,1,null,s1,"72,551.1,177.9,580.4","",1The count excludes padding. It was checked by hand. 2Costs are given in euros.
help[2]: Run `analyze-document-axi section 49ff02d084ce7d92 s1` to read its section,...
```

`search` writes nothing and does not open the PDF.
