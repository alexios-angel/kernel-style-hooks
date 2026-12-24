"""Tests of the commands as git runs them: what a commit goes through on each way git has to
make one. libgit2 runs no hooks, so these start git itself."""

import shutil
import sys
from pathlib import Path

import pytest
from conftest import Work

TITLE = "parser: keep the last line"
WHY = "A file with no newline at its end lost its last line."
GOOD = f"{TITLE}\n\n{WHY}\n"
# What would be refused if it were read as a part of the message.
BAD = "This commit adds step 3 of PLAN.md as requested, on a line that is too long for a body."
NO_PREFIX = "the subject does not say what part of the tree changes"
NO_BODY = (
    "2: body-missing: there is no body; say why the change is made, and what it does about that"
)
# An editor that puts a draft above what git wrote in the file, as a person would.
EDITOR = 'edit() { cat "$DRAFT" "$1" > "$1.new" && mv "$1.new" "$1"; }; edit'


def command(name: str) -> str:
    """The path of a command of this package, installed beside the Python that runs this."""
    found = shutil.which(name, path=str(Path(sys.executable).parent))
    assert found is not None
    return Path(found).as_posix()


@pytest.fixture
def new(tmp_path: Path, env: dict[str, str]) -> Work:
    """A repository with no commit yet, and with a commit-msg hook that checks the message."""
    work = Work(tmp_path / "work", env | {"GIT_EDITOR": EDITOR, "LC_ALL": "C.UTF-8"})
    work.git("init", "--quiet", "--initial-branch=main")
    hook = work.folder / ".git/hooks/commit-msg"
    hook.parent.mkdir(exist_ok=True)
    script = f'#!/bin/sh\nexec "{command("kernel-commit-msg")}" lint --message "$1"\n'
    hook.write_text(script, newline="\n")
    hook.chmod(0o755)
    return work


@pytest.fixture
def work(new: Work) -> Work:
    """A repository with a commit, and a change to its parser staged."""
    new.stage("src/parser.py", "x = 1\n")
    new.stage("src/lexer.py", "x = 1\n")
    new.git("commit", "--quiet", "--no-verify", "-m", "parser: read a file")
    new.stage("src/parser.py", f"x = 2  # {BAD}\n")
    return new


def test_the_first_commit(new: Work) -> None:
    new.stage("src/parser.py", "x = 1\n")
    assert new.refused("commit", "-m", f"Read a file\n\n{WHY}") == [
        f'1: subject-prefix: {NO_PREFIX}; begin with "parser: "'
    ]
    new.git("commit", "-m", f"parser: read a file\n\n{WHY}")


@pytest.mark.parametrize("mark", ["#", ";", "auto"])
def test_comments_are_no_part_of_the_message(work: Work, mark: str) -> None:
    work.git("config", "core.commentChar", mark)
    comment = f"{'#' if mark == 'auto' else mark} {BAD}\n"
    work.edit(f"{TITLE}\n{comment}")
    assert work.refused("commit") == [NO_BODY]
    work.edit(f"{TITLE}\n\n{comment}{WHY}\n")
    work.git("commit")
    assert work.message() == GOOD


@pytest.mark.parametrize("cleanup", ["default", "scissors"])
def test_the_change_that_verbose_shows_is_no_part_of_the_message(work: Work, cleanup: str) -> None:
    work.git("config", "commit.cleanup", cleanup)
    work.edit(f"{TITLE}\n")
    assert work.refused("commit", "--verbose") == [NO_BODY]
    work.edit(GOOD)
    work.git("commit", "--verbose")
    assert work.message() == GOOD


def test_a_line_that_git_keeps_is_checked(work: Work) -> None:
    text = f"{TITLE}\n\n# {BAD}\n"
    assert any("body-width" in line for line in work.refused("commit", "-m", text))
    work.git("config", "commit.cleanup", "strip")
    assert work.refused("commit", "-m", text) == [NO_BODY]


def test_an_empty_message(work: Work) -> None:
    said = "1: empty-message: the message is empty but for comments; write a subject and a body"
    work.edit("")
    assert said in work.refused("commit")
    assert said in work.refused("commit", "--allow-empty-message", "-m", "")


def test_a_merge(work: Work) -> None:
    work.git("commit", "-m", GOOD)
    work.git("checkout", "--quiet", "-b", "lexer", "HEAD~1")
    work.stage("src/lexer.py", "x = 2\n")
    work.git("commit", "-m", f"lexer: count the lines\n\n{WHY}")
    work.git("merge", "--no-edit", "main")
    assert work.message() == "Merge branch 'main' into lexer\n"
    work.git("reset", "--quiet", "--hard", "HEAD~1")
    work.git("merge", "-m", "Bring in the parser", "main")
    work.git("reset", "--quiet", "--hard", "HEAD~1")
    work.stage("src/parser.py", "x = 3\n")
    work.git("commit", "-m", GOOD)
    assert work.run("git", "merge", "main").returncode == 1
    work.stage("src/parser.py", "x = 4\n")
    work.git("commit", "--no-edit")
    assert work.git("log", "-1", "--format=%P").count(" ") == 1
    assert work.run(command("kernel-commit-msg"), "lint").returncode == 0


def test_a_revert(work: Work) -> None:
    work.git("commit", "-m", GOOD)
    work.git("revert", "--no-edit", "HEAD")
    assert work.message().startswith(f'Revert "{TITLE}"\n\nThis reverts commit ')
    work.edit("")
    work.git("revert", "--edit", "HEAD")


@pytest.mark.parametrize("way", ["--fixup=HEAD", "--squash=HEAD", "--fixup=amend:HEAD"])
def test_a_commit_to_fold_into_another(work: Work, way: str) -> None:
    work.git("commit", "-m", GOOD)
    work.stage("src/parser.py", "x = 3\n")
    work.edit("")
    work.git("commit", way)
    assert work.message().startswith(("fixup! ", "squash! ", "amend! "))


def test_trailers_that_git_adds(work: Work) -> None:
    by = "Co-authored-by: A Person With A Long Name <a.person.with.a.long.name@mail.example.com>"
    work.git("commit", "-s", "--trailer", by, "--trailer", "Assisted-by: agent", "-m", GOOD)
    assert work.message().count("-by: ") == 3


def test_any_script_in_a_message_and_in_a_path(work: Work) -> None:
    work.git("reset", "--quiet", "--hard")
    work.stage("src/größe und 大小.py", "x = 1\n")
    prefix = f'1: subject-prefix: {NO_PREFIX}; begin with "größe und 大小: "'
    assert prefix in work.refused("commit", "-m", f"→ Größe\n\n{WHY}")
    text = "größe: read 大小 as one word\n\n“Größe” → size 🙂: it was read as two.\n"
    work.git("commit", "-m", text)
    assert work.message() == text


def test_the_files_of_the_commit_give_the_prefix(work: Work) -> None:
    """With -a and with a path git makes the commit from an index of its own."""
    lexer = [f'1: subject-prefix: {NO_PREFIX}; begin with "lexer: "']
    work.write("src/lexer.py", "x = 2\n")
    assert work.refused("commit", "-m", f"Count it\n\n{WHY}", "src/lexer.py") == lexer
    work.git("reset", "--quiet", "--hard")
    work.write("src/lexer.py", "x = 2\n")
    assert work.refused("commit", "-a", "-m", f"Count it\n\n{WHY}") == lexer
    work.git("commit", "-a", "-m", f"lexer: count it\n\n{WHY}")
    assert work.refused("commit", "--amend", "-m", f"Count it\n\n{WHY}") == lexer


def test_a_worktree_and_a_subfolder(work: Work) -> None:
    work.write(".kernel-style.toml", "subject-length = 40\n")
    work.git("add", ".")
    work.git("commit", "-m", GOOD)
    work.git("worktree", "add", "--quiet", "-b", "other", "../other")
    other = work.folder.parent / "other"
    for folder, path in (
        (work.folder / "src", "parser.py"),
        (other, "src/lexer.py"),
        (other / "src", "parser.py"),
    ):
        there = Work(folder, work.env)
        there.stage(path, "x = 3\n")
        said = there.refused("commit", "-m", f"parser: {'keep the line ' * 3}\n\n{WHY}")
        assert said[0].startswith("1: subject-length: the subject has 49 characters, 9 too many")
        there.git("commit", "-m", GOOD)
        assert there.run(command("kernel-commit-msg"), "lint").returncode == 0


# The commands by themselves


def test_a_range_is_checked_for_ci(work: Work) -> None:
    tool = command("kernel-commit-msg")
    work.git("commit", "-m", GOOD)
    bad = work.git("rev-parse", "HEAD~1")[:12]
    assert work.run(tool, "lint").stdout == "commits checked: 1, with problems: 0\n"
    work.git("commit", "--allow-empty", "-m", GOOD)
    done = work.run(tool, "lint", "HEAD~2..HEAD")
    assert (done.returncode, done.stdout) == (0, "commits checked: 2, with problems: 0\n")
    done = work.run(tool, "lint", *work.git("rev-list", "HEAD").split())
    assert (done.returncode, done.stderr) == (1, "")
    assert done.stdout.splitlines() == [
        f"{bad}:2: body-missing: there is no body; say why the change is made, and what it does"
        " about that",
        "commits checked: 3, with problems: 1",
    ]


def test_a_draft_is_put_into_the_style(work: Work) -> None:
    work.write("draft", f"# {BAD}\nKeeps the last line.\n\n{WHY}\n")
    done = work.run(command("kernel-commit-msg"), "fix", "draft")
    assert (done.returncode, done.stdout, done.stderr) == (
        0,
        f"parser: Keep the last line\n\n{WHY}\n",
        "",
    )
    work.write("draft", "Keeps the last line.\n")
    done = work.run(command("kernel-commit-msg"), "fix", "draft")
    assert (done.returncode, done.stdout) == (1, "parser: Keep the last line\n")
    assert done.stderr == f"{NO_BODY}\n"


@pytest.mark.parametrize(
    ("args", "said"),
    [
        (["lint", "nothing"], 'git knows no revision "nothing"'),
        (["lint", "HEAD...HEAD"], '"HEAD...HEAD" has three dots; give the range as A..B'),
        (["lint", "--message", "nothing"], "nothing: No such file or directory"),
        (["fix", "nothing"], "nothing: No such file or directory"),
        (["lint", "HEAD", "--message", "x"], "give commits or --message, not both"),
    ],
)
def test_a_wrong_use_is_said(work: Work, args: list[str], said: str) -> None:
    done = work.run(command("kernel-commit-msg"), *args)
    assert (done.returncode, done.stdout) == (2, "")
    assert done.stderr.endswith(f": {said}\n") and "Traceback" not in done.stderr


def test_wrong_settings_and_no_repository(work: Work) -> None:
    work.write(".kernel-style.toml", "subject-lenght = 60\n")
    for tool, *args in (["kernel-commit-msg", "lint"], ["kernel-code-style", "check"]):
        done = work.run(command(tool), *args)
        assert (done.returncode, done.stdout) == (2, "")
        assert done.stderr == (
            f'{tool}: .kernel-style.toml: unknown key "subject-lenght"; did you mean'
            ' "subject-length"?\n'
        )
        outside = Work(work.folder.parent, work.env).run(command(tool), *args)
        assert outside.stderr.startswith(f"{tool}: no git repository can be read here: ")
        assert outside.stderr.count("\n") == 1
        assert outside.returncode == 2


def test_the_code_of_a_commit(work: Work) -> None:
    tool = command("kernel-code-style")
    work.git("reset", "--quiet", "--hard")
    work.stage("src/parser.py", "getThing = 1\n")
    done = work.run(tool, "check", "--staged", "src/parser.py")
    said = 'src/parser.py:1: mixed-case: "getThing" is in mixed case; write "get_thing"\n'
    assert (done.returncode, done.stdout, done.stderr) == (1, said, "")
    assert work.run(tool, "check", "--summary").stdout == "     1 mixed-case\n     1 in all\n"
    work.stage("src/parser.py", "get_thing = 1\n")
    assert work.run(tool, "check", "--staged").returncode == 0
