"""Check commit messages against the style of the Linux kernel, and put drafts into it.

    kernel-commit-msg lint [<revisions>...]  check commits, and each one of a range A..B
    kernel-commit-msg lint --message <file>  check the message git is about to commit, as the
                                             commit-msg hook does
    kernel-commit-msg fix <file>             print a draft put into the style, and then what
                                             is left to do by hand

Each problem is one line that says where it is, which check found it, what is wrong and what
to write instead. The exit status is 0 without a problem, 1 with one, and 2 for a wrong use.
"""

import argparse
import os
import sys
from pathlib import Path

import pygit2

from kernel_style_hooks import cli, settings
from kernel_style_hooks.checks import Linter, text_of
from kernel_style_hooks.message import clean, comment_mark
from kernel_style_hooks.repository import commits_in, open_repository, root_of
from kernel_style_hooks.rewrite import rewrite


def configured(repo: pygit2.Repository, *keys: str) -> str:
    """The first of some settings of git that is given; "" for none."""
    return next((repo.config[key] or "" for key in keys if key in repo.config), "")


def comment_in(repo: pygit2.Repository, text: str) -> str:
    """What begins a comment in the file of a message; "" where git keeps such lines. It does
    in a message given with -m, for which it tells its hooks that there is no editor, and where
    commit.cleanup says so."""
    cleanup = configured(repo, "commit.cleanup") or "default"
    edited = os.environ.get("GIT_EDITOR") != ":"
    if cleanup != "strip" and not (cleanup == "default" and edited):
        return ""
    return comment_mark(text, configured(repo, "core.commentString", "core.commentChar") or "#")


def read_message(repo: pygit2.Repository, path: Path) -> str:
    try:
        text = path.read_text("utf-8", errors="replace")
    except OSError as error:
        raise cli.UsageError(f"{path}: {error.strerror}") from None
    return clean(text, comment_in(repo, text))


def lint_commits(linter: Linter, revisions: list[str]) -> int:
    """Check each commit that is named or is in a range, and count them."""
    checked, bad = 0, 0
    for commit in (each for named in revisions for each in commits_in(linter.repo, named)):
        found = linter.problems(linter.take_apart(clean(text_of(commit)), commit))
        for problem in found:
            print(f"{str(commit.id)[:12]}:{problem}")
        checked += 1
        bad += bool(found)
    print(f"commits checked: {checked}, with problems: {bad}")
    return 1 if bad else 0


def run(args: argparse.Namespace) -> int:
    repo = open_repository()
    linter = Linter(repo, settings.load(root_of(repo)))
    if args.command == "fix":
        text, problems = rewrite(linter, linter.take_apart(read_message(repo, args.file)))
        print(text)
        print("\n".join(problems), end="\n" if problems else "", file=sys.stderr)
        return 1 if problems else 0
    if args.message is None:
        return lint_commits(linter, args.revisions or ["HEAD"])
    problems = linter.problems(linter.take_apart(read_message(repo, args.message)))
    print("\n".join(problems), end="\n" if problems else "")
    return 1 if problems else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="kernel-commit-msg",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    lint = commands.add_parser("lint", help="check commits, or one message")
    lint.add_argument(
        "revisions", nargs="*", help="a commit, or a range A..B of them (default: HEAD)"
    )
    lint.add_argument("--message", type=Path, help="check the message in this file instead")
    fix = commands.add_parser("fix", help="print a draft put into the style")
    fix.add_argument("file", type=Path, help="the draft; what is staged is what it describes")
    args = parser.parse_args()
    if args.command == "lint" and args.message and args.revisions:
        lint.error("give commits or --message, not both")
    return cli.run(parser.prog, lambda: run(args))
