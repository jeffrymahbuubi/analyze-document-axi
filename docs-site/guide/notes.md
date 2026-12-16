# Notes from an export

`export` writes an indexed PDF as a **source pack**: plain Markdown files with the whole text of the
document and a citation before every block. Your own agent reads the pack and writes the notes, a
summary or an Agent Skill. The tool does no synthesis: it calls no model, opens no network connection
and puts nothing in the pack but stored text, citations and layout.

```text
analyze-document-axi export <job> --out notes-src
```

## Pack layout

```text
notes-src/
  index.md          start here
  manifest.json     machine-readable list of the pack
  parts/
    001.md          the text, in document order
    002.md
    ...
```

`index.md` holds the file name, the job id, the counts of pages, sections, tables, figures, footnotes and
reference entries (PDF) and parts, the citation format, the commands that check a citation (with this job's id filled in), a table of the
parts (pages, sections, tokens) and a table of the sections (id, level, title, pages and the part
file where it starts). This is the start of one (a PDF pack also has the `Footnotes` line):

```text
# Source pack: greenhouse.pdf

- Job: fc7b2cffdce68b36
- Pages: 3
- Sections: 5 (bookmarks)
- Tables: 1
- Figures: 1 (1 with a caption)
- Footnotes: 2, reference entries: 31
- Parts: 1
- Tokens: 544 in the parts
- Left out: 6 running header and footer blocks
- Cite a block as `[p<page> <block id>]` and a table cell as `[p<page> <block id> r<row>c<col>]`; keep the citations in your notes.
- Check a citation: `analyze-document-axi page fc7b2cffdce68b36 --page <page>` shows the page, ...
- Leave the names and personal details of private people out of your notes.

## Sections

| id | level | title | pages | part |
|---|---|---|---|---|
| s1 | 1 | 1. Introduction | 1 | parts/001.md |
| s2 | 2 | 1.1 Method | 1 | parts/001.md |
| s3 | 1 | 2. Results | 2 | parts/001.md |
...
```

## What a part holds

The parts hold every block that is not a running header or footer, in the stored order. Each section
starts with a Markdown heading that holds its id and title, deeper sections with more `#`. A line
`<!-- p2 = printed page 1 -->` before the first block of a page gives the printed label, when the PDF
defines labels. Citations always use the physical page.

````text
## s3 2. Results

<!-- p2 = printed page 1 -->
[p2 b627ffd3e4838]
2. Results

[p2 b0b2598603674]
Table 1 lists the mean harvest weight per plot for each watering interval. Weights are in
kilograms; water use is in litres per plot.

[p2 b1a4cbf98302c] table 4x4, 1 header row
| row | c1: Interval | c2: Plots | c3: Yield (kg) | c4: Water (l) |
|---|---|---|---|---|
| r2 | Daily | 4 | 18.40 | 310.5 |
| r3 | Every two days | 4 | 21.75 | 182.0 |
| r4 | Weekly | 4 | 12.10 | 96.5 |
````

- **A citation before every block:** `[p<page> <block id>]`. A code block is printed in a fence that is
  longer than any run of backticks inside it, with its spaces and line breaks as stored. A code block
  whose whitespace was rebuilt carries `whitespace rebuilt, verify before quoting` on its citation
  line.
- **Tables:** one Markdown row per data row, with `r<n>` (1-based over all stored rows, so the first
  data row after one header row is `r2`) and one column per table column, headed
  `c<n>: <column name>`. Header rows are not repeated as rows. Cell texts are the stored texts, so
  amounts stay text. A single value is cited as `[p<page> <block id> r<row>c<col>]`, for example the
  yield of "Every two days" is `[p2 b1a4cbf98302c r3c3]`.
- **Figures:** one line, `[p<page> <block id>] figure <size> pt (<graphics>); <name>, caption [p<page>
  <caption id>]` (or `; no caption`), for example `[p3 b3d7a9f10c52e] figure 200x160 pt (image);
  Figure 1, caption [p3 be74cb24c5e74]`. The pack holds no picture and no description of one. The
  caption is cited as a block of its own, and its citation line starts with a note,
  `caption of figure [p3 b3d7a9f10c52e]` (or `caption of table [...]`, or `caption, figure not
  located`), so that you can follow the link from the caption to the figure.
- **Footnotes and notes:** a footnote is a block of its own at the place where the PDF has it (the
  foot of its page), and the citation line holds `footnote` and its markers (`footnote 1, 2` for a
  block with two notes). A block that holds a footnote mark, with its text unchanged (`tokens.1`),
  carries `note <marker> [p<page> <footnote block id>]` on its citation line, once per mark. A
  footnote mark is not part of the quoted words: `tokens.1` is quoted as `tokens.`, and the footnote
  is cited by its own block.
- **Reference entries:** a block of a reference list carries `reference <n>` (`reference 9-11` when
  it holds parts of several entries). Blocks are not merged, so an entry can span several blocks;
  `reference <job> <citation>` returns the whole entry, and an entry is cited by the block in which
  it starts.
- **No line is lost:** each line of each text, heading and code block, and each data row of each
  table, appears exactly once and unchanged.

## Part size

A part holds at most `--max-part-tokens` tokens (default 8000, range 2000 to 20000, estimated as
characters divided by 4). A new part starts at a top-level section when the current part is at least
half full, and a section whose own blocks fit a whole part but not the room left starts a new part. A
block larger than a whole part is cut only after a whole line or table row and continued in the next
part, with the citation line showing `lines <a>-<b> of <n>` or `rows <a>-<b> of <n>`; a continued table
repeats its header.

If the section list is so long that `index.md` would exceed the part size, the deepest levels are left
out of it, with their number and the `toc` command. Top-level sections are always listed.

## One section

To write the pack of one chapter and not the whole document, add `--section <id>` with an id from
`toc`:

```text
analyze-document-axi export <job> --out notes-s3 --section s3
```

The pack holds that section and its subsections in the same part format, with the same citations and
the heading levels of the document; a block that is not cut into pieces reads exactly as in the whole
pack. `index.md` names the section and counts the citations that name a block outside it (a note, a
figure or a caption link): such a block is read with `page`. A folder holds the pack of one scope, so
give a section pack a folder of its own; writing another scope into it is refused unless you add
`--force`. See [one section](../reference/export.md#one-section).

## Repeatable and safe

- Exporting the same job with the same options writes byte-identical files in any folder. The manifest
  holds no date and no local path, only counts, the tool version, the file hashes and one entry per part.
- Running the same command again reports `status: already up to date` and writes nothing. Changing
  `--max-part-tokens`, or indexing the file again, rewrites the files that changed and removes pack
  files that are no longer part of the pack.
- `export` writes only inside `--out`, and only its own pack files. It refuses a non-empty folder
  without a pack manifest, the pack of another job, and a pack with a file you edited by hand. Add
  `--force` to write anyway; even then, files that are not part of a pack are never changed or
  deleted.

## From pack to notes

The Agent Skill that `setup --skill` installs holds this workflow; see [connect your agent](agents.md).

A prompt for your agent can be as short as this:

```text
Read notes-src/index.md, then the parts you need. Write notes on <topic> in notes.md. Cite every
claim with the [p<page> <block id>] citation of the block it comes from. Quote numbers and code
exactly as printed. Check a citation with the page or table command named in index.md.
```

A few habits make the notes trustworthy:

- **Keep the citations.** They are the link back to a page and a box, and `page <job> --page <n>` or
  `table <job> <block-id>` confirms them.
- **Quote, don't retype, numbers and code.** Cells and code are stored as printed. Treat code marked
  `whitespace rebuilt` as indentation to verify.
- **Leave private data out.** The pack holds the text as printed. If the PDF holds names or personal
  details of private people, keep them out of the notes.
- **Use the lookups for gaps.** The pack is the whole text; `search`, `section`, `table`, `figure` and
  `reference` find and confirm a place without reading all parts.
- **Leave footnote marks out of quotes.** A bare number after a word may be a footnote mark: `note`
  on the citation line says so. Cite the footnote by its own block, and the entry behind a citation
  such as `[12]` or `(Author, 2020)` by the block that `reference` names.
- **Name the limits.** Footnotes and reference lists are recognised in PDFs only, a note that
  continues on the next page and the notes at the end of a chapter stay plain text, and equations
  are not recognised; say so in the notes instead of filling the gap in.
- **Look at a figure before you describe it.** A `figure` line gives the place, size and caption of
  a picture only. Take what a figure shows from its caption or from the PNG that
  `figure <job> <block-id> --image` writes, never from memory.
