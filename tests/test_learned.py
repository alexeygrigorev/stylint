"""The learned highlighter is the primary bank-highlight source;
every failure mode must land on the pattern highlighter unchanged."""

import argparse
import io
import json

import pytest

from stylint import learned
from stylint.bank import ANIMACY_CATEGORY, BankHit
from stylint.cli import _bank_hits_for


class FakeResponse:
    def __init__(self, payload, status=200):
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture(autouse=True)
def _no_probe(monkeypatch):
    monkeypatch.setattr(learned, "_reachable", lambda url: True)
    monkeypatch.delenv("STYLINT_LEARNED", raising=False)
    monkeypatch.delenv("STYLINT_LEARNED_URL", raising=False)


def _serve(monkeypatch, payload, status=200):
    monkeypatch.setattr(
        learned.urllib.request, "urlopen",
        lambda req, timeout=None: FakeResponse(payload, status),
    )


def test_spans_become_per_line_hits(monkeypatch):
    text = "The text points at the gap.\nThe file was deleted by the script."
    _serve(monkeypatch, {
        "model": "highlighter-v10-ep4",
        "spans": [
            {"start": 0, "end": 15, "label": "ANIMACY"},
            {"start": 37, "end": 62, "label": "PASSIVE"},
        ],
    })
    hits = learned.learned_hits(text)
    assert hits == [
        BankHit(1, 0, 15, "The text points", ANIMACY_CATEGORY,
                "learned: highlighter-v10-ep4"),
        BankHit(2, 9, 34, "was deleted by the script",
                learned.PASSIVE_CATEGORY, "learned: highlighter-v10-ep4"),
    ]


def test_empty_spans_are_a_real_answer(monkeypatch):
    _serve(monkeypatch, {"model": "m", "spans": []})
    assert learned.learned_hits("Clean text.") == []


def test_transport_error_falls_back(monkeypatch):
    def boom(req, timeout=None):
        raise OSError("connection refused")

    monkeypatch.setattr(learned.urllib.request, "urlopen", boom)
    assert learned.learned_hits("Anything.") is None


def test_non_200_falls_back(monkeypatch):
    _serve(monkeypatch, {"error": "x"}, status=500)
    assert learned.learned_hits("Anything.") is None


def test_malformed_payload_falls_back(monkeypatch):
    _serve(monkeypatch, {"spans": "not-a-list"})
    assert learned.learned_hits("Anything.") is None


def test_disabled_never_calls(monkeypatch):
    monkeypatch.setenv("STYLINT_LEARNED", "off")
    called = []
    monkeypatch.setattr(
        learned.urllib.request, "urlopen",
        lambda req, timeout=None: called.append(req),
    )
    assert learned.learned_hits("Anything.") is None
    assert called == []


def test_unreachable_probe_falls_back(monkeypatch):
    monkeypatch.setattr(learned, "_reachable", lambda url: False)
    called = []
    monkeypatch.setattr(
        learned.urllib.request, "urlopen",
        lambda req, timeout=None: called.append(req),
    )
    assert learned.learned_hits("Anything.") is None
    assert called == []


def _args():
    return argparse.Namespace(bank=None)


def test_entry_point_prefers_learned(monkeypatch):
    sentinel = [BankHit(1, 0, 3, "abc", "cat", "learned: m")]
    monkeypatch.setattr("stylint.learned.learned_hits", lambda text: sentinel)
    assert _bank_hits_for("abc", _args()) == sentinel


def test_entry_point_falls_back_to_patterns(monkeypatch):
    sentinel = [BankHit(1, 0, 3, "abc", "cat", "bank: x")]
    monkeypatch.setattr("stylint.learned.learned_hits", lambda text: None)
    monkeypatch.setattr("stylint.bank.find_bank_hits",
                        lambda text, entries=None: sentinel)
    assert _bank_hits_for("abc", _args()) == sentinel
