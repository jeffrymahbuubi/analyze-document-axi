"""The value matcher and the leak measure of `redact/leak.py` (add-redaction, design D6, D7, D10).

Invented values only.
"""

from analyze_document_axi.redact.leak import find, measure, normalize
from analyze_document_axi.redact.types import ENTITY_TYPES, EntityType

NIK = "3273014509950003"


def test_normalize_text_value_keeps_separators_and_folds_case() -> None:
    assert normalize("  Budi \t CONTOH ", "PERSON") == "budi contoh"
    assert normalize("Jl. Melati No. 12", "ADDRESS") == "jl. melati no. 12"


def test_normalize_code_value_drops_separators_and_spaces() -> None:
    assert normalize("3273 0145-0995.0003", "NIK") == NIK
    assert normalize("(021) 555-1234", "PHONE") == "0215551234"
    assert normalize("AB 1234/567", "ID") == "ab1234567"


def test_normalize_is_stable_for_every_type() -> None:
    for type in ENTITY_TYPES:
        once = normalize("\uff21b  1.2-3", type)  # full-width letter folds under NFKC
        assert normalize(once, type) == once


def test_name_found_across_case_and_spacing_but_not_inside_a_longer_word() -> None:
    assert find("TRANSFER KE BUDI  CONTOH", "Budi Contoh", "PERSON") == [(12, 24)]
    assert find("Budiman Contohan", "Budi Contoh", "PERSON") == []
    assert find("budi\ncontoh dan Budi Contoh", "Budi Contoh", "PERSON") == [(0, 11), (16, 27)]


def test_find_returns_offsets_into_the_original_text() -> None:
    text = "\uff34\uff2f Budi Contoh"  # full-width letters: folding must keep the offsets right
    ((start, end),) = find(text, "Budi Contoh", "PERSON")
    assert text[start:end] == "Budi Contoh"


def test_number_found_in_any_grouping() -> None:
    for text in (NIK, "3273 0145 0995 0003", "3273.0145.0995.0003", "NIK: 3273-0145-0995-0003."):
        assert len(find(text, NIK, "NIK")) == 1, text


def test_number_not_found_inside_a_longer_number_or_word() -> None:
    assert find("13273014509950003", NIK, "NIK") == []
    assert find("32730145099500031", NIK, "NIK") == []
    assert find("ref3273014509950003", NIK, "NIK") == []
    assert find("3273014509950003x", NIK, "NIK") == []


def test_number_search_spans_the_given_value_form_too() -> None:
    assert find("hubungi 0812-3456-7890 sekarang", "081234567890", "PHONE") == [(8, 22)]
    assert find("(021) 5551234", "021 555 1234", "PHONE") == [(1, 13)]


def test_email_found_with_its_dots() -> None:
    text = "kirim ke Budi.Contoh@Example.com hari ini"
    ((start, end),) = find(text, "budi.contoh@example.com", "EMAIL")
    assert text[start:end] == "Budi.Contoh@Example.com"


def test_empty_value_is_never_found() -> None:
    assert find("anything", "", "PERSON") == []
    assert find("anything", " . - ", "ACCOUNT") == []


def test_partial_leak_of_a_number() -> None:
    tail = measure(["telp 0995 0003"], [("NIK", NIK)])
    assert (tail.values, tail.complete, tail.partial) == (1, 0, 1)
    short = measure(["kode 0003"], [("NIK", NIK)])
    assert (short.values, short.complete, short.partial) == (1, 0, 0)


def test_complete_leak_is_not_also_counted_as_partial() -> None:
    result = measure(["NIK 3273 0145 0995 0003"], [("NIK", NIK)])
    assert (result.complete, result.partial) == (1, 0)


def test_number_fragment_may_stand_inside_a_longer_number() -> None:
    result = measure(["13273014509950003"], [("NIK", NIK)])
    assert (result.complete, result.partial) == (0, 1)


def test_fragment_length_grows_with_the_value() -> None:
    long_value = "1234567890123456789"  # 19 digits: a fragment needs 10 characters
    assert measure(["123456789"], [("CARD", long_value)]).partial == 0
    assert measure(["1234567890"], [("CARD", long_value)]).partial == 1
    short_value = "12345678"  # 8 digits: a fragment needs 6 characters
    assert measure(["12345"], [("ACCOUNT", short_value)]).partial == 0
    assert measure(["34 567"], [("ACCOUNT", short_value)]).partial == 0
    assert measure(["345 678"], [("ACCOUNT", short_value)]).partial == 1


def test_a_word_of_a_name_is_a_partial_leak_unless_it_is_public() -> None:
    alone = measure(["Pak Contoh datang"], [("PERSON", "Budi Contoh")])
    assert (alone.complete, alone.partial) == (0, 1)
    public = measure(["Pak Contoh datang"], [("PERSON", "Budi Contoh")], {"Contoh"})
    assert (public.complete, public.partial) == (0, 0)


def test_short_words_and_longer_words_are_no_partial_leak() -> None:
    assert measure(["Ibu Ani Budiman"], [("PERSON", "Ani Budi")]).partial == 0  # Ani < 4 letters
    assert measure(["Contohan"], [("PERSON", "Budi Contoh")]).partial == 0


def test_distinct_values_are_counted_once() -> None:
    values: list[tuple[EntityType, str]] = [
        ("PERSON", "Budi Contoh"),
        ("PERSON", "BUDI  CONTOH"),
        ("NIK", NIK),
        ("NIK", "3273 0145 0995 0003"),
    ]
    result = measure(["Budi Contoh"], values)
    assert (result.values, result.complete, result.partial) == (2, 1, 0)


def test_by_type_sums_to_the_totals() -> None:
    values: list[tuple[EntityType, str]] = [
        ("PERSON", "Budi Contoh"),
        ("PERSON", "Rina Teladan"),
        ("NIK", NIK),
        ("ACCOUNT", "1234567890"),
        ("EMAIL", "a.b@example.com"),
    ]
    texts = ["Budi Contoh", "Teladan", "kode 0995 0003", "no 1234567890"]
    result = measure(texts, values)
    assert result.by_type == {
        "PERSON": (2, 1, 1),
        "NIK": (1, 0, 1),
        "ACCOUNT": (1, 1, 0),
        "EMAIL": (1, 0, 0),
    }
    assert result.values == sum(row[0] for row in result.by_type.values()) == 5
    assert result.complete == sum(row[1] for row in result.by_type.values()) == 2
    assert result.partial == sum(row[2] for row in result.by_type.values()) == 2


def test_empty_list_of_values_gives_zeros() -> None:
    result = measure(["Budi Contoh"], [])
    assert (result.values, result.complete, result.partial, result.by_type) == (0, 0, 0, {})


def test_no_texts_give_no_leak() -> None:
    result = measure([], [("PERSON", "Budi Contoh")])
    assert (result.values, result.complete, result.partial) == (1, 0, 0)


def test_texts_are_searched_one_by_one() -> None:
    assert measure(["Budi", "Contoh"], [("PERSON", "Budi Contoh")]).complete == 0
    assert measure(["12345", "67890"], [("ACCOUNT", "1234567890")]).complete == 0
