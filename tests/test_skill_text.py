"""The bundled skill text names every command, the citation and quote rules and the limits."""

import re

import pytest

from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.skill_files import SKILL_NAME, bundled_skill

WORKFLOW_PATH = "references/pack-to-notes.md"
CITATION = "[p<page> <block id>]"
CELL_CITATION = "[p<page> <block id> r<row>c<col>]"


@pytest.fixture(scope="module")
def skill_files() -> dict[str, str]:
    # A Windows checkout may hold CRLF line endings; the tests read plain newlines.
    return {
        rel: blob.decode("utf-8").replace("\r\n", "\n") for rel, blob in bundled_skill().items()
    }


@pytest.fixture(scope="module")
def skill(skill_files: dict[str, str]) -> str:
    return skill_files["SKILL.md"]


@pytest.fixture(scope="module")
def workflow(skill_files: dict[str, str]) -> str:
    return skill_files[WORKFLOW_PATH]


def _section(text: str, heading: str) -> str:
    """The text under `## <heading>` up to the next `## ` heading."""
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE
    )
    assert match, f"section {heading!r} not found"
    return match.group(1)


def _step(workflow: str, number: int) -> str:
    match = re.search(rf"^## {number}\. .*?(?=^## |\Z)", workflow, re.DOTALL | re.MULTILINE)
    assert match, f"step {number} not found"
    return match.group(0)


def test_exactly_the_two_skill_files(skill_files: dict[str, str]) -> None:
    assert sorted(skill_files) == ["SKILL.md", WORKFLOW_PATH]


def test_files_stay_short(skill: str, workflow: str) -> None:
    assert len(skill.splitlines()) <= 130
    assert len(workflow.splitlines()) <= 120


def test_front_matter_has_name_and_description(skill: str) -> None:
    front = re.match(r"---\nname: (\S+)\ndescription: (.+)\n---\n", skill)
    assert front
    assert front.group(1) == SKILL_NAME == "analyze-document-axi"
    description = front.group(2)
    assert "PDF" in description
    assert "Use when" in description


def test_every_command_is_named(skill: str) -> None:
    # `setup` and `redact` are registered by the lead; the skill already names them.
    names = (set(COMMANDS) - {"home"}) | {"setup", "redact"}
    for name in names:
        assert re.search(rf"`(analyze-document-axi )?{name}\b", skill), name


def test_workflow_link_resolves(skill: str, skill_files: dict[str, str]) -> None:
    link = re.search(r"\[the pack-to-notes workflow\]\(([^)]+)\)", skill)
    assert link
    assert link.group(1) == WORKFLOW_PATH
    assert link.group(1) in skill_files


def test_citation_formats(skill: str, workflow: str) -> None:
    assert CITATION in skill and CITATION in workflow
    assert CELL_CITATION in workflow
    assert CELL_CITATION in skill


def test_quote_rule(skill: str, workflow: str) -> None:
    for text in (skill, workflow):
        flat = " ".join(text.split())  # sentences wrap across lines
        assert "Text the tool did not return is not quoted" in flat
        assert "left out or marked as your inference" in flat
        assert "whitespace rebuilt" in flat


def test_skill_lists_the_limits(skill: str) -> None:
    limits = _section(skill, "What the tool does not handle yet").lower()
    for word in ("scan", "epub", "figure", "footnote", "equation", "redact"):
        assert word in limits, word
    assert "figures are located with their captions" in " ".join(limits.split())
    assert "their content is not read or described" in " ".join(limits.split())
    assert "do not fill it in" in limits


def test_commands_are_named_in_the_order_of_use(skill: str) -> None:
    order = [
        "index",
        "toc",
        "section",
        "page",
        "table",
        "figure",
        "search",
        "export",
        "redact",
        "setup",
    ]
    first = [re.search(rf"`(analyze-document-axi )?{name}\b", skill) for name in order]
    positions = [m.start() for m in first if m]
    assert len(positions) == len(order)
    assert positions == sorted(positions)


def test_skill_limits_name_the_gaps_of_redaction(skill: str) -> None:
    limits = " ".join(_section(skill, "What the tool does not handle yet").split())
    assert "Redaction is not complete" in limits
    assert "text inside images is not redacted" in limits
    assert "names and addresses without a label are found only with the optional model" in limits


def test_skill_explains_the_redaction_workflow(skill: str) -> None:
    flat = " ".join(_section(skill, "Documents with personal data").split())
    for text in ("`redact <job>`", "`redact <job> --pdf-out <file>.pdf`", "`<PERSON_1>`"):
        assert text in flat, text
    assert "read only the redacted job" in flat
    assert "Never open the map file (`redaction.json`) or any file of the source job" in flat
    assert "Keep placeholders as they are in your notes" in flat
    assert "writes a redacted PDF" in flat


def test_skill_tells_the_agent_to_report_what_was_not_checked(skill: str) -> None:
    flat = " ".join(_section(skill, "Documents with personal data").split())
    assert "Pass the `not_checked` lines of the output on to the user" in flat
    assert "No detector finds everything" in flat


def test_redaction_part_comes_after_the_notes_and_before_the_install(skill: str) -> None:
    headings = re.findall(r"^## (.+)$", skill, re.MULTILINE)
    assert (
        headings.index("Documents with personal data")
        == headings.index("Notes or a skill from a document") + 1
    )
    assert (
        headings.index("Installing this skill")
        == headings.index("Documents with personal data") + 1
    )


def test_skill_tells_the_agent_to_look_at_a_figure(skill: str, workflow: str) -> None:
    flat = " ".join(skill.split())
    assert "`figure <job> <block-id> --image`" in flat
    assert "open that file" in flat and "before you say what the figure shows" in flat
    for text in (flat, " ".join(workflow.split())):
        assert "never from memory" in text
        assert "caption" in text and "PNG" in text
    assert "figure <job> <block id> --image" in " ".join(workflow.split())


def test_skill_reading_rules(skill: str) -> None:
    reading = _section(skill, "Reading the output")
    for word in ("truncated", "next", "hidden_furniture", "--furniture", "label", "source:"):
        assert word in reading, word
    assert "--max-tokens" in skill and "help:" in skill


def test_workflow_steps_are_numbered(workflow: str) -> None:
    assert re.findall(r"^## (\d)\.", workflow, re.MULTILINE) == ["1", "2", "3", "4", "5", "6"]


def test_workflow_describes_the_pack(workflow: str) -> None:
    pack = _step(workflow, 2)
    for word in ("index.md", "parts/", "manifest.json", "--max-part-tokens", "already up to date"):
        assert word in pack, word
    assert "--force" in pack and "<!-- p14 = printed page xii -->" in pack
    assert "lines a-b of n" in pack


def test_workflow_notes_rules(workflow: str) -> None:
    notes = _step(workflow, 3)
    assert "one at a time" in notes
    assert "private people" in notes
    assert "table <job> <block id>" in notes
    assert "index note" in notes


def test_workflow_notes_before_skill_and_human_review(workflow: str) -> None:
    skill_step = _step(workflow, 5)
    assert "only when the user asks" in skill_step
    assert "never directly" in skill_step and "reviewed notes" in skill_step
    review = _step(workflow, 6)
    assert "Never install a skill you wrote yourself" in review
    assert "after they have read it" in review


def test_skill_installs_itself_safely(skill: str) -> None:
    install = _section(skill, "Installing this skill")
    for flag in ("setup --skill", "--scope user", "--skill-dir", "--force"):
        assert flag in install, flag


def test_no_live_data_or_local_paths(skill_files: dict[str, str]) -> None:
    for rel, text in skill_files.items():
        assert not re.search(r"\b[0-9a-f]{16}\b", text), rel
        assert not re.search(r"\b[A-Za-z]:[\\/]", text), rel
        assert "/Users/" not in text and "/home/" not in text, rel


def test_skill_explains_epub_jobs(skill: str) -> None:
    epub = _section(skill, "EPUB")
    assert "same commands" in epub
    assert "content document" in epub and "not a printed page" in epub
    assert "[p<page> <block id>]" in epub and "`label`" in epub
    assert "--image" in epub and "copies the image file" in epub
