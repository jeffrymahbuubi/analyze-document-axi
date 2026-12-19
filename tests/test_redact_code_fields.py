"""Label gaps, round 2 (fix-redaction-label-gaps-2, U2): a code label among other words,
account words, two columns without a colon, grouped identifiers, phone words in a sentence.

All values are invented. Each line runs through `RulesDetector().detect` as one unit.
"""

import pytest

from analyze_document_axi.redact.label_words import ACCOUNT_HEADS, CODE_DENY, LABELS, NOT_VALUES
from analyze_document_axi.redact.labels import column_kind
from analyze_document_axi.redact.rules import RulesDetector
from analyze_document_axi.redact.types import MIN_SCORE, Unit

TAB = "\t"


def found(text: str) -> list[tuple[str, str]]:
    """(type, value) of every span of at least `MIN_SCORE` of one block unit."""
    spans = RulesDetector().detect([Unit("block", 0, -1, text)])[0]
    return [(s.type, text[s.start : s.end]) for s in spans if s.score >= MIN_SCORE]


def cell_found(header: str, cell: str) -> list[tuple[str, str]]:
    spans = RulesDetector().detect([Unit("cell", 0, 0, cell, header)])[0]
    return [(s.type, cell[s.start : s.end]) for s in spans if s.score >= MIN_SCORE]


POSITIVE = [
    ("NIS anak : 240317", "ID", "240317"),
    ("ID document (passport): K88214706", "PASSPORT", "K88214706"),
    ("Nomor telepon rumah : 0274 556677", "PHONE", "0274 556677"),
    ("Phone (home): 020 7946 0018", "PHONE", "020 7946 0018"),
    ("NIK pemohon: 3174052308900004", "NIK", "3174052308900004"),
    ("Passport (if any): 548812207", "PASSPORT", "548812207"),
    ("No. rekening tujuan : 1234509876", "ACCOUNT", "1234509876"),
    ("Rek. Tujuan: 7810234567", "ACCOUNT", "7810234567"),
    ("Rekening sumber dana: 0045118822", "ACCOUNT", "0045118822"),
    ("Account (savings): 99120045", "ACCOUNT", "99120045"),
    ("Acct. (USD): 4402118890", "ACCOUNT", "4402118890"),
    ("Membership card no: MC-88231", "ID", "MC-88231"),
    ("No. kartu anggota : 0045-1182", "ID", "0045-1182"),
    ("Employee payroll number: 00481299", "ID", "00481299"),
    ("Nomor induk siswa nasional : 0061234567", "ID", "0061234567"),
    ("Student ID (old): S1234567", "ID", "S1234567"),
    ("Kode pelanggan : PLG-00417", "ID", "PLG-00417"),
    ("Customer number: 7740 3319 28", "ID", "7740 3319 28"),
    ("No. Polis : 2210 8847 5531", "ID", "2210 8847 5531"),
    (f"Ship to{TAB}Hannah Brooks", "PERSON", "Hannah Brooks"),
    (f"Penerima{TAB}Fajar Nugroho", "PERSON", "Fajar Nugroho"),
    (f"Sold to{TAB}Mr. Daniel Okafor", "PERSON", "Daniel Okafor"),
    (f"Tenant{TAB}Robert Achterberg", "PERSON", "Robert Achterberg"),
    ("Call me on 0412 345 678 after five.", "PHONE", "0412 345 678"),
    ("Silakan hubungi kami di 021-5550123 pada jam kerja.", "PHONE", "021-5550123"),
    ("You can reach her at 555-201-8890 today.", "PHONE", "555-201-8890"),
    ("Tlp. rumah : (0274) 556677", "PHONE", "(0274) 556677"),
    ("No. HP orang tua : 0274 889 1234", "PHONE", "0274 889 1234"),
    ("dari rekening Bank Cendana nomor 0451289630, mohon dicek.", "ACCOUNT", "0451289630"),
    ("Her mobile is 07911 123456.", "PHONE", "07911 123456"),
    # scenarios of the delta spec
    ("NIM mahasiswa baru : 13519044", "ID", "13519044"),
    ("Travel document (passport): C4821936", "PASSPORT", "C4821936"),
    (f"Ship to{TAB}Hannah Sample", "PERSON", "Hannah Sample"),
    ("Customer ID: 1234 12 March 2025", "ID", "1234"),
]


@pytest.mark.parametrize(("line", "kind", "value"), POSITIVE)
def test_positive_line_gives_exactly_the_value(line: str, kind: str, value: str) -> None:
    assert (kind, value) in found(line)
    assert [pair for pair in found(line) if pair[0] == kind] == [(kind, value)]


@pytest.mark.parametrize(
    "line",
    [
        "Account type: Dual fuel",
        "Account limit: 5000000",
        "Account status: 20240101",
        "Card type: 4000 series",
        "Customer order no: 4471092",
        "Patient claim number: 20250044",
        "Student ID year: 2024",
        "Member since: 2019",
        "Passport issue date: 12032020",
        "Phone model: 12345678",
        f"Account manager{TAB}Regional Sales",
        f"From{TAB}Date",
        f"Customer{TAB}Order Date",
        f"Employee{TAB}Start Date",
        f"Sender{TAB}Recipient",
        f"Owner{TAB}See Appendix",
        f"Bill to{TAB}Ship to",
        f"To{TAB}Be Determined",
        f"Contact{TAB}Support Desk",
        "The text 12345678 appears twice.",
        "Call 2 of 10 was dropped.",
        "We account for 0750000000 units.",
        "ISBN 0764526413",
        "ISBN 0-596-00712-4",
        "Version 0.7.1234567",
        "Order 0712345678 shipped",
        "Rekening koran periode: 20240131",
        "Policy type code: 20250117",
        "Thanks, Team",
        "Best regards,\nMarketing",
        "Hi World,",
        "Dear Customer,",
        "Account year: 20242025",
        "Nomor faktur pelanggan: 90812377",
        "Employee count ID: 120045",
        "Tel Aviv 1234567 is a code",
        "Reached 12000000 users",
        "We reached 12000000 users.",
        "Dial 0 for an operator.",
        "Jenis akun: 123456789",
        "Patient ref no: 20250044",
    ],
)
def test_negative_line_is_kept(line: str) -> None:
    assert found(line) == []


@pytest.mark.parametrize(
    ("line", "pair"),
    [
        ("Binary 0101 1100 0011 is shown.", ("ACCOUNT", "0101 1100 0011")),
        ("Jenis rekening : 1234567", ("ACCOUNT", "1234567")),
        ("Total anggota no: 120000", ("ID", "120000")),
        ("Saldo rekening: 12500000", ("ACCOUNT", "12500000")),
        ("Call 1500123 for help.", ("PHONE", "1500123")),
    ],
)
def test_replaced_today_or_accepted_stays_as_it_is(line: str, pair: tuple[str, str]) -> None:
    assert pair in found(line)


def test_words_follow_the_first_group_of_digits() -> None:
    assert [pair for pair in found("Customer ID: 1234 12 March 2025") if pair[0] == "ID"] == [
        ("ID", "1234")
    ]


# Cells and column headers


def test_account_head_column_gives_account_cell() -> None:
    assert cell_found("Rek. Penerima", "7810234567891") == [("ACCOUNT", "7810234567891")]
    assert cell_found("Account", "7810234567") == [("ACCOUNT", "7810234567")]


def test_kind_column_with_account_word_gives_nothing() -> None:
    assert cell_found("Jenis Rek.", "Tabungan") == []
    assert column_kind("Jenis Rek.") is None


def test_column_kind_account_fallback() -> None:
    assert column_kind("Rek. Tujuan") == "ACCOUNT"
    assert column_kind("Nama Rekening") != "ACCOUNT"
    assert column_kind("Account Limit") is None


# Word lists


def test_word_lists_are_lower_case_sets() -> None:
    for words in (ACCOUNT_HEADS, CODE_DENY, NOT_VALUES):
        assert all(word == word.casefold() for word in words)
    assert {"rek", "va", "acct"} <= ACCOUNT_HEADS
    assert not ACCOUNT_HEADS & CODE_DENY


def test_new_phone_labels_are_known() -> None:
    assert {"Tlp", "Tlpn", "Telpon", "Ph", "Mob", "Landline", "SMS"} <= set(LABELS["PHONE"])
