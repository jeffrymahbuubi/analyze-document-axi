"""Label gaps, round 2 (fix-redaction-label-gaps-2, U3): a mobile number of 11 digits from `07`
or `09`, and a name that comes back alone in a greeting or a sign-off.

All values are invented. Lines run through `RulesDetector().detect` as block units.
"""

import pytest

from analyze_document_axi.redact.known_names import known_names
from analyze_document_axi.redact.patterns import classify, find_patterns
from analyze_document_axi.redact.rules import RulesDetector, detect_unit
from analyze_document_axi.redact.types import MIN_SCORE, Span, Unit

TAB = "\t"
FROM = "From: Olivia Hartmann <o@example.com>"


def block(text: str, index: int = 0) -> Unit:
    return Unit("block", index, -1, text)


def found(text: str) -> list[tuple[str, str]]:
    """(type, value) of every span of at least `MIN_SCORE` of one block unit."""
    spans = RulesDetector().detect([block(text)])[0]
    return [(s.type, text[s.start : s.end]) for s in spans if s.score >= MIN_SCORE]


def persons(units: list[Unit]) -> list[list[str]]:
    """Per unit the values of its PERSON spans."""
    return [
        [u.text[s.start : s.end] for s in spans if s.type == "PERSON" and s.score >= MIN_SCORE]
        for u, spans in zip(units, RulesDetector().detect(units), strict=True)
    ]


# ---- the mobile shape ----------------------------------------------------------------------

MOBILE = [
    ("We will text 07700 900518 to confirm.", "07700 900518"),
    ("Her mobile is 07911 123456.", "07911 123456"),
    ("Reach 09123456789 now", "09123456789"),
    ("07700900518", "07700900518"),
]


@pytest.mark.parametrize(("text", "value"), MOBILE)
def test_mobile_of_eleven_digits(text: str, value: str) -> None:
    assert found(text) == [("PHONE", value)]


@pytest.mark.parametrize("token", ["07700 900518", "07700900518", "09123456789", "07-700-900518"])
def test_classify_trunk_mobile(token: str) -> None:
    hit = classify(token)
    assert hit is not None
    assert hit[0] == "PHONE"
    assert hit[1] >= MIN_SCORE


@pytest.mark.parametrize("token", ["0764526413", "0712345678", "0750000000", "0-596-00712-4"])
def test_classify_ten_digits_is_no_phone(token: str) -> None:
    assert classify(token) is None


def test_trunk_mobile_needs_three_distinct_digits() -> None:
    assert classify("07700000000") is None
    assert classify("07070707070") is None
    assert classify("07700000001") is not None


@pytest.mark.parametrize(
    "text",
    [
        "ISBN 0764526413",
        "ISBN 0-596-00712-4",
        "Version 0.7.1234567",
        "Order 0712345678 shipped",
        "We account for 0750000000 units.",
        "The text 12345678 appears twice.",
        "Call 2 of 10 was dropped.",
        "Dial 0 for an operator.",
        "Reached 12000000 users",
        "Tel Aviv 1234567 is a code",
    ],
)
def test_negative_lines_give_no_span(text: str) -> None:
    assert found(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "ISBN 0-8493-1234-5",
        "ISBN-10: 0849312345",
        "ISBN 0849312345",
        "isbn 0-8493-1234-5",
        "e-ISBN 0-8493-1234-5",
        "ISBN-13: 978-0-8493-1234-1",
        "Printed in 2026. ISBN 0-8493-1234-5 (paperback)",
    ],
)
def test_a_number_after_isbn_is_no_value(text: str) -> None:
    assert found(text) == []


def test_a_phone_number_beside_an_isbn_is_still_found() -> None:
    text = "ISBN 0-8493-1234-5, call 0812-3456-7890"
    assert found(text) == [("PHONE", "0812-3456-7890")]


def test_binary_row_is_replaced_as_before() -> None:
    assert found("Binary 0101 1100 0011 is shown.") == [("ACCOUNT", "0101 1100 0011")]


def test_organisation_number_after_a_phone_word_is_accepted() -> None:
    assert found("Call 1500123 for help.") == [("PHONE", "1500123")]


def test_find_patterns_marks_the_number_only() -> None:
    text = "We will text 07700 900518 to confirm."
    spans = find_patterns(text)
    assert [(s.type, text[s.start : s.end]) for s in spans] == [("PHONE", "07700 900518")]


# ---- known names ---------------------------------------------------------------------------


def test_first_name_in_a_greeting() -> None:
    units = [block(FROM), block("Hi Olivia,", 1)]
    assert persons(units) == [["Olivia Hartmann"], ["Olivia"]]


def test_first_name_after_a_closing_on_the_same_line() -> None:
    units = [block(FROM), block("Thanks, Olivia", 1)]
    assert persons(units)[1] == ["Olivia"]
    spans = RulesDetector().detect(units)[1]
    assert [(s.type, s.detector) for s in spans] == [("PERSON", "rules")]
    assert units[1].text[spans[0].start : spans[0].end] == "Olivia"


def test_name_alone_after_a_closing_line_in_the_next_block() -> None:
    units = [block(FROM), block("Regards,", 1), block("Olivia", 2)]
    assert persons(units) == [["Olivia Hartmann"], [], ["Olivia"]]


def test_last_name_after_salam_on_the_next_line() -> None:
    units = [block(FROM), block("Salam,\nHartmann", 1)]
    assert persons(units)[1] == ["Hartmann"]


def test_name_in_a_second_line_of_one_block() -> None:
    units = [block(FROM), block("See you soon.\nCheers,\nOlivia", 1)]
    assert persons(units)[1] == ["Olivia"]


def test_two_words_of_the_name_in_a_greeting() -> None:
    units = [block(FROM), block("Dear Olivia Hartmann,", 1)]
    assert persons(units)[1] == ["Olivia Hartmann"]


def test_greeting_with_an_indonesian_title() -> None:
    units = [block("Nama: Dewi Teladan"), block("Yth. Ibu Dewi,", 1)]
    assert persons(units)[1] == ["Dewi"]


def test_another_first_name_is_kept() -> None:
    units = [block(FROM), block("Thanks, Mark", 1)]
    assert persons(units)[1] == []


def test_a_word_that_is_no_found_name_is_kept() -> None:
    units = [block(FROM), block("Best regards,", 1), block("Marketing", 2)]
    assert persons(units) == [["Olivia Hartmann"], [], []]


@pytest.mark.parametrize("text", ["Hi World,", "Dear Customer,", "Thanks, Team"])
def test_greeting_to_no_name_is_kept(text: str) -> None:
    assert found(text) == []
    units = [block(FROM), block(text, 1)]
    assert persons(units)[1] == []


def test_a_single_word_person_proves_nothing() -> None:
    units = [block("First name: Olivia"), block("Thanks, Olivia", 1)]
    assert persons(units)[1] == []


def test_name_inside_a_longer_sentence_is_kept() -> None:
    units = [
        block(FROM),
        block("Hi Olivia, how are you today?", 1),
        block("Thanks, Olivia for the file", 2),
        block("I told Olivia", 3),
        block("Regards, Olivia and the team", 4),
    ]
    assert persons(units) == [["Olivia Hartmann"], [], [], [], []]


def test_a_line_of_a_name_without_a_closing_before_is_kept() -> None:
    units = [block(FROM), block("Olivia", 1), block("Notes\nOlivia", 2)]
    assert persons(units) == [["Olivia Hartmann"], [], []]


def test_closing_flag_carries_over_to_the_next_block() -> None:
    units = [block(FROM), block("Thanks for everything.\nBest wishes,", 1), block("Hartmann", 2)]
    assert persons(units)[2] == ["Hartmann"]


def test_closing_flag_is_reset_by_a_line_that_is_no_closing() -> None:
    units = [block(FROM), block("Regards,\nsee attached", 1), block("Olivia", 2)]
    assert persons(units)[2] == []


def test_closing_flag_is_reset_by_a_unit_that_is_no_block() -> None:
    cell = Unit("cell", 1, 0, "x", "Notes")
    section = Unit("section", 0, -1, "Intro")
    for between in (cell, section):
        units = [block(FROM), block("Regards,", 1), between, block("Olivia", 3)]
        assert persons(units)[3] == [], between.kind


def test_closing_flag_is_used_by_one_name_line_only() -> None:
    units = [block(FROM), block("Regards,", 1), block("Olivia\nHartmann", 2)]
    assert persons(units)[2] == ["Olivia"]


def test_name_line_needs_the_whole_line() -> None:
    units = [block(FROM), block("Regards,", 1), block("Olivia from the office", 2)]
    assert persons(units)[2] == []


def test_document_without_a_found_person_is_unchanged() -> None:
    units = [
        block("Hi Olivia,"),
        block("Regards,", 1),
        block("Olivia", 2),
        Unit("cell", 3, 0, "Thanks, Olivia", "Notes"),
        block("Call 0812-3456-7890 today", 4),
    ]
    assert RulesDetector().detect(units) == [detect_unit(u) for u in units]
    assert known_names(units, [[] for _ in units]) == [[] for _ in units]


def test_known_names_alone_returns_one_list_per_unit() -> None:
    units = [block(FROM), block("Thanks, Olivia", 1)]
    found_spans = [detect_unit(u) for u in units]
    more = known_names(units, found_spans)
    assert [len(m) for m in more] == [0, 1]
    assert more[1][0].type == "PERSON"
    assert more[1][0].detector == "rules"


def test_short_title_and_low_score_parts_are_ignored() -> None:
    units = [block("Mr. Olivia Hartmann"), block("Thanks, Mr", 1), block("Thanks, Olivia", 2)]
    weak = [[Span(0, 19, "PERSON", 0.4, "model")], [], []]
    assert known_names(units, weak) == [[], [], []]
    strong = [[Span(0, 19, "PERSON", 0.85, "model")], [], []]
    more = known_names(units, strong)
    assert more[1] == []
    assert [(s.start, s.end) for s in more[2]] == [(8, 14)]


def test_part_of_two_letters_is_not_a_part() -> None:
    units = [block("Name: Al Hartmann"), block("Thanks, Al", 1)]
    assert persons(units)[1] == []


def test_name_with_a_trailing_dot_is_cut_to_the_word() -> None:
    units = [block(FROM), block("Cheers, Olivia.", 1)]
    spans = RulesDetector().detect(units)[1]
    assert [units[1].text[s.start : s.end] for s in spans] == ["Olivia"]
