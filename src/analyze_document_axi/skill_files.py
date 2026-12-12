"""The Agent Skill that ships inside the package (`skill/`), read from the installed files."""

from importlib.resources import files
from importlib.resources.abc import Traversable

SKILL_NAME = "analyze-document-axi"


def bundled_skill() -> dict[str, bytes]:
    """The skill's Markdown files as POSIX relative path -> bytes, sorted by path."""
    return dict(sorted(_walk(files("analyze_document_axi") / "skill", "")))


def _walk(node: Traversable, prefix: str) -> list[tuple[str, bytes]]:
    found: list[tuple[str, bytes]] = []
    for child in node.iterdir():
        if child.is_dir():
            found += _walk(child, f"{prefix}{child.name}/")
        elif child.name.endswith(".md"):
            found.append((f"{prefix}{child.name}", child.read_bytes()))
    return found
