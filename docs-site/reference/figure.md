# figure

List the figures of an indexed document, or read one figure and get its image

## Usage

```text
analyze-document-axi figure [--image] [--out PATH] [--dpi N] [--pdf PATH] [--limit N] [--offset N] [--max-tokens N] [-h] job [block_id]
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `block_id` |  | full id of a figure block (see `figure <job>`) |
| `--image` |  | render the figure to a PNG, or copy an EPUB figure's image file (default: figures/<block id>.<ext> in the job folder) |
| `--out PATH` |  | file to write instead (a PNG ends in .png; an EPUB image keeps its own type) |
| `--dpi N` | `150` | resolution of the PNG, 72 to 300 |
| `--pdf, --source PATH` |  | the PDF or EPUB to read instead of the path stored at indexing (same file contents) |
| `--limit N` |  | figures to list (default 200; list form only) |
| `--offset N` |  | figures to skip (default 0; list form only) |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi figure 3f2a9c01
analyze-document-axi figure 3f2a9c01 b4e1c0a97d21
analyze-document-axi figure 3f2a9c01 b4e1c0a97d21 --image --dpi 200
```

## Notes

A figure is a `figure` block: the place of a picture or drawing on a page, with no text of its own.
Its caption, when the PDF has one, is a separate `caption` block that names it. The tool locates
figures and their captions; it does not read or describe what a figure shows. See
[what indexing extracts](../guide/indexing.md#figures-and-captions). A table that the PDF draws
without text appears here under its caption's name (`TABLE 1`).

`figure <job>` lists the figures in document order with `id`, `page`, `name` (`Figure 3`, empty
without a caption), `graphics` (`image`, `drawing` or `mixed`), `size` (width x height in points) and
the start of the `caption`. A job without figures says that 0 figures were found and exits 0.

`figure <job> <block-id>` returns one figure: its `page`, `label`, `bbox`, `size`, `graphics`, the
`section` when it has one, and its `name` and `caption` (the caption block's `id`, `page` and
`text`, cut to 600 characters). A figure without a caption says so in a `message`. The block id must
be the whole id of a `figure` block; the id of another kind is an error with a `help` line that
points to the right command.

`--image` renders the figure to a PNG, from the original PDF, and adds `image` (the file),
`image_size` (pixels) and `dpi` to the output. It is the only lookup that opens the PDF. The file is
written to `figures/<block id>.png` in the job folder, or to `--out`. The PDF must be the file that
was indexed: it is found at the path stored at indexing or at `--pdf`, and a file with other contents
is refused. The crop is the figure's box widened by 4 points. An agent that can read images opens the
PNG before it says what the figure shows.

```text
$ analyze-document-axi figure 3f2a
job: 3f2a9c01e7d45b68
file: paper.pdf
count: 1 of 1 total
figures[1]{id,page,name,graphics,size,caption}:
  b3d7a9f10c52e,2,Figure 1,image,200x160,"Figure 1: Overview of the method"
help[2]: Run `analyze-document-axi figure 3f2a9c01e7d45b68 b3d7a9f10c52e` to read that figure with its caption,...

$ analyze-document-axi figure 3f2a b3d7a9f10c52e --image
figure: b3d7a9f10c52e
page: 2
bbox: "100,110,300,270"
size: 200x160
graphics: image
name: Figure 1
caption:
  id: be74cb24c5e74
  page: 2
  text: "Figure 1: Overview of the method"
image: <absolute path of the PNG>
image_size: 434x351
dpi: 150
```

(The outputs are trimmed.) `--limit` and `--offset` apply to the list form only. `--out`, `--dpi` and
`--pdf` need `--image`; all four need a block id.

### On an EPUB job

A figure of an EPUB has no box and no size in points. The list shows the image entry of the book as
`file` in place of `size` (empty for an inline drawing), and one figure shows its `cfi` and `entry`
in place of `bbox` and `size`; `label` is the printed page label of the figure, when the book has
page breaks. See [EPUB files](../guide/epub.md).

`--image` does not render anything: it copies the image entry of the EPUB, byte for byte, to
`figures/<block id>.<ext>` in the job folder (`--out` names another file). The extension comes from
the media type of the entry (`png`, `jpg`, `gif`, `svg` or `webp`), and the output adds `image` (the
file), `media_type` and `bytes` in place of `image_size` and `dpi`. The EPUB must be the indexed
file: it is found at the stored path or at `--source` (`--pdf` is the same option), its SHA-256 is
checked first, and it is read for nothing else. A second run with the same file rewrites nothing.
The command is refused in these cases:

| Case | Exit code | Message starts with |
|---|---|---|
| `--dpi` is given | 2 | `--dpi applies to PDF figures` |
| The figure is an inline drawing | 1 | `this figure has no image file` |
| The EPUB is not at the stored path | 1 | `the EPUB is not at` (the help line gives `--source <path>`) |
| The file differs from the indexed one | 1 | `the file at ... differs from the indexed one` |
| The job is redacted | 1 | `job ... is redacted` |

The tool copies the file and does not look at it. An agent that can read images opens the copy
before it says what the figure shows.
