"""Tests that the README tells the truth: its example, its settings and its tables."""

import re
import tomllib
from pathlib import Path

from conftest import Project

from kernel_style_hooks import settings
from kernel_style_hooks.checks import Linter
from kernel_style_hooks.message import clean

ROOT = Path(__file__).parents[1]
README = ROOT.joinpath("README.md").read_text("utf-8")


def blocks(language: str) -> list[str]:
    """The blocks of code in the README that are marked with a language."""
    return re.findall(rf"^```{language}\n(.*?)^```$", README, re.DOTALL | re.MULTILINE)


def test_the_example_is_what_the_hook_says(linter: Linter, project: Project) -> None:
    project.stage("src/project/parser.py", "x = 1\n")
    project.stage("src/project/download.py", "x = 1\n")
    before, said, after = blocks("text")[:3]
    assert "\n".join(linter.problems(linter.take_apart(clean(before)))) + "\n" == said
    assert linter.problems(linter.take_apart(clean(after))) == []


def test_the_example_of_the_settings_is_right(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(blocks("toml")[0])
    changed = settings.load(tmp_path)
    assert (changed.subject_length, changed.rules[0].name) == (60, "lead-in")


def test_every_check_and_every_setting_has_a_row() -> None:
    first = " ".join(re.findall(r"^\| (`.*?`) \|", README, re.MULTILINE))
    named = re.findall(r"`([a-z-]+)`", first)
    rules = [rule["name"] for rule in settings.built_in()["rules"]]
    known = [*settings.MESSAGE_CHECKS, *settings.CODE_CHECKS, *rules, *settings.built_in()]
    assert set(named) == set(known)


def test_the_actions_are_those_that_this_repository_uses() -> None:
    used = re.findall(r"uses: (.+)", README)
    own = ROOT.joinpath(".github/workflows/ci.yml").read_text("utf-8")
    assert used and all(re.search(r"@[0-9a-f]{40} # v", each) and each in own for each in used)


def test_the_documents_name_this_version() -> None:
    version = tomllib.loads(ROOT.joinpath("pyproject.toml").read_text())["project"]["version"]
    assert set(re.findall(r"(?:rev: |@)v([\d.]+)", README)) == {version}
    assert f"\n## {version} - " in ROOT.joinpath("CHANGELOG.md").read_text()
