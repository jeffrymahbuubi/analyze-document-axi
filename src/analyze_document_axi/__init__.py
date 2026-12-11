import importlib
import sys

from analyze_document_axi._version import __version__

__all__ = ["__version__", "main"]


def main() -> None:
    argv = sys.argv[1:]
    if len(argv) == 1 and argv[0] in ("-v", "-V", "--version"):
        print(__version__)
        return
    # Loaded by name so the package type-checks before cli.py (unit U1) exists.
    cli = importlib.import_module("analyze_document_axi.cli")
    raise SystemExit(cli.run(argv))
