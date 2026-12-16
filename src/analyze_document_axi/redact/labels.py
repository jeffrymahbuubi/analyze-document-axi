"""Recognizers that need a label: a value after its label, in a table column, after a title.

The label lists are those of the redaction spec. A label matches in any case, with or without
dots and colon (`NO. REKENING`, `no rek`, `No.Rekening:`). A value stands on the label's line,
except an address, which continues on up to 3 further lines of the block (design D11).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from analyze_document_axi.redact.checks import digits_only, luhn_ok, nik_ok, npwp_ok
from analyze_document_axi.redact.fields import phrase_kind
from analyze_document_axi.redact.patterns import EMAIL_RE, after_currency, is_amount_or_date
from analyze_document_axi.redact.types import EntityType, Span

SCORE_LABEL = 0.85
SCORE_CHECKED = 0.9
SCORE_WEAK = 0.6
_MAX_NAME = 60
_MAX_TITLED = 4
_MAX_CONTINUATION = 3
_MAX_LINE = 80

LOOSE = r"[ \t]*:?[ \t]*"  # a value may follow a label with or without a colon
_STRICT = r"(?:[ \t]*:[ \t]*|\t[ \t]*|[ ]{2,})"  # ... or only after a colon, a tab, two spaces


def _label_regex(label: str) -> str:
    """A regex for a label: dots optional, white space optional after a dot. A label that
    starts with `=` is a regex already."""
    if label.startswith("="):
        return label[1:]
    words = label.split()
    pieces = [re.escape(word.rstrip(".")) + r"\.?" for word in words]
    out = pieces[0]
    for word, piece in zip(words, pieces[1:], strict=False):
        out += (r"[ \t]*" if word.endswith(".") else r"[ \t]+") + piece
    return out


def _labels(labels: Sequence[str]) -> re.Pattern[str]:
    longest_first = sorted(labels, key=len, reverse=True)
    alternatives = "|".join(_label_regex(label) for label in longest_first)
    return re.compile(r"(?<![^\W_])(?:" + alternatives + r")(?![^\W_])", re.IGNORECASE)


NAME_STRONG = (
    "Atas Nama",
    "=a\\.n\\.?",
    "Kepada Yth",
    "Dear",
    "Pemilik Rekening",
    "Account Name",
    "Account Holder",
    "Customer Name",
)
NAME_WEAK = ("Nama", "Nasabah", "Name")
ADDRESS_LABELS = ("Alamat", "Address", "Domisili")
BIRTH_STRONG = (
    "Tempat/Tgl Lahir",
    "Tempat/Tanggal Lahir",
    "Tempat, Tgl Lahir",
    "Tempat, Tanggal Lahir",
    "Tanggal Lahir",
    "Tgl Lahir",
    "Date of Birth",
)
BIRTH_WEAK = ("TTL", "DOB")
ID_NOUN = (
    r"(?:nasabah|pelanggan|karyawan|pegawai|pekerja|anggota|peserta|pasien|mahasiswa|siswa|pelajar"
    r"|pemohon|polis|rekam[ \t]+medis|bpjs|sim|keanggotaan|kepegawaian|customer|client|employee"
    r"|staff|member(?:ship)?|participant|patient|student|applicant|policy|medical[ \t]+record"
    r"|driver(?:'s|s)?[ \t]+licen[sc]e|licen[sc]e|social[ \t]+security|national[ \t]+insurance"
    r"|insurance|subscriber|payroll|personnel|tenant|guest|passenger|loyalty|booking)"
)
LABELS: dict[EntityType, tuple[str, ...]] = {
    "NIK": (
        "NIK",
        "No. KTP",
        "Nomor KTP",
        "National ID",
        "KTP",
        "e-KTP",
        "Nomor Induk Kependudukan",
        "No. Identitas",
        "Nomor Identitas",
        "Identity No",
        "Identity Number",
        "ID Card No",
        "ID Card Number",
    ),
    "KK": ("No. KK", "Nomor KK"),
    "NIP": ("NIP", "Nomor Induk Pegawai"),
    "NPWP": (
        "NPWP",
        "Tax ID",
        "TIN",
        "Taxpayer ID",
        "Tax No",
        "Tax Number",
        "Nomor Pokok Wajib Pajak",
    ),
    "PASSPORT": ("Paspor", "Passport", "No. Paspor", "Nomor Paspor", "Passport No"),
    "ACCOUNT": (
        "No. Rekening",
        "Nomor Rekening",
        "No. Rek",
        "Rekening",
        "Account No",
        "Account Number",
        "A/C",
        "Virtual Account",
        "No. VA",
        "Nomor VA",
        "No. Akun",
        "Nomor Akun",
        "Acct No",
        "Acct Number",
        "Acc No",
        "Bank Account",
    ),
    "CARD": (
        "No. Kartu",
        "Nomor Kartu",
        "Card No",
        "Card Number",
        "Kartu Kredit",
        "Kartu Debit",
        "Credit Card",
        "Debit Card",
    ),
    "ID": (
        "CIF",
        "No. Nasabah",
        "Nomor Nasabah",
        "Customer No",
        "Customer Number",
        "Customer ID",
        "No. Pelanggan",
        "Nomor Pelanggan",
        "Member No",
        "Member ID",
        "No. Polis",
        "Nomor Polis",
        rf"=(?:no\.?|nomor|number|id)[ \t]*(?:induk[ \t]+)?{ID_NOUN}",
        rf"={ID_NOUN}[ \t]+(?:id|no\.?|number|nomor|code|kode|#)",
        r"=(?:NIM|NIS|NISN|NRP|NIDN|NUPTK|MRN|SSN)",
    ),
    "PHONE": (
        "Telp",
        "Telepon",
        "Tel",
        "Phone",
        "HP",
        "WA",
        "WhatsApp",
        "Mobile",
        "Fax",
        "Handphone",
        "Ponsel",
        "Telephone",
        "Cell",
        "Cellphone",
        "Contact No",
        "Contact Number",
        "No. Kontak",
    ),
    "EMAIL": ("Email", "E-mail", "Surel"),
}
MONEY_HEADER = re.compile(
    r"(?<![^\W_])(?:debit|kredit|credit|saldo|balance|jumlah|amount|nominal|nilai)(?![^\W_])",
    re.IGNORECASE,
)

_NAME_STRONG_RE = _labels(NAME_STRONG)
_NAME_WEAK_RE = _labels(NAME_WEAK)
_ADDRESS_RE = _labels(ADDRESS_LABELS)
_BIRTH_STRONG_RE = _labels(BIRTH_STRONG)
_BIRTH_WEAK_RE = _labels(BIRTH_WEAK)
_LABEL_RES: dict[EntityType, re.Pattern[str]] = {
    kind: _labels(words) for kind, words in LABELS.items()
}
_NUMBER_NAME_BEFORE = re.compile(r"(?:no|nomor)\.?[ \t]*$", re.IGNORECASE)
_STRICT_AFTER = re.compile(_STRICT)
_LABEL_LINE = re.compile(r"[ \t]*[^\W\d_][\w ./()'\-]{0,40}:")  # `Telepon: ...` starts a new field
_ALL_LABELS = _labels(
    [word for words in LABELS.values() for word in words]
    + [*NAME_STRONG, *NAME_WEAK, *BIRTH_STRONG, *ADDRESS_LABELS]
)

_POS = r"[\d*xX]"  # a digit or a mask character
NUM_WORD = r"(?:(?:no\.?|nomor|number|num\.?|#)[ \t]*:?[ \t]*)?"  # between a label and its number
NUMBER = rf"{_POS}+(?:[ .\-]{_POS}+)*(?!\w|[.,]\d)"
_IDENT = r"[A-Za-z0-9*]+(?:[\-/][A-Za-z0-9*]+)*(?!\w)"
_PHONE = r"\+?(?:\(\d{1,5}\)[ .\-]?)?\d+(?:[ .\-]\d+)*(?!\w|[.,]\d)"
_PASSPORT = r"(?:[A-Za-z]{1,2}\d{6,8}|\d{8,9})(?!\w)"
_LETTER = r"[^\W\d_]"
_WORD = rf"{_LETTER}(?:{_LETTER}|['\u2019.\-])*"
NAME = rf"{_WORD}(?: {_WORD}){{0,5}}(?!\w)"
CAP_WORD = rf"[A-Z\u00c0-\u00de](?:{_LETTER}|['\u2019.\-])*"
_CAP_NAME = rf"{CAP_WORD}(?: {CAP_WORD}){{0,3}}(?!\w)"
_FILLER_WORDS = r"(?:[^\W\d_]+[ \t]+){0,2}"  # a bank name between an account label and its number
_TITLE = re.compile(
    r"(?<![^\W_])(?:Bapak|BAPAK|Ibu|IBU|Bpk|BPK|Sdr|SDR|Mr|MR|Mrs|MRS|Ms|MS)\.?[ \t]+"
    rf"(?P<v>{_CAP_NAME})"
)
TITLE_WORD = re.compile(r"(?:bapak|ibu|bpk|sdr|mr|mrs|ms)\.?", re.IGNORECASE)
_STREET = re.compile(
    r"(?m)^[ \t]*(?P<v>(?:Jl|JL|Jalan|JALAN|Gg|GG|Gang|GANG)\.?[ \t]*[A-Z0-9][^\n]*)"
)
_ORG_HEADER = re.compile(
    r"(?<![^\W_])(?:bank|merchant|toko|perusahaan|company|store|cabang|branch|produk|product"
    r"|barang|item)(?![^\W_])",
    re.IGNORECASE,
)
NOT_NAMES = frozenset({"yth", "sir", "sirs", "madam", "customer", "client", "all", "team", "anda"})

# type -> (shortest and longest count of digits and mask characters, fewest digits)
_SIZES: dict[EntityType, tuple[int, int, int]] = {
    "NIK": (14, 18, 6),
    "KK": (14, 18, 6),
    "NIP": (16, 20, 8),
    "NPWP": (14, 17, 6),
    "CARD": (12, 19, 4),
    "ACCOUNT": (5, 20, 3),
}


@dataclass(frozen=True)
class LineValue:
    start: int
    end: int
    text: str


def find_labelled(text: str) -> list[Span]:
    """Every value of `text` that stands after its label, or after a title."""
    spans = _numbers_after_labels(text)
    spans.extend(_names(text))
    spans.extend(_addresses(text))
    spans.extend(_births(text))
    spans.extend(_streets(text))
    return spans


def column_kind(header: str) -> EntityType | None:
    """The entity type a column header names, or None (also None for a money column)."""
    if not header.strip() or MONEY_HEADER.search(header):
        return None
    org = _ORG_HEADER.search(header) is not None
    best: tuple[int, int, EntityType] | None = None
    patterns: list[tuple[EntityType, re.Pattern[str]]] = list(_LABEL_RES.items())
    if not org:
        patterns.append(("PERSON", _labels((*NAME_STRONG, *NAME_WEAK, "Nama Rekening"))))
    patterns.append(("ADDRESS", _ADDRESS_RE))
    patterns.append(("BIRTH", _labels((*BIRTH_STRONG, *BIRTH_WEAK))))
    for kind, regex in patterns:
        for found in regex.finditer(header):
            key = (found.end() - found.start(), -found.start())
            if best is None or key > (best[0], best[1]):
                best = (key[0], key[1], kind)
    if best is not None:
        return best[2]
    phrase = phrase_kind(header)
    return phrase[0] if phrase is not None and phrase[1] in ("sure", "role") else None


def label_only(text: str) -> bool:
    """Whether a line holds nothing but labels, with separators (`Nama / Name`, `No. Rekening:`)."""
    rest = _ALL_LABELS.sub(" ", text)
    if _ALL_LABELS.search(text) is not None and not any(c.isalnum() for c in rest):
        return True
    parts = text.strip().removesuffix(":").split(" / ")
    kinds = [phrase_kind(part) for part in parts]
    return all(kind is not None and kind[1] in ("sure", "role") for kind in kinds)


def cell_span(text: str, kind: EntityType) -> Span | None:
    """The span of a body cell of a column named `kind`, when the cell has a fitting shape."""
    body = text.strip()
    if not body:
        return None
    start = text.index(body)
    if not _cell_fits(kind, body) or (
        kind in ("ACCOUNT", "CARD", "ID", "PHONE") and is_amount_or_date(body)
    ):
        return None
    return Span(start, start + len(body), kind, SCORE_LABEL, "rules")


def _cell_fits(kind: EntityType, body: str) -> bool:
    """Whether a whole cell has the shape of `kind`."""
    if kind in ("PERSON", "ADDRESS"):
        return sum(c.isalpha() for c in body) >= 3
    if kind == "BIRTH":
        return any(c.isalnum() for c in body)
    if kind == "EMAIL":
        return EMAIL_RE.fullmatch(body) is not None
    shape = {"ID": _IDENT, "PHONE": _PHONE, "PASSPORT": _PASSPORT}.get(kind, NUMBER)
    return re.fullmatch(shape, body) is not None and _value_fits(kind, body)


def _value_fits(kind: EntityType, value: str) -> bool:
    """Whether a value found after a label or in a column has the size of its type."""
    if kind == "ID":
        return 4 <= len(value) <= 24 and any(c.isdigit() for c in value)
    if kind == "PHONE":
        return 7 <= len(digits_only(value)) <= 15
    if kind in _SIZES:
        low, high, fewest = _SIZES[kind]
        positions = sum(c.isdigit() or c in "*xX" for c in value)
        return low <= positions <= high and sum(c.isdigit() for c in value) >= fewest
    return True


def _numbers_after_labels(text: str) -> list[Span]:
    spans: list[Span] = []
    for kind, label in _LABEL_RES.items():
        if kind == "EMAIL":
            continue
        filler = _FILLER_WORDS if kind == "ACCOUNT" else ""
        shape = {"ID": _IDENT, "PHONE": _PHONE, "PASSPORT": _PASSPORT}.get(kind, NUMBER)
        after = re.compile(LOOSE + NUM_WORD + filler + f"(?P<v>{shape})", re.IGNORECASE)
        for found in label.finditer(text):
            value = after.match(text, found.end())
            if value is None:
                continue
            span = number_span(text, kind, value.start("v"), value.group("v"))
            if span is not None:
                spans.append(span)
    return spans


def number_span(text: str, kind: EntityType, start: int, value: str) -> Span | None:
    digits = digits_only(value)
    if not _value_fits(kind, value):
        return None
    if kind in ("ACCOUNT", "CARD", "ID", "PHONE") and (
        is_amount_or_date(value) or after_currency(text, start)
    ):
        return None
    score = SCORE_LABEL
    if (
        (kind == "CARD" and luhn_ok(digits))
        or (kind == "NIK" and nik_ok(digits))
        or (kind == "NPWP" and npwp_ok(digits))
    ):
        score = SCORE_CHECKED
    return Span(start, start + len(value), kind, score, "rules")


def _names(text: str) -> list[Span]:
    spans: list[Span] = []
    for regex, sep, strict in ((_NAME_STRONG_RE, LOOSE, False), (_NAME_WEAK_RE, _STRICT, True)):
        after = re.compile(sep + f"(?P<v>{NAME})")
        for found in regex.finditer(text):
            if _NUMBER_NAME_BEFORE.search(text[: found.start()]):
                continue  # `No. Nasabah` names an identifier, not a person
            value = after.match(text, found.end())
            if value is None:
                continue
            marked = strict or ":" in text[found.end() : value.start("v")]
            span = name_span(value.start("v"), value.group("v"), marked)
            if span is not None:
                spans.append(span)
    for found in _TITLE.finditer(text):
        span = name_span(found.start("v"), found.group("v"), False, SCORE_WEAK, titled=True)
        if span is not None:
            spans.append(span)
    return spans


def name_span(
    start: int, value: str, marked: bool, score: float = SCORE_LABEL, *, titled: bool = False
) -> Span | None:
    """A name span from the words after a label or a title, without a leading title."""
    words = value[:_MAX_NAME].rstrip().split(" ")
    while words and TITLE_WORD.fullmatch(words[0]):
        start += len(words[0]) + 1
        words = words[1:]
    if titled or not marked:  # no colon to trust: only the leading capitalised words are a name
        run = 0
        while run < len(words) and words[run][0].isupper():
            run += 1
        words = words[: min(run, _MAX_TITLED if titled else run)]
    value = " ".join(words)
    value = value.rstrip(".-'\u2019") if len(value) > 2 else value
    if not any(c.isalpha() for c in value) or words[0].rstrip(".,").casefold() in NOT_NAMES:
        return None
    return Span(start, start + len(value), "PERSON", score, "rules")


def line_value(text: str, start: int) -> LineValue | None:
    """The rest of the line from `start`, up to a tab or two spaces, without trailing blanks."""
    end = text.find("\n", start)
    line = text[start : len(text) if end < 0 else end]
    line = re.split(r"\t|[ ]{2,}", line, maxsplit=1)[0].rstrip()
    return LineValue(start, start + len(line), line) if line else None


def _addresses(text: str) -> list[Span]:
    """An address label's rest of line, then up to 3 lines of the block until another label."""
    spans: list[Span] = []
    for found in _ADDRESS_RE.finditer(text):
        sep = _STRICT_AFTER.match(text, found.end())
        if sep is None:
            continue
        span = address_at(text, sep.end())
        if span is not None:
            spans.append(span)
    return spans


def address_at(text: str, position: int) -> Span | None:
    """The address that starts at `position`: the rest of its line, then up to 3 lines of the
    block until another label."""
    parts: list[tuple[int, int]] = []
    for number, line in enumerate(text[position:].split("\n")):
        if number and (
            number > _MAX_CONTINUATION
            or not line.strip()
            or len(line) > _MAX_LINE
            or _LABEL_LINE.match(line)
            or _starts_with_label(line)
        ):
            break
        body = line.strip()
        if body:
            lead = len(line) - len(line.lstrip())
            parts.append((position + lead, position + lead + len(body)))
        position += len(line) + 1
    if not parts:
        return None
    return Span(parts[0][0], parts[-1][1], "ADDRESS", SCORE_LABEL, "rules")


def _starts_with_label(line: str) -> bool:
    found = _ALL_LABELS.match(line.lstrip())
    return found is not None


def _births(text: str) -> list[Span]:
    spans: list[Span] = []
    for regex, sep in ((_BIRTH_STRONG_RE, LOOSE), (_BIRTH_WEAK_RE, _STRICT)):
        after = re.compile(sep)
        for found in regex.finditer(text):
            gap = after.match(text, found.end())
            value = line_value(text, found.end() if gap is None else gap.end())
            if value is not None and len(value.text) >= 3:
                spans.append(Span(value.start, value.end, "BIRTH", SCORE_LABEL, "rules"))
    return spans


def _streets(text: str) -> list[Span]:
    spans: list[Span] = []
    for found in _STREET.finditer(text):
        value = found.group("v").rstrip()
        spans.append(
            Span(found.start("v"), found.start("v") + len(value), "ADDRESS", SCORE_WEAK, "rules")
        )
    return spans
