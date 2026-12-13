# Install

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- Nothing else. `index` reads the PDF's text layer and the lines drawn around tables, so there is no
  GPU requirement, no model to download and no network access at run time. Only `redact --model`
  needs more: see [the model for `redact --model`](#install-the-model-for-redact-model-optional).

## Install the tool

```text
uv tool install "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.3.0"
```

This puts `analyze-document-axi` on your `PATH`. Check it:

```text
analyze-document-axi --version
```

It prints the bare version (`0.3.0`). Running the command with no arguments shows the
[home view](reference/home.md): where the store is and which documents are indexed.

## Upgrade

```text
uv tool install --force "analyze-document-axi @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.3.0"
```

- New in 0.3: [figures with their captions](reference/figure.md), [redacted copies](guide/redaction.md)
  and [EPUB files](guide/epub.md).
- Jobs made with an older version stay readable. Run `index` on the PDF again to rebuild its job with
  figures and captions (0.3) and the tables found from drawn cell borders (0.2).
- If you installed the [Agent Skill](guide/agents.md), run `analyze-document-axi setup --skill` again
  (with the same `--scope` or `--skill-dir`): it updates a copy you have not edited.

## Supported files

- Born-digital PDFs, that is PDFs that carry a text layer.
- EPUB 2 and 3 files without DRM: see [EPUB files](guide/epub.md).
- A PDF that needs a password is refused. So is a PDF in which no page has a text layer (a scan);
  the error says so, and no job is created. A PDF in which only some pages have no text indexes
  normally, and the summary shows how many pages were empty (`pages_without_text`).

## Install the Agent Skill (optional)

`analyze-document-axi setup --skill` copies an Agent Skill into `.claude/skills/` of the current
folder, so that your agent knows the commands and how to cite. It is not required to use the tool.
See [connect your agent](guide/agents.md).

## Install the model for `redact --model` (optional)

`redact` finds values with rules and needs nothing extra. `redact --model` also runs a local model
that finds names and addresses in running text. It needs two things, both optional and both on your
disk before the run, because the tool never downloads anything:

1. **The extra `redact`** adds PyTorch and Transformers. They take about 3.2 GB installed. From a
   checkout of the project run `uv sync --extra redact` (it picks the CUDA build of PyTorch; without
   a GPU the model runs on the CPU, more slowly). For a tool install, install the extra with the tool:

   ```text
   uv tool install --force "analyze-document-axi[redact] @ git+https://github.com/jeffrymahbuubi/analyze-document-axi@v0.3.0"
   ```

2. **The model files**, about 570 MB, in the folder `redakta-pdp-278m` under the models folder
   (`~/.analyze-document-axi/models` by default, or `ANALYZE_DOCUMENT_AXI_MODELS`, see
   [configuration](guide/configuration.md)). Fetch the pinned revision with the
   Hugging Face CLI (or with your own checked downloader, such as `hf-safe-get`):

   ```text
   hf download nusaterra/redakta-pdp-278m --revision 80aa5febb3a2f8b25065e2fdf03a080126a8391d --include "config.json" "model.safetensors" "tokenizer.json" "tokenizer_config.json" --local-dir ~/.analyze-document-axi/models/redakta-pdp-278m
   ```

   Before every `--model` run the tool compares the SHA-256 of the files it reads with the values
   recorded for that revision and refuses a missing or a changed file. The error names the file and
   shows a fetch command. The model is loaded from disk only, with no network access and without
   running code from the model repository.

Without the extra or without the files, `redact --model` stops with exit code 1 before it writes
anything, and `redact` without `--model` is not affected. See [`redact`](reference/redact.md) and
[redaction](guide/redaction.md).

Next: the [quick start](quickstart.md).
