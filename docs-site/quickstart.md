# Quick start

One worked path, from a PDF to a Markdown source pack. The examples use an invented three-page report
about watering tomatoes (`greenhouse.pdf`) with bookmarks, a code listing, one table and one figure.
Replace it with your own file and `<job>` with the job id that `index` prints (any unique prefix of at
least 4 characters works).

```text
analyze-document-axi index greenhouse.pdf
analyze-document-axi toc <job>
analyze-document-axi section <job> s4
analyze-document-axi search <job> learning_rate
analyze-document-axi table <job>
analyze-document-axi table <job> <block-id> --csv out/harvest.csv
analyze-document-axi export <job> --out notes-src
```

The outputs below are real; long ones are trimmed, and the long `source:` and `store:` paths are
shortened.

## 1. Index the PDF

```text
$ analyze-document-axi index greenhouse.pdf
job: 4a95e9de7a958cb5
file: greenhouse.pdf
pages: 3
pages_without_text: 0
blocks: 21
code_blocks: 1
table_blocks: 1
figure_blocks: 1
caption_blocks: 2
footnote_blocks: 0
reference_entries: 0
furniture_blocks: 6
sections: 5
toc_source: bookmarks
reused: false
seconds: 0.12
store: ./.analyze-document/jobs/4a95e9de7a958cb5
help[4]: Run `analyze-document-axi toc 4a95e9de7a958cb5` to see the table of contents,...
```

[`index`](reference/index-command.md) reads the text layer once and prints the job id. Running it again
on the same file does no work and says `reused: true`. Progress, if any, goes to stderr. The counts say
what was found: here one code block, one table, one figure with its caption, and the table's caption (a
caption is a block of its own); a document with footnotes or a reference list would show them in
`footnote_blocks` and `reference_entries`.

## 2. Read the table of contents

```text
$ analyze-document-axi toc 4a95
job: 4a95e9de7a958cb5
file: greenhouse.pdf
toc_source: bookmarks
source: ./.analyze-document/jobs/4a95e9de7a958cb5/sections.json
count: 5 of 5 total
sections[5]{id,level,title,page,label}:
  s1,1,1. Introduction,1,i
  s2,2,1.1 Method,1,i
  s3,1,2. Results,2,"1"
  s4,2,2.1 Learning rate of the fertiliser model,2,"1"
  s5,1,3. Conclusion,3,"2"
```

[`toc`](reference/toc.md) lists the sections with their physical page and printed label. Here the
first page is labelled `i` and the second `1`, so a citation can say both.

## 3. Read one section

```text
$ analyze-document-axi section 4a95 s4
job: 4a95e9de7a958cb5
file: greenhouse.pdf
section: s4
title: 2.1 Learning rate of the fertiliser model
level: 2
path: 2. Results
pages: 2-3
toc_source: bookmarks
source: ./.analyze-document/jobs/4a95e9de7a958cb5/blocks.json
count: 2 of 2 total
truncated: false
hidden_furniture: 2
blocks[2]{id,page,label,kind,bbox,text}:
  be8754214cb57,2,"1",heading,"72,286.1,311.8,304",2.1 Learning rate of the fertiliser model
  bc00c5f2fa650,2,"1",text,"72,314.2,479.9,356","A simple model predicts the yield from the water use. We fitted it with a learning_rate of 0.05\nand a weight decay of 0.01. ..."
```

[`section`](reference/section.md) returns the blocks of the section with their id, page, label,
bounding box and text. The running head and the page number of the pages are hidden
(`hidden_furniture: 2`).

## 4. Search

```text
$ analyze-document-axi search 4a95 learning_rate
job: 4a95e9de7a958cb5
file: greenhouse.pdf
terms[1]: learning_rate
matches:
  text: 1
  heading: 0
  code: 1
  table: 0
  caption: 0
  footnote: 0
  reference: 0
source: ./.analyze-document/jobs/4a95e9de7a958cb5/blocks.json
count: 2 of 2 total
hits[2]{id,kind,page,label,section,bbox,cell,snippet}:
  bc00c5f2fa650,text,2,"1",s4,"72,314.2,479.9,356","",...from the water use. We fitted it with a learning_rate of 0.05 and a weight decay of 0.01. ...
  b74caa68a5fc2,code,3,"2",s5,"72,151.6,406.8,186.9","","for plot in plots: model = fit(plot.water, plot.yield_kg, learning_rate=0.05) print(plot.name, model.error)"
help[2]: Run `analyze-document-axi section 4a95e9de7a958cb5 s4` to read its section,Run `analyze-document-axi page 4a95e9de7a958cb5 --page 2` to read its page
```

[`search`](reference/search.md) finds the blocks and table rows that hold every term. A term is
compared literally, so `learning_rate` does not match "learning rate". Here it is in a sentence of
section `s4` and in the code listing of section `s5`.

## 5. Read a table

```text
$ analyze-document-axi table 4a95
job: 4a95e9de7a958cb5
file: greenhouse.pdf
source: ./.analyze-document/jobs/4a95e9de7a958cb5/blocks.json
count: 1 of 1 total
tables[1]{id,page,rows,cols,columns}:
  b6ba5200483ad,2,4,4,Interval | Plots | Yield (kg) | Water (l)

$ analyze-document-axi table 4a95 b6ba5200483ad
job: 4a95e9de7a958cb5
file: greenhouse.pdf
table: b6ba5200483ad
page: 2
label: "1"
bbox: "76,183.4,325,249.7"
size: 4x4
header_rows: 1
columns[4]: Interval,Plots,Yield (kg),Water (l)
name: Table 1
caption: b6e32ed454b76
source: ./.analyze-document/jobs/4a95e9de7a958cb5/blocks.json
count: 4 of 4 total
truncated: false
cells[16]{row,col,span,bbox,text}:
  1,1,1,"76,183.4,108,195.8",Interval
  ...
  3,3,1,"219,219.3,241.5,231.7","21.75"
  ...
```

[`table`](reference/table.md) lists the tables, then returns one table cell by cell. Every cell has
its row, column and box. Amounts stay text, exactly as printed.

To load the table in a spreadsheet or a data library, write it as a CSV file instead of printing its
cells:

```text
$ analyze-document-axi table 4a95 b6ba5200483ad --csv out/harvest.csv
job: 4a95e9de7a958cb5
file: greenhouse.pdf
table: b6ba5200483ad
page: 2
label: "1"
bbox: "76,183.4,325,249.7"
size: 4x4
header_rows: 1
columns[4]: Interval,Plots,Yield (kg),Water (l)
name: Table 1
caption: b6e32ed454b76
csv: "<folder>/out/harvest.csv"
status: written
records: 4
fields: 16
guarded: 0
source: ./.analyze-document/jobs/4a95e9de7a958cb5/blocks.json
help[3]: Run `analyze-document-axi table 4a95e9de7a958cb5 b6ba5200483ad` to read the cells with their boxes,...
```

`out/harvest.csv` holds one record per stored row, the header row first, so record 3, field 3 is the
cell `r3c3`, `21.75`:

```text
Interval,Plots,Yield (kg),Water (l)
Daily,4,18.40,310.5
Every two days,4,21.75,182.0
Weekly,4,12.10,96.5
```

`guarded: 0` says that no cell needed the apostrophe that protects a spreadsheet from a cell that
looks like a formula; see [`table`](reference/table.md#as-a-csv-file).

## 6. Export a source pack

```text
$ analyze-document-axi export 4a95 --out notes-src
job: 4a95e9de7a958cb5
file: greenhouse.pdf
out: <absolute path of notes-src>
status: written
parts: 1
written: 3
removed: 0
tokens: 1051
largest_part: 573
blocks: 15
tables: 1
citations: 15
hidden_furniture: 6
help[3]: "Read notes-src/index.md first: it lists the parts and the sections",...
```

[`export`](reference/export.md) writes `notes-src/index.md`, `notes-src/parts/001.md` and
`notes-src/manifest.json`. Every block in a part has a citation line such as `[p2 bc00c5f2fa650]`.
To export one chapter and not the whole document, add `--section <id>` with an id from `toc`, for
example `export 4a95 --out notes-s3 --section s3`: the pack then holds section `s3` and its subsection
`s4` only, in a folder of its own. See [notes from an export](guide/notes.md) for how an agent uses the
pack.

## Good to know

- Jobs are stored in `./.analyze-document/` in the folder you run the tool in. See
  [configuration](guide/configuration.md).
- Every command prints one TOON document, keeps it within `--max-tokens` (4000 by default) and ends
  with `help:` lines that name the next command. See [lookups](guide/lookups.md).
- Run any command with `--help` for its flags and examples.

Next: [what `index` extracts](guide/indexing.md), or the [command reference](reference/index.md).
