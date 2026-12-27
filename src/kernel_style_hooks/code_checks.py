"""The checks of code: the same ones for every language."""

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import product

import pygit2

from kernel_style_hooks.english import English
from kernel_style_hooks.languages import Function, Languages, Module
from kernel_style_hooks.phrases import Phrases, Prose
from kernel_style_hooks.repository import Change, Edit
from kernel_style_hooks.settings import Settings, fits

# A word in lower case with a capital inside it (getName); not a class's name, a constant, or
# a name with a class's in it (visit_FunctionDef).
MIXED_CASE = re.compile(r"_*[a-z][a-z0-9]*[A-Z]\w*")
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


def in_lower_case(name: str) -> str:
    """A name in mixed case as it is written in lower case: _readURLFile is _read_url_file."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).lower()


def words(name: str) -> str:
    """A name read as its words: deny_list2 is "deny list 2", and denyList is "deny list"."""
    return " ".join(re.findall(r"[^\W\d_]+|\d+", in_lower_case(name)))


class Checker:
    """The checks of a repository's settings, for one file after another."""

    def __init__(self, repo: pygit2.Repository, own: Settings) -> None:
        self.settings = own
        self.languages = Languages(own)
        english = English(own.verbs, own.names, own.code_words, own.file_extensions)
        self.phrases = Phrases(own, english)
        self.tracks = Change(repo, own, None).tracks

    def problems(self, path: str, source: bytes, edits: list[Edit] | None = None) -> set[Problem]:
        """The problems of one file: all of them, or those that a change brings, given what it
        does to the file as each parent of the commit has it. What tree-sitter cannot read is
        passed over; a file that it can read less than half of is probably something else."""
        module = self.languages.read(path, source)
        if module is None:
            return set()
        if module.unread > len(source) / 2 and self.applies("unreadable", path, module.language):
            said = f"most of this cannot be read as {module.language}; correct or exclude it"
            return {Problem(path, module.errors[0], "unreadable", said)}
        added = None if edits is None else set.intersection(*(each.added for each in edits))
        found = {*self.of_prose(path, module, added), *self.of_lines(path, module, added)}
        found |= {*self.of_functions(path, module, edits or [])}
        return {each for each in found if self.applies(each.check, path, module.language)}

    def applies(self, check: str, path: str, language: str) -> bool:
        disabled = [*self.settings.disable, *self.settings.languages[language].disable]
        return check not in disabled and not fits(path, self.settings.exempt.get(check, []))

    def of_prose(self, path: str, module: Module, added: set[int] | None) -> Iterator[Problem]:
        """What the comments, docstrings and strings of a file may not say, and its names, read
        as their words."""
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

    def of_functions(self, path: str, module: Module, edits: list[Edit]) -> Iterator[Problem]:
        """Each function past a limit; of a change, only one that it adds, or takes further
        past the limit than any function of that name was."""
        before = self.functions_before(module.language, edits)
        for function, measure in product(module.functions, MEASURES):
            value = getattr(function, measure)
            limit = getattr(self.settings, f"function_{measure}")
            was = [getattr(each, measure) for each in before[function.name]]
            if value > max([limit, *was]):
                check, said = MEASURES[measure]
                text = said.format(value=value, limit=limit)
                yield Problem(path, function.line, check, f"{function.name} {text}")

    def functions_before(self, language: str, edits: list[Edit]) -> dict[str, list[Function]]:
        """The functions of a file as it was before a change, by their names."""
        found = defaultdict(list)
        for source in (each.before for each in edits if each.before is not None):
            for function in self.languages.reader(language).read(source).functions:
                found[function.name].append(function)
        return found
