"""Tests for the animacy check (stylint/animacy.py, Tag.ANIMACY).

The check is the mechanical form of standing correction t3060u
("People act, things do not") for animate-only verbs: need, want,
decide, try, hope, believe and their kin must not have an inanimate
subject. Eval cases are fixed by the task that commissioned the
stage (Alexey, 29 Dec 2026):

- positive: "If the first place needs you every day, don't start a
  second one." MUST be caught (it reached Alexey with a manual bank
  check recording "patterns: none");
- negatives: the same verbs with a person or a company/organisation
  subject, and the "Good" examples of t3060u itself, must NOT fire.
"""

from pathlib import Path

import pytest

from stylint.animacy import find_animacy
from stylint.lint import check_page
from stylint.tags import Tag


def _phrases(line: str) -> list[str]:
    return [h.phrase for h in find_animacy(line)]


# ---------------------------------------------------------------------------
# Positive cases: inanimate subject + animate-only verb.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line, phrase",
    [
        # The commissioned eval case (Alexey, 29 Dec 2026).
        (
            "If the first place needs you every day, don't start a second one.",
            "the first place needs",
        ),
        ("The newsletter wants you to sign up.", "The newsletter wants"),
        ("The system decides when to retry.", "The system decides"),
        ("The course needs a different example here.", "The course needs"),
        ("The document hopes to explain the setup.", "The document hopes"),
        ("The model learns from the data.", "The model learns"),
        ("The model is learning from the data.", "The model is learning"),
        ("The pipeline tries to reconnect.", "The pipeline tries"),
        ("Does the course need a browser?", "the course need"),
        ("The channel needed a second moderator.", "The channel needed"),
        (
            "The data that the model needs is labelled.",
            "the model needs",
        ),
        (
            "The article believes the reader already knows this.",
            "The article believes",
        ),
        ("The market wants a correction.", "The market wants"),
        ("This workflow expects a clean input.", "This workflow expects"),
        # A plural inanimate subject with a bare verb still fires
        # (quoted in the slop bank itself, lens 45 field test).
        ("The methods decide the outcome.", "The methods decide"),
    ],
)
def test_flags_inanimate_subject(line, phrase):
    assert _phrases(line) == [phrase]


def test_hit_carries_subject_and_verb():
    hits = find_animacy("If the first place needs you every day.")
    assert len(hits) == 1
    assert hits[0].subject == "place"
    assert hits[0].verb == "needs"
    assert hits[0].verb_base == "need"


# ---------------------------------------------------------------------------
# Negative cases: legitimate subjects and out-of-class verbs.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        # t3060u "Good" examples, verbatim from the criterion.
        "We place the primary slot at the top.",
        "We place the post in the Events section.",
        "We send the newsletter on Monday.",
        # Same verbs, person subjects.
        "The students need more time.",
        "The instructor hopes to finish early.",
        "She teaches the course on Mondays.",
        "You need the first place every day.",
        "I hope the course helps you.",
        # Same verbs, company / organisation / collective subjects.
        "The company needs more time to decide.",
        "Our team decided to wait.",
        "DataTalks.Club wants to thank its sponsors.",
        # The animate verb belongs to a person inside a relative clause.
        "A channel you need is listed below.",
        "The course that students need is full.",
        "The readers who want more can subscribe.",
        # An object + infinitive: the decider is "we", not the system.
        "We want the system to retry.",
        # A bare infinitive after "to": the noun before "to" is the
        # infinitive's object ("we use the answers to plan ...").
        # Real false positive from the lens 45 field test.
        "We use the answers to plan next year's courses and events.",
        # "Plan" as a noun in a compound, not a verb. Real false
        # positive from the slop bank itself (lens 45 field test).
        "Do not glue a project plan to a self-reference.",
        # -ing noun compounds, not verbs (survey skeleton draft,
        # lens 45 field test).
        "Machine learning is a field of computer science.",
        "We use the results for course planning.",
        # The subject is "respondents", a person noun (survey
        # skeleton table labels, lens 45 field test).
        "Skills respondents most want to learn this year.",
        "Courses respondents plan to take in 2027.",
        # Verbs things can legitimately do are not in the class.
        "The form requires a signature.",
        "A Python example checks the reconstruction.",
    ],
)
def test_does_not_flag_legitimate_subjects(line):
    assert find_animacy(line) == []


@pytest.mark.parametrize(
    "line",
    [
        # t3060u "Bad" examples whose verbs are outside the
        # animate-only class (a position verb, a motion verb). The
        # criterion still bans them; this stage does not claim them.
        # Recorded as known non-coverage in the lens 45 report.
        "The primary slot sits at the top.",
        "The post sits in the Events section.",
        "The newsletter goes out on Monday.",
    ],
)
def test_criterion_examples_outside_verb_class_do_not_fire(line):
    assert find_animacy(line) == []


# ---------------------------------------------------------------------------
# Integration: the lint run emits [animacy] findings by default.
# ---------------------------------------------------------------------------


def test_check_page_emits_animacy_tag(tmp_path: Path):
    page = tmp_path / "01-page.md"
    page.write_text(
        "# Title\n\nIf the first place needs you every day, "
        "don't start a second one.\n"
    )
    findings = check_page(tmp_path, page)
    animacy = [f for f in findings if f.tag == Tag.ANIMACY]
    assert len(animacy) == 1
    assert "animate action attributed to an inanimate subject" in animacy[0].message
    assert "t3060u" in animacy[0].message


def test_check_page_clean_for_person_subject(tmp_path: Path):
    page = tmp_path / "01-page.md"
    page.write_text("# Title\n\nWe send the newsletter on Monday.\n")
    findings = check_page(tmp_path, page)
    assert [f for f in findings if f.tag == Tag.ANIMACY] == []
