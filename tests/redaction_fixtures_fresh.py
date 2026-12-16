"""Six invented documents of the third redaction set (`fresh`).

They were written before any detector ran on them: four in the wordings of ordinary forms,
letters, invoices and messages, two with names and addresses inside running text. Every person,
number, address and account is invented. After the rules were written against them they are a
development set, so they prove nothing about wordings the rules have not seen. Their text is
frozen; `L` marks a value that a label or a pattern introduces, `U` a value in running text.
"""

from redaction_fixtures import Fixture
from redaction_fixtures_lines import Line, line_fixture

L, U = True, False


def fresh_fixtures() -> list[Fixture]:
    """fresh-email-en, fresh-form-id, fresh-agreement-id, fresh-invoice-en, fresh-complaint-id,
    fresh-hr-en."""
    return [
        line_fixture(
            "fresh-email-en",
            "en",
            [
                Line(
                    "From: Margaret Holloway <m.holloway@example.org>",
                    (("PERSON", "Margaret Holloway", L), ("EMAIL", "m.holloway@example.org", L)),
                    ("From:",),
                ),
                Line(
                    "Subject: Change of meeting on Thursday",
                    (),
                    ("Subject: Change of meeting on Thursday",),
                ),
                Line(
                    "Hi Trevor Lindqvist, thanks for calling yesterday.",
                    (("PERSON", "Trevor Lindqvist", U),),
                    ("thanks for calling yesterday",),
                ),
                Line(
                    "I have moved to 48 Birchwood Lane, Leeds LS6 2QT\n"
                    "and my new number is +44 20 7946 0958.",
                    (
                        ("ADDRESS", "48 Birchwood Lane, Leeds LS6 2QT", U),
                        ("PHONE", "+44 20 7946 0958", L),
                    ),
                    ("I have moved to", "and my new number is"),
                ),
                Line(
                    "Please refund 1,240.50 to GB82 WEST 1234 5698 7654 32",
                    (("IBAN", "GB82 WEST 1234 5698 7654 32", L),),
                    ("Please refund 1,240.50 to",),
                ),
                Line(
                    "before the end of March. The invoice total was 3,400.00.",
                    (),
                    ("before the end of March", "The invoice total was 3,400.00"),
                ),
                Line(
                    "My colleague Priya Raman will confirm the details.",
                    (("PERSON", "Priya Raman", U),),
                    ("My colleague", "will confirm the details"),
                ),
            ],
        ),
        line_fixture(
            "fresh-form-id",
            "id",
            [
                Line("FORMULIR PEMBUKAAN REKENING", (), ("FORMULIR PEMBUKAAN REKENING",)),
                Line(
                    "Nama Lengkap : Siti Rahmawati",
                    (("PERSON", "Siti Rahmawati", L),),
                    ("Nama Lengkap",),
                ),
                Line(
                    "Tempat, Tanggal Lahir : Surabaya, 9 April 1985",
                    (("BIRTH", "Surabaya, 9 April 1985", L),),
                    ("Tanggal Lahir",),
                ),
                Line("No. KTP : 3578014904850003", (("NIK", "3578014904850003", L),), ("No. KTP",)),
                Line(
                    "Alamat Rumah : Jalan Kenanga Raya 27, Surabaya 60286",
                    (("ADDRESS", "Jalan Kenanga Raya 27, Surabaya 60286", L),),
                    ("Alamat Rumah",),
                ),
                Line(
                    "No. HP : +62 813 5550 7712", (("PHONE", "+62 813 5550 7712", L),), ("No. HP",)
                ),
                Line(
                    "Nama Ibu Kandung : Hartini Wulandari",
                    (("PERSON", "Hartini Wulandari", L),),
                    ("Nama Ibu Kandung",),
                ),
                Line("Setoran awal : Rp 1.500.000", (), ("Setoran awal : Rp 1.500.000",)),
                Line(
                    "Jenis tabungan : Tabungan Reguler", (), ("Jenis tabungan : Tabungan Reguler",)
                ),
                Line(
                    "Tujuan pembukaan : menabung dan transaksi harian",
                    (),
                    ("menabung dan transaksi harian",),
                ),
            ],
            ["surabaya"],
        ),
        line_fixture(
            "fresh-agreement-id",
            "id",
            [
                Line("PERJANJIAN SEWA RUMAH", (), ("PERJANJIAN SEWA RUMAH",)),
                Line(
                    "Pada hari Senin telah dibuat perjanjian antara Bambang Wicaksono",
                    (("PERSON", "Bambang Wicaksono", U),),
                    ("Pada hari Senin telah dibuat perjanjian antara",),
                ),
                Line(
                    "sebagai pemilik, dan Dewi Anggraini sebagai penyewa.",
                    (("PERSON", "Dewi Anggraini", U),),
                    ("sebagai pemilik", "sebagai penyewa"),
                ),
                Line(
                    "Rumah terletak di Jl. Cendana III No. 8, Bandung 40115.",
                    (("ADDRESS", "Jl. Cendana III No. 8, Bandung 40115", U),),
                    ("Rumah terletak di",),
                ),
                Line(
                    "Harga sewa sebesar Rp 36.000.000 per tahun dibayar ke",
                    (),
                    ("Harga sewa sebesar Rp 36.000.000 per tahun",),
                ),
                Line(
                    "rekening BCA 7310 556 248 atas nama pemilik.",
                    (("ACCOUNT", "7310 556 248", L),),
                    ("atas nama pemilik",),
                ),
                Line(
                    "Penyewa dapat dihubungi di 0812-9444-3071.",
                    (("PHONE", "0812-9444-3071", L),),
                    ("Penyewa dapat dihubungi di",),
                ),
                Line(
                    "Perjanjian berlaku 12 bulan dan dapat diperpanjang.",
                    (),
                    ("Perjanjian berlaku 12 bulan dan dapat diperpanjang",),
                ),
            ],
        ),
        line_fixture(
            "fresh-invoice-en",
            "en",
            [
                Line("INVOICE 2026-0417", (), ("INVOICE",)),
                Line(
                    "Bill to: Jonathan Pryce-Adeyemi",
                    (("PERSON", "Jonathan Pryce-Adeyemi", L),),
                    ("Bill to:",),
                ),
                Line(
                    "1290 Maple Street, Apt 5, Portland, OR 97205",
                    (("ADDRESS", "1290 Maple Street, Apt 5, Portland, OR 97205", U),),
                    (),
                ),
                Line("Phone: (503) 555-0142", (("PHONE", "(503) 555-0142", L),), ("Phone:",)),
                Line(
                    "Design work, 14 hours at 85.00: 1,190.00",
                    (),
                    ("Design work, 14 hours at 85.00: 1,190.00",),
                ),
                Line("Hosting for one year: 240.00", (), ("Hosting for one year: 240.00",)),
                Line("Total due: 1,430.00", (), ("Total due: 1,430.00",)),
                Line(
                    "Paid by card 5555 5555 5555 4444 on 2 June 2026",
                    (("CARD", "5555 5555 5555 4444", L),),
                    ("Paid by card", "on 2 June 2026"),
                ),
                Line(
                    "Questions? Write to Claire Dubois at billing@example.net",
                    (("PERSON", "Claire Dubois", U), ("EMAIL", "billing@example.net", L)),
                    ("Questions? Write to",),
                ),
            ],
        ),
        line_fixture(
            "fresh-complaint-id",
            "id",
            [
                Line("Laporan Pengaduan Nasabah", (), ("Laporan Pengaduan Nasabah",)),
                Line(
                    "Pelapor bernama Yusuf Hidayatullah datang ke cabang pada pagi hari.",
                    (("PERSON", "Yusuf Hidayatullah", U),),
                    ("datang ke cabang pada pagi hari",),
                ),
                Line(
                    "Ia menunjukkan paspor nomor C4821936 dan kartu ATM.",
                    (("PASSPORT", "C4821936", L),),
                    ("dan kartu ATM",),
                ),
                Line(
                    "Saldo berkurang Rp 2.750.000 tanpa sepengetahuan pelapor.",
                    (),
                    ("Saldo berkurang Rp 2.750.000 tanpa sepengetahuan pelapor",),
                ),
                Line(
                    "Petugas Maya Kusumawardani mencatat laporan ini.",
                    (("PERSON", "Maya Kusumawardani", U),),
                    ("Petugas", "mencatat laporan ini"),
                ),
                Line(
                    "Balasan dikirim ke yusuf.h@example.com dalam 14 hari kerja.",
                    (("EMAIL", "yusuf.h@example.com", L),),
                    ("Balasan dikirim ke", "dalam 14 hari kerja"),
                ),
            ],
        ),
        line_fixture(
            "fresh-hr-en",
            "en",
            [
                Line("Employment confirmation", (), ("Employment confirmation",)),
                Line(
                    "This is to confirm that Oluwaseun Bankole has worked here since 2019.",
                    (("PERSON", "Oluwaseun Bankole", U),),
                    ("This is to confirm that", "has worked here since 2019"),
                ),
                Line(
                    "Date of birth: 23 November 1988",
                    (("BIRTH", "23 November 1988", L),),
                    ("Date of birth:",),
                ),
                Line("Passport No: X7391845", (("PASSPORT", "X7391845", L),), ("Passport No:",)),
                Line("Employee ID: EMP-40277", (("ID", "EMP-40277", L),), ("Employee ID:",)),
                Line(
                    "Salary is paid monthly to account 60418833 at Northgate Bank.",
                    (("ACCOUNT", "60418833", L),),
                    ("Salary is paid monthly to account", "at Northgate Bank"),
                ),
                Line(
                    "The annual salary is 52,000.00 before tax.",
                    (),
                    ("The annual salary is 52,000.00 before tax",),
                ),
                Line(
                    "Signed, Helena Markovic, Head of People",
                    (("PERSON", "Helena Markovic", U),),
                    ("Head of People",),
                ),
            ],
        ),
    ]
