"""`figure <job> [block-id]`: list the figures of an indexed document, or read one with its caption.

`--image` renders the figure's region of the original PDF to a PNG, or copies the image entry of
the original EPUB unchanged. It is the only lookup that reads the source file, and the PDF library
is imported only in the PDF branch.
"""

import argparse
from pathlib import Path
from typing import Any

from analyze_document_axi import safe_files
from analyze_document_axi.contracts import (
    EXTRACT_SCHEMA,
    Block,
    CaptionInfo,
    CliError,
    FigureInfo,
    Manifest,
    Payload,
    source_format,
)
from analyze_document_axi.output import BIN
from analyze_document_axi.store import Job, file_sha256, open_job
from analyze_document_axi.view import (
    block_label,
    figure_place_fields,
    int_at_least,
    locator_fields,
)

SUMMARY = "List the figures of an indexed document, or read one figure and get its image"
DEFAULT_LIMIT = 200
DEFAULT_DPI = 150
MIN_DPI = 72
MAX_DPI = 300
MARGIN = 4.0  # points of page around the figure in a crop
LIST_CAPTION_WIDTH = 80  # characters of the caption in the list
ONE_CAPTION_WIDTH = 600  # characters of the caption of one figure
DPI_MESSAGE = "--dpi applies to PDF figures; an EPUB figure is copied as the image file it is"

_EXAMPLES = f"""\
examples:
  {BIN} figure 3f2a9c01
  {BIN} figure 3f2a9c01 b4e1c0a97d21
  {BIN} figure 3f2a9c01 b4e1c0a97d21 --image --dpi 200
"""


def configure(parser: argparse.ArgumentParser) -> None:
    parser.epilog = _EXAMPLES
    parser.description = (
        "Without a block id: list the figures in document order. With the full block id of a "
        "figure: its page, box, size and caption. With --image the figure's region of the "
        "original PDF is also rendered to a PNG file (the PDF must be the indexed file). On an "
        "EPUB job a figure shows its image file instead of a box, and --image copies that file "
        "unchanged (the EPUB must be the indexed file)."
    )
    parser.add_argument("job", help="job id or a unique prefix of at least 4 characters")
    parser.add_argument(
        "block_id", nargs="?", default=None, help="full id of a figure block (see `figure <job>`)"
    )
    parser.add_argument(
        "--image",
        action="store_true",
        help="render the figure to a PNG, or copy an EPUB figure's image file "
        "(default: figures/<block id>.<ext> in the job folder)",
    )
    parser.add_argument(
        "--out",
        default=None,
        metavar="PATH",
        help="file to write instead (a PNG ends in .png; an EPUB image keeps its own type)",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=None,
        metavar="N",
        help=f"resolution of the PNG, {MIN_DPI} to {MAX_DPI} (default {DEFAULT_DPI})",
    )
    parser.add_argument(
        "--pdf",
        "--source",
        dest="pdf",
        default=None,
        metavar="PATH",
        help="the PDF or EPUB to read instead of the path stored at indexing (same file contents)",
    )
    parser.add_argument(
        "--limit",
        type=int_at_least(1),
        default=None,
        metavar="N",
        help=f"figures to list (default {DEFAULT_LIMIT}; list form only)",
    )
    parser.add_argument(
        "--offset",
        type=int_at_least(0),
        default=None,
        metavar="N",
        help="figures to skip (default 0; list form only)",
    )


def _usage(message: str, help_line: str) -> CliError:
    return CliError(message, help=[help_line], code=2)


def _check_usage(args: argparse.Namespace) -> None:
    """Every usage error, before any file is read."""
    block_id: str | None = args.block_id
    list_help = f"Run `{BIN} figure {args.job}` to list the figures and their ids"
    if block_id is None:
        if args.image or args.out is not None or args.dpi is not None or args.pdf is not None:
            raise _usage("--image, --out, --dpi and --pdf need the block id of a figure", list_help)
        return
    if args.limit is not None or args.offset is not None:
        raise _usage(
            "--limit and --offset page the list of figures; they cannot be combined with a "
            "block id",
            f"Run `{BIN} figure {args.job} --limit 10` to page the list of figures",
        )
    if not args.image:
        for flag, value in (("--out", args.out), ("--dpi", args.dpi), ("--pdf", args.pdf)):
            if value is not None:
                raise _usage(
                    f"{flag} needs --image",
                    f"Run `{BIN} figure {args.job} {block_id} --image {flag} <value>` "
                    f"to render the figure",
                )
        return
    if _is_epub_job(str(args.job)):
        if args.dpi is not None:
            raise _usage(DPI_MESSAGE, f"Run `{BIN} figure {args.job} {block_id} --image`")
        return
    if args.out is not None and not str(args.out).lower().endswith(".png"):
        raise _usage(
            f"--out must name a .png file, got {args.out!r}",
            f"Run `{BIN} figure {args.job} {block_id} --image --out <name>.png`",
        )
    if args.dpi is not None and not MIN_DPI <= args.dpi <= MAX_DPI:
        raise _usage(
            f"--dpi must be from {MIN_DPI} to {MAX_DPI}, got {args.dpi}",
            f"Run `{BIN} figure {args.job} {block_id} --image --dpi {DEFAULT_DPI}`",
        )


def _is_epub_job(reference: str) -> bool:
    """True when the job exists and was indexed from an EPUB; any other case is left to the
    command, which reports a missing job as before."""
    try:
        return source_format(open_job(reference).manifest()) == "epub"
    except (CliError, OSError, ValueError):
        return False


def run(args: argparse.Namespace) -> Payload:
    _check_usage(args)
    if args.block_id is None:
        return _list(args)
    return _one(args, str(args.block_id))


# --- shared --------------------------------------------------------------------------------------


def _clip(text: str, width: int) -> str:
    """`text` with white space collapsed, cut to `width` characters (ending in `...` when cut)."""
    words = " ".join(text.split())
    return words if len(words) <= width else words[: width - 3] + "..."


def _info(block: Block) -> FigureInfo:
    """The `figure` record of a figure block (`_find` and the list filter only pass those)."""
    if "figure" not in block:
        raise CliError(
            f"block {block['id']} holds no figure record",
            help=[f"Run `{BIN} index <pdf> --force` to extract the document again"],
        )
    return block["figure"]


def _info_caption(block: Block) -> CaptionInfo:
    if "caption" not in block:
        raise CliError(
            f"block {block['id']} holds no caption record",
            help=[f"Run `{BIN} index <pdf> --force` to extract the document again"],
        )
    return block["caption"]


def _captions(blocks: list[Block]) -> dict[str, Block]:
    return {b["id"]: b for b in blocks if b["kind"] == "caption"}


# --- list form -----------------------------------------------------------------------------------


def _list(args: argparse.Namespace) -> Payload:
    job = open_job(args.job)
    manifest = job.manifest()
    limit: int = DEFAULT_LIMIT if args.limit is None else args.limit
    offset: int = 0 if args.offset is None else args.offset
    blocks = job.blocks()
    found = [b for b in blocks if b["kind"] == "figure" and "figure" in b]
    data: dict[str, Any] = {
        "job": job.id,
        "file": manifest["source"]["name"],
        "source": str(job.path("blocks").absolute()),
    }
    if not found:
        data["message"] = "0 figures found (no block of this document is a figure)"
        help_lines = [f"Run `{BIN} page {job.id} --page 1` to read the first page"]
        if source_format(manifest) == "pdf" and manifest["extract_schema"] < EXTRACT_SCHEMA:
            help_lines.append(
                f"Run `{BIN} index <pdf> --force` to extract it again with figure detection"
            )
        return Payload(data=data, help=help_lines)
    chosen = found[offset : offset + limit]
    if not chosen:
        data["message"] = f"0 figures from offset {offset} ({len(found)} in total)"
        return Payload(
            data=data, help=[f"Run `{BIN} figure {job.id}` to start from the first figure"]
        )
    captions = _captions(blocks)
    rows: list[dict[str, Any]] = []
    for block in chosen:
        info = _info(block)
        caption = captions.get(info["caption"] or "")
        rows.append(
            {
                "id": block["id"],
                "page": block["page"],
                "name": info["name"] or "",
                "graphics": info["graphics"],
                **figure_place_fields(block),
                "caption": _clip(caption["text"], LIST_CAPTION_WIDTH) if caption else "",
            }
        )
    data["figures"] = rows
    first = chosen[0]
    help_lines = [
        f"Run `{BIN} figure {job.id} {first['id']}` to read that figure with its caption",
        f"Run `{BIN} page {job.id} --page {first['page']}` to read its page",
    ]
    return Payload(data=data, rows_key="figures", total=len(found), offset=offset, help=help_lines)


# --- one figure ----------------------------------------------------------------------------------


def _find(job: Job, blocks: list[Block], block_id: str) -> Block:
    """The figure block with this id; anything else is an error (1)."""
    for block in blocks:
        if block["id"] != block_id:
            continue
        if block["kind"] == "figure" and "figure" in block:
            return block
        help_lines = [f"Run `{BIN} page {job.id} --page {block['page']}` to read its page"]
        caption = block.get("caption")
        # the command follows the kind of the block the caption names, not the caption's type
        # (a table picture is a figure block); a code target keeps the `page` line above
        if block["kind"] == "caption" and caption is not None and caption["target"] is not None:
            named = next((b["kind"] for b in blocks if b["id"] == caption["target"]), None)
            command = named if named is not None else caption["type"]
            if command in ("figure", "table"):
                help_lines.insert(
                    0,
                    f"Run `{BIN} {command} {job.id} {caption['target']}` to read the "
                    f"{command} this caption names",
                )
        help_lines.append(f"Run `{BIN} figure {job.id}` to list the figures")
        raise CliError(
            f"block {block_id} is a {block['kind']} block, not a figure", help=help_lines
        )
    raise CliError(
        f"no block with the id {block_id} in job {job.id} (the whole id is needed)",
        help=[f"Run `{BIN} figure {job.id}` to list the figures and their ids"],
    )


def _refuse_crop_of_redacted(job: Job, manifest: Manifest) -> None:
    """A crop is rendered from the original page: on a redacted job it would show what was
    redacted, so nothing is rendered and the original PDF is not opened (design D20)."""
    info = manifest.get("redaction")
    if info is None:
        return
    if source_format(manifest) == "epub":
        raise CliError(
            f"job {job.id} is redacted: --image would copy an image of the original book, "
            f"which may show what was redacted",
            help=[f"Run `{BIN} figure {job.id}` to list the figures without an image"],
        )
    raise CliError(
        f"job {job.id} is redacted: --image would render the original page and show what was "
        f"redacted",
        help=[
            f"Run `{BIN} redact {info['source_job']} --pdf-out <file>.pdf` to write a redacted PDF",
            f"Run `{BIN} figure {job.id}` to list the figures without an image",
        ],
    )


def _one(args: argparse.Namespace, block_id: str) -> Payload:
    job = open_job(args.job)
    manifest = job.manifest()
    if args.image:
        _refuse_crop_of_redacted(job, manifest)
    blocks = job.blocks()
    block = _find(job, blocks, block_id)
    info = _info(block)
    record = next(p for p in job.pages() if p["page"] == block["page"])
    data: dict[str, Any] = {
        "job": job.id,
        "file": manifest["source"]["name"],
        "figure": block["id"],
        "page": block["page"],
        "label": block_label(block, {record["page"]: record["label"]}),
        **locator_fields(block),
        # the head's `file` is the source file: an EPUB figure's image entry is `entry`
        **{k: v for k, v in figure_place_fields(block, "entry").items() if v},
        "graphics": info["graphics"],
    }
    if block["section"] is not None:
        data["section"] = block["section"]
    caption = _captions(blocks).get(info["caption"] or "")
    if caption is None:
        data["message"] = "this figure has no caption"
    else:
        data["name"] = info["name"] or _info_caption(caption)["name"]
        data["caption"] = {
            "id": caption["id"],
            "page": caption["page"],
            "text": _clip(caption["text"], ONE_CAPTION_WIDTH),
        }
    if args.image and "loc" in block:
        data.update(_copy_image(args, job, manifest, block))
    elif args.image:
        data.update(_render(args, job, block, record["width"] or 0.0, record["height"] or 0.0))
    data["source"] = str(job.path("blocks").absolute())
    help_lines = [f"Run `{BIN} page {job.id} --page {block['page']}` to read its page"]
    loc = block.get("loc")
    if not args.image and (loc is None or "src" in loc):
        action = "render this figure" if loc is None else "copy its image file"
        help_lines.insert(0, f"Run `{BIN} figure {job.id} {block['id']} --image` to {action}")
    help_lines.append(f"Run `{BIN} figure {job.id}` to list the figures")
    return Payload(data=data, help=help_lines)


# --- the crop ------------------------------------------------------------------------------------


def _source_pdf(args: argparse.Namespace, job: Job, block: Block) -> Path:
    """The PDF to crop from: it must exist and be the file that was indexed."""
    manifest = job.manifest()
    path = Path(args.pdf if args.pdf is not None else manifest["source"]["path"]).expanduser()
    command = f"{BIN} figure {job.id} {block['id']} --image"
    if not path.is_file():
        raise CliError(
            f"the PDF is not at {path}",
            help=[f"Run `{command} --pdf <path>` with the path of the indexed PDF"],
        )
    if file_sha256(path) != manifest["source"]["sha256"]:
        raise CliError(
            f"the file at {path} differs from the indexed one (its sha256 is not the one "
            f"recorded at indexing)",
            help=[
                f"Run `{command} --pdf <path>` with the file that was indexed",
                f"Run `{BIN} index {path}` to index this file as a new job",
            ],
        )
    return path


def _crop_box(bbox: list[float], width: float, height: float) -> list[float]:
    """The figure's box widened by `MARGIN` points and clipped to the page."""
    x0, y0, x1, y1 = bbox
    return [
        max(0.0, x0 - MARGIN),
        max(0.0, y0 - MARGIN),
        min(width, x1 + MARGIN),
        min(height, y1 + MARGIN),
    ]


def _render(
    args: argparse.Namespace, job: Job, block: Block, width: float, height: float
) -> dict[str, Any]:
    """Write the PNG of the figure and return the `image`, `image_size` and `dpi` fields."""
    path = _source_pdf(args, job, block)
    dpi: int = DEFAULT_DPI if args.dpi is None else args.dpi
    from analyze_document_axi.pdf.reader import render_region

    png, pixel_width, pixel_height = render_region(
        path, block["page"], _crop_box(block["bbox"], width, height), dpi
    )
    target = (
        Path(args.out).expanduser().absolute()
        if args.out is not None
        else job.dir / "figures" / f"{block['id']}.png"
    )
    try:
        safe_files.write_if_changed(target, png)
    except OSError as exc:
        raise CliError(
            f"cannot write {target}: {exc.strerror or exc}",
            help=[f"Run `{BIN} figure {job.id} {block['id']} --image --out <name>.png`"],
        ) from exc
    return {"image": str(target), "image_size": f"{pixel_width}x{pixel_height}", "dpi": dpi}


# --- the copied image of an EPUB figure -----------------------------------------------------------


def _source_epub(args: argparse.Namespace, job: Job, manifest: Manifest, block: Block) -> Path:
    """The EPUB to copy from: it must exist and be the file that was indexed (sha256 first)."""
    stored = Path(str(manifest["source"]["path"])).expanduser()
    path = Path(args.pdf).expanduser() if args.pdf is not None else stored
    command = f"{BIN} figure {job.id} {block['id']} --image"
    if not path.is_file():
        raise CliError(
            f"the EPUB is not at {path}",
            help=[f"Run `{command} --source <path>` with the path of the indexed EPUB"],
        )
    if file_sha256(path) != manifest["source"]["sha256"]:
        raise CliError(
            f"the file at {path} differs from the indexed one (its sha256 is not the one "
            f"recorded at indexing)",
            help=[
                f"Run `{command} --source <path>` with the file that was indexed",
                f"Run `{BIN} index {path}` to index this file as a new job",
            ],
        )
    return path


def _copy_image(
    args: argparse.Namespace, job: Job, manifest: Manifest, block: Block
) -> dict[str, Any]:
    """Copy the figure's image entry unchanged; return `image`, `media_type` and `bytes`."""
    from analyze_document_axi.epub.container import IMAGE_EXT, Container
    from analyze_document_axi.epub.package import read_package

    loc = block.get("loc")
    entry = None if loc is None else loc.get("src")
    if entry is None:
        raise CliError(
            "this figure has no image file (an inline drawing)",
            help=[f"Run `{BIN} figure {job.id} {block['id']}` to read the figure and its caption"],
        )
    path = _source_epub(args, job, manifest, block)
    with Container.open(path) as container:
        media_type = read_package(container).images.get(entry)
        extension = IMAGE_EXT.get(media_type or "")
        if media_type is None or extension is None:
            raise CliError(
                f"the image {entry} has the media type {media_type or 'unknown'}, which is not "
                f"copied (png, jpeg, gif, svg and webp are)",
                help=[f"Run `{BIN} figure {job.id}` to list the other figures"],
            )
        data = container.read_image(entry)
    target = (
        Path(args.out).expanduser().absolute()
        if args.out is not None
        else job.dir / "figures" / f"{block['id']}.{extension}"
    )
    try:
        safe_files.write_if_changed(target, data)
    except OSError as exc:
        raise CliError(
            f"cannot write {target}: {exc.strerror or exc}",
            help=[f"Run `{BIN} figure {job.id} {block['id']} --image --out <file>`"],
        ) from exc
    return {"image": str(target), "media_type": media_type, "bytes": len(data)}
