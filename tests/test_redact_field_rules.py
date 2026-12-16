"""Field labels, party and role labels, display names and identifiers (spec `redaction`).

Every line, name and number is invented. The positive and negative lists were written after the
rules, so they show that the rules do what they say, not that they generalise.
"""

import pytest

from analyze_document_axi.contracts import Block
from analyze_document_axi.redact.apply import redact_artifacts
from analyze_document_axi.redact.field_rules import find_fields, role_name
from analyze_document_axi.redact.resolve import resolve
from analyze_document_axi.redact.rules import RulesDetector, detect_unit
from analyze_document_axi.redact.types import MIN_SCORE, Span, Unit
from analyze_document_axi.redact.units import units_of
from helpers import make_block
from redaction_fixtures import Fixture, dev_fixtures
from redaction_fixtures_fresh import fresh_fixtures
from redaction_fixtures_heldout import heldout_fixtures
from test_redact_rules import run_units

DETECTOR = RulesDetector()


def spans_of(text: str) -> list[tuple[str, str]]:
    """(type, value) of every span of one block unit, in text order."""
    return [(s.type, text[s.start : s.end]) for s in detect_unit(Unit("block", 0, -1, text))]


def redacted(text: str) -> str:
    """The text of one block after the whole replacement, placeholders included."""
    return redacted_blocks([make_block(1, 0, text)])[0]


def redacted_blocks(blocks: list[Block]) -> list[str]:
    units = units_of(blocks, [])
    entities = resolve(units, DETECTOR.detect(units))
    new_blocks, _ = redact_artifacts(blocks, [], entities)
    return [block["text"] for block in new_blocks]


# --- the lists of invented lines ---------------------------------------------------------------

POSITIVE = [
    ("Nama Pemohon : Rudi Hartono", "PERSON", "Rudi Hartono"),
    ("Nama sesuai KTP: Lestari Handayani", "PERSON", "Lestari Handayani"),
    ("First name: Amelia", "PERSON", "Amelia"),
    ("Surname: Okonkwo", "PERSON", "Okonkwo"),
    (
        "Mailing address: 77 Harbour Road, Bristol BS1 4RT",
        "ADDRESS",
        "77 Harbour Road, Bristol BS1 4RT",
    ),
    (
        "Alamat Domisili : Perum Griya Indah Blok B2, Depok",
        "ADDRESS",
        "Perum Griya Indah Blok B2, Depok",
    ),
    (
        "Alamat sesuai KTP: Dusun Krajan RT 02 RW 05, Malang",
        "ADDRESS",
        "Dusun Krajan RT 02 RW 05, Malang",
    ),
    ("Tempat Lahir : Medan", "BIRTH", "Medan"),
    ("Place of birth: Nairobi", "BIRTH", "Nairobi"),
    ("Penerima: Fajar Nugroho", "PERSON", "Fajar Nugroho"),
    ("Ship to: Daniel Okafor", "PERSON", "Daniel Okafor"),
    ("Attn: Ms. Karen Whitlock", "PERSON", "Karen Whitlock"),
    ("To: Samuel Adeyemi <s.adeyemi@example.com>", "PERSON", "Samuel Adeyemi"),
    ('Cc: "Lucia Fernandez" <lucia@example.org>', "PERSON", "Lucia Fernandez"),
    ("Dibuat oleh: Wahyu Setiawan", "PERSON", "Wahyu Setiawan"),
    ("Prepared by: Nora Lindgren", "PERSON", "Nora Lindgren"),
    ("Staff ID: ST-88231", "ID", "ST-88231"),
    ("No. Karyawan: 20190457", "ID", "20190457"),
    ("NIM: 13519044", "ID", "13519044"),
    ("Student number: 2021-00817", "ID", "2021-00817"),
    ("Policy No: PL/2023/88120", "ID", "PL/2023/88120"),
    ("No. Rekam Medis: RM-004512", "ID", "RM-004512"),
    ("Passport number: 548812207", "PASSPORT", "548812207"),
    ("KTP nomor 3174052308900004", "NIK", "3174052308900004"),
    ("Nomor Induk Kependudukan: 3174052308900004", "NIK", "3174052308900004"),
    ("Please wire it to acct 99120045 today.", "ACCOUNT", "99120045"),
    ("Bank account number: 0044118822", "ACCOUNT", "0044118822"),
    ("Tenant: Robert Achterberg", "PERSON", "Robert Achterberg"),
    ("Pasien : Ni Made Ayu", "PERSON", "Ni Made Ayu"),
    ("Emergency contact: Tobias Reinhardt", "PERSON", "Tobias Reinhardt"),
    ("Nama Penerima\tSiti Aminah", "PERSON", "Siti Aminah"),
    ("Kontak darurat: Yohanes Sihombing", "PERSON", "Yohanes Sihombing"),
    ("Handphone: 021 7788 990", "PHONE", "021 7788 990"),
    ("Cardholder name: PETER J NOVAK", "PERSON", "PETER J NOVAK"),
    ("Nama Orang Tua/Wali : Sugeng Riyadi", "PERSON", "Sugeng Riyadi"),
]

NEGATIVE = [
    "Nama Bank : Bank Contoh Sejahtera",
    "Nama Produk: Tabungan Emas",
    "File name: report_final.pdf",
    "Subject: Invoice for March",
    "From: Accounts Payable Team",
    "To: All Staff",
    "Company name: Northwind Traders Ltd",
    "IP address: 10.0.0.12",
    "Total: 1,430.00",
    "Tanggal: 12 Maret 2026",
    "Note: Payment due in 30 days",
    "Order number: 2026-0417",
    "Invoice No: INV-00912",
    "No. Referensi: 99812377",
    "Jenis tabungan : Tabungan Reguler",
    "Status: Active",
    "Owner: see appendix B for details",
    "The account 2024 budget was approved.",
    "We account for 120000 units sold.",
    "guardian: A programming pattern",
    "To: be continued",
    "Member: yes",
    "From: 2019 To: 2024",
    "Contact: support desk, ext. 4",
    "Hello World",
    "Dear customer,",
    "Function name: compute_total",
    "Kepada: Seluruh Karyawan",
    "Author: see title page",
    "Nama Kegiatan: Rapat Tahunan",
]


@pytest.mark.parametrize(("line", "kind", "value"), POSITIVE, ids=[p[0] for p in POSITIVE])
def test_a_positive_line_gives_a_span_of_its_type_over_its_value(
    line: str, kind: str, value: str
) -> None:
    where = line.index(value)
    (spans,) = DETECTOR.detect([Unit("block", 0, -1, line)])
    hits = [s for s in spans if s.start <= where and where + len(value) <= s.end]
    assert [s.type for s in hits] == [kind]
    assert hits[0].score >= MIN_SCORE


@pytest.mark.parametrize("line", NEGATIVE)
def test_a_negative_line_gives_no_span(line: str) -> None:
    assert spans_of(line) == []


def test_the_accepted_over_replacement_is_a_capitalised_word_after_a_role_word() -> None:
    assert spans_of("Customer: Walk-in") == [("PERSON", "Walk-in")]


# --- requirement: labels with qualifiers -------------------------------------------------------


def test_full_name_on_a_form() -> None:
    assert redacted("Nama Lengkap : Siti Rahmawati") == "Nama Lengkap : <PERSON_1>"


def test_home_address() -> None:
    text = "Alamat Rumah : Jalan Kenanga Raya 27, Surabaya 60286"
    assert redacted(text) == "Alamat Rumah : <ADDRESS_1>"


def test_bilingual_label_with_qualifiers() -> None:
    text = "Nama Lengkap / Full Name : Siti Rahmawati"
    assert redacted(text) == "Nama Lengkap / Full Name : <PERSON_1>"


def test_birth_place_alone() -> None:
    assert redacted("Place of birth: Nairobi") == "Place of birth: <BIRTH_1>"


def test_a_qualified_label_beside_its_value() -> None:
    blocks = [
        make_block(1, 0, "Nama Lengkap", bbox=(72, 100, 160, 112)),
        make_block(1, 1, "Siti Rahmawati", bbox=(250, 100, 380, 112)),
    ]
    assert redacted_blocks(blocks) == ["Nama Lengkap", "<PERSON_1>"]


def test_an_unknown_qualifier_needs_a_person_name_that_is_the_whole_field() -> None:
    assert spans_of("Nama Julukan: Budi Santoso") == [("PERSON", "Budi Santoso")]
    assert spans_of("Nama Julukan: see attached sheet") == []
    assert spans_of("Nama Julukan: Budi sedang bertugas hari ini") == []


def test_a_name_label_needs_a_colon_or_a_gap_when_it_is_not_sure() -> None:
    assert spans_of("Nama Julukan Budi Santoso") == []
    assert spans_of("Nama Julukan  Budi Santoso") == []  # a wide gap is not a colon for open labels


def test_a_qualified_address_continues_on_the_next_lines() -> None:
    text = "Alamat Domisili : Perum Griya Indah Blok B2\nDepok 16424\nTelepon: 021 7788 990"
    assert redacted(text) == "Alamat Domisili : <ADDRESS_1>\n<ADDRESS_1>\nTelepon: <PHONE_1>"


def test_a_column_header_with_qualifiers_marks_its_cells() -> None:
    (spans,) = DETECTOR.detect([Unit("cell", 0, 0, "Rudi Hartono", "Nama Pemohon")])
    assert [(s.type, s.start, s.end) for s in spans] == [("PERSON", 0, 12)]
    assert DETECTOR.detect([Unit("cell", 0, 0, "Bank Contoh Sejahtera", "Nama Bank")]) == [[]]


# --- requirement: labels that name something else ----------------------------------------------


def test_bank_name_is_kept() -> None:
    assert redacted("Nama Bank : Bank Contoh Sejahtera") == "Nama Bank : Bank Contoh Sejahtera"


def test_network_address_is_kept() -> None:
    assert redacted("IP address: 10.0.0.12") == "IP address: 10.0.0.12"


@pytest.mark.parametrize(
    "line",
    ["Nama Produk: Tabungan Emas", "Company name: Northwind Traders Ltd", "File name: a.pdf"],
)
def test_other_names_of_things_are_kept(line: str) -> None:
    assert redacted(line) == line


# --- requirement: party and role labels --------------------------------------------------------


def test_message_header_and_signature_line() -> None:
    text = "Kepada: Fajar Nugroho\nPrepared by: Nora Lindgren"
    assert redacted(text) == "Kepada: <PERSON_1>\nPrepared by: <PERSON_2>"


def test_invoice_party() -> None:
    text = "Bill to: Jonathan Pryce-Adeyemi"
    assert redacted(text) == "Bill to: <PERSON_1>"


@pytest.mark.parametrize("line", ["Bill to: Northwind Traders Ltd", "From: Accounts Payable Team"])
def test_organisation_after_a_party_label_is_kept(line: str) -> None:
    assert redacted(line) == line


@pytest.mark.parametrize("line", ["Tenant: see clause 4", "guardian: A programming pattern"])
def test_a_sentence_after_a_role_word_is_kept(line: str) -> None:
    assert redacted(line) == line


def test_role_label_above_its_value() -> None:
    assert redacted("Bill to:\nJonathan Pryce-Adeyemi") == "Bill to:\n<PERSON_1>"


def test_role_label_beside_its_value() -> None:
    blocks = [
        make_block(1, 0, "Penerima", bbox=(72, 100, 160, 112)),
        make_block(1, 1, "Fajar Nugroho", bbox=(250, 100, 380, 112)),
    ]
    assert redacted_blocks(blocks) == ["Penerima", "<PERSON_1>"]


def test_a_line_below_a_role_label_must_be_a_whole_name() -> None:
    assert redacted("Bill to:\nNorthwind Traders Ltd") == "Bill to:\nNorthwind Traders Ltd"
    assert redacted("Bill to:\nsee the order form") == "Bill to:\nsee the order form"
    text = "Bill to:\nJonathan Pryce, 12 High Street"  # a name and more: not the whole line
    assert redacted(text) == text


def test_a_title_or_a_final_dot_does_not_hide_a_name_below_a_role_label() -> None:
    assert redacted("Attn:\nMs. Karen Whitlock") == "Attn:\nMs. <PERSON_1>"
    assert redacted("Bill to:\nPeter K. Smith.") == "Bill to:\n<PERSON_1>."


@pytest.mark.parametrize("word", ["number", "Number", "NUMBER", "No.", "Nomor"])
def test_the_number_word_after_a_label_may_have_capitals(word: str) -> None:
    assert spans_of(f"Passport {word}: 548812207") == [("PASSPORT", "548812207")]


def test_role_name_reads_the_whole_field_only() -> None:
    assert role_name("Karen Whitlock", 0) == Span(0, 14, "PERSON", 0.85, "rules")
    assert role_name("Ms. Karen Whitlock", 0) == Span(4, 18, "PERSON", 0.85, "rules")
    assert role_name("Karen Whitlock wrote to us", 0) is None
    assert role_name("Karen Whitlock, Sales", 0) == Span(0, 14, "PERSON", 0.85, "rules")
    assert role_name("Lim bin Abdullah", 0) == Span(0, 16, "PERSON", 0.85, "rules")
    assert role_name("Ab", 0) is None
    assert role_name("Madam", 0) is None
    assert role_name("Support Team", 0) is None
    assert role_name("lower case", 0) is None


# --- requirement: display name before an e-mail address ----------------------------------------


def test_display_name_in_a_message_header() -> None:
    text = "From: Margaret Holloway <m.holloway@example.org>"
    assert redacted(text) == "From: <PERSON_1> <<EMAIL_1>>"


def test_a_quoted_display_name() -> None:
    text = 'Reply: "Lucia Fernandez" <lucia@example.org>'
    assert redacted(text) == 'Reply: "<PERSON_1>" <<EMAIL_1>>'


def test_team_mailbox_keeps_its_name() -> None:
    assert redacted("Billing Team <billing@example.net>") == "Billing Team <<EMAIL_1>>"


# --- requirement: a label is never a value -----------------------------------------------------


def test_mothers_name_on_a_form() -> None:
    text = "Nama Ibu Kandung : Hartini Wulandari"
    assert redacted(text) == "Nama Ibu Kandung : <PERSON_1>"


def test_the_labels_of_a_denied_value_are_protected() -> None:
    spans, regions = find_fields("Nama Bank : Bank Contoh Sejahtera")
    assert spans == []
    assert (0, 9) in regions and (12, 13) in regions


# --- requirement: a number word after a number label -------------------------------------------


def test_number_word_after_the_label() -> None:
    text = "Ia menunjukkan paspor nomor C4821936 dan kartu ATM."
    assert redacted(text) == "Ia menunjukkan paspor nomor <PASSPORT_1> dan kartu ATM."


def test_passport_number_of_digits_only() -> None:
    assert redacted("Passport number: 548812207") == "Passport number: <PASSPORT_1>"


@pytest.mark.parametrize(
    ("value", "kept"),
    [("A1234567", False), ("AB12345678", False), ("A12345", True), ("1234567", True)],
)
def test_the_shape_of_a_passport_number(value: str, kept: bool) -> None:
    text = f"Paspor: {value}"
    assert (redacted(text) == text) is kept


# --- requirement: further label wordings -------------------------------------------------------


def test_identity_number_after_its_long_name() -> None:
    text = "Nomor Induk Kependudukan: 3174052308900004"
    assert redacted(text) == "Nomor Induk Kependudukan: <NIK_1>"


def test_landline_after_another_phone_label() -> None:
    assert redacted("Handphone: 021 7788 990") == "Handphone: <PHONE_1>"


@pytest.mark.parametrize(
    ("line", "kind", "value"),
    [
        ("KTP: 3174052308900004", "NIK", "3174052308900004"),
        ("No. Identitas: 3174052308900004", "NIK", "3174052308900004"),
        ("ID Card No: 3174052308900004", "NIK", "3174052308900004"),
        ("Taxpayer ID: 03.456.789.1-012.000", "NPWP", "03.456.789.1-012.000"),
        ("Tax No: 03.456.789.1-012.000", "NPWP", "03.456.789.1-012.000"),
        ("No. VA: 8801234567890", "ACCOUNT", "8801234567890"),
        ("Acct No: 12345678", "ACCOUNT", "12345678"),
        ("Bank Account: 12345678", "ACCOUNT", "12345678"),
        ("Credit Card: 4539 1488 0343 6467", "CARD", "4539 1488 0343 6467"),
        ("Kartu Debit: 4539 1488 0343 6467", "CARD", "4539 1488 0343 6467"),
        ("Ponsel: 0812 3456 7890", "PHONE", "0812 3456 7890"),
        ("Contact No: 0812 3456 7890", "PHONE", "0812 3456 7890"),
    ],
)
def test_the_added_labels(line: str, kind: str, value: str) -> None:
    assert (kind, value) in spans_of(line)


# --- requirement: identifiers of a person ------------------------------------------------------


def test_employee_number() -> None:
    assert redacted("Employee ID: EMP-40277") == "Employee ID: <ID_1>"


@pytest.mark.parametrize(
    "line", ["Order number: 2026-0417", "Invoice No: INV-00912", "No. Referensi: 99812377"]
)
def test_order_and_invoice_numbers_are_kept(line: str) -> None:
    assert redacted(line) == line


@pytest.mark.parametrize("label", ["NIM", "NIS", "NRP", "MRN", "SSN", "Member ID", "No. Pasien"])
def test_the_short_forms_and_person_nouns(label: str) -> None:
    assert spans_of(f"{label}: 4410257") == [("ID", "4410257")]


# --- requirement: account number after the word account ----------------------------------------


def test_account_in_an_english_sentence() -> None:
    text = "Salary is paid monthly to account 60418833 at Northgate Bank."
    assert redacted(text) == "Salary is paid monthly to account <ACCOUNT_1> at Northgate Bank."


def test_the_verb_account() -> None:
    text = "We account for 120000 units sold."
    assert redacted(text) == text


@pytest.mark.parametrize(
    "text",
    ["The account 2024 budget", "Salary goes to account 1234 only", "account number: 12,345.00"],
)
def test_a_short_number_or_an_amount_after_account_is_kept(text: str) -> None:
    assert redacted(text) == text


def test_the_number_word_may_stand_between() -> None:
    assert spans_of("acct no. 60418833") == [("ACCOUNT", "60418833")]


# --- the three sets -----------------------------------------------------------------------------

SETS: dict[str, list[Fixture]] = {
    "dev": dev_fixtures(),
    "heldout": heldout_fixtures(),
    "fresh": fresh_fixtures(),
}
CASES = [(name, fixture) for name, fixtures in SETS.items() for fixture in fixtures]


def strong(spans: list[Span]) -> list[Span]:
    return [s for s in spans if s.score >= MIN_SCORE]


@pytest.mark.parametrize(("name", "fixture"), CASES, ids=[f.name for _, f in CASES])
def test_every_labelled_value_is_found_on_its_run(name: str, fixture: Fixture) -> None:
    for unit, gold in run_units(fixture):
        for item in (g for g in gold if g.labelled):
            (spans,) = DETECTOR.detect([unit])
            where = unit.text.index(item.value)
            hits = [
                s for s in strong(spans) if s.start <= where and where + len(item.value) <= s.end
            ]
            assert hits, (name, item.type, item.value)


@pytest.mark.parametrize(("name", "fixture"), CASES, ids=[f.name for _, f in CASES])
def test_a_run_without_a_gold_value_gives_no_span(name: str, fixture: Fixture) -> None:
    """Only a repeat of a part of a gold value may be found there (a salutation with the
    surname of a person whose full name stands elsewhere)."""
    values = [g.value for g in fixture.gold]
    for unit, gold in run_units(fixture):
        if gold:
            continue
        for span in strong(DETECTOR.detect([unit])[0]):
            text = unit.text[span.start : span.end]
            assert any(text in value for value in values), (name, unit.text)
