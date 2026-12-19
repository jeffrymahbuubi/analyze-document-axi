# Redacting a document

`redact` writes a copy of an indexed document in which names, account numbers, cards, identity
numbers, phone numbers, e-mail addresses and addresses are replaced by placeholders, so that you or
your agent can read the document without the people in it. It works on the stored text, needs no
model by default and prints counts only. The flags and the output are in the
[`redact` reference](../reference/redact.md).

```text
analyze-document-axi index statement.pdf
analyze-document-axi redact 4fb141db --model
analyze-document-axi page 8ebc --page 1
```

**For a document with personal data, use `--model`.** It needs an
[optional install](../install.md#install-the-model-for-redact-model-optional) of about 3.2 GB. Without it
`redact` uses rules only, which miss more: on 24 invented documents that neither had seen, the rules left
20 of 150 values that have a label, a column or a telling shape, and rules and model together 3. The
price is that the model replaces a little more ordinary text (434 of 448 pieces kept, against 442). On
papers and books it also replaces many author names, so leave it out there.

**No detector finds everything.** The rules below find what has a label, a checksum or a fixed shape.
**They find no name and no address in running text** (a letter, a message, an agreement, the
description of a transaction) unless a label, a role or an e-mail address stands next to it; for such
a document `--model` is needed (see [below](#finding-names-in-free-text-with-model)). Nothing reads text
that is part of a picture. Read the `not_checked` lines of every run and look at the result before you
share it.

## What is found by the rules

| Type | Found | Examples of what is matched |
|---|---|---|
| `PERSON` | after a name label, also with qualifier words in front of or behind its head word, in Indonesian and English | `Nama`, `Nama Lengkap`, `Nama Ibu Kandung`, `Nama sesuai KTP`, `Nama Lengkap / Full Name`, `First name`, `Surname`, `Nasabah`, `Atas Nama`, `a.n.`, `Account Holder`, `Cardholder name`, `Kepada Yth`, `Dear` |
| `PERSON` | after a party or role label and a colon: a header word of a message, a party line of an invoice or a letter, a signature line, a role noun; the value must be a person's name and the whole field | `Kepada:`, `Penerima:`, `Dibuat oleh:`, `Bill to:`, `Ship to:`, `Attn:`, `Prepared by:`, `Tenant:`, `Pasien:`, `Emergency contact:` |
| `PERSON` | a name directly before an e-mail address in angle brackets, as capitalised words or in double quotes | `From: Margaret Holloway <m.holloway@example.org>`, `Cc: "Lucia Fernandez" <lucia@example.org>` |
| `PERSON` | a first name or surname alone, only in a greeting or sign-off line, and only when the rules found the full name (two or more words) elsewhere in the document | `Hello Tomas,` and `Thanks, Tomas` after `From: Tomas Reyes <t@example.org>`; `Salam,` above `Sinta` after `Penerima: Sinta Maharani` |
| `PERSON` | after a title | `Bapak`, `Ibu`, `Bpk.`, `Sdr.`, `Mr.`, `Mrs.`, `Ms.` |
| `ADDRESS` | after an address label, with or without qualifier words, with the lines that follow it in the block; a line that starts with a street word | `Alamat`, `Alamat Rumah`, `Alamat sesuai KTP`, `Address`, `Mailing address`, `Domisili`; `Jl.`, `Jalan`, `Gg.`, `Gang` |
| `BIRTH` | after a birth label, also a place of birth alone | `Tempat/Tgl Lahir`, `Tempat Lahir`, `Tanggal Lahir`, `TTL`, `Date of Birth`, `Place of birth`, `DOB` |
| `NIK`, `KK`, `NIP`, `NPWP`, `PASSPORT` | after their label, also a long form of it, and also when a number word (`No.`, `Nomor`, `Number`, `#`) stands between label and number; a 16-digit NIK with a valid structure and a punctuated NPWP also without a label; a passport number is one or two letters and 6 to 8 digits, or 8 or 9 digits | `NIK`, `No. KTP`, `KTP nomor`, `Nomor Induk Kependudukan`, `No. Identitas`, `ID Card No`, `National ID`, `No. KK`, `NIP`, `NPWP`, `Tax ID`, `TIN`, `Taxpayer ID`, `Paspor`, `Passport number`; `01.234.567.4-901.000` |
| `ACCOUNT` | after an account label (at most two words, such as a bank name, and then a number word may stand between), also masked; after an account word with other words or a bracket (`Rek.`, `Akun`, `Acct`, `Account`, `VA`), when the number is the whole field; a number of 6 or more digits directly after the word `account` or `acct`, unless it is an amount or a date | `No. Rekening`, `Rekening`, `Account No`, `A/C`, `Virtual Account`, `No. VA`, `No. Akun`, `Acct No`, `Bank Account`, `Rek. Asal`, `Acct. (EUR)`, `Savings acct`; `******7890`; `paid to account 60418833` |
| `CARD` | 13 to 19 digits that pass the Luhn check, with or without a label; after a card label | `No. Kartu`, `Card No`, `Kartu Kredit`, `Kartu Debit`, `Credit Card`, `Debit Card` |
| `IBAN` | an IBAN that passes the mod-97 check | `GB82 WEST 1234 5698 7654 32` |
| `PHONE` | Indonesian mobile numbers, `+` numbers and numbers of 11 digits that start with `07` or `09`, with or without a label; other numbers after a phone label or a phone word, also in a sentence | `0812-3456-7890`, `+62 813 5550 1234`, `07400 123456`; `Telp`, `Telepon`, `Tlp`, `Tlpn`, `Telpon`, `Phone`, `Ph`, `HP`, `WA`, `WhatsApp`, `Mobile`, `Mob`, `Landline`, `SMS`, `Fax`, `Handphone`, `Ponsel`, `Telephone`, `Cell`, `Contact No`; `call`, `dial`, `hubungi`, `reach her at` |
| `EMAIL` | any e-mail address | `name@example.com` |
| `ID` | after an identifier label: a number word together with a noun for a person or a personal document, in either order, with other words between them too, and a few short forms; also groups of digits | `CIF`, `No. Nasabah`, `Customer ID`, `Member No`, `Policy No`, `Employee ID`, `No. Karyawan`, `Student number`, `No. Rekam Medis`, `Membership card no`, `Staff ID (new)`; `NIM`, `NIS`, `NRP`, `MRN`, `SSN`; `Staff number: 4410 2213 07` |

Labels match in upper and lower case, with or without dots and a colon. Digits may be grouped by single
spaces, dots or hyphens. A number that fails its check is found only when its label stands before it,
so a 16-digit reference without a label is kept.

After a name label with qualifier words that the rules do not know (`Nama Julukan`), the value is
replaced only when it is a person's name and the whole field. A label that names something else is
never a value: `Nama Bank`, `Nama Produk`, `Company name`, `File name` and `IP address` keep their line
unchanged. The words of a label are never replaced themselves: in `Nama Ibu Kandung : Hartini
Wulandari` only the name goes, not `Ibu Kandung`.

After a party or role label the value counts as a name when it is made of capitalised words, holds no
organisation word and ends the field (the end of the line, a comma, a bracket or a wide gap). So
`Bill to: Jonathan Pryce-Adeyemi` is a name, while `Bill to: Northwind Traders Ltd`, `From: Accounts
Payable Team`, `Tenant: see clause 4` and `guardian: A programming pattern` stay as they are. A
capitalised word that is no person after such a label, such as `Customer: Walk-in`, is replaced; the
rules take the over-replacement over a missed name.

When a role label and its name stand in two columns of one row and have no colon between them (a label
`Ship to`, then the gap between two columns, then `Priya Raman`), the name is replaced only when
it is at least two capitalised words, reaches the end of the line and holds no organisation word and no
word that belongs on a label or a column heading. So `Ship to` | `Priya Raman` gives a name, while
`Bill to` | `Order Date`, `Sold to` | `Priya` (one word) and `Contact` | `Support Desk` stay as they are.
Only a gap that the page reader marks counts: `Bill to  Priya Raman`, with two spaces, is kept. Two
capitalised words that are no name, next to a role label, are replaced all the same.

A label may hold the label of a number together with other words or a bracket: `Staff ID (new):
E7731450`, `Passport (renewal): X9921034`, `Parent mobile no: 0361 774 920`, `Rek. Asal: 5501223344`,
`Acct. (EUR): 3318870021`. The value is found only when it is the whole field and has the shape of the
type: `Staff ID (new): E7731450 (see note)`, with a remark after the value, is kept as it is. A label that holds a word
for a date, a period, an amount, a limit, a kind, a status or a number of a document is never a code
label: `Student ID year: 2024`, `Account limit: 7500000`, `Account type: Basic plan`, `Customer order
no: 5521097` and `Phone model: 98765432` keep their line unchanged. An account word in a label or a
column header makes an account in the same way. In a column header a name word or a word for a kind, a
status or a date stops it: the header `Rek. Tujuan` above `7810234567891` gives an account, the headers
`Nama Rekening` above `7810234567` and `Jenis Rek.` above `Tabungan` do not. After an account label a
bank name of up to two words and a number word may stand before the number: `Cek rekening Bank Melati
nomor 1166234578 ya` gives `1166234578`.

An identifier written in groups of two or more digits separated by single spaces, such as `Staff
number: 4410 2213 07`, is found whole when it ends the field. When words follow the first group
(`Customer ID: 1234 12 March 2025`) only the first group is replaced and the rest stays.

A phone number of 7 to 15 digits is found after a phone label or phone word also when a pronoun and a
preposition (or `is`) stand between them: `You can call us on 020 7946 0011 any day`, `Silakan hubungi
saya di 031-7770123`. A number that is no phone number stays: `Call 3 of 20 failed`, `We reached 5000000 customers`, `Dial 0 for the operator`. A number of 11
digits that starts with `07` or `09` and holds at least three different digits is a mobile number
without any label (`Please text 07400 123456 when you arrive`), also in a version string such as
`Version 07400123456`. Ten-digit numbers that start with `0` are found only after a phone word, because
an ISBN-10 or an order number looks the same: `ISBN 0-306-40615-2` and `Order 0711234567 shipped` are
kept. An organisation's number after a phone word is replaced too (`Call 1500200 for help`).

A first name or surname that stands alone in a greeting or a sign-off line is replaced, but only when
the rules found the same person with two or more words elsewhere in the document, and only when every
word of it is a word of that name. With `From: Tomas Reyes <t@example.org>` in the document, `Hello
Tomas,`, `Thanks, Tomas` and a line `Reyes` below `Regards,` are replaced; `Thanks, Mark` is kept, and
so are `Hello Tomas Smith,` (a word that is no part of the name), a line `Marketing` below `Best
regards,` and a sentence such as `Tomas is away until Monday.`. A name found only as a single word
(`Name: Olivia`) proves nothing, so a later `Thanks, Olivia` is kept.

Numbers of a document, such as `Order number: 2026-0417` or `Invoice No: INV-00912`, are kept: only
identifiers of a person are values. A sentence such as `We account for 120000 units sold` is kept too.

A number of 10 to 16 digits printed in groups of four with single spaces, such as `1234 5678 9012`, is
found as an `ACCOUNT` also without a label, unless it is a card, an identity number, a phone number, an
amount or a date.

In a table, a body cell is a value when its column header is one of the labels above and the cell has
the shape of the type. A column that names money (`Debit`, `Kredit`, `Credit`, `Saldo`, `Balance`,
`Jumlah`, `Amount`, `Nominal`, `Nilai`) is never touched.

In a form, a label and its value often stand in separate columns or on separate lines. When a line is
only a label (also a bilingual one such as `Nama / Name` or `Nomor Rekening / Account Number`), the line
on the same row in the block to its right, or else the next line of the same block, or else the first line
of the block directly below it, is read like a cell of a column with that name: it is a value when it
has the shape of the type, and a line such as `Januari 2026` or an amount next to `Nomor Rekening` is
kept. This holds for a label with qualifier
words (`Nama Lengkap`) and for a party or role label (`Bill to:` above `Jonathan Pryce-Adeyemi`), where the
line is a value only when it is a person's name and nothing else.

The page reader splits a page into blocks, and a form often ends up as several of them. Four more
places are read from the position of the blocks on the page, not from new words:

- **A value in the block below its label.** When a label stands alone and has no value beside it or in
  its block, the first line of the block directly below it is its value if the two blocks are close (at
  most one font size apart), start at about the same left edge, the label is not set larger than the
  text below it, and that block has at most three lines. `Cardholder name` above `Lorenzo Vittadini`
  gives a name. After an address label the further lines of that block follow while they read like
  address lines. The line must have the shape of the label's type, has at most 64 characters, no colon
  and no column gap, and is no label itself: a name is two or more capitalised words and the whole line,
  an address has a house number and at most one lower-case word, birth data holds a date, an identifier
  has at least 5 letters and digits, an account at least 6 digits. So a heading above a paragraph, a
  label above another label (`Nama` above `Email`), `Bill to:` above `Payment terms: Net 30` or
  `Northwind Traders Ltd`, and `Name` above a single word keep their lines. A party or role label of
  one word without a colon (`From`) reaches into no other block.
- **Rows of text under a row of headings.** When the reader did not see a table, its rows are lines of
  cells joined by column gaps. A line of two or more cells that holds no digit and has at least one
  heading that names an entity type, with at least two such lines of the same number of cells below it,
  at one left edge and close together, is read as a table: each cell is judged like a cell of its
  column. Under `Nama Anggota`, `Paket` and `Iuran`, the cells `Ferdi Kusnadi` and `Lusi Hartanti` are
  names. A table is read only when every heading is one the rules know or stands above cells that are
  all amounts or numbers; a column of labels below a name heading is a form, not a table, and a column
  of products under `Nama Barang` is no column of names.
- **A row of headings alone is no field.** A label followed across a column gap, without a colon, by a
  cell that holds no digit and is itself a heading the rules know is not a value: in the line
  `Nama Anggota`, `Paket`, `Iuran` the cell `Paket` is kept. A value after the gap (`Nama Lengkap`, gap,
  `Siti Rahmawati`) is replaced as before.
- **A label joined to its value by one space.** The reader writes a narrow gap between two columns as one
  space. In a stack of field rows (a line directly above or below is a known label followed by a colon
  or a column gap), a name or address label of one to three words followed by one space gives the rest
  as its value: `Name Odalys Brennan` next to `DOB`, gap, `21/06/1990` and
  `Address 7 Alder Street, Exampleton 0215` give a name and an address. The name must be two or more
  capitalised words that fill the rest of the cell and hold no organisation word and no word of a label
  or heading; the address starts with a house number and a capitalised word and has at most 64
  characters; nothing follows it except cells that each start with a label. A line of a table of
  contents (`Name Mangling Rules`, gap, `45`) and a sentence (`Name of the applicant as on the passport`)
  are kept. These four places need the position of a block, so they do not apply to an EPUB.

**Kept by design:** amounts, dates outside birth data, organisation names and transaction
descriptions. Amounts such as `1.250.000,00` and dates such as `05/12/2026` are never values, so the
figures of a statement stay usable. The price is that a counterparty named in a description stays
unless it is also found somewhere with a label.

## Placeholders

A value becomes `<TYPE_n>`, for example `<PERSON_1>` or `<ACCOUNT_2>`, numbered from 1 per type in the
order of first appearance. The same value always gets the same placeholder: names are compared
without regard to case and spacing, and numbers also without regard to dots, hyphens and spaces, so
`Budi Contoh` and `BUDI CONTOH`, or `3273 0145 0995 0003` and `3273014509950003`, are one value.

A value found once is replaced at every other place where it stands as a whole word or number, also in
a transaction description that has no label: `TRANSFER KE BUDI CONTOH` becomes `TRANSFER KE <PERSON_1>`.
This applies to values of at least 4 letters or digits; a shorter value is replaced only where it was
found, and `Budiman` is not touched when `Budi` was found. The output counts the short values in its
last `not_checked` line, for example `1 short value (under 4 letters or digits) replaced only where it
was found`.

A Markdown or HTML renderer may treat `<PERSON_1>` as a tag and hide it. In the raw text, in the
output of the lookups and in the pack files the placeholder is there. Keep placeholders as they are
in notes: the same placeholder is the same value, and a reader can follow a person through the
document without knowing who it is.

## The redacted job and the source job

`redact` leaves the source job as it is and writes a **redacted job** beside it, with its own id (see
[the reference](../reference/redact.md#the-redacted-job)). It has the same pages, blocks, block ids,
tables and sections, with placeholders in every text a lookup prints: block text, table cells, column
names, section titles and caption names. `toc`, `page`, `section`, `table`, `search` and `export` work
on it as on any job:

```text
$ analyze-document-axi search 8ebc "Jane Sample"
message: 0 matches for Jane Sample
$ analyze-document-axi search 8ebc "<PERSON_1>"
count: 2 of 2 total
```

The citations are the source job's, so a note written from the redacted pack can be checked against the
source by whoever may read it. The redacted job holds no path, file name, hash, title or author of the
source document: a file name such as `statement_Budi_Contoh.pdf` often holds the very name that was
removed, so the redacted job calls itself `redacted-<8 characters>.pdf`. The pack that `export` writes
from it says on its `index.md` that it is a redacted copy, which detectors ran and what was not checked.

`figure <redacted job> <block-id> --image` is refused: a crop is rendered from the original page and would
show what was redacted. Use the redacted PDF below for a picture.

The **source job still holds the original text** in its `blocks.json`. The tool never deletes it. If
the originals must not stay in the store, delete the folder `jobs/<source job id>` of the store yourself
after you have written the redacted PDF you need; the redacted job keeps working without it. Give an
agent the id of the redacted job only, and do not let it read the source job or the map.

## The map

`redaction.json` in the source job folder lists each placeholder with its type, original value, detectors,
score and number of places, so that you can audit what was replaced. It is written only there. The output
of `redact` names its path and nothing of its content, no command prints it and no lookup reads it. It
holds originals: treat it like the source job.

## The redacted PDF

```text
analyze-document-axi redact 4fb141db --pdf-out redacted.pdf
```

writes a copy of the indexed PDF in which the text of every detected value is removed from the page
content, not only covered, and a black box marks its place. The label before a removed name stays,
and so do the lines above and below. It needs the original PDF: the file at the path stored at
indexing, or the one you name with `--pdf`, with the same SHA-256 as the indexed file. The source PDF
is never changed.

- **Removed from the file:** the title, author and other metadata, XML metadata, bookmarks, links,
  annotations and comments, form fields, embedded and attached files and earlier revisions. The output
  counts each kind under `removed`.
- **Verified after writing:** the tool reads the new file again, searches its text layer page by page,
  its metadata and every object and stream for every detected value, and checks that none of the items
  above is left. If one is, it deletes the file and exits with code 1 with counts only.
- **Not verified:** text inside embedded images and text drawn as curves. Pixels under a box are
  blanked, but nothing reads an image, so `images_not_inspected` tells you how many images the file has.
  `fallback_boxes` counts the boxes that had to cover a whole cell or block because the exact place of
  a value was not found.

## Finding names in free text with `--model`

```text
analyze-document-axi redact 4fb141db --model
```

adds a local token-classification model to the rules. It finds names and addresses in running text
that has no label, and the union of both detectors is replaced. It needs the optional extra `redact`
and the model files in the models folder (`ANALYZE_DOCUMENT_AXI_MODELS`, by default
`~/.analyze-document-axi/models`); the tool never downloads a model, and it checks the files against the
pinned hashes before it loads them. The model runs offline. Without the extra or the files the command
fails with exit code 1 before anything is written, and a help line names the command that installs them.
Without `--model` the output says that the rules do not find names and addresses in running text nor
values under a label they do not know, and ends with a help line that holds the command. A model may miss
a name too, and the output says so. One redacted job exists per source document:
`redact` and `redact --model` write the same job, the later run replacing the earlier one.

## What is not checked

- **Text inside images and figures,** and text drawn as curves. A scan is refused by `index`; a page of
  text and pictures is redacted for its text only.
- **Names and addresses in running text.** Rules alone find no name and no address in a letter, a
  message, an agreement or the description of a transaction, unless a label, a role or an e-mail address
  stands next to it. This is what `--model` is for; any name that the model misses stays as well.
- **Amounts, dates, organisation names and transaction descriptions** are kept by design. A merchant or
  a counterparty that identifies a person stays.
- **Re-identification.** A job title, a rare transaction or a unique date can point to a person without
  being a value that was replaced.
- **The source job and the map,** which hold the originals.

`not_checked` in every output lists what applied to that run. Over-redaction is accepted: a line that
starts with a street word, such as the bank's own address, or a 16-digit reference that happens to have
a valid NIK structure, may be replaced. Review the redacted job with `page` before you hand it on.

## How well it works

Five sets of invented documents measure the rules: 4 documents with 40 values (34 with a label, 6 in
running text), 4 other documents with 40 values (34 and 6), 6 documents with 34 values (22 with a
label, 12 in running text), 12 documents with 97 values (68 with a label, in a table column or with a
telling shape, 29 in running text) and 24 documents with 216 values (150 and 66). Each document is a PDF
that goes through `index` and `redact`; a value is *left* when it still stands whole in the redacted
job. The last column counts the pieces of ordinary text (field names, amounts, dates) that should stay
(160, 173, 56, 136 and 448) and how many do.

| Set | Detectors | Labelled values left | Running text left | Text kept |
|---|---|---|---|---|
| 1 (4 documents) | rules | 0 of 34 | 6 of 6 | 160 of 160 |
| 1 | rules and model | 0 of 34 | 0 of 6 | 160 of 160 |
| 2 (4 documents) | rules | 0 of 34 | 6 of 6 | 173 of 173 |
| 2 | rules and model | 0 of 34 | 0 of 6 (1 in part) | 173 of 173 |
| 3 (6 documents) | rules | 0 of 22 | 12 of 12 | 56 of 56 |
| 3 | rules and model | 0 of 22 | 1 of 12 | 55 of 56 |
| 4 (12 documents) | rules | 0 of 68 | 11 of 29 | 136 of 136 |
| 4 | rules and model | 0 of 68 | 2 of 29 | 135 of 136 |
| 5 (24 documents) | rules | 11 of 150 | 31 of 66 | 443 of 448 |
| 5 | rules and model | 2 of 150 | 7 of 66 | 435 of 448 |

In sets 1 to 4 the rules leave no value that has a label. In sets 1 to 3 they leave every name or
address in running text; in set 4 they find 18 of its 29 values in running text, and the 11 that stay
are 8 addresses, a birth detail, an identifier and a name. In set 5 they leave 11 of the 150 values
that have a label, a column or a telling shape and 31 of the 66 in running text; 5 of the 448 pieces of
ordinary text are replaced, and 4 replaced values are no value of the set. With the model, one of the
24 values in running text of sets 1 to 3 stays whole and one more stays in part, two of the 29 of set 4
stay whole, and one piece of ordinary text in each of sets 3 and 4 is replaced; in set 5 the model
leaves 9 of all 216 values and replaces 13 pieces of ordinary text. **All five sets were used to write the rules (sets 4 and 5 were written first as tests on
documents nobody had seen, and their misses then shaped the rules), so their numbers do not show how
the rules do on new documents.** A label that a form uses and the rules do not know is not found; look at
the redacted job before you share it. The model rows come from one run on a GPU and may differ a little
between runs.

The last result on unseen documents is the first run on set 5, made when its documents had not been
seen: the rules missed 20 of 150 values that have a label, a column or a telling shape (1 more stayed
in part) and, with `--model`, 10 of 216 values in all. Typical misses were a name on the line below its label
(`Bill to:`), a whole column of names under a header the rules do not know, and a label such as
`Deliver to:`. The model also replaced more ordinary text: 434 of 448 pieces stayed, against 442 with
the rules alone. That check was made before the rules for the block below a label, rows of text under
headings and a label joined by one space were added, and no newer check on unseen documents exists.

## Use with an agent

The installed [Agent Skill](agents.md) tells an agent to run `redact <job>` before it reads a document
that holds personal data, to read only the redacted job, to keep placeholders as they are, never to
open the map or the source job, and to pass the `not_checked` lines on to you.
