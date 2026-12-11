# Install

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- Nothing else. `index` uses only the PDF's text layer, so there is no GPU requirement, no model to
  download and no network access at run time.

## Install the tool

```text
uv tool install "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.1.0"
```

This puts `analyze-document-axi` on your `PATH`. Check it:

```text
analyze-document-axi --version
```

It prints the bare version (`0.1.0`). Running the command with no arguments shows the
[home view](reference/home.md): where the store is and which documents are indexed.

## Supported files

- Born-digital PDFs, that is PDFs that carry a text layer.
- A PDF that needs a password is refused. So is a PDF in which no page has a text layer (a scan);
  the error says so, and no job is created. A PDF in which only some pages have no text indexes
  normally, and the summary shows how many pages were empty (`pages_without_text`).

Next: the [quick start](quickstart.md).
