# What indexing extracts

`index` reads the text layer of a PDF, the straight lines and shapes drawn on its pages and the
places of its embedded images once, and stores what it finds in a job folder. It uses no model, no OCR, no GPU and no network. This page lists what ends up in the job, so you know what a lookup can
and cannot return.

## Blocks

The text of each page is stored as **blocks**, in the order the PDF's text layer gives them. A block
has:

- a **kind**: `text`, `heading`, `code`, `table`, `caption`, `figure`, `footnote` or `reference`;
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

## Figures and captions

A **caption** is a text block whose first line starts with `Figure`, `Fig.`, `Table` and a number
(`Figure 3`, `Table A.1`, `Fig. 2.4`) followed by a colon, a full stop, a bar or a dash, or set in a
bold or different font. It is stored as a block of kind `caption` with the text unchanged. A line
such as `Figure 3 shows the results`, set like the body text, is ordinary text.

A **figure** is a `figure` block: the place of a picture or drawing. A figure is found from its
caption: the tool takes the drawn shapes, embedded images and small label text next to the caption,
up to the nearest paragraph of body text, and stores their common box. Pictures without a caption
(a cover, a formula set as an image) also become figure blocks when they are large enough and do
not repeat on every page, as a logo does.

- A figure block holds no text. Its record gives the `graphics` it is made of (`image`, `drawing` or
  `mixed`), its name (`Figure 3`) and the caption block that names it.
- A caption block records the figure or table it names, so you can go from the caption to the
  figure (`figure <job> <block-id>`) and back, and from a table to its caption (`table`).
- All the figures of a document are expected on one side of their captions (all below, or all
  above); a figure on the other side is not linked. A figure that was pushed to the page after its
  caption is found when the caption ends its page.
- Text drawn inside a figure (axis labels, sub-captions) stays as blocks of its own.

The tool does **not** read what a figure shows. To see it, render the figure with
`figure <job> <block-id> --image` and open the PNG. Figures on rotated pages are not located, and
a figure that ends on the page before its caption is not linked.

## Footnotes and reference lists

A **footnote mark** is a small piece of text, at most four characters, set in a smaller size than
the rest of its line and raised above the line: the `1` of `tokens.1`. The tool reads these marks
from the text layer. A mark stays in the text exactly where the PDF has it, as a bare number or sign
(`tokens.1`): the stored text is never rewritten. A quote from it leaves the mark out (`tokens.`).

- A **footnote** is a paragraph set below the body size whose first line starts with a raised
  number (up to three digits) or one of the signs `*`, `†`, `‡`, `§`, `¶`, `‖`. It is stored as a
  block of kind `footnote`; a block that holds several notes (one after the other at the foot of the
  page) is one block, and its `markers` name them.
- A **note link** joins a mark in a body paragraph, heading or caption to the footnote block with
  that marker on the **same page**. `page` and `section` show the links in a `notes` list (`block`,
  `marker`, `note`), and an export names them on the citation line. A raised number with no
  footnote of that number on its page (an exponent, an ordinal such as `2nd`, a mark in a table cell)
  gets no link and no record.
- A **reference list** is the run of paragraphs under a heading (or a one-line paragraph) that reads
  `References`, `Bibliography`, `Works cited` or `Literature cited`, up to the next heading. Its
  paragraphs are stored as blocks of kind `reference`. The tool records where each **entry** starts
  in them: at each line that starts with a label (`[12]`, `[Knu84]` or `12.`; numbers must count up
  by one), or, in a list without labels, at each paragraph on the left edge of its column. No block
  is merged or split, so one entry can span several blocks and one block can hold several entries.
  [`reference`](../reference/reference.md) lists the entries and finds the one a citation names.

The summary of `index` counts `footnote_blocks` and `reference_entries`. Limits:

- Only PDF files. Footnote and bibliography markup of an [EPUB](epub.md) is not read, and an EPUB job
  has no footnote or reference block.
- A footnote is recognised on the page of its mark only. A note that continues on the next page, a
  mark on another page than its note and a mark inside a table get no link.
- A list needs a `References` or `Bibliography` type of heading. The notes at the end of a chapter,
  and a list under another heading (`Further reading`, `Notes`), stay plain text.
- A citation in the text is not linked to its entry; look it up with `reference`.
- Entries are stored text. The tool does not split an entry into author, title and year.

## What is left out

Scanned PDFs, DRM-protected EPUBs, the content of figures (figures are located with their captions, their content
is not read or described), and the recognition of equations are not supported; footnotes and reference
lists are recognised in PDF files only, within the limits above. See [what it does not do yet](../index.md#what-it-does-not-do-yet).

## Re-indexing

Indexing a file that already has a finished job does nothing and reports `reused: true`. `--force`
extracts again. A job written by an older extraction schema is extracted again automatically.
Where jobs live is described in [configuration](configuration.md).
