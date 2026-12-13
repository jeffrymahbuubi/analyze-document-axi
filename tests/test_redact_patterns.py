"""Recognizers that need no label (add-redaction, U2): one test per spec scenario."""

import pytest

from analyze_document_axi.redact.patterns import (
    after_currency,
    find_patterns,
    is_amount_or_date,
)
from analyze_document_axi.redact.types import MIN_SCORE


def found(text: str) -> list[tuple[str, str]]:
    """(type, value) of every span of at least `MIN_SCORE`."""
    return [(s.type, text[s.start : s.end]) for s in find_patterns(text) if s.score >= MIN_SCORE]


def test_card_number_in_groups() -> None:
    assert found("Kartu 4111 1111 1111 1111 aktif") == [("CARD", "4111 1111 1111 1111")]
    assert found("4111-1111-1111-1111") == [("CARD", "4111-1111-1111-1111")]
    assert found("4111111111111111") == [("CARD", "4111111111111111")]


def test_card_that_fails_luhn_is_not_a_card() -> None:
    assert found("4000 1234 5678 9011") == [("ACCOUNT", "4000 1234 5678 9011")]  # groups of four
    assert found("0000 0000 0000 0000") == []


def test_masked_card_number() -> None:
    assert found("4111 **** **** 1111") == [("CARD", "4111 **** **** 1111")]


def test_sixteen_digits_that_are_no_nik() -> None:
    assert found("reference 9900001234567890") == []
    assert found("3273010113950001") == []  # month 13


def test_nik_of_a_woman() -> None:
    assert found("3273014509950003") == [("NIK", "3273014509950003")]
    assert found("NIK 3273 0145 0995 0003 ok") == [("NIK", "3273 0145 0995 0003")]
    assert found("3273.0145.0995.0003") == [("NIK", "3273.0145.0995.0003")]


def test_bare_nik_scores_below_a_labelled_one() -> None:
    (span,) = find_patterns("3273014509950003")
    assert span.score == pytest.approx(0.6)
    assert span.detector == "rules"


def test_punctuated_npwp() -> None:
    assert found("NPWP 01.234.567.4-901.000.") == [("NPWP", "01.234.567.4-901.000")]
    assert found("01.234.567.4-901.000") == [("NPWP", "01.234.567.4-901.000")]


def test_iban_with_a_valid_check() -> None:
    assert found("IBAN GB82WEST12345698765432.") == [("IBAN", "GB82WEST12345698765432")]
    assert found("GB82 WEST 1234 5698 7654 32 is it") == [("IBAN", "GB82 WEST 1234 5698 7654 32")]
    assert found("GB82WEST12345698765433") == []


def test_iban_followed_by_capital_words_keeps_the_words() -> None:
    assert found("GB82WEST12345698765432 AND MORE") == [("IBAN", "GB82WEST12345698765432")]


@pytest.mark.parametrize(
    "text", ["0812-3456-7890", "081234567890", "+62 813 5550 1234", "6281234567890"]
)
def test_mobile_number(text: str) -> None:
    assert found(f"HP {text}.") == [("PHONE", text)]


def test_international_number_with_a_plus() -> None:
    assert found("call +44 20 7946 0958 now") == [("PHONE", "+44 20 7946 0958")]


def test_landline_without_a_label_is_not_found() -> None:
    assert found("(021) 5551234") == []
    assert found("021 5551234") == []


def test_email_address() -> None:
    assert found("mail budi.contoh@example.com.") == [("EMAIL", "budi.contoh@example.com")]
    assert found("a+tag@mail.example.co.id,") == [("EMAIL", "a+tag@mail.example.co.id")]
    assert find_patterns("budi.contoh@example.com")[0].score == pytest.approx(0.95)
    assert found("not an @ address") == []


@pytest.mark.parametrize(
    "text",
    [
        "1.250.000,00",
        "Rp 12.500.000",
        "Rp 1250000000",
        "USD 1,250.00",
        "05/12/2026",
        "01-10 Desember 2026",
        "01-31 December 2026",
        "2026-12-13",
        "12.50",
        "3,200.00",
        "1250000000",
        "0,00",
    ],
)
def test_amounts_and_dates_give_no_span(text: str) -> None:
    assert found(text) == []


def test_amount_and_date_shapes() -> None:
    for token in ["1.250.000,00", "12.500.000", "3,200.00", "0,00", "05/12/2026", "2026-12-13"]:
        assert is_amount_or_date(token), token
    for token in ["01.234.567.4-901.000", "0812-3456-7890", "3273 0145 0995 0003"]:
        assert not is_amount_or_date(token), token


def test_currency_before_a_position() -> None:
    assert after_currency("Rp 500", 3)
    assert after_currency("saldo IDR500", 9)
    assert after_currency("$ 5", 2)
    assert not after_currency("ke 500", 3)


def test_a_number_inside_a_reference_is_not_a_candidate() -> None:
    assert found("REF-0812345678") == []
    assert found("ID12345678901234567") == []


def test_two_values_in_one_line() -> None:
    text = "HP 0812-3456-7890 mail a@example.com kartu 4111 1111 1111 1111"
    assert found(text) == [
        ("EMAIL", "a@example.com"),
        ("PHONE", "0812-3456-7890"),
        ("CARD", "4111 1111 1111 1111"),
    ]


# --- numbers printed in groups of four (rule R2) ------------------------------------------------


def test_grouped_account_number_without_a_label() -> None:
    assert found("Tabungan Contoh - 1234 5678 9012") == [("ACCOUNT", "1234 5678 9012")]
    assert found("rek 1234 5678 90") == [("ACCOUNT", "1234 5678 90")]  # 10 digits, last group of 2
    assert found("1234 5678 9012 3456") == [("ACCOUNT", "1234 5678 9012 3456")]  # 16 digits


def test_grouped_number_that_is_too_short_or_too_long_is_not_found() -> None:
    assert found("1234 5678 9") == []  # 9 digits
    assert found("1234 5678") == []


def test_grouped_luhn_valid_card_stays_a_card() -> None:
    assert found("Kartu 4111 1111 1111 1111") == [("CARD", "4111 1111 1111 1111")]


def test_grouped_mobile_number_stays_a_phone() -> None:
    assert found("HP 0812 3456 7890") == [("PHONE", "0812 3456 7890")]


def test_grouped_identity_number_stays_a_nik() -> None:
    assert found("3273 0145 0995 0003") == [("NIK", "3273 0145 0995 0003")]


def test_other_groupings_give_nothing() -> None:
    assert found("saldo 1 234 567 890") == []
    assert found("1234.5678.9012") == []
    assert found("1234  5678  9012") == []  # not single spaces
    assert found("tanggal 2026 12 05 pukul 1234") == []
    assert found("Rp 1234 5678 9012") == []  # after a currency
    assert found("2024 2025 2026") == []  # a row of years
    assert found("1111 1111 1111") == []  # one digit only


def test_a_grouped_number_inside_a_longer_number_or_word_is_not_found() -> None:
    assert found("ref A1234 5678 9012") == []
    assert found("1234 5678 9012,50") == []
