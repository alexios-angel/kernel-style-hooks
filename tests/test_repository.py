"""Tests of the prefix a change should have, by the part of the tree it is in."""

from pathlib import Path

import pytest
from conftest import Project

from kernel_style_hooks import settings
from kernel_style_hooks.repository import Change


def prefix(project: Project) -> str:
    return Change(project.repo, settings.load(project.folder), None).prefix


@pytest.mark.parametrize(
    ("paths", "said"),
    [
        (["src/project/parser.py"], "parser"),
        (["src/project/parser/lexer.py"], "parser/lexer"),
        (["src/project/parser/lexer.py", "src/project/parser/tree.py"], "parser"),
        (["src/project/parser/__init__.py"], "parser"),
        (["src/project/__init__.py"], "project"),
        (["drivers/net/phy/marvell.c"], "phy/marvell"),
        (["src/project/parser.py", "tests/test_parser.py", "CHANGELOG.md", "uv.lock"], "parser"),
        (["src/project/parser.py", ".pre-commit-config.yaml"], "parser"),
        (["tests/test_parser.py"], "tests"),
        (["src/project/parser.test.ts"], "tests"),
        (["src/org/example/Lexer.java"], "Lexer"),
        (["crates/lexer/Cargo.toml", "crates/lexer/src/lib.rs"], "lexer"),
        (["drivers/net/phy/Makefile"], "net/phy"),
        (["pom.xml"], "build"),
        (["docs/format.md"], "docs"),
        (["README.md"], "README"),
        (["pyproject.toml", "uv.lock"], "build"),
        (["uv.lock"], "build"),
        ([".github/workflows/ci.yml"], "ci"),
        ([".gitignore"], "gitignore"),
        ([".pre-commit-config.yaml"], "pre-commit"),
    ],
)
def test_the_prefix_is_the_part_of_the_tree(tmp_path: Path, paths: list[str], said: str) -> None:
    project = Project(tmp_path / "project")
    for path in (
        "src/project/cli.py",
        "drivers/net/phy/core.c",
        "drivers/gpu.c",
        "drivers/net/a.c",
    ):
        project.stage(path, "x = 1\n")
    project.commit("add them")
    for path in paths:
        project.stage(path, "# a line\n" * 3)
    assert prefix(project) == said


def test_the_part_with_most_of_the_lines_gives_the_prefix(project: Project) -> None:
    project.stage("src/project/cli.py", "x = 2\n" * 9)
    project.stage("src/project/parser.py", "x = 2\n" * 5)
    assert prefix(project) == "cli"


def test_a_change_with_nothing_staged_is_the_one_that_is_amended(project: Project) -> None:
    project.commit("change the parser")
    assert prefix(project) == "parser"


def test_a_file_that_is_taken_away_gives_the_prefix_too(project: Project) -> None:
    project.commit("change the parser")
    project.remove("src/project/cli.py")
    assert prefix(project) == "cli"


def test_a_binary_file_counts_as_a_line(tmp_path: Path) -> None:
    project = Project(tmp_path)
    project.stage("logo.png", "\x00\x01")
    assert prefix(project) == "logo"
