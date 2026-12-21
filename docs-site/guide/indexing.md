# What indexing extracts

`index` reads the text layer of a PDF, the straight lines and shapes drawn on its pages and the
places of its embedded images once, and stores what it finds in a job folder. It uses no model, no OCR, no GPU and no network. This page lists what ends up in the job, so you know what a lookup can
and cannot return.

## Blocks

The text of each page is stored as **blocks**, in the order the PDF's text layer gives them. A block
has:

- a **kind**: `text`, `heading`, `code`, `table`, `caption`, `figure`, `footnote` or `reference`;
- an **id**, such as `bd24c3aca7477`, that stays the same when you index the same file again (even
  with `--force`, even in another store) and when a newer version of the tool rebuilds the job, as
  long as the block keeps its page, its place on the page and its box;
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

Consecutive lines set in a monospaced font form one `code` block. A font counts as monospaced by its
name or flag, or, without either, when the tool measures the same width per character in at least
five different pieces of its text. A code line may hold a symbol of one or two characters from
another font. The spaces inside a line are stored
exactly as the text layer holds them. When the text layer has no characters for the indentation of a
line, the tool rebuilds it from the line's position. Blank lines are rebuilt from the vertical
positions: the step from one line to the next is counted in units of the block's usual line step,
so code set with wide line spacing gets no blank line between every two lines. A block with rebuilt whitespace is named in `rebuilt_whitespace` in the lookup output, and in an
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

Papers numbered the IEEE way are read too: `I.`, `II.` ... are level 1, and below them `A.`,
`1)` and `a)` or `a:` are levels 2 to 4. Each label must be the next one in order, and the heading
must stand on its own line in another font than the body text. A line without a number in the
font of the level 1 headings is a level 1 heading when it reads `REFERENCES`, `ACKNOWLEDGMENT`,
`APPENDIX` (with or without a label and title), `NOMENCLATURE` or `BIOGRAPHIES`. After
`REFERENCES` no numbered heading is looked for, except below an `APPENDIX` heading, so that a
reference such as `A. Writer, ...` is never taken for a heading. Roman labels that follow each
other without body text between them, such as the labels of a figure or the items of a list, are
not headings. A heading word such as `ACKNOWLEDGMENT` or `APPENDIX A` that stands in its own font
at the start of a paragraph is stored as a heading of its own.

## Tables

Tables are found in three ways, all without a model:

- **From the geometry of the text layer.** A region becomes a `table` block when its cells line up in
  at least two columns, at least three rows fill every column and one column besides the first holds
  numbers.
- **From drawn cell borders.** A region becomes a `table` block when straight lines drawn on the page
  form a grid around its text with side lines on the left and right and at least two rows and two
  columns that hold text. Each band between two neighbouring lines is a row or a column, and text
  that wraps over several lines inside one cell stays one cell. This also finds tables of words. A
  band holds several rows when every cell with text in it has the same number of lines (at least
  three) side by side and the line breaks are entries, not wraps: a list of short names under a
  header, with no line between them, gives one row per name.
- **From a frame of horizontal lines.** A region becomes a `table` block when at least three
  horizontal lines of the same width frame its text without any vertical line touching them, a
  caption that starts with `Table` and a number stands within 40 points above or below the frame, the
  text lines up in at least two columns and at least two rows below the header hold two or more
  cells. No column of numbers is needed, so this finds tables of words and tables of two rows. Between
  two lines of the frame, lines of text are separate rows when a column holds numbers or when every
  column holds the same number of lines side by side; a band whose columns hold running text (lines
  of four or more words) is one row, each cell joined top to bottom.

A table that an earlier way finds is stored as that way gives it, whether or not lines are drawn
around it. A table block holds:

- its number of rows and columns;
- every non-empty cell with its row, first column, span, bounding box and text;
- **header rows**: up to three leading rows with at least two cells and no number, which also give
  the **column names** (several header rows are joined with a space). A drawn grid of words has no
  header row: its columns are named `c1`, `c2`, ... in `table` and `page`. A drawn table with a column
  of numbers keeps its header rows and their names. In a framed table the header rows are the text
  rows above the first inner line (at most three, no number);
- its `source`: `geometry`, `rulings` or `hrules` for the three ways.

Cell text is the text layer's characters, unchanged: `12.500.000,00` stays the string
`12.500.000,00`, never a number. The caption of a framed table stays a caption block and names the
table. These stay ordinary blocks: grids without lines on their left and right side, rows that no
line separates (unless every cell of the band holds the same number of short lines), tables without
lines and without a column of numbers, frames of horizontal lines without a table caption
(algorithms, listings, notes, title blocks), frames of monospaced text, frames of one column of
text, frames whose columns hold different numbers of lines with no numbers and no running text,
code with aligned comments, lists, contents pages with dot leaders and two-column running text.
Lines on a rotated page are not read.

## Tables that continue on the next page

A table that runs over a page break is stored as **one `table` block per page**, and the blocks are
linked as a **chain**. Nothing is merged: each part keeps its own page, box, cells and cell citations,
so a citation written before the link existed still points at the same cell. Each part records the
block id of the first part, its number (`part 2 of 3`) and the ids of the part before and after it.
`table`, `page` and `section` show these fields; `table <job> <block-id> --chain` reads all parts as
one table and `--csv ... --chain` writes them as one file (see the `table` reference).

Two table blocks are linked when all of these hold:

- the first is the last table of its page and the second is the first table of the next page, and
  between them stand only running headers and footers, footnotes and a caption of the table (a
  paragraph or a heading between them stops the link);
- both were found the same way, have the same number of columns, and each column overlaps the
  same-numbered column of the other by at least half of the narrower one (text columns shift a
  little from page to page, so the positions need not be equal);
- the later part has no header rows, or its header rows hold the same text as the first part's
  header rows (a repeated header row is allowed, other header text is not);
- a caption above the later part either holds the number of the caption of the first part or says
  that the table goes on (`continued`, `cont.`, `cont'd`, `lanjutan`). A caption such as `Table 4`
  above the later part starts a new table.

A later part takes the **column names** of the first part, so `page` and the redaction column rule
treat its cells as if the header stood above them. Its own header rows stay as found: none when it
starts with data, and the repeated header rows otherwise, which stay stored rows. A drawn table of
words has no header rows; there, one to three rows at the top of a later part that print the first
part's top rows again count as the repeated header, and `--csv --chain` writes them once.

Running headers and page numbers are marked as such when they repeat on at least three pages. In a
shorter document they are ordinary text; a line between the parts is then skipped when the facing
page holds the same line at the same height, digits aside (`Page 1 of 2`, `Page 2 of 2`). A header or
footer that stands on one of the two pages only, or that changes its words, stops the link.

**Cut rows.** In a table with drawn lines, a cell can run over the page break. The grid is then open
at that edge: no horizontal line closes it, or the closing line lies in the page margin, more than
one and a half text heights beyond the last text. When the bottom of one part and the top of the next
part are both open, the later part records `split_row`: its first row continues the last row of the
part before. The text of both halves stays in the block of the page it is printed on. `--csv --chain`
joins the two halves into one record, column by column with one space; the cell view and the pack
only say so. A table without drawn lines has no such sign, so a row cut by a page break there stays
two rows.

**A remainder at the break.** A drawn grid with wrapped cells needs three rows and a row whose cells
hold different numbers of lines before it counts as a table. A grid at the foot of a page that holds
only a header row and one wrapped row would fail that test. It is accepted when it has an open edge,
the neighbouring page holds a drawn table with an open edge facing it and the same vertical lines
(within 2 points), and both together hold at least three rows with text. The same grid alone is not a
table.

**Not linked.** Tables with a page between them that holds no part, tables with another number of
columns or other column positions, tables that other text separates, and two tables that only follow
each other (a holdings table and then a transactions table) stay separate tables. Two different
tables on facing pages with the same columns, and no header text on the second page, are linked
anyway; the link only adds a `part` note and a joined CSV on request, and each part stays a correct
table. Drawn tables over pages were checked on a real book; tables without drawn lines over pages
only on invented documents.

## Figures and captions

A **caption** is a text block whose first line starts with `Figure`, `Fig.`, `Table`, `Tabel` or `Listing`
(also after `Continued` or `Lanjutan`) and a number
(`Figure 3`, `Table A.1`, `Fig. 2.4`) followed by a colon, a full stop, a bar or a dash, or set in
bold, in another size or in another type family than the body text. It is stored as a block of kind `caption` with the text unchanged. A line
such as `Figure 3 shows the results`, set like the body text, is ordinary text.

A `Listing` caption names the code block that starts right below it on the same page.

A sentence that starts like a caption (`Table 2. summarizes ...`) stays text when a real caption
with that label exists. `TABLE II` with a roman number is a table caption.

Some PDFs draw a table as outlines, without any text. Such a table cannot be read as cells. Its
caption names a `figure` block instead (a table picture, `graphics: drawing`, with the caption's
name), and `figure <job> <id> --image` renders it.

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
  In a list with labels, a paragraph in another type size that starts no entry (the authors'
  biographies after the last entry) is not part of the list.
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
