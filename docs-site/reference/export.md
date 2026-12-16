# export

Write an indexed document as a Markdown pack with a citation per block

## Usage

```text
analyze-document-axi export --out DIR [--max-part-tokens N] [--section ID] [--force] [--max-tokens N] [-h] job
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `--out DIR` |  | folder to write the pack into |
| `--max-part-tokens N` | `8000` | largest part in tokens, 2000-20000 |
| `--section ID` |  | export one section, subsections included (id from toc), instead of the whole document |
| `--force` |  | write into a folder that holds other files, another job's pack or edited pack files |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi export 3f2a9c01 --out notes-src
analyze-document-axi export 3f2a9c01 --out notes-src --max-part-tokens 4000
analyze-document-axi export 3f2a9c01 --out notes-s4 --section s4
```

## Notes

`export` writes `index.md`, `parts/001.md`, `parts/002.md`, ... and `manifest.json` into the `--out`
folder, creating it when needed. The parts hold the whole text of the document, in order, with a
citation `[p<page> <block id>]` before every block and a citation per table cell. A figure is one line
with its place, size and caption, and a caption line says which figure or table it names. Running
headers and footers are left out. How an agent uses the pack: [notes from an export](../guide/notes.md).

In a PDF pack the citation line of a note and a reference entry carries a few words, first on the
line and joined to the other notes by `; `: `footnote 1, 2` on a footnote block (its markers),
`reference 12` on a reference block that starts entry 12 (`reference 9-11` when the block holds parts
of the entries 9 to 11, the one it continues included) and `note 1 [p<page> <footnote block id>]` on a
block that holds the mark of a footnote on its page (once per mark, and repeated on every piece of a
cut block). The text below the line is the stored text, mark included. `index.md` of a PDF pack
counts the footnotes and reference entries and explains these words, and an agent finds the entry
behind a citation with [`reference`](reference.md).

```text
[p1 bd8b7040e2938] note 1 [p1 ba700e4521e64]; note 2 [p1 ba700e4521e64]
Tokens were counted twice.1 Then merged.
Costs rose by a third2 in the second year.

[p1 ba700e4521e64] footnote 1, 2
1The count excludes padding.
It was checked by hand.
2Costs are given in euros.

[p2 b8dfdf5923257] reference 1
Anna Berg and Carl Dahl. 2019. Counting tokens.
```

The output holds the job, the file name, the absolute `out` folder, `status` (`written` or
`already up to date`), `parts`, `written`, `removed`, the estimated `tokens` of the pack and of its
`largest_part`, and the numbers of `blocks`, `tables`, `citations` and `hidden_furniture`. A figure counts as a block and a citation; no
picture is written to the pack.

```text
$ analyze-document-axi export fc7b --out notes-src
job: fc7b2cffdce68b36
file: greenhouse.pdf
out: <absolute path of notes-src>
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

Exporting the same job with the same options gives byte-identical files; a second run says
`already up to date` and writes nothing. `--max-part-tokens` outside 2000 to 20000 is a usage error.

`export` writes only inside `--out` and only its own pack files. It refuses (exit code 1, nothing
changed) a non-empty folder without a pack manifest, the pack of another job, and a pack with a file
edited by hand; the error names the cause and holds the command with `--force`. Even with `--force`,
files that are not part of a pack are never changed or deleted.

### One section

`--section ID` writes the pack of one section instead of the whole document: the blocks of that
section from its start to the next section that is not below it, subsections included, in the same
part format and with the same citations as the whole pack. The id comes from [`toc`](toc.md) and
is matched as [`section`](section.md) matches it. A section that starts or ends in the middle of a
page holds only its own blocks of that page; a block that is not cut into pieces has the same
citation line and the same text as in the whole pack, and heading lines keep the levels of the
document.

```text
$ analyze-document-axi export 3e19 --out notes-s2 --section s2
job: 3e19971f0911d9b4
file: greenhouse.pdf
section: s2
out: <absolute path of notes-s2>
status: written
parts: 1
written: 3
removed: 0
tokens: 632
largest_part: 131
blocks: 6
tables: 0
citations: 6
hidden_furniture: 0
help[3]: "Read notes-s2/index.md first: it lists the parts and the sections",...
```

The `section` field is in the output only with the flag. `index.md` names the section in its title
and in a line that gives the id, title, level, pages and the sections above it, and says that the
pack holds this section and its subsections only:

```text
- Section: s2 Watering (level 1, pages 2); this pack holds this section and its subsections only, not the whole document.
```

Its `Sections`, `Tables`, `Figures`, `Footnotes`, `Parts`, `Tokens` and `Left out` lines and its
section table count the pack; `Pages` stays the page count of the document, and each part file names
the section in its first line. A footnote, figure or caption citation can name a block outside the
section; it is printed as in the whole pack, `index.md` says how many there are (`Links out of this
section`) and the block is read with [`page`](page.md). Reference entries of another section are
not added; `index.md` names the [`reference`](reference.md) command. A section without blocks gives
`parts: 0` and only `index.md` and `manifest.json`. The manifest holds a `section` entry (id, title,
level, first and last page) and the same schema name as a whole pack; a whole pack has no such
entry. An unknown id exits with code 1 and creates nothing; the error names the number of
sections and a help line holds the `toc` command. On an EPUB job and on a redacted job the section
pack follows the rules of their whole packs; in a redacted job the section title holds the
placeholders too.

A folder holds the pack of one scope. Writing the whole document, or another section, into the
folder of a section pack, and a section into the folder of a whole pack, is refused with exit code
1 and nothing is changed; the error names both scopes and the help lines hold the command with
`--section ID --force` and the advice to pass another folder with `--out` to keep both packs. With
`--force` the folder is rewritten and the parts of the old pack are removed.

### On an EPUB job

The pack has the same layout and the same citation, `[p<page> <block id>]`, where `<page>` is the
content document of the book (see [EPUB files](../guide/epub.md)). `index.md` says that the source is
an EPUB and that `p<n>` is its n-th content document, not a printed page. When the book marks page
breaks, a part holds the line `<!-- printed page <label> -->` before the first block of each printed
page. A figure line names the image entry of the book in place of a size in points, and a
`figure --image` call copies that file:

```text
[p4 b0f3a2c4d5e6c] figure images/a.png (image); Figure 4-1, caption [p4 b4e1c0a97d21e]
```

The pack of an EPUB job holds no `footnote`, `reference` or `note` words and no `Footnotes:` line:
footnotes and reference lists are recognised in PDF files only. Exporting the same job twice
rewrites no file.
