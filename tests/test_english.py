"""Tests of how English with code in it is read."""

import pytest

from kernel_style_hooks import settings
from kernel_style_hooks.english import English, is_code


@pytest.fixture(scope="module")
def english(tmp_path_factory: pytest.TempPathFactory) -> English:
    """The model as the defaults teach it."""
    own = settings.load(tmp_path_factory.mktemp("empty"))
    return English(own.verbs, own.names, own.code_words, own.file_extensions)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Run `git commit -v`; then read (`x.py`) once.", ["`git commit -v`", "`x.py`"]),
        ("Call free_memory() for os.path and toString.", ["free_memory()", "os.path", "toString"]),
        (
            "With -j N, read docs/plan.md and /proc/meminfo.",
            ["-j N", "docs/plan.md", "/proc/meminfo"],
        ),
        ("This and/or that, e.g. the end.", []),
    ],
)
def test_code_is_read_as_one_name(english: English, text: str, code: list[str]) -> None:
    assert [token.text for token in english(text) if is_code(token)] == code


@pytest.mark.parametrize(
    ("summary", "imperative"),
    [
        ("adds a flag", "add a flag"),
        ("Added a flag and removed the old one", "add a flag and remove the old one"),
        ("adding a flag", "add a flag"),
        ("refactored the lexer", "refactor the lexer"),
        ("unmapped the pages", "unmap the pages"),
        ("re-added the flag", "re-add the flag"),
        ("now reads the file", "read the file"),
        ("always closes the file", "always close the file"),
        ("does not free the buffer twice", "do not free the buffer twice"),
        ("caching.py now reads the file", None),
        ("support for a flag", None),
        ("handling of empty files", None),
        ("changes to the lexer", None),
        ("failing test", None),
        ("new flag for the lexer", None),
        ("the lexer reads the file", None),
        ("typo in the documentation", None),
    ],
)
def test_a_summary_is_put_in_the_imperative(
    english: English, summary: str, imperative: str | None
) -> None:
    verb = english.leading_verb(summary)
    assert (None if verb is None else english.in_imperative(verb)) == imperative
    assert verb is None or not english.is_imperative(verb)


@pytest.mark.parametrize(
    "summary",
    [
        "add a flag",
        "Document the flag",
        "read the file once",
        "set the limit",
        "bound the loop",
        "re-enable the check",
        "do not read past the end",
        "don't read past the end",
        "correctly count the lines",
        "forward the signal",
        "back off when the server is busy",
        "support empty files",
        "refactor the lexer",
        "fix OF node leaks",
    ],
)
def test_these_summaries_are_in_the_imperative(english: English, summary: str) -> None:
    verb = english.leading_verb(summary)
    assert verb is not None and english.is_imperative(verb)


def test_a_long_summary_is_cut_by_whole_phrases(english: English) -> None:
    summary = "read the file again (it may have grown) when the first try finds it empty"
    assert english.fit(summary, 60) == (
        "read the file again when the first try finds it empty",
        ["(it may have grown)"],
    )
    assert english.fit(summary, 40)[0] == "read the file again"
    assert english.fit("add", 1) == ("add", [])
