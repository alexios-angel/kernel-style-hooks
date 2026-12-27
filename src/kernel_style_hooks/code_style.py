"""Check code against what carries over to it of the Linux kernel's coding style.

    kernel-code-style check [<path>...]           every problem in these files, or in every
                                                  file git tracks that is in a known language
    kernel-code-style check --staged [<path>...]  what the staged change adds, as the
                                                  pre-commit hook does
    kernel-code-style check --since <revision>    what was added since a branch or a commit

What carries over are short functions, with few local variables and few levels of indentation;
one assignment to a line; names in lower case; and comments, docstrings and strings that say
things plainly and do not point to what the reader does not have.

It reads C, C++, Java, Python and Rust, and each language that a project adds in its settings.

A change is held to the style only where it adds to the code: on the lines it adds, and in the
functions it adds or makes longer, deeper or fuller than they were. The exit status is 0
without a problem, 1 with one, and 2 for a wrong use.
"""

from __future__ import annotations

import argparse
import os
from collections import Counter, defaultdict
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import pygit2
from pygit2.enums import DeltaStatus, FileMode, RepositoryState

from kernel_style_hooks import cli, settings
from kernel_style_hooks.repository import Edit, commit_named, open_repository, root_of, staged

if TYPE_CHECKING:
    from kernel_style_hooks.code_checks import Problem

# What git tracks that has no text of its own: a symbolic link, and a submodule.
LINKS = (FileMode.LINK, FileMode.COMMIT)


def edits_of(repo: pygit2.Repository, diff: pygit2.Diff) -> Iterator[tuple[str, Edit]]:
    """What a diff does to each file it leaves, by its path. A file that moves is compared with
    the file it was."""
    diff.find_similar()
    for patch in filter(None, diff):
        delta = patch.delta
        if delta.status == DeltaStatus.DELETED or delta.new_file.mode in LINKS:
            continue
        is_new = delta.status == DeltaStatus.ADDED
        before = None if is_new else repo[delta.old_file.id].read_raw()
        lines = (line for hunk in patch.hunks for line in hunk.lines)
        added = {line.new_lineno for line in lines if line.origin == "+"}
        yield delta.new_file.path, Edit(before, repo[delta.new_file.id].read_raw(), added)


def edits_in(repo: pygit2.Repository, diffs: list[pygit2.Diff]) -> dict[str, list[Edit]]:
    """What is done to each file that is new or changed against every parent of a commit, each
    of which has a diff."""
    found: dict[str, list[Edit]] = defaultdict(list)
    for path, edit in (each for diff in diffs for each in edits_of(repo, diff)):
        found[path].append(edit)
    return {path: edits for path, edits in found.items() if len(edits) == len(diffs)}


def diffs_of_staged(repo: pygit2.Repository) -> list[pygit2.Diff]:
    """What is staged, against each parent the commit will have."""
    others = repo.listall_mergeheads() if repo.state() == RepositoryState.MERGE else []
    trees = [repo[other].peel(pygit2.Tree) for other in others]
    return [staged(repo), *(repo.index.diff_to_tree(tree) for tree in trees)]


def diff_since(repo: pygit2.Repository, since: str, until: str) -> pygit2.Diff:
    """What was done on the way to `until` since it left `since`."""
    old, new = commit_named(repo, since), commit_named(repo, until)
    base = repo.merge_base(old.id, new.id)
    if base is None:
        raise cli.UsageError(f'"{since}" and "{until}" have no commit in common')
    return repo[base].peel(pygit2.Tree).diff_to_tree(new.tree)


def edits_asked_for(repo: pygit2.Repository, args: argparse.Namespace) -> dict[str, list[Edit]]:
    """What is done to each file by the change the command line names: that since a revision, or
    the staged one, in place of which pre-commit may have been given another with --from-ref."""
    since = args.since or os.environ.get("PRE_COMMIT_FROM_REF")
    until = "HEAD" if args.since else os.environ.get("PRE_COMMIT_TO_REF", "HEAD")
    return edits_in(repo, [diff_since(repo, since, until)] if since else diffs_of_staged(repo))


def inside(root: Path, path: Path) -> str:
    """A path as git writes it, from the root of the repository."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        raise cli.UsageError(f"{path} is not in this repository") from None


def read_file(root: Path, path: str) -> bytes:
    try:
        return (root / path).read_bytes()
    except OSError as error:
        raise cli.UsageError(f"{path}: {error.strerror}") from None


def sources(
    repo: pygit2.Repository, args: argparse.Namespace, own: settings.Settings
) -> Iterator[tuple[str, bytes, list[Edit] | None]]:
    """The files the command line asks for that are in a language of the settings, each with
    its text and, of a change, what is done to it."""
    root = root_of(repo)
    named = {inside(root, path) for path in args.paths}
    edits: dict[str, list[Edit]] = {}
    if args.since or args.staged:
        edits = edits_asked_for(repo, args)
        paths = edits.keys() & named if named else edits.keys()
    else:
        paths = named or {entry.path for entry in repo.index if entry.mode not in LINKS}

    def read(path: str) -> bytes:
        return edits[path][0].after if edits else read_file(root, path)

    for path in sorted(paths):
        if not settings.fits(path, own.exclude) and own.languages_of(path, partial(read, path)):
            yield path, read(path), edits.get(path)


def problems_in(repo: pygit2.Repository, args: argparse.Namespace) -> Iterator[Problem]:
    """The problems of what the command line asks for."""
    own = settings.load(root_of(repo))
    checker = None
    for path, source, edits in sources(repo, args, own):
        if checker is None:
            # Its model of English takes a second to load, for which a change without code
            # need not wait.
            from kernel_style_hooks.code_checks import Checker

            checker = Checker(repo, own)
        yield from checker.problems(path, source, edits)
    if checker is None and args.paths and not (args.since or args.staged):
        raise cli.UsageError("these files are in no language of the settings, or are excluded")


def summary(found: list[Problem]) -> list[str]:
    """How many problems each check found."""
    counts = Counter(problem.check for problem in found).most_common()
    return [f"{count:6} {check}" for check, count in counts] + [f"{len(found):6} in all"]


def run(args: argparse.Namespace) -> int:
    found = sorted(problems_in(open_repository(), args))
    if found:
        print("\n".join(summary(found) if args.summary else map(str, found)))
    return 1 if found else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="kernel-code-style",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check files, or what a change adds")
    check.add_argument("paths", nargs="*", type=Path, help="files (default: all that git tracks)")
    change = check.add_mutually_exclusive_group()
    change.add_argument("--staged", action="store_true", help="check what the staged change adds")
    change.add_argument("--since", metavar="REVISION", help="check what was added since then")
    check.add_argument("--summary", action="store_true", help="count the problems of each check")
    args = parser.parse_args()
    return cli.run(parser.prog, lambda: run(args))
