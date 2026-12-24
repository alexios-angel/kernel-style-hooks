"""What the tests share: one model of English, and repositories made for a test."""

import os
from pathlib import Path

import pygit2
import pytest

from kernel_style_hooks import settings
from kernel_style_hooks.checks import Linter


class Project:
    """A repository made for a test."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.repo = pygit2.init_repository(str(folder), initial_head="main")

    def stage(self, path: str, text: str) -> None:
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode())
        self.repo.index.add(path)
        self.repo.index.write()

    def remove(self, path: str) -> None:
        (self.folder / path).unlink()
        self.repo.index.remove(path)
        self.repo.index.write()

    def commit(self, message: str) -> pygit2.Commit:
        """Commit what is staged, with any message."""
        who = pygit2.Signature("Test", "test@example.com")
        parents = [] if self.repo.head_is_unborn else [self.repo.head.target]
        tree = self.repo.index.write_tree()
        made = self.repo.create_commit("HEAD", who, who, message, tree, parents)
        return self.repo[made].peel(pygit2.Commit)


@pytest.fixture(autouse=True)
def no_git_around(monkeypatch: pytest.MonkeyPatch) -> None:
    """Forget what git and pre-commit tell their hooks, for tests that are run by one."""
    for name in os.environ:
        if name.startswith(("GIT_", "PRE_COMMIT_")) and name != "PRE_COMMIT_HOME":
            monkeypatch.delenv(name)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    """A repository with a parser, one commit, and a change to the parser staged."""
    made = Project(tmp_path / "project")
    made.stage("src/project/parser.py", "x = 1\n")
    made.stage("src/project/cli.py", "x = 1\n")
    made.stage("docs/format.md", "The format.\n")
    made.commit("parser: read a file\n\nIt was read by hand before.\n")
    made.stage("src/project/parser.py", "x = 2\n")
    return made


@pytest.fixture(scope="session")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> Linter:
    """The checks of the defaults, with the model they need, which takes a second to load."""
    folder = tmp_path_factory.mktemp("empty")
    return Linter(pygit2.init_repository(str(folder)), settings.load(folder))


@pytest.fixture
def linter(loaded: Linter, project: Project) -> Linter:
    """The checks of the defaults, for the test's own repository."""
    loaded.repo = project.repo
    return loaded
