"""What the checks ask the repository: the change a commit makes, and the files git tracks.

pygit2 reads it, so no git process is started.
"""

import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import pygit2
from pygit2.enums import RepositoryOpenFlag, RevSpecFlag, SortMode

from kernel_style_hooks.cli import UsageError
from kernel_style_hooks.settings import Settings

# The tree that holds nothing, which every repository can read.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# A part of the tree covers a change when it holds this share of the changed lines.
SHARE = 0.6


def open_repository() -> pygit2.Repository:
    """The repository the command is run in, found as git tells its hooks to find it: `git
    commit -a` keeps the change in an index of its own, which only GIT_INDEX_FILE names."""
    try:
        return pygit2.Repository(os.environ.get("GIT_DIR", "."), RepositoryOpenFlag.FROM_ENV)
    except pygit2.GitError as error:
        raise UsageError(f"no git repository can be read here: {error}") from None


def root_of(repo: pygit2.Repository) -> Path:
    return Path(repo.workdir or os.environ.get("GIT_WORK_TREE", "."))


def find_commit(repo: pygit2.Repository, name: str) -> pygit2.Commit | None:
    """The commit an id or another revision names; None when there is none."""
    try:
        return repo.revparse_single(name).peel(pygit2.Commit)
    except (KeyError, ValueError, pygit2.GitError):
        return None


def commit_named(repo: pygit2.Repository, name: str) -> pygit2.Commit:
    """The commit a revision names, where there has to be one."""
    commit = find_commit(repo, name)
    if commit is None:
        raise UsageError(f'git knows no commit "{name}"')
    return commit


def commits_in(repo: pygit2.Repository, revisions: str) -> Iterator[pygit2.Commit]:
    """The commit `revisions` names, or each one of the range A..B, newest first."""
    try:
        spec = repo.revparse(revisions)
    except (KeyError, ValueError, pygit2.GitError):
        raise UsageError(f'git knows no revision "{revisions}"') from None
    if spec.flags & RevSpecFlag.MERGE_BASE:
        raise UsageError(f'"{revisions}" has three dots; give the range as A..B')
    if spec.to_object is None:
        yield spec.from_object.peel(pygit2.Commit)
        return
    walker = repo.walk(spec.to_object.id, SortMode.TOPOLOGICAL)
    walker.hide(spec.from_object.id)
    yield from walker


def staged(repo: pygit2.Repository) -> pygit2.Diff:
    """What is staged, against the last commit."""
    before = repo[EMPTY_TREE] if repo.head_is_unborn else repo.head.peel(pygit2.Tree)
    return repo.index.diff_to_tree(before)


def stem(name: str) -> str:
    """A file's name without its extensions: "lexer" for lexer.test.py, ".gitignore" as it is."""
    return name[:1] + name[1:].partition(".")[0]


@dataclass(frozen=True)
class Edit:
    """What a change does to one file: the text before, None where there was no such file, the
    text after, and the lines it adds."""

    before: bytes | None
    after: bytes
    added: set[int]


class Change:
    """The change a message describes: that of a commit, or what is staged. What it holds is
    read when it is first asked for, which most messages never need."""

    def __init__(
        self, repo: pygit2.Repository, settings: Settings, commit: pygit2.Commit | None
    ) -> None:
        self.repo = repo
        self.settings = settings
        self.commit = commit

    @cached_property
    def lines(self) -> dict[str, int]:
        """How many lines are added and removed in each path; one in a file that has none."""
        commit = self.commit
        if commit is None:
            diff = staged(self.repo)
            if len(diff) or self.repo.head_is_unborn:
                return count_lines(diff)
            commit = self.repo.head.peel(pygit2.Commit)  # `git commit --amend` of a message
        before = commit.parents[0].tree if commit.parents else self.repo[EMPTY_TREE]
        return count_lines(before.peel(pygit2.Tree).diff_to_tree(commit.tree))

    @cached_property
    def files(self) -> set[str]:
        """The files git tracks after the change, and those the change takes away."""
        index = self.repo.index
        if self.commit is not None:
            index = pygit2.Index()
            index.read_tree(self.commit.tree)
        return {str(entry.path) for entry in index} | set(self.lines)

    def tracks(self, name: str) -> bool:
        """Whether git tracks a file of this name, or of a path that ends like it."""
        end = "/" + re.sub(r"^(?:\.{0,2}/)+", "", name.lower())
        return any(f"/{path.lower()}".endswith(end) for path in self.files)

    def has_part(self, name: str) -> bool:
        """Whether a file or a folder of the tree has this name."""
        return any(name == stem(part) for path in self.files for part in path.split("/"))

    @cached_property
    def inside(self) -> dict[str, set[str]]:
        """The names of what is in each folder."""
        found = defaultdict(set)
        for path in self.files:
            folder = ""
            for part in path.split("/"):
                found[folder].add(part)
                folder += part + "/"
        return found

    def place(self, path: str) -> tuple[tuple[str, ...], bool]:
        """The part of the tree a path is in, from the top down, and whether it is minor. A
        folder that is alone in the one above it says nothing, and neither does one that is
        named like the project."""
        for rule in self.settings.prefixes:
            if found := rule.match.fullmatch(path):
                return tuple(rule.prefix.format(**found.groupdict()).split("/")), rule.minor
        *folders, name = path.split("/")
        silent = {*self.settings.silent, root_of(self.repo).resolve().name.replace("-", "_")}
        parts, above = [], ""
        for folder in folders:
            if folder not in silent and len(self.inside[above]) > 1:
                parts.append(folder)
            above += folder + "/"
        if stem(name) not in silent and stem(name) not in parts[-1:]:
            parts.append(stem(name))
        if not parts:  # an __init__.py is named by its package
            telling = [each for each in folders if each not in self.settings.silent]
            parts = telling[-1:] or [stem(name)]
        return tuple(parts), False

    @cached_property
    def prefix(self) -> str:
        """The deepest part of the tree that holds most of the changed lines, by its last two
        names; "" for a change of nothing."""
        places = {path: self.place(path) for path in self.lines}
        counted = [path for path, (_, minor) in places.items() if not minor] or [*places]
        held: Counter[tuple[str, ...]] = Counter()
        for path in counted:
            parts, _ = places[path]
            for depth in range(len(parts)):
                held[parts[: depth + 1]] += max(self.lines[path], 1)
        if not held:
            return ""
        whole = sum(count for parts, count in held.items() if len(parts) == 1)
        covering = [parts for parts, count in held.items() if count >= SHARE * whole]
        top = [parts for parts in held if len(parts) == 1]
        best = max(covering or top, key=lambda parts: (len(parts), held[parts]))
        return "/".join(best[-2:])


def count_lines(diff: pygit2.Diff) -> dict[str, int]:
    """The lines a diff adds and removes in each path. A file that moves is one path removed
    and one added."""
    lines: dict[str, int] = {}
    for delta, patch in zip(diff.deltas, diff, strict=True):
        counted = patch is not None and not patch.delta.is_binary
        lines[delta.new_file.path] = sum(patch.line_stats[1:]) if counted else 1
    return lines
