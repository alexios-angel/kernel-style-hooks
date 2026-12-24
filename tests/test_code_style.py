"""Tests of the checks of Python code."""

from argparse import Namespace
from pathlib import Path
from textwrap import dedent

import pytest
from conftest import Project
from pygit2 import IndexEntry
from pygit2.enums import FileMode, ResetMode

from kernel_style_hooks import settings
from kernel_style_hooks.cli import UsageError
from kernel_style_hooks.code_style import MEASURES, Checker, Function, problems_in, read

PRINTS = "    print(0)\n"
DEEP = (
    "def deep(x):\n    for y in x:\n        if y:\n            while y:\n                y -= 1\n"
)


@pytest.fixture(scope="module")
def checker(tmp_path_factory: pytest.TempPathFactory) -> Checker:
    """The checks of the defaults, in a repository that holds one document."""
    project = Project(tmp_path_factory.mktemp("checked"))
    project.stage("docs/format.md", "The format.\n")
    return Checker(project.repo, settings.load(project.folder))


def found(checker: Checker, source: str) -> set[tuple[str, int]]:
    """The checks that find something in a module's source, each with the line it is on."""
    problems = checker.problems("m.py", dedent(source).encode())
    return {(problem.check, problem.line) for problem in problems}


def measures(source: str) -> dict[str, Function]:
    return {function.name: function for function in read(dedent(source).encode()).functions}


# Prose


@pytest.mark.parametrize(
    ("source", "check"),
    [
        ("# we dont read the rest\n", "contraction"),
        ('x = "it isnt there"\n', "contraction"),
        ('x = f"it isnt there: {1}"\n', "contraction"),
        ("# the slave side answers\n", "retired-term"),
        ('x = "a blacklist of names"\n', "retired-term"),
        ("whitelist = []\n", "retired-term"),
        ("black_list = []\n", "retired-term"),
        ("def add_slave2(): ...\n", "retired-term"),
        ("# vim: set ts=4 sw=4:\n", "modeline"),
        ("# -*- mode: python -*-\n", "modeline"),
        ("# PLAN.md says why\n", "untracked-file"),
        ("x = [  # as PLAN.md says\n]\n", "untracked-file"),
        ('"""Kept as it is (section 13)."""\n', "section-number"),
        ('"""It is `a`; the sketches section 17 makes (`b`)."""\n', "section-number"),
        ('"""Measured (`notes/PLAN.md`)."""\n', "untracked-file"),
        ("x = 1  # the user asked for one\n", "chat-leftover"),
    ],
)
def test_prose_out_of_the_style_is_found(checker: Checker, source: str, check: str) -> None:
    assert found(checker, source) == {(check, 1)}


@pytest.mark.parametrize(
    "source",
    [
        "# -*- coding: utf-8 -*-\n# The names of things.\n",
        "# the dont_care flag is kept\n",  # a name in a sentence is one word, of code
        "dont_care = 1\n",  # a name is held to the retired terms alone
        "# each part 32 bits wide\n",
        "# chapter 4 of the JVM specification\n",
        "# step 2 of the walk\n",
        "# the master copy\n",
        "# Items are kept in order.\n",
        "# See docs/format.md.\n",
        "# See https://example.com/PLAN.md.\n",
        'x = b"it isnt there"\n',
        'x = "read PLAN.md"\n',  # a program may well speak of files it does not have
        "from a import whitelist\n",  # named by its own module
        "other.whitelist = 1\n",
        "import os  # noqa: F401\n",
    ],
)
def test_prose_in_the_style_is_not_found(checker: Checker, source: str) -> None:
    assert found(checker, source) == set()


def test_a_problem_is_found_on_its_line(checker: Checker) -> None:
    source = '''
        def f():
            """Read it.

            It does not matter where, as
            PLAN.md says.
            """
            # One comment may go on
            # over lines: we dont mind.
            return "a"  "a whitelist"
    '''
    assert found(checker, source) == {
        ("untracked-file", 6),
        ("contraction", 9),
        ("retired-term", 10),
    }


# Functions


def test_levels_count_blocks_but_not_an_elif_or_the_cases_of_a_match() -> None:
    functions = measures("""
        def chain(x):
            if x:
                return 1
            elif x > 1:
                return 2
            else:
                match x:
                    case 3:
                        return 3

        def nest(x):
            for y in x:
                if y:
                    while y:
                        y -= 1
                        def inner():
                            if y:
                                if y:
                                    return 1
    """)
    assert {name: function.levels for name, function in functions.items()} == {
        "chain": 3,
        "nest": 4,
        "nest.inner": 3,
    }


def test_lines_and_locals_leave_out_parameters_and_comprehensions() -> None:
    function = measures("""
        @decorated
        def f(a, b, *rest, key=None):
            total = 0
            squares = [x * x for x in rest]
            def helper():
                return total
            for index, value in enumerate(squares):
                total += value
            _, a = helper(), 1
            return helper
    """)["f"]
    assert (function.line, function.lines, function.locals) == (3, 9, 5)


def test_a_function_past_a_limit_is_told_the_limit(checker: Checker) -> None:
    many = "".join(f"    x{at} = {at}\n" for at in range(11))
    source = (
        DEEP + "class C:\n    def long(self):\n" + f"    {PRINTS}" * 48 + "def full():\n" + many
    )
    said = [str(problem) for problem in sorted(checker.problems("m.py", source.encode()))]
    assert said == [
        "m.py:1: deep-indentation: deep is indented 4 levels deep, more than 3;"
        " move the inner ones to a function",
        "m.py:7: long-function: C.long is 49 lines long, more than 48; split it up",
        "m.py:56: many-locals: full has 11 local variables, more than 10; split it up",
    ]


# Lines and names


def test_one_assignment_a_line_and_names_in_lower_case(checker: Checker) -> None:
    source = """
        a = b = 0
        c, d = 0, 1
        getThing = 1
        class FooBar:
            HEX = 1
            def visit_FunctionDef(self, _readURLFile):
                self.someField = node
                node.otherField = 1
            def setUp(self):
                pass
    """
    problems = checker.problems("m.py", dedent(source).encode())
    assert [f"{each.line}: {each.said}" for each in sorted(problems)] == [
        "2: several names are assigned at once; give each a line of its own",
        '4: "getThing" is in mixed case; write "get_thing"',
        '7: "_readURLFile" is in mixed case; write "_read_url_file"',
        '8: "someField" is in mixed case; write "some_field"',
    ]


def test_what_cannot_be_read_is_said_once(checker: Checker) -> None:
    for source in (b"x = (\n", b"print 'x'\n", b"# coding: nothing\n", b"x = '\xff'\n"):
        problems = checker.problems("m.py", source)
        assert [each.check for each in problems] == ["unreadable"], source
        assert "\n" not in str(*problems)


# Settings


def test_every_measure_can_be_named_in_the_settings() -> None:
    assert {check for check, _ in MEASURES.values()} <= set(settings.CODE_CHECKS)


def test_a_project_changes_the_checks(project: Project) -> None:
    (project.folder / ".kernel-style.toml").write_text("""
        disable = ["chained-assignment"]
        exempt = { mixed-case = ["src/qt/*"] }
        exclude = ["src/old.py"]
        allowed-names = ["getThing"]
        function-levels = 4
    """)
    source = f"a = b = 0\ngetThing = 1\ngetOther = 1\n{DEEP}"
    for path in ("src/qt/m.py", "src/m.py", "src/old.py"):
        project.stage(path, source)
    assert checked(project) == [("src/m.py", 3, "mixed-case")]


# Changes


def checked(
    project: Project, *paths: str, staged: bool = False, since: str = ""
) -> list[tuple[str, int, str]]:
    """The problems the command finds in a repository."""
    args = Namespace(paths=[project.folder / path for path in paths], staged=staged, since=since)
    return sorted((each.path, each.line, each.check) for each in problems_in(project.repo, args))


def test_a_staged_change_is_held_to_the_style_where_it_adds(project: Project) -> None:
    kept = "# Kept as PLAN.md says.\ndef long():\n" + PRINTS * 50
    project.stage("m.py", kept + "def grows():\n" + PRINTS * 47)
    project.commit("add m")
    project.stage("m.py", "# See NOTES.md.\n" + kept + "def grows():\n" + PRINTS * 50 + DEEP)
    # The pointer the change adds, the function it takes past the limit and the one it adds;
    # not the pointer and the long function that were there before it.
    problems = [("m.py", 1, "untracked-file"), ("m.py", 54, "long-function")]
    problems.append(("m.py", 105, "deep-indentation"))
    assert checked(project, staged=True) == problems
    assert checked(project, "m.py", staged=True) == problems
    assert checked(project, "src/project/cli.py", staged=True) == []
    assert len(checked(project)) == 5
    project.commit("change m")
    assert checked(project, staged=True) == []
    assert checked(project, since="HEAD~1") == problems


def test_a_change_is_read_from_the_index_and_not_from_the_folder(project: Project) -> None:
    project.stage("m.py", "x = 1\n")
    (project.folder / "m.py").write_text("getThing = 1\n")
    assert checked(project, staged=True) == []
    assert checked(project) == [("m.py", 1, "mixed-case")]


def test_the_first_commit_of_a_repository_adds_all_of_it(tmp_path: Path) -> None:
    project = Project(tmp_path)
    project.stage("m.py", "getThing = 1\n")
    project.stage("notes.txt", "getThing = 1\n")
    assert checked(project, staged=True) == [("m.py", 1, "mixed-case")]


def test_a_link_is_not_read(project: Project) -> None:
    project.stage("m.py", "getThing = 1\n")
    text = project.repo.create_blob(b"nowhere.py")
    project.repo.index.add(IndexEntry("link.py", text, FileMode.LINK))
    assert checked(project) == checked(project, staged=True) == [("m.py", 1, "mixed-case")]


def test_a_file_that_moves_adds_only_what_is_new_in_it(project: Project) -> None:
    text = f"getThing = 1\n{DEEP}"
    project.stage("m.py", text)
    project.commit("add m")
    project.remove("m.py")
    project.stage("moved.py", text + "getOther = 1\n")
    assert checked(project, staged=True) == [("moved.py", 7, "mixed-case")]


def test_a_merge_adds_only_what_neither_side_had(project: Project) -> None:
    repo = project.repo
    base = repo.head.peel()
    project.stage("theirs.py", "getTheirs = 1\n")
    theirs = project.commit("add theirs")
    repo.create_branch("theirs", theirs)
    repo.reset(base.id, ResetMode.HARD)
    project.stage("ours.py", "getOurs = 1\n")
    project.commit("add ours")
    repo.merge(theirs.id)
    project.stage("ours.py", "getOurs = 1\ngetBoth = 1\n")
    assert checked(project, staged=True) == [("ours.py", 2, "mixed-case")]


def test_a_branch_is_compared_with_where_it_began(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    begin = str(project.commit("change the parser").id)
    project.stage("m.py", "getThing = 1\n")
    end = str(project.commit("add m").id)
    assert checked(project, since=begin) == [("m.py", 1, "mixed-case")]
    # `pre-commit run --from-ref A --to-ref B` says so to the hook in its environment.
    monkeypatch.setenv("PRE_COMMIT_FROM_REF", begin)
    monkeypatch.setenv("PRE_COMMIT_TO_REF", end)
    assert checked(project, staged=True) == [("m.py", 1, "mixed-case")]


def test_a_wrong_use_is_said(project: Project, tmp_path: Path) -> None:
    with pytest.raises(UsageError, match='git knows no commit "nothing"'):
        checked(project, since="nothing")
    with pytest.raises(UsageError, match="is not in this repository"):
        checked(project, "../outside.py")
    with pytest.raises(UsageError, match=r"missing\.py: No such file"):
        checked(project, "missing.py")
