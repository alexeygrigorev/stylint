"""Optional NLP-based prose checks (off by default).

These checks are heavier than the regex rules: they POS-tag prose to
spot undesirable constructs. They run only when the user passes
``--nlp`` AND there is text to check.

Design notes:

- nltk and its tagger are imported/loaded *lazily* (see ``_tagger``).
  Importing this module must NOT import nltk, so default runs stay
  fast and the dependency stays optional.
- The engine is nltk's ``averaged_perceptron_tagger`` (perceptron POS
  tagger). It loads in ~0.2-0.3s, far lighter than spaCy's parser,
  and POS tags alone are enough to spot the constructs we care about.
- Each check is a small generator that takes a single line of prose and
  yields ``NlpFinding`` records (tag + message + offending span). New
  NLP checks can be added as sibling ``_check_*`` functions and wired
  into ``CHECKS``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Iterator

from .tags import Tag

# ---------------------------------------------------------------------------
# Lazy engine loading
# ---------------------------------------------------------------------------

# Cached after the first successful load. Holds a callable that maps a
# list of tokens to a list of (token, pos_tag) pairs, plus a tokenizer.
_TAGGER: Callable[[list[str]], list[tuple[str, str]]] | None = None
_TOKENIZE: Callable[[str], list[str]] | None = None


class NlpUnavailableError(RuntimeError):
    """Raised when --nlp is requested but nltk or its tagger data is
    missing. Carries an actionable, install-focused message."""


_INSTALL_HINT = (
    "NLP checks require the optional 'nlp' extra.\n"
    "  Install it with:  pip install \"stylint[nlp]\"\n"
    "Then fetch the tagger data once:\n"
    "  python -m nltk.downloader averaged_perceptron_tagger_eng"
)


def _load_engine() -> tuple[
    Callable[[list[str]], list[tuple[str, str]]],
    Callable[[str], list[str]],
]:
    """Import nltk and load the perceptron tagger. Cached. Raises
    NlpUnavailableError with an actionable message on any failure."""
    global _TAGGER, _TOKENIZE
    if _TAGGER is not None and _TOKENIZE is not None:
        return _TAGGER, _TOKENIZE

    try:
        from nltk.tag import pos_tag
        from nltk.tokenize import TreebankWordTokenizer
    except ImportError as exc:  # nltk not installed
        raise NlpUnavailableError(
            f"Could not import nltk: {exc}.\n{_INSTALL_HINT}"
        ) from exc

    tokenizer = TreebankWordTokenizer()

    def tag(tokens: list[str]) -> list[tuple[str, str]]:
        return pos_tag(tokens)

    # Force the tagger data to load now so a missing-data error surfaces
    # as a clean NlpUnavailableError rather than mid-check.
    try:
        tag(["test", "sentence"])
    except LookupError as exc:  # tagger data not downloaded
        raise NlpUnavailableError(
            "The nltk perceptron tagger data is not installed.\n"
            f"{_INSTALL_HINT}"
        ) from exc

    _TAGGER = tag
    _TOKENIZE = tokenizer.tokenize
    return _TAGGER, _TOKENIZE


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NlpFinding:
    """A single NLP-detected construct on one line of prose."""

    tag: Tag
    message: str
    span: str
    start: int = -1
    end: int = -1


# ---------------------------------------------------------------------------
# Passive voice
# ---------------------------------------------------------------------------

# Forms of "to be" that can head a passive construction.
_BE_FORMS = {
    "is", "are", "was", "were", "be", "been", "being", "am",
}

# Contraction tails that stand in for a form of "be" (he's gone,
# they're tracked, I'm blocked). nltk's tokenizer splits "'s"/"'re"/"'m"
# off as their own tokens.
_BE_CONTRACTIONS = {"'s", "'re", "'m"}

# Past participles that, without an expressed by-agent, are almost
# always predicate adjectives, result states or fixed idioms rather
# than an action being reported in passive voice. An explicit by-agent
# overrides the suppression: "the report was finished" names a state,
# while "the report was finished by Ana" names Ana's action.
# (e.g. "is based on", "is done", "is gone", "is located", "is tired".)
_PARTICIPLE_ALLOWLIST = {
    "based",       # "is based on" - idiomatic
    "done",        # "is done" - state, not action
    "gone",        # "is gone" - state
    "located",     # "is located" - state
    "tired",       # predicate adjective
    "interested",  # predicate adjective (usually tagged JJ anyway)
    "involved",    # "is involved" - state
    "related",     # "is related to" - state
    "supposed",    # "is supposed to" - modal idiom
    "used",        # "is used to" / modal idiom
    "known",       # "is known as/for" - often stative
    "planned",     # usually attributive ("planned follow-ups"), not passive
    "allowed",     # "is allowed to" - permission state
    "expected",    # "is expected" - "is normal / no surprise", a state
    "closed",      # "the door is closed" - state, unless an agent closes it
    "finished",    # result state, unless "finished by <agent>"
    "locked",      # state, unless "locked by <agent>"
    "seated",      # arrangement state, unless "seated by <agent>"
    "dressed",     # appearance state, unless "dressed by <agent>"
    "broken",      # condition, unless "broken by <agent>"
    "prepared",    # readiness state, unless "prepared by <agent>"
    "married",     # status, unless "married by <officiant>"
    "worried",     # feeling state, unless "worried by <cause/agent>"
    "pleased",     # feeling state, unless "pleased by <cause/agent>"
    "surprised",   # feeling state, unless "surprised by <cause/agent>"
    "bored",       # feeling state, unless "bored by <cause/agent>"
    "scared",      # feeling state, unless "scared by <cause/agent>"
    "excited",     # feeling state, unless "excited by <cause/agent>"
    "satisfied",   # feeling state, unless "satisfied by <cause/agent>"
    # Adjectives the POS tagger mislabels as past participles (VBN).
    "simpler",     # comparative adjective, never a participle
    "fine",        # flat adjective ("that is fine")
}

# Forms of "get" that can head a get-passive ("got restarted",
# "gets reviewed", "is getting rebuilt"). The participle must follow
# directly, allowing only adverbs: an intervening noun phrase makes
# the construction causative instead ("she got the report written").
_GET_FORMS = {"get", "gets", "got", "getting"}

# How many tokens after the "be" form we still treat a VBN as the
# participle of that "be" (covers "was quietly deleted by", "is now
# being rebuilt"). Small window keeps it tight and cheap.
_PASSIVE_WINDOW = 4

_AGENT_PHRASE_POS = {
    "CD", "DT", "JJ", "JJR", "JJS", "NN", "NNS", "NNP", "NNPS",
    "POS", "PRP$", "FW",
}


def _token_offsets(line: str, tokens: list[str]) -> list[tuple[int, int]]:
    """Best-effort character offsets for tokenizer output in ``line``."""
    offsets: list[tuple[int, int]] = []
    cursor = 0
    for token in tokens:
        start = line.find(token, cursor)
        if start < 0:
            start = cursor
            end = start + len(token)
        else:
            end = start + len(token)
        offsets.append((start, end))
        cursor = end
    return offsets


def _is_participle(word: str, pos: str) -> bool:
    """Whether a token can be the participle of a passive.

    The tagger sometimes labels a true participle JJ after "be" or
    "get" ("files are uploaded", "files get uploaded"). An -ed token
    tagged JJ is therefore a candidate too; the stative allowlist
    below still suppresses the adjective readings ("is interested",
    "is tired") unless a by-agent is expressed.
    """
    return pos == "VBN" or (pos == "JJ" and word.lower().endswith("ed"))


def _agent_end(tagged: list[tuple[str, str]], participle_at: int) -> int:
    """Return the last token index of an explicit by-agent phrase.

    Returns ``participle_at`` when no by-agent follows. A short adverb
    may sit between the participle and "by" ("reviewed carefully by
    Ana"). The agent phrase itself is the following determiner /
    adjective / noun run, which covers names and noun compounds
    without swallowing the next clause.
    """
    n = len(tagged)
    j = participle_at + 1
    adverbs = 0
    while j < n and tagged[j][1] == "RB" and adverbs < 2:
        j += 1
        adverbs += 1
    if j >= n or tagged[j][0].lower() != "by":
        return participle_at
    end = j
    k = j + 1
    while k < n:
        word, pos = tagged[k]
        if pos in _AGENT_PHRASE_POS or word in {"-", "&"}:
            end = k
            k += 1
            continue
        break
    return end if end > j else participle_at


def _passive_finding(
    line: str,
    offsets: list[tuple[int, int]] | None,
    start_at: int,
    end_at: int,
    fallback: str,
) -> NlpFinding:
    if offsets is not None and line:
        start = offsets[start_at][0]
        end = offsets[end_at][1]
        span = line[start:end]
    else:
        start = -1
        end = -1
        span = fallback
    return NlpFinding(
        tag=Tag.PASSIVE_VOICE,
        message=(
            f"passive voice ('{span}'); rewrite in active "
            "voice: name who does the action"
        ),
        span=span,
        start=start,
        end=end,
    )


def _check_passive_voice(
    tokens: list[str],
    tagged: list[tuple[str, str]],
    line: str = "",
    offsets: list[tuple[int, int]] | None = None,
) -> Iterator[NlpFinding]:
    """Yield passive-voice findings for be/get + past-participle forms.

    Covers agented and agentless be-passives and get-passives. A
    participle from the stative allowlist is suppressed unless an
    explicit by-agent turns the state reading into an action.
    """
    n = len(tagged)
    seen_at: set[int] = set()

    for i, (word, pos) in enumerate(tagged):
        low = word.lower()
        is_be = low in _BE_FORMS
        if not is_be and low in _BE_CONTRACTIONS:
            # "'s" is ambiguous: possessive (tagged POS, e.g. "Cloudflare's
            # managed db") vs a contraction of "is" (tagged VBZ, e.g. "it's
            # deleted"). Only the verb reading heads a passive.
            is_be = pos != "POS"

        if is_be:
            # Scan forward a few tokens for a past participle.
            for j in range(i + 1, min(i + 1 + _PASSIVE_WINDOW, n)):
                w2, pos2 = tagged[j]
                w2_low = w2.lower()
                if _is_participle(w2, pos2):
                    if j in seen_at:
                        break
                    agent_end = _agent_end(tagged, j)
                    if w2_low in _PARTICIPLE_ALLOWLIST and agent_end == j:
                        break
                    seen_at.add(j)
                    fallback = (
                        f"{word} ... {w2}" if j > i + 1 else f"{word} {w2}"
                    )
                    yield _passive_finding(
                        line, offsets, i, agent_end, fallback
                    )
                    break
                # Stop scanning past another finite verb or sentence
                # break to avoid leaking across clauses.
                if pos2 in {"VBZ", "VBD", "VBP", "MD"} and w2_low not in _BE_FORMS:
                    break

        if low in _GET_FORMS and pos in {"VB", "VBP", "VBZ", "VBD", "VBG"}:
            # A get-passive's participle follows directly, allowing
            # adverbs only. Any determiner, pronoun or noun first is
            # the object of a causative or an ordinary "get" verb.
            for j in range(i + 1, min(i + 3, n)):
                w2, pos2 = tagged[j]
                if pos2 == "RB":
                    continue
                if not _is_participle(w2, pos2) or j in seen_at:
                    break
                agent_end = _agent_end(tagged, j)
                if w2.lower() in _PARTICIPLE_ALLOWLIST and agent_end == j:
                    break
                seen_at.add(j)
                fallback = f"{word} ... {w2}" if j > i + 1 else f"{word} {w2}"
                yield _passive_finding(line, offsets, i, agent_end, fallback)
                break


# ---------------------------------------------------------------------------
# Registry of NLP checks. Add new constructs here.
# ---------------------------------------------------------------------------

# Each check takes (tokens, tagged, line, offsets) and yields
# NlpFinding. The line and offsets let a check report the exact span.
CHECKS: tuple[
    Callable[
        [list[str], list[tuple[str, str]], str, list[tuple[int, int]] | None],
        Iterable[NlpFinding],
    ], ...
] = (
    _check_passive_voice,
)


def check_line(line: str) -> list[NlpFinding]:
    """Run every enabled NLP check over one line of prose.

    Loads the tagger lazily on first use. Returns an empty list for
    blank/whitespace-only input without touching the engine.
    """
    if not line or not line.strip():
        return []
    tag, tokenize = _load_engine()
    tokens = tokenize(line)
    if not tokens:
        return []
    tagged = tag(tokens)
    offsets = _token_offsets(line, tokens)
    findings: list[NlpFinding] = []
    for check in CHECKS:
        findings.extend(check(tokens, tagged, line, offsets))
    return findings
