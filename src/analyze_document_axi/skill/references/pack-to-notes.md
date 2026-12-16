# From a PDF to cited notes (and, when asked, an Agent Skill)

Use this when the user wants notes, a summary or a skill from a PDF. The tool gives you a source
pack; you write the notes. Do the steps in order and keep the citations all the way through.

## 1. Index the PDF

Run `analyze-document-axi` (no arguments) to see what is already indexed, then
`analyze-document-axi index <pdf>` if the PDF is not there. It prints a job id. A scan (no text
layer) and a password-protected PDF are refused: this ends the workflow, so tell the user why and
what the error asked for. Do not guess the content of a document you could not index.

## 2. Export the source pack

Run `analyze-document-axi export <job> --out <dir>` into a folder used for nothing else, for example
`notes-src`. It writes:

- `index.md`: the file name, job id and counts, the citation format, the commands that check a
  citation, a table of the parts (pages, sections, tokens) and a table of the sections (id, level,
  title, pages, the part file where each starts).
- `parts/001.md`, `parts/002.md`, ...: the text in document order. A section starts with a heading
  line such as `## s3 Title`. A citation line `[p<page> <block id>]` comes before every block.
  A footnote block says `footnote <markers>` and a reference block `reference <n>` on its citation
  line; a block that holds a footnote mark says `note <marker> [p<page> <footnote block id>]`.
  Code is in a fence. A figure is one line, `[p<page> <block id>] figure <size> pt (<graphics>);
  <name>, caption [p<page> <caption id>]`, and its caption is a block of its own whose citation line
  starts `caption of figure [p<page> <block id>]`; the pack holds no picture. A table has one Markdown row per data row (`r<n>`) and one column per table
  column (`c<n>: name`). A line `<!-- p14 = printed page xii -->` gives the printed page label. A
  block continued in the next part says `lines a-b of n` (or `rows a-b of n`).
- `manifest.json`: the machine-readable list of the pack.

A part holds at most `--max-part-tokens` tokens (default 8000). Running the same export again says
`already up to date` and writes nothing. A pack edited by hand is refused unless you add `--force`.
Keep your notes outside the pack folder: they are not pack files.

For notes on one chapter, add `--section <id>` (an id from `toc`) and use a folder of its own, for
example `notes-s3`: the pack then holds that section and its subsections only, with the same
citations. A citation in it that names a block outside the section (a note, a figure or a caption)
is read with `analyze-document-axi page <job> --page <page>`; `index.md` counts such links.

## 3. Write the notes

- Read `index.md` first and pick the topics. Then read the parts one at a time, never all at once.
- Write one note per topic, not one per part. Each note has a title, one paragraph on what the topic
  is and why it matters, and the page range it covers.
- Cite every claim with the citation copied from the pack: `[p<page> <block id>]`, and for a table
  cell `[p<page> <block id> r<row>c<col>]`. When a cell matters, confirm it with
  `analyze-document-axi table <job> <block id>`.
- A table that the user wants as data: `analyze-document-axi table <job> <block id> --csv <file>`
  writes it as a CSV file. Record n, field m of the file (header rows are records) is cited
  `[p<page> <block id> r<n>c<m>]`. A leading apostrophe on a cell is a formula guard, not part of
  the quote.
- Quote only text that the pack or a lookup returned. Text the tool did not return is not quoted. A
  claim without a citation is left out or marked as your inference.
- Copy numbers and code exactly as printed. Code marked `whitespace rebuilt` has rebuilt
  indentation: check it with `analyze-document-axi page <job> --page <page>` before you quote it.
- Use `search`, `section` and `page` to find or confirm a place before you guess. Never state what
  the document does not hold.
- What a figure shows comes from its caption or from the PNG that
  `analyze-document-axi figure <job> <block id> --image` writes, never from memory: open the PNG
  before you say what a figure shows, and name the figure by its caption when you did not.
- A bare number after a word may be a footnote mark: `tokens.1` holds the mark `1`, so quote
  `tokens.`. A citation line with `note 1 [p<page> <block id>]` names the footnote block of the
  mark; cite the footnote by that block. `reference <n>` on a citation line marks entry n of a
  reference list; for a citation in the text such as `[12]` or `(Author, 2020)` run
  `analyze-document-axi reference <job> <citation>` and cite the block it names. An entry that is
  not found is a gap to name, not to guess.
- Footnotes and reference lists are recognised in PDF files only, a note only on the page of its
  mark, a list only under a References or Bibliography type of heading. Chapter endnotes stay
  text. Equations are not recognised: name them as a gap, do not reconstruct them.
- Leave the names and personal details of private people out of the notes.
- End with an index note that lists every note and the parts each one covers.

## 4. Review the notes with the user

Show the user the notes and the index note. Fix what they correct. Do not go on to a skill, or
call the work done, before they have looked at the notes.

## 5. Distill an Agent Skill, only when asked

Write a skill only when the user asks for one, and only from the reviewed notes, never directly
from the pack or the index. The skill is a folder with a `SKILL.md` that has `name` and
`description` in its front matter, and the detail in `references/`. Keep the citations, so a reader
can check a claim against the PDF.

## 6. Human review before install

Never install a skill you wrote yourself. Write the draft into a folder outside any skills folder,
show it to the user, and install it only after they have read it and said so.
