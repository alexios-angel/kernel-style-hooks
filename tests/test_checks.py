"""Tests of what the checks say of a commit message."""

from pathlib import Path

import pytest
from conftest import Project

from kernel_style_hooks import settings
from kernel_style_hooks.checks import CHECKS, Linter
from kernel_style_hooks.message import clean

TITLE = "parser: keep the last line"
WHY = "A file with no newline at its end lost its last line."


def problems(linter: Linter, text: str) -> list[str]:
    return linter.problems(linter.take_apart(clean(text)))


def found(linter: Linter, body: str) -> set[str]:
    """The names of the checks that find something in a message with this body."""
    return {each.split(": ")[1] for each in problems(linter, f"{TITLE}\n\n{body}\n")}


def test_a_message_in_the_style_has_no_problem(linter: Linter) -> None:
    assert problems(linter, f"{TITLE}\n\n{WHY}\n") == []


@pytest.mark.parametrize(
    ("title", "said"),
    [
        (
            "Keep the last line",
            "subject-prefix: the subject does not say what part of the tree changes;"
            ' begin with "parser: "',
        ),
        (
            "fix: keep the last line",
            'subject-prefix: "fix" is a kind of change, not a part of the tree;'
            ' begin with "parser: "',
        ),
        (
            "feat(cli)!: keep the last line",
            'subject-prefix: "feat(cli)!" is a kind of change, not a part of the tree;'
            ' begin with "cli: "',
        ),
        (
            "parser: Added a flag and removed the old one",
            'subject-imperative: "Added" is not in the imperative;'
            ' write "Add a flag and remove the old one"',
        ),
        (
            "parser: the last line",
            "subject-imperative: the summary does not begin with a verb;"
            ' say what the change does to the code, as in "add x" or "fix y"',
        ),
        (
            "parser: keep the last line of a file when no newline ends it (as in a log file)",
            "subject-length: the subject has 79 characters, 4 too many;"
            ' move "(as in a log file)" to the body',
        ),
        (
            "parser: keep the last line.",
            "subject-period: the subject ends with a period; leave it out",
        ),
        (
            "parser: keep the last line as requested",
            'chat-leftover: "as requested" is left over from a conversation the reader was not in;'
            " say what was wanted, and why",
        ),
    ],
)
def test_a_subject_out_of_the_style(linter: Linter, title: str, said: str) -> None:
    assert problems(linter, f"{title}\n\n{WHY}\n") == [f"1: {said}"]


def test_the_number_of_a_pull_request_takes_no_room_in_the_subject(linter: Linter) -> None:
    title = "parser: keep the last line of a file when an editor did not write its end"
    assert len(title) < 75 < len(f"{title} (#1234)")
    assert problems(linter, f"{title} (#1234)\n\n{WHY}\n") == []


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("", "1: empty-message: the message is empty but for comments; write a subject and a body"),
        (
            f"{TITLE}\n{WHY}",
            "2: blank-line: the subject runs on into the body; put a blank line after it",
        ),
        (
            f"{TITLE}\n\nSigned-off-by: A <a@example.com>",
            "2: body-missing: there is no body; say why the change is made, and what it does"
            " about that",
        ),
        (
            f"{TITLE}\n\n{WHY}\n\n- An item that is long\n  {'word ' * 15}word",
            "6: body-width: the line has 81 characters, 6 too many; wrap it, or indent it by four"
            " spaces if it is output",
        ),
    ],
)
def test_a_body_out_of_the_style(linter: Linter, text: str, said: str) -> None:
    assert problems(linter, text) == [said]


@pytest.mark.parametrize(
    "lines",
    [
        "See https://example.com/a/path/that/is/long/enough/to/take/more/than/one/line/of/a/body.",
        f"    error: {'a line of a log ' * 6}",
        f"[   12.345678] {'a line of a log ' * 6}",
        f"2026-01-31 12:00:01 {'a line of a log ' * 6}",
        f"> {'a line of a reply ' * 6}",
        f"$ {'a command ' * 10}",
        f"| a table | {'with a long row ' * 6}|",
        f"```\n{'a line in a fence ' * 6}\n```",
        f"/{'a-word-with-no-blank-in-it/' * 4}",
    ],
)
def test_what_cannot_be_wrapped_may_be_long(linter: Linter, lines: str) -> None:
    assert problems(linter, f"{TITLE}\n\n{WHY}\n\n{lines}\n") == []


@pytest.mark.parametrize(
    "trailers",
    [
        "Co-authored-by: A Person With A Long Name <a.person.with.a.long.name@mail.example.com>",
        "Assisted-by: an-agent:a-model",
        "Fixes: #12",
        "Fixes #12",
        "Closes: https://example.com/issues/12",
        "Fixes: ABC-12, ABC-13",
        'Fixes: 0123456789ab ("parser: read a file that another tool wrote, and keep every line")',
        "Signed-off-by: Jörg Müller <joerg@example.com>",
        "Link: https://example.com/a/path/that/is/long/enough/to/take/more/than/one/line/of/it",
    ],
)
def test_trailers_stay_as_they_are(linter: Linter, trailers: str) -> None:
    assert problems(linter, f"{TITLE}\n\n{WHY}\n\n{trailers}\n") == []


def test_any_language_and_script_may_stand_in_a_message(linter: Linter) -> None:
    body = "“Größe” and 大小 → size: ünïcode names were read as two words each. 🙂"
    assert problems(linter, f"{TITLE}\n\n{body}\n\n{'大' * 80}\n") == []


# Commits


def test_a_commit_is_cited_by_its_id_and_its_subject(linter: Linter, project: Project) -> None:
    whole = str(project.repo.head.target)
    right = f'commit {whole[:12]} ("parser: read a file")'
    said = f'commit-citation: "{whole[:7]}" is not enough to cite a commit; write {right}'
    assert problems(linter, f"{TITLE}\n\nIt went missing in {whole[:7]}.\n") == [f"3: {said}"]
    assert f'"{whole}" is not enough' in problems(linter, f"{TITLE}\n\nSee {whole}.\n")[0]
    wrong_subject = f'See commit {whole[:12]} ("parser: write a file").'
    assert "commit-citation" in found(linter, wrong_subject)
    assert problems(linter, f"{TITLE}\n\nIt went missing in {right}.\n") == []
    assert problems(linter, f"{TITLE}\n\nIt went missing in {right.replace(' ', chr(10))}.\n") == []


def test_other_numbers_and_the_words_of_git_are_no_citations(
    linter: Linter, project: Project
) -> None:
    whole = str(project.repo.head.target)
    project.repo.references.create("refs/tags/20260131", whole)
    assert problems(linter, f"{TITLE}\n\nCount to 1234567, as deadbeef did.\n") == []
    assert problems(linter, f"{TITLE}\n\nIt was right in 20260131.\n") == []
    assert problems(linter, f"{TITLE}\n\nThis reverts commit {whole}.\n") == []


def test_a_fixes_line_names_a_commit(linter: Linter, project: Project) -> None:
    whole = str(project.repo.head.target)
    right = f'Fixes: {whole[:12]} ("parser: read a file")'
    text = f"{TITLE}\n\n{WHY}\n\nFixes: {whole[:8]}\n"
    assert problems(linter, text) == [
        f'5: commit-citation: "Fixes: {whole[:8]}" does not name a commit as tools read it;'
        f" write {right}"
    ]
    assert problems(linter, f"{TITLE}\n\n{WHY}\n\n{right}\n") == []
    assert problems(linter, f"{TITLE}\n\n{WHY}\n\nFixes: the lost line\n") == [
        '5: commit-citation: "Fixes: the lost line" does not name a commit as tools read it;'
        ' write Fixes: <12 digits of its id> ("<its subject>")'
    ]


def test_a_long_fixes_line_is_kept_whole_and_long_prose_is_not(linter: Linter) -> None:
    fixes = 'Fixes: 0123456789ab ("parser: add a pass that does a great many things at once")'
    assert problems(linter, f"{TITLE}\n\n{WHY}\n\n{fixes}\n") == []
    assert found(linter, "word " * 20) == {"body-width"}


def test_a_line_that_begins_with_fixes_is_a_trailer(linter: Linter) -> None:
    body = "The body's width (a\nFixes: line is kept whole) is checked."
    assert found(linter, body) == {"commit-citation"}
    assert found(linter, body.replace("\n", " ")) == set()


# What prose may not say


@pytest.mark.parametrize(
    ("body", "rule"),
    [
        ("Implement step 3 of the plan.", "plan-step"),
        ("This is Phase 2.", "plan-step"),
        ("Finish task #7.", "plan-step"),
        ("Close milestone 32.", "plan-step"),
        ("Do part 2 of the roadmap.", "plan-step"),
        ("Feed the scoring of section 15.16.", "section-number"),
        ("Keep to Part E.", "section-number"),
        ("The rule is in § 4.", "section-number"),
        ("Keep to PLAN.md.", "untracked-file"),
        ("Keep to `notes/PLAN.md`.", "untracked-file"),
        ("Rename the option, as discussed.", "chat-leftover"),
        ("Per your feedback, rename the option.", "chat-leftover"),
        ("Address the reviewer's comments.", "chat-leftover"),
        ("The user asked for a shorter name.", "chat-leftover"),
        ("This commit adds a flag.", "this-commit"),
        ("This patch also will rename the flag.", "this-commit"),
        ("I added a flag.", "first-person"),
        ("I've also renamed the flag.", "first-person"),
        ("It doesnt end the line.", "contraction"),
    ],
)
def test_what_a_message_may_not_say(linter: Linter, body: str, rule: str) -> None:
    assert found(linter, body) == {rule}


@pytest.mark.parametrize(
    "body",
    [
        "Decode at every offset of a code section.",
        "Record the access rules a program reads.",
        "Undo an analysis item that fails.",
        "Split a line into parts at each comma.",
        "Run these steps first, in 3 steps of 2 ms.",
        "Free the section first.",
        "CXL r4.0 § 8.2.4 allows it.",
        "Keep the phases of the build apart.",
        "Wrap at 75 columns, as RFC 5322 does in section 2.1.1.",
        "Section 9.3 of the JVM specification forbids it.",
        "Keep the format of docs/format.md.",
        "It is read as format.md says.",
        "See https://example.com/PLAN.md for the format.",
        "It fails as reported in [1].\n\n[1] https://example.com/issues/12",
        "Return the size as requested by the caller.",
        "The channel stays marked as requested.",
        "Keep what the user asked for in the cache.",
        "Once this commit is in, the flag can go.",
        "I think that the lexer is at fault.",
        "It doesn't end the line, and can't.",
        "1. Read the file.\n2. Skip what step 1 has read.",
        "The blacklist of names is read once.",
    ],
)
def test_what_a_message_may_say(linter: Linter, body: str) -> None:
    assert found(linter, body) == set()


def test_what_is_quoted_may_say_anything(linter: Linter) -> None:
    body = f"{WHY}\n\n    This commit adds step 3 of PLAN.md as requested.\n"
    assert problems(linter, f"{TITLE}\n\n{body}\n") == []


# The messages git writes itself


@pytest.mark.parametrize("mark", ["fixup", "squash", "amend"])
def test_a_commit_to_fold_into_another_may_be_made_but_not_left(
    linter: Linter, project: Project, mark: str
) -> None:
    text = f"{mark}! {TITLE}"
    assert problems(linter, text) == []
    left = project.commit(f"{text}\n\n{WHY}\n")
    assert linter.problems(linter.take_apart(clean(left.message), left))[-1] == (
        "1: unfolded-fixup: this commit is to be folded into another; run git rebase --autosquash"
    )


def test_the_subject_git_gives_a_revert_is_left_alone(linter: Linter) -> None:
    title = f'Revert "Added a very long subject that says this commit adds {"x" * 40}."'
    assert problems(linter, f"{title}\n\nThis reverts commit {'0123456789' * 4}.\n") == []
    assert found_in_revert(linter, title) == {"body-missing"}


def found_in_revert(linter: Linter, title: str) -> set[str]:
    return {each.split(": ")[1] for each in problems(linter, title)}


@pytest.mark.parametrize(
    "title",
    [
        "Merge branch 'lexer'",
        "Merge remote-tracking branch 'origin/main' into lexer",
        "Merge pull request #12 from someone/lexer",
        "Merge tag 'v1.0'",
    ],
)
def test_the_message_git_gives_a_merge_is_left_alone(linter: Linter, title: str) -> None:
    assert problems(linter, title) == []


def test_a_subject_that_only_begins_like_a_merge_is_checked(linter: Linter) -> None:
    assert problems(linter, f"Merge the two lexers\n\n{WHY}\n") != []


# The settings


def test_every_check_can_be_named_in_the_settings() -> None:
    assert {check.id for check in CHECKS} - {"prose"} == set(settings.MESSAGE_CHECKS)


def test_a_project_changes_the_checks(project: Project) -> None:
    own = """
        disable = [
            "body-missing", "plan-step", "section-number", "untracked-file", "chat-leftover",
        ]
        subject-length = 60
        summary-case = "upper"
        verbs = ["frobnicate"]
        prefixes = [{ match = 'src/project/(?P<name>\\w+)\\.py', prefix = "core/{name}" }]
        rules = [
            { name = "lead-in", in = ["message"], reason = "goes in the tracker", patterns = [
                [{ ORTH = { IN = ["TODO", "FIXME"] } }],
            ] },
        ]
    """
    (project.folder / ".kernel-style.toml").write_text(own)
    linter = Linter(project.repo, settings.load(project.folder))
    assert problems(linter, "core: Frobnicate step 3 of PLAN.md as requested in section 4") == []
    assert problems(linter, "Frobnicate it") == [
        "1: subject-prefix: the subject does not say what part of the tree changes;"
        ' begin with "core/parser: "'
    ]
    assert problems(linter, f"core: frobnicate it\n\nTODO: say why.\n{'word ' * 13}word") == [
        '1: subject-case: the summary does not begin in upper case; write "Frobnicate it"',
        '3: lead-in: "TODO" goes in the tracker',
    ]
    assert (
        "the subject has 67 characters, 7 too many"
        in problems(linter, "core: Frobnicate the lexer when the file it is given has no newline")[
            0
        ]
    )


def test_a_rule_of_a_project_may_be_wrong(tmp_path: Path, project: Project) -> None:
    rule = 'rules = [{ name = "mine", in = ["message"], reason = "no", patterns = [%s] }]'
    for pattern, said in (("[{ LOWR = 'x' }]", "LOWR"), ("[{ TEXT = { REGEX = '(' } }]", "(")):
        (project.folder / ".kernel-style.toml").write_text(rule % pattern)
        with pytest.raises(settings.SettingsError) as error:
            Linter(project.repo, settings.load(project.folder))
        assert str(error.value).startswith("rules: mine: ") and said in str(error.value)
        assert "\n" not in str(error.value)
