"""The optional model detector: a local token-classification model for names and addresses.

`load_detector` (design D17) is the only way in. It checks the extra and the pinned files, sets the
offline and kernel variables, and only then imports `torch` and `transformers` through `importlib`,
so this module imports neither and type-checks with and without the extra. The decoding of the
model's token labels into spans (windows, BIO merge, score, label map, the cell prefix) lives in
`ModelDetector` and takes any `Tagger`, so a fake tagger can drive it without a model.
"""

import importlib
import importlib.util
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from analyze_document_axi._version import __version__
from analyze_document_axi.contracts import CliError
from analyze_document_axi.output import BIN
from analyze_document_axi.redact import model_files
from analyze_document_axi.redact.labels import MONEY_HEADER
from analyze_document_axi.redact.patterns import is_amount_or_date
from analyze_document_axi.redact.types import MIN_PROPAGATE, Detector, EntityType, Span, Unit

MAX_TOKENS = 512  # tokens of one window, with the two special tokens
STRIDE = 64  # tokens two neighbouring windows share
BATCH = 8  # windows per model call; halved on out-of-memory
EXTRA_MODULES = ("torch", "transformers")
# the model's entity names that differ from ours; the others keep their name
LABEL_TYPES: dict[str, EntityType] = {
    "NAMA": "PERSON",
    "ALAMAT": "ADDRESS",
    "TTL": "BIRTH",
    "NO_KK": "KK",
    "PASPOR": "PASSPORT",
    "NO_HP": "PHONE",
    "REKENING": "ACCOUNT",
    "NIK": "NIK",
    "NIP": "NIP",
    "NPWP": "NPWP",
    "EMAIL": "EMAIL",
}
_OFFLINE = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "USE_HUB_KERNELS": "NO"}


@dataclass(frozen=True)
class TokenTag:
    """The label the model gave one token: `start` and `end` are offsets into the tagged text."""

    start: int
    end: int
    label: str  # "O", "B-NAMA", "I-NAMA", ...
    score: float  # probability of that label


Window = list[TokenTag]  # the tokens of one window, in order, without special tokens


class Tagger(Protocol):
    def tag(self, texts: Sequence[str]) -> list[list[Window]]:
        """For each text its windows (one when the text fits, overlapping ones when it does not)."""
        ...


def entity_type(name: str) -> EntityType:
    """Our type of a model entity name; a name we do not know is a plain `ID`."""
    return LABEL_TYPES.get(name, "ID")


def decode(windows: Sequence[Window], text: str) -> list[Span]:
    """Spans of one text from its windows: tokens seen twice count once (the more certain tag
    wins), consecutive `B-X I-X` tokens join, the score is the mean token probability."""
    best: dict[tuple[int, int], TokenTag] = {}
    for window in windows:
        for tag in window:
            seen = best.get((tag.start, tag.end))
            if seen is None or tag.score > seen.score:
                best[(tag.start, tag.end)] = tag
    spans: list[Span] = []
    group: list[TokenTag] = []
    kind = ""
    for tag in sorted(best.values(), key=lambda t: (t.start, t.end)):
        prefix, _, name = tag.label.partition("-")
        if prefix not in ("B", "I") or not name:
            _close(group, kind, text, spans)
            group, kind = [], ""
            continue
        if prefix == "B" or name != kind:
            _close(group, kind, text, spans)
            group, kind = [], name
        group.append(tag)
    _close(group, kind, text, spans)
    return spans


def _close(group: Sequence[TokenTag], kind: str, text: str, spans: list[Span]) -> None:
    if not group:
        return
    start, end = group[0].start, group[-1].end
    piece = text[start:end]
    start += len(piece) - len(piece.lstrip())
    end -= len(piece) - len(piece.rstrip())
    if end > start:
        score = sum(tag.score for tag in group) / len(group)
        spans.append(Span(start, end, entity_type(kind), score, "model"))


class ModelDetector:
    """The model as a `Detector`. A table cell is sent as `<column name>: <text>` so that the
    model sees what the column holds; spans inside that prefix are dropped, the others shifted.

    Amounts and dates are protected as for the rules (D12): money columns and their headers are
    not sent, and a span inside an amount or a date, or with fewer than `MIN_PROPAGATE` letters or
    digits (it could not be replaced where it was not found, so the self-check would stop the
    run), is dropped. The model gives such spans on short numeric cells."""

    name = "model"

    def __init__(self, tagger: Tagger, pin: dict[str, str]) -> None:
        self._tagger = tagger
        self.pin: dict[str, str] | None = pin

    def detect(self, units: Sequence[Unit]) -> list[list[Span]]:
        found: list[list[Span]] = [[] for _ in units]
        sent: list[tuple[int, str, int]] = []  # unit position, text sent, length of its prefix
        for position, unit in enumerate(units):
            if not _worth_sending(unit):
                continue
            prefix = f"{unit.context}: " if unit.kind == "cell" and unit.context else ""
            sent.append((position, prefix + unit.text, len(prefix)))
        tagged = self._tagger.tag([text for _, text, _ in sent])
        for (position, text, shift), windows in zip(sent, tagged, strict=True):
            for span in decode(windows, text):
                if span.end <= shift:
                    continue
                start, end = max(span.start, shift) - shift, span.end - shift
                if _plausible(units[position].text, start, end):
                    found[position].append(Span(start, end, span.type, span.score, "model"))
        return found


def _worth_sending(unit: Unit) -> bool:
    """False for an empty text, a money column's cell and a header that names a money column."""
    text = unit.text.strip()
    if not text:
        return False
    if unit.kind != "cell":
        return True
    return not (MONEY_HEADER.search(unit.context) or MONEY_HEADER.fullmatch(text))


def _plausible(text: str, start: int, end: int) -> bool:
    """A span with enough letters or digits that does not sit inside an amount or a date."""
    if sum(char.isalnum() for char in text[start:end]) < MIN_PROPAGATE:
        return False
    first, last = start, end
    while first > 0 and not text[first - 1].isspace():
        first -= 1
    while last < len(text) and not text[last].isspace():
        last += 1
    return not is_amount_or_date(text[first:last])


# --- the real tagger and the loader -------------------------------------------------------------


class TorchTagger:
    """Runs the token-classification model over windows of up to `MAX_TOKENS` tokens."""

    def __init__(self, torch: Any, model: Any, tokenizer: Any, device: str) -> None:
        self._torch = torch
        self._model = model
        self._tokenizer = tokenizer
        self._device = device
        self._labels: dict[int, str] = {int(k): str(v) for k, v in model.config.id2label.items()}

    def tag(self, texts: Sequence[str]) -> list[list[Window]]:
        results: list[list[Window]] = [[] for _ in texts]
        if not texts:
            return results
        encoded = self._encode(texts)
        owners: list[int] = list(encoded["overflow_to_sample_mapping"])
        ids: list[list[int]] = encoded["input_ids"]
        offsets: list[list[tuple[int, int]]] = encoded["offset_mapping"]
        order = sorted(range(len(ids)), key=lambda n: len(ids[n]))  # similar lengths per batch
        batch, position = BATCH, 0
        while position < len(order):
            chunk = order[position : position + batch]
            try:
                labels, scores = self._run([ids[n] for n in chunk])
            except self._torch.cuda.OutOfMemoryError as exc:
                if batch == 1:
                    raise CliError(
                        "the model ran out of GPU memory on a single window",
                        help=["Free GPU memory and run the command again"],
                    ) from exc
                batch //= 2
                self._torch.cuda.empty_cache()
                continue
            for row, n in enumerate(chunk):
                window = [
                    TokenTag(start, end, self._labels.get(labels[row][k], "O"), scores[row][k])
                    for k, (start, end) in enumerate(offsets[n])
                    if end > start  # special tokens have an empty span
                ]
                results[owners[n]].append(window)
            position += len(chunk)
        return results

    def _encode(self, texts: Sequence[str]) -> dict[str, Any]:
        """Token ids and character offsets of every window of every text."""
        return self._tokenizer(
            list(texts),
            return_offsets_mapping=True,
            return_overflowing_tokens=True,
            truncation=True,
            max_length=MAX_TOKENS,
            stride=STRIDE,
        )

    def _run(self, rows: Sequence[Sequence[int]]) -> tuple[list[list[int]], list[list[float]]]:
        torch = self._torch
        width = max(len(row) for row in rows)
        pad = self._tokenizer.pad_token_id
        input_ids = [[*row, *([pad] * (width - len(row)))] for row in rows]
        mask = [[1] * len(row) + [0] * (width - len(row)) for row in rows]
        with torch.inference_mode():
            logits = self._model(
                input_ids=torch.tensor(input_ids, device=self._device),
                attention_mask=torch.tensor(mask, device=self._device),
            ).logits
            scores, labels = logits.float().softmax(dim=-1).max(dim=-1)
        return labels.cpu().tolist(), scores.cpu().tolist()


def _require_extra() -> None:
    missing = [name for name in EXTRA_MODULES if importlib.util.find_spec(name) is None]
    if missing:
        raise CliError(
            f'--model needs the optional extra "redact" (not installed: {", ".join(missing)})',
            help=[
                f"Run `uv tool install --force "
                f'"analyze-document-axi[redact] @ git+https://github.com/jeffrymahbuubi/'
                f'analyze-document-axi@v{__version__}"` to install the extra',
                f"Run `{BIN} redact <job>` without --model to use the rules only",
            ],
        )


def _import_libraries() -> tuple[Any, Any]:
    """Set the offline and kernel variables, then import the two libraries."""
    os.environ.update(_OFFLINE)
    return importlib.import_module("torch"), importlib.import_module("transformers")


def load_detector() -> Detector:
    """The model detector, loaded from the pinned local folder; `CliError` (1) when the extra or
    the folder is missing or differs from the pin. Nothing is downloaded."""
    _require_extra()
    folder = model_files.require_model()
    torch, transformers = _import_libraries()
    transformers.logging.set_verbosity_error()  # no progress bar or warnings in the command output
    transformers.logging.disable_progress_bar()
    on_gpu = bool(torch.cuda.is_available())
    device, dtype = ("cuda", torch.float16) if on_gpu else ("cpu", torch.float32)
    options: dict[str, Any] = {"trust_remote_code": False, "local_files_only": True}
    tokenizer = transformers.AutoTokenizer.from_pretrained(str(folder), **options)
    model = transformers.AutoModelForTokenClassification.from_pretrained(
        str(folder), use_safetensors=True, use_kernels=False, dtype=dtype, **options
    )
    model.to(device)
    model.eval()
    pin = {"repo": model_files.REPO, "sha": model_files.REVISION}
    return ModelDetector(TorchTagger(torch, model, tokenizer, device), pin)
