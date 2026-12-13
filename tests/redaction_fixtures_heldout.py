"""Held-out invented documents for the redaction tests (add-redaction, U5, design D22).

Same composition as `redaction_fixtures.dev_fixtures()` (two bank statements, two letters; 40
values, 34 of them with a label, a title, a table column, a checksum or a pattern), but written from
the label lists of the specification with other wordings, number groupings, masks and layouts: a
holder name in a two-column header, an account in a table column, a title instead of a label, a
card number with no label, a bare 15-digit NPWP, a landline, a name that comes back in another
form. They were written without reading the recognizers and must not be changed to fit them: a
miss is fixed in the rules. Every name, number and address is invented; the cards are public test
numbers, the NIKs have a valid structure and belong to nobody, the NPWPs pass their check digit.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from helpers import STATEMENT_TRANSACTION_X, Text
from redaction_fixtures import Fixture, Gold, Mark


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


@dataclass(frozen=True)
class _Line:
    """A line of page 1 of a statement; `right` is a second run on its row (a header column)."""

    text: str
    keep: str
    mark: Mark | None = None
    right: str = ""


@dataclass(frozen=True)
class _Row:
    """A table row; a cell that holds a value or is named in `skip` is not a keep string."""

    cells: tuple[str, ...]
    marks: tuple[tuple[int, Mark], ...] = ()
    skip: tuple[int, ...] = ()


def _statement(
    name: str,
    lang: Literal["id", "en"],
    heads: tuple[str, str, str, str],
    lines: list[_Line],
    columns: tuple[str, ...],
    xs: tuple[float, ...],
    rows: list[_Row],
    notes: tuple[str, str],
) -> Fixture:
    one, two = _Sheet(1), _Sheet(2)
    one.put(40, 50, heads[0], font="hebo", size=14, keep=[heads[0]])
    one.put(40, 68, heads[1], font="hebo", size=11, keep=[heads[1]])
    one.put(40, 84, heads[2], keep=[heads[2]])
    y = 115.0
    for line in lines:
        one.put(40, y, line.text, mark=line.mark, keep=[line.keep])
        if line.right:
            one.put(330, y, line.right, keep=[line.right])
        y += 12 * (line.text.count("\n") + 1)
    two.put(40, 60, heads[3], font="hebo", size=12, keep=[heads[3]])
    for col, text in enumerate(columns):
        two.put(xs[col], 90, text, font="hebo", size=8, keep=[text], context=text)
    for number, row in enumerate(rows):
        marks = dict(row.marks)
        for col, cell in enumerate(row.cells):
            if not cell:
                continue
            kept = col not in marks and col not in row.skip
            two.put(
                xs[col],
                104 + 13 * number,
                cell,
                size=8,
                mark=marks.get(col),
                keep=[cell] if kept else (),
                context=columns[col],
            )
    for number, note in enumerate(notes):
        two.put(40, 230 + 11 * number, note, size=8, keep=[note])
    gold = one.gold + two.gold
    return Fixture(
        name, lang, "statement", [one.runs, two.runs], gold, one.keep + two.keep, frozenset()
    )


def _statement_id() -> Fixture:
    columns = ("Tanggal", "Keterangan", "Debit", "Kredit", "Saldo")
    rows = [
        _Row(("02/12/2026", "Saldo awal", "0,00", "0,00", "4.750.000,00")),
        _Row(("04/12/2026", "Belanja Toko Kembang Jaya", "185.000,00", "0,00", "4.565.000,00")),
        _Row(
            ("07/12/2026", "Transfer ke Hendra Wijaya", "1.200.000,00", "0,00", "3.365.000,00"),
            marks=((1, ("PERSON", "Hendra Wijaya", False)),),
        ),
        _Row(
            (
                "09/12/2026",
                "PEMINDAHBUKUAN NO REK 4410233987",
                "600.000,00",
                "0,00",
                "2.765.000,00",
            ),
            marks=((1, ("ACCOUNT", "4410233987", True)),),
        ),
        _Row(
            ("12/12/2026", "SETORAN TUNAI DEWI ANGGRAINI", "0,00", "2.500.000,00", "5.265.000,00"),
            skip=(1,),
        ),
        _Row(("17/12/2026", "Biaya kartu", "25.000,00", "0,00", "5.240.000,00")),
        _Row(("22/12/2026", "Bagi hasil tabungan", "0,00", "11.375,00", "5.251.375,00")),
        _Row(("29/12/2026", "Tarik tunai ATM", "1.500.000,00", "0,00", "3751375000")),
    ]
    lines = [
        _Line(
            "Pemilik Rekening: Dewi Anggraini",
            "Pemilik Rekening:",
            ("PERSON", "Dewi Anggraini", True),
            right="Cabang: KCP Sudirman",
        ),
        _Line(
            "Nomor Rekening: 0021.5589.017",
            "Nomor Rekening:",
            ("ACCOUNT", "0021.5589.017", True),
            right="Mata uang: IDR",
        ),
        _Line(
            "Domisili: Gg. Kenanga 5 No. 8, RT 02/RW 09\nKel. Sukamaju, Bandung 40123",
            "Domisili:",
            ("ADDRESS", "Gg. Kenanga 5 No. 8, RT 02/RW 09\nKel. Sukamaju, Bandung 40123", True),
        ),
        _Line("Telepon: 0274-556-7721", "Telepon:", ("PHONE", "0274-556-7721", True)),
        _Line(
            "Surel: dewi.anggraini@example.com",
            "Surel:",
            ("EMAIL", "dewi.anggraini@example.com", True),
        ),
        _Line("No. KTP: 3374 0261 0589 0002", "No. KTP:", ("NIK", "3374 0261 0589 0002", True)),
        _Line("NPWP: 04.917.253.9-017.000", "NPWP:", ("NPWP", "04.917.253.9-017.000", True)),
        _Line(
            "Kartu Debit: 4716 2893 6074 5125",
            "Kartu Debit:",
            ("CARD", "4716 2893 6074 5125", True),
        ),
        _Line("No. Nasabah: NSB-77-401923", "No. Nasabah:", ("ID", "NSB-77-401923", True)),
        _Line("Saldo awal: 4.750.000,00", "Saldo awal: 4.750.000,00"),
    ]
    notes = (
        "Catatan: lembar ini dicetak oleh sistem dan tidak memerlukan tanda tangan basah.",
        "Segera hubungi kami bila ada transaksi yang tidak Anda kenali.",
    )
    heads = ("BANK NUSANTARA MANDIRI", "Laporan Mutasi Rekening", "Periode: 01-31 Desember 2026")
    return _statement(
        "heldout-statement-id",
        "id",
        (*heads, "Rincian Transaksi"),
        lines,
        columns,
        STATEMENT_TRANSACTION_X,
        rows,
        notes,
    )


def _statement_en() -> Fixture:
    columns = ("Date", "Description", "To Account No", "Debit", "Credit", "Balance")
    xs = (40.0, 98.0, 255.0, 345.0, 410.0, 475.0)
    rows = [
        _Row(("2026-12-02", "Opening balance", "-", "0.00", "0.00", "6,480.25")),
        _Row(("2026-12-04", "Card purchase Lakeside Grocer", "-", "42.75", "0.00", "6,437.50")),
        _Row(
            ("2026-12-06", "Transfer to Alistair Pemberton", "-", "350.00", "0.00", "6,087.50"),
            marks=((1, ("PERSON", "Alistair Pemberton", False)),),
        ),
        _Row(
            ("2026-12-09", "Standing order rent", "3318827406", "900.00", "0.00", "5,187.50"),
            marks=((2, ("ACCOUNT", "3318827406", True)),),
        ),
        _Row(
            ("2026-12-12", "DEPOSIT THOMAS RIDLEY", "-", "0.00", "2,100.00", "7,287.50"), skip=(1,)
        ),
        _Row(("2026-12-16", "Monthly service fee", "-", "8.00", "0.00", "7,279.50")),
        _Row(("2026-12-21", "Interest paid", "-", "0.00", "3.18", "7,282.68")),
        _Row(("2026-12-29", "Cash withdrawal ATM", "-", "200.00", "0.00", "7082680000")),
    ]
    lines = [
        _Line("Customer Name: Thomas Ridley", "Customer Name:", ("PERSON", "Thomas Ridley", True)),
        _Line("Account Number: 55-0381-2290", "Account Number:", ("ACCOUNT", "55-0381-2290", True)),
        _Line(
            "Address: Unit 6 Cobalt Wharf\nHarbourside OA 90412",
            "Address:",
            ("ADDRESS", "Unit 6 Cobalt Wharf\nHarbourside OA 90412", True),
        ),
        _Line("Mobile: +44 7700 900123", "Mobile:", ("PHONE", "+44 7700 900123", True)),
        _Line(
            "Email: thomas.ridley@example.com",
            "Email:",
            ("EMAIL", "thomas.ridley@example.com", True),
        ),
        _Line("NIK 7371 0251 0386 0003", "NIK", ("NIK", "7371 0251 0386 0003", True)),
        _Line("Tax ID: 31.200.478.1-615.000", "Tax ID:", ("NPWP", "31.200.478.1-615.000", True)),
        _Line("Card No: 3782-822463-10005", "Card No:", ("CARD", "3782-822463-10005", True)),
        _Line("Member No: MBR-8841-207", "Member No:", ("ID", "MBR-8841-207", True)),
        _Line("Opening balance: 6,480.25", "Opening balance: 6,480.25"),
    ]
    notes = (
        "Note: this page is printed by the system and needs no handwritten signature.",
        "Please contact us at once about any transaction you do not recognise.",
    )
    heads = ("NORTHGATE SAVINGS", "Account Statement", "Period: 01-31 December 2026")
    return _statement(
        "heldout-statement-en", "en", (*heads, "Activity"), lines, columns, xs, rows, notes
    )


@dataclass(frozen=True)
class _Para:
    """A run of a letter at height `y`, with the parts to keep ("|" between them) and its value."""

    y: float
    text: str
    keep: str = ""
    mark: Mark | None = None


def _letter(name: str, lang: Literal["id", "en"], paras: list[_Para], public: str) -> Fixture:
    sheet = _Sheet(1)
    for para in paras:
        keep = [k for k in para.keep.split("|") if k]
        sheet.put(60, para.y, para.text, size=10, mark=para.mark, keep=keep)
    return Fixture(name, lang, "letter", [sheet.runs], sheet.gold, sheet.keep, frozenset({public}))


def _letter_id() -> Fixture:
    address = "Perumahan Griya Asri Blok F-12\nBekasi Timur 17113"
    paras = [
        _Para(60, "Bekasi, 14 Desember 2026", "Bekasi, 14 Desember 2026"),
        _Para(96, "Bapak Hadi Pranoto", "Bapak", ("PERSON", "Hadi Pranoto", True)),
        _Para(108, address, mark=("ADDRESS", address, False)),
        _Para(150, "Perihal: Pembaruan data pelanggan", "Perihal: Pembaruan data pelanggan"),
        _Para(180, "Dengan hormat,", "Dengan hormat,"),
        _Para(
            196,
            "Kami menginformasikan bahwa data Anda telah diperbarui.",
            "Kami menginformasikan|bahwa data Anda|telah diperbarui.",
        ),
        _Para(
            208, "Berikut adalah data yang kami simpan:", "Berikut adalah data|yang kami simpan:"
        ),
        _Para(
            230, "No. KTP : 3201.1616.0772.0003", "No. KTP :", ("NIK", "3201.1616.0772.0003", True)
        ),
        _Para(242, "NPWP 094712387412000", "NPWP", ("NPWP", "094712387412000", True)),
        _Para(
            254, "TTL: Semarang, 16 Juli 1972", "TTL:", ("BIRTH", "Semarang, 16 Juli 1972", True)
        ),
        _Para(266, "Tel: (0361) 889221", "Tel:", ("PHONE", "(0361) 889221", True)),
        _Para(
            278,
            "Email: hadi.pranoto@example.com",
            "Email:",
            ("EMAIL", "hadi.pranoto@example.com", True),
        ),
        _Para(
            306,
            "Harap kirim Rp 3.750.000 ke Nomor Rekening 7753019284 sebelum jatuh tempo.",
            "Harap kirim|Rp 3.750.000|ke Nomor Rekening|sebelum jatuh tempo.",
            ("ACCOUNT", "7753019284", True),
        ),
        _Para(
            318,
            "Kami menunggu konfirmasi dari Anda paling lambat Senin.",
            "Kami menunggu konfirmasi dari Anda|paling lambat Senin.",
        ),
        _Para(350, "Hormat kami,", "Hormat kami,"),
        _Para(394, "Sri Wulandari", mark=("PERSON", "Sri Wulandari", False)),
        _Para(406, "Manajer Hubungan Nasabah", "Manajer Hubungan Nasabah"),
        _Para(418, "Bank Nusantara Mandiri", "Bank Nusantara Mandiri"),
    ]
    return _letter("heldout-letter-id", "id", paras, "bekasi")


def _letter_en() -> Fixture:
    address = "Unit 14 Larkspur Court\nWestbrook 20771"
    paras = [
        _Para(60, "Westbrook, 14 December 2026", "Westbrook, 14 December 2026"),
        _Para(96, "Ms. Priya Nandakumar", "Ms.", ("PERSON", "Priya Nandakumar", True)),
        _Para(108, address, mark=("ADDRESS", address, False)),
        _Para(150, "Subject: Update of your customer record", "Subject: Update"),
        _Para(178, "Dear Ms. Nandakumar,", "Dear"),
        _Para(
            194,
            "We have updated your customer record as requested.",
            "We have updated|your customer record|as requested.",
        ),
        _Para(
            206,
            "This is the information we currently hold:",
            "This is the information|we currently hold:",
        ),
        _Para(228, "NIK 3173 0243 0291 0004", "NIK", ("NIK", "3173 0243 0291 0004", True)),
        _Para(240, "NPWP: 05.678.901.9-345.000", "NPWP:", ("NPWP", "05.678.901.9-345.000", True)),
        _Para(252, "DOB: 3 February 1991", "DOB:", ("BIRTH", "3 February 1991", True)),
        _Para(264, "Phone: (020) 7946 0321", "Phone:", ("PHONE", "(020) 7946 0321", True)),
        _Para(
            276,
            "Email: priya.nandakumar@example.com",
            "Email:",
            ("EMAIL", "priya.nandakumar@example.com", True),
        ),
        _Para(
            304,
            "Please remit USD 2,400.00 to Account No. 5102837746 by Friday.",
            "Please remit|USD 2,400.00|to Account No.|by Friday.",
            ("ACCOUNT", "5102837746", True),
        ),
        _Para(
            316,
            "We will confirm receipt as soon as possible.",
            "We will confirm receipt|as soon as possible.",
        ),
        _Para(348, "Kind regards,", "Kind regards,"),
        _Para(392, "Gareth Holloway", mark=("PERSON", "Gareth Holloway", False)),
        _Para(404, "Head of Client Services", "Head of Client Services"),
        _Para(416, "Northgate Savings", "Northgate Savings"),
    ]
    return _letter("heldout-letter-en", "en", paras, "westbrook")


def heldout_fixtures() -> list[Fixture]:
    """statement-id, statement-en, letter-id, letter-en, written after the dev set."""
    return [_statement_id(), _statement_en(), _letter_id(), _letter_en()]
