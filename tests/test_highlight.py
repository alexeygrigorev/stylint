"""Tests for the phrase-level slop highlighter (stylint.highlight)."""

from __future__ import annotations

import json
import re
import sys

import pytest

from stylint import highlight, slop
from stylint.cli import main as cli_main


class _Encoded:
    def __init__(self, ids, offsets):
        self.ids = ids
        self.offsets = offsets


class _WordTokenizer:
    """One token per word; the id is a stable hash of the lowercased word."""

    def __init__(self):
        self.vocab: dict[str, int] = {}

    def encode(self, text, add_special_tokens=False):
        ids, offsets = [], []
        for m in re.finditer(r"\S+", text):
            word = m.group().lower().strip(".,")
            ids.append(self.vocab.setdefault(word, len(self.vocab) + 1))
            offsets.append((m.start(), m.end()))
        return _Encoded(ids, offsets)

    def token_to_id(self, token):
        return 0


BANDS = {"human_max": 0.15, "generated_min": 0.75}


def _fake(trigger_words, base=-2.0, bump=3.0):
    """Engine + logits_fn: logit rises by ``bump`` per trigger word present."""
    tok = _WordTokenizer()
    engine = (None, tok, None, BANDS, None)

    def logits_fn(seqs):
        ids = {tok.vocab[w] for w in trigger_words if w in tok.vocab}
        return [base + bump * sum(1 for t in s if t in ids) for s in seqs]

    return engine, logits_fn


def test_window_spans_cover_tail_and_skip_single_words():
    assert highlight.window_spans(10, 4, 2) == [(0, 4), (2, 6), (4, 8), (6, 10)]
    # the tail window is cut at n
    assert highlight.window_spans(9, 4, 2) == [(0, 4), (2, 6), (4, 8), (6, 9)]
    assert highlight.window_spans(3, 8, 4) == [(0, 3)]
    assert highlight.window_spans(1, 4, 2) == []


def test_clause_and_stage1_spans_respect_paragraphs():
    text = "First part, second part.\n\nNew paragraph here"
    words = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    assert highlight.clause_spans(text, words) == [(0, 2), (2, 4), (4, 7)]
    assert highlight.crosses_paragraph(text, words, 3, 5)
    assert not highlight.crosses_paragraph(text, words, 0, 4)
    spans = highlight.stage1_spans(text, words)
    assert all(not highlight.crosses_paragraph(text, words, i, j) for i, j in spans)
    assert (0, 4) in spans and (4, 7) in spans


def test_stage2_spans_stay_inside_parents():
    spans = highlight.stage2_spans([(0, 4)])
    assert spans == [(0, 2), (0, 3), (1, 3), (1, 4), (2, 4)]


def test_word_weights_average_covering_spans():
    weights = highlight.word_weights(4, [(0, 2, 1.0), (1, 3, 3.0)])
    assert weights == [1.0, 2.0, 3.0, 0.0]


def test_pick_phrases_prefers_short_span_and_drops_overlaps():
    cands = [
        (0, 8, 2.0),   # long span
        (2, 4, 1.8),   # inside it, keeps 90% of the drop -> replaces it
        (3, 6, 1.5),   # overlaps the chosen (2, 4)
        (10, 12, 0.5),
        (14, 16, -0.3),  # pushes toward human: never a phrase
    ]
    assert highlight.pick_phrases(cands) == [(2, 4, 1.8), (10, 12, 0.5)]
    assert highlight.pick_phrases(cands, top=1) == [(2, 4, 1.8)]


def test_delete_spans_collapses_spaces():
    assert highlight.delete_spans("a b c d", [(2, 3)]) == "a c d"
    assert highlight.delete_spans("a b c", [(0, 1)]) == "b c"
    assert highlight.delete_spans("a b\nc", [(2, 3)]) == "a\nc"


def test_highlight_text_finds_trigger_phrase_with_fake_scorer():
    text = (
        "We measured latency on a laptop and wrote down the numbers.\n\n"
        "This tool will seamlessly unlock robust insights for your team today.\n\n"
        "The script took four minutes."
    )
    engine, logits_fn = _fake(["seamlessly", "unlock", "robust"])
    res = highlight.highlight_text(text, engine=engine, logits_fn=logits_fn)

    assert res.logit == pytest.approx(7.0)
    assert res.score == pytest.approx(1 / (1 + 2.718281828 ** -7.0), rel=1e-6)
    assert res.band == "ai-generated"
    top = res.phrases[0]
    assert "seamlessly unlock robust" in top.text
    assert top.weight == pytest.approx(9.0)
    assert top.logit_delta == pytest.approx(9.0)
    weights = {w.text: w.weight for w in res.words}
    assert weights["unlock"] > 0
    assert weights["laptop"] == 0
    # windows never cross a paragraph break, so the other paragraphs stay cold
    assert all(w.weight == 0 for w in res.words if w.start < 60 or w.start > 130)
    as_dict = res.to_dict()
    assert {"start", "end", "text", "weight"} <= set(as_dict["phrases"][0])
    assert as_dict["phrases"][0]["text"] == text[top.start : top.end]


def test_highlight_skips_fenced_code_and_empty_text():
    engine, logits_fn = _fake(["unlock"])
    text = "Plain words here.\n\n```\nunlock unlock\n```\n"
    res = highlight.highlight_text(text, engine=engine, logits_fn=logits_fn)
    assert all("unlock" not in w.text for w in res.words)
    assert res.phrases == []

    empty = highlight.highlight_text("  \n", engine=engine, logits_fn=logits_fn)
    assert empty.score == 0.0 and empty.words == []


def test_render_html_and_ansi():
    engine, logits_fn = _fake(["unlock"])
    text = "We will unlock value <now> for everyone."
    res = highlight.highlight_text(text, engine=engine, logits_fn=logits_fn)
    page = highlight.render_html(text, res, "post.md")
    assert page.startswith("<!doctype html>")
    assert "&lt;now&gt;" in page
    assert 'title="+' in page
    assert "prefers-color-scheme: dark" in page
    assert "\x1b[48;5;" in highlight.render_ansi(text, res.words)


def test_cli_highlight_json(monkeypatch, capsys, tmp_path):
    engine, logits_fn = _fake(["unlock"])
    monkeypatch.setattr(slop, "_load_engine", lambda *a, **k: engine)
    real = highlight.highlight_text
    monkeypatch.setattr(
        highlight, "highlight_text",
        lambda text, **kw: real(text, **{**kw, "logits_fn": logits_fn}),
    )
    page = tmp_path / "post.md"
    page.write_text("---\ntitle: T\n---\nThis will unlock everything for you.\n", encoding="utf-8")
    html_out = tmp_path / "out.html"

    monkeypatch.setattr(
        sys, "argv",
        ["stylint", "--highlight-json", "-", "--highlight-html", str(html_out), str(page)],
    )
    assert cli_main() == 0
    data = json.loads(capsys.readouterr().out)
    assert data["phrases"][0]["text"].startswith("unlock") or "unlock" in data["phrases"][0]["text"]
    assert html_out.read_text(encoding="utf-8").startswith("<!doctype html>")

    monkeypatch.setattr(sys, "argv", ["stylint", "--highlight", str(page)])
    assert cli_main() == 0
    out = capsys.readouterr().out
    assert "slop score" in out and "Top phrases" in out

    monkeypatch.setattr(sys, "argv", ["stylint", "--highlight", str(tmp_path / "nope.md")])
    assert cli_main() == 2


def _model_ready() -> bool:
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
        import tokenizers  # noqa: F401
    except ImportError:
        return False
    model_dir = slop.resolve_model_dir()
    return all((model_dir / name).is_file() for name in slop.REQUIRED_LOCAL_FILES)


# Runs the real ONNX model; needs the optional 'slop' extra and the
# downloaded weights, and skips cleanly without them (as in CI).
@pytest.mark.skipif(not _model_ready(), reason="slop extra or model weights not installed")
def test_highlight_real_model_matches_score_text():
    text = (
        "In today's fast-paced digital landscape, it's important to note that "
        "teams must leverage robust, scalable solutions to unlock their full "
        "potential. We ran the benchmark on a laptop."
    )
    engine = slop._load_engine()
    res = highlight.highlight_text(text, engine=engine)
    assert res.score == pytest.approx(slop.score_text(text, engine=engine).score, abs=1e-4)
    assert res.phrases
    assert res.phrases[0].weight > 0
    assert len(res.words) == len(text.split())
