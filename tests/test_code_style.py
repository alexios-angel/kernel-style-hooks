"""Tests of the checks of code, and of which code a change is held to."""

import subprocess
import sys
from argparse import Namespace
from pathlib import Path
from textwrap import dedent

import pytest
from conftest import Project
from pygit2 import IndexEntry
from pygit2.enums import FileMode, ResetMode

from kernel_style_hooks import settings
from kernel_style_hooks.cli import UsageError
from kernel_style_hooks.code_checks import MEASURES, Checker
from kernel_style_hooks.code_style import problems_in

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


def found(checker: Checker, source: str, path: str = "m.py") -> set[tuple[str, int]]:
    """The checks that find something in the source of a file, each with the line it is on."""
    problems = checker.problems(path, dedent(source).encode())
    return {(problem.check, problem.line) for problem in problems}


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


@pytest.mark.parametrize(
    ("path", "source", "said"),
    [
        ("m.c", "/*\n * It is kept, or\n * it isnt.\n */\n", {("contraction", 3)}),
        ("m.c", 'char *name = "it isnt\\n";\n', {("contraction", 1)}),
        ("m.c", '#include "slave.h"\n', set()),
        ("m.c", "#define WHITELIST 1\n", {("retired-term", 1)}),
        ("m.c", "enum mode {\n\tMASTER,\n\tSLAVE,\n};\n", {("retired-term", 3)}),
        ("m.c", "int f(void)\n{\n\treturn slave->id;\n}\n", set()),
        ("m.c", "int getName(void);\n", {("mixed-case", 1)}),
        ("m.c", "void f(void)\n{\n\ta = b = 0;\n}\n", {("chained-assignment", 3)}),
        ("m.cpp", 'auto name = R"(it\nisnt)";\n', {("contraction", 2)}),
        ("m.cpp", "namespace a {\nusing Blacklist = int;\n}\n", {("retired-term", 2)}),
        ("m.cpp", "// vim: set ts=4:\nint a;\n", {("modeline", 1)}),
        ("m.cpp", "struct Name {\n    int getName() const;\n};\n", {("mixed-case", 2)}),
        ("M.java", "/** See PLAN.md. */\nclass M {}\n", {("untracked-file", 1)}),
        (
            "M.java",
            'class M {\n    String a = """\n        isnt\n        """;\n}\n',
            {("contraction", 3)},
        ),
        ("M.java", "import a.Whitelist;\nenum M { SLAVE }\n", {("retired-term", 2)}),
        (
            "M.java",
            "class M {\n    int getName() { return a = b = 0; }\n}\n",
            {("chained-assignment", 2)},
        ),
        ("m.rs", "//! It is kept, or\n//! it isnt.\n", {("contraction", 2)}),
        (
            "m.rs",
            'const A: &[u8] = b"it isnt";\nconst B: &str = r"it isnt";\n',
            {("contraction", 2)},
        ),
        ("m.rs", "use other::whitelist;\nstruct Slave;\n", {("retired-term", 2)}),
        ("m.rs", "fn getName() {}\n", {("mixed-case", 1)}),
    ],
)
def test_other_languages_are_held_to_the_same_style(
    checker: Checker, path: str, source: str, said: set[tuple[str, int]]
) -> None:
    assert found(checker, source, path) == said


# Functions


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


def test_a_line_that_cannot_be_read_is_passed_over(checker: Checker) -> None:
    good = "def read(path):\n    return path.read_text()\n\n\n" * 5
    assert found(checker, f"{good}x = = 1\ngetThing = 1\n") == {("mixed-case", 22)}
    assert found(checker, f"# coding: nothing\n{good}x = '\xff'\n") == set()


def test_a_file_that_is_something_else_is_said_once(checker: Checker) -> None:
    (problem,) = checker.problems("m.py", b"<html>\n<p>It isnt Python.</p>\n</html>\n")
    said = "most of this cannot be read as python; correct or exclude it"
    assert str(problem) == f"m.py:1: unreadable: {said}"
    # What macros hide of a file in C is no fault of its own.
    assert found(checker, "@@ %% @@ %%\n@@ %% @@\n", "m.c") == set()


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
    kept = "# Kept as PLAN.md says.\na = getKept = 1\ndef long():\n" + PRINTS * 50
    project.stage("m.py", kept + "def grows():\n" + PRINTS * 47)
    project.commit("add m")
    project.stage("m.py", "# See NOTES.md.\n" + kept + "def grows():\n" + PRINTS * 50 + DEEP)
    # The pointer the change adds, the function it takes past the limit and the one it adds;
    # not the pointer, the assignment, the name and the long function that were there before it.
    problems = [("m.py", 1, "untracked-file"), ("m.py", 55, "long-function")]
    problems.append(("m.py", 106, "deep-indentation"))
    assert checked(project, staged=True) == problems
    assert checked(project, "m.py", staged=True) == problems
    assert checked(project, "src/project/cli.py", staged=True) == []
    assert len(checked(project)) == 7
    project.commit("change m")
    assert checked(project, staged=True) == []
    assert checked(project, since="HEAD~1") == problems


def test_a_long_function_is_not_taken_for_a_short_one_of_its_name(project: Project) -> None:
    long = "    void f() {\n" + "        g();\n" * 50 + "    }\n"
    short = "    void f(int a) {\n    }\n"
    project.stage("M.java", f"class M {{\n{long}{short}}}\n")
    project.commit("add M")
    project.stage("M.java", f"class M {{\n{long}{short}    int slave;\n}}\n")
    assert checked(project, staged=True) == [("M.java", 56, "retired-term")]


def test_a_change_without_code_does_not_wait_for_the_model_of_english(project: Project) -> None:
    project.commit("change the parser")
    project.stage("docs/format.md", "It isnt code.\n")
    script = (
        "import sys; from kernel_style_hooks.code_style import main; main(); print(*sys.modules)"
    )
    command = [sys.executable, "-c", script, "check", "--staged"]
    done = subprocess.run(command, cwd=project.folder, capture_output=True, text=True, check=True)
    assert "pygit2" in done.stdout.split() and "spacy" not in done.stdout.split()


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
    with pytest.raises(UsageError, match="these files are in no language of the settings"):
        checked(project, "docs/format.md")
    assert checked(project, "docs/format.md", "src/project/cli.py") == []
    assert checked(project, "docs/format.md", staged=True) == []
