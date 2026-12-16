"""Tests for scripts/check_style.py."""

from pathlib import Path

import pytest

from check_style import (
    check_page,
    count_sentences,
    find_gerund_starts,
)
from stylint.patterns import ABSTRACT_SUBJECT_LABELS
from stylint.text import classify_long_with_commas


def make_page(tmp_path: Path, body: str, name: str = "01-page.md") -> tuple[Path, Path]:
    """Create a workshop folder with one markdown page; return (root, page)."""
    folder = tmp_path / "2099-01-01-test"
    folder.mkdir()
    page = folder / name
    page.write_text(body)
    return tmp_path, page


# ---------------------------------------------------------------------------
# Helper-function tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("One sentence.", 1),
        ("One. Two. Three.", 3),
        ("Question? Exclaim! Statement.", 3),
        ("", 0),
    ],
)
def test_count_sentences_plain(text, expected):
    assert count_sentences(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Use foo, e.g. bar.", 1),
        ("This is fine, i.e. so on.", 1),
        ("Do x, y, etc. and stop.", 1),
    ],
)
def test_count_sentences_ignores_abbreviations(text, expected):
    assert count_sentences(text) == expected


def test_count_sentences_ignores_periods_in_backticks():
    # Three real sentences; the backticked code has dots that should be ignored.
    text = "Run `a.b.c.d`. Then look. Then stop."
    assert count_sentences(text) == 3


def test_find_gerund_starts_flags_leading_gerund():
    assert find_gerund_starts("Reading through it, I see X") == ["Reading"]


@pytest.mark.parametrize(
    "text",
    [
        "Spring is fine",
        "String parsing is fine",
        "We are running tests",
    ],
)
def test_find_gerund_starts_negative(text):
    assert find_gerund_starts(text) == []


# ---------------------------------------------------------------------------
# Frontmatter blank-line rule
# ---------------------------------------------------------------------------


def test_frontmatter_missing_blank_line(tmp_path):
    body = "---\ntitle: x\ncontent_id: a\n---\nBody starts immediately.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("insert a blank line between frontmatter and body" in e for e in errors)


def test_frontmatter_with_blank_line_is_clean(tmp_path):
    body = "---\ntitle: x\ncontent_id: a\n---\n\nBody after blank line.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("blank line between frontmatter" in e for e in errors)


# ---------------------------------------------------------------------------
# Banned word
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "word",
    [
        "very",
        "awkward",
        "delve",
        "faithful",
        "prose",
        "shape",
        "contract",
        "rhythm",
        "trick",
        "wire",
        "wired",
        "wiring",
        "signal",
        "signals",
        "signaled",
        "signaling",
        "evidence",
        "Evidence",
        "honest",
        "Honestly",
    ],
)
def test_banned_word_positive(tmp_path, word):
    root, page = make_page(tmp_path, f"This is {word} important.\n")
    errors = check_page(root, page)
    assert any(f"[banned-word] '{word}'" in e for e in errors)


def test_banned_word_negative(tmp_path):
    root, page = make_page(tmp_path, "This is fine text with no flagged words.\n")
    errors = check_page(root, page)
    assert not any("banned word" in e for e in errors)


@pytest.mark.parametrize(
    "body",
    [
        "The NumPy shape is `(10, 3)`.\n",
        "`np.array(data).shape` returns the dimensions.\n",
    ],
)
def test_shape_allowed_for_numpy(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[banned-word] 'shape'" in e for e in errors)


def test_shape_colon_label_is_not_numpy_exception(tmp_path):
    root, page = make_page(tmp_path, "The starting point is the same FAQ agent shape:\n")
    errors = check_page(root, page)
    assert any("[banned-word] 'shape'" in e for e in errors)


# ---------------------------------------------------------------------------
# Banned phrase, single line
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    [
        "at this point",
        "the shape of",
        "on the wire",
        "tight inner loop",
        "lean on",
        "leaned on",
        "one clear",
        "reusable principle",
        "rule of thumb",
        "nothing fancy",
        "fresh struggle",
        "for follow-up reading",
        "nails it",
        "stands in for",
        "packaged up",
        "apply the same pattern",
        "is a good example",
        "all of this",
    ],
)
def test_banned_phrase_single_line_positive(tmp_path, phrase):
    root, page = make_page(tmp_path, f"We talk about {phrase} here.\n")
    errors = check_page(root, page)
    assert any(f"[banned-phrase] '{phrase}'" in e for e in errors)


def test_banned_phrase_single_line_negative(tmp_path):
    root, page = make_page(tmp_path, "We talk about the design and move on.\n")
    errors = check_page(root, page)
    assert not any("banned phrase" in e for e in errors)


@pytest.mark.parametrize("word", ["inspect", "love", "babysit", "babysitting"])
def test_new_banned_words_positive(tmp_path, word):
    root, page = make_page(tmp_path, f"We {word} the result.\n")
    errors = check_page(root, page)
    assert any(f"[banned-word] '{word}'" in e for e in errors)


@pytest.mark.parametrize(
    "body, word",
    [
        ("The process will survive the restart.\n", "survive"),
        ("The process survives the restart.\n", "survives"),
        ("The process survived the restart.\n", "survived"),
        ("The process is surviving the restart.\n", "surviving"),
    ],
)
def test_survive_inflections_are_banned(tmp_path, body, word):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any(f"[banned-word] '{word}'" in e for e in errors)


@pytest.mark.parametrize(
    "body, word",
    [
        ("## The Trap\n", "Trap"),
        ("Many students fall into this trap.\n", "trap"),
        ("There are two traps here.\n", "traps"),
        ("They got trapped in planning.\n", "trapped"),
    ],
)
def test_trap_inflections_are_banned(tmp_path, body, word):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any(f"[banned-word] '{word}'" in e for e in errors)


@pytest.mark.parametrize(
    "body",
    [
        "## Other Signals to Track\n",
        "Clicks send signals to the dashboard.\n",
    ],
)
def test_signal_to_is_banned(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[banned-word] 'Signals'" in e or "[banned-word] 'signals'" in e for e in errors)


@pytest.mark.parametrize(
    "body",
    [
        "The worker sends signals to the child process on shutdown.\n",
        "Register an OS signal handler for SIGTERM.\n",
    ],
)
def test_os_signal_is_banned(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[banned-word] 'signal" in e for e in errors)


def test_banned_phrase_pattern_below_positive(tmp_path):
    root, page = make_page(tmp_path, "The type below matches that shape.\n")
    errors = check_page(root, page)
    assert any("[banned-phrase] 'the/a ... below'" in e for e in errors)


def test_banned_phrase_pattern_below_negative(tmp_path):
    root, page = make_page(tmp_path, "Below, run the command from the project root.\n")
    errors = check_page(root, page)
    assert not any("the/a ... below" in e for e in errors)


@pytest.mark.parametrize(
    "body, label",
    [
        ("Here's a helper that formats the rows.\n", "here is a ..."),
        ("Here is the helper that formats the rows.\n", "here is a ..."),
        ("That buys us a shorter prompt.\n", "buy (transactional metaphor)"),
        ("Most of that weight buys nothing on a free host.\n", "buy (transactional metaphor)"),
        ("## Scope\n\nWe build the app.\n", "scope/source material opener"),
        ("Source material: transcript and notes.\n", "scope/source material opener"),
        ("This write-up is based on a transcript.\n", "this write-up is based on"),
        (
            "The previous lesson put a topic guardrail in front of the FAQ agent.\n",
            "content as actor",
        ),
        (
            "This section builds the final runner.\n",
            "content as actor",
        ),
        (
            "The tutorial installs the package and configures the server.\n",
            "content as actor",
        ),
        (
            "The README deploys the Lambda function.\n",
            "content as actor",
        ),
        (
            "The async lesson showed how to start both tasks.\n",
            "content as actor",
        ),
        (
            "This section explains the event loop.\n",
            "content as actor",
        ),
        (
            "We need two ideas from Python async.\n",
            "need ... ideas",
        ),
        (
            "You need a few ideas before running the code.\n",
            "need ... ideas",
        ),
        (
            "The document field is what makes this ground truth useful.\n",
            "is what makes this",
        ),
        (
            "First, how do we wait for one async call?\n",
            "first, how do we",
        ),
        (
            "The pattern behind these is exposure.\n",
            "pattern behind ... is",
        ),
        (
            "A pattern behind all of this was poor caching.\n",
            "pattern behind ... is",
        ),
        (
            "The pattern behind those wins would be consistency.\n",
            "pattern behind ... is",
        ),
    ],
)
def test_banned_phrase_new_general_patterns_positive(tmp_path, body, label):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    tag = "abstract-subject" if label in ABSTRACT_SUBJECT_LABELS else "banned-phrase"
    assert any(f"[{tag}] '{label}'" in e for e in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "## What earns four points\n",
        "| Criterion | What earns 4 points |\n| --- | --- |\n| Inputs | Both runs use the same inputs. |\n",
        "### What gets one point\n",
    ],
)
def test_rubric_score_scaffolding_is_flagged(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[banned-phrase] 'what earns N points'" in error for error in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "4 points: Both runs use the same inputs.\n",
        "What happens when both runs use the same inputs?\n",
        "The submission earns four points.\n",
    ],
)
def test_direct_scoring_and_regular_questions_are_preserved(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("'what earns N points'" in error for error in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "Which skills stay human, and why does it matter?\n",
        "Taste remains uniquely human.\n",
        "Some parts of the job stayed human.\n",
    ],
)
def test_banned_phrase_stay_human_positive(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[banned-phrase] 'stay human'" in e for e in errors), errors


def test_banned_phrase_stay_human_negative(tmp_path):
    root, page = make_page(tmp_path, "We stay with human reviewers for releases.\n")
    errors = check_page(root, page)
    assert not any("'stay human'" in e for e in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "A sentence or two is plenty.\n",
        "SQLite is plenty here.\n",
        "A sentence or two\nis plenty.\n",
    ],
)
def test_banned_phrase_is_plenty_positive(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[banned-phrase] 'is plenty'" in e for e in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "There is plenty of documentation online.\n",
        "Plenty could go wrong.\n",
        "Write a sentence or two.\n",
    ],
)
def test_banned_phrase_is_plenty_negative(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("'is plenty'" in e for e in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "We hid the pattern behind a helper function.\n",
        "I reuse the same pattern behind every endpoint.\n",
    ],
)
def test_banned_phrase_pattern_behind_negative(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("pattern behind ... is" in e for e in errors), errors


@pytest.mark.parametrize(
    "body, label",
    [
        (
            "The result is ssh-auto-forward-android, written in Kotlin.\n",
            "the/a ... result is",
        ),
        (
            "A small result was that the command stopped failing.\n",
            "the/a ... result is",
        ),
        (
            "The fix is more room for the model to answer.\n",
            "the/a ... fix is",
        ),
        (
            "The flow is simple. I open the app and tap Connect.\n",
            "the/a ... flow is",
        ),
        (
            "The setup is solid: the server is accessible from anywhere.\n",
            "the/a ... setup is",
        ),
        (
            "The final hurdle is input from the phone.\n",
            "the/a ... hurdle is",
        ),
        (
            "A recent example: I needed to select banners.\n",
            "the/a ... example:",
        ),
        (
            "Another practical option is to post screenshots to the issue.\n",
            "the/a ... option is",
        ),
    ],
)
def test_banned_phrase_topic_introducer_patterns_positive(tmp_path, body, label):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    tag = "abstract-subject" if label in ABSTRACT_SUBJECT_LABELS else "banned-phrase"
    assert any(f"[{tag}] '{label}'" in e for e in errors), errors


@pytest.mark.parametrize(
    "body, label",
    [
        (
            "I open the app, and the flow is simple enough to debug.\n",
            "the/a ... flow is",
        ),
        (
            "We shipped the first version, and the result is easier to explain now.\n",
            "the/a ... result is",
        ),
        (
            "Use the option when the API returns partial data.\n",
            "the/a ... option is",
        ),
    ],
)
def test_banned_phrase_topic_introducer_patterns_negative(tmp_path, body, label):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any(label in e for e in errors), errors


# ---------------------------------------------------------------------------
# Banned phrase, across lines
# ---------------------------------------------------------------------------


def test_banned_phrase_across_lines(tmp_path):
    body = "We name this a reusable\nprinciple for the team.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any(
        "[banned-phrase] 'reusable principle' across lines" in e for e in errors
    )


def test_banned_phrase_across_lines_does_not_double_fire(tmp_path):
    body = "This is a reusable principle for the team.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("across lines" in e for e in errors)
    assert any("[banned-phrase] 'reusable principle'" in e for e in errors)


# ---------------------------------------------------------------------------
# Prose-rule phrase checks must also fire when the trigger straddles a
# hard wrap (markdown prose is line-wrapped). These re-run the relevant
# regex over the joined paragraph and emit an "across lines" finding.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, expected",
    [
        # Pseudo-cleft "X is what made it Y" split at each gap.
        (
            "The honest tone is what\nmade it useful to readers.\n",
            "[cleft] pseudo-cleft 'X is what made it Y' across lines",
        ),
        (
            "The honest tone is what made\nit useful to readers.\n",
            "[cleft] pseudo-cleft 'X is what made it Y' across lines",
        ),
        # Cleft "[This/That/It] is what X is about" split across the wrap.
        (
            "We keep it small. That is what the project is\nabout for users.\n",
            "[cleft] pointless cleft '[This/That/It] is what X is about' across lines",
        ),
        # Abstract-subject "a ... pattern is" split after the noun phrase.
        (
            "You can ship this two ways. A common\npattern is publishing twice.\n",
            "[banned-phrase] 'the/a ... pattern is' across lines",
        ),
        # Abstract-actor "the growth followed" split across the wrap.
        (
            "We shipped the release. The growth\nfollowed.\n",
            "[banned-phrase] 'the/a ... followed' across lines",
        ),
        # Plain banned phrase pattern "at once" split across the wrap.
        (
            "We stream tokens rather than buffering the full response at\nonce.\n",
            "[banned-phrase] 'at once' across lines",
        ),
    ],
)
def test_prose_phrase_across_lines_positive(tmp_path, body, expected):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any(expected in e for e in errors)


@pytest.mark.parametrize(
    "body, expected_tag",
    [
        (
            "The honest tone is what made it useful to readers.\n",
            "[cleft]",
        ),
        (
            "You can ship this two ways. A common pattern is publishing twice.\n",
            "[abstract-subject]",
        ),
    ],
)
def test_prose_phrase_single_line_does_not_double_fire(tmp_path, body, expected_tag):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("across lines" in e for e in errors)
    assert any(expected_tag in e for e in errors)


# ---------------------------------------------------------------------------
# Line-number accuracy with frontmatter
# ---------------------------------------------------------------------------


def test_line_numbers_account_for_frontmatter(tmp_path):
    body = (
        "---\n"
        "title: Test\n"
        "content_id: abc\n"
        "---\n"
        "\n"
        "First paragraph is fine.\n"
        "\n"
        "Second paragraph has a banned word: delve into this.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    banned_errors = [e for e in errors if "[banned-word] 'delve'" in e]
    assert len(banned_errors) == 1
    assert ":8:" in banned_errors[0]


def test_line_numbers_across_lines_with_frontmatter(tmp_path):
    body = (
        "---\n"
        "title: Test\n"
        "content_id: abc\n"
        "---\n"
        "\n"
        "First paragraph is fine.\n"
        "\n"
        "We describe the shape of\n"
        "the thing here.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    phrase_errors = [e for e in errors if "the shape of" in e]
    assert len(phrase_errors) == 1
    assert ":8:" in phrase_errors[0]


# ---------------------------------------------------------------------------
# Banned opener
# ---------------------------------------------------------------------------


def test_banned_opener_positive(tmp_path):
    root, page = make_page(tmp_path, "Additionally, we wire up the handler.\n")
    errors = check_page(root, page)
    assert any("[banned-opener] 'Additionally'" in e for e in errors)


def test_banned_opener_negative(tmp_path):
    root, page = make_page(tmp_path, "We wire up the handler.\n")
    errors = check_page(root, page)
    assert not any("banned opener" in e for e in errors)


# ---------------------------------------------------------------------------
# Short label-colon lines
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "Rule of thumb:\n\nIf briefing the agent takes longer, do it yourself.\n",
        "Nothing fancy:\n\nless typing.\n",
    ],
)
def test_short_label_colon_positive(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[label-colon] short label-colon line" in e for e in errors)


@pytest.mark.parametrize(
    "body",
    [
        "Note:\n\nThis is intentionally a callout.\n",
        "Important:\n\nRun this before deploying.\n",
        "Run this command from the project root:\n\n```bash\nmake test\n```\n",
        "What we cover:\n\n- Search\n- Reranking\n",
        "Install minsearch:\n\n```bash\nuv add minsearch\n```\n",
    ],
)
def test_short_label_colon_negative(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("short label-colon line" in e for e in errors)


def test_long_blockquote_positive(tmp_path):
    body = (
        "Intro sentence.\n\n"
        "> One quoted line.\n"
        "> Two quoted lines.\n"
        "> Three quoted lines.\n"
        "> Four quoted lines.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[blockquote-long]" in e for e in errors)


def test_short_blockquote_negative(tmp_path):
    body = (
        "Intro sentence.\n\n"
        "> One quoted line.\n"
        "> Two quoted lines.\n"
        "> Three quoted lines.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[blockquote-long]" in e for e in errors)


# ---------------------------------------------------------------------------
# Question-word heading
# ---------------------------------------------------------------------------


def test_question_word_heading_positive(tmp_path):
    root, page = make_page(tmp_path, "## Why this matters\n\nSome prose here.\n")
    errors = check_page(root, page)
    assert any("avoid question-word headings" in e for e in errors)


def test_question_word_heading_negative(tmp_path):
    root, page = make_page(tmp_path, "## Reasons this matters\n\nSome prose here.\n")
    errors = check_page(root, page)
    assert not any("avoid question-word headings" in e for e in errors)


def test_about_heading_positive(tmp_path):
    root, page = make_page(tmp_path, "## About GitHub Codespaces\n\nSome prose here.\n")
    errors = check_page(root, page)
    assert any("[heading-about]" in e for e in errors)


def test_about_heading_negative(tmp_path):
    root, page = make_page(tmp_path, "## Aboutness and GitHub Codespaces\n\nSome prose here.\n")
    errors = check_page(root, page)
    assert not any("[heading-about]" in e for e in errors)


def test_question_in_prose_positive(tmp_path):
    body = "We need to decide this first. How do we wait for one async call?\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[prose-question]" in e for e in errors)


@pytest.mark.parametrize(
    "heading",
    [
        "## Q&A",
        "## Q/A",
        "## Questions",
        "## FAQ",
        "## Questions and answers",
    ],
)
def test_question_in_qa_section_negative(tmp_path, heading):
    body = f"{heading}\n\nHow do we wait for one async call?\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[prose-question]" in e for e in errors)


def test_qa_page_allows_questions_under_topic_headings(tmp_path):
    body = "## Modal\n\nQ: What is Modal?\n\nModal is a serverless cloud.\n"
    root, page = make_page(tmp_path, body, name="09-qa.md")
    errors = check_page(root, page)
    assert not any("[prose-question]" in e for e in errors), errors


def test_non_qa_page_still_flags_questions(tmp_path):
    body = "## Modal\n\nQ: What is Modal?\n\nModal is a serverless cloud.\n"
    root, page = make_page(tmp_path, body, name="03-setup.md")
    errors = check_page(root, page)
    assert any("[prose-question]" in e for e in errors), errors


# ---------------------------------------------------------------------------
# Heading depth (### or deeper)
# ---------------------------------------------------------------------------


def test_heading_depth_positive(tmp_path):
    body = "## Section\n\nLead-in.\n\n### subsection\n\nMore prose here.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("heading depth ### or deeper not allowed" in e for e in errors)


def test_heading_depth_negative(tmp_path):
    body = "## Section\n\nLead-in.\n\n## Another section\n\nMore prose here.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("heading depth" in e for e in errors)


# ---------------------------------------------------------------------------
# Code block missing language tag
# ---------------------------------------------------------------------------


def test_code_block_missing_language_positive(tmp_path):
    body = "Lead-in prose.\n\n```\nprint('hi')\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("code block missing language tag" in e for e in errors)


def test_code_block_with_language_negative(tmp_path):
    body = "Lead-in prose.\n\n```python\nprint('hi')\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("missing language tag" in e for e in errors)


# ---------------------------------------------------------------------------
# Code block longer than 40 lines
# ---------------------------------------------------------------------------


def test_code_block_too_long_positive(tmp_path):
    code_lines = "\n".join(f"line_{i} = {i}" for i in range(45))
    body = f"Lead-in prose.\n\n```python\n{code_lines}\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("code block has 45 lines" in e for e in errors)


def test_code_block_short_negative(tmp_path):
    body = "Lead-in prose.\n\n```python\nprint('hi')\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("code block has" in e for e in errors)


# ---------------------------------------------------------------------------
# Shell command prompt markers
# ---------------------------------------------------------------------------


def test_code_block_shell_prompt_positive(tmp_path):
    body = "Run the command:\n\n```bash\n$ npm run fetch-faq\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("remove the prompt marker" in e for e in errors)


def test_code_block_shell_prompt_negative(tmp_path):
    body = "Run the command:\n\n```bash\nnpm run fetch-faq\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("remove the prompt marker" in e for e in errors)


def test_code_block_shell_prompt_ignored_in_non_shell_code(tmp_path):
    body = 'Show the value:\n\n```python\nprompt = "$ npm run fetch-faq"\n```\n'
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("remove the prompt marker" in e for e in errors)


# ---------------------------------------------------------------------------
# Code block needs lead-in after heading
# ---------------------------------------------------------------------------


def test_code_block_lead_in_required_positive(tmp_path):
    body = "## Section\n\n```python\nprint('hi')\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("code block needs a lead-in sentence" in e for e in errors)


def test_code_block_lead_in_required_negative(tmp_path):
    body = "## Section\n\nLead-in prose for the code below.\n\n```python\nprint('hi')\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("code block needs a lead-in" in e for e in errors)


def test_this_is_code_lead_in_positive(tmp_path):
    body = "## Section\n\nThis is the agent loop:\n\n```python\nprint('hi')\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("code lead-in starts with 'This is'" in e for e in errors)


def test_this_is_code_lead_in_after_code_negative(tmp_path):
    body = "## Section\n\nRun the command:\n\n```python\nprint('hi')\n```\n\nThis is the agent loop.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("code lead-in starts with 'This is'" in e for e in errors)


# ---------------------------------------------------------------------------
# List needs lead-in after heading
# ---------------------------------------------------------------------------


def test_list_lead_in_required_positive(tmp_path):
    body = "## Section\n\n- first item\n- second item\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("list needs a lead-in sentence" in e for e in errors)


def test_list_lead_in_required_negative(tmp_path):
    body = "## Section\n\nThe list below covers the main steps.\n\n- first item\n- second item\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("list needs a lead-in" in e for e in errors)


# ---------------------------------------------------------------------------
# List / code needs an introducer when it follows another block
# ---------------------------------------------------------------------------


def test_code_after_list_needs_introducer_positive(tmp_path):
    body = (
        "## Section\n\nIntro prose for the list.\n\n- first item\n- second item\n\n"
        "```python\nprint('hi')\n```\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("code block needs an introducing sentence" in e for e in errors)
    assert any("follows a list" in e for e in errors)


def test_code_after_list_with_introducer_negative(tmp_path):
    body = (
        "## Section\n\nIntro prose for the list.\n\n- first item\n- second item\n\n"
        "Now run the script:\n\n```python\nprint('hi')\n```\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("needs an introducing sentence" in e for e in errors)


def test_code_after_wrapped_list_item_needs_introducer_positive(tmp_path):
    # The last list item wraps onto an indented continuation line; the
    # code block still follows the list and needs its own lead-in.
    body = (
        "## Section\n\nIntro prose for the list.\n\n"
        "- a first item\n"
        "- a second item that runs long and wraps onto the\n"
        "  next line for good measure\n\n"
        "```python\nprint('hi')\n```\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("code block needs an introducing sentence" in e for e in errors)


def test_list_after_code_needs_introducer_positive(tmp_path):
    body = (
        "## Section\n\nIntro prose for the code.\n\n```python\nprint('hi')\n```\n\n"
        "- first item\n- second item\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("list needs an introducing sentence" in e for e in errors)
    assert any("follows a code block" in e for e in errors)


def test_html_comment_is_transparent_for_introducer_negative(tmp_path):
    # An include directive between the lead-in prose and the code block
    # must not count as the preceding content.
    body = (
        "## Section\n\nCall the async method with await.\n\n"
        "<!-- include:_includes/show-example-open.html -->\n\n"
        "```python\nawait run()\n```\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("needs an introducing sentence" in e for e in errors)


def test_consecutive_code_not_double_flagged_as_introducer(tmp_path):
    # Code after code is owned by the consecutive-code rule, not the
    # introducer rule.
    body = (
        "## Section\n\nIntro prose.\n\n```python\nprint('a')\n```\n\n"
        "```python\nprint('b')\n```\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("needs an introducing sentence" in e for e in errors)


def test_introducer_skipped_in_notes_section(tmp_path):
    body = "## Notes\n\n- a bare note\n- another note\n\n```python\nx = 1\n```\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("needs an introducing sentence" in e for e in errors)
    assert not any("needs a lead-in" in e for e in errors)


def test_short_list_period_positive(tmp_path):
    body = (
        "Tools:\n\n"
        "- ChatGPT.\n"
        "- Claude.\n"
        "- GitHub Copilot.\n"
        "- Cursor.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[short-list-period]" in e for e in errors)


def test_short_list_period_negative_for_sentence_bullets(tmp_path):
    body = (
        "Use this list for the steps we take.\n\n"
        "- Install Docker before module one starts.\n"
        "- Create a virtual environment for Python.\n"
        "- Run the notebooks on your laptop.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[short-list-period]" in e for e in errors)


# ---------------------------------------------------------------------------
# Consecutive code blocks
# ---------------------------------------------------------------------------


def test_consecutive_code_blocks_positive(tmp_path):
    body = (
        "Lead-in prose.\n\n"
        "```python\nprint('a')\n```\n\n"
        "```python\nprint('b')\n```\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("consecutive code blocks need prose between them" in e for e in errors)


def test_consecutive_code_blocks_negative(tmp_path):
    body = (
        "Lead-in prose.\n\n"
        "```python\nprint('a')\n```\n\n"
        "Bridge prose between blocks.\n\n"
        "```python\nprint('b')\n```\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("consecutive code blocks" in e for e in errors)


# ---------------------------------------------------------------------------
# Bold / italic / smart quotes / em dash / table row
# ---------------------------------------------------------------------------


def test_bold_markdown_flagged(tmp_path):
    root, page = make_page(tmp_path, "This is **bold** text.\n")
    errors = check_page(root, page)
    assert any("bold markdown is not used" in e for e in errors)


def test_italic_markdown_flagged(tmp_path):
    root, page = make_page(tmp_path, "This is *italic* text.\n")
    errors = check_page(root, page)
    assert any("italic markdown is not used" in e for e in errors)


def test_smart_quote_flagged(tmp_path):
    root, page = make_page(tmp_path, "He said “hello” there.\n")
    errors = check_page(root, page)
    assert any("smart double quote" in e for e in errors)


@pytest.mark.parametrize(
    "body",
    [
        'We call this "spec-driven development."\n',
        'The answer is "yes," but we still verify it.\n',
        'Read ["The complete guide."](https://example.com).\n',
        'She said "This is a complete sentence."\n',
    ],
)
def test_quote_punctuation_flagged(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[quote-punctuation]" in e for e in errors)


@pytest.mark.parametrize(
    "body",
    [
        'We call this "spec-driven development".\n',
        'The answer is "yes", but we still verify it.\n',
        'She asked, "Is this correct?"\n',
        'She shouted, "Stop!"\n',
        'Use `"value,"` in this example.\n',
        '> The source says "keep this punctuation."\n',
        '<span title="A label.">Text</span>\n',
    ],
)
def test_quote_punctuation_negative(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[quote-punctuation]" in e for e in errors)


def test_em_dash_flagged(tmp_path):
    root, page = make_page(tmp_path, "We use this — sometimes.\n")
    errors = check_page(root, page)
    assert any("[em-dash]" in e for e in errors)


def test_table_row_flagged(tmp_path):
    body = "Lead-in.\n\n| col1 | col2 |\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("markdown tables are not used" in e for e in errors)


def test_clean_prose_no_format_flags(tmp_path):
    root, page = make_page(tmp_path, "Plain prose with no special formatting.\n")
    errors = check_page(root, page)
    for needle in (
        "bold markdown",
        "italic markdown",
        "smart double quote",
        "em dash",
        "markdown tables",
    ):
        assert not any(needle in e for e in errors)


def test_only_question_scaffold_flagged(tmp_path):
    body = "The only question that matters is: what does `sim` actually compute?\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("'the only question ... is'" in e for e in errors)


def test_only_question_colon_scaffold_flagged(tmp_path):
    body = "The only question: what does `sim` actually compute?\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("'the only question ... is'" in e for e in errors)


def test_only_question_scaffold_flagged_across_wrapped_lines(tmp_path):
    body = (
        "The only question that\n"
        "matters is: what does `sim` actually compute?\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("'the only question ... is' across lines" in e for e in errors)


def test_plain_question_is_not_only_question_scaffold(tmp_path):
    body = "The question is whether this similarity score is useful.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("'the only question ... is'" in e for e in errors)


# ---------------------------------------------------------------------------
# Bare URL in prose
# ---------------------------------------------------------------------------


def test_bare_url_positive(tmp_path):
    root, page = make_page(tmp_path, "Read more at https://example.com here.\n")
    errors = check_page(root, page)
    assert any("bare URL in prose" in e for e in errors)


def test_bare_url_negative_with_named_link(tmp_path):
    root, page = make_page(tmp_path, "Read more at [the docs](https://example.com).\n")
    errors = check_page(root, page)
    assert not any("bare URL" in e for e in errors)


# ---------------------------------------------------------------------------
# Backticks inside link text
# ---------------------------------------------------------------------------


def test_backticks_in_link_text_positive(tmp_path):
    root, page = make_page(tmp_path, "See [`module`](https://example.com) for details.\n")
    errors = check_page(root, page)
    assert any("backticks inside link text" in e for e in errors)


def test_backticks_in_link_text_negative(tmp_path):
    root, page = make_page(tmp_path, "See [the module](https://example.com) for details.\n")
    errors = check_page(root, page)
    assert not any("backticks inside link text" in e for e in errors)


# ---------------------------------------------------------------------------
# Alexey mention
# ---------------------------------------------------------------------------


def test_alexey_mention_positive(tmp_path):
    root, page = make_page(tmp_path, "Then Alexey opens the file.\n")
    errors = check_page(root, page)
    assert any("third-person presenter references" in e for e in errors)


def test_alexey_mention_negative(tmp_path):
    root, page = make_page(tmp_path, "Then we open the file.\n")
    errors = check_page(root, page)
    assert not any("third-person presenter references" in e for e in errors)


# ---------------------------------------------------------------------------
# Paragraph longer than 5 sentences
# ---------------------------------------------------------------------------


def test_paragraph_too_long_positive(tmp_path):
    paragraph = " ".join(f"Sentence number {i}." for i in range(1, 7))
    root, page = make_page(tmp_path, paragraph + "\n")
    errors = check_page(root, page)
    assert any("paragraph has 6 sentences" in e for e in errors)


def test_paragraph_short_enough_negative(tmp_path):
    paragraph = "One. Two. Three."
    root, page = make_page(tmp_path, paragraph + "\n")
    errors = check_page(root, page)
    assert not any("paragraph has" in e for e in errors)


# ---------------------------------------------------------------------------
# Gerund-leading sentence
# ---------------------------------------------------------------------------


def test_gerund_leading_sentence_positive(tmp_path):
    root, page = make_page(tmp_path, "Reading through it, I see the bug.\n")
    errors = check_page(root, page)
    assert any("sentence opens with '-ing' word 'Reading'" in e for e in errors)


def test_gerund_leading_sentence_negative(tmp_path):
    root, page = make_page(tmp_path, "Spring loaded values appear here.\n")
    errors = check_page(root, page)
    assert not any("sentence opens with '-ing'" in e for e in errors)


# ---------------------------------------------------------------------------
# Subjectless past-tense fragments
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, verb",
    [
        ("Ran the workshop yesterday.\n", "Ran"),
        ("Built the app from scratch.\n", "Built"),
        ("Finished app deployment.\n", "Finished"),
        ("Managed runtime handles the event loop.\n", "Managed"),
        ("Generated files go into the output folder.\n", "Generated"),
        ("Added tests for the parser.\n", "Added"),
        ("Managed by the platform, the runtime starts on demand.\n", "Managed"),
    ],
)
def test_past_tense_fragment_positive(tmp_path, body, verb):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any(
        f"[past-tense-fragment] sentence starts with past-tense action or participle '{verb}'" in e
        for e in errors
    )


@pytest.mark.parametrize(
    "body",
    [
        "I ran the workshop yesterday.\n",
        "We build the app from scratch.\n",
        "The generated files go into the output folder.\n",
    ],
)
def test_past_tense_fragment_negative(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[past-tense-fragment]" in e for e in errors)


# ---------------------------------------------------------------------------
# Long-with-commas classifier
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sentence, expected",
    [
        # Colon-introduced enumeration with terminal "and X" -> list.
        (
            "Five sponsors back the course: MongoDB, Comet, Opik, Unsloth and ZenML.",
            "list",
        ),
        # "and X" closer over 3+ chunks, no clause markers -> list.
        (
            "He created MongoDB, Comet, and Opik in a single afternoon.",
            "list",
        ),
        # Chain of actions with "which" relative clause -> clause.
        (
            "Claude segmented the image, converted each piece to SVG, and assembled the result, which Codex later refined.",
            "clause",
        ),
        # "but"/"because" between commas -> clause.
        (
            "The build was solid, but deployment is the missing piece, because RAG was bolted on later.",
            "clause",
        ),
        # Open enumeration -> inline-ok (don't flag at all).
        (
            "The course covers Python, SQL, Docker, and others.",
            "inline-ok",
        ),
        (
            "We use numpy, pandas, scikit-learn, etc.",
            "inline-ok",
        ),
        # No colon, no clause markers, no terminal and/or -> default
        # clause (safer to split than to bullet).
        (
            "Tasks would fail, the process would stop, things would break.",
            "clause",
        ),
        # "then" between commas -> clause (sequential actions).
        (
            "I went to the store, then bought milk, then came home with the groceries.",
            "clause",
        ),
        # "while" -> clause.
        (
            "We trained the model, while the data team prepared the next batch, and shipped the result.",
            "clause",
        ),
        # Action chain with elided subject: looks like a list but reads
        # as sequential actions. Should be clause-likely, not list.
        (
            "Today this is tedious - you open GitHub, pick the right project, choose an issue template, and describe everything by hand.",
            "clause",
        ),
        # Verb-led chunks after a colon are also an action chain.
        (
            "As for the agent tools: you can ask questions about past entries, add new entries, correct entries if something is wrong.",
            "clause",
        ),
        # Footnote refs at the end should not break the open-enum
        # detector.
        (
            "Standard journaling means talking about events that happened in your life, listing three things you are proud of today, and so on[^10].",
            "inline-ok",
        ),
        # Two-item colon sentence with one comma: bullet would be sparse,
        # sentence split reads better. Default to clause.
        (
            "Two resources cover a new SEO challenge: how to get content cited by AI search engines, and how to track brand visibility.",
            "clause",
        ),
        # 3rd-person -s verbs: "detects X, extracts Y, checks Z" -
        # still an action chain, not a list of items.
        (
            "For each query, it calls the SearchAPI to retrieve search results, detects whether an AI Overview is present, extracts the cited domains, and checks whether the user's brand appears.",
            "clause",
        ),
        # Irregular past tense: "ran X, then took Y, sent Z".
        (
            "I ran the script overnight, then took the output to the analyst, and sent the summary to the team the next morning.",
            "clause",
        ),
    ],
)
def test_classify_long_with_commas(sentence, expected):
    assert classify_long_with_commas(sentence) == expected


def test_long_list_likely_fires_on_colon_enumeration(tmp_path):
    body = (
        "The course covers a fairly wide range of related technologies "
        "all across the upcoming year, spanning several different "
        "ecosystems: MongoDB, Comet, Opik, Unsloth, ScyllaDB and ZenML.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("long-list-likely" in e for e in errors)
    assert not any("long-clause-likely" in e for e in errors)


def test_long_clause_likely_fires_on_chain(tmp_path):
    body = (
        "Claude carefully segmented the original input image into many "
        "smaller individual pieces, converted each piece on its own, then "
        "assembled the final result, which Codex later refined even further.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("long-clause-likely" in e for e in errors)
    assert not any("long-list-likely" in e for e in errors)


def test_open_enumeration_does_not_fire(tmp_path):
    body = (
        "The library handles a wide range of common file types "
        "like CSV, Parquet, JSON, Avro, and others.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("long-list-likely" in e for e in errors)
    assert not any("long-clause-likely" in e for e in errors)


# ---------------------------------------------------------------------------
# Meta-framing: "[The/A/Another] <noun> [of X] is that <claim>"
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "A big advantage of Recorder is that it keeps recording in the background.\n",
        "Another phone limitation is that I cannot browse the file system from there.\n",
        "The key insight is that the agent uses its own code to build the next version.\n",
        "The trick is that everything routes through a single state machine.\n",
        "The point of the exercise is that you learn by doing.\n",
        "An advantage of the approach is that you can iterate quickly.\n",
        "The thing is that I have not tested it yet.\n",
        "One benefit of doing it this way is that you keep ownership.\n",
    ],
)
def test_meta_framing_positive(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("meta-framing" in e for e in errors), f"missed: {body!r}"


@pytest.mark.parametrize(
    "body",
    [
        # No 'is that' marker -> no fire.
        "The advantage of Recorder comes from background recording.\n",
        # 'is that' without a framing noun -> no fire.
        "It is that simple.\n",
        # Different verb -> no fire.
        "The advantage of Recorder explains the workflow.\n",
        # Plain prose -> no fire.
        "Recorder keeps recording in the background.\n",
    ],
)
def test_meta_framing_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("meta-framing" in e for e in errors), f"false positive: {body!r}"


# ---------------------------------------------------------------------------
# Repeated-and / polysyndeton: "A and B and C"
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "I use Claude Code and Codex and OpenCode every day.\n",
        "We tested numpy and pandas and scikit-learn together.\n",
        "Lions and tigers and bears were everywhere.\n",
        # Idiom inside a longer chain - still bad polysyndeton.
        "I use Claude Code, but also more and more Codex and OpenCode.\n",
        # Mixed clause with idiom inside - still bad.
        "We saw less and less of the team and the customers.\n",
    ],
)
def test_repeated_and_positive(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("repeated-and" in e for e in errors), f"missed: {body!r}"


@pytest.mark.parametrize(
    "body",
    [
        # Two items joined by 'and' - normal English.
        "I use Claude Code and Codex every day.\n",
        # Oxford comma form - the preferred shape.
        "I use Claude Code, Codex and OpenCode.\n",
        # 'and' inside a longer sentence with one occurrence only.
        "We tested the model and then shipped the result.\n",
        # 'more and more' standalone (only 1 'and' connector) - no chain.
        "I am using more and more Codex over time.\n",
        # 'date and time' standalone is a 2-item compound - no chain.
        "Add date and time to the schedule.\n",
        # Separate sentences are not one three-item chain.
        "We cover Groq and Anthropic. Gemini and Z.ai are included too.\n",
        "I checked input and output. Logs and traces were saved.\n",
    ],
)
def test_repeated_and_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("repeated-and" in e for e in errors), f"false positive: {body!r}"


def test_repeated_and_keeps_dotted_names_within_sentence(tmp_path):
    root, page = make_page(tmp_path, "We cover Groq and Z.ai and Gemini.\n")
    errors = check_page(root, page)
    assert any("repeated-and" in error for error in errors)


# ---------------------------------------------------------------------------
# Choppy rhythm: 2+ short sentences in a row (or one tiny sentence before a
# longer one)
# ---------------------------------------------------------------------------


def test_choppy_rhythm_positive(tmp_path):
    body = (
        "I keep going. Or hand them a new task. "
        "I don't have a lot of free time. "
        "This is how I make more of it.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("choppy-rhythm" in e for e in errors)


def test_choppy_rhythm_positive_two_shorts(tmp_path):
    # Two short sentences then a longer one: now flagged (bar is 2, not 3).
    body = (
        "I keep going. It works fine. "
        "Otherwise everything stays the same as it has been for the last several months.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("choppy-rhythm" in e for e in errors)


def test_choppy_rhythm_negative_after_join(tmp_path):
    # User-style fix: combine the short clauses so no two short sentences
    # sit next to each other.
    body = (
        "I keep going, or I hand them a new task. "
        "I don't have a lot of free time, so this is how I make more of it.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("choppy-rhythm" in e for e in errors)


def test_choppy_rhythm_mid_paragraph_run(tmp_path):
    # A short run after a long sentence is flagged too, not only a run
    # that opens the paragraph.
    body = (
        "The local environment works for everyone who already has Python installed. "
        "It is fine. Nothing here needs Codespaces.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("choppy-rhythm" in e for e in errors)


def test_choppy_rhythm_pair_of_plain_sentences_negative(tmp_path):
    # Two 8-9 word sentences in a row are plain English, not staccato.
    body = (
        "Temporal runs the ingestion side of the pipeline for us. "
        "It also loops over many videos in one run. "
        "The script wraps the whole flow in three subcommands that you call from the shell.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("choppy-rhythm" in e for e in errors)


def test_choppy_rhythm_three_medium_sentences_positive(tmp_path):
    body = (
        "Temporal runs the ingestion side of the pipeline. "
        "It also loops over many videos in one run. "
        "The script wraps this in three subcommands.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("choppy-rhythm" in e for e in errors)


def test_merge_short_after_medium_sentence_positive(tmp_path):
    # The tiny sentence is not part of a flagged run (8 + 3 words is not a
    # very-short pair), so the merge check still catches it.
    body = (
        "We ran the full evaluation on every model. It failed. "
        "The judge returned a malformed JSON object for the third test case.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("very short sentence" in e for e in errors)


# ---------------------------------------------------------------------------
# Smoke test: clean known-good page
# ---------------------------------------------------------------------------


def test_clean_page_has_no_errors(tmp_path):
    body = (
        "---\n"
        "title: Sample\n"
        "content_id: sample\n"
        "---\n"
        "\n"
        "This is the opening paragraph that introduces the page.\n"
        "\n"
        "## Section\n"
        "\n"
        "Use this list for the steps we take.\n"
        "\n"
        "- first step\n"
        "- second step\n"
        "\n"
        "Then we run the command.\n"
        "\n"
        "```python\n"
        "print('ok')\n"
        "```\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert errors == []


# ---------------------------------------------------------------------------
# Label fragments: short verbless abstract / wh fragments used as labels
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "The goal behind it. I did not want to pay for a server sitting idle.\n",
        "Why not Postgres. The hosts I looked at only run it on a trial.\n",
        "The catch. Free tiers drop the database once the trial ends.\n",
        "What now. We move the data to a store that survives restarts.\n",
    ],
)
def test_label_fragment_positive(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("label-fragment" in e for e in errors), f"missed: {body!r}"


@pytest.mark.parametrize(
    "body",
    [
        # Concrete proper-noun labels are deliberate option headers - fine.
        "Railway. We deployed the previous workshop here and the trial ended.\n",
        "Render. Free web services do not expire, but persistent disk costs extra.\n",
        # Real sentences with a verb - not fragments.
        "The goal is clear. We want search that matches on meaning.\n",
        "SQLite sidesteps it. The data is a file, not a running server.\n",
        # Single-sentence paragraph - nothing to lead into.
        "The reason.\n",
    ],
)
def test_label_fragment_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("label-fragment" in e for e in errors), f"false positive: {body!r}"


# ---------------------------------------------------------------------------
# Count-as-list lead-in
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "We want to change two things here. Search is keyword only. The index lives in memory.\n",
        "There are three reasons for this. The first is cost. The second is speed. The third is scale.\n",
        "We make a few changes. Retrieval becomes semantic. The data moves to Turso.\n",
    ],
)
def test_count_list_positive(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("count-list" in e for e in errors), f"missed: {body!r}"


@pytest.mark.parametrize(
    "body",
    [
        # Count announced but not enumerated (single follow-on) - no fire.
        "We changed two things and moved on.\n",
        # No count in the opening sentence.
        "The search matches keywords. A reworded question can miss it. We fix that.\n",
    ],
)
def test_count_list_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("count-list" in e for e in errors), f"false positive: {body!r}"


# ---------------------------------------------------------------------------
# Merge candidate: one tiny sentence before a longer one
# ---------------------------------------------------------------------------


def test_merge_short_before_long_positive(tmp_path):
    body = (
        "We then move on. Retrieval becomes semantic. "
        "The data moves to a store that survives a restart without a paid server.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("choppy-rhythm" in e for e in errors)


# ---------------------------------------------------------------------------
# Contractions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, hint",
    [
        ("It is a FastAPI app that runs an agent loop against the model.\n", "it's"),
        ("The free plan does not expire and keeps the data around.\n", "doesn't"),
        ("We cannot keep using the trial after it ends.\n", "can't"),
        ("That is the nudge that pushes you to a paid plan eventually.\n", "that's"),
    ],
)
def test_contraction_positive(body, hint, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("contraction" in e for e in errors), f"missed: {body!r}"


def test_contraction_negative(tmp_path):
    body = "It's a FastAPI app and it doesn't rebuild the index on every boot.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("contraction" in e for e in errors)


def test_will_stays_expanded_in_list_lead_in(tmp_path):
    body = (
        "Today we will:\n\n"
        "- Use Pydantic AI to make it easier to implement agents\n"
        "- Add citations so readers can check the sources\n"
        "- Generate a labelled test set with an LLM\n"
        "- Record what the agent does, so we can evaluate it later\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[contraction]" in e for e in errors)


def test_will_still_contracts_when_followed_by_list_action(tmp_path):
    body = (
        "In particular, we will cover:\n\n"
        "- Score its answers automatically with an LLM judge\n"
        "- Run the labelled test set through the whole agent\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[contraction] 'we will' -> 'we'll'" in e for e in errors)


# ---------------------------------------------------------------------------
# Banned phrases: face the call, worth <gerund>
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "Those reasons matter, since you may face the same call.\n",
        "You will face the call sooner or later.\n",
        "Those reasons are worth recording for later.\n",
        "The setup is worth changing in two places.\n",
        "It is worth noting that the free plan never expires.\n",
        "The work splits into two processes that never run at once.\n",
        "The pipeline breaks into an ingest step and a serve step.\n",
        "The built index never lands in git.\n",
        "The walkthrough lands on Turso for the data layer.\n",
        "We do not want it to land in the repo.\n",
        "It also hands you a system you can reuse each week.\n",
        "The workshop hands the reader a repeatable process.\n",
        "This handed us a working agent in an afternoon.\n",
        "We start by handing you the finished project.\n",
        "The whole workshop is built around one challenge you run later.\n",
        "This session is built around a single end-to-end example.\n",
        "The first half is about mindset and the fear of posting.\n",
        "The second half covers the weekly drafting workflow.\n",
        "We focus on LinkedIn, and this section ends with why.\n",
        "This part opens with the project setup.\n",
        "The starting project has none, so we build one.\n",
        "Neither ingest nor serve hits the network for the model again.\n",
    ],
)
def test_banned_phrase_new_patterns(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    # "abstract subject splits itself" now emits the abstract-subject tag.
    assert any(
        "banned-phrase" in e or "abstract-subject" in e for e in errors
    ), f"missed: {body!r}"


@pytest.mark.parametrize(
    "body",
    [
        "We support every failure mode.\n",
        "The failure modes overlap.\n",
    ],
)
def test_banned_phrase_failure_mode_positive(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("[banned-phrase] 'failure mode'" in e for e in errors)


@pytest.mark.parametrize(
    "body",
    [
        # Literal noun and fixed term - not the banned verb.
        "The landing page links to the docs.\n",
        "We deploy the model to the cloud and move on.\n",
    ],
)
def test_land_verb_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("land" in e and "banned-phrase" in e for e in errors), (
        f"false positive: {body!r}"
    )


@pytest.mark.parametrize(
    "body",
    [
        # Noun, fixed term, and phrasal verb - not the banned giving metaphor.
        "The session is hands-on from the first minute.\n",
        "We hand off the request to a second agent.\n",
        "The dispatcher hands off work to the runner.\n",
        "Avoid a heavy-handed prompt that over-constrains the model.\n",
        "We hand out the dataset at the start.\n",
    ],
)
def test_hand_verb_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("hand (verb)" in e and "banned-phrase" in e for e in errors), (
        f"false positive: {body!r}"
    )


@pytest.mark.parametrize(
    "body",
    [
        # Technical "built around" with a non-document subject is fine.
        "The API is built around a handful of REST endpoints.\n",
        "Our pipeline is built around a single queue.\n",
        # "first/second half" of a concrete thing, not the document's shape.
        "The first half of the dataset is the training split.\n",
        "We send the first half of the batch, then the rest.\n",
    ],
)
def test_structure_framing_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any(
        ("built around" in e or "structure signposting" in e)
        and "banned-phrase" in e
        for e in errors
    ), f"false positive: {body!r}"


# ---------------------------------------------------------------------------
# Flat copular definition: "The <noun> is a/the <category>"
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "The model is a 384-dimensional sentence embedder with an ONNX export.\n",
        "The model is `Xenova/all-MiniLM-L6-v2`, a 384-dimensional embedder.\n",
        "The data is a file, not a running server you rent.\n",
        "Its configuration is the shared settings module.\n",
        # Subject with a prepositional phrase (4 words before the copula).
        "The workflow in this workshop is the one I use in practice.\n",
        "The agent in this workshop is a single loop with one toolset.\n",
    ],
)
def test_flat_definition_positive(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("flat-definition" in e for e in errors), f"missed: {body!r}"


@pytest.mark.parametrize(
    "body",
    [
        # Active opener - the preferred shape.
        "We use `Xenova/all-MiniLM-L6-v2`, a 384-dimensional embedder.\n",
        # Predicate adjective, not a definition.
        "The result is wrong on a reworded question.\n",
        # "It's a ..." opener is fine.
        "It's a FastAPI app that runs an agent loop.\n",
        # Predicate adjective after an article, with a longer subject: not a
        # definition ("is the same/best/only/...").
        "The definition the agent sees is the same as before.\n",
        "The result of the last run is the best so far.\n",
    ],
)
def test_flat_definition_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("flat-definition" in e for e in errors), f"false positive: {body!r}"


def test_halves_banned_word(tmp_path):
    body = "Both halves of the system share the configuration.\n"
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("halves" in e and "banned-word" in e for e in errors)


# ---------------------------------------------------------------------------
# Flat definition: demonstrative-led ("This is a ...")
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "A guardrail wraps a run. This is a check around an agent run.\n",
        "It runs server-side. This is an HTTP stream to the browser.\n",
        "We tried a hack. That is not a real fix here.\n",
        "This workshop is a notebook build, not a deployed app.\n",
    ],
)
def test_flat_definition_demonstrative_positive(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("flat-definition" in e for e in errors), f"missed: {body!r}"


@pytest.mark.parametrize(
    "body",
    [
        # "This is the file" points at something, not a flat category.
        "Open the config. This is the file we edit next.\n",
        # active demonstrative verb, not a copula
        "This script reads the FAQ and prints the answer.\n",
    ],
)
def test_flat_definition_demonstrative_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("flat-definition" in e for e in errors), f"false positive: {body!r}"


# ---------------------------------------------------------------------------
# Filler-opener bans
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "You can run everything on a laptop.\n",
        "Everything runs on a laptop, no GPU needed.\n",
        "You can run the workshop on a laptop.\n",
        "This section is short, so let's get to it.\n",
    ],
)
def test_filler_opener_bans(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("banned-phrase" in e for e in errors), f"missed: {body!r}"


@pytest.mark.parametrize(
    "body, tag",
    [
        ("They post two articles at once.\n", "banned-phrase"),  # at once
        ("The hate was hard to sit with.\n", "banned-phrase"),  # hard to sit with
        ("It solves the problem for good.\n", "banned-phrase"),  # for good
        ("You get a wider menu of options.\n", "banned-phrase"),  # menu metaphor
        ("There was a plot twist.\n", "banned-word"),  # twist
        ("You need an angle for the post.\n", "banned-word"),  # angle
        ("A common pattern is to retry.\n", "abstract-subject"),  # the/a pattern is
        ("The growth followed, and we grew.\n", "abstract-subject"),  # noun followed
        ("Consistency is what made it useful.\n", "cleft"),  # pseudo-cleft
    ],
)
def test_new_prose_rules_positive(body, tag, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any(f"[{tag}]" in e for e in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "Too vague for good results.\n",  # for-good guard spares this
        "Open the green Code menu and pick New.\n",  # UI menu, not the metaphor
        "The observer pattern handles events.\n",  # technical 'pattern', not framing
        "The script followed the protocol exactly.\n",  # transitive 'followed'
    ],
)
def test_new_prose_rules_negative(body, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any(
        ("banned-phrase" in e or "abstract-subject" in e) for e in errors
    ), errors


@pytest.mark.parametrize(
    "body, author, flags",
    [
        ("Alexey walks through the loop.\n", "Alexey", True),  # default author
        ("Alexey dropped a database.\n", "Valeriia", False),  # third party, not author
        ("Valeriia walks through the loop.\n", "Valeriia", True),  # guest's own name
        ("Alexey walks through the loop.\n", "", False),  # empty disables the check
    ],
)
def test_author_name_third_person(body, author, flags, tmp_path):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page, author_name=author)
    assert any("third-person" in e for e in errors) is flags, errors


# ---------------------------------------------------------------------------
# En dash and emoji bullets (ported from the voi-slop-detect tell list)
# ---------------------------------------------------------------------------


def test_en_dash_flagged(tmp_path):
    root, page = make_page(tmp_path, "The course runs 2020–2024.\n")
    errors = check_page(root, page)
    assert any("[en-dash]" in e for e in errors)


def test_en_dash_negative(tmp_path):
    root, page = make_page(tmp_path, "The course runs 2020-2024.\n")
    errors = check_page(root, page)
    assert not any("[en-dash]" in e for e in errors)


def test_emoji_bullet_flagged(tmp_path):
    root, page = make_page(tmp_path, "- 🚀 Fast setup\n")
    errors = check_page(root, page)
    assert any("[emoji-bullet]" in e for e in errors)


def test_emoji_bullet_numbered_flagged(tmp_path):
    root, page = make_page(tmp_path, "1. 💡 Pick a topic\n")
    errors = check_page(root, page)
    assert any("[emoji-bullet]" in e for e in errors)


def test_emoji_bullet_negative(tmp_path):
    root, page = make_page(tmp_path, "- Fast setup\n\n1. Pick a topic\n")
    errors = check_page(root, page)
    assert not any("[emoji-bullet]" in e for e in errors)


# ---------------------------------------------------------------------------
# Negative parallelism (ported mechanical catch, previously only in the
# empty-rhetoric LLM prompt)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "It's not about the tools. It's about the workflow.\n",
        "This is not a demo. This is the product.\n",
        "That's not a bug, but a missing feature.\n",
        "They're not slow, but throttled to the free tier.\n",
        "Its not the model, but the retrieval that fails.\n",
    ],
)
def test_negative_parallelism_flagged(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any("negative parallelism" in e for e in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "It's not the tools that matter here.\n",
        "This is not a retrieval demo but the real pipeline.\n",
    ],
)
def test_negative_parallelism_negative(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("negative parallelism" in e for e in errors), errors


# ---------------------------------------------------------------------------
# Vocabulary soft tells ported from voi-slop-detect-380M
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, expected",
    [
        ("The data is a rich tapestry.\n", "[banned-word] 'tapestry'"),
        ("The hiring landscape changed.\n", "[banned-word] 'landscape'"),
        ("This makes the setup robust.\n", "[banned-word] 'robust'"),
        ("Setup is seamless.\n", "[banned-word] 'seamless'"),
        ("This will unlock new workflows.\n", "[banned-word] 'unlock'"),
        ("Tools empower the team.\n", "[banned-word] 'empower'"),
        ("navigate the complex API surface.\n", "[banned-word] 'navigate'"),
        ("It is a game-changer for us.\n", "[banned-word] 'game-changer'"),
        ("The bustling market grew.\n", "[banned-word] 'bustling'"),
        ("A new paradigm for search.\n", "[banned-word] 'paradigm'"),
        ("unleash the model on the data.\n", "[banned-word] 'unleash'"),
        ("supercharge your workflow.\n", "[banned-word] 'supercharge'"),
        ("We take a deep dive into retrieval.\n", "[banned-phrase] 'deep dive'"),
        ("Caching is a double-edged sword.\n", "[banned-phrase] 'double-edged sword'"),
        ("The repo is a treasure trove.\n", "[banned-phrase] 'treasure trove'"),
        ("The runtime is a testament to the design.\n", "[banned-phrase] 'testament to'"),
        ("In today's market, speed matters.\n", "[banned-phrase] 'in today's'"),
    ],
)
def test_slop_vocab_port_flagged(tmp_path, body, expected):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any(expected in e for e in errors), errors


def test_slop_vocab_port_negative(tmp_path):
    body = (
        "Navigate to the settings page and set the key. "
        "The retries rerun the job after a restart, so failures stay rare.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    for word in (
        "tapestry", "landscape", "robust", "seamless", "unlock", "empower",
        "navigate", "game-changer", "bustling", "paradigm", "unleash",
        "supercharge",
    ):
        assert not any(f"[banned-word] '{word}'" in e for e in errors), errors
    for phrase in (
        "deep dive", "double-edged sword", "treasure trove",
        "testament to", "in today's",
    ):
        assert not any(f"[banned-phrase] '{phrase}'" in e for e in errors), errors


# ---------------------------------------------------------------------------
# Register-class flags (announcement-register tag, flag-for-review)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, name",
    [
        (
            "Jane Smith, Master Gardener, joins the DataTalks.Club podcast "
            "to talk about compost bins.\n",
            "guest-announcement",
        ),
        (
            "We will cover where they break down, how to check their "
            "results, and what to buy.\n",
            "we-will-cover",
        ),
        (
            "Join us live on Wednesday, 2 December at 12:30 CET.\n",
            "join-us-live",
        ),
        (
            "Shipping a demo is one thing. Making it useful is another.\n",
            "mirror-pair",
        ),
        (
            "AI agents that query live data can look impressive in a demo "
            "and still be hard to trust in production.\n",
            "concessive-still",
        ),
        (
            "We cover where pipelines fail, how to verify each stage, and "
            "what to monitor.\n",
            "tri-list-cover",
        ),
        (
            "When you host a workshop, you plan the run of show. When you "
            "write the post, you reuse the outline.\n",
            "when-you-pair",
        ),
        (
            "The last line answers the main question.\n",
            "self-comment (line narration)",
        ),
        (
            "What you have at the end: a working RAG script.\n",
            "self-comment (what you have at the end)",
        ),
    ],
)
def test_announcement_register_flagged(tmp_path, body, name):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert any(f"[announcement-register] '{name}'" in e for e in errors), errors


def test_announcement_register_carries_guidance(tmp_path):
    root, page = make_page(
        tmp_path, "Join us live on Wednesday, 2 December at 12:30 CET.\n"
    )
    errors = check_page(root, page)
    finding = next(e for e in errors if "[announcement-register]" in e)
    assert "Register flag, not a ban" in finding


def test_register_pair_across_lines(tmp_path):
    # The two sentences sit on separate wrapped lines of one paragraph;
    # the paragraph-level pass must still catch the mirror pair.
    root, page = make_page(
        tmp_path, "Shipping a demo is one thing.\nMaking it useful is another.\n"
    )
    errors = check_page(root, page)
    assert any("[announcement-register] 'mirror-pair'" in e for e in errors), errors


@pytest.mark.parametrize(
    "body",
    [
        "We covered retrieval last week.\n",
        "The section explains how the index works.\n",
        "Use these links to join the course and find the materials.\n",
        "You can run the eval on CPU.\n",
        "This is not a retrieval demo.\n",
        "I will cover the setup in the next lesson.\n",
    ],
)
def test_announcement_register_negative(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[announcement-register]" in e for e in errors), errors


def test_plain_prose_has_no_new_tell_flags(tmp_path):
    root, page = make_page(tmp_path, "Plain prose with no special formatting.\n")
    errors = check_page(root, page)
    for needle in (
        "en dash",
        "emoji",
        "negative parallelism",
        "announcement-register",
        "false-emphasis",
    ):
        assert not any(needle in e for e in errors), errors


# ---------------------------------------------------------------------------
# False-emphasis cleft: "What <verb>-ed is/was X"
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, expected_span",
    [
        # The three canonical examples (including is and was forms)
        ("What changed is recovery.\n", "What changed is"),
        ("What mattered is that the worker restarted cleanly.\n", "What mattered is"),
        ("What mattered is ...\n", "What mattered is"),
        ("What mattered is...\n", "What mattered is"),
        ("What surprised me was how fast the worker recovered.\n", "What surprised me was"),
        ("What surprised me was ...\n", "What surprised me was"),
        ("What surprised me was...\n", "What surprised me was"),
        # Opposite copula forms (was for changed/mattered, is for surprised)
        ("What changed was recovery.\n", "What changed was"),
        ("What mattered was the saved baseline.\n", "What mattered was"),
        ("What surprised me is the cold-start latency.\n", "What surprised me is"),
        # Other verbs, pronouns, modifiers, prepositional phrases, direct objects
        ("What worked is a single SQLite file.\n", "What worked is"),
        ("What worked was a context manifest.\n", "What worked was"),
        ("What disappeared is the dread of environment differences.\n", "What disappeared is"),
        ("What failed was the retry logic.\n", "What failed was"),
        ("What happened was that the state file got overwritten.\n", "What happened was"),
        ("What surprised us was the memory footprint.\n", "What surprised us was"),
        ("What tripped me up was the trailing slash.\n", "What tripped me up was"),
        ("What mattered most is reliability.\n", "What mattered most is"),
        ("What mattered most was reliability.\n", "What mattered most was"),
        ("What really mattered was the baseline.\n", "What really mattered was"),
        ("What stayed with me was the division of labor.\n", "What stayed with me was"),
        ("What survived into my own work is the smaller lesson.\n", "What survived into my own work is"),
        ("What caused the outage was a missing timeout.\n", "What caused the outage was"),
        # Mid-paragraph, after conjunction / punctuation, bullet item, inline code complement
        (
            "We kept the HTTP handler untouched. What changed is recovery.\n",
            "What changed is",
        ),
        (
            "The API stayed the same, but what changed was recovery.\n",
            "what changed was",
        ),
        (
            "For our team, what mattered was reliability.\n",
            "what mattered was",
        ),
        (
            "- What changed is recovery.\n",
            "What changed is",
        ),
        (
            "What changed is `recovery.py`.\n",
            "What changed is",
        ),
    ],
)
def test_false_emphasis_positive(tmp_path, body, expected_span):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    hits = [e for e in errors if "[false-emphasis]" in e]
    assert len(hits) == 1, f"expected 1 false-emphasis hit for {body!r}, got {errors!r}"
    assert f"'{expected_span}'" in hits[0]
    assert "across lines" not in hits[0]


@pytest.mark.parametrize(
    "body, expected_line, expected_span",
    [
        (
            "What changed\nis recovery.\n",
            1,
            "What changed is",
        ),
        (
            "What changed is\nrecovery.\n",
            1,
            "What changed is",
        ),
        (
            "What surprised\nme was the cold-start latency.\n",
            1,
            "What surprised me was",
        ),
        (
            "---\ntitle: Sample\n---\n\nWe kept the API.\nWhat mattered\nwas recovery.\n",
            6,
            "What mattered was",
        ),
    ],
)
def test_false_emphasis_across_lines(tmp_path, body, expected_line, expected_span):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    hits = [f for f in errors if f.tag.value == "false-emphasis"]
    assert len(hits) == 1, f"expected 1 across-lines hit for {body!r}, got {errors!r}"
    assert hits[0].line == expected_line
    assert f"'{expected_span}' across lines" in hits[0].message


def test_false_emphasis_multiple_in_one_paragraph_without_duplication(tmp_path):
    body = (
        "What changed is recovery. What surprised\n"
        "me was the cold-start latency.\n"
    )
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    hits = [f for f in errors if f.tag.value == "false-emphasis"]
    assert len(hits) == 2
    assert "'What changed is'" in hits[0].message
    assert "across lines" not in hits[0].message
    assert "'What surprised me was' across lines" in hits[1].message


@pytest.mark.parametrize(
    "body",
    [
        # Direct questions and passive "What is/was <verb>-ed" forms
        "What changed?\n",
        "What mattered?\n",
        "What surprised me?\n",
        "What changed in the config?\n",
        "What changed when the server was restarted?\n",
        "What belonged to the user was\ndeleted?\n",
        "What is changed\n",
        "What is changed?\n",
        "What was changed\n",
        "What was changed?\n",
        "What was changed in the release.\n",
        # Embedded / indirect clauses and separate clauses after commas/subordinators
        "We checked what changed when the server was restarted.\n",
        "- what changed in the article after the diagram was done\n",
        "- what happened, in order, and why each decision was made\n",
        "I want to describe what happened, because the sequence of decisions is useful.\n",
        "The agent did what I asked, and the task was too large for one session.\n",
        "Ask what the expected effort is.\n",
        "That is what triggered the alert when the queue was full.\n",
        # Determiner "What" + -ed adjective + bare noun
        "What embedded model is best?\n",
        "What embedded model is used depends on the memory budget.\n",
        "What shared state was mutated shows up in the trace.\n",
        "What cached value is returned depends on the TTL.\n",
        # Non-verb -ed nouns / proper nouns
        "What speed is safe depends on the disk.\n",
        "What seed was used is stored in the manifest.\n",
        "What testbed was chosen is documented.\n",
        "What Memcached is doing here stays simple.\n",
        # Subject pronoun between What and <verb>-ed, or "used to" temporal clause
        "What I wanted was a local index without a separate server.\n",
        "What we needed was a focused tool that keeps workers running.\n",
        "What used to be a manual script is now automated.\n",
        # Quoted speech, inline code, fenced code, and blockquotes
        'I deleted "What changed is recovery." during editing.\n',
        "I deleted “What surprised me was the latency.” during editing.\n",
        "Avoid `What changed is recovery.` in drafts.\n",
        "Lead-in sentence:\n\n```text\nWhat changed is recovery.\n```\n",
        "> What changed is recovery.\n",
    ],
)
def test_false_emphasis_negative(tmp_path, body):
    root, page = make_page(tmp_path, body)
    errors = check_page(root, page)
    assert not any("[false-emphasis]" in e for e in errors), (
        f"unexpected false-emphasis hit for {body!r}: {errors!r}"
    )
