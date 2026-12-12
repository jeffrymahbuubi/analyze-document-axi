# What indexing extracts

`index` reads the text layer of a PDF and the straight lines drawn on its pages once, and stores what
it finds in a job folder. It uses no model, no OCR, no GPU and no network. This page lists what ends up in the job, so you know what a lookup can
and cannot return.

## Blocks

The text of each page is stored as **blocks**, in the order the PDF's text layer gives them. A block
has:

- a **kind**: `text`, `heading`, `code` or `table`;
- an **id**, such as `bd24c3aca7477`, that stays the same when you index the same file again (even
  with `--force`, even in another store);
- a **physical page** (1 for the first page of the file) and a **bounding box** `x0,y0,x1,y1` in PDF
  points, with the origin at the top left of the page;
- its **text**, with one line per printed row. Words split by a hyphen at a line end keep their hyphen
  and the line break.

Together, page, id and box are the citation of a block.

## Pages and printed labels

The physical page and the label printed on the page are different things. A PDF can label its first
pages `i`, `ii` and then restart at `1`. The tool stores the labels the PDF defines and never derives
a label from the page number. `page` accepts either one (`--page 3` or `--label 1`), and `toc` and
`section` show both. A PDF that defines no labels has none, and the label is shown as `null`.

## Running headers and footers

A short block in the top or bottom margin that repeats on at least three pages is marked as a
`header` or `footer`. This includes page numbers and running heads that change on every page, such as
a chapter title followed by the page number. A block set clearly larger than the body text is never
marked, so a chapter heading near the top of a page stays a heading.

Marked blocks are kept in the job, but `page`, `section` and `search` hide them and say how many they
hid (`hidden_furniture`). `page` and `section` take `--furniture` to show them. `export` leaves them
out of the pack.

## Lines that were drawn in pieces

Some PDFs draw one printed row as several pieces of text. The tool joins the pieces of one row into
one line: with a space when the gap is small, and with a **tab** when it is wide. A tab inside a line
therefore marks a column gap, such as a section number and its title, or two columns of a table. Rows
are never joined across the two columns of a two-column page.

## Code

Consecutive lines set in a monospaced font form one `code` block. The spaces inside a line are stored
exactly as the text layer holds them. When the text layer has no characters for the indentation of a
line, the tool rebuilds it from the line's position, and it rebuilds blank lines from the vertical
gaps. A block with rebuilt whitespace is named in `rebuilt_whitespace` in the lookup output, and in an
export its citation line says `whitespace rebuilt, verify before quoting`.

## Sections

`index` builds one section tree per document and records where it came from (`toc_source`):

| `toc_source` | Meaning |
|---|---|
| `bookmarks` | The PDF has an outline; each bookmark becomes a section. |
| `bookmarks+headings` | Numbered headings were found below bookmark sections and added as subsections. This helps when the bookmarks only list chapters. |
| `heuristic` | The PDF has no bookmarks; sections come from headings found by font size, weight and numbering. |
| `none` | No sections were found. `toc` says so and suggests reading `page <job> --page 1`. |

Section ids are `s1`, `s2`, ... in document order over the whole tree. A bookmark starts at the block
on its target page whose text matches the bookmark title. If no block matches, the section starts at
the first block of that page and `toc --fields anchor` shows `page` instead of `matched`.

## Tables

Tables are found in two ways, both without a model:

- **From the geometry of the text layer.** A region becomes a `table` block when its cells line up in
  at least two columns, at least three rows fill every column and one column besides the first holds
  numbers.
- **From drawn cell borders.** A region becomes a `table` block when straight lines drawn on the page
  form a grid around its text with side lines on the left and right and at least two rows and two
  columns that hold text. Each band between two neighbouring lines is a row or a column, and text
  that wraps over several lines inside one cell stays one cell. This also finds tables of words.

A table that the first rule finds is stored as that rule gives it, whether or not lines are drawn
around it. A table block holds:

- its number of rows and columns;
- every non-empty cell with its row, first column, span, bounding box and text;
- **header rows**: up to three leading rows with at least two cells and no number, which also give
  the **column names** (several header rows are joined with a space). A drawn table of words has no
  header row: its columns are named `c1`, `c2`, ... in `table` and `page`. A drawn table with a column
  of numbers keeps its header rows and their names;
- its `source`: `geometry` for the first way, `rulings` for the second.

Cell text is the text layer's characters, unchanged: `12.500.000,00` stays the string
`12.500.000,00`, never a number. These stay ordinary blocks: grids without lines on their left and
right side, rows that no line separates, tables without lines and without a column of numbers, code
with aligned comments, lists, contents pages with dot leaders and two-column running text. Lines on a
rotated page are not read.

## What is left out

Scanned PDFs, EPUB, the content of figures, and the recognition of footnotes and equations are not
supported. See [what it does not do yet](../index.md#what-it-does-not-do-yet).

## Re-indexing

Indexing a file that already has a finished job does nothing and reports `reused: true`. `--force`
extracts again. A job written by an older extraction schema is extracted again automatically.
Where jobs live is described in [configuration](configuration.md).
