"""From spans to entities (add-redaction, U3): threshold, merge, numbering and propagation."""

import itertools

from analyze_document_axi.redact.resolve import resolve
from analyze_document_axi.redact.types import Entity, EntityType, Occurrence, Span, Unit


def block(index: int, text: str) -> Unit:
    return Unit("block", index, -1, text)


def span(
    unit: Unit,
    part: str,
    type: EntityType,
    score: float = 0.85,
    detector: str = "rules",
    nth: int = 0,
) -> Span:
    start = -1
    for _ in range(nth + 1):
        start = unit.text.index(part, start + 1)
    return Span(start, start + len(part), type, score, detector)


def placeholders(entities: list[Entity]) -> list[str]:
    return [e.placeholder for e in entities]


def places(entity: Entity) -> list[tuple[str, int, int, int, int]]:
    return [(o.kind, o.index, o.cell, o.start, o.end) for o in entity.occurrences]


def test_same_name_in_two_places_is_one_placeholder() -> None:
    units = [block(0, "Nasabah: Jane Sample"), block(1, "TRANSFER DARI JANE SAMPLE")]
    found = [[span(units[0], "Jane Sample", "PERSON")], [span(units[1], "JANE SAMPLE", "PERSON")]]
    (entity,) = resolve(units, found)
    assert entity.placeholder == "<PERSON_1>"
    assert entity.value == "Jane Sample"
    assert places(entity) == [("block", 0, -1, 9, 20), ("block", 1, -1, 14, 25)]


def test_same_number_with_other_grouping_is_one_placeholder() -> None:
    units = [block(0, "NIK: 3273 0145 0995 0003"), block(1, "Ref 3273014509950003")]
    found = [
        [span(units[0], "3273 0145 0995 0003", "NIK", 0.9)],
        [span(units[1], "3273014509950003", "NIK", 0.9)],
    ]
    (entity,) = resolve(units, found)
    assert entity.placeholder == "<NIK_1>"
    assert len(entity.occurrences) == 2


def test_two_people_are_numbered_in_order_of_appearance() -> None:
    units = [block(0, "Nasabah: Budi Contoh"), block(1, "Pasangan: Rina Teladan")]
    found = [[span(units[0], "Budi Contoh", "PERSON")], [span(units[1], "Rina Teladan", "PERSON")]]
    entities = resolve(units, found)
    assert placeholders(entities) == ["<PERSON_1>", "<PERSON_2>"]
    assert [e.value for e in entities] == ["Budi Contoh", "Rina Teladan"]


def test_numbers_count_per_type_and_follow_first_appearance_not_detection_order() -> None:
    units = [
        block(0, "Telepon 0812 3456 7890 dan email jane@example.com"),
        block(1, "Rina Teladan"),
    ]
    found = [
        [
            span(units[0], "jane@example.com", "EMAIL", 0.95),
            span(units[0], "0812 3456 7890", "PHONE", 0.8),
        ],
        [span(units[1], "Rina Teladan", "PERSON")],
    ]
    entities = resolve(units, found)
    assert placeholders(entities) == ["<PHONE_1>", "<EMAIL_1>", "<PERSON_1>"]


def test_a_value_found_by_its_label_is_replaced_in_a_table_cell() -> None:
    label = block(0, "Nasabah: Budi Contoh")
    cell = Unit("cell", 1, 3, "TRANSFER KE BUDI  CONTOH", "Keterangan")
    (entity,) = resolve([label, cell], [[span(label, "Budi Contoh", "PERSON")], []])
    assert places(entity) == [("block", 0, -1, 9, 20), ("cell", 1, 3, 12, 24)]


def test_a_part_of_a_longer_word_is_kept() -> None:
    units = [block(0, "Nama: Budi"), block(1, "Pak Budiman datang")]
    (entity,) = resolve(units, [[span(units[0], "Budi", "PERSON")], []])
    assert places(entity) == [("block", 0, -1, 6, 10)]


def test_a_value_is_replaced_in_a_section_title_after_the_blocks() -> None:
    units = [block(0, "Nasabah: Jane Sample"), Unit("section", 0, -1, "Laporan Jane Sample")]
    (entity,) = resolve(units, [[span(units[0], "Jane Sample", "PERSON")], []])
    assert [o.kind for o in entity.occurrences] == ["block", "section"]
    assert places(entity) == [("block", 0, -1, 9, 20), ("section", 0, -1, 8, 19)]


def test_numbering_follows_the_order_of_the_units_given() -> None:
    units = [block(0, "Cetak untuk Rina Teladan"), block(1, "Nasabah: Budi Contoh")]
    found = [[span(units[0], "Rina Teladan", "PERSON")], [span(units[1], "Budi Contoh", "PERSON")]]
    assert [e.value for e in resolve(units, found)] == ["Rina Teladan", "Budi Contoh"]


def test_a_span_under_the_threshold_is_dropped() -> None:
    unit = block(0, "Ref: Maria Lestari")
    assert resolve([unit], [[span(unit, "Maria Lestari", "PERSON", 0.4)]]) == []
    (entity,) = resolve([unit], [[span(unit, "Maria Lestari", "PERSON", 0.5)]])
    assert entity.score == 0.5


def test_overlapping_spans_give_one_occurrence_over_their_union() -> None:
    unit = block(0, "Nama: Budi Contoh Santoso")
    found = [
        span(unit, "Budi Contoh", "PERSON", 0.6, "rules"),
        span(unit, "Contoh Santoso", "PERSON", 0.9, "model"),
    ]
    (entity,) = resolve([unit], [found])
    assert entity.value == "Budi Contoh Santoso"
    assert places(entity) == [("block", 0, -1, 6, 25)]
    assert entity.detectors == ["model", "rules"]
    assert entity.score == 0.9


def test_overlapping_spans_of_two_types_take_the_type_of_the_best_score() -> None:
    unit = block(0, "Kontak 0812 3456 7890")
    found = [
        span(unit, "0812 3456 7890", "PHONE", 0.8),
        span(unit, "0812 3456 7890", "ACCOUNT", 0.85),
    ]
    (entity,) = resolve([unit], [found])
    assert entity.placeholder == "<ACCOUNT_1>"
    assert len(entity.occurrences) == 1


def test_one_value_has_one_type_the_better_score_then_the_earlier_type() -> None:
    first, second = block(0, "Telepon: 0812 3456 7890"), block(1, "Rekening: 0812-3456-7890")
    found = [
        [span(first, "0812 3456 7890", "PHONE", 0.8)],
        [span(second, "0812-3456-7890", "ACCOUNT", 0.85)],
    ]
    (entity,) = resolve([first, second], found)
    assert (entity.placeholder, len(entity.occurrences)) == ("<ACCOUNT_1>", 2)
    tie = [
        [span(first, "0812 3456 7890", "ACCOUNT", 0.8)],
        [span(second, "0812-3456-7890", "PHONE", 0.8)],
    ]
    (entity,) = resolve([first, second], tie)
    assert entity.placeholder == "<ACCOUNT_1>"  # ACCOUNT comes before PHONE in ENTITY_TYPES


def test_an_address_over_two_lines_is_two_occurrences_of_one_entity() -> None:
    unit = block(0, "Alamat: Jl. Mawar 5\nBandung 40123\nTelp: 0812")
    start = unit.text.index("Jl.")
    end = unit.text.index("40123") + 5
    (entity,) = resolve([unit], [[Span(start, end, "ADDRESS", 0.85, "rules")]])
    assert entity.value == "Jl. Mawar 5 Bandung 40123"
    assert places(entity) == [("block", 0, -1, 8, 19), ("block", 0, -1, 20, 33)]
    assert unit.text[8:19] == "Jl. Mawar 5" and unit.text[20:33] == "Bandung 40123"


def test_an_address_found_again_over_a_line_break_is_split_per_line() -> None:
    first = block(0, "Alamat: Jl. Mawar 5 Bandung 40123")
    other = block(1, "Kirim ke Jl. Mawar 5\nBandung 40123 segera")
    (entity,) = resolve([first, other], [[span(first, "Jl. Mawar 5 Bandung 40123", "ADDRESS")], []])
    assert places(entity) == [
        ("block", 0, -1, 8, 33),
        ("block", 1, -1, 9, 20),
        ("block", 1, -1, 21, 34),
    ]


def test_a_short_value_is_replaced_where_found_and_nowhere_else() -> None:
    units = [block(0, "Nama: Eko"), block(1, "Pak Eko dan Eko Prasetyo")]
    entities = resolve(units, [[span(units[0], "Eko", "PERSON")], []])
    (entity,) = entities
    assert places(entity) == [("block", 0, -1, 6, 9)]


def test_a_short_code_value_is_not_replaced_elsewhere() -> None:
    units = [block(0, "PIN: 123"), block(1, "Saldo 123")]
    (entity,) = resolve(units, [[span(units[0], "123", "ID")], []])
    assert len(entity.occurrences) == 1


def test_a_value_of_exactly_four_characters_is_replaced_everywhere() -> None:
    units = [block(0, "Nama: Budi"), block(1, "dari budi kemarin")]
    (entity,) = resolve(units, [[span(units[0], "Budi", "PERSON")], []])
    assert len(entity.occurrences) == 2


def test_occurrences_are_sorted_and_never_overlap() -> None:
    units = [block(0, "Nama: Budi Contoh"), block(1, "Budi Contoh dan Budi Contoh, Budi")]
    found = [[span(units[0], "Budi Contoh", "PERSON"), span(units[0], "Budi", "PERSON")], []]
    entities = resolve(units, found)
    flat = sorted((o for e in entities for o in e.occurrences), key=lambda o: (o.index, o.start))
    for one, two in itertools.pairwise(flat):
        assert one.index != two.index or one.end <= two.start
    for entity in entities:
        assert entity.occurrences == sorted(entity.occurrences, key=lambda o: (o.index, o.start))


def test_the_longer_place_wins_when_two_values_overlap() -> None:
    units = [
        block(0, "Nama: Budi"),
        block(1, "Pasangan: Budi Contoh"),
        block(2, "Budi Contoh hadir"),
    ]
    found = [[span(units[0], "Budi", "PERSON")], [span(units[1], "Budi Contoh", "PERSON")], []]
    entities = resolve(units, found)
    by_value = {e.value: e for e in entities}
    assert places(by_value["Budi Contoh"]) == [("block", 1, -1, 10, 21), ("block", 2, -1, 0, 11)]
    assert places(by_value["Budi"]) == [("block", 0, -1, 6, 10)]


def test_a_unit_with_no_spans_and_no_known_value_changes_nothing() -> None:
    units = [block(0, "Saldo akhir 1.250.000,00"), block(1, "")]
    assert resolve(units, [[], []]) == []


def test_text_of_no_letter_or_digit_is_not_a_value() -> None:
    unit = block(0, "a --- b")
    assert resolve([unit], [[Span(2, 5, "ID", 0.9, "rules")]]) == []


def test_resolve_does_not_change_its_input() -> None:
    unit = block(0, "Nasabah: Jane Sample")
    found = [span(unit, "Jane Sample", "PERSON")]
    snapshot = (unit.text, list(found))
    resolve([unit], [found])
    assert (unit.text, found) == snapshot


def test_occurrence_fields_name_the_unit() -> None:
    cell = Unit("cell", 4, 2, "ref Jane Sample", "Keterangan")
    (entity,) = resolve([cell], [[span(cell, "Jane Sample", "PERSON")]])
    assert entity.occurrences == [Occurrence("cell", 4, 2, 4, 15)]
