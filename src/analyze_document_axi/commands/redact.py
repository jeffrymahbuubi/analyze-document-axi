"""`redact <job>`: write a redacted copy of an indexed PDF, and optionally a redacted PDF.

Order (design D16): usage, job, model availability, detect, self-check, the PDF (if asked) with its
verification, then the redacted job, then the map. A failure before the last two steps leaves the
store as it was. No output, error or help line holds a detected value; the map is only named.
The PDF library and the model libraries are imported only in the branches that need them.
"""

import argparse
import re
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from time import perf_counter
from typing import Any, cast

from analyze_document_axi.contracts import (
    Block,
    CliError,
    Manifest,
    PageRecord,
    Payload,
    RedactionInfo,
    source_format,
)
from analyze_document_axi.output import BIN, MAX_HELP_LINES, command_line
from analyze_document_axi.redact.apply import redact_artifacts, strings_of
from analyze_document_axi.redact.jobs import (
    MAP_FILE,
    checkable_values,
    counts_by_type,
    redacted_job,
    redacted_manifest,
    redacted_name,
    redaction_info,
    write_map,
    write_redacted_job,
)
from analyze_document_axi.redact.leak import measure
from analyze_document_axi.redact.resolve import resolve
from analyze_document_axi.redact.rules import RulesDetector
from analyze_document_axi.redact.types import (
    ENTITY_TYPES,
    MIN_PROPAGATE,
    Detector,
    Entity,
    Span,
    Unit,
)
from analyze_document_axi.redact.units import units_of
from analyze_document_axi.store import Job, file_sha256, open_job

SUMMARY = "Write a redacted copy of an indexed document: sensitive values become placeholders"
NOTE = "no detector finds everything: review the result before you share it"
_PDF_KEYS = (
    "file",
    "pages",
    "boxes",
    "fallback_boxes",
    "removed",
    "images_not_inspected",
    "verify",
)

_PLACEHOLDER = re.compile(rf"<(?:{'|'.join(ENTITY_TYPES)})_\d+>")
_BREAK = "\x00"  # a placeholder becomes this, so that no value matches across it

_EXAMPLES = f"""\
examples:
  {BIN} redact 3f2a9c01
  {BIN} redact 3f2a9c01 --pdf-out redacted.pdf
  {BIN} redact 3f2a9c01 --model
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Find names, accounts, cards, identity numbers, phone numbers, e-mail addresses and "
        "addresses in an indexed PDF or EPUB and write a redacted job in which each is a "
        "placeholder such as <PERSON_1>. Rules find what has a label, a checksum or a fixed "
        "shape; --model is advised for documents with personal data, because it also finds most "
        "names and addresses in free text and under labels the rules do not know. The output "
        "holds counts only, never a value."
    )
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument(
        "--model",
        action="store_true",
        help="also run the local model, advised for documents with personal data (needs the extra "
        "`redact`)",
    )
    parser.add_argument(
        "--pdf-out",
        default=None,
        metavar="FILE",
        help="also write a redacted PDF (PDF jobs only; text removed, black boxes); ends in .pdf",
    )
    parser.add_argument(
        "--pdf",
        default=None,
        metavar="PATH",
        help="the indexed PDF to read instead of the stored path (needs --pdf-out)",
    )
    parser.add_argument("--force", action="store_true", help="replace an existing --pdf-out file")


def not_checked_lines(*, model: bool, short: int = 0, positions: bool = True) -> list[str]:
    """What no detector looked at, in the order of the output; `short` is the number of values
    too short to be replaced elsewhere or searched for; `positions` is False for an EPUB job,
    whose blocks have no positions, so a label beside or above a value is not matched."""
    names = (
        "names and addresses are found by a model, which may miss some"
        if model
        else "names and addresses without a label (the rules do not find them in running text) and "
        "values under a label the rules do not know; --model is advised for documents with "
        'personal data and needs the extra "redact"'
    )
    lines = [
        names,
        *([] if positions else ["labels beside or above a value (an EPUB has no positions)"]),
        "text inside images and figures",
        "amounts, dates, organisation names and transaction descriptions are kept by design",
    ]
    if short == 1:
        lines.append(
            f"1 short value (under {MIN_PROPAGATE} letters or digits) replaced only where it "
            f"was found"
        )
    elif short:
        lines.append(
            f"{short} short values (under {MIN_PROPAGATE} letters or digits) replaced only "
            f"where found"
        )
    return lines


def run(args: argparse.Namespace) -> Payload:
    started = perf_counter()
    out = _check_usage(args)
    job = open_job(args.job)
    manifest = job.manifest()
    _refuse_redacted(job, manifest)
    epub = source_format(manifest) == "epub"
    if epub and out is not None:
        raise CliError(
            f"--pdf-out needs a PDF job; job {job.id} was indexed from an EPUB",
            help=[
                f"A redacted PDF needs a PDF source: run `{BIN} redact {job.id}` for a redacted "
                f"job of the EPUB"
            ],
        )
    pdf_path = _check_output(args, job, manifest, out) if out is not None else None
    model = _load_model() if args.model else None

    pages, blocks, sections = job.pages(), job.blocks(), job.sections()
    detectors: list[Detector] = [RulesDetector()] if model is None else [RulesDetector(), model]
    units = units_of(blocks, sections)
    entities = resolve(units, _detect(units, detectors))
    new_blocks, new_sections = redact_artifacts(blocks, sections, entities)
    names = [d.name for d in detectors]
    values, short = checkable_values(entities)
    info = redaction_info(
        job.id,
        entities,
        detectors=names,
        model=None if model is None else model.pin,
        not_checked=not_checked_lines(model=model is not None, short=short, positions=not epub),
    )
    new_manifest = redacted_manifest(manifest, job.id, info, seconds=0.0)
    texts = [*strings_of(new_blocks, new_sections), *_manifest_strings(new_manifest, pages)]
    leaks = measure([_PLACEHOLDER.sub(_BREAK, text) for text in texts], values)
    if leaks.complete:
        raise CliError(
            f"self-check failed: {leaks.complete} of {leaks.values} detected values would still "
            f"stand in the redacted job",
            help=["Nothing was written: the store is as it was before this run"],
        )

    pdf: dict[str, Any] | None = None
    if out is not None and pdf_path is not None:
        pdf = _write_pdf(pdf_path, out, pages, blocks, entities)

    target = redacted_job(str(manifest["source"]["sha256"]))
    new_manifest["seconds"] = round(perf_counter() - started, 2)
    write_redacted_job(target, new_manifest, pages, new_blocks, new_sections)
    write_map(job, target.id, entities, info)
    return _payload(job, target, entities, units, info, pdf, leaks.values, leaks.partial, epub)


# --- checks before anything is read or written -------------------------------------------------


def _usage(message: str, help_line: str) -> CliError:
    return CliError(message, help=[help_line], code=2)


def _check_usage(args: argparse.Namespace) -> Path | None:
    """Every usage error that needs no job; returns the `--pdf-out` path."""
    if args.pdf_out is None:
        if args.pdf is not None:
            raise _usage(
                "--pdf needs --pdf-out",
                f"Run `{BIN} redact {args.job} --pdf-out <file>.pdf --pdf <path>`",
            )
        return None
    if not str(args.pdf_out).lower().endswith(".pdf"):
        raise _usage(
            f"--pdf-out must name a .pdf file, got {args.pdf_out!r}",
            f"Run `{BIN} redact {args.job} --pdf-out <file>.pdf`",
        )
    return Path(args.pdf_out).expanduser().absolute()


def _refuse_redacted(job: Job, manifest: Manifest) -> None:
    info = manifest.get("redaction")
    if info is None:
        return
    source = info["source_job"]
    raise CliError(
        f"job {job.id} is itself a redacted job: redact the document it was made from",
        help=[f"Run `{BIN} redact {source}` to write the redacted job again"],
    )


def _same_file(first: Path, second: Path) -> bool:
    try:
        if first.exists() and second.exists():
            return first.samefile(second)
    except OSError:
        pass
    return first.resolve() == second.resolve()


def _check_output(args: argparse.Namespace, job: Job, manifest: Manifest, out: Path) -> Path:
    """Checks for `--pdf-out`; returns the PDF to read. Nothing is read or written yet."""
    stored = Path(str(manifest["source"]["path"])).expanduser()
    given = None if args.pdf is None else Path(args.pdf).expanduser()
    for source in (stored, given):
        if source is not None and _same_file(out, source):
            raise _usage(
                f"--pdf-out names the source PDF ({out.name}); the source is never changed",
                f"Run `{BIN} redact {job.id} --pdf-out <another file>.pdf`",
            )
    if out.is_dir():
        raise _usage(
            f"--pdf-out is a folder: {out}",
            f"Run `{BIN} redact {job.id} --pdf-out <file>.pdf`",
        )
    if out.exists() and not args.force:
        raise CliError(
            f"{out} exists",
            help=[
                "Run `"
                + command_line(["redact", job.id, "--pdf-out", str(args.pdf_out), "--force"])
                + "` to replace it"
            ],
        )
    return _source_pdf(args, job, manifest, out)


def _source_pdf(args: argparse.Namespace, job: Job, manifest: Manifest, out: Path) -> Path:
    """The PDF to read: it must exist and be the file that was indexed."""
    path = Path(args.pdf if args.pdf is not None else manifest["source"]["path"]).expanduser()
    command = command_line(["redact", job.id, "--pdf-out", str(args.pdf_out), "--pdf", "<path>"])
    if not path.is_file():
        raise CliError(
            f"the PDF is not at {path}",
            help=[f"Run `{command}` with the path of the indexed PDF"],
        )
    if file_sha256(path) != manifest["source"]["sha256"]:
        raise CliError(
            f"the file at {path} differs from the indexed one (its sha256 is not the one "
            f"recorded at indexing)",
            help=[
                f"Run `{command}` with the file that was indexed",
                f"Run `{BIN} index {path}` to index this file as a new job",
            ],
        )
    return path


def _load_model() -> Detector:
    from analyze_document_axi.redact.model import load_detector

    return load_detector()


# --- detection and the self-check ---------------------------------------------------------------


def _detect(units: Sequence[Unit], detectors: Sequence[Detector]) -> list[list[Span]]:
    """The spans of every detector, joined per unit (the union of the detectors)."""
    merged: list[list[Span]] = [[] for _ in units]
    for detector in detectors:
        for target, found in zip(merged, detector.detect(units), strict=True):
            target.extend(found)
    return merged


def _manifest_strings(manifest: Manifest, pages: Sequence[PageRecord]) -> Iterator[str]:
    """Every string of the redacted manifest and every page label."""
    yield from _strings(manifest)
    for page in pages:
        if page["label"] is not None:
            yield page["label"]


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in cast(Mapping[object, object], value).values():
            yield from _strings(item)
    elif isinstance(value, list | tuple):
        for item in cast(Sequence[object], value):
            yield from _strings(item)


# --- the redacted PDF --------------------------------------------------------------------------


def _write_pdf(
    source: Path,
    out: Path,
    pages: Sequence[PageRecord],
    blocks: Sequence[Block],
    entities: Sequence[Entity],
) -> dict[str, Any]:
    from analyze_document_axi.redact.pdf_out import write_redacted_pdf

    out.parent.mkdir(parents=True, exist_ok=True)
    fields = write_redacted_pdf(source, out, pages, blocks, entities)
    fields.setdefault("file", str(out))
    ordered = {key: fields[key] for key in _PDF_KEYS if key in fields}
    ordered.update({key: value for key, value in fields.items() if key not in ordered})
    return ordered


# --- the output --------------------------------------------------------------------------------


def _payload(
    job: Job,
    target: Job,
    entities: Sequence[Entity],
    units: Sequence[Unit],
    info: RedactionInfo,
    pdf: dict[str, Any] | None,
    values: int,
    fragments: int,
    epub: bool = False,
) -> Payload:
    occurrences = sum(len(entity.occurrences) for entity in entities)
    per_type = counts_by_type(entities)
    rows: list[dict[str, Any]] = [
        {
            "type": kind,
            "values": per_type[kind],
            "occurrences": sum(len(e.occurrences) for e in entities if e.type == kind),
        }
        for kind in ENTITY_TYPES
        if kind in per_type
    ]
    kinds = [unit.kind for unit in units]
    data: dict[str, Any] = {
        "job": job.id,
        "file": redacted_name(job.id, "epub" if epub else "pdf"),
        "redacted_job": target.id,
        "detectors": "+".join(info["detectors"]),
        "entities": len(entities),
        "occurrences": occurrences,
        "types": rows,
        "checked": (
            f"text of {kinds.count('block')} blocks, {kinds.count('cell')} table cells "
            f"and {kinds.count('section')} section titles"
        ),
        "not_checked": info["not_checked"],
        "self_check": f"0 of {values} values found in the redacted job",
        "fragments_left": fragments,
        "map": str((job.dir / MAP_FILE).absolute()),
    }
    if pdf is not None:
        data["pdf"] = pdf
    data["note"] = NOTE
    help_lines = [
        f"Run `{BIN} page {target.id} --page 1` to read the first page of the redacted job",
        f"Run `{BIN} export {target.id} --out <dir>` to write a Markdown pack of it",
    ]
    if entities:
        help_lines.append(
            f'Run `{BIN} search {target.id} "<{entities[0].type}_1>"` to find where a value stood'
        )
    if pdf is None and not epub:
        help_lines.append(
            f"Run `{BIN} redact {job.id} --pdf-out <file>.pdf` to write a redacted PDF"
        )
    if "model" not in info["detectors"]:
        help_lines.append(
            f"Run `{BIN} redact {job.id} --model`, advised for documents with personal "
            f"data: it also looks for names and addresses in running text and under other labels "
            f'(needs the extra "redact")'
        )
        del help_lines[: max(0, len(help_lines) - MAX_HELP_LINES)]  # the first line makes room
    return Payload(data=data, rows_key="types", total=len(rows), help=help_lines)
