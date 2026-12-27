"""Tests of the settings: how a project changes them, and what it is told when it errs."""

from pathlib import Path

import pytest

from kernel_style_hooks.settings import SettingsError, built_in, load

TABLE = "[tool.kernel-style-hooks]\n"


def test_the_defaults_are_right_by_themselves(tmp_path: Path) -> None:
    settings = load(tmp_path)
    assert (settings.subject_length, settings.body_width) == (75, 75)
    assert [rule.name for rule in settings.rules] == [rule["name"] for rule in built_in()["rules"]]


@pytest.mark.parametrize(("name", "above"), [("pyproject.toml", TABLE), (".kernel-style.toml", "")])
def test_a_project_replaces_values_and_adds_to_lists(tmp_path: Path, name: str, above: str) -> None:
    own = 'subject-length = 60\nverbs = ["frobnicate"]\ndisable = ["body-missing"]\n'
    (tmp_path / name).write_text(above + own)
    settings = load(tmp_path)
    assert (settings.subject_length, settings.body_width) == (60, 75)
    assert settings.verbs == ["frobnicate", *built_in()["verbs"]]
    assert settings.disable == ["body-missing"]


def test_a_rule_replaces_the_one_it_is_named_like(tmp_path: Path) -> None:
    rule = '[[rules]]\nname = "plan-step"\nin = ["message"]\nreason = "no"\npatterns = ["a step"]\n'
    (tmp_path / ".kernel-style.toml").write_text(rule)
    found = [rule for rule in load(tmp_path).rules if rule.name == "plan-step"]
    assert [rule.reason for rule in found] == ["no"]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("subject-lenght = 60", 'unknown key "subject-lenght"; did you mean "subject-length"?'),
        ('subject-length = "60"', "subject-length: Input should be a valid integer, not '60'"),
        ("subject-length = true", "subject-length: Input should be a valid integer, not True"),
        ('verbs = "add"', "verbs: Input should be a valid list, not 'add'"),
        ('verbs = ["add", 3]', "verbs: entry 2: Input should be a valid string, not 3"),
        ('summary-case = "Upper"', "Input should be 'lower', 'upper' or 'any', not 'Upper'"),
        (
            'disable = ["subject-perod"]',
            'there is no check "subject-perod"; did you mean "subject-period"?',
        ),
        ('exempt = { nothing = ["*"] }', 'there is no check "nothing"'),
        ('languages.go = { file = ["*.go"] }', 'go: unknown key "file"; did you mean "files"?'),
        ('languages.go = { files = ["*.go"], query = "" }', "go: grammar: Field required"),
        ('languages.python = { grammar = "os:getcwd" }', "grammar: String should match pattern"),
        ('languages.python = { disable = ["mixed-cas"] }', 'did you mean "mixed-case"?'),
        ('prefixes = [{ match = "a(", prefix = "a" }]', "valid regular expression"),
        ('prefixes = [{ match = "a", prefix = "{b}" }]', "match has no group for 'b'"),
        ("subject-length = ", "Invalid value"),
    ],
)
def test_wrong_settings_are_named_in_one_line(tmp_path: Path, text: str, said: str) -> None:
    for name, above in (("pyproject.toml", TABLE), (".kernel-style.toml", "")):
        (tmp_path / name).write_text(above + text)
        with pytest.raises(SettingsError) as error:
            load(tmp_path)
        assert str(error.value).startswith(name) and said in str(error.value)
        assert "\n" not in str(error.value)
        (tmp_path / name).unlink()


def test_the_settings_are_kept_in_one_place(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(TABLE)
    (tmp_path / ".kernel-style.toml").write_text("")
    with pytest.raises(SettingsError, match="keep one"):
        load(tmp_path)
