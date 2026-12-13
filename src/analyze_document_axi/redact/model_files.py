"""The pinned model of `redact --model`: where it lives, which files it needs, how to fetch it.

The tool never downloads anything. A git revision cannot be read from a folder, so the pin is the
sha256 of each needed file at that revision (design D18); `require_model` hashes them before the
model is loaded and refuses a missing or a changed file.
"""

from pathlib import Path

from analyze_document_axi.contracts import CliError
from analyze_document_axi.store import file_sha256, models_root

REPO = "nusaterra/redakta-pdp-278m"
REVISION = "80aa5febb3a2f8b25065e2fdf03a080126a8391d"
FOLDER = "redakta-pdp-278m"
# (file name, sha256) of the files the loader reads, at REVISION
FILES: tuple[tuple[str, str], ...] = (
    ("config.json", "895c2fe2e612fb1e1063d3fc9f11da274fa3795ce1a35380a5d62a049dee2315"),
    ("model.safetensors", "94bc3c2b8379e4f5782425727c6cbbfd55bbc96ea99a7f95742c6e70048e0eb1"),
    ("tokenizer.json", "a628fa854e191f5c2324eb5c508168fd978c21585ea07acef768d33fa7403868"),
    ("tokenizer_config.json", "5d84c938d902dbd684af806ccc920e4c99812d897b0f271eebf856361a4337f6"),
)


def model_dir() -> Path:
    """`<models>/redakta-pdp-278m`, `<models>` as `store.models_root()` says."""
    return models_root() / FOLDER


def fetch_command(folder: Path | None = None) -> str:
    """The command that puts the pinned model into `folder` (it checks the repository first)."""
    target = model_dir() if folder is None else folder
    return f'hf-safe-get {REPO} --revision {REVISION} --local-dir "{target}"'


def require_model() -> Path:
    """The model folder, after every pinned file is there with the pinned bytes.

    Raises `CliError` (1) naming the folder or the file that is missing or different; the help
    line holds the fetch command.
    """
    folder = model_dir()
    fetch = [f"Run `{fetch_command(folder)}` to fetch the pinned model"]
    if not folder.is_dir():
        raise CliError(f"the model folder {folder} does not exist", help=fetch)
    for name, sha256 in FILES:
        path = folder / name
        if not path.is_file():
            raise CliError(f"the model file {path} is missing", help=fetch)
        if file_sha256(path) != sha256:
            raise CliError(
                f"the model file {path} is not the pinned one (its sha256 differs from the "
                f"one recorded for revision {REVISION[:12]})",
                help=[*fetch, "Delete the folder first if the files are not the ones you fetched"],
            )
    return folder
