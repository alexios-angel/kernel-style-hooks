"""Check Python against what carries over to it of the Linux kernel's coding style.

    kernel-code-style check [<path>...]           every problem in these files, or in every
                                                  Python file git tracks
    kernel-code-style check --staged [<path>...]  what the staged change adds, as the
                                                  pre-commit hook does
    kernel-code-style check --since <revision>    what was added since a branch or a commit

What carries over are short functions, with few local variables and few levels of indentation;
one assignment to a line; names in lower case; and comments, docstrings and strings that say
things plainly and do not point to what the reader does not have.

A change is held to the style only where it adds to the code: on the lines it adds, and in the
functions it adds or makes longer, deeper or fuller than they were. The exit status is 0
without a problem, 1 with one, and 2 for a wrong use.
"""

import argparse
import fnmatch
import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from itertools import groupby, product
from pathlib import Path

import libcst as cst
import pygit2
from libcst.metadata import Assignment, MetadataWrapper, PositionProvider, Scope, ScopeProvider
from pygit2.enums import DeltaStatus, FileMode, RepositoryState

from kernel_style_hooks import cli, settings
from kernel_style_hooks.english import English
from kernel_style_hooks.phrases import Phrases, Prose
from kernel_style_hooks.repository import Change, commit_named, open_repository, root_of, staged
from kernel_style_hooks.settings import Settings

# A word in lower case with a capital inside it (getName); not a class's name, a constant, or
# a name with a class's in it (visit_FunctionDef).
MIXED_CASE = re.compile(r"_*[a-z][a-z0-9]*[A-Z]\w*")
# What libcst raises for what is no Python, or is in an encoding that is unknown or wrong.
UNREADABLE = (cst.ParserSyntaxError, SyntaxError, LookupError, ValueError)
# What git tracks that has no text of its own: a symbolic link, and a submodule.
LINKS = (FileMode.LINK, FileMode.COMMIT)
# What is said of a function past each limit, by what is measured, with the check's name.
MEASURES = {
    "lines": ("long-function", "is {value} lines long, more than {limit}; split it up"),
    "levels": (
        "deep-indentation",
        "is indented {value} levels deep, more than {limit}; move the inner ones to a function",
    ),
    "locals": ("many-locals", "has {value} local variables, more than {limit}; split it up"),
}


@dataclass(frozen=True, order=True)
class Problem:
    """One place where the code is out of the style."""

    path: str
    line: int
    check: str
    said: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.check}: {self.said}"


@dataclass(frozen=True)
class Function:
    """A function's measures; its name has those of the classes and functions around it."""

    name: str
    line: int
    lines: int
    levels: int
    locals: int


@dataclass
class Module:
    """What the style speaks of in a module: its prose, its functions, the lines with more than
    one assignment, and the names it defines, each with its line."""

    prose: list[Prose] = field(default_factory=list)
    functions: list[Function] = field(default_factory=list)
    chained: list[int] = field(default_factory=list)
    names: list[tuple[str, int]] = field(default_factory=list)


@dataclass(frozen=True)
class Edit:
    """What a change does to one file: the text before, None where there was no such file, the
    text after, and the lines it adds."""

    before: bytes | None
    after: bytes
    added: set[int]


# Reading the code


def paragraphs(kind: str, line: int, text: str) -> Iterator[Prose]:
    """The paragraphs of a text that begins on a line, without the blanks around their lines."""
    lines = enumerate((each.strip() for each in text.split("\n")), start=line)
    for is_text, group in groupby(lines, key=lambda each: bool(each[1])):
        if is_text:
            numbers, own = zip(*group, strict=True)
            yield Prose(kind, numbers[0], "\n".join(own))


def strings_in(node: cst.BaseExpression) -> Iterator[cst.SimpleString]:
    """The strings that a string, or several written one after another, is made of."""
    if isinstance(node, cst.SimpleString):
        yield node
    elif isinstance(node, cst.ConcatenatedString):
        yield from strings_in(node.left)
        yield from strings_in(node.right)


def count_locals(scope: Scope | None) -> int:
    """How many names a function's scope binds, but for its parameters and `_`."""
    bound = [each for each in scope.assignments if isinstance(each, Assignment)] if scope else []
    parameters = {each.name for each in bound if isinstance(each.node, cst.Param)}
    return len({each.name for each in bound} - parameters - {"_"})


class Levels(cst.CSTVisitor):
    """How deep a function's code is indented: its body is the first level, and each block in it
    is one more. A function or class inside it is measured on its own."""

    def __init__(self) -> None:
        self.depth = 0
        self.deepest = 0

    def visit_IndentedBlock(self, node: cst.IndentedBlock) -> None:
        self.depth += 1
        self.deepest = max(self.deepest, self.depth)

    def leave_IndentedBlock(self, original_node: cst.IndentedBlock) -> None:
        self.depth -= 1

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        return False

    def visit_ClassDef(self, node: cst.ClassDef) -> bool:
        return False


class Reader(cst.CSTVisitor):
    """What the style speaks of in a module, as libcst reads it."""

    METADATA_DEPENDENCIES = (PositionProvider, ScopeProvider)

    def __init__(self) -> None:
        super().__init__()
        self.found = Module()
        # The comments that have a line of their own, by that line.
        self.comments: dict[int, str] = {}
        # The strings that are statements of their own, by their id: docstrings.
        self.docstrings: set[int] = set()
        # The names of the classes and functions the reader is in.
        self.around: list[str] = []

    def line(self, node: cst.CSTNode) -> int:
        return self.get_metadata(PositionProvider, node).start.line

    def add_prose(self, kind: str, node: cst.CSTNode, text: str) -> None:
        self.found.prose += paragraphs(kind, self.line(node), text)

    def visit_EmptyLine(self, node: cst.EmptyLine) -> None:
        if node.comment:
            self.comments[self.line(node.comment)] = node.comment.value[1:]

    def visit_TrailingWhitespace(self, node: cst.TrailingWhitespace) -> None:
        if node.comment:
            self.add_prose("comment", node.comment, node.comment.value[1:])

    def leave_Module(self, original_node: cst.Module) -> None:
        """Join the comments on lines that follow one another, which say one thing."""
        for line in sorted(self.comments):
            if line - 1 in self.comments:
                continue
            end = line
            while end in self.comments:
                end += 1
            text = "\n".join(self.comments[each] for each in range(line, end))
            self.found.prose += paragraphs("comment", line, text)

    def visit_Expr(self, node: cst.Expr) -> None:
        self.docstrings.update(id(part) for part in strings_in(node.value))

    def visit_SimpleString(self, node: cst.SimpleString) -> None:
        if "b" not in node.prefix.lower():
            kind = "docstring" if id(node) in self.docstrings else "string"
            self.add_prose(kind, node, node.raw_value)

    def visit_FormattedStringText(self, node: cst.FormattedStringText) -> None:
        self.add_prose("string", node, node.value)

    def visit_Assign(self, node: cst.Assign) -> None:
        if len(node.targets) > 1:
            self.found.chained.append(self.line(node))

    def visit_AssignTarget(self, node: cst.AssignTarget) -> None:
        self.attribute(node.target)

    def visit_AnnAssign(self, node: cst.AnnAssign) -> None:
        self.attribute(node.target)

    def attribute(self, target: cst.BaseExpression) -> None:
        """Note the name of an attribute that a class defines: `self.name = ...`. That of
        another object was named by somebody else."""
        match target:
            case cst.Attribute(value=cst.Name(value="self" | "cls"), attr=name):
                self.found.names.append((name.value, self.line(name)))

    def visit_ClassDef(self, node: cst.ClassDef) -> None:
        self.around.append(node.name.value)

    def leave_ClassDef(self, original_node: cst.ClassDef) -> None:
        self.around.pop()

    def visit_FunctionDef(self, node: cst.FunctionDef) -> None:
        self.around.append(node.name.value)
        self.found.functions.append(self.measure(node))

    def leave_FunctionDef(self, original_node: cst.FunctionDef) -> None:
        self.around.pop()

    def measure(self, node: cst.FunctionDef) -> Function:
        levels = Levels()
        node.body.visit(levels)
        first = self.line(node.name)
        last = self.get_metadata(PositionProvider, node).end.line
        scope = self.get_metadata(ScopeProvider, node.body)
        name = ".".join(self.around)
        return Function(name, first, last - first + 1, levels.deepest, count_locals(scope))


def definitions(wrapper: MetadataWrapper) -> Iterator[tuple[str, cst.CSTNode]]:
    """The names a module binds, in every scope, with the node that binds each; not those it
    imports, which are written as their own module writes them."""
    scopes = {scope for scope in wrapper.resolve(ScopeProvider).values() if scope is not None}
    for each in (each for scope in scopes for each in scope.assignments):
        if isinstance(each, Assignment) and not isinstance(each.node, cst.Import | cst.ImportFrom):
            yield each.name, each.node


def read(source: bytes) -> Module:
    """What the style speaks of in a module's source."""
    wrapper = MetadataWrapper(cst.parse_module(source), unsafe_skip_copy=True)
    reader = Reader()
    wrapper.visit(reader)
    positions = wrapper.resolve(PositionProvider)
    for name, node in definitions(wrapper):
        # A function's or class's name, not its first decorator, is where it is defined.
        named = getattr(node, "name", None)
        at = named if isinstance(named, cst.Name) else node
        reader.found.names.append((name, positions[at].start.line))
    return reader.found


def in_lower_case(name: str) -> str:
    """A name in mixed case as it is written in lower case: _readURLFile is _read_url_file."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).lower()


def words(name: str) -> str:
    """A name read as its words: deny_list2 is "deny list 2", and denyList is "deny list"."""
    return " ".join(re.findall(r"[^\W\d_]+|\d+", in_lower_case(name)))


# The checks


class Checker:
    """The checks of a repository's settings, for one file after another."""

    def __init__(self, repo: pygit2.Repository, own: Settings) -> None:
        self.settings = own
        english = English(own.verbs, own.names, own.code_words, own.file_extensions)
        self.phrases = Phrases(own, english)
        self.tracks = Change(repo, own, None).tracks

    def problems(self, path: str, source: bytes, edits: list[Edit] | None = None) -> set[Problem]:
        """The problems of one file: all of them, or those that a change brings, given what it
        does to the file as each parent of the commit has it."""
        try:
            module = read(source)
        except UNREADABLE as error:
            line = error.raw_line if isinstance(error, cst.ParserSyntaxError) else 1
            reason = " ".join(getattr(error, "message", str(error)).split())
            said = f"libcst cannot read this as Python: {reason}"
            found = {Problem(path, line, "unreadable", said)}
        else:
            added = None if edits is None else set.intersection(*(each.added for each in edits))
            found = {*self.of_prose(path, module, added), *self.of_lines(path, module, added)}
            found |= {*self.of_functions(path, module, edits)}
        return {each for each in found if self.applies(each)}

    def applies(self, problem: Problem) -> bool:
        globs = self.settings.exempt.get(problem.check, [])
        exempt = any(fnmatch.fnmatch(problem.path, glob) for glob in globs)
        return problem.check not in self.settings.disable and not exempt

    def of_prose(self, path: str, module: Module, added: set[int] | None) -> Iterator[Problem]:
        """What the comments, docstrings and strings of a module may not say, and its names,
        read as their words."""
        names = [Prose("name", line, words(name)) for name, line in module.names]
        prose = module.prose + names
        if added is not None:
            spans = (
                (each, range(each.line, each.line + each.text.count("\n") + 1)) for each in prose
            )
            prose = [each for each, span in spans if not added.isdisjoint(span)]
        for each in self.phrases.find(prose, self.tracks):
            if added is None or each.line in added:
                yield Problem(path, each.line, each.rule, each.said)

    def of_lines(self, path: str, module: Module, added: set[int] | None) -> Iterator[Problem]:
        """More than one assignment on a line, and names in mixed case."""
        for line in module.chained:
            if added is None or line in added:
                said = "several names are assigned at once; give each a line of its own"
                yield Problem(path, line, "chained-assignment", said)
        for name, line in module.names:
            mixed = MIXED_CASE.fullmatch(name) and name not in self.settings.allowed_names
            if mixed and (added is None or line in added):
                said = f'"{name}" is in mixed case; write "{in_lower_case(name)}"'
                yield Problem(path, line, "mixed-case", said)

    def of_functions(
        self, path: str, module: Module, edits: list[Edit] | None
    ) -> Iterator[Problem]:
        """Each function past a limit; of a change, only one that it adds, or takes further
        past the limit than the function was."""
        before = [functions_of(each.before) for each in edits or []]
        for function, measure in product(module.functions, MEASURES):
            value = getattr(function, measure)
            limit = getattr(self.settings, f"function_{measure}")
            was = [getattr(each.get(function.name), measure, 0) for each in before]
            if value > max([limit, *was]):
                check, said = MEASURES[measure]
                text = said.format(value=value, limit=limit)
                yield Problem(path, function.line, check, f"{function.name} {text}")


def functions_of(source: bytes | None) -> dict[str, Function]:
    """The functions of a file as it was, by their names; none where there was no such file or
    it cannot be read."""
    try:
        functions = [] if source is None else read(source).functions
    except UNREADABLE:
        functions = []
    return {function.name: function for function in functions}


# The files, and what changes in them


def edits_of(repo: pygit2.Repository, diff: pygit2.Diff) -> Iterator[tuple[str, Edit]]:
    """What a diff does to each file it leaves, by its path. A file that moves is compared with
    the file it was."""
    diff.find_similar()
    for patch in filter(None, diff):
        delta = patch.delta
        if delta.status == DeltaStatus.DELETED or delta.new_file.mode in LINKS:
            continue
        is_new = delta.status == DeltaStatus.ADDED
        before = None if is_new else repo[delta.old_file.id].read_raw()
        lines = (line for hunk in patch.hunks for line in hunk.lines)
        added = {line.new_lineno for line in lines if line.origin == "+"}
        yield delta.new_file.path, Edit(before, repo[delta.new_file.id].read_raw(), added)


def edits_in(repo: pygit2.Repository, diffs: list[pygit2.Diff]) -> dict[str, list[Edit]]:
    """What is done to each file that is new or changed against every parent of a commit, each
    of which has a diff."""
    found: dict[str, list[Edit]] = defaultdict(list)
    for path, edit in (each for diff in diffs for each in edits_of(repo, diff)):
        found[path].append(edit)
    return {path: edits for path, edits in found.items() if len(edits) == len(diffs)}


def diffs_of_staged(repo: pygit2.Repository) -> list[pygit2.Diff]:
    """What is staged, against each parent the commit will have."""
    others = repo.listall_mergeheads() if repo.state() == RepositoryState.MERGE else []
    trees = [repo[other].peel(pygit2.Tree) for other in others]
    return [staged(repo), *(repo.index.diff_to_tree(tree) for tree in trees)]


def diff_since(repo: pygit2.Repository, since: str, until: str) -> pygit2.Diff:
    """What was done on the way to `until` since it left `since`."""
    old, new = commit_named(repo, since), commit_named(repo, until)
    base = repo.merge_base(old.id, new.id)
    if base is None:
        raise cli.UsageError(f'"{since}" and "{until}" have no commit in common')
    return repo[base].peel(pygit2.Tree).diff_to_tree(new.tree)


def edits_asked_for(repo: pygit2.Repository, args: argparse.Namespace) -> dict[str, list[Edit]]:
    """What is done to each file by the change the command line names: that since a revision, or
    the staged one, in place of which pre-commit may have been given another with --from-ref."""
    since = args.since or os.environ.get("PRE_COMMIT_FROM_REF")
    until = "HEAD" if args.since else os.environ.get("PRE_COMMIT_TO_REF", "HEAD")
    return edits_in(repo, [diff_since(repo, since, until)] if since else diffs_of_staged(repo))


def inside(root: Path, path: Path) -> str:
    """A path as git writes it, from the root of the repository."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        raise cli.UsageError(f"{path} is not in this repository") from None


def problems_in(repo: pygit2.Repository, args: argparse.Namespace) -> Iterator[Problem]:
    """The problems of what the command line asks for."""
    root = root_of(repo)
    own = settings.load(root)
    named = [inside(root, path) for path in args.paths]
    checker = Checker(repo, own)
    if args.since or args.staged:
        edits = edits_asked_for(repo, args)
        for path in wanted(edits, named, own):
            yield from checker.problems(path, edits[path][0].after, edits[path])
        return
    tracked = [entry.path for entry in repo.index if entry.mode not in LINKS]
    for path in wanted(named or tracked, named, own):
        try:
            source = (root / path).read_bytes()
        except OSError as error:
            raise cli.UsageError(f"{path}: {error.strerror}") from None
        yield from checker.problems(path, source)


def wanted(paths: Iterable[str], named: list[str], own: Settings) -> list[str]:
    """The paths that are named, or are Python's where none is, but for those the settings
    leave out."""
    return [
        path
        for path in paths
        if (path in named if named else path.endswith(".py"))
        and not any(fnmatch.fnmatch(path, glob) for glob in own.exclude)
    ]


def summary(found: list[Problem]) -> list[str]:
    """How many problems each check found."""
    counts = Counter(problem.check for problem in found).most_common()
    return [f"{count:6} {check}" for check, count in counts] + [f"{len(found):6} in all"]


def run(args: argparse.Namespace) -> int:
    found = sorted(problems_in(open_repository(), args))
    if found:
        print("\n".join(summary(found) if args.summary else map(str, found)))
    return 1 if found else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="kernel-code-style",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check files, or what a change adds")
    check.add_argument("paths", nargs="*", type=Path, help="files (default: every Python file)")
    change = check.add_mutually_exclusive_group()
    change.add_argument("--staged", action="store_true", help="check what the staged change adds")
    change.add_argument("--since", metavar="REVISION", help="check what was added since then")
    check.add_argument("--summary", action="store_true", help="count the problems of each check")
    args = parser.parse_args()
    return cli.run(parser.prog, lambda: run(args))
