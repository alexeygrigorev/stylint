"""Phrase highlighter for the slop detector: which phrases make a text read as AI.

The phrase-level counterpart of ``slop.analyze_triggers`` (which removes whole
sentences). Runs on the same CPU ONNX engine and chunking as ``score_text``.

Method (deletion occlusion, on the classifier logit, per 510-token chunk):
- Stage 1: delete every clause and every 4-word (stride 2) and 8-word
  (stride 4) window, never across a paragraph break, and rescore the chunk.
  A span's attribution is the chunk logit drop. The logit is used instead of
  the score because scores saturate near 1.0.
- Stage 2: delete 2/3/5-word windows inside the top stage-1 spans.
- Word weight = mean drop of the stage-1 spans covering the word.
- Phrases = best non-overlapping spans, preferring a shorter contained span
  that keeps at least 80% of the drop.
- Each reported phrase is then deleted from the whole document alone and the
  document rescored, which gives the score drop a writer sees.

Deletion is done in token space (tokens of the deleted words are dropped), so
the text is tokenized once. Only the chunk being varied is rescored. By
default only the highest-scoring chunk is analyzed, since it dominates the
document score (a log-sum-exp-mean over chunk logits); ``all_chunks=True``
analyzes every chunk and damps each chunk's weights by its own score.

Validated on 40 texts scoring >= 0.75: deleting the top 1/3/5 phrases drops
the score by 0.072/0.135/0.173, against 0.020/0.044/0.072 for random spans of
the same length. Gradient methods (integrated gradients, grad x input) were
no better than random, so they are not offered.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
import html
import math
import re
import time
from typing import Any, Callable

from .slop import (
    CHUNK_TOKENS,
    FENCE_RE,
    MAX_CHUNKS,
    _classify_band,
    _load_engine,
    aggregate_chunk_logits,
)

COARSE_WINDOWS = ((4, 2), (8, 4))  # (window words, stride)
FINE_WINDOWS = (2, 3, 5)
REFINE_TOP = 10
MAX_CLAUSE_WORDS = 30
MAX_PHRASES = 10
KEEP_SHORTER = 0.8
BATCH_SIZE = 4
CLAUSE_END_RE = re.compile(r"[,.;:!?—–)\]\"”]$")

Progress = Callable[[int, int], None]
LogitsFn = Callable[[list[list[int]]], list[float]]


@dataclass(frozen=True)
class Span:
    """A highlighted word or phrase: character offsets into the text."""

    start: int
    end: int
    text: str
    weight: float  # chunk logit drop when deleted (words: mean over windows)
    score_delta: float | None = None  # document score drop when deleted alone
    logit_delta: float | None = None  # document logit drop when deleted alone

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "weight": round(self.weight, 4),
        }
        if self.score_delta is not None:
            out["score_delta"] = round(self.score_delta, 4)
            out["logit_delta"] = round(self.logit_delta or 0.0, 4)
        return out


@dataclass
class HighlightResult:
    score: float
    logit: float
    band: str
    chunk_scores: list[float]
    words: list[Span] = field(default_factory=list)
    phrases: list[Span] = field(default_factory=list)
    variants: int = 0
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": round(self.score, 4),
            "logit": round(self.logit, 4),
            "band": self.band,
            "chunk_scores": [round(s, 4) for s in self.chunk_scores],
            "variants": self.variants,
            "seconds": round(self.seconds, 2),
            "phrases": [p.to_dict() for p in self.phrases],
            "words": [w.to_dict() for w in self.words],
        }


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


class _Doc:
    """Text tokenized exactly as ``score_text``, with token -> word maps.

    Words are whitespace-separated runs outside fenced code blocks; fences are
    replaced by an empty fence as in ``score_text`` and never highlighted.
    """

    def __init__(self, text: str, tok: Any, bos: int) -> None:
        self.text = text
        self.bos = bos
        parts: list[str] = []
        pos_map: list[int] = []  # char in the fence-stripped text -> char in text
        fences: list[tuple[int, int]] = []
        last = 0
        for m in FENCE_RE.finditer(text):
            parts.append(text[last : m.start()])
            pos_map.extend(range(last, m.start()))
            parts.append("```\n```")
            pos_map.extend([m.start()] * 7)
            fences.append((m.start(), m.end()))
            last = m.end()
        parts.append(text[last:])
        pos_map.extend(range(last, len(text)))
        cleaned = "".join(parts)

        enc = tok.encode(cleaned, add_special_tokens=False)
        self.ids: list[int] = list(enc.ids)
        self.words: list[tuple[int, int]] = [
            (m.start(), m.end())
            for m in re.finditer(r"\S+", text)
            if not any(a <= m.start() < b for a, b in fences)
        ]
        starts = [w[0] for w in self.words]
        # Word index of each token (-1 for fences and whitespace-only tokens).
        self.tok_word: list[int] = []
        for s, e in enc.offsets:
            word = -1
            for p in range(s, min(e, len(cleaned))):
                if not cleaned[p].isspace():
                    orig = pos_map[p]
                    i = bisect.bisect_right(starts, orig) - 1
                    if i >= 0 and orig < self.words[i][1]:
                        word = i
                    break
            self.tok_word.append(word)
        n = len(self.ids)
        self.chunks = [
            (j, min(j + CHUNK_TOKENS, n)) for j in range(0, n, CHUNK_TOKENS)
        ][:MAX_CHUNKS]

    def seq(self, chunk: int, drop: set[int] | None = None) -> list[int]:
        """BOS + the chunk's tokens, without the tokens of words in ``drop``."""
        a, b = self.chunks[chunk]
        if not drop:
            return [self.bos] + self.ids[a:b]
        return [self.bos] + [
            t for t, w in zip(self.ids[a:b], self.tok_word[a:b]) if w not in drop
        ]

    def chunk_words(self, chunk: int) -> list[int]:
        a, b = self.chunks[chunk]
        out: list[int] = []
        for w in self.tok_word[a:b]:
            if w >= 0 and (not out or out[-1] != w):
                out.append(w)
        return out


def window_spans(n: int, size: int, stride: int) -> list[tuple[int, int]]:
    """Half-open (i, j) windows of ``size`` words every ``stride`` words.

    The last window is cut at ``n`` so the tail is covered; windows shorter
    than 2 words are skipped.
    """
    spans = []
    for i in range(0, max(n - size, 0) + stride, stride):
        j = min(i + size, n)
        if j - i >= 2 and (i, j) not in spans:
            spans.append((i, j))
    return spans


def clause_spans(text: str, words: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Clauses as (i, j) ranges over ``words``, split on punctuation and newlines."""
    out = []
    start = 0
    for i, (s, e) in enumerate(words):
        last = i == len(words) - 1
        newline_next = not last and "\n" in text[e : words[i + 1][0]]
        if CLAUSE_END_RE.search(text[s:e]) or newline_next or last:
            if i + 1 - start <= MAX_CLAUSE_WORDS:
                out.append((start, i + 1))
            start = i + 1
    return out


def crosses_paragraph(text: str, words: list[tuple[int, int]], i: int, j: int) -> bool:
    return any("\n" in text[words[k][1] : words[k + 1][0]] for k in range(i, j - 1))


def stage1_spans(text: str, words: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Clauses plus coarse windows that stay inside one paragraph."""
    spans = set(clause_spans(text, words))
    for size, stride in COARSE_WINDOWS:
        for i, j in window_spans(len(words), size, stride):
            if not crosses_paragraph(text, words, i, j):
                spans.add((i, j))
    return sorted(spans)


def stage2_spans(top: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Fine windows (every start position) inside the given spans."""
    spans = set()
    for i0, j0 in top:
        for size in FINE_WINDOWS:
            for i in range(i0, j0 - size + 1):
                spans.add((i, i + size))
    return sorted(spans)


def word_weights(n: int, deltas: list[tuple[int, int, float]]) -> list[float]:
    """Mean drop of the (i, j, delta) spans covering each of ``n`` words."""
    total = [0.0] * n
    count = [0] * n
    for i, j, delta in deltas:
        for k in range(i, j):
            total[k] += delta
            count[k] += 1
    return [t / c if c else 0.0 for t, c in zip(total, count)]


def pick_phrases(
    cands: list[tuple[int, int, float]], top: int = MAX_PHRASES
) -> list[tuple[int, int, float]]:
    """Rank (i, j, delta) spans into non-overlapping phrases.

    For each span with a positive drop, take the shortest span inside it that
    keeps at least ``KEEP_SHORTER`` of its drop, then drop overlaps.
    """
    ranked = sorted(cands, key=lambda x: -x[2])
    picked = []
    for i, j, delta in ranked[:300]:
        if delta <= 0:
            break
        inner = [
            y for y in ranked
            if i <= y[0] and y[1] <= j and y[2] >= KEEP_SHORTER * delta
        ]
        picked.append(min(inner, key=lambda y: (y[1] - y[0], -y[2])))
    picked.sort(key=lambda x: -x[2])
    out, used = [], set()
    for i, j, delta in picked:
        cover = set(range(i, j))
        if cover & used:
            continue
        used |= cover
        out.append((i, j, delta))
        if len(out) >= top:
            break
    return out


def delete_spans(text: str, spans: list[tuple[int, int]]) -> str:
    """Remove character spans, collapsing the space left behind."""
    for s, e in sorted(spans, reverse=True):
        left, right = text[:s], text[e:]
        if left.endswith(" ") and (right.startswith((" ", "\n")) or not right):
            left = left[:-1]
        elif (not left or left.endswith("\n")) and right.startswith(" "):
            right = right[1:]
        text = left + right
    return text


def engine_logits(engine: Any, seqs: list[list[int]], progress: Progress | None = None) -> list[float]:
    """Logits for token sequences, right-padded into small batches.

    The model mean-pools over the attention mask, so right padding gives the
    same logit as an unpadded run. Sorting by length keeps padding small.
    """
    np, _, sess, _, _ = engine
    order = sorted(range(len(seqs)), key=lambda i: len(seqs[i]))
    out = [0.0] * len(seqs)
    for k in range(0, len(order), BATCH_SIZE):
        idx = order[k : k + BATCH_SIZE]
        width = max(len(seqs[i]) for i in idx)
        ids = np.zeros((len(idx), width), dtype=np.int64)
        mask = np.zeros((len(idx), width), dtype=np.int64)
        for row, i in enumerate(idx):
            ids[row, : len(seqs[i])] = seqs[i]
            mask[row, : len(seqs[i])] = 1
        logits = sess.run(["logits"], {"input_ids": ids, "attention_mask": mask})[0]
        for row, value in zip(idx, logits.reshape(-1)):
            out[row] = float(value)
        if progress is not None:
            progress(min(k + BATCH_SIZE, len(order)), len(order))
    return out


def highlight_text(
    text: str,
    *,
    engine: Any = None,
    all_chunks: bool = False,
    top: int = MAX_PHRASES,
    verify: bool = True,
    logits_fn: LogitsFn | None = None,
    progress: Progress | None = None,
) -> HighlightResult:
    """Find the words and phrases that push ``text`` toward the AI label.

    ``logits_fn`` replaces the ONNX engine (list of token sequences -> logits);
    the tests use it with a fake tokenizer passed in ``engine``.
    """
    t0 = time.time()
    eng = engine if engine is not None else _load_engine()
    _, tok, _, bands, _ = eng
    calls = [0, 0]  # sequences scored so far, total expected

    def score(seqs: list[list[int]]) -> list[float]:
        if not seqs:
            return []
        if logits_fn is not None:
            return list(logits_fn(seqs))
        done = calls[0]
        calls[0] += len(seqs)
        hook = None
        if progress is not None:
            hook = lambda k, n: progress(done + k, max(calls[1], done + n))  # noqa: E731
        return engine_logits(eng, seqs, hook)

    doc = _Doc(text, tok, tok.token_to_id("<|endoftext|>"))
    if not text.strip() or not doc.chunks:
        return HighlightResult(0.0, -20.0, "human", [], seconds=time.time() - t0)

    base = score([doc.seq(c) for c in range(len(doc.chunks))])
    doc_logit = aggregate_chunk_logits(base)
    if not doc.words:  # only code fences
        score_ = _sigmoid(doc_logit)
        return HighlightResult(
            score_, doc_logit, _classify_band(score_, bands),
            [_sigmoid(x) for x in base], seconds=time.time() - t0,
        )
    selected = (
        list(range(len(doc.chunks)))
        if all_chunks
        else [max(range(len(base)), key=lambda c: base[c])]
    )

    weights = [0.0] * len(doc.words)
    cands: list[tuple[int, int, float]] = []  # (first word, end word, delta) in doc words
    variants = 0
    for c in selected:
        cw = doc.chunk_words(c)
        cw_spans = [doc.words[w] for w in cw]
        s1 = stage1_spans(text, cw_spans)
        calls[1] = calls[0] + len(s1)
        d1 = score([doc.seq(c, set(cw[i:j])) for i, j in s1])
        stage1 = [(i, j, base[c] - v) for (i, j), v in zip(s1, d1)]
        top_spans = [(i, j) for i, j, _ in sorted(stage1, key=lambda x: -x[2])[:REFINE_TOP]]
        seen = set(s1)
        s2 = [s for s in stage2_spans(top_spans) if s not in seen]
        calls[1] = calls[0] + len(s2)
        d2 = score([doc.seq(c, set(cw[i:j])) for i, j in s2])
        stage2 = [(i, j, base[c] - v) for (i, j), v in zip(s2, d2)]
        variants += len(s1) + len(s2)

        # With several chunks, damp chunks that already read human so the
        # ranking favours chunks that drive the score.
        damp = _sigmoid(base[c]) if len(selected) > 1 else 1.0
        for k, w in enumerate(word_weights(len(cw), stage1)):
            weights[cw[k]] = w * damp
        for i, j, delta in pick_phrases(stage1 + stage2, top):
            cands.append((cw[i], cw[j - 1] + 1, delta * damp))

    chosen = pick_phrases(cands, top)
    phrase_spans = [(doc.words[i][0], doc.words[j - 1][1]) for i, j, _ in chosen]
    deltas: list[tuple[float | None, float | None]] = [(None, None)] * len(chosen)
    if verify and chosen:
        # Doc-level check: delete each phrase alone and rescore all chunks.
        variants_docs = [_Doc(delete_spans(text, [sp]), tok, doc.bos) for sp in phrase_spans]
        seqs, owners = [], []
        for k, vd in enumerate(variants_docs):
            for c in range(len(vd.chunks)):
                seqs.append(vd.seq(c))
                owners.append(k)
        calls[1] = calls[0] + len(seqs)
        logits = score(seqs)
        by_owner: list[list[float]] = [[] for _ in chosen]
        for k, v in zip(owners, logits):
            by_owner[k].append(v)
        best = [
            aggregate_chunk_logits(vs) if vs else -math.inf for vs in by_owner
        ]
        deltas = [
            (_sigmoid(doc_logit) - _sigmoid(b), doc_logit - b) if b > -math.inf else (None, None)
            for b in best
        ]
        variants += len(seqs)

    phrases = [
        Span(s, e, text[s:e], delta, sd, ld)
        for (s, e), (_, _, delta), (sd, ld) in zip(phrase_spans, chosen, deltas)
    ]
    words = [Span(s, e, text[s:e], w) for (s, e), w in zip(doc.words, weights)]
    score_ = _sigmoid(doc_logit)
    return HighlightResult(
        score=score_,
        logit=doc_logit,
        band=_classify_band(score_, bands),
        chunk_scores=[_sigmoid(x) for x in base],
        words=words,
        phrases=phrases,
        variants=variants,
        seconds=time.time() - t0,
    )


# ANSI 256-colour backgrounds from pale to strong red, by weight / max weight.
_ANSI_LEVELS = ((0.08, 224), (0.2, 217), (0.4, 210), (0.65, 203), (1.01, 196))


def render_ansi(text: str, words: list[Span]) -> str:
    top = max([w.weight for w in words] + [1e-9])
    out, pos = [], 0
    for w in words:
        out.append(text[pos : w.start])
        seg = text[w.start : w.end]
        level = w.weight / top
        if level >= _ANSI_LEVELS[0][0]:
            code = next(c for limit, c in _ANSI_LEVELS if level < limit)
            seg = f"\x1b[48;5;{code}m\x1b[38;5;16m{seg}\x1b[0m"
        out.append(seg)
        pos = w.end
    out.append(text[pos:])
    return "".join(out)


def format_phrases(result: HighlightResult) -> list[str]:
    lines = []
    for i, p in enumerate(result.phrases, start=1):
        doc = ""
        if p.score_delta is not None:
            doc = f"  doc score -{p.score_delta:.3f}  doc logit -{p.logit_delta:.2f}"
        lines.append(f"{i:3d}. chunk logit -{p.weight:.2f}{doc}  \"{' '.join(p.text.split())}\"")
    return lines


_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Slop highlights</title>
<style>
:root {{ --bg:#fbfaf8; --fg:#1d1d1f; --muted:#6b6b70; --card:#ffffff; --line:#e4e2de; --hot:255,72,40; --cool:40,120,255; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ --bg:#16171a; --fg:#e8e6e3; --muted:#9a9aa0; --card:#1f2024; --line:#33343a; }} }}
:root[data-theme="dark"] {{ --bg:#16171a; --fg:#e8e6e3; --muted:#9a9aa0; --card:#1f2024; --line:#33343a; }}
body {{ background:var(--bg); color:var(--fg); font:16px/1.6 system-ui,-apple-system,Segoe UI,sans-serif; margin:0; }}
main {{ max-width:780px; margin:0 auto; padding:24px 16px 64px; }}
h1 {{ font-size:20px; margin:0 0 4px; overflow-wrap:anywhere; }}
h2 {{ font-size:17px; margin-top:28px; }}
.meta {{ color:var(--muted); font-size:14px; }}
.score {{ font-size:32px; font-weight:700; }}
.text {{ white-space:pre-wrap; overflow-wrap:anywhere; background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; }}
.w {{ border-radius:3px; }}
.w:hover {{ outline:1px solid var(--muted); }}
table {{ width:100%; border-collapse:collapse; font-size:14px; }}
td, th {{ text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; }}
th {{ color:var(--muted); font-weight:500; }}
td.n {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
.legend span {{ display:inline-block; padding:0 6px; border-radius:3px; margin-right:4px; }}
</style></head><body><main>
<h1>{title}</h1>
<div><span class="score">{score:.3f}</span> <span class="meta">slop score ({band}; per chunk: {chunk_scores})</span></div>
<p class="legend meta">Red words push the text toward AI, blue toward human. Hover a word for its weight (chunk logit drop when deleted).
<span style="background:rgba(var(--hot),.15)">weak</span><span style="background:rgba(var(--hot),.45)">medium</span><span style="background:rgba(var(--hot),.8)">strong</span></p>
<div class="text">{body}</div>
<h2>Top phrases</h2>
<p class="meta">Logit = chunk logit drop when the phrase is deleted. Score = drop of the document score when the phrase alone is deleted.</p>
<table><tr><th>#</th><th>phrase</th><th class="n">logit</th><th class="n">score</th></tr>
{rows}
</table></main></body></html>
"""


def render_html(text: str, result: HighlightResult, title: str) -> str:
    """Self-contained page: heat-coloured text, word tooltips, phrase table."""
    hot = max([w.weight for w in result.words] + [1e-9])
    cool = max([-w.weight for w in result.words] + [1e-9])
    parts, pos = [], 0
    for w in result.words:
        parts.append(html.escape(text[pos : w.start]))
        seg = html.escape(text[w.start : w.end])
        if w.weight > 0:
            style = f"background:rgba(var(--hot),{min(1.0, w.weight / hot) * 0.85:.2f})"
        else:
            style = f"background:rgba(var(--cool),{min(1.0, -w.weight / cool) * 0.35:.2f})"
        if w.weight:
            seg = f'<span class="w" style="{style}" title="{w.weight:+.3f}">{seg}</span>'
        parts.append(seg)
        pos = w.end
    parts.append(html.escape(text[pos:]))
    rows = "\n".join(
        f'<tr><td class="n">{i}</td><td>{html.escape(p.text)}</td>'
        f'<td class="n">-{p.weight:.2f}</td>'
        f'<td class="n">{"" if p.score_delta is None else f"-{p.score_delta:.3f}"}</td></tr>'
        for i, p in enumerate(result.phrases, start=1)
    )
    return _HTML.format(
        title=html.escape(title),
        score=result.score,
        band=result.band,
        chunk_scores=", ".join(f"{s:.2f}" for s in result.chunk_scores),
        body="".join(parts),
        rows=rows,
    )
