"""A test of the hooks as a project gets them: pre-commit installs them from this repository
into an environment of their own, and git runs them on a commit. It takes the packages the
hooks need from the network, or from the cache of pip."""

import shutil
import sys
from pathlib import Path

import pytest
from conftest import ROOT, Work, blocks

# Both hooks have the grammar that only one of them needs, so that they share an environment.
CONFIG = """\
default_install_hook_types: [pre-commit, commit-msg]
repos:
  - repo: {repo}
    rev: {rev}
    hooks:
      - id: kernel-commit-msg
        additional_dependencies: [tree-sitter-go==0.25.0]
      - id: kernel-code-style
        additional_dependencies: [tree-sitter-go==0.25.0]
"""
CODE = "def read_file(path):\n    return path.read_text()\n"
MESSAGE = "parser: read a file\n\nIt was read by hand before.\n"


@pytest.fixture
def hooks(tmp_path: Path, env: dict[str, str]) -> Work:
    """The hooks as they are now, committed or not, in a repository pre-commit can clone."""
    made = Work(tmp_path / "hooks", env)
    shutil.copytree(ROOT / "src", made.folder / "src", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "README.md", "LICENSE", ".pre-commit-hooks.yaml"):
        shutil.copy(ROOT / name, made.folder)
    made.git("init", "--quiet")
    made.git("add", ".")
    made.git("commit", "--quiet", "-m", "hooks: copy them")
    return made


@pytest.fixture
def work(tmp_path: Path, env: dict[str, str], hooks: Work) -> Work:
    """A new repository in which a person has installed the hooks and added a language, as the
    README says."""
    made = Work(tmp_path / "work", env | {"PRE_COMMIT_HOME": str(tmp_path / "home")})
    rev = hooks.git("rev-parse", "HEAD").strip()
    made.write(".pre-commit-config.yaml", CONFIG.format(repo=hooks.folder.as_uri(), rev=rev))
    made.write("pyproject.toml", blocks("toml")[1])
    made.git("init", "--quiet")
    made.git("add", ".")
    installed = made.run(sys.executable, "-m", "pre_commit", "install", "--install-hooks")
    assert installed.returncode == 0, installed.stdout + installed.stderr
    return made


def test_pre_commit_installs_the_hooks_and_git_runs_them(work: Work) -> None:
    work.stage("src/parser.py", CODE.replace("read_file", "readFile"))
    work.stage("src/parser.go", "package parser\n\n// It isnt read by hand.\n")
    said = work.refused("commit", "-m", MESSAGE)
    print(*said, sep="\n")
    assert [line.split("; ")[0] for line in said if line.startswith("src/")] == [
        'src/parser.go:3: contraction: "isnt" has no apostrophe',
        'src/parser.py:1: mixed-case: "readFile" is in mixed case',
    ]

    # `git commit -a` keeps what it stages in an index of its own.
    work.write("src/parser.py", CODE)
    work.write("src/parser.go", "package parser\n")
    said = work.refused("commit", "-a", "-m", "Implemented step 3 of PLAN.md.")
    print(*said, sep="\n")
    assert [line.split(": ")[1] for line in said if line[1:3] == ": "] == [
        "plan-step",
        "subject-imperative",
        "subject-period",
        "subject-prefix",
        "untracked-file",
        "body-missing",
    ]

    accepted = work.run("git", "commit", "-a", "-m", MESSAGE)
    print(accepted.stderr)
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr
    assert work.message() == MESSAGE
