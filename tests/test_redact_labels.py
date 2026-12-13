"""Recognizers that need a label, a column or a title (add-redaction, U2): spec scenarios."""

import pytest

from analyze_document_axi.redact.labels import cell_span, column_kind, find_labelled
from analyze_document_axi.redact.types import MIN_SCORE, EntityType


def found(text: str) -> list[tuple[str, str]]:
    """(type, value) of every labelled span of at least `MIN_SCORE`, in text order."""
    spans = sorted(find_labelled(text), key=lambda s: s.start)
    return list(
        dict.fromkeys((s.type, text[s.start : s.end]) for s in spans if s.score >= MIN_SCORE)
    )


# Identity numbers found by their label


def test_bare_fifteen_digit_npwp_after_its_label() -> None:
    assert found("NPWP 012345674901000") == [("NPWP", "012345674901000")]


def test_sixteen_digit_npwp_that_starts_with_zero() -> None:
    assert found("NPWP: 0012345674901000") == [("NPWP", "0012345674901000")]


def test_invalid_nik_after_its_label() -> None:
    assert found("NIK: 0000001234567890") == [("NIK", "0000001234567890")]


@pytest.mark.parametrize("label", ["NIK", "No. KTP", "National ID", "nik", "NO.KTP:", "No KTP"])
def test_nik_labels(label: str) -> None:
    assert found(f"{label} 3273014509950003") == [("NIK", "3273014509950003")]


@pytest.mark.parametrize(
    ("line", "type", "value"),
    [
        ("No. KK: 3273010101010001", "KK", "3273010101010001"),
        ("NIP: 198001012005011001", "NIP", "198001012005011001"),
        ("Tax ID: 03.456.789.1-012.000", "NPWP", "03.456.789.1-012.000"),
        ("Paspor: A1234567", "PASSPORT", "A1234567"),
        ("Passport No. X7654321", "PASSPORT", "X7654321"),
    ],
)
def test_other_identity_labels(line: str, type: str, value: str) -> None:
    assert found(line) == [(type, value)]


def test_a_labelled_number_with_a_valid_check_scores_higher() -> None:
    (valid,) = find_labelled("NIK: 3273014509950003")
    (invalid,) = find_labelled("NIK: 0000001234567890")
    assert valid.score == pytest.approx(0.9)
    assert invalid.score == pytest.approx(0.85)


def test_label_without_a_value_gives_no_span() -> None:
    assert found("Konfirmasi data nasabah") == []
    assert found("NIK\n3273014509950003") == []  # the value stands on the label's line


# Accounts, cards and identifiers found by their label


def test_account_in_a_sentence() -> None:
    text = "ditransfer ke rekening 1234567890 paling lambat Jumat"
    assert found(text) == [("ACCOUNT", "1234567890")]


def test_masked_account_number() -> None:
    assert found("Account No: ******7890") == [("ACCOUNT", "******7890")]


@pytest.mark.parametrize(
    "line",
    [
        "NO. REKENING 1234567890",
        "no rek 1234567890",
        "No.Rekening:1234567890",
        "Nomor Rekening: 1234567890",
        "Account Number 1234567890",
        "Virtual Account: 1234567890",
        "TRANSFER TO A/C 1234567890",
    ],
)
def test_account_label_spellings(line: str) -> None:
    assert found(line) == [("ACCOUNT", "1234567890")]


def test_two_words_may_stand_between_an_account_label_and_its_number() -> None:
    assert found("Rekening BCA 1234567890") == [("ACCOUNT", "1234567890")]
    assert found("Rekening Bank Mandiri Cabang 1234567890") == []


def test_account_label_alone_gives_no_span() -> None:
    assert found("Mutasi Rekening") == []
    assert found("Rekening Koran Tabungan") == []
    assert found("Rekening\n1234567890") == []


def test_amount_after_an_account_label_is_kept() -> None:
    assert found("Rekening Rp 50000000") == []
    assert found("Saldo Rekening 2.500.000,00") == []


def test_card_label() -> None:
    assert found("No. Kartu: 4012 8888 8888 1881") == [("CARD", "4012 8888 8888 1881")]
    assert found("Card No: 4000 1234 5678 9011") == [("CARD", "4000 1234 5678 9011")]
    (checked,) = find_labelled("Card No: 4111 1111 1111 1111")
    (unchecked,) = find_labelled("Card No: 4000 1234 5678 9011")
    assert (checked.score, unchecked.score) == (pytest.approx(0.9), pytest.approx(0.85))


def test_labelled_identifier() -> None:
    assert found("No. CIF: AB1234567") == [("ID", "AB1234567")]
    assert found("Customer ID: CUS-2290-5471") == [("ID", "CUS-2290-5471")]
    assert found("Member No 778899") == [("ID", "778899")]
    assert found("CIF: none") == []  # an identifier holds a digit


def test_identifier_label_is_not_a_name_label() -> None:
    assert found("No. Nasabah: KB5530918") == [("ID", "KB5530918")]


# Phone numbers found by their label


def test_landline_after_a_label() -> None:
    assert found("Telp. (021) 5551234") == [("PHONE", "(021) 5551234")]
    assert found("Fax: 021-5551234") == [("PHONE", "021-5551234")]
    assert found("WA +62 813 5550 1234") == [("PHONE", "+62 813 5550 1234")]


def test_short_number_after_a_phone_label_is_kept() -> None:
    assert found("Tel: 12345") == []
    assert found("Mobile banking") == []


# Values found by a table column


def test_column_kinds() -> None:
    assert column_kind("No. Rekening Tujuan") == "ACCOUNT"
    assert column_kind("NIK") == "NIK"
    assert column_kind("E-mail") == "EMAIL"
    assert column_kind("Nama Penerima") == "PERSON"
    assert column_kind("Alamat") == "ADDRESS"
    assert column_kind("No. HP") == "PHONE"
    assert column_kind("Card No") == "CARD"
    assert column_kind("Keterangan") is None
    assert column_kind("Description") is None
    assert column_kind("") is None


@pytest.mark.parametrize(
    "header",
    ["Debit", "Kredit", "Credit", "Saldo", "Balance", "Jumlah", "Amount", "Nominal", "Nilai"],
)
def test_money_columns_are_never_entities(header: str) -> None:
    assert column_kind(header) is None
    assert column_kind(f"{header} Rekening") is None


def test_account_column_cells() -> None:
    kind: EntityType | None = column_kind("No. Rekening Tujuan")
    assert kind == "ACCOUNT"
    for cell in ("1234567890", "0987654321"):
        span = cell_span(cell, kind)
        assert span is not None and (span.start, span.end, span.type) == (0, 10, "ACCOUNT")


def test_money_column_with_a_long_number() -> None:
    assert column_kind("Saldo") is None
    assert cell_span("1250000000", "ACCOUNT") is not None  # shape fits; only the header protects it


def test_cells_of_a_column_must_have_the_shape() -> None:
    assert cell_span("-", "ACCOUNT") is None
    assert cell_span("n/a", "PERSON") is None
    assert cell_span("12.500.000", "ACCOUNT") is None  # an amount
    assert cell_span("a@example.com", "EMAIL") is not None
    assert cell_span("see a@example.com", "EMAIL") is None
    assert cell_span(" BUDI CONTOH ", "PERSON") is not None


def test_name_column_with_a_bank_header_is_not_a_person_column() -> None:
    assert column_kind("Nama Bank") is None
    assert column_kind("Nama Merchant") is None


# Names found by rules


def test_name_after_a_label() -> None:
    text = "Account Holder: Jane Sample"
    assert found(text) == [("PERSON", "Jane Sample")]
    assert found("Nasabah: Budi Contoh") == [("PERSON", "Budi Contoh")]
    assert found("Atas Nama BUDI CONTOH") == [("PERSON", "BUDI CONTOH")]
    assert found("a.n. Budi Contoh") == [("PERSON", "Budi Contoh")]
    assert found("Kepada Yth. Rina Teladan") == [("PERSON", "Rina Teladan")]
    assert found("Dear Mark Example,") == [("PERSON", "Mark Example")]
    assert found("Customer Name: Jane Sample  Phone: 12345") == [("PERSON", "Jane Sample")]


def test_name_label_variants() -> None:
    assert found("NAMA : Budi Contoh") == [("PERSON", "Budi Contoh")]
    assert found("Pemilik Rekening: Budi Contoh") == [("PERSON", "Budi Contoh")]
    assert found("Name:\tJane Sample") == [("PERSON", "Jane Sample")]


def test_name_stops_at_the_end_of_the_line() -> None:
    assert found("Nasabah: Budi Contoh\nNo. Rekening: 5120-3344-98") == [
        ("PERSON", "Budi Contoh"),
        ("ACCOUNT", "5120-3344-98"),
    ]


def test_label_word_ending_a_line_gives_no_name() -> None:
    assert found("Kepala Layanan Nasabah\nBank Sentosa Raya") == []
    assert found("Perihal: Konfirmasi data nasabah") == []
    assert found("pembaruan data nasabah Anda") == []


def test_weak_label_needs_a_colon_for_a_name() -> None:
    assert found("Nama Bank: BCA") == []
    assert found("Name of the bank is BCA") == []


def test_title_before_a_name() -> None:
    assert found("hadir: Bapak Budi Contoh dan Ibu Rina Teladan.") == [
        ("PERSON", "Budi Contoh"),
        ("PERSON", "Rina Teladan"),
    ]
    assert found("Mr. John Smith") == [("PERSON", "John Smith")]
    assert found("Mrs. Jane Sample arrived") == [("PERSON", "Jane Sample")]
    assert found("Sdr. Agus Prasetyo") == [("PERSON", "Agus Prasetyo")]


def test_title_without_a_capitalised_name_gives_nothing() -> None:
    assert found("ibu kota negara") == []
    assert found("Ms. ") == []
    assert found("Bapak/Ibu Yth.") == []


def test_title_scores_below_a_label() -> None:
    (span,) = find_labelled("Mr. John Smith")
    assert span.score == pytest.approx(0.6)
    assert span.score >= MIN_SCORE


def test_name_without_a_label_or_title_is_not_found() -> None:
    assert found("disetujui oleh Rina Teladan pada rapat itu") == []
    assert found("Transfer ke Agus Prasetyo") == []


# Addresses and birth data found by rules


def test_address_on_two_lines() -> None:
    text = "Alamat: Jl. Melati No. 12 RT 03/RW 04\nKel. Contoh, Jakarta 12345"
    assert found(text) == [("ADDRESS", "Jl. Melati No. 12 RT 03/RW 04\nKel. Contoh, Jakarta 12345")]


def test_address_stops_at_the_next_label() -> None:
    text = "Alamat: Jl. Melati 3\nKel. Contoh\nNo. Telepon: 0857-2210-6439\nEmail: a@example.com"
    assert ("ADDRESS", "Jl. Melati 3\nKel. Contoh") in found(text)
    assert ("PHONE", "0857-2210-6439") in found(text)


def test_address_takes_at_most_three_more_lines() -> None:
    text = "Address: one\ntwo\nthree\nfour\nfive"
    assert found(text) == [("ADDRESS", "one\ntwo\nthree\nfour")]


def test_address_may_start_on_the_next_line() -> None:
    assert ("ADDRESS", "Jl. Mawar 5\nBandung") in found("Alamat:\nJl. Mawar 5\nBandung")


def test_address_label_alone_or_in_prose_gives_nothing() -> None:
    assert found("Alamat") == []
    assert found("Alamat email Anda sudah benar") == []


def test_line_that_starts_with_a_street_word() -> None:
    assert found("Kirim ke:\nJl. Melati No. 12") == [("ADDRESS", "Jl. Melati No. 12")]
    assert found("Jalan Sudirman 45, Jakarta") == [("ADDRESS", "Jalan Sudirman 45, Jakarta")]
    assert found("Gang Kelinci 7") == [("ADDRESS", "Gang Kelinci 7")]
    assert found("Gang of thieves") == []
    assert found("Menyusuri jalan raya") == []


def test_street_word_scores_below_a_label() -> None:
    (span,) = find_labelled("Jl. Melati No. 12")
    assert span.score == pytest.approx(0.6)


@pytest.mark.parametrize(
    "line",
    [
        "Tempat/Tgl Lahir: Bandung, 5 September 1995",
        "Tanggal Lahir: Bandung, 5 September 1995",
        "TTL: Bandung, 5 September 1995",
        "Date of Birth: Bandung, 5 September 1995",
        "DOB: Bandung, 5 September 1995",
    ],
)
def test_birth_data(line: str) -> None:
    assert found(line) == [("BIRTH", "Bandung, 5 September 1995")]


def test_birth_label_without_a_value_gives_nothing() -> None:
    assert found("Tanggal Lahir") == []
    assert found("TTL") == []
