"""Tests for the command-line interface."""

import sys

import pytest

from stylint.cli import main


def _nlp_engine_ready():
    """The tagger needs nltk AND its downloaded data; mirror the CLI's
    warm-up so the tests skip cleanly when either is missing."""
    try:
        from stylint import nlp as _nlp
        _nlp.check_line("warm up the tagger")
    except Exception:
        return False
    return True


# The --nlp tests below exercise the real tagger and need the optional
# 'nlp' extra (pip install "stylint[nlp]").
_needs_nltk = pytest.mark.skipif(
    not _nlp_engine_ready(), reason="nltk/tagger data not installed (optional 'nlp' extra)"
)


@pytest.mark.parametrize('option,name,title', [
    ('--style-guide', 'alexey', "# Alexey's published voice"),
    ('--prompt', 'alexey-brief', "# Brief prompt: preserve the author's material"),
    ('--prompt', 'alexey-draft', "# Draft prompt: Alexey's voice"),
    ('--prompt', 'alexey-rewrite', "# Rewrite prompt: Alexey's voice"),
])
def test_cli_prints_author_resources(monkeypatch, capsys, option, name, title):
    monkeypatch.setattr(sys, 'argv', ['stylint', option, name])
    assert main() == 0
    assert capsys.readouterr().out.startswith(title)


def test_cli_lists_style_guide_paths(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--style-guide"])

    assert main() == 0

    output = capsys.readouterr().out
    assert "voice:" in output
    assert "polish:" in output


def test_cli_prints_one_style_guide(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--style-guide", "voice"])

    assert main() == 0

    output = capsys.readouterr().out
    assert output.startswith("# ")


def test_cli_rejects_unknown_style_guide(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--style-guide", "missing"])

    assert main() == 2

    err = capsys.readouterr().err
    assert "Unknown style guide" in err
    assert "voice, formatting, code-style, polish" in err


def test_cli_agents_is_workflow_overview(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--agents"])
    assert main() == 0
    agents = capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["stylint", "--workflow"])
    assert main() == 0
    workflow = capsys.readouterr().out

    assert agents == workflow
    assert agents.startswith("stylint workflow - three stages.")
    assert "stylint --workflow final PATHS" in agents


def test_cli_lists_review_prompts(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--prompt"])

    assert main() == 0

    output = capsys.readouterr().out
    assert "abstract-subject" in output
    assert "noun-phrase-smell" in output


def test_help_lists_smell_checks(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--help"])

    with pytest.raises(SystemExit):
        main()

    output = capsys.readouterr().out
    assert "LLM smell checks" in output
    assert "noun-phrase-smell" in output
    assert "Lovable generates the frontend" in output
    assert "empty-rhetoric" in output


def test_cli_prints_one_review_prompt(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--prompt", "abstract-subject"])

    assert main() == 0

    output = capsys.readouterr().out
    assert output.startswith("# Review prompt: abstract noun as the subject")


def test_cli_rejects_unknown_review_prompt(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--prompt", "missing"])

    assert main() == 2

    err = capsys.readouterr().err
    assert "Unknown review prompt" in err
    assert "abstract-subject" in err
    assert "noun-phrase-smell" in err


def test_cli_help_points_agents_to_checklist(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--help"])

    try:
        main()
    except SystemExit as exc:
        assert exc.code == 0

    output = capsys.readouterr().out
    assert "Agent workflow" in output
    assert "stylint --workflow final PATHS" in output
    assert "STYLINT_NO_NEXT" in output


def _write_backticks_in_link_page(tmp_path):
    folder = tmp_path / "2099-01-01-test"
    folder.mkdir()
    page = folder / "01-page.md"
    page.write_text("See [`module`](https://example.com) for details.\n")
    return folder


def test_cli_backticks_in_link_off_by_default(tmp_path, monkeypatch, capsys):
    folder = _write_backticks_in_link_page(tmp_path)
    monkeypatch.setattr(sys, "argv", ["stylint", str(folder)])

    assert main() == 0

    output = capsys.readouterr().out
    assert "backticks-in-link" not in output


def test_cli_backticks_in_link_enabled_with_flag(tmp_path, monkeypatch, capsys):
    folder = _write_backticks_in_link_page(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["stylint", str(folder), "--enable", "backticks-in-link"]
    )

    assert main() == 1

    output = capsys.readouterr().out
    assert "backticks-in-link" in output


def test_cli_rejects_unknown_enable_tag(tmp_path, monkeypatch, capsys):
    folder = _write_backticks_in_link_page(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["stylint", str(folder), "--enable", "does-not-exist"]
    )

    assert main() == 2

    err = capsys.readouterr().err
    assert "Unknown tag(s) for --enable" in err


def _write_passive_page(tmp_path):
    folder = tmp_path / "2099-01-01-passive"
    folder.mkdir()
    page = folder / "01-page.md"
    page.write_text(
        "The script deletes the file every night.\n"
        "\n"
        "The file was deleted by the script.\n"
    )
    return folder


def test_cli_passive_off_without_nlp_flag(tmp_path, monkeypatch, capsys):
    folder = _write_passive_page(tmp_path)
    monkeypatch.setattr(sys, "argv", ["stylint", str(folder)])

    assert main() == 0

    output = capsys.readouterr().out
    assert "passive-voice" not in output


@_needs_nltk
def test_cli_passive_flagged_with_nlp_flag(tmp_path, monkeypatch, capsys):
    folder = _write_passive_page(tmp_path)
    monkeypatch.setattr(sys, "argv", ["stylint", str(folder), "--nlp"])

    assert main() == 1

    output = capsys.readouterr().out
    assert "passive-voice" in output
    # Passive on line 3, active (line 1) not flagged.
    assert "3:" in output
    assert output.count("passive-voice") == 1


@_needs_nltk
def test_cli_passive_suppressed_with_ignore(tmp_path, monkeypatch, capsys):
    folder = _write_passive_page(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["stylint", str(folder), "--nlp", "--ignore", "passive-voice"]
    )

    assert main() == 0

    output = capsys.readouterr().out
    assert "passive-voice" not in output


def test_cli_list_tags_includes_passive_voice(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--list-tags"])

    assert main() == 0

    output = capsys.readouterr().out
    assert "passive-voice" in output.split()


def test_default_import_does_not_load_nltk():
    """Importing the linter's hot path must not pull in nltk, so default
    runs stay fast and the dependency stays optional."""
    import subprocess

    code = (
        "import sys, stylint.cli, stylint.lint;"
        "assert 'nltk' not in sys.modules, 'nltk imported on default path';"
        "print('ok')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_cli_explain_content_as_actor(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--explain", "content-as-actor"])

    assert main() == 0

    output = capsys.readouterr().out
    assert "abstract-subject" in output
    assert "What it catches" in output
    assert "Examples" in output
    assert "before:" in output
    assert "after:" in output


def test_cli_explain_accepts_spaces_and_underscores(monkeypatch, capsys):
    for form in ("content as actor", "content_as_actor"):
        monkeypatch.setattr(sys, "argv", ["stylint", "--explain", form])

        assert main() == 0

        output = capsys.readouterr().out
        assert "abstract-subject" in output


def test_cli_explain_long_clause_likely(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--explain", "long-clause-likely"])

    assert main() == 0

    output = capsys.readouterr().out
    assert "long-clause-likely" in output
    assert "clause" in output.lower()


def test_cli_explain_abstract_subject(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--explain", "abstract-subject"])

    assert main() == 0

    output = capsys.readouterr().out
    assert "abstract-subject" in output
    assert "content as actor" in output


def test_cli_explain_rejects_unknown_tag(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--explain", "does-not-exist"])

    assert main() == 2

    err = capsys.readouterr().err
    assert "Unknown tag for --explain" in err


def test_cli_explain_no_arg_lists_tags(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stylint", "--explain"])

    assert main() == 0

    output = capsys.readouterr().out
    tags = output.split()
    assert "abstract-subject" in tags
    assert "long-clause-likely" in tags
    assert "passive-voice" in tags


def test_cli_list_tags_lists_all_tags(monkeypatch, capsys):
    from stylint.tags import Tag

    monkeypatch.setattr(sys, "argv", ["stylint", "--list-tags"])

    assert main() == 0

    output = capsys.readouterr().out
    listed = set(output.split())
    expected = {t.value for t in Tag}
    assert listed == expected
    assert "false-emphasis" in listed


def test_every_tag_has_an_explanation(monkeypatch, capsys):
    from stylint import explanations
    from stylint.tags import Tag

    explained = set(explanations.all_explanations())
    assert explained == {t.value for t in Tag}

    monkeypatch.setattr(sys, "argv", ["stylint", "--explain", "false-emphasis"])
    assert main() == 0
    out = capsys.readouterr().out
    assert out.startswith("false-emphasis - ")
    assert "What changed is recovery." in out
    assert "What surprised me was" in out
