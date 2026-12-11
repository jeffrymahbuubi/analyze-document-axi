# Quick start

One worked path, from a PDF to a Markdown source pack. The examples use an invented three-page report
about watering tomatoes (`greenhouse.pdf`) with bookmarks, a code listing and one table. Replace it
with your own file and `<job>` with the job id that `index` prints (any unique prefix of at least 4
characters works).

```text
analyze-document-axi index greenhouse.pdf
analyze-document-axi toc <job>
analyze-document-axi section <job> s4
analyze-document-axi search <job> learning_rate
analyze-document-axi table <job>
analyze-document-axi export <job> --out notes-src
```

The outputs below are real; long ones are trimmed, and the long `source:` paths are shortened.

## 1. Index the PDF

```text
$ analyze-document-axi index greenhouse.pdf
job: fc7b2cffdce68b36
file: greenhouse.pdf
pages: 3
pages_without_text: 0
blocks: 18
code_blocks: 1
table_blocks: 1
furniture_blocks: 6
sections: 5
toc_source: bookmarks
reused: false
seconds: 0.01
store: ./.analyze-document/jobs/fc7b2cffdce68b36
help[3]: Run `analyze-document-axi toc fc7b2cffdce68b36` to see the table of contents,...
```

[`index`](reference/index-command.md) reads the text layer once and prints the job id. Running it again
on the same file does no work and says `reused: true`. Progress, if any, goes to stderr.

## 2. Read the table of contents

```text
$ analyze-document-axi toc fc7b
job: fc7b2cffdce68b36
file: greenhouse.pdf
toc_source: bookmarks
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
$ analyze-document-axi section fc7b s4
section: s4
title: 2.1 Learning rate of the fertiliser model
level: 2
path: 2. Results
pages: 2-3
count: 2 of 2 total
truncated: false
hidden_furniture: 2
blocks[2]{id,page,label,kind,bbox,text}:
  bb64e41299620,2,"1",heading,"72,287,330.3,306.3",2.1 Learning rate of the fertiliser model
  bb9ec25436360,2,"1",text,"72,332,520.7,379.6","A simple model predicts the yield from the water use. We fitted it with a learning_rate of 0.05\nand a weight decay of 0.01. ..."
```

[`section`](reference/section.md) returns the blocks of the section with their id, page, label,
bounding box and text. The running head and the page number of the pages are hidden
(`hidden_furniture: 2`).

## 4. Search

```text
$ analyze-document-axi search fc7b learning_rate
terms[1]: learning_rate
matches:
  text: 1
  heading: 0
  code: 0
  table: 0
count: 1 of 1 total
hits[1]{id,kind,page,label,section,bbox,cell,snippet}:
  bd24c3aca7477,text,2,"1",s4,"72,332,520.7,379.6","","...from the water use. We fitted it with a learning_rate of 0.05 and a weight decay of 0.01. ..."
help[2]: Run `analyze-document-axi section fc7b2cffdce68b36 s4` to read its section,Run `analyze-document-axi page fc7b2cffdce68b36 --page 2` to read its page
```

[`search`](reference/search.md) finds the blocks and table rows that hold every term. A term is
compared literally, so `learning_rate` does not match "learning rate".

## 5. Read a table

```text
$ analyze-document-axi table fc7b
count: 1 of 1 total
tables[1]{id,page,rows,cols,columns}:
  b1a4cbf98302c,2,4,4,Interval | Plots | Yield (kg) | Water (l)

$ analyze-document-axi table fc7b b1a4cbf98302c
table: b1a4cbf98302c
page: 2
label: "1"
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

[`table`](reference/table.md) lists the tables, then returns one table cell by cell. Every cell has
its row, column and box. Amounts stay text, exactly as printed.

## 6. Export a source pack

```text
$ analyze-document-axi export fc7b --out notes-src
job: fc7b2cffdce68b36
file: greenhouse.pdf
status: written
parts: 1
written: 3
removed: 0
tokens: 863
largest_part: 544
blocks: 12
tables: 1
citations: 12
hidden_furniture: 6
help[3]: "Read notes-src/index.md first: it lists the parts and the sections",...
```

[`export`](reference/export.md) writes `notes-src/index.md`, `notes-src/parts/001.md` and
`notes-src/manifest.json`. Every block in a part has a citation line such as `[p2 bd24c3aca7477]`.
See [notes from an export](guide/notes.md) for how an agent uses the pack.

## Good to know

- Jobs are stored in `./.analyze-document/` in the folder you run the tool in. See
  [configuration](guide/configuration.md).
- Every command prints one TOON document, keeps it within `--max-tokens` (4000 by default) and ends
  with `help:` lines that name the next command. See [lookups](guide/lookups.md).
- Run any command with `--help` for its flags and examples.

Next: [what `index` extracts](guide/indexing.md), or the [command reference](reference/index.md).
