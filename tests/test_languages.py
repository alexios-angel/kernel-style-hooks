"""Tests of how code is read: what is measured of a function in each language, and how a project
adds a language or changes one."""

from pathlib import Path
from textwrap import dedent, indent

import pytest

from kernel_style_hooks import settings
from kernel_style_hooks.languages import Languages, Module

NOWHERE = Path("/nowhere")
# A program in each language, and what is measured of its functions: the line each begins on, its
# lines, its levels and its local variables.
PYTHON = """\
@decorated
def read(a, b, *rest, key=None):
    total = 0
    squares = [x * x for x in rest]
    def helper():
        return total
    for index, value in enumerate(squares):
        if index:
            total += value
        elif a:
            total += 1
        else:
            match index:
                case 3:
                    total -= 1
    _, a = helper(), 1
    return helper

class Parser:
    def nest(self, x):
        self.count = 0
        for y in x:
            if y:
                while y:
                    y -= 1
                    def inner():
                        if y:
                            return 1
"""
PROGRAMS = [
    (
        "m.py",
        PYTHON,
        {
            "read": (2, 16, 4, 5),
            "read.helper": (5, 2, 1, 0),
            "Parser.nest": (20, 9, 4, 2),
            "Parser.nest.inner": (26, 3, 2, 0),
        },
    ),
]
# The statements that have a block, each with {} for the one in question. A block before that is
# on one line with its statement, and so is no level.
IN_PYTHON = [
    "if a:{}",
    "if a: pass\nelif a:{}",
    "if a: pass\nelse:{}",
    "for b in a:{}",
    "while a:{}",
    "with a:{}",
    "try:{}\nfinally: pass",
    "try: pass\nexcept:{}",
    "try: pass\nfinally:{}",
    "match a:\n    case b:{}",
]
BLOCKS = [
    ("m.py", "def f(a):\n%s\n", f"\n{' ' * 12}pass", IN_PYTHON),
]
# Every way a language has to say something, to define a name and to bind one. Its texts are the
# numbers up to four, in their order; the names that are defined, those that each function binds,
# and the lines with two assignments follow.
WAYS = [
    (
        "m.py",
        """\
        type Word = int  # one
        class Parser:
            def f(plain, typed: int, normal=1, both: int = 2, *rest, **more):
                # two
                global shared
                nonlocal outer
                shared = outer = 1
                import package.module, c as second
                from package import third, d as fourth
                self.text = other.name = "three"
                total += "four"
                (walrus := 1)
                for each in rest: pass
                for left, right in rest: pass
                (first, last) = 1, 2
                [low, high] = 1, 2
                head, *tail = rest
                with a as opened, b as (reader, writer): pass
                key = [inside for inside, beside in rest if any(one for one in inside)]
                key = lambda *words, place: words
                def inner(): pass
                class Inner: pass
        """,
        "Word Parser f plain typed normal both rest more shared outer text total walrus each left"
        " right first last low high head tail opened reader writer key inside beside one key"
        " words place inner Inner",
        {
            "Parser.f": "package second third fourth total walrus each left right first last low"
            " high head tail opened reader writer key inner Inner",
            "Parser.f.inner": "",
        },
        [7, 10],
    ),
]


def read(path: str, source: str | bytes, folder: Path = NOWHERE) -> Module | None:
    """A file as it is read with the settings in a folder."""
    text = source.encode() if isinstance(source, str) else source
    return Languages(settings.load(folder)).read(path, text)


def measures(path: str, source: str) -> dict[str, tuple[int, int, int, int]]:
    module = read(path, source)
    assert module is not None
    return {
        each.name: (each.line, each.lines, each.levels, each.locals) for each in module.functions
    }


@pytest.mark.parametrize(("path", "source", "said"), PROGRAMS)
def test_the_functions_of_each_language_are_measured(path: str, source: str, said: dict) -> None:
    assert measures(path, source) == said


@pytest.mark.parametrize(("path", "function", "block", "statements"), BLOCKS)
def test_each_block_is_a_level(path: str, function: str, block: str, statements: list[str]) -> None:
    levels = {}
    for each in statements:
        source = function % indent(each, "    ").replace("{}", block)
        ((_, _, levels[each], _),) = measures(path, source).values()
    assert levels == dict.fromkeys(statements, 2)


@pytest.mark.parametrize(("path", "source", "names", "bound", "chained"), WAYS)
def test_each_way_to_say_or_name_something_is_known(
    path: str, source: str, names: str, bound: dict[str, str], chained: list[int]
) -> None:
    module = read(path, dedent(source))
    assert module is not None and module.errors == []
    texts = sorted(module.prose, key=lambda each: each.line)
    assert [each.text.split()[0] for each in texts] == ["one", "two", "three", "four"]
    assert [name for name, _ in module.names] == names.split()
    assert {each.name: each.bound - each.given for each in module.functions} == {
        name: set(own.split()) for name, own in bound.items()
    }
    assert module.chained == chained


@pytest.mark.parametrize("table", [PROGRAMS, BLOCKS, WAYS])
def test_every_language_that_is_built_in_is_tested(table: list[tuple]) -> None:
    known = settings.load(NOWHERE)
    tested = [name for path, *_ in table for name in known.languages_of(path, bytes)]
    assert set(tested) == known.languages.keys()


def test_the_texts_of_a_file_are_told_apart() -> None:
    source = '''\
        """What it is
        for."""
        # One thing,
        # said on two lines.

        name = "a b"  # why
        data = b"c d"
        "One" "more"
    '''
    module = read("m.py", dedent(source))
    assert module is not None
    assert sorted((each.line, each.kind, each.text) for each in module.prose) == [
        (1, "docstring", "What it is\nfor."),
        (3, "comment", "One thing,\nsaid on two lines."),
        (6, "comment", "why"),
        (6, "string", "a b"),
        (8, "docstring", "One"),
        (8, "docstring", "more"),
    ]


def test_a_script_is_in_the_language_of_its_interpreter() -> None:
    for first in (
        "#!/usr/bin/python3",
        "#! /usr/bin/env python",
        "#!/usr/bin/env -S python3.12 -I",
    ):
        module = read("tools/build", f"{first}\nx = 1\n")
        assert module is not None and module.names == [("x", 2)]
    for path, first in (("tools/build", "#!/bin/sh"), ("tools/build", ""), ("a.txt", "#!python")):
        assert read(path, f"{first}\nx = 1\n") is None


# The settings of a project


def test_a_project_changes_a_language(tmp_path: Path) -> None:
    (tmp_path / ".kernel-style.toml").write_text('[languages.python]\nfiles = ["*.tac"]\n')
    python = settings.load(tmp_path).languages["python"]
    before = settings.load(NOWHERE).languages["python"]
    assert python == before.model_copy(update={"files": ["*.tac", *before.files]})


@pytest.mark.parametrize(
    ("grammar", "query", "said"),
    [
        (
            "tree_sitter_nothing",
            "",
            "grammar: tree_sitter_nothing is not installed; add tree-sitter-nothing to these hooks",
        ),
        (
            "tree_sitter_go:nothing",
            "",
            "grammar: module 'tree_sitter_go' has no attribute 'nothing'",
        ),
        ("tree_sitter_go:__name__", "", "grammar: 'str' object is not callable"),
        ("tree_sitter_go:language", "(remark) @comment", "query: Invalid node type"),
        ("tree_sitter_go", "(comment) @coment", 'there is no "@coment"; did you mean "comment"?'),
    ],
)
def test_a_wrong_language_is_said_in_one_line(
    tmp_path: Path, grammar: str, query: str, said: str
) -> None:
    table = f'[languages.go]\nfiles = ["*.go"]\ngrammar = "{grammar}"\nquery = "{query}"\n'
    (tmp_path / ".kernel-style.toml").write_text(table)
    assert read("m.py", "x = 1\n", tmp_path) is not None  # it is loaded only for its own files
    with pytest.raises(settings.SettingsError) as error:
        read("m.go", "package m\n", tmp_path)
    assert str(error.value).startswith("languages: go: ") and said in str(error.value)
    assert "\n" not in str(error.value)
