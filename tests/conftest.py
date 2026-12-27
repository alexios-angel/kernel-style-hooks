"""What the tests share: one model of English, and repositories made for a test."""

import os
import re
import subprocess
from pathlib import Path

import pygit2
import pytest

from kernel_style_hooks import settings
from kernel_style_hooks.checks import Linter

ROOT = Path(__file__).parents[1]
README = ROOT.joinpath("README.md").read_text("utf-8")


def blocks(language: str) -> list[str]:
    """The blocks of code in the README that are marked with a language."""
    return re.findall(rf"^```{language}\n(.*?)^```$", README, re.DOTALL | re.MULTILINE)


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


class Work:
    """A folder in which git itself is run, with its hooks, which libgit2 does not run."""

    def __init__(self, folder: Path, env: dict[str, str]) -> None:
        folder.mkdir(exist_ok=True)
        self.folder = folder
        self.env = env

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            args, cwd=self.folder, env=self.env, capture_output=True, encoding="utf-8", check=False
        )

    def git(self, *args: str) -> str:
        """What git prints, where it has to succeed."""
        done = self.run("git", *args)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    def write(self, path: str, text: str) -> None:
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode())

    def stage(self, path: str, text: str) -> None:
        self.write(path, text)
        self.git("add", path)

    def refused(self, *args: str) -> list[str]:
        """What the hook says when git is refused a commit, without what git itself remarks."""
        before = self.run("git", "rev-parse", "HEAD").stdout
        done = self.run("git", *args)
        assert done.returncode == 1, done.stdout + done.stderr
        assert self.run("git", "rev-parse", "HEAD").stdout == before
        lines = (done.stdout + done.stderr).splitlines()
        return [line for line in lines if not line.startswith(("warning: ", "hint:"))]

    def edit(self, draft: str) -> None:
        """Let git's editor put this draft in the file of the next message."""
        file = self.folder.parent / "draft"
        file.write_bytes(draft.encode())
        self.env["DRAFT"] = file.as_posix()

    def message(self) -> str:
        return self.git("log", "-1", "--format=%B").rstrip("\n") + "\n"


@pytest.fixture(autouse=True)
def no_git_around(monkeypatch: pytest.MonkeyPatch) -> None:
    """Forget what git and pre-commit tell their hooks, for tests that are run by one."""
    for name in os.environ:
        if name.startswith(("GIT_", "PRE_COMMIT_")) and name != "PRE_COMMIT_HOME":
            monkeypatch.delenv(name)


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    """The environment of a person who has told git a name, and nothing else."""
    (tmp_path / "config").write_text("[user]\nname = Test\nemail = test@example.com\n")
    own = {"GIT_CONFIG_GLOBAL": str(tmp_path / "config"), "GIT_CONFIG_NOSYSTEM": "1"}
    return {**os.environ, **own}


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
