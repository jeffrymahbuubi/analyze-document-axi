"""Replace entities in the stored artifacts (add-redaction, U3), then the whole rule pipeline.

The unit tests build entities by hand; the pipeline test runs the four dev fixtures through
index, units, rules, resolve and apply and checks design A1, A2, A5, A6 and A7.
"""

import copy
import re
from pathlib import Path

import pytest

from analyze_document_axi.contracts import Block, Section, TableCell
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.apply import redact_artifacts, strings_of
from analyze_document_axi.redact.leak import measure
from analyze_document_axi.redact.resolve import resolve
from analyze_document_axi.redact.rules import RulesDetector
from analyze_document_axi.redact.types import Entity, EntityType, Occurrence, Place
from analyze_document_axi.redact.units import units_of
from helpers import (
    make_block,
    make_caption_block,
    make_figure_block,
    make_table_block,
)
from redaction_fixtures import Fixture, dev_fixtures, fixture_pdf, gold_values

FIXTURES = dev_fixtures()
IDS = [f.name for f in FIXTURES]
AMOUNT = re.compile(r"^(?:Rp\s?)?-?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?$")


def entity(
    placeholder: str, type: EntityType, value: str, *places: tuple[Place, int, int, int, int]
) -> Entity:
    return Entity(placeholder, type, value, ["rules"], 0.85, [Occurrence(*p) for p in places])


def section(title: str) -> Section:
    return {
        "id": "s1",
        "level": 1,
        "title": title,
        "parent": None,
        "page": 1,
        "label": None,
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": 1,
    }


def cells_of(blocks: list[Block]) -> list[TableCell]:
    return [cell for block in blocks if block["table"] for cell in block["table"]["cells"]]


def shape(blocks: list[Block]) -> list[object]:
    """Everything of a block except the strings: ids, boxes, lines and the table shape."""
    out: list[object] = []
    for block in blocks:
        table = block["table"]
        out.append(
            (
                block["id"],
                block["page"],
                block["order"],
                block["kind"],
                block["bbox"],
                block["lines"],
                block["text"].count("\t"),
                block["text"].count("\n"),
                None
                if table is None
                else (
                    table["rows"],
                    table["cols"],
                    table["header_rows"],
                    len(table["columns"]),
                    [(c["row"], c["col"], c["span"], c["bbox"]) for c in table["cells"]],
                ),
            )
        )
    return out


def test_a_block_is_replaced_by_offset_from_the_end() -> None:
    text = "Kepada Jane Sample, cc Jane Sample"
    blocks = [make_block(1, 0, text), make_block(1, 1, "Tidak ada apa-apa")]
    first, second = text.index("Jane"), text.rindex("Jane")
    found = entity(
        "<PERSON_1>", "PERSON", "Jane Sample", ("block", 0, -1, first, first + 11),
        ("block", 0, -1, second, second + 11),
    )  # fmt: skip
    new_blocks, _ = redact_artifacts(blocks, [], [found])
    assert [b["text"] for b in new_blocks] == [
        "Kepada <PERSON_1>, cc <PERSON_1>",
        "Tidak ada apa-apa",
    ]


def test_inputs_are_not_changed_and_the_result_holds_new_objects() -> None:
    table = make_table_block(
        1, 1, [("Tanggal", "Keterangan"), ("01/12", "TRANSFER KE BUDI CONTOH")]
    )
    blocks = [make_block(1, 0, "Nasabah: Budi Contoh"), table]
    sections = [section("Laporan Budi Contoh")]
    found = entity(
        "<PERSON_1>", "PERSON", "Budi Contoh", ("block", 0, -1, 9, 20), ("cell", 1, 3, 12, 23),
        ("section", 0, -1, 8, 19),
    )  # fmt: skip
    before = copy.deepcopy((blocks, sections, found))
    new_blocks, new_sections = redact_artifacts(blocks, sections, [found])
    assert (blocks, sections, found) == before
    assert new_blocks[0] is not blocks[0] and new_blocks[1] is not blocks[1]
    assert new_blocks[1]["table"] is not blocks[1]["table"]
    assert new_sections[0] is not sections[0]
    new_blocks[1]["bbox"][0] = 0.0
    assert blocks[1]["bbox"][0] != 0.0


def test_a_table_cell_its_block_text_and_its_shape() -> None:
    rows = [
        ("Tanggal", "Keterangan", "Saldo"),
        ("01/12", "TRANSFER KE BUDI CONTOH", "1.250.000,00"),
        ("02/12", "", "900.000,00"),
    ]
    table = make_table_block(1, 0, rows, header_rows=1)
    cells = cells_of([table])
    cell = next(c for c in cells if "BUDI" in c["text"])
    number = cells.index(cell)
    found = entity("<PERSON_1>", "PERSON", "Budi Contoh", ("cell", 0, number, 12, 23))
    (new,), _ = redact_artifacts([table], [], [found])
    assert new["text"] == (
        "Tanggal\tKeterangan\tSaldo\n"
        "01/12\tTRANSFER KE <PERSON_1>\t1.250.000,00\n"
        "02/12\t\t900.000,00"
    )
    new_table = new["table"]
    assert new_table is not None
    assert [c["text"] for c in new_table["cells"]][number] == "TRANSFER KE <PERSON_1>"
    assert shape([new]) == shape([table])
    assert new_table["cells"][number]["bbox"] == cell["bbox"]


def test_a_column_name_and_a_section_title_that_hold_a_value_are_replaced() -> None:
    rows = [("Tanggal", "Catatan Budi Contoh"), ("01/12", "ok")]
    table = make_table_block(1, 0, rows, header_rows=1)
    found = entity(
        "<PERSON_1>", "PERSON", "Budi Contoh", ("cell", 0, 1, 8, 19), ("section", 0, -1, 5, 16)
    )
    (new,), (new_section,) = redact_artifacts([table], [section("Hal. Budi Contoh")], [found])
    assert new["table"] is not None
    assert new["table"]["columns"] == ["Tanggal", "Catatan <PERSON_1>"]
    assert new["text"].split("\n")[0] == "Tanggal\tCatatan <PERSON_1>"
    assert new_section["title"] == "Hal. <PERSON_1>"
    assert new_section["id"] == "s1"


def test_caption_and_figure_names_are_replaced_by_value() -> None:
    figure = make_figure_block(1, 0, bbox=(72, 100, 300, 200), name="Foto Budi Contoh", caption="x")
    caption = make_caption_block(
        1, 1, "Foto Budi Contoh di kantor", name="Foto Budi Contoh", number="1"
    )
    bare = make_figure_block(1, 2, bbox=(72, 300, 300, 400))
    found = entity("<PERSON_1>", "PERSON", "Budi Contoh", ("block", 1, -1, 5, 16))
    new, _ = redact_artifacts([figure, caption, bare], [], [found])
    assert new[0].get("figure", {}).get("name") == "Foto <PERSON_1>"
    assert new[1]["text"] == "Foto <PERSON_1> di kantor"
    assert new[1].get("caption", {}).get("name") == "Foto <PERSON_1>"
    assert new[2].get("figure", {}).get("name") is None
    assert new[1].get("caption", {}).get("number") == "1"
    assert new[0].get("figure", {}).get("caption") == "x"


def test_a_short_value_is_not_replaced_in_a_derived_string() -> None:
    caption = make_caption_block(1, 0, "Foto Eko di kantor", name="Foto Eko", number="1")
    found = entity("<PERSON_1>", "PERSON", "Eko", ("block", 0, -1, 5, 8))
    (new,), _ = redact_artifacts([caption], [], [found])
    assert new["text"] == "Foto <PERSON_1> di kantor"
    assert new.get("caption", {}).get("name") == "Foto Eko"


def test_strings_of_yields_every_place_text_lives() -> None:
    table = make_table_block(1, 1, [("Tanggal", "Catatan"), ("01/12", "ok")], header_rows=1)
    blocks = [
        make_block(1, 0, "Paragraf"),
        table,
        make_figure_block(1, 2, bbox=(72, 100, 300, 200), name="Figure 7"),
        make_caption_block(1, 3, "Figure 7: gambar", name="Figure 7", number="7"),
        make_figure_block(1, 4, bbox=(72, 300, 300, 400)),
    ]
    strings = list(strings_of(blocks, [section("Bab 1"), section("Bab 2")]))
    assert strings == [
        "Paragraf",
        table["text"],
        "Tanggal",
        "Catatan",
        "01/12",
        "ok",
        "Tanggal",
        "Catatan",
        "",
        "Figure 7",
        "Figure 7: gambar",
        "Figure 7",
        "",
        "Bab 1",
        "Bab 2",
    ]


def test_nothing_to_replace_gives_equal_copies() -> None:
    blocks = [make_block(1, 0, "Tidak ada"), make_table_block(1, 1, [("a", "b"), ("c", "d")])]
    new_blocks, new_sections = redact_artifacts(blocks, [section("Bab 1")], [])
    assert (new_blocks, new_sections) == (blocks, [section("Bab 1")])


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_dev_fixture_labelled_values_are_gone_and_the_rest_stays(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    job, _, _ = index_pdf(fixture_pdf(tmp_path, fixture))
    blocks, sections = job.blocks(), job.sections()
    snapshot = copy.deepcopy((blocks, sections))
    units = units_of(blocks, sections)
    entities = resolve(units, RulesDetector().detect(units))
    new_blocks, new_sections = redact_artifacts(blocks, sections, entities)
    assert (blocks, sections) == snapshot
    assert shape(new_blocks) == shape(blocks)

    texts = list(strings_of(new_blocks, new_sections))
    labelled: list[tuple[EntityType, str]] = [(g.type, g.value) for g in fixture.gold if g.labelled]
    leaks = measure(texts, labelled, fixture.public_words)
    assert (leaks.values, leaks.complete, leaks.partial) == (len(labelled), 0, 0)  # A1, A2

    flat = [" ".join(text.split()) for text in texts]
    kept = [k for k in fixture.keep if any(" ".join(k.split()) in text for text in flat)]
    assert len(kept) >= 0.99 * len(fixture.keep)  # A5

    old_cells, new_cells = cells_of(blocks), cells_of(new_blocks)
    amounts = [(o, n) for o, n in zip(old_cells, new_cells, strict=True) if AMOUNT.match(o["text"])]
    assert len(amounts) >= (8 if fixture.kind == "statement" else 0)
    assert all(old["text"] == new["text"] for old, new in amounts)  # A6

    assert 0 < len(entities) <= 1.5 * len(gold_values(fixture))  # A7
    holder = next(g.value for g in fixture.gold if g.type == "PERSON" and g.labelled)
    assert any(e.value.casefold() == holder.casefold() for e in entities)
    assert len({e.placeholder for e in entities}) == len(entities)


@pytest.mark.parametrize("fixture", FIXTURES[:2], ids=IDS[:2])
def test_the_holder_in_capitals_in_a_transaction_row_gets_the_same_placeholder(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    job, _, _ = index_pdf(fixture_pdf(tmp_path, fixture))
    blocks, sections = job.blocks(), job.sections()
    units = units_of(blocks, sections)
    entities = resolve(units, RulesDetector().detect(units))
    new_blocks, _ = redact_artifacts(blocks, sections, entities)
    holder_value = next(g.value for g in fixture.gold if g.type == "PERSON" and g.labelled)
    (holder,) = (e for e in entities if e.value.casefold() == holder_value.casefold())
    assert {"block", "cell"} <= {o.kind for o in holder.occurrences}
    cells = [c["text"] for c in cells_of(new_blocks)]
    assert any(holder.placeholder in cell and cell != holder.placeholder for cell in cells)
    assert not any(holder_value.casefold() in text.casefold() for text in cells)
