"""Tests of how a draft is put into the style."""

import pytest
from conftest import Project

from kernel_style_hooks.checks import Linter
from kernel_style_hooks.message import clean
from kernel_style_hooks.rewrite import rewrite

TITLE = "parser: keep the last line"


def rewritten(linter: Linter, text: str) -> tuple[str, list[str]]:
    return rewrite(linter, linter.take_apart(clean(text)))


@pytest.mark.parametrize(
    ("prose", "kept"),
    [
        (
            "They rank the same on every machine (section 12 item 16).",
            "They rank the same on every machine.",
        ),
        ("A rewrite is proved (steps 17 to 22, see section 7).", "A rewrite is proved."),
        ("The files stay (see `PLAN.md`) and are not run.", "The files stay and are not run."),
        ("It runs in one step (as git does).", "It runs in one step (as git does)."),
        ("The limit is what git shows (75).", "The limit is what git shows (75)."),
        ("It runs (see docs/format.md).", "It runs (see docs/format.md)."),
    ],
)
def test_a_parenthesis_that_only_points_to_a_plan_is_dropped(
    linter: Linter, prose: str, kept: str
) -> None:
    assert rewritten(linter, f"{TITLE}\n\n{prose}\n") == (f"{TITLE}\n\n{kept}", [])


def test_a_draft_is_put_into_the_style(linter: Linter, project: Project) -> None:
    whole = str(project.repo.head.target)
    draft = f"""fix: Keeps the last line of a file (it was lost before) when no newline ends it.

This commit adds a check for the end of the file and removes the one that looked for a newline.
- I also renamed the flag
- see {whole[:7]}

    $ a command that stays as it is, however long it is, since it comes from a terminal

Fixes: {whole[:7]}
"""
    cited = f'{whole[:12]} ("parser: read a file")'
    text = f"""parser: Keep the last line of a file when no newline ends it

Add a check for the end of the file and remove the one that looked for a
newline.
- Rename the flag
- see commit {cited}

    $ a command that stays as it is, however long it is, since it comes from a terminal

Fixes: {cited}"""
    note = '1: the subject has no room for "(it was lost before)"; say it in the body'
    assert rewritten(linter, draft) == (text, [note])


def test_what_the_body_says_already_is_not_asked_for(linter: Linter) -> None:
    text = "parser: keep the last line of a file (it was lost) when no newline ends the file"
    why = "The last line was lost when no newline ended it."
    kept = "parser: keep the last line of a file when no newline ends the file"
    assert rewritten(linter, f"{text}\n\n{why}") == (f"{kept}\n\n{why}", [])


def test_what_is_in_the_style_stays_as_it_is(linter: Linter) -> None:
    text = f"{TITLE}\n\nA file lost its last line\nwhen no newline ended it.\n\n* one\n* two"
    assert rewritten(linter, text) == (text, [])


def test_what_needs_a_person_is_said(linter: Linter) -> None:
    text = f"{TITLE}\n\nDo step 3 of PLAN.md."
    changed, problems = rewritten(linter, text)
    assert changed == text
    assert [each.split(": ")[1] for each in problems] == ["plan-step", "untracked-file"]


def test_what_git_reads_or_wrote_itself_keeps_its_subject(linter: Linter) -> None:
    for title in ("Merge branch 'lexer'", 'Revert "Added a flag."', "fixup! Added a flag."):
        text = f"{title}\n\nIt was in the way."
        assert rewritten(linter, text) == (text, [])


def test_an_empty_draft_stays_empty(linter: Linter) -> None:
    text, problems = rewritten(linter, "")
    assert (text, [each.split(": ")[1] for each in problems]) == ("", ["empty-message"])
