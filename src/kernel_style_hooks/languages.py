"""Code taken apart, in any language: what its comments and strings say, the names it defines,
and the measures of its functions.

tree-sitter reads the code. All that is particular to a language is in its table of the
settings: which files are in it, the package with its grammar, and a query that says what in its
syntax is a comment, a function or a local variable. languages.toml holds the tables of the
built-in languages, and says what each word of a query stands for.
"""

import pkgutil
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from functools import cache
from itertools import groupby
from textwrap import shorten
from typing import NamedTuple

import tree_sitter
from tree_sitter import Node, Parser, Query, QueryCursor, QueryError

from kernel_style_hooks.phrases import Prose
from kernel_style_hooks.settings import Language, Settings, SettingsError, instead

# What a query may capture: places, which have other things in them, and those things.
PLACES = ("function", "scope", "parameters", "level")
TEXTS = ("comment", "docstring", "string", "skip")
THINGS = (*TEXTS, "name", "local", "chained")
NAMES = ("function.name", "scope.name")
# What is captured in every language: where its grammar cannot read the code.
ERRORS = "\n(ERROR) @error (MISSING) @error"
# What begins a line of a comment, in the languages there are.
MARKS = re.compile(r"^[ \t]*(?:[/*#;%!]|-{2,})+", re.MULTILINE)


@dataclass
class Function:
    """A function, and what is measured of it. Its name has those of the classes and functions
    around it. `bound` are the names it binds, and `given` those it has from outside. Something
    in it cannot be read if `has_error` is true."""

    name: str
    line: int
    lines: int
    has_error: bool = False
    levels: int = 0
    bound: set[str] = field(default_factory=set)
    given: set[str] = field(default_factory=set)

    @property
    def locals(self) -> int:
        """How many names it binds, but for its parameters and `_`."""
        return len(self.bound - self.given - {"_"})


@dataclass
class Module:
    """What the style speaks of in a file, and the language it was read as: its prose, its
    functions, the names it defines, each with its line, and the lines with more than one
    assignment. `errors` are the lines where something cannot be read, and `unread` is how many
    bytes these pieces have."""

    language: str
    prose: list[Prose] = field(default_factory=list)
    functions: list[Function] = field(default_factory=list)
    names: list[tuple[str, int]] = field(default_factory=list)
    chained: list[int] = field(default_factory=list)
    errors: list[int] = field(default_factory=list)
    unread: int = 0


class Captured(NamedTuple):
    """A piece of the syntax that is captured by a pattern of a query, and the name that the
    pattern has for it, if it is a place with one."""

    capture: str
    node: Node
    name: Node | None
    pattern: int

    @property
    def start(self) -> int:
        """The byte it begins at: a place with a name begins after that."""
        return self.name.end_byte if self.name else self.node.start_byte

    def order(self) -> tuple[int, int, int]:
        """Its rank in a file: as it stands there, a place before what is in it, and what two
        patterns capture by the first of them first."""
        return self.start, -self.node.end_byte, self.pattern


@dataclass(frozen=True)
class Place:
    """Where a piece of code is: up to which byte that place goes on, what stands before the
    name of a function there, the function it is in, unless a scope within that is nearer, how
    many levels deep it is in it, and whether it is among its parameters."""

    end: int
    prefix: str = ""
    function: Function | None = None
    level: int = 0
    is_given: bool = False


def paragraphs(kind: str, lines: Iterable[tuple[int, str]]) -> Iterator[Prose]:
    """The paragraphs of a text, given by its numbered lines: lines that follow one another and
    are not blank, without the blanks around each."""
    told = [(number, text.strip()) for number, text in lines if text.strip()]
    for _, group in groupby(enumerate(told), key=lambda each: each[1][0] - each[0]):
        numbers, own = zip(*(line for _, line in group), strict=True)
        yield Prose(kind, numbers[0], "\n".join(own))


class Walk:
    """A walk through a file, from one thing its query captures to the next."""

    def __init__(self, language: str, source: bytes) -> None:
        self.source = source
        self.found = Module(language)
        # The places the walk is in, from the outside in.
        self.places = [Place(end=len(source) + 1)]
        # The lines of the texts that have their lines to themselves, by the kind of text.
        self.lines: defaultdict[str, dict[int, str]] = defaultdict(dict)
        # The texts that are read, by the ids of their nodes.
        self.read: set[int] = set()

    def text(self, node: Node) -> str:
        return self.source[node.start_byte : node.end_byte].decode("utf-8", "replace")

    def begins_a_line(self, node: Node) -> bool:
        at = node.start_byte
        return not self.source[at - node.start_point.column : at].strip()

    def is_indented(self, node: Node) -> bool:
        """Whether a block has lines of its own: `if (x) return;` on one line has none."""
        return node.end_point.row > node.start_point.row or self.begins_a_line(node)

    def enter(self, capture: str, node: Node, name: Node | None) -> None:
        """Go into a place, which begins after its name, if it has one."""
        around = self.places[-1]
        inside = replace(around, end=node.end_byte)
        if capture == "parameters":
            inside = replace(inside, is_given=True)
        elif capture == "level" and self.is_indented(node):
            inside = replace(inside, level=around.level + 1)
            if around.function:
                around.function.levels = max(around.function.levels, inside.level)
        elif capture in ("function", "scope"):
            # Before a name that a macro makes, tree-sitter may take some lines for part of it.
            title = around.prefix + (shorten(self.text(name), 100) if name else "")
            function = self.measure(title, node, name or node) if capture == "function" else None
            inside = Place(node.end_byte, f"{title}." if name else title, function)
        self.places.append(inside)

    def measure(self, title: str, node: Node, name: Node) -> Function:
        """A function that begins, as long as it is from its name to its end. The one around it
        is given up if something in it cannot be read: that is mostly its last brace, so that it
        only seems to go on over this one."""
        around = self.places[-1].function
        if around and around.has_error and around in self.found.functions:
            self.found.functions.remove(around)
        first, last = name.start_point.row, node.end_point.row
        function = Function(title, first + 1, last - first + 1, node.has_error)
        self.found.functions.append(function)
        return function

    def note(self, capture: str, node: Node) -> None:
        """Take down a thing that is in the place the walk is in."""
        line, text = node.start_point.row + 1, self.text(node)
        match capture:
            case "error":
                self.found.errors.append(line)
                self.found.unread += node.end_byte - node.start_byte
            case "chained":
                self.found.chained.append(line)
            case "name" | "local":
                self.bind(capture, text)
                if capture == "name":
                    self.found.names.append((text, line))
            case _ if capture in TEXTS and node.id not in self.read:
                self.read.add(node.id)
                self.hear(capture, node, line, text)

    def bind(self, capture: str, name: str) -> None:
        """Take down a name for the function it is in."""
        place = self.places[-1]
        if place.function and place.is_given:
            place.function.given.add(name)
        elif place.function and capture == "local":
            place.function.bound.add(name)

    def hear(self, kind: str, node: Node, line: int, text: str) -> None:
        """Take down the prose of a text. Texts of one kind on lines that follow one another,
        with nothing before them, say one thing."""
        if kind == "skip":
            return
        lines = MARKS.sub("", text) if kind == "comment" else text
        numbered = enumerate(lines.split("\n"), start=line)
        if self.begins_a_line(node):
            self.lines[kind].update(numbered)
        else:
            self.found.prose += paragraphs(kind, numbered)

    def go(self, captured: Iterable[Captured]) -> Module:
        """What is found on the way through what is captured, given in its order."""
        for each in captured:
            while self.places[-1].end <= each.start:
                self.places.pop()
            if each.capture in PLACES:
                self.enter(each.capture, each.node, each.name)
            else:
                self.note(each.capture, each.node)
        for kind, lines in self.lines.items():
            self.found.prose += paragraphs(kind, lines.items())
        return self.found


class Reader:
    """What reads the code of one language."""

    def __init__(self, name: str, language: Language) -> None:
        self.name = name
        grammar = load(name, language.grammar)
        self.parser = Parser(grammar)
        try:
            self.query = Query(grammar, language.query + ERRORS)
        except QueryError as error:
            raise wrong(name, "query", str(error)) from None
        known = [*PLACES, *NAMES, *THINGS]
        for capture in map(self.query.capture_name, range(self.query.capture_count)):
            if capture not in [*known, "error"] and not capture.startswith("_"):
                reason = f'there is no "@{capture}"{instead(capture, known)}'
                raise wrong(name, "query", reason)

    def read(self, source: bytes) -> Module:
        """A file in this language, taken apart."""
        root = self.parser.parse(source).root_node
        found = []
        for pattern, captures in QueryCursor(self.query).matches(root):
            for capture, nodes in captures.items():
                name = captures.get(f"{capture}.name", [None])[0]
                found += [Captured(capture, node, name, pattern) for node in nodes]
        return Walk(self.name, source).go(sorted(found, key=Captured.order))


def wrong(language: str, key: str, reason: str) -> SettingsError:
    """What is wrong with a key of a language."""
    return SettingsError(f"languages: {language}: {key}: {reason}")


def load(name: str, grammar: str) -> tree_sitter.Language:
    """The grammar a package holds: the one its function `language` gives, or the function that
    is named after a colon."""
    package, _, function = grammar.partition(":")
    try:
        pointer: object = pkgutil.resolve_name(f"{package}:{function or 'language'}")()
        return tree_sitter.Language(pointer)
    except ModuleNotFoundError:
        reason = f"{package} is not installed; add {package.replace('_', '-')} to these hooks"
    except (AttributeError, ImportError, TypeError, ValueError) as error:
        reason = str(error)
    raise wrong(name, "grammar", reason)


class Languages:
    """The languages of the settings. Each is loaded when a file in it is first read."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.reader = cache(lambda name: Reader(name, settings.languages[name]))

    def read(self, path: str, source: bytes) -> Module | None:
        """A file as it is read in its language; None for one in no language there is. Where a
        name is that of files in several, such as a header of C or C++, the one that can read
        most of it is the right one, and the later one if they read it equally well."""
        names = self.settings.languages_of(path, lambda: source)
        modules = [self.reader(name).read(source) for name in reversed(names)]
        return min(modules, key=lambda each: len(each.errors), default=None)
