"""Field labels as a small grammar: which phrase names a person, an address or a birth place.

A label is a head word (`Nama`, `Address`, `Lahir`) with qualifiers, or a party or role phrase
(`Bill to`, `Penerima`, `Prepared by`). `phrase_kind` says what a phrase names and how far it can
be trusted; the recognizers in `field_rules` decide what a value must look like. Standard library
and `redact.types` only.
"""

import re
from typing import Literal

from analyze_document_axi.redact.types import EntityType

Trust = Literal["sure", "role", "open"]

NAME_HEADS = {
    "forename",
    "nama",
    "name",
    "surname",
}
ADDRESS_HEADS = {
    "address",
    "alamat",
    "domisili",
    "residence",
}
BIRTH_WORDS = {
    "birth",
    "birthdate",
    "birthday",
    "dob",
    "kelahiran",
    "lahir",
    "ttl",
}
NUMBER_WORDS = {
    "#",
    "id",
    "no",
    "nomor",
    "num",
    "number",
}
STOP = {
    "and",
    "as",
    "atau",
    "dan",
    "for",
    "in",
    "of",
    "on",
    "or",
    "per",
    "s",
    "sesuai",
    "the",
    "untuk",
    "yang",
}
NAME_QUALIFIERS = {
    "alias",
    "asli",
    "belakang",
    "card",
    "depan",
    "family",
    "first",
    "full",
    "gadis",
    "given",
    "identitas",
    "jelas",
    "kandung",
    "ktp",
    "last",
    "legal",
    "lengkap",
    "maiden",
    "middle",
    "panggilan",
    "paspor",
    "passport",
    "preferred",
    "printed",
    "sur",
    "surname",
    "tengah",
    "terang",
}
ADDRESS_QUALIFIERS_DENY = {
    "bus",
    "dompet",
    "e-mail",
    "email",
    "host",
    "ip",
    "jaringan",
    "mac",
    "memori",
    "memory",
    "network",
    "port",
    "server",
    "situs",
    "surel",
    "url",
    "wallet",
    "web",
    "website",
}
ROLE_PHRASES_NOUN = {
    "account holder",
    "account owner",
    "ahli waris",
    "anggota",
    "applicant",
    "author",
    "ayah",
    "ayah kandung",
    "beneficiary",
    "borrower",
    "buyer",
    "card holder",
    "cardholder",
    "client",
    "contact",
    "contact person",
    "customer",
    "debitur",
    "doctor",
    "dokter",
    "emergency contact",
    "employee",
    "father",
    "guarantor",
    "guardian",
    "guest",
    "holder",
    "husband",
    "ibu",
    "ibu kandung",
    "insured",
    "istri",
    "karyawan",
    "kontak darurat",
    "kreditur",
    "landlord",
    "lender",
    "lessee",
    "lessor",
    "mahasiswa",
    "manager",
    "member",
    "mother",
    "nasabah",
    "next of kin",
    "orang tua",
    "owner",
    "parent",
    "participant",
    "pasangan",
    "pasien",
    "passenger",
    "patient",
    "payee",
    "payer",
    "pegawai",
    "pekerja",
    "pelajar",
    "pelanggan",
    "pelapor",
    "pembayar",
    "pembeli",
    "pemberi kuasa",
    "pemegang",
    "pemegang kartu",
    "pemegang polis",
    "pemesan",
    "pemilik",
    "pemilik rekening",
    "pemohon",
    "penandatangan",
    "penanggung jawab",
    "penerima",
    "penerima kuasa",
    "penghuni",
    "pengirim",
    "penjamin",
    "penjual",
    "penulis",
    "penumpang",
    "penyewa",
    "peserta",
    "petugas",
    "physician",
    "pihak kedua",
    "pihak pertama",
    "policy holder",
    "policyholder",
    "recipient",
    "saksi",
    "seller",
    "sender",
    "signatory",
    "siswa",
    "spouse",
    "staff member",
    "student",
    "suami",
    "subscriber",
    "tamu",
    "tenant",
    "terlapor",
    "tertanggung",
    "wali",
    "wife",
    "witness",
}
ROLE_PHRASES = (
    r"bill(?:ed)? to|ship(?:ped)? to|sold to|deliver(?:ed)? to|invoice(?:d)? to|"
    r"pay(?:able)? to|issued to|"
    r"attn|attention|from|to|cc|bcc|reply[- ]to|dari|kepada|tembusan|"
    r"(?:ditagihkan|dikirim|dibayarkan|diberikan|diterbitkan|ditujukan) kepada|"
    r"untuk perhatian|u\.?p|"
    r"(?:signed|prepared|approved|authori[sz]ed|issued|reviewed|received|submitted|requested) by|"
    r"(?:dibuat|disetujui|diperiksa|ditandatangani|diketahui|diterima|diajukan|disusun|"
    r"dilaporkan) oleh|"
    r"yang bertanda tangan|hormat kami"
)
NONPERSON = {
    "acara",
    "atribut",
    "attribute",
    "bank",
    "barang",
    "berkas",
    "branch",
    "brand",
    "business",
    "cabang",
    "category",
    "city",
    "class",
    "column",
    "company",
    "country",
    "course",
    "dataset",
    "departemen",
    "department",
    "display",
    "divisi",
    "division",
    "domain",
    "drug",
    "event",
    "field",
    "file",
    "function",
    "fungsi",
    "host",
    "hotel",
    "instansi",
    "item",
    "jabatan",
    "jalan",
    "jenis",
    "job",
    "kategori",
    "kegiatan",
    "kelas",
    "key",
    "kolom",
    "kota",
    "kursus",
    "layanan",
    "lembaga",
    "log",
    "merchant",
    "merek",
    "method",
    "model",
    "modul",
    "module",
    "negara",
    "obat",
    "organisasi",
    "organisation",
    "organization",
    "package",
    "paket",
    "parameter",
    "pekerjaan",
    "pengguna",
    "perusahaan",
    "plan",
    "product",
    "produk",
    "program",
    "project",
    "province",
    "provinsi",
    "proyek",
    "restoran",
    "school",
    "sekolah",
    "server",
    "service",
    "store",
    "street",
    "tabel",
    "table",
    "tag",
    "team",
    "tim",
    "tipe",
    "toko",
    "type",
    "unit",
    "universitas",
    "university",
    "usaha",
    "user",
    "variabel",
    "variable",
}
ORG_WORDS = {
    "accounts",
    "admin",
    "agency",
    "all",
    "anggota",
    "asosiasi",
    "association",
    "bagian",
    "bank",
    "billing",
    "branch",
    "cabang",
    "center",
    "centre",
    "clinic",
    "co",
    "company",
    "corp",
    "council",
    "customer",
    "customers",
    "cv",
    "department",
    "desk",
    "dept",
    "dinas",
    "divisi",
    "employees",
    "everyone",
    "finance",
    "foundation",
    "gmbh",
    "group",
    "grup",
    "helpdesk",
    "hospital",
    "hotel",
    "hr",
    "inc",
    "kantor",
    "karyawan",
    "kementerian",
    "klinik",
    "koperasi",
    "llc",
    "ltd",
    "management",
    "manajemen",
    "members",
    "ministry",
    "nasabah",
    "office",
    "para",
    "payable",
    "pegawai",
    "pelanggan",
    "perusahaan",
    "plc",
    "pt",
    "pusat",
    "receivable",
    "reception",
    "sales",
    "school",
    "sekolah",
    "seluruh",
    "semua",
    "service",
    "services",
    "shop",
    "staff",
    "store",
    "support",
    "tbk",
    "team",
    "tim",
    "toko",
    "unit",
    "universitas",
    "university",
    "whom",
    "yayasan",
}
PERSON_NOUNS = {word for phrase in ROLE_PHRASES_NOUN for word in phrase.split()} | {
    "account",
    "rekening",
    "mother's",
    "father's",
    "staff",
}

_ROLE_RE = re.compile(ROLE_PHRASES, re.IGNORECASE)
_TOKEN = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)?|#")
_MAX_TOKENS = 6
_MAX_ADDRESS_WORDS = 3


def tokens(phrase: str) -> list[str]:
    """The case-folded words of a phrase; a dot counts as a space."""
    return _TOKEN.findall(phrase.replace(".", " ").casefold())


def phrase_kind(phrase: str) -> tuple[EntityType, Trust] | None:
    """What a label phrase names and how far to trust it, or None when it names nothing here.

    `sure`: any words after it are the value; `role` and `open`: the value must look like a
    person's name and be the whole field."""
    text = " ".join(phrase.strip().removesuffix(":").split())
    words = tokens(text)
    if not words or len(words) > _MAX_TOKENS or any(c.isdigit() for c in text) or ":" in text:
        return None
    if _ROLE_RE.fullmatch(text.removesuffix(".")):
        return "PERSON", "role"
    if any(word in NUMBER_WORDS for word in words):
        return None  # a number label; the number recognizers own it
    if any(word in BIRTH_WORDS for word in words):
        return "BIRTH", "sure"
    rest = [word for word in words if word not in STOP]
    if any(word in NAME_HEADS for word in words):
        rest = [word for word in rest if word not in NAME_HEADS]
        if any(word in NONPERSON for word in rest):
            return None
        if all(word in NAME_QUALIFIERS or word in PERSON_NOUNS for word in rest):
            return "PERSON", "sure"
        return "PERSON", "open"
    if any(word in ADDRESS_HEADS for word in words):
        rest = [word for word in rest if word not in ADDRESS_HEADS]
        if any(word in ADDRESS_QUALIFIERS_DENY for word in rest) or len(rest) > _MAX_ADDRESS_WORDS:
            return None
        return "ADDRESS", "sure"
    if " ".join(words) in ROLE_PHRASES_NOUN:
        return "PERSON", "role"
    return None


def denied(phrase: str) -> bool:
    """Whether a label holds a name or address head word with a word for something else
    (`Nama Bank`, `File name`, `IP address`)."""
    words = set(tokens(phrase))
    return bool(
        (words & NAME_HEADS and words & NONPERSON)
        or (words & ADDRESS_HEADS and words & ADDRESS_QUALIFIERS_DENY)
    )


def org_like(value: str) -> bool:
    """Whether a value holds a word of an organisation or a group."""
    return any(word in ORG_WORDS for word in tokens(value))
