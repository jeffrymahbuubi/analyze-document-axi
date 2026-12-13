# export

Write an indexed document as a Markdown pack with a citation per block

## Usage

```text
analyze-document-axi export --out DIR [--max-part-tokens N] [--force] [--max-tokens N] [-h] job
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `--out DIR` |  | folder to write the pack into |
| `--max-part-tokens N` | `8000` | largest part in tokens, 2000-20000 |
| `--force` |  | write into a folder that holds other files, another job's pack or edited pack files |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi export 3f2a9c01 --out notes-src
analyze-document-axi export 3f2a9c01 --out notes-src --max-part-tokens 4000
analyze-document-axi export 3f2a9c01 --out notes-src --force
```

## Notes

`export` writes `index.md`, `parts/001.md`, `parts/002.md`, ... and `manifest.json` into the `--out`
folder, creating it when needed. The parts hold the whole text of the document, in order, with a
citation `[p<page> <block id>]` before every block and a citation per table cell. A figure is one line
with its place, size and caption, and a caption line says which figure or table it names. Running
headers and footers are left out. How an agent uses the pack: [notes from an export](../guide/notes.md).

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

Exporting the same job twice rewrites no file.
