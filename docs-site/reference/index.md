# Command reference

`analyze-document-axi`: Index a PDF or EPUB once, then look up its sections, pages, tables, figures and reference entries, search it, export a cited Markdown pack and write a redacted copy. The usage, flags and examples on each page are the command's `--help`.

| Command | Summary |
|---|---|
| [`home`](home.md) | Show the home view: store location and the newest indexed documents |
| [`index`](index-command.md) | Index a born-digital PDF or an EPUB into the store (once per file content) |
| [`toc`](toc.md) | List the sections of an indexed document with their pages and labels |
| [`page`](page.md) | Read the blocks of one page, by physical index or printed label |
| [`section`](section.md) | Read the blocks of one section, subsections included |
| [`table`](table.md) | List the tables of an indexed document, or read one table cell by cell |
| [`figure`](figure.md) | List the figures of an indexed document, or read one figure and get its image |
| [`reference`](reference.md) | List the reference entries of an indexed document, or find the entry a citation names |
| [`search`](search.md) | Find the blocks and table rows that hold every search term |
| [`export`](export.md) | Write an indexed document as a Markdown pack with a citation per block |
| [`redact`](redact.md) | Write a redacted copy of an indexed document: sensitive values become placeholders |
| [`setup`](setup.md) | Install the bundled Agent Skill and the SessionStart hook for your agent |

`--max-tokens` and `--help` exist on every command. Running the tool with no command is the same as `home`.

## Output and exit codes

- Every command prints one [TOON](https://github.com/toon-format/toon) document on stdout; progress goes to stderr.
- Output is capped by `--max-tokens N` (default 4000, range 500 to 20000); a cut output prints the command that continues it. See [lookups](../guide/lookups.md).
- Exit code 0 is success (also a search without hits), 1 an error and 2 a usage error such as an unknown flag. Errors print an `error` line and `help` lines.
- A job is any unique prefix of at least 4 characters of its id.
- `--version`, `-v` and `-V` print the bare version.
