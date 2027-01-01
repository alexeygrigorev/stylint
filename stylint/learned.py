"""Learned-highlighter client: the primary source for bank highlighting.

The learned highlighter (v10, a token-classification model trained to
find animacy and passive spans by meaning, not by word lists) is served
on pgx2, port 8011, localhost-bound like the unslop service on 8010 and
reached the same way (on pgx2 itself, or through an ssh tunnel).
``find_bank_hits`` stays the fallback: any failure here — the disable
switch set, the endpoint unreachable, a timeout, a non-200 reply, a
malformed payload — returns None and the caller uses the pattern
highlighter exactly as before.

Configuration, all through the environment:
- ``STYLINT_LEARNED=off`` disables the learned call entirely.
- ``STYLINT_LEARNED_URL`` overrides the endpoint
  (default ``http://127.0.0.1:8011/highlight``).
- ``STYLINT_LEARNED_TIMEOUT`` seconds for the request (default 30);
  a separate 2-second connect probe keeps a blackholed host from
  stalling the fallback.
"""

from __future__ import annotations

import json
import os
import socket
from urllib.parse import urlparse
import urllib.request

from .bank import ANIMACY_CATEGORY, BankHit

DEFAULT_URL = "http://127.0.0.1:8011/highlight"
PASSIVE_CATEGORY = "passive voice construction"
_CATEGORIES = {"ANIMACY": ANIMACY_CATEGORY, "PASSIVE": PASSIVE_CATEGORY}
CONNECT_PROBE_SECONDS = 2.0


def _endpoint() -> str | None:
    if os.environ.get("STYLINT_LEARNED", "").lower() == "off":
        return None
    return os.environ.get("STYLINT_LEARNED_URL", DEFAULT_URL)


def _reachable(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname
    if host is None:
        return False
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=CONNECT_PROBE_SECONDS):
            return True
    except OSError:
        return False


def _to_hits(text: str, spans: list, model: str) -> list[BankHit]:
    """Endpoint spans carry document offsets; BankHit is per line."""
    line_starts = [0]
    for i, ch in enumerate(text):
        if ch == "\n":
            line_starts.append(i + 1)
    hits: list[BankHit] = []
    for span in spans:
        start, end, label = span["start"], span["end"], span["label"]
        if label not in _CATEGORIES or not (0 <= start < end <= len(text)):
            continue
        line_idx = max(i for i, ls in enumerate(line_starts) if ls <= start)
        base = line_starts[line_idx]
        hits.append(BankHit(
            line_idx + 1, start - base, end - base, text[start:end],
            _CATEGORIES[label], f"learned: {model}",
        ))
    hits.sort(key=lambda h: (h.line_no, h.start))
    return hits


def learned_hits(text: str) -> list[BankHit] | None:
    """Spans from the learned highlighter, or None to use the fallback.

    An empty list is a real answer (the model found nothing), not a
    failure: only transport and payload problems return None.
    """
    url = _endpoint()
    if url is None or not _reachable(url):
        return None
    try:
        timeout = float(os.environ.get("STYLINT_LEARNED_TIMEOUT", "30"))
    except ValueError:
        timeout = 30.0
    request = urllib.request.Request(
        url,
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                return None
            payload = json.loads(response.read().decode("utf-8"))
        spans = payload["spans"]
        if not isinstance(spans, list):
            return None
        model = payload.get("model", "learned-highlighter")
        return _to_hits(text, spans, model)
    except Exception:
        return None
