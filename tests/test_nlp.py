"""Tests for the optional NLP-based checks (stylint/nlp.py)."""

import builtins

import pytest

from stylint import nlp
from stylint.tags import Tag


def _nlp_engine_ready():
    """The tagger needs nltk AND its downloaded data; mirror the CLI's
    warm-up so the tests skip cleanly when either is missing."""
    try:
        from stylint import nlp as _nlp
        _nlp.check_line("warm up the tagger")
    except Exception:
        return False
    return True


# Tests that exercise the real tagger need the optional 'nlp' extra
# (pip install "stylint[nlp]"). The error-path tests below run without it.
_needs_nltk = pytest.mark.skipif(
    not _nlp_engine_ready(), reason="nltk/tagger data not installed (optional 'nlp' extra)"
)


def _tags(line):
    return [f.tag for f in nlp.check_line(line)]


@_needs_nltk
def test_flags_simple_passive():
    findings = nlp.check_line("the file was deleted by the script")
    assert [f.tag for f in findings] == [Tag.PASSIVE_VOICE]
    assert "active voice" in findings[0].message
    assert "deleted" in findings[0].span


@_needs_nltk
def test_flags_agentless_passive():
    assert _tags("mistakes were made") == [Tag.PASSIVE_VOICE]


@_needs_nltk
def test_does_not_flag_active_voice():
    assert _tags("the script deletes the file") == []


@_needs_nltk
def test_allowlist_suppresses_predicate_idioms():
    # "is based on" and "is done" are stative idioms, not true passives.
    assert _tags("the pipeline is based on a queue") == []
    assert _tags("the migration is done") == []


PASSIVE_FIXTURES = [
    "The file was deleted by the script.",
    "Mistakes were made.",
    "The report was quietly reviewed by Ana.",
    "The issue is being investigated.",
    "The files have been archived.",
    "The package will be delivered tomorrow.",
    "The server got restarted by the script.",
    "He got promoted last year.",
    "The proposal gets reviewed every week.",
    "The cake was eaten by the children.",
    "The house was built in 1900.",
    "The song was sung by the choir.",
    "The letter was written.",
    "The results are shown below.",
    "The window was broken by the ball.",
    "The data was stored in Berlin.",
    "The report was finished by Ana.",
    "The window got broken by the ball.",
    "The applicants are invited to apply.",
    "The book was translated into French.",
    "The files get uploaded every night.",
    "The files are uploaded every night.",
]


@_needs_nltk
@pytest.mark.parametrize("line", PASSIVE_FIXTURES)
def test_passive_fixtures_fire(line):
    findings = nlp.check_line(line)
    assert [f.tag for f in findings] == [Tag.PASSIVE_VOICE]
    assert findings[0].start >= 0
    assert line[findings[0].start:findings[0].end] == findings[0].span


NON_PASSIVE_CONTROLS = [
    "The script deletes the file.",
    "The engineer has deleted the file.",
    "The door is closed.",
    "The pipeline is based on a queue.",
    "The migration is done.",
    "The team is interested in the result.",
    "The report is finished.",
    "The students were seated.",
    "She was dressed in black.",
    "The machine is broken.",
    "The closed door blocked the hall.",
    "She got the report written by Ana.",
    "The team got a new manager.",
    "The child got tired.",
    "The door is locked.",
    "The shop is closed on Sundays.",
]


@_needs_nltk
@pytest.mark.parametrize("line", NON_PASSIVE_CONTROLS)
def test_non_passive_controls_do_not_fire(line):
    assert nlp.check_line(line) == []


@_needs_nltk
def test_passive_span_includes_by_agent():
    line = "The file was deleted by the script."
    finding = nlp.check_line(line)[0]
    assert finding.span == "was deleted by the script"
    assert line[finding.start:finding.end] == finding.span


@_needs_nltk
def test_passive_span_covers_multiple_constructions():
    line = "The data was stored in Berlin and was reviewed by Ana."
    findings = nlp.check_line(line)
    assert [f.span for f in findings] == [
        "was stored",
        "was reviewed by Ana",
    ]


def test_blank_line_does_not_touch_engine(monkeypatch):
    # check_line on empty/whitespace must short-circuit before loading.
    called = {"n": 0}
    monkeypatch.setattr(nlp, "_load_engine", lambda: called.__setitem__("n", 1))
    assert nlp.check_line("   ") == []
    assert called["n"] == 0


def test_missing_nltk_raises_actionable_error(monkeypatch):
    # Reset the cached engine so _load_engine re-imports.
    monkeypatch.setattr(nlp, "_TAGGER", None)
    monkeypatch.setattr(nlp, "_TOKENIZE", None)

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "nltk" or name.startswith("nltk."):
            raise ImportError("No module named nltk")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    with pytest.raises(nlp.NlpUnavailableError) as exc:
        nlp.check_line("the file was deleted")

    msg = str(exc.value)
    assert 'pip install "stylint[nlp]"' in msg
    assert "nltk.downloader" in msg
