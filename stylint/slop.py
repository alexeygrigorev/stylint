"""Optional local ONNX slop detection (the programme's own detector, Arm 13d).

Enabled only when the user passes ``--slop`` (or calls ``check_page(..., slop=True)``).
Kept out of the base install so default runs stay light and fast.

Design notes:
- ``onnxruntime``, ``numpy``, and ``tokenizers`` are imported lazily in
  ``_load_engine`` so importing this module has zero runtime cost when
  ``--slop`` is off.
- The scorer is Arm 13d (merged x3, seed 779), the programme's own detector
  promoted on 30 Dec 2026 and made the everyday instrument on 31 Dec 2026
  (Alexey's decision). Until 31 Dec 2026 this module ran the external
  ``VoightKampffLabs/voi-slop-detect-380M``; scores from the two instruments
  are not comparable. The engine follows ``bots-management/tools/slop-detect``:
  510-token chunks (+ BOS, plus EOS when the model config names one), the
  monotonic head's per-chunk logit ``z``, and log-sum-exp-mean aggregation
  over chunks (tau 4.0). The model files live in the shared slop-detect
  install (``~/.local/share/slop-detect/model``), which
  ``tools/slop-detect/install.sh`` stamps with a ``REVISION`` file
  (``own-detector-arm13d-merged2s779``); there is no Hugging Face download
  for this instrument. The voi weights under
  ``~/.cache/stylint/voi-slop-detect-380M/`` are preserved untouched and are
  no longer loaded.
- When a file's score meets or exceeds the threshold, runs hierarchical
  leave-one-out (ablation) clear-trigger analysis to pinpoint the exact
  sentences or paragraphs driving the score.
- Length router (Alexey's decision, 2 Jan 2027): a text of at most 300
  words is scored by the short-text model Arm S1r6
  (``own-detector-arms1r6-short-s778``), installed as ``model-short``
  next to the Arm 13d model dir; a longer text is scored by Arm 13d.
  If the short model is not installed or fails to load, short texts
  fall back to Arm 13d and the finding's model label names Arm 13d:
  a fallback is never labelled as S1r6. Within one ``check_slop``
  call the document's routed engine also scores the ablation
  sub-texts, so trigger deltas stay on one instrument.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
from typing import Any

from .models import Finding
from .tags import Tag

# The own detector is a local export, not a Hugging Face repo; REPO_ID is
# kept as the label of the backbone the detector was fine-tuned from.
REPO_ID = "VoightKampffLabs/voi-slop-detect-380M"
MODEL_NAME = "own-detector-arm13d"
# Revision stamp written by tools/slop-detect/install.sh next to the Arm 13d
# weights. Override with STYLINT_SLOP_REVISION (another local export stamp).
DEFAULT_REVISION = "own-detector-arm13d-merged2s779"
SHORT_MODEL_NAME = "own-detector-arms1r6"
# Revision stamp of the short-text model (Arm S1r6) in its model-short
# directory. Override with STYLINT_SLOP_SHORT_REVISION.
DEFAULT_SHORT_REVISION = "own-detector-arms1r6-short-s778"
# Length router boundary (STATE A519): at most this many words routes to
# the short model, above it to Arm 13d.
ROUTER_MAX_WORDS = 300
REVISION_FILENAME = "REVISION"
REQUIRED_LOCAL_FILES = (
    "model.onnx",
    "model.onnx_data",
    "tokenizer.json",
    "bands.json",
)

DEFAULT_THRESHOLD = 0.20
CHUNK_TOKENS = 510
MAX_CHUNKS = 40
LSE_TAU = 4.0
MIN_TRIGGER_DELTA = 0.02
MAX_TRIGGERS = 5
MAX_ABLATION_PARAGRAPHS = 40

FENCE_RE = re.compile(r"```.*?```", re.S)
_FENCE_LINE_RE = re.compile(r"^\s*(?:```|~~~)")
_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")


class SlopUnavailableError(RuntimeError):
    """Raised when --slop is requested but dependencies or model files are
    missing. Carries an actionable, install-focused message."""


_INSTALL_HINT = (
    "Slop detection requires the optional 'slop' extra.\n"
    "  Install it with:  pip install \"stylint[slop]\"\n"
    "The model is the programme's own detector (Arm 13d, ~1.5 GB fp32 ONNX),\n"
    "installed by bots-management/tools/slop-detect/install.sh into\n"
    "~/.local/share/slop-detect/model, or set STYLINT_SLOP_MODEL_DIR\n"
    "to a directory containing model.onnx, model.onnx_data,\n"
    "tokenizer.json, and bands.json.\n"
    "The revision is pinned by the REVISION stamp in that directory; set\n"
    "STYLINT_SLOP_REVISION to use another local export."
)

# Cached engine: (np, tokenizer, ort_session, bands_dict, model_dir)
_ENGINE: tuple[Any, Any, Any, dict[str, float], Path] | None = None


@dataclass(frozen=True)
class SlopScore:
    """Model score summary for a document."""

    score: float
    mean_score: float
    chunks: int
    chunk_scores: tuple[float, ...]
    band: str
    # REVISION stamp of the model that produced the score ("" when the
    # score did not come from a model, e.g. the empty-text early return).
    model: str = ""


@dataclass(frozen=True)
class SlopTrigger:
    """A sentence or paragraph identified as a clear trigger by ablation."""

    line: int
    text: str
    delta: float
    base_score: float
    without_score: float
    kind: str  # "sentence" or "paragraph"
    standalone_score: float | None = None


@dataclass(frozen=True)
class _ProseBlock:
    start_line: int
    lines: tuple[tuple[int, str], ...]

    @property
    def text(self) -> str:
        return "\n".join(line for _, line in self.lines)


def requested_revision() -> str:
    """Return the model revision stylint should load."""
    return os.environ.get("STYLINT_SLOP_REVISION", "").strip() or DEFAULT_REVISION


def requested_short_revision() -> str:
    """Return the short-model revision the router should load."""
    return (
        os.environ.get("STYLINT_SLOP_SHORT_REVISION", "").strip()
        or DEFAULT_SHORT_REVISION
    )


def _has_required_files(model_dir: Path) -> bool:
    return all((model_dir / name).is_file() for name in REQUIRED_LOCAL_FILES)


def _read_revision(model_dir: Path) -> str | None:
    path = model_dir / REVISION_FILENAME
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip()
    return text or None


def _write_revision(model_dir: Path, revision: str) -> None:
    (model_dir / REVISION_FILENAME).write_text(revision + "\n", encoding="utf-8")


def _dir_is_revision(model_dir: Path, revision: str) -> bool:
    """True when ``model_dir`` holds the required files for ``revision``."""
    if not _has_required_files(model_dir):
        return False
    recorded = _read_revision(model_dir)
    if recorded is not None:
        return recorded == revision or recorded.startswith(revision) or revision.startswith(recorded)
    return False


def _stamp_revision(model_dir: Path, revision: str) -> None:
    if _read_revision(model_dir) != revision:
        _write_revision(model_dir, revision)


def _shared_model_dir(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".local" / "share" / "slop-detect" / "model"


def _versioned_cache_dir(revision: str, home: Path | None = None) -> Path:
    return (home or Path.home()) / ".cache" / "stylint" / "own-detector" / revision


def _env_model_dir() -> Path | None:
    for env_var in ("STYLINT_SLOP_MODEL_DIR", "SLOP_DETECT_MODEL_DIR"):
        override = os.environ.get(env_var, "").strip()
        if override:
            return Path(override).expanduser()
    return None


def resolve_model_dir() -> Path:
    """Return the directory where the own-detector model files live.

    Precedence: STYLINT_SLOP_MODEL_DIR or SLOP_DETECT_MODEL_DIR, then the
    shared slop-detect install if it already holds the requested revision,
    then a versioned cache under ``~/.cache/stylint/own-detector/<rev>``.
    An older shared copy is left in place and used only as a load fallback.
    """
    override = _env_model_dir()
    if override is not None:
        return override

    revision = requested_revision()
    shared = _shared_model_dir()
    if _dir_is_revision(shared, revision):
        _stamp_revision(shared, revision)
        return shared

    return _versioned_cache_dir(revision)


def resolve_fallback_model_dir(primary: Path | None = None) -> Path | None:
    """Return an older local copy to try if ``primary`` cannot be loaded.

    Used when the requested revision is not installed. Environment
    overrides are explicit, so they have no fallback.
    """
    if _env_model_dir() is not None:
        return None
    target = primary if primary is not None else resolve_model_dir()
    shared = _shared_model_dir()
    if shared != target and _has_required_files(shared):
        return shared
    return None


def _ensure_model_files(
    model_dir: Path, *, download: bool = True, revision: str | None = None
) -> None:
    """Ensure all required ONNX and tokenizer files exist in ``model_dir``.

    The own detector is a local export with no download source: a directory
    that holds other weights is an error (left in place), and missing files
    raise with the install hint. ``download`` is accepted for call-site
    compatibility and no longer triggers a fetch.
    """
    rev = revision or requested_revision()
    if _dir_is_revision(model_dir, rev):
        _stamp_revision(model_dir, rev)
        return

    recorded = _read_revision(model_dir)
    if _has_required_files(model_dir):
        raise SlopUnavailableError(
            f"{model_dir} has slop model files that are not revision {rev} "
            f"(recorded {recorded or 'unknown'}). "
            "Set STYLINT_SLOP_MODEL_DIR to the directory holding the "
            "requested export, or set STYLINT_SLOP_REVISION to the "
            "revision already on disk. The previous copy is left in place."
        )

    missing = [name for name in REQUIRED_LOCAL_FILES if not (model_dir / name).is_file()]
    raise SlopUnavailableError(
        f"Slop model files missing in {model_dir}: {', '.join(missing) or 'revision mismatch'}.\n"
        f"Requested revision: {rev}.\n"
        f"{_INSTALL_HINT}"
    )


def _bind_engine(model_dir: Path):
    """Import dependencies and load the ONNX session from ``model_dir``."""
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    onnx_path = model_dir / "model.onnx"
    if not onnx_path.is_file():
        onnx_path = model_dir / "model_quantized.onnx"
    sess = ort.InferenceSession(
        str(onnx_path),
        opts,
        providers=["CPUExecutionProvider"],
    )
    bands = json.loads((model_dir / "bands.json").read_text(encoding="utf-8"))
    return (np, tok, sess, bands, model_dir)


def _load_engine(model_dir: Path | None = None, *, download: bool = True):
    """Import onnxruntime/tokenizers/numpy and load the ONNX session. Cached."""
    global _ENGINE
    target_dir = model_dir if model_dir is not None else resolve_model_dir()
    if _ENGINE is not None and _ENGINE[4] == target_dir:
        return _ENGINE

    try:
        import numpy as np  # noqa: F401
        import onnxruntime as ort  # noqa: F401
        from tokenizers import Tokenizer  # noqa: F401
    except ImportError as exc:
        raise SlopUnavailableError(
            f"Could not import slop detection dependencies: {exc}.\n{_INSTALL_HINT}"
        ) from exc

    last_error: Exception | None = None
    try:
        _ensure_model_files(target_dir, download=download)
        _ENGINE = _bind_engine(target_dir)
        return _ENGINE
    except (SlopUnavailableError, OSError, ValueError) as exc:
        last_error = exc

    fallback = resolve_fallback_model_dir(target_dir)
    if fallback is not None:
        try:
            _ENGINE = _bind_engine(fallback)
            return _ENGINE
        except Exception:
            pass

    if isinstance(last_error, SlopUnavailableError):
        raise last_error
    raise SlopUnavailableError(
        f"Failed to load slop model from {target_dir}: {last_error}.\n{_INSTALL_HINT}"
    ) from last_error


# Cached short-model engine (Arm S1r6), loaded lazily by the router.
_SHORT_ENGINE: tuple[Any, Any, Any, dict[str, float], Path] | None = None
_SHORT_ENGINE_TRIED = False


def _short_model_dir() -> Path | None:
    """Return the directory holding the short model (Arm S1r6), if usable.

    Precedence: STYLINT_SLOP_SHORT_MODEL_DIR or SLOP_DETECT_SHORT_MODEL_DIR,
    then ``model-short`` next to the resolved Arm 13d model dir, then the
    shared install's ``model-short``. A directory counts only when it holds
    the required files stamped with the requested short revision; anything
    else returns None and the router falls back to Arm 13d.
    """
    for env_var in ("STYLINT_SLOP_SHORT_MODEL_DIR", "SLOP_DETECT_SHORT_MODEL_DIR"):
        override = os.environ.get(env_var, "").strip()
        if override:
            candidate = Path(override).expanduser()
            return candidate if _dir_is_revision(
                candidate, requested_short_revision()) else None

    revision = requested_short_revision()
    candidates: list[Path] = []
    try:
        candidates.append(resolve_model_dir().parent / "model-short")
    except Exception:
        pass
    candidates.append(_shared_model_dir().parent / "model-short")
    for candidate in candidates:
        if _dir_is_revision(candidate, revision):
            return candidate
    return None


def _load_short_engine():
    """Load the short model (Arm S1r6), or return None when unavailable.

    Unlike the Arm 13d engine, an unavailable short model is never an
    error: the router falls back to Arm 13d and labels scores accordingly.
    """
    global _SHORT_ENGINE, _SHORT_ENGINE_TRIED
    if _SHORT_ENGINE is not None:
        return _SHORT_ENGINE
    if _SHORT_ENGINE_TRIED:
        return None
    _SHORT_ENGINE_TRIED = True
    model_dir = _short_model_dir()
    if model_dir is None:
        return None
    try:
        _SHORT_ENGINE = _bind_engine(model_dir)
    except Exception:
        _SHORT_ENGINE = None
    return _SHORT_ENGINE


def word_count(text: str) -> int:
    return len(text.split())


def _engine_for_text(text: str, engine: Any = None):
    """Return the engine the length router assigns to ``text``.

    An explicitly passed engine always wins. Otherwise a text of at most
    ROUTER_MAX_WORDS words uses the short model when it is installed, and
    every other text (and every short text when the short model is
    unavailable) uses Arm 13d.
    """
    if engine is not None:
        return engine
    if word_count(text) <= ROUTER_MAX_WORDS:
        short = _load_short_engine()
        if short is not None:
            return short
    return _load_engine()


def model_label(engine: Any = None) -> str:
    """Return a short model label for logs and findings."""
    directory: Path | None
    if engine is not None:
        directory = engine[4] if len(engine) > 4 else None
    elif _ENGINE is not None:
        directory = _ENGINE[4]
    else:
        directory = None
    revision = _read_revision(directory) if directory is not None else None
    if revision is None:
        revision = requested_revision()
    if revision.startswith("own-detector"):
        return revision
    return f"{REPO_ID}@{revision}"


def _classify_band(score: float, bands: dict[str, float]) -> str:
    if score < bands["human_max"]:
        return "human"
    return "ai-generated" if score >= bands["generated_min"] else "ai-edited"


def aggregate_chunk_logits(logits: list[float]) -> float:
    """Aggregate per-chunk logits into the document logit (LSE-mean, tau 4)."""
    if not logits:
        return -10.0
    if len(logits) == 1:
        return logits[0]
    m = max(logits)
    return m + (1.0 / LSE_TAU) * math.log(
        sum(math.exp(LSE_TAU * (v - m)) for v in logits) / len(logits)
    )


def _bos_eos(model_dir: Path, tok: Any) -> tuple[int, int | None]:
    """BOS/EOS token ids from the model config's monotonic_head, if present."""
    bos: int | None = None
    eos: int | None = None
    cfg_path = model_dir / "config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        mh = cfg.get("monotonic_head", {}) if isinstance(cfg, dict) else {}
        if mh.get("bos_token_id") is not None:
            bos = int(mh["bos_token_id"])
        if mh.get("eos_token_id") is not None:
            eos = int(mh["eos_token_id"])
    if bos is None:
        bos = tok.token_to_id("<|endoftext|>")
    return bos, eos


def score_text(text: str, *, engine: Any = None) -> SlopScore:
    """Score ``text`` with the own detector the length router assigns.

    A text of at most 300 words is scored by Arm S1r6 when the short model
    is installed (Arm 13d otherwise); a longer text by Arm 13d. The result's
    ``model`` stamp names the model that produced the score. Fenced code
    blocks are emptied as in training, and text longer than 510 tokens is
    scored in chunks (up to 40); per-chunk logits are aggregated with
    log-sum-exp-mean (tau 4.0), the own detector's document rule.
    """
    if not text.strip():
        return SlopScore(0.0, 0.0, 0, (), "human")

    eng = _engine_for_text(text, engine)
    np, tok, sess, bands, model_dir = eng
    bos, eos = _bos_eos(model_dir, tok)
    cleaned = FENCE_RE.sub("```\n```", text)
    step = CHUNK_TOKENS - (1 if eos is not None else 0)
    ids = tok.encode(cleaned, add_special_tokens=False).ids
    chunks = [
        ids[i : i + step]
        for i in range(0, max(len(ids), 1), step)
    ][:MAX_CHUNKS]

    try:
        out_names = [o.name for o in sess.get_outputs()]
    except AttributeError:
        out_names = ["logits"]
    zs: list[float] = []
    for chunk in chunks:
        seq = ([bos] + chunk + [eos]) if eos is not None else ([bos] + chunk)
        arr = np.array([seq], dtype=np.int64)
        outs = sess.run(
            out_names,
            {"input_ids": arr, "attention_mask": np.ones_like(arr)},
        )
        zs.append(float(outs[0].reshape(-1)[0]))

    chunk_scores = tuple(1.0 / (1.0 + math.exp(-z)) for z in zs)
    z_agg = aggregate_chunk_logits(zs)
    doc_score = 1.0 / (1.0 + math.exp(-z_agg))
    mean_score = sum(chunk_scores) / len(chunk_scores)
    return SlopScore(
        score=doc_score,
        mean_score=mean_score,
        chunks=len(zs),
        chunk_scores=chunk_scores,
        band=_classify_band(doc_score, bands),
        model=model_label(eng),
    )


def _extract_prose_blocks(body: str, *, line_offset: int = 0) -> list[_ProseBlock]:
    """Split markdown body into contiguous prose blocks outside code fences."""
    blocks: list[_ProseBlock] = []
    current: list[tuple[int, str]] = []
    in_code = False

    def flush() -> None:
        if not current:
            return
        joined = "\n".join(line for _, line in current).strip()
        if joined and not _HR_RE.match(joined) and not (
            joined.startswith("<!--") and joined.endswith("-->")
        ):
            blocks.append(_ProseBlock(start_line=current[0][0], lines=tuple(current)))
        current.clear()

    for idx, line in enumerate(body.splitlines(), start=1):
        file_line = idx + line_offset
        if _FENCE_LINE_RE.match(line):
            flush()
            in_code = not in_code
            continue
        if in_code:
            continue
        if not line.strip():
            flush()
            continue
        current.append((file_line, line))
    flush()
    return blocks


def _split_block_sentences(block: _ProseBlock) -> list[tuple[int, str]]:
    """Split a prose block into (start_line, sentence_text) pairs."""
    if len(block.lines) == 1:
        text = block.lines[0][1].strip()
        parts = _SENTENCE_SPLIT_RE.split(text)
        return [(block.lines[0][0], p.strip()) for p in parts if p.strip()]

    # Build a single string while tracking which file line each character came from.
    char_lines: list[int] = []
    pieces: list[str] = []
    for i, (line_no, line_text) in enumerate(block.lines):
        stripped = line_text.strip()
        if not stripped:
            continue
        if pieces:
            pieces.append(" ")
            char_lines.append(line_no)
        pieces.append(stripped)
        char_lines.extend([line_no] * len(stripped))

    full_text = "".join(pieces)
    if not full_text:
        return []

    sentences: list[tuple[int, str]] = []
    start = 0
    for match in _SENTENCE_SPLIT_RE.finditer(full_text):
        seg = full_text[start : match.start()].strip()
        if seg:
            sentences.append((char_lines[start], seg))
        start = match.end()
    tail = full_text[start:].strip()
    if tail:
        sentences.append((char_lines[start], tail))
    return sentences


def _truncate_snippet(text: str, limit: int = 120) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 3] + "..."


def analyze_triggers(
    body: str,
    *,
    base_score: SlopScore | None = None,
    line_offset: int = 0,
    threshold: float = DEFAULT_THRESHOLD,
    min_delta: float = MIN_TRIGGER_DELTA,
    max_triggers: int = MAX_TRIGGERS,
    engine: Any = None,
) -> list[SlopTrigger]:
    """Identify sentences or paragraphs that clearly drive a high slop score.

    Uses hierarchical leave-one-out ablation:
    1. If there are multiple paragraphs, measure how removing each paragraph
       changes the document score (falling back to standalone paragraph scores
       when multiple chunks mask single-paragraph removals).
    2. Within the top triggering paragraphs (or the sole paragraph), measure how
       removing each sentence changes the paragraph/document score.
    """
    eng = engine if engine is not None else _load_engine()
    doc_score = base_score if base_score is not None else score_text(body, engine=eng)
    blocks = _extract_prose_blocks(body, line_offset=line_offset)
    if not blocks:
        return []

    triggers: list[SlopTrigger] = []

    if len(blocks) == 1:
        candidate_blocks = [(blocks[0], doc_score.score, 0.0)]
    else:
        para_results: list[tuple[_ProseBlock, float, float]] = []
        for idx, block in enumerate(blocks[:MAX_ABLATION_PARAGRAPHS]):
            without_text = "\n\n".join(
                b.text for j, b in enumerate(blocks) if j != idx
            )
            without_score = (
                score_text(without_text, engine=eng).score
                if without_text.strip()
                else 0.0
            )
            delta = doc_score.score - without_score
            para_results.append((block, delta, without_score))

        positive = [item for item in para_results if item[1] > 0]
        if positive:
            positive.sort(key=lambda item: item[1], reverse=True)
            candidate_blocks = [
                (b, doc_score.score, d) for b, d, _ in positive[:3]
            ]
        else:
            # Multi-chunk documents can mask single-paragraph ablation; score
            # paragraphs standalone so we still inspect the highest-slop ones.
            scored = [
                (b, score_text(b.text, engine=eng).score)
                for b in blocks[:MAX_ABLATION_PARAGRAPHS]
            ]
            scored.sort(key=lambda item: item[1], reverse=True)
            candidate_blocks = [
                (b, s, 0.0) for b, s in scored[:3] if s >= threshold
            ]
            if not candidate_blocks and scored:
                candidate_blocks = [(scored[0][0], scored[0][1], 0.0)]

    for block, _, para_delta in candidate_blocks:
        sentences = _split_block_sentences(block)
        ref_text = body if len(blocks) == 1 else block.text
        ref_base = doc_score.score if len(blocks) == 1 else score_text(block.text, engine=eng).score

        if len(sentences) <= 1:
            standalone = score_text(block.text, engine=eng).score
            triggers.append(
                SlopTrigger(
                    line=block.start_line,
                    text=_truncate_snippet(block.text),
                    delta=para_delta if len(blocks) > 1 else ref_base,
                    base_score=doc_score.score if len(blocks) > 1 else ref_base,
                    without_score=(doc_score.score - para_delta) if len(blocks) > 1 else 0.0,
                    kind="paragraph",
                    standalone_score=standalone,
                )
            )
            continue

        sent_results: list[tuple[int, str, float, float]] = []
        for s_idx, (s_line, s_text) in enumerate(sentences):
            without_sent = " ".join(
                text for j, (_, text) in enumerate(sentences) if j != s_idx
            )
            if len(blocks) == 1:
                without_full = without_sent
            else:
                without_full = without_sent
            without_s_score = (
                score_text(without_full, engine=eng).score
                if without_full.strip()
                else 0.0
            )
            s_delta = ref_base - without_s_score
            sent_results.append((s_line, s_text, s_delta, without_s_score))

        sent_results.sort(key=lambda item: item[2], reverse=True)
        clear = [item for item in sent_results if item[2] >= min_delta]
        if not clear:
            clear = [item for item in sent_results if item[2] > 0][:2]

        if clear:
            for s_line, s_text, s_delta, without_s_score in clear:
                triggers.append(
                    SlopTrigger(
                        line=s_line,
                        text=_truncate_snippet(s_text),
                        delta=s_delta,
                        base_score=ref_base,
                        without_score=without_s_score,
                        kind="sentence",
                    )
                )
        else:
            # No single sentence removal reduced the score; report the paragraph.
            triggers.append(
                SlopTrigger(
                    line=block.start_line,
                    text=_truncate_snippet(block.text),
                    delta=para_delta,
                    base_score=doc_score.score,
                    without_score=doc_score.score - para_delta,
                    kind="paragraph",
                    standalone_score=ref_base,
                )
            )

    seen: set[tuple[int, str]] = set()
    unique: list[SlopTrigger] = []
    triggers.sort(key=lambda t: (t.delta, t.standalone_score or 0.0), reverse=True)
    for t in triggers:
        key = (t.line, t.text)
        if key in seen:
            continue
        seen.add(key)
        unique.append(t)
        if len(unique) >= max_triggers:
            break
    return unique


def check_slop(
    body: str,
    rel: Path,
    *,
    line_offset: int = 0,
    threshold: float = DEFAULT_THRESHOLD,
    engine: Any = None,
) -> tuple[SlopScore, list[Finding]]:
    """Score ``body`` and return ``(SlopScore, findings)`` for ``rel``."""
    if not body.strip():
        return SlopScore(0.0, 0.0, 0, (), "human"), []

    eng = _engine_for_text(body, engine)
    result = score_text(body, engine=eng)
    if result.score < threshold:
        return result, []

    findings: list[Finding] = [
        Finding(
            rel,
            None,
            Tag.SLOP_SCORE,
            (
                f"slop score {result.score:.3f} >= threshold {threshold:.2f} "
                f"({result.band}, mean {result.mean_score:.3f}, "
                f"{result.chunks} chunk(s), {model_label(eng)})"
            ),
        )
    ]

    triggers = analyze_triggers(
        body,
        base_score=result,
        line_offset=line_offset,
        threshold=threshold,
        engine=eng,
    )
    for trig in triggers:
        if trig.delta > 0:
            msg = (
                f"removing {trig.kind} drops slop score by -{trig.delta:.3f} "
                f"({trig.base_score:.3f} -> {trig.without_score:.3f}): \"{trig.text}\""
            )
        else:
            standalone = (
                f"standalone {trig.standalone_score:.3f}"
                if trig.standalone_score is not None
                else f"score {trig.base_score:.3f}"
            )
            msg = f"high-slop {trig.kind} ({standalone}): \"{trig.text}\""
        findings.append(Finding(rel, trig.line, Tag.SLOP_TRIGGER, msg))

    return result, findings
