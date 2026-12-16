# EPUB files

`index` reads EPUB 2 and EPUB 3 files with the same commands as a PDF. The format is decided from the
content of the file (a zip archive with `META-INF/container.xml`), never from its name, so a book
named `book.zip` is read as an EPUB. Indexing an EPUB uses no model, no GPU and no network; it never
loads the PDF library and never fetches a resource that the book names.

An EPUB is not a fixed layout of pages. It is a set of XHTML documents that the reader flows to the
screen, so the tool has no page size, no boxes and no point sizes for it. This page says what a page,
a printed page, a locator and a citation are for an EPUB job, and what the tool refuses or does not do.

## Pages

A **page** of an EPUB job is one content document of the book, numbered from 1 in the book's reading
order (the spine). Documents marked `linear="no"` are included. `page <job> --page 3` returns the
blocks of the third content document, and its head shows `href`, the path of that document inside the
book, where a PDF shows the page `size`.

A content document is usually a chapter or a part of one, so an EPUB page is far longer than a PDF
page. The output budget and the [cursors](lookups.md#cut-outputs-and-cursors) work as for any page: a
long page is shown in pieces, and the `next` value continues it.

## Printed pages

Many books mark where a page of the printed edition starts, with a page-break marker
(`epub:type="pagebreak"` or `role="doc-pagebreak"`) or with a page list in the navigation data. The
tool keeps this as a **label on each block**: the label of the last marker before the block, carried
from one content document into the next. A block before the first marker has no label, and the marker's
own text is not a block.

- `page <job> --label 169` returns the blocks of the printed page 169, in order, from whichever
  content documents they stand in. Such a view has a `page` column because it can cross a document
  boundary.
- `section`, `search` and `table` show the `label` of the block they name. `toc` shows the label of the
  block where a section starts.
- A book without page-break markers has no labels, `index` reports `page_labels: 0`, and `--label`
  fails with a message that says so. Use `--page`.
- `export` writes a line `<!-- printed page 169 -->` before the first block of each printed page.

The printed page is never derived from the page number: the tool reports only what the book marks.

## Locators: `cfi` in place of `bbox`

A block of a PDF job shows its `bbox`. A block of an EPUB job has no box, so it shows a `cfi`: the path
to its element in the book, in the form of an EPUB Canonical Fragment Identifier without text offsets.
`/6/4!/4/6` means the second content document (`/6/4` is the second child of the spine) and, inside
it, the third element child of the body (`/4/6`). The path is a locator for a person or a reader
application; no command takes it as an argument. Figures also show the image file they name, and a
block's document path is stored with it.

No lookup shows a box, a size in points or `0x0` for an EPUB. A table has no cell boxes either: its
cells show `row`, `col`, `span` and `text`.

## Citations

A citation is the same as for a PDF: `[p<page> <block id>]`, and `[p<page> <block id> r<row>c<col>]`
for a table cell. For an EPUB `p<n>` is the **n-th content document**, not a printed page. To tell a
reader the printed page, give the `label` of the block, and only when a label is shown. The block id
is stable for the same file contents: indexing the same book again, with `--force` or in another
store, gives the same ids.

`page <job> --page <n>` shows the block a citation names, as for a PDF.

## What the tool reads from the markup

- Headings (`h1` to `h6`), paragraphs, list items (with `- ` or `1. ` markers, indented by nesting
  level), definition terms and descriptions, and text directly inside a container are blocks.
  White space is collapsed to single spaces and soft hyphens are removed.
- A `pre` element is a **code** block with its characters unchanged: indentation, blank lines and
  inner spaces are kept, and the lookup never says that its white space was rebuilt.
- A `table` with at least 2 rows and 2 columns is a **table** block with row and column spans and
  header rows; a smaller table (often used for layout) is text.
- An image alone in a `figure`, a paragraph or a container is a **figure** block that names its image
  file; an inline `svg` is a figure with no image file. A `figcaption` or table `caption` is a
  **caption** block linked to its figure or table, with the name from a leading `Figure 4-1` or
  `Table 2`. An image inside running text is replaced by its `alt` text.
- Elements marked `hidden`, `aria-hidden="true"` or `display:none` are left out and counted as
  `hidden_elements`. An EPUB has no running headers or footers, so no block is marked `header` or `footer`.
- A reference with a URL scheme or a host, such as a remote image, is skipped and counted as
  `remote_resources`.
- Sections come from the navigation document (`toc_source: nav`), else the NCX of an EPUB 2 book
  (`ncx`), else the headings (`headings`), else there are none (`none`). A section starts at the block
  its entry points to.

## Figure images

`figure <job> <block-id> --image` copies the image file of an EPUB figure, unchanged, to
`figures/<block id>.<ext>` in the job folder. It is the only lookup that opens the EPUB: the file must
be the indexed one (its SHA-256 is checked first) and is found at the stored path or at `--source`.
An agent that can read images opens the copy before it says what the figure shows; the tool does not
describe it. `--dpi` is a usage error for an EPUB. See the [`figure` reference](../reference/figure.md).

## Redaction and export

`export` and `redact` work on an EPUB job. A redacted EPUB job answers every lookup and holds no title,
author, path or SHA-256 of the book. The rules that need a position on the page (a label beside or
above its value) cannot run, and `redact` says so under `not_checked`; `--pdf-out` is refused because a
redacted PDF needs a PDF source. See the [`redact` reference](../reference/redact.md) and
[redacting a document](redaction.md).

## What is refused

`index` fails with exit code 1, a reason and a `help` line, and leaves no job, when the file:

- is not a zip archive, has no `META-INF/container.xml`, names no package document, has an empty
  spine, or has malformed package XML;
- is DRM-protected: `META-INF/encryption.xml` lists an encrypted chapter, navigation file or image.
  The tool does not remove DRM. Font obfuscation (IDPF or Adobe) is not DRM and is accepted;
- declares an XML entity in `container.xml`, the package, the NCX or `encryption.xml`;
- has an encrypted zip entry, two entries of one name, more than 10000 entries, a document larger
  than 16 MiB, or more than 256 MiB of documents in total. The limits are enforced on the bytes
  actually decompressed, never on the size the archive declares.

A reference that leaves the archive (an absolute path or `..` above the root) is skipped, and nothing
is written under a name taken from the archive. The EPUB file is not copied into the store. The
[`index` reference](../reference/index-command.md) has the full list.

## What it does not do

- Fixed-layout EPUBs are read as text; the page images are not read or described.
- Footnotes, reference lists, equations (MathML) and the content of figures are stored as they are
  marked up and not recognised or described: footnote and reference recognition works on PDF files
  only. `reference` on an EPUB job says so, `index` counts 0 footnotes and 0 reference entries, and
  the export pack holds no `footnote`, `reference` or `note` words. Text that a book hides with a CSS class, not with one of the markers above,
  is shown as text, because the tool does not read style sheets.
- A book without a navigation document and without headings has no sections.
- Other e-book formats (MOBI, AZW, FB2) are not read.

An agent reports such a gap to you and does not fill it in; see [agents](agents.md).
