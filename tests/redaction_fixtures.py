"""Invented documents with known sensitive values, for the redaction tests (add-redaction, U1).

Four documents (two bank statements, two letters; Indonesian and English). Each `Gold` is one
sensitive value with the text run that holds it; `labelled` says whether a rule can find it by its
label, a title, a table column, a checksum or a pattern. `keep` lists strings the redaction must
leave in place. Every name, number, address and account is invented: the card numbers are public
test numbers, the NIKs have a valid structure and belong to nobody, the NPWPs pass their check
digit. `Gold.page` is 1-based, like `Block.page`.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pymupdf

from analyze_document_axi.redact.types import EntityType
from helpers import STATEMENT_SIZE, STATEMENT_TRANSACTION_X, Text, make_pdf

LETTER_SIZE = (432.0, 648.0)  # the default page of `make_pdf`
_FIXED_DATE = "D:20260101000000Z"  # keeps the extras of `fixture_pdf` byte-identical

Mark = tuple[EntityType, str, bool]  # type, value, labelled


@dataclass(frozen=True)
class Gold:
    """One sensitive value and the text run that holds it (a line, an address block or a cell)."""

    type: EntityType
    value: str
    page: int
    labelled: bool  # a rule can find it (label, title, column, checksum, pattern)
    run: str  # the text run that holds it
    context: str = ""  # column header when the run is a table cell


@dataclass(frozen=True)
class Fixture:
    name: str
    lang: Literal["id", "en"]
    kind: Literal["statement", "letter"]
    pages: list[list[Text]]
    gold: list[Gold]
    keep: list[str]  # at least 20: amounts, dates, labels, bank and merchant names
    public_words: frozenset[str]  # words of a gold value that also stand in text to keep


def gold_values(fixture: Fixture) -> list[tuple[EntityType, str]]:
    """The distinct (type, value) pairs of a fixture, in order of appearance."""
    return list(dict.fromkeys((g.type, g.value) for g in fixture.gold))


@dataclass(frozen=True)
class _Line:
    """A line of page 1 of a statement: its text, the part to keep and the value it holds."""

    text: str
    keep: str
    mark: Mark | None = None


@dataclass(frozen=True)
class _Row:
    """A table row. A cell that holds a value or is named in `skip` is not a keep string."""

    cells: tuple[str, ...]
    marks: tuple[tuple[int, Mark], ...] = ()
    skip: tuple[int, ...] = ()


@dataclass
class _Sheet:
    """One page under construction: its runs, the gold values and the keep strings drawn on it."""

    number: int
    runs: list[Text] = field(default_factory=lambda: [])
    gold: list[Gold] = field(default_factory=lambda: [])
    keep: list[str] = field(default_factory=lambda: [])

    def put(
        self,
        x: float,
        y: float,
        text: str,
        *,
        font: str = "helv",
        size: float = 9,
        mark: Mark | None = None,
        keep: Iterable[str] = (),
        context: str = "",
    ) -> None:
        pieces = list(keep)
        for piece in (*pieces, *([mark[1]] if mark else [])):
            assert piece in text, (piece, text)
        self.runs.append(Text(x, y, text, font, size))
        self.keep.extend(pieces)
        if mark:
            self.gold.append(Gold(mark[0], mark[1], self.number, mark[2], text, context))

    def table_row(
        self, y: float, columns: tuple[str, ...], row: _Row, *, head: bool = False
    ) -> None:
        marks = dict(row.marks)
        for col, cell in enumerate(row.cells):
            kept = head or (col not in marks and col not in row.skip)
            self.put(
                STATEMENT_TRANSACTION_X[col],
                y,
                cell,
                font="hebo" if head else "helv",
                size=8,
                mark=marks.get(col),
                keep=[cell] if kept else (),
                context=columns[col],
            )


def _statement(
    name: str,
    lang: Literal["id", "en"],
    heads: tuple[str, str, str, str],
    lines: list[_Line],
    columns: tuple[str, ...],
    rows: list[_Row],
    notes: tuple[str, str],
) -> Fixture:
    """Page 1: a title and one block of `label: value` lines. Page 2: a table and two notes."""
    one, two = _Sheet(1), _Sheet(2)
    one.put(40, 50, heads[0], font="hebo", size=14, keep=[heads[0]])
    one.put(40, 68, heads[1], font="hebo", size=11, keep=[heads[1]])
    one.put(40, 84, heads[2], keep=[heads[2]])
    y = 115.0
    for line in lines:
        one.put(40, y, line.text, mark=line.mark, keep=[line.keep])
        y += 12 * (line.text.count("\n") + 1)
    two.put(40, 60, heads[3], font="hebo", size=12, keep=[heads[3]])
    two.table_row(90, columns, _Row(columns), head=True)
    for number, row in enumerate(rows):
        two.table_row(104 + 13 * number, columns, row)
    for number, note in enumerate(notes):
        two.put(40, 230 + 11 * number, note, size=8, keep=[note])
    gold = one.gold + two.gold
    return Fixture(
        name, lang, "statement", [one.runs, two.runs], gold, one.keep + two.keep, frozenset()
    )


def _statement_id() -> Fixture:
    columns = ("Tanggal", "Keterangan", "Debit", "Kredit", "Saldo")
    rows = [
        _Row(("01/12/2026", "Saldo awal", "0,00", "0,00", "2.500.000,00")),
        _Row(("03/12/2026", "Pembelian Kopi Senja", "45.000,00", "0,00", "2.455.000,00")),
        _Row(
            ("05/12/2026", "Transfer ke Agus Prasetyo", "500.000,00", "0,00", "1.955.000,00"),
            marks=((1, ("PERSON", "Agus Prasetyo", False)),),
        ),
        _Row(
            ("08/12/2026", "TRF KE REKENING 0987654321", "750.000,00", "0,00", "1.205.000,00"),
            marks=((1, ("ACCOUNT", "0987654321", True)),),
        ),
        _Row(
            ("10/12/2026", "SETORAN BUDI CONTOH", "0,00", "3.000.000,00", "4.205.000,00"), skip=(1,)
        ),
        _Row(("15/12/2026", "Biaya administrasi", "12.500,00", "0,00", "4.192.500,00")),
        _Row(("20/12/2026", "Bunga tabungan", "0,00", "8.750,00", "4.201.250,00")),
        _Row(("28/12/2026", "Penarikan ATM", "1.000.000,00", "0,00", "1250000000")),
    ]
    lines = [
        _Line("Nasabah: Budi Contoh", "Nasabah:", ("PERSON", "Budi Contoh", True)),
        _Line("No. Rekening: 5120-3344-98", "No. Rekening:", ("ACCOUNT", "5120-3344-98", True)),
        _Line(
            "Alamat: Jl. Melati No. 12 RT 03/RW 04\nKel. Harapan, Jakarta 12345",
            "Alamat:",
            ("ADDRESS", "Jl. Melati No. 12 RT 03/RW 04\nKel. Harapan, Jakarta 12345", True),
        ),
        _Line("No. Telepon: 0857-2210-6439", "No. Telepon:", ("PHONE", "0857-2210-6439", True)),
        _Line(
            "Email: budi.contoh@example.com", "Email:", ("EMAIL", "budi.contoh@example.com", True)
        ),
        _Line("NIK: 3171011507880001", "NIK:", ("NIK", "3171011507880001", True)),
        _Line("NPWP: 15.234.567.4-901.000", "NPWP:", ("NPWP", "15.234.567.4-901.000", True)),
        _Line(
            "No. Kartu: 4012 8888 8888 1881", "No. Kartu:", ("CARD", "4012 8888 8888 1881", True)
        ),
        _Line("No. CIF: KB5530918", "No. CIF:", ("ID", "KB5530918", True)),
        _Line("Saldo awal: 2.500.000,00", "Saldo awal: 2.500.000,00"),
    ]
    notes = (
        "Catatan: dokumen ini dibuat otomatis oleh sistem dan sah tanpa tanda tangan.",
        "Simpan dokumen ini dengan aman dan jangan bagikan kepada pihak lain.",
    )
    heads = ("BANK SENTOSA RAYA", "Rekening Koran Tabungan", "Periode: 01-31 Desember 2026")
    return _statement(
        "statement-id", "id", (*heads, "Mutasi Rekening"), lines, columns, rows, notes
    )


def _statement_en() -> Fixture:
    columns = ("Date", "Description", "Debit", "Credit", "Balance")
    rows = [
        _Row(("2026-12-01", "Opening balance", "0.00", "0.00", "3,200.00")),
        _Row(("2026-12-03", "Card purchase Harbor Books", "64.90", "0.00", "3,135.10")),
        _Row(
            ("2026-12-05", "Transfer to Robert Whitfield", "400.00", "0.00", "2,735.10"),
            marks=((1, ("PERSON", "Robert Whitfield", False)),),
        ),
        _Row(
            ("2026-12-08", "TRANSFER TO A/C 6204815379", "250.00", "0.00", "2,485.10"),
            marks=((1, ("ACCOUNT", "6204815379", True)),),
        ),
        _Row(("2026-12-10", "DEPOSIT JANE SAMPLE", "0.00", "1,500.00", "3,985.10"), skip=(1,)),
        _Row(("2026-12-15", "Monthly service fee", "12.50", "0.00", "3,972.60")),
        _Row(("2026-12-20", "Interest paid", "0.00", "4.15", "3,976.75")),
        _Row(("2026-12-28", "Cash withdrawal ATM", "500.00", "0.00", "3,476.75")),
    ]
    lines = [
        _Line("Account Holder: Jane Sample", "Account Holder:", ("PERSON", "Jane Sample", True)),
        _Line("Account No: 7790-1123-45", "Account No:", ("ACCOUNT", "7790-1123-45", True)),
        _Line(
            "Address: 47 Maple Row Apt 3B\nRiverton ZZ 4471",
            "Address:",
            ("ADDRESS", "47 Maple Row Apt 3B\nRiverton ZZ 4471", True),
        ),
        _Line("Phone: +62 813 5550 1234", "Phone:", ("PHONE", "+62 813 5550 1234", True)),
        _Line(
            "E-mail: jane.sample@example.com", "E-mail:", ("EMAIL", "jane.sample@example.com", True)
        ),
        _Line("National ID: 5171024110910004", "National ID:", ("NIK", "5171024110910004", True)),
        _Line("Tax ID: 03.456.789.1-012.000", "Tax ID:", ("NPWP", "03.456.789.1-012.000", True)),
        _Line("Card No: 5555 5555 5555 4444", "Card No:", ("CARD", "5555 5555 5555 4444", True)),
        _Line("Customer ID: CUS-2290-5471", "Customer ID:", ("ID", "CUS-2290-5471", True)),
        _Line("Opening balance: 3,200.00", "Opening balance: 3,200.00"),
    ]
    notes = (
        "Note: this statement is produced by the system and valid without a signature.",
        "Keep this document safe and do not share it with other parties.",
    )
    heads = ("FIRST HARBOR BANK", "Statement of Account", "Period: 01-31 December 2026")
    return _statement("statement-en", "en", (*heads, "Transactions"), lines, columns, rows, notes)


@dataclass(frozen=True)
class _Para:
    """A run of a letter at height `y`, with the part to keep and the value it holds."""

    y: float
    text: str
    keep: str = ""  # parts to keep, separated by "|"
    mark: Mark | None = None


def _letter(name: str, lang: Literal["id", "en"], paras: list[_Para], public: str) -> Fixture:
    sheet = _Sheet(1)
    for para in paras:
        sheet.put(
            60,
            para.y,
            para.text,
            size=10,
            mark=para.mark,
            keep=[k for k in para.keep.split("|") if k],
        )
    return Fixture(name, lang, "letter", [sheet.runs], sheet.gold, sheet.keep, frozenset({public}))


def _letter_id() -> Fixture:
    address = "Kompleks Taman Anggrek Blok C-7 No. 5\nJakarta Barat 11470"
    paras = [
        _Para(60, "Jakarta, 12 Desember 2026", "Jakarta, 12 Desember 2026"),
        _Para(96, "Kepada Yth. Rina Teladan", "Kepada Yth.", ("PERSON", "Rina Teladan", True)),
        _Para(108, address, mark=("ADDRESS", address, False)),
        _Para(150, "Perihal: Konfirmasi data nasabah", "Perihal: Konfirmasi data nasabah"),
        _Para(180, "Dengan hormat,", "Dengan hormat,"),
        _Para(
            196,
            "Kami telah menerima permohonan pembaruan data Anda.",
            "Kami telah menerima|permohonan pembaruan|data Anda.",
        ),
        _Para(
            208,
            "Berikut data yang tercatat pada sistem kami:",
            "Berikut data|yang tercatat|sistem kami:",
        ),
        _Para(230, "NIK: 3273011703900002", "NIK:", ("NIK", "3273011703900002", True)),
        _Para(242, "NPWP: 21.987.654.7-123.000", "NPWP:", ("NPWP", "21.987.654.7-123.000", True)),
        _Para(
            254,
            "Tempat/Tgl Lahir: Bandung, 17 Maret 1990",
            "Tempat/Tgl Lahir:",
            ("BIRTH", "Bandung, 17 Maret 1990", True),
        ),
        _Para(266, "Telp. (022) 7783421", "Telp.", ("PHONE", "(022) 7783421", True)),
        _Para(
            278,
            "Email: rina.teladan@example.com",
            "Email:",
            ("EMAIL", "rina.teladan@example.com", True),
        ),
        _Para(
            306,
            "Mohon transfer Rp 12.500.000 ke rekening 8801294536.",
            "Mohon transfer|Rp 12.500.000|ke rekening",
            ("ACCOUNT", "8801294536", True),
        ),
        _Para(
            318,
            "Batas waktu pembayaran paling lambat Jumat.",
            "Batas waktu pembayaran|paling lambat Jumat.",
        ),
        _Para(350, "Hormat kami,", "Hormat kami,"),
        _Para(394, "Doni Saputra", mark=("PERSON", "Doni Saputra", False)),
        _Para(406, "Kepala Layanan Nasabah", "Kepala Layanan Nasabah"),
        _Para(418, "Bank Sentosa Raya", "Bank Sentosa Raya"),
    ]
    return _letter("letter-id", "id", paras, "jakarta")


def _letter_en() -> Fixture:
    address = "Flat 9 Kestrel House\nSpringfield 40318"
    paras = [
        _Para(60, "Springfield, 12 December 2026", "Springfield, 12 December 2026"),
        _Para(96, address, mark=("ADDRESS", address, False)),
        _Para(140, "Dear Mark Example,", "Dear", ("PERSON", "Mark Example", True)),
        _Para(170, "Subject: Confirmation of your details", "Subject: Confirmation"),
        _Para(
            200,
            "We have received your request to update your details.",
            "We have received|your request|to update your details.",
        ),
        _Para(
            212,
            "These are the details we hold in our system:",
            "These are the details|we hold in our system:",
        ),
        _Para(
            234,
            "National ID: 3578012304840005",
            "National ID:",
            ("NIK", "3578012304840005", True),
        ),
        _Para(
            246, "Tax ID: 04.567.890.1-234.000", "Tax ID:", ("NPWP", "04.567.890.1-234.000", True)
        ),
        _Para(
            258,
            "Date of Birth: Surabaya, 23 April 1984",
            "Date of Birth:",
            ("BIRTH", "Surabaya, 23 April 1984", True),
        ),
        _Para(270, "Tel. (031) 5559812", "Tel.", ("PHONE", "(031) 5559812", True)),
        _Para(
            282,
            "Email: mark.example@example.com",
            "Email:",
            ("EMAIL", "mark.example@example.com", True),
        ),
        _Para(
            310,
            "Please pay USD 1,250.00 to Account Number 4402198765.",
            "Please pay|USD 1,250.00|to Account Number",
            ("ACCOUNT", "4402198765", True),
        ),
        _Para(
            322,
            "The payment is due no later than Friday.",
            "The payment is due|no later than Friday.",
        ),
        _Para(354, "Yours sincerely,", "Yours sincerely,"),
        _Para(398, "Helen Fakeman", mark=("PERSON", "Helen Fakeman", False)),
        _Para(410, "Customer Service Manager", "Customer Service Manager"),
        _Para(422, "First Harbor Bank", "First Harbor Bank"),
    ]
    return _letter("letter-en", "en", paras, "springfield")


def dev_fixtures() -> list[Fixture]:
    """statement-id, statement-en, letter-id, letter-en."""
    return [_statement_id(), _statement_en(), _letter_id(), _letter_en()]


def fixture_pdf(folder: Path, fixture: Fixture, *, extras: bool = True) -> Path:
    """Write the fixture as `<folder>/<name>.pdf`; the same bytes for the same fixture.

    With `extras` the file also carries the holder's name in a title, an author, one bookmark,
    one `mailto:` link, one comment and one attached text file, as a real export might.
    """
    size = STATEMENT_SIZE if fixture.kind == "statement" else LETTER_SIZE
    path = make_pdf(folder / f"{fixture.name}.pdf", fixture.pages, width=size[0], height=size[1])
    if extras:
        _add_extras(path, fixture)
    return path


def _add_extras(path: Path, fixture: Fixture) -> None:
    holder = next(g.value for g in fixture.gold if g.type == "PERSON")
    email = next(g.value for g in fixture.gold if g.type == "EMAIL")
    doc = pymupdf.open(path)
    doc.set_metadata({"title": f"Statement of {holder}", "author": holder})
    doc.set_toc([[1, f"Account of {holder}", 1]])
    page = doc[0]
    page.insert_link(
        {"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(40, 20, 200, 32), "uri": f"mailto:{email}"}
    )
    note = page.add_text_annot((300, 20), f"Check the file of {holder}")
    note.set_info(creationDate=_FIXED_DATE, modDate=_FIXED_DATE)
    note.update()
    attachment = f"Notes about {holder}".encode()
    doc.embfile_add("notes.txt", attachment, desc=f"Notes of {holder}")
    for xref in range(1, doc.xref_length()):
        if doc.xref_get_key(xref, "Type") == ("name", "/EmbeddedFile"):  # drop the clock dates
            params = (
                f"<</Size {len(attachment)}/CreationDate({_FIXED_DATE})/ModDate({_FIXED_DATE})>>"
            )
            doc.xref_set_key(xref, "Params", params)
    path.write_bytes(doc.tobytes(no_new_id=True))
    doc.close()
