# Redacting a document

`redact` writes a copy of an indexed document in which names, account numbers, cards, identity
numbers, phone numbers, e-mail addresses and addresses are replaced by placeholders, so that you or
your agent can read the document without the people in it. It works on the stored text, needs no
model by default and prints counts only. The flags and the output are in the
[`redact` reference](../reference/redact.md).

```text
analyze-document-axi index statement.pdf
analyze-document-axi redact 4fb141db
analyze-document-axi page 8ebc --page 1
```

**No detector finds everything.** The rules below find what has a label, a checksum or a fixed shape.
They miss a name that stands alone in a sentence, and nothing reads text that is part of a picture.
Read the `not_checked` lines of every run and look at the result before you share it.

## What is found by the rules

| Type | Found | Examples of what is matched |
|---|---|---|
| `PERSON` | after a name label or a title | `Nama`, `Nasabah`, `Atas Nama`, `a.n.`, `Name`, `Account Holder`, `Customer Name`, `Kepada Yth`, `Dear`; `Bapak`, `Ibu`, `Bpk.`, `Sdr.`, `Mr.`, `Mrs.`, `Ms.` |
| `ADDRESS` | after an address label, with the lines that follow it in the block; a line that starts with a street word | `Alamat`, `Address`, `Domisili`; `Jl.`, `Jalan`, `Gg.`, `Gang` |
| `BIRTH` | after a birth label | `Tempat/Tgl Lahir`, `Tanggal Lahir`, `TTL`, `Date of Birth`, `DOB` |
| `NIK`, `KK`, `NIP`, `NPWP`, `PASSPORT` | after their label; a 16-digit NIK with a valid structure and a punctuated NPWP also without one | `NIK`, `No. KTP`, `National ID`, `No. KK`, `NIP`, `NPWP`, `Tax ID`, `Paspor`, `Passport`; `01.234.567.4-901.000` |
| `ACCOUNT` | after an account label (at most two words, such as a bank name, may stand between), also masked | `No. Rekening`, `Nomor Rekening`, `No. Rek`, `Rekening`, `Account No`, `Account Number`, `A/C`, `Virtual Account`; `******7890` |
| `CARD` | 13 to 19 digits that pass the Luhn check, with or without a label; after a card label | `No. Kartu`, `Card No` |
| `IBAN` | an IBAN that passes the mod-97 check | `GB82 WEST 1234 5698 7654 32` |
| `PHONE` | Indonesian mobile numbers and `+` numbers, with or without a label; other numbers after a phone label | `0812-3456-7890`, `+62 813 5550 1234`; `Telp`, `Telepon`, `Tel`, `Phone`, `HP`, `WA`, `WhatsApp`, `Mobile`, `Fax` |
| `EMAIL` | any e-mail address | `name@example.com` |
| `ID` | after an identifier label | `CIF`, `No. Nasabah`, `Customer No`, `Customer ID`, `No. Pelanggan`, `Member No`, `No. Polis` |

Labels match in upper and lower case, with or without dots and a colon. Digits may be grouped by single
spaces, dots or hyphens. A number that fails its check is found only when its label stands before it,
so a 16-digit reference without a label is kept.

A number of 10 to 16 digits printed in groups of four with single spaces, such as `1234 5678 9012`, is
found as an `ACCOUNT` also without a label, unless it is a card, an identity number, a phone number, an
amount or a date.

In a table, a body cell is a value when its column header is one of the labels above and the cell has
the shape of the type. A column that names money (`Debit`, `Kredit`, `Credit`, `Saldo`, `Balance`,
`Jumlah`, `Amount`, `Nominal`, `Nilai`) is never touched.

In a form, a label and its value often stand in separate columns or on separate lines. When a line is
only a label (also a bilingual one such as `Nama / Name` or `Nomor Rekening / Account Number`), the line
on the same row in the block to its right, or else the next line of the same block, is read like a cell
of a column with that name: it is a value when it has the shape of the type, and a line such as
`Januari 2026` or an amount next to `Nomor Rekening` is kept.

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
A model may miss a name too, and the output says so. One redacted job exists per source document:
`redact` and `redact --model` write the same job, the later run replacing the earlier one.

## What is not checked

- **Text inside images and figures,** and text drawn as curves. A scan is refused by `index`; a page of
  text and pictures is redacted for its text only.
- **Names and addresses without a label** when only the rules ran, and any name that a model misses.
- **Amounts, dates, organisation names and transaction descriptions** are kept by design. A merchant or
  a counterparty that identifies a person stays.
- **Re-identification.** A job title, a rare transaction or a unique date can point to a person without
  being a value that was replaced.
- **The source job and the map,** which hold the originals.

`not_checked` in every output lists what applied to that run. Over-redaction is accepted: a line that
starts with a street word, such as the bank's own address, or a 16-digit reference that happens to have
a valid NIK structure, may be replaced. Review the redacted job with `page` before you hand it on.

## Use with an agent

The installed [Agent Skill](agents.md) tells an agent to run `redact <job>` before it reads a document
that holds personal data, to read only the redacted job, to keep placeholders as they are, never to
open the map or the source job, and to pass the `not_checked` lines on to you.
