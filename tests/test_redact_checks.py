"""Checksum and structure checks of the number recognizers (add-redaction, U2)."""

import pytest

from analyze_document_axi.redact.checks import digits_only, iban_ok, luhn_ok, nik_ok, npwp_ok


def test_luhn_accepts_a_public_test_card_and_rejects_a_changed_digit() -> None:
    assert luhn_ok("4111111111111111")
    assert not luhn_ok("4111111111111112")
    assert luhn_ok("5555555555554444")
    assert not luhn_ok("41111111x1111111")
    assert not luhn_ok("")


def test_iban_mod_97() -> None:
    assert iban_ok("GB82WEST12345698765432")
    assert iban_ok("GB82 WEST 1234 5698 7654 32")
    assert not iban_ok("GB82WEST12345698765433")
    assert not iban_ok("GB82WEST1234")  # too short
    assert not iban_ok("1234WEST12345698765432")  # no country code


def test_nik_structure() -> None:
    assert nik_ok("3273014509950003")  # day 45 = 5 plus 40 (a woman)
    assert nik_ok("3171011507880001")
    assert not nik_ok("9900001234567890")  # region 99
    assert not nik_ok("3273010113950003")  # month 13
    assert not nik_ok("3273013209950003")  # day 32
    assert not nik_ok("3273014509950000")  # sequence 0000
    assert not nik_ok("327301450995000")  # 15 digits
    assert not nik_ok("3273014509950003x")


@pytest.mark.parametrize(
    "value", ["012345674", "01.234.567.4-901.000", "012345674901000", "0012345674901000"]
)
def test_npwp_check_digit_passes(value: str) -> None:
    assert npwp_ok(value)


def test_npwp_check_digit_fails_for_a_changed_digit() -> None:
    assert not npwp_ok("012345675")
    assert not npwp_ok("0123")


def test_digits_only() -> None:
    assert digits_only("01.234-56 7") == "01234567"
