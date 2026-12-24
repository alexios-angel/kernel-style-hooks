"""The settings: the defaults in defaults.toml, and what a project changes of them.

A project keeps its own in one place at the root of its repository: the table
[tool.kernel-style-hooks] of pyproject.toml, or a file .kernel-style.toml. Whatever is wrong
with them is a `SettingsError`, which says in one line where it is.
"""

import difflib
import re
import tomllib
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from kernel_style_hooks.cli import UsageError

TABLE = "kernel-style-hooks"
# The checks that are written in code. The others are the rules of defaults.toml.
MESSAGE_CHECKS = (
    "empty-message",
    "subject-prefix",
    "subject-imperative",
    "subject-case",
    "subject-length",
    "subject-period",
    "blank-line",
    "body-missing",
    "body-width",
    "commit-citation",
    "unfolded-fixup",
)
CODE_CHECKS = (
    "long-function",
    "deep-indentation",
    "many-locals",
    "chained-assignment",
    "mixed-case",
    "unreadable",
)

# A pattern of what prose may not say: a text read word by word, or one for spaCy's Matcher.
Pattern = str | list[dict[str, Any]]


class SettingsError(UsageError):
    """What is wrong with a project's settings, in one line."""


class Table(BaseModel):
    """A table of the settings. Its keys are written with dashes, as TOML's mostly are."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        alias_generator=lambda name: name.rstrip("_").replace("_", "-"),
    )


class Prefix(Table):
    """The part of the tree that the paths `match` fits are in."""

    match: re.Pattern[str]
    prefix: str
    minor: bool = False

    @model_validator(mode="after")
    def names_its_groups(self) -> Self:
        try:
            self.prefix.format(**dict.fromkeys(self.match.groupindex, ""))
        except (KeyError, IndexError, ValueError) as error:
            raise ValueError(f"match has no group for {error} of the prefix") from None
        return self


class Rule(Table):
    """What prose may not say, and why."""

    name: str
    in_: list[Literal["message", "comment", "docstring", "string", "name"]]
    reason: str
    patterns: list[Pattern]
    unless: list[Pattern] = []
    untracked: bool = False
    numbered: bool = False


class Settings(Table):
    """Every setting; defaults.toml says what each is for."""

    disable: list[str]
    exempt: dict[str, list[str]]
    subject_length: int
    body_width: int
    summary_case: Literal["lower", "upper", "any"]
    trailers: list[str]
    function_lines: int
    function_levels: int
    function_locals: int
    exclude: list[str]
    allowed_names: list[str]
    verbs: list[str]
    names: list[str]
    code_words: list[str]
    file_extensions: list[str]
    silent: list[str]
    kinds: list[str]
    prefixes: list[Prefix]
    rules: list[Rule]

    @model_validator(mode="after")
    def names_known_checks(self) -> Self:
        known = [*MESSAGE_CHECKS, *CODE_CHECKS, *(rule.name for rule in self.rules)]
        for name in [*self.disable, *self.exempt]:
            if name not in known:
                raise ValueError(f'there is no check "{name}"{instead(name, known)}')
        return self


def instead(wrong: str, known: list[str]) -> str:
    """What was probably meant by a word that is not one of those known."""
    close = difflib.get_close_matches(wrong, known, 1)
    return f'; did you mean "{close[0]}"?' if close else ""


def built_in() -> dict[str, Any]:
    return tomllib.loads(files("kernel_style_hooks").joinpath("defaults.toml").read_text("utf-8"))


def read_table(path: Path) -> dict[str, Any]:
    """A TOML file's table; empty when there is no such file."""
    try:
        return tomllib.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return {}
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as error:
        raise SettingsError(f"{path.name}: {error}") from None


def merged(default: dict[str, Any], own: dict[str, Any]) -> dict[str, Any]:
    """The defaults with a project's own settings: one value replaces the other, and a list
    adds to it. A rule replaces the built-in one it has the name of."""
    whole = default | own
    for key, value in own.items():
        if isinstance(value, list) and isinstance(default.get(key), list):
            whole[key] = value + default[key]
    if isinstance(own.get("rules"), list):
        taken = [rule.get("name") for rule in own["rules"] if isinstance(rule, dict)]
        kept = [rule for rule in default["rules"] if rule["name"] not in taken]
        whole["rules"] = own["rules"] + kept
    return whole


def explained(error: ValidationError) -> str:
    """The first thing pydantic found wrong with a project's settings, in one line."""
    first = error.errors()[0]
    # Deeper than four steps are only the names pydantic gives the members of a union.
    where = [f"entry {at + 1}" if isinstance(at, int) else str(at) for at in first["loc"][:4]]
    if first["type"] == "extra_forbidden":
        table = {"rules": Rule, "prefixes": Prefix}.get(where[0], Settings)
        known = [field.alias or name for name, field in table.model_fields.items()]
        where[-1] = f'unknown key "{where[-1]}"{instead(where[-1], known)}'
        return ": ".join(where)
    said = first["msg"].removeprefix("Value error, ")
    given = f", not {first['input']!r}" if isinstance(first["input"], str | int | float) else ""
    return ": ".join([*where, said + given])


def load(root: Path) -> Settings:
    """The settings of the repository whose root is given."""
    tools = read_table(root / "pyproject.toml").get("tool")
    project = tools.get(TABLE) if isinstance(tools, dict) else None
    alone = root / ".kernel-style.toml"
    if project is not None and alone.exists():
        raise SettingsError(f"both {alone.name} and [tool.{TABLE}] of pyproject.toml; keep one")
    own = read_table(alone) if project is None else project
    source = alone.name if project is None else f"pyproject.toml: [tool.{TABLE}]"
    if not isinstance(own, dict):
        raise SettingsError(f"{source}: this is a table, not one value")
    try:
        return Settings.model_validate(merged(built_in(), own))
    except ValidationError as error:
        raise SettingsError(f"{source}: {explained(error)}") from None
