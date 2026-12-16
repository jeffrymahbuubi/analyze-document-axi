"""Command name -> module, resolved lazily by cli.py."""

COMMANDS: dict[str, str] = {
    name: f"analyze_document_axi.commands.{name}"
    for name in (
        "home",
        "index",
        "toc",
        "page",
        "section",
        "table",
        "figure",
        "reference",
        "search",
        "export",
        "redact",
        "setup",
    )
}
