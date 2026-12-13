"""Checksums and structure checks of the number recognizers (standard library only).

A number that passes its check is found without a label; one that fails is found only after a
label for its type (design D11, D13).
"""

import re

_NON_DIGITS = re.compile(r"\D")


def digits_only(value: str) -> str:
    """The decimal digits of `value`, in order."""
    return _NON_DIGITS.sub("", value)


def luhn_ok(digits: str) -> bool:
    """The Luhn check of a card number written as digits."""
    if not digits.isdigit():
        return False
    total = 0
    for place, char in enumerate(reversed(digits)):
        n = int(char) * (2 if place % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def iban_ok(value: str) -> bool:
    """The mod-97 check of an IBAN; spaces are ignored."""
    compact = value.replace(" ", "").upper()
    if not 15 <= len(compact) <= 34 or not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", compact):
        return False
    moved = compact[4:] + compact[:4]
    number = "".join(str(int(char, 36)) for char in moved)
    return int(number) % 97 == 1


def nik_ok(digits: str) -> bool:
    """The structure of an Indonesian NIK: region 11-97, day 01-31 or 41-71 (women add 40),
    month 01-12 and a sequence other than 0000."""
    if len(digits) != 16 or not digits.isdigit():
        return False
    day = int(digits[6:8])
    return (
        11 <= int(digits[0:2]) <= 97
        and (1 <= day <= 31 or 41 <= day <= 71)
        and 1 <= int(digits[8:10]) <= 12
        and digits[12:] != "0000"
    )


def npwp_ok(digits: str) -> bool:
    """The ninth-digit check of an NPWP: a Luhn check over its first nine digits (ASSUMED, D13).

    A 16-digit NPWP that starts with 0 is checked without that leading zero.
    """
    digits = digits_only(digits)
    if len(digits) == 16 and digits.startswith("0"):
        digits = digits[1:]
    return len(digits) >= 9 and luhn_ok(digits[:9])
