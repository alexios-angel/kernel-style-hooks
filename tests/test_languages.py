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
C = """\
struct node *find(struct node *list, int key)
{
	struct node *at, *last = NULL;
	int count = 0;

	list_for_each(at, list) {
		if (at->key == key) {
			return at;
		} else if (at->key > key) {
			do {
				count++;
			} while (count < key);
		} else {
			key = 0;
		}
	}
	switch (count) {
	case 0:
		for (int i = 0; i < key; i++)
			last = at;
	}
	if (last) return last;
	return NULL;
}
"""
CPP = """\
namespace text {
class Parser : public Base {
public:
    explicit Parser(std::string text) : text_(std::move(text)) {}
    ~Parser() = default;
    int read(int limit) const;
private:
    std::string text_;
};

int Parser::read(int limit) const {
    auto [first, rest] = split(text_);
    const auto &whole = text_;
    int total = 0, *at = &total;
    for (const auto &word : rest) {
        if (word.empty()) {
            continue;
        } else if (limit > 0) {
            while (limit--) total++;
        }
    }
    try {
        each(rest, [&](int value) {
            int twice = value * 2;
            total += twice;
        });
    } catch (const std::exception &error) {
        return -1;
    }
    return total;
}
}  // namespace text
"""
JAVA = """\
package text;

public class Parser {
    private final String text;

    public Parser(String text) {
        this.text = text;
    }

    int read(int limit) throws IOException {
        int total = 0, left = limit;
        for (String word : text.split(" ")) {
            if (word.isEmpty()) {
                continue;
            } else if (limit > 0) {
                while (left-- > 0) {
                    total++;
                }
            }
        }
        try (Reader reader = open()) {
            switch (total) {
                case 0:
                    each(value -> {
                        int twice = value * 2;
                        return twice;
                    });
            }
        } catch (IOException error) {
            return -1;
        }
        return total;
    }

    record Pair(int first, int rest) {
        Runnable task() {
            return new Runnable() {
                @Override
                public void run() {
                    int count = first;
                }
            };
        }

        Pair {
            rest = 1;
        }
    }
}
"""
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
RUST = """\
/// Reads words.
impl<T: Read> Parser<T> {
    fn read(&mut self, limit: usize) -> Result<usize> {
        let mut total = 0;
        let (first, rest) = self.split()?;
        let Some(last) = rest.last() else { return Ok(0) };
        for word in rest {
            if word.is_empty() {
                continue;
            } else if limit > 0 {
                while let Some(item) = word.next() {
                    total += item;
                }
            }
        }
        let twice = |value: usize| {
            let doubled = value * 2;
            doubled
        };
        match total {
            0 => return Ok(1),
            MAX => {
                total -= 1;
            }
            other => total = other,
        }
        let Point { x, y: height } = self.at;
        Ok(total)
    }
}

mod tests {
    #[test]
    fn reads() {
        fn inner() {}
        inner()
    }
}
"""
PROGRAMS = [
    ("m.c", C, {"find": (1, 24, 4, 4)}),
    ("m.c", "int f(int a){\n\tint b = a;\n\treturn b;\n}\n", {"f": (1, 4, 1, 1)}),
    (
        "m.cpp",
        CPP,
        {
            "text.Parser.Parser": (4, 1, 0, 0),
            "text.Parser.~Parser": (5, 1, 0, 0),
            "text.Parser::read": (11, 21, 3, 7),
        },
    ),
    (
        "M.java",
        JAVA,
        {
            "Parser.Parser": (6, 3, 1, 0),
            "Parser.read": (10, 24, 4, 6),
            "Parser.Pair.task": (36, 8, 1, 0),
            "Parser.Pair.task.run": (39, 3, 1, 1),
            "Parser.Pair.Pair": (45, 3, 1, 0),
        },
    ),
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
    (
        "m.rs",
        RUST,
        {
            "Parser<T>.read": (3, 27, 4, 11),
            "tests.reads": (34, 4, 1, 1),
            "tests.reads.inner": (35, 1, 0, 0),
        },
    ),
]
# The statements that have a block, each with {} for the one in question. A block before that is
# on one line with its statement, and so is no level.
IN_C = [
    "if (a) {}",
    "if (a) f(a); else {}",
    "for (;;) {}",
    "while (a) {}",
    "do {} while (a);",
    "switch (a) {}",
    "a = ({});",
    "f(a); {}",
]
IN_CPP = ["for (int b : a) {}", "try {} catch (...) { }", "try { } catch (...) {}", "[] {};"]
IN_JAVA = [
    "if (a) {}",
    "if (a) f(a); else {}",
    "for (;;) {}",
    "for (int b : a) {}",
    "while (a) {}",
    "do {} while (a);",
    "switch (a) {}",
    "try {} finally { }",
    "try (A b = a) {}",
    "try { } catch (E b) {}",
    "try { } finally {}",
    "synchronized (a) {}",
    "f(() -> {});",
    "{}",
]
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
IN_RUST = ["if a {}", "if a { } else {}", "for b in a {}", "loop {}", "match a {\n_ => {}\n}", "{}"]
BLOCKS = [
    ("m.c", "void f(int a)\n{\n%s\n}\n", "{\n}", IN_C),
    ("m.cpp", "void f(int a)\n{\n%s\n}\n", "{\n}", IN_C + IN_CPP),
    ("M.java", "class M { void f(int a) {\n%s\n} }\n", "{\n}", IN_JAVA),
    ("m.py", "def f(a):\n%s\n", f"\n{' ' * 12}pass", IN_PYTHON),
    ("m.rs", "fn f(a: A) {\n%s\n}\n", "{\n}", IN_RUST),
]
# Every way a language has to say something, to define a name and to bind one. Its texts are the
# numbers up to four, in their order; the names that are defined, those that each function binds,
# and the lines with two assignments follow.
WAYS = [
    (
        "m.c",
        """\
        #include "a file.h"
        #define LIMIT 1
        #define TWICE(x) ((x) * 2)
        typedef long count;  // one
        struct node { struct node *next; };
        union word { int whole; };
        enum color { RED };
        /* two */
        int **find(struct node *list)
        {
            int length[LIMIT], *at, last = at = "three";
            last = at = L"four";
        }
        """,
        "LIMIT TWICE count node next word whole color RED find list length at last",
        {"find": "length at last"},
        [11, 12],
    ),
    (
        "m.cpp",
        """\
        #include "a file.h"
        #define LIMIT 1
        #define TWICE(x) ((x) * 2)
        using Word = int;  // one
        typedef int count;
        template <class T> concept Small = sizeof(T) < LIMIT;
        union Either { int whole; int &same; };
        enum Color { RED };
        /* two */
        namespace text {
        class Parser { };
        struct Node {
            int &f(int given, int &other) {
                auto [first, second] = given;
                int &alias = given, *at, last = at = "three";
                last = at = R"(four)";
            }
            int *g() { }
            int **h() { }
        };
        }
        """,
        "LIMIT TWICE Word count Small Either whole same Color RED text Parser Node"
        " f given other first second alias at last g h",
        {"text.Node.f": "first second alias at last", "text.Node.g": "", "text.Node.h": ""},
        [15, 16],
    ),
    (
        "M.java",
        """\
        @interface Marker { }  // one
        interface Reader { default int size() { } }
        enum Color { RED; int code() { } }
        /* two */
        record Pair(int first) { Pair { } }
        class Parser {
            int at;
            int f(int given, int... rest) {
                int last = at = "three";
                last = at = \"""
                    four\""";
                for (int each : rest) { }
                try (Reader in = open()) { } catch (IOException error) { }
                if (given instanceof String text) { }
                switch (given) { case String word -> 1; case Pair(int left) -> 2; }
                Runnable task = new Runnable() {
                    int count;
                    public void run() { }
                };
            }
        }
        """,
        "Marker Reader size Color RED code Pair first Parser at f given rest last each in error"
        " text word left task count run",
        {
            "Reader.size": "",
            "Color.code": "",
            "Pair.Pair": "",
            "Parser.f": "last each in error text word left task",
            "Parser.f.run": "",
        },
        [9, 10],
    ),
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
    (
        "m.rs",
        """\
        /* one */
        mod text { }
        const LIMIT: u8 = 1;
        static TOTAL: u8 = 1;
        type Word = u8;
        union Either { whole: u8 }
        struct Node { next: u8 }
        enum Color { Red }
        macro_rules! twice { () => { } }
        trait Read {
            fn size(&self);  // two
            fn f(&self, given: u8, (left, right): (u8, u8)) {
                let given = "three";
                let (first, MAX) = b"bytes";
                if let second = r"four" { }
                for third in given { }
                let [fourth] = given;
                let Some(fifth) = given;
                let (sixth | 1) = given;
                let ref seventh = given;
                let Some(mut eighth) = given;
                let &ninth = given;
                let Node { next: tenth, other } = given;
                match given { eleventh @ 1 => 1, twelfth => 2 }
                let closure = |(inside, _)| inside;
                fn inner() { }
            }
        }
        """,
        "text LIMIT TOTAL Word Either whole Node next Color Red twice Read size f given left right"
        " given first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth"
        " closure inside inner",
        {
            "Read.f": "first second third fourth fifth sixth seventh eighth ninth tenth other"
            " eleventh twelfth closure inner",
            "Read.f.inner": "",
        },
        [],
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


# What cannot be read


def test_a_function_whose_last_brace_is_hidden_is_not_measured() -> None:
    source = """\
        void broken(void)
        {
            if (x) {
        }

        void whole(void)
        {
            return;
        }
    """
    assert measures("m.c", dedent(source)) == {"broken.whole": (6, 4, 1, 0)}


def test_the_name_of_a_function_is_on_one_line() -> None:
    long = (
        "std::enable_if_t<\n    is_one_of<Type, First, Second, Third, Fourth, Fifth, Sixth>, Type>"
    )
    source = f"INLINE CONST {long}\nTable<Type>::read(int a)\n{{\n    return a;\n}}\n"
    (name,) = measures("m.cpp", source)
    assert "\n" not in name and len(name) <= 100


def test_a_header_is_in_the_language_that_reads_most_of_it() -> None:
    for source, language in (
        ("static void *ops(struct key *new)\n{\n\treturn new->ops;\n}\n", "c"),
        ("class Parser {\npublic:\n    int read();\n};\n", "cpp"),
    ):
        module = read("m.h", source)
        assert module is not None and module.language == language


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
