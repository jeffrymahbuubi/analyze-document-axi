"""The phrase classifier of the field labels: one case per rule, with invented phrases."""

import subprocess
import sys

import pytest

from analyze_document_axi.redact.fields import (
    PERSON_NOUNS,
    ROLE_PHRASES_NOUN,
    denied,
    org_like,
    phrase_kind,
    tokens,
)

# --- tokens -----------------------------------------------


def test_tokens_are_case_folded_words_and_a_dot_is_a_space() -> None:
    assert tokens("No. Karyawan") == ["no", "karyawan"]
    assert tokens("Mother's Name") == ["mother's", "name"]
    assert tokens("Mother\u2019s name") == ["mother\u2019s", "name"]
    assert tokens("U.P.") == ["u", "p"]
    assert tokens("Order # 5") == ["order", "#"]
    assert tokens("a1b") == ["a", "b"]


def test_person_nouns_are_the_words_of_the_role_phrases() -> None:
    assert {"orang", "tua", "kandung", "holder"} <= PERSON_NOUNS
    assert {"account", "rekening", "mother's", "father's", "staff"} <= PERSON_NOUNS
    assert all(word in PERSON_NOUNS for phrase in ROLE_PHRASES_NOUN for word in phrase.split())


# --- phrase_kind, rule 1: no phrase -----------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    [
        "",
        "   ",
        ":",
        "Nama a b c d e f",  # seven tokens
        "Nama 2",  # a digit
        "Nama: Lengkap",  # a colon inside
        "12345",
    ],
)
def test_rule_1_a_phrase_that_cannot_be_a_label(phrase: str) -> None:
    assert phrase_kind(phrase) is None


def test_rule_1_a_trailing_colon_and_white_space_are_ignored() -> None:
    assert phrase_kind("  Nama \t Lengkap : ") == ("PERSON", "sure")
    assert phrase_kind("Nama Lengkap") == ("PERSON", "sure")
    assert phrase_kind("one two three four five six") is None  # six tokens, none a label
    assert phrase_kind("Full legal name of the") == ("PERSON", "sure")  # six tokens is allowed


# --- rule 2: a party or role phrase of the list -----------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    [
        "Bill to",
        "billed to",
        "Ship To",
        "Attn",
        "Attn.",
        "From",
        "To",
        "Cc",
        "Reply-To",
        "Dari",
        "Kepada",
        "Ditagihkan kepada",
        "U.P.",
        "Prepared by",
        "Dibuat oleh",
        "Yang bertanda tangan",
        "Hormat kami",
    ],
)
def test_rule_2_party_phrases_are_roles(phrase: str) -> None:
    assert phrase_kind(phrase) == ("PERSON", "role")


def test_rule_2_comes_before_the_number_rule() -> None:
    assert phrase_kind("Issued to") == ("PERSON", "role")
    assert phrase_kind("Issued number") is None


# --- rule 3: a number label -----------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    ["No. Referensi", "Order number", "Invoice No", "Customer ID", "Nomor Pelanggan", "Ref #"],
)
def test_rule_3_a_number_label_is_left_to_the_number_recognizers(phrase: str) -> None:
    assert phrase_kind(phrase) is None


# --- rule 4: birth -----------------------------------------------


@pytest.mark.parametrize(
    "phrase", ["Tempat Lahir", "Place of birth", "Birthday", "TTL", "DOB", "Tempat Kelahiran"]
)
def test_rule_4_birth_words(phrase: str) -> None:
    assert phrase_kind(phrase) == ("BIRTH", "sure")


# --- rule 5: a name head word -----------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    [
        "Name",
        "Nama",
        "Surname",
        "First name",
        "Nama Lengkap",
        "Nama sesuai KTP",
        "Nama Ibu Kandung",
        "Nama Orang Tua/Wali",
        "Nama Pemohon",
        "Cardholder name",
        "Mother's maiden name",
    ],
)
def test_rule_5_known_qualifiers_are_sure(phrase: str) -> None:
    assert phrase_kind(phrase) == ("PERSON", "sure")


@pytest.mark.parametrize(
    "phrase", ["Nama Julukan", "Nickname Name", "Nama Panggilan Singkat", "Name as shown"]
)
def test_rule_5_an_unknown_qualifier_is_open(phrase: str) -> None:
    assert phrase_kind(phrase) == ("PERSON", "open")


@pytest.mark.parametrize(
    "phrase",
    [
        "Nama Bank",
        "Nama Produk",
        "Company name",
        "File name",
        "Function name",
        "Nama Kegiatan",
        "Nama Sekolah",
        "Host name",
    ],
)
def test_rule_5_a_name_of_something_else_is_none(phrase: str) -> None:
    assert phrase_kind(phrase) is None


# --- rule 6: an address head word -----------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    ["Alamat", "Address", "Mailing address", "Alamat Domisili", "Alamat sesuai KTP", "Residence"],
)
def test_rule_6_address_labels_are_sure(phrase: str) -> None:
    assert phrase_kind(phrase) == ("ADDRESS", "sure")


@pytest.mark.parametrize(
    "phrase", ["IP address", "Email address", "Alamat Server", "Wallet address"]
)
def test_rule_6_a_technical_address_is_none(phrase: str) -> None:
    assert phrase_kind(phrase) is None


def test_rule_6_more_than_three_words_left_is_none() -> None:
    assert phrase_kind("Alamat tinggal tetap saya") == ("ADDRESS", "sure")
    assert phrase_kind("Alamat tinggal tetap saya kini") is None


# --- rule 7: a role noun -----------------------------------------------


@pytest.mark.parametrize(
    "phrase", ["Tenant", "Penerima", "Emergency contact", "Kontak darurat", "Pasien", "Next of kin"]
)
def test_rule_7_role_nouns(phrase: str) -> None:
    assert phrase_kind(phrase) == ("PERSON", "role")


# --- rule 8: nothing -----------------------------------------------


@pytest.mark.parametrize(
    "phrase", ["Subject", "Status", "Total", "Tanggal", "Note", "Jenis tabungan", "Dear customer"]
)
def test_rule_8_everything_else_is_none(phrase: str) -> None:
    assert phrase_kind(phrase) is None


# --- denied, org_like -----------------------------------------------


@pytest.mark.parametrize(
    "phrase", ["Nama Bank", "Company name", "File name", "IP address", "Email address"]
)
def test_a_label_that_names_something_else_is_denied(phrase: str) -> None:
    assert denied(phrase)


@pytest.mark.parametrize("phrase", ["Nama Lengkap", "Mailing address", "Penerima", "Subject", ""])
def test_an_ordinary_label_is_not_denied(phrase: str) -> None:
    assert not denied(phrase)


@pytest.mark.parametrize(
    "value", ["Northwind Traders Ltd", "Accounts Payable Team", "Seluruh Karyawan", "PT Maju"]
)
def test_org_like_values(value: str) -> None:
    assert org_like(value)


@pytest.mark.parametrize("value", ["Rudi Hartono", "Karen Whitlock", "", "Siti"])
def test_a_person_is_not_org_like(value: str) -> None:
    assert not org_like(value)


def test_importing_the_module_loads_neither_pymupdf_nor_torch() -> None:
    code = (
        "import sys; import analyze_document_axi.redact.fields; "
        "bad = [m for m in ('pymupdf', 'fitz', 'torch', 'transformers') if m in sys.modules]; "
        "sys.exit(1 if bad else 0)"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, check=False)  # noqa: S603
    assert result.returncode == 0, result.stderr.decode()
