"""English with code in it: spaCy's small model, taught to read each piece of code as one name.

The model splits prose into words, says what part of speech each is, and how the words of a
sentence hang together. Left alone it takes `x.foo()` apart and reads `print_tree` as a verb, so
code is found first and each piece of it handed to the model as one proper noun. english.toml
holds the patterns that find it.
"""

import re
import tomllib
from collections.abc import Iterable, Iterator, Mapping
from functools import lru_cache
from importlib.resources import files
from typing import Any, TypeVar

import spacy
from spacy.language import Language
from spacy.matcher import Matcher
from spacy.pipeline import AttributeRuler, Lemmatizer, SpanRuler
from spacy.tokens import Doc, Span, Token
from spacy.util import compile_prefix_regex, compile_suffix_regex

DATA = tomllib.loads(files("kernel_style_hooks").joinpath("english.toml").read_text("utf-8"))
FILLER = frozenset(DATA["filler"])
# Tags of a verb that is not in the imperative: "adds", "added", "adding".
NOT_IMPERATIVE = {"VBZ", "VBD", "VBN", "VBG"}
OTHER_DO = {"does", "did"}

Part = TypeVar("Part")


# What one word of code looks like


def is_name(text: str) -> bool:
    """Whether a text is a name of code: identifiers, with dots or dashes between them."""
    return all(part.isidentifier() for part in text.replace("-", "_").split("."))


def is_call(word: str) -> bool:
    """A call: free_memory(), os.sysconf()."""
    return word.endswith("()") and is_name(word[:-2])


def is_dotted(word: str) -> bool:
    """A name with dots in it: os.path, config.verbose."""
    return "." in word and is_name(word)


def has_inner_capital(word: str) -> bool:
    """A name with a capital inside it: toString, ByteBuffer."""
    inner = any(c.isupper() for c in word[1:])
    return inner and word.isidentifier() and any(c.islower() for c in word)


def is_snake_case(word: str) -> bool:
    """A name with an underscore in it: line_count, MAX_SIZE, __init__."""
    return "_" in word and word.isidentifier() and any(c.isalnum() for c in word)


def is_option(word: str) -> bool:
    """An option of a command: -j, --verbose."""
    name = word.removeprefix("-").removeprefix("-")
    return name != word and name[:1].isalpha() and is_name(name)


def opens_code(token: Token) -> bool:
    """Whether a backtick opens a quotation of code: it begins the text, or follows a blank or an
    opening bracket. One straight after a word closes the quotation before it, even with
    punctuation after it (`a`; then `b`)."""
    if token.text != "`":
        return False
    if token.i == 0:
        return True
    before = token.doc[token.i - 1]
    return bool(before.whitespace_) or before.is_space or before.is_left_punct


@Language.factory("code_words", default_config={"words": [], "extensions": []})
class CodeWords:
    """The step of the model that marks each word that is code by itself, before anything else
    reads it. `words` are code as they stand; `extensions` are those of files' names."""

    def __init__(self, nlp: Language, name: str, words: list[str], extensions: list[str]) -> None:
        del nlp, name  # spaCy gives these to every step
        self.words = frozenset(words)
        self.extensions = frozenset(extensions)

    def is_file_name(self, word: str) -> bool:
        """A file's name with a known extension, alone or at the end of a path: check.py,
        docs/index.rst, .gitignore."""
        stem, dot, extension = word.rpartition("/")[2].rpartition(".")
        return dot == "." and extension.lower() in self.extensions and is_name(stem or "_")

    def is_path(self, word: str) -> bool:
        """A path: tools/check.py, docs/, /proc/meminfo; not two words like "and/or"."""
        parts = word.split("/")
        named = [part for part in parts if part]
        if len(parts) < 2 or not named or not all(is_name(part) for part in named):
            return False
        telling = any(self.is_file_name(part) or "_" in part for part in named)
        return len(named) > 2 or "" in parts or telling

    def is_code(self, word: str) -> bool:
        shapes = (self.is_file_name, self.is_path, is_call, is_dotted, is_snake_case, is_option)
        return word in self.words or has_inner_capital(word) or any(is_(word) for is_ in shapes)

    def __call__(self, doc: Doc) -> Doc:
        for token in doc:
            word = token.text.strip("`")
            token._.is_code = self.is_code(word)
            token._.is_option = is_option(word)
            token._.is_file_name = self.is_file_name(word)
            if token.i and token.text == "[":
                token.is_sent_start = False  # the "[1]" of a source goes with what it is for
        return doc


for _mark in ("is_code", "is_option", "is_file_name"):
    Token.set_extension(_mark, default=False, force=True)
Token.set_extension("opens_code", getter=opens_code, force=True)


# Text


def lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def upper_first(text: str) -> str:
    return text[:1].upper() + text[1:]


def render(tokens: Iterable[Token], edits: Mapping[int, str]) -> str:
    """The tokens' text, with token `i` written as `edits[i]`; an empty edit drops it."""
    texts = [(edits.get(each.i, each.text), each.whitespace_) for each in tokens]
    return "".join(text + blank for text, blank in texts if text).strip()


def is_code(token: Token) -> bool:
    return token.ent_type_ == "CODE"


def conjoined(verb: Token) -> list[Token]:
    """The verbs joined to `verb` by "and" or a comma, in order."""
    found = []
    for child in verb.children:
        if child.dep_ == "conj" and child.pos_ in ("VERB", "AUX"):
            found += [child, *conjoined(child)]
    return found


def part(found: object, kind: type[Part]) -> Part:
    """A part of the model, which spaCy looks up by a name, as what it is."""
    assert isinstance(found, kind)
    return found


class English:
    """The model, and what the checks ask of it."""

    def __init__(
        self,
        verbs: Iterable[str] = (),
        names: Iterable[str] = (),
        code_words: Iterable[str] = (),
        extensions: Iterable[str] = (),
    ) -> None:
        before = ("", *DATA["before-verb"])
        self.verbs = frozenset(each + verb for verb in verbs for each in before)
        self.nlp = spacy.load("en_core_web_sm", exclude=["ner"])
        self.marks = self.teach_code([*code_words], [*extensions])
        self.teach_names([*names])
        self.teach_verbs()
        self.nominal = Matcher(self.nlp.vocab)
        self.nominal.add("nominal", DATA["nominal"])
        # Each check of a subject asks for its parse again.
        self.read = lru_cache(maxsize=256)(self.nlp)

    def __call__(self, text: str) -> Doc:
        return self.read(text)

    def teach_code(self, words: list[str], extensions: list[str]) -> CodeWords:
        """Have the model make each piece of code one token, and return the step that says which
        words are code."""
        config = {"words": words, "extensions": extensions}
        marks = part(self.nlp.add_pipe("code_words", first=True, config=config), CodeWords)
        tokenizer: Any = self.nlp.tokenizer
        joining = set(DATA["joining"])
        prefixes = [each for each in self.nlp.Defaults.prefixes or () if each not in joining]
        suffixes = [each for each in self.nlp.Defaults.suffixes or () if each not in joining]
        tokenizer.prefix_search = compile_prefix_regex(prefixes).search
        tokenizer.suffix_search = compile_suffix_regex(suffixes).search
        tokenizer.token_match = marks.is_code
        # The ruler makes each piece of code an entity, and each entity is made one token.
        entities = {"annotate_ents": True, "spans_key": None}
        ruler = self.nlp.add_pipe("span_ruler", name="code", after="code_words", config=entities)
        part(ruler, SpanRuler).add_patterns(DATA["code"])
        self.nlp.add_pipe("merge_entities", after="code")
        # A file's name in backticks is marked as one only once the backticks are part of it.
        self.nlp.add_pipe("code_words", name="merged_words", after="merge_entities", config=config)
        return marks

    def teach_names(self, names: list[str]) -> None:
        """Have the model read code, and the names of the settings, as proper nouns."""
        proper: list[list[dict[int | str, Any]]] = [
            [{"ENT_TYPE": "CODE"}],
            [{"TEXT": {"IN": names}}],
        ]
        ruler = part(self.nlp.get_pipe("attribute_ruler"), AttributeRuler)
        ruler.add(proper, {"TAG": "NNP", "POS": "PROPN"})

    def teach_verbs(self) -> None:
        """Add the verbs of the settings to those the model's lemmatizer has from WordNet, so
        that it knows "refactoring" for "refactor", and "unmapped" for "unmap"."""
        tables = part(self.nlp.get_pipe("lemmatizer"), Lemmatizer).lookups
        words, irregular = tables.get_table("lemma_index"), tables.get_table("lemma_exc")
        others = {*words["noun"], *words["adj"], *words["adv"]}
        self.only_verbs = self.verbs | {*words["verb"]} - others
        self.known_verbs = self.verbs | {*words["verb"]}
        words["verb"] = [*self.known_verbs]
        doubled = {verb + verb[-1] + end: [verb] for verb in self.verbs for end in ("ed", "ing")}
        irregular["verb"] = doubled | irregular["verb"]

    def file_names(self, text: str) -> list[str]:
        """The names of files in a text."""
        return [word for word in re.split(r"[^\w./+-]+", text) if self.marks.is_file_name(word)]

    def leading_verb(self, text: str) -> Token | None:
        """The verb a clause with no subject begins with ("Reads the file", "do not free it"),
        in a parse of the clause after an "I", so that the model sees its first word as a verb;
        None when the clause begins with something else.

        An adverb or "do not" may stand before the verb. A word that is a noun as well ("command
        line with x") is a verb where the settings list it, or where the model reads it as one
        without the "I" too.
        """
        plain = self(text)
        if not len(plain) or is_code(plain[0]):
            return None
        probe = self("I " + lower_first(text))
        at = 1
        while at < len(probe) - 1 and self.stands_before_a_verb(probe[at]):
            at += 1
        verb, alone = probe[at], plain[min(at, len(plain)) - 1]
        if any(each.lower_ in ("do", *OTHER_DO) for each in probe[1:at]):
            return verb  # whatever the word after "do not" is, as in "do not BUG() on it"
        if any(start == alone.i for _, start, _ in self.nominal(plain)):
            return None
        if verb.tag_ == "VBG" and alone.dep_ in ("amod", "compound"):
            return None  # "failing test", "caching layer"
        if self.is_listed(verb):
            return verb
        lemma = verb.lemma_.lower()
        if not verb.tag_.startswith("VB") or verb.dep_ != "ROOT" or lemma not in self.known_verbs:
            return None
        passive = alone.dep_ in ("nsubjpass", "csubjpass")  # "writes to the block are named"
        return verb if alone.pos_ in ("VERB", "AUX") and not passive else None

    def is_listed(self, token: Token) -> bool:
        """Whether a word is a verb of the settings, or a form of a word that is only a verb."""
        listed = token.tag_.startswith("VB") and token.lemma_.lower() in self.only_verbs
        return token.lower_ in self.verbs or listed

    def stands_before_a_verb(self, token: Token) -> bool:
        """Whether a word only goes with the verb after it: "always", "explicitly", the "do" and
        the "not" of "do not", the "re" and the dash of "re-add", the "sanity" of "sanity
        check"."""
        after = token.doc[token.i + 1 : token.i + 3]
        if token.lower_ in ("do", *OTHER_DO):
            return bool(after) and after[0].dep_ == "neg"
        if token.text == "-" or token.dep_ == "neg":
            return True
        if len(after) == 2 and after[0].text == "-":
            return token.lower_ in DATA["before-verb"] or self.is_listed(after[1])
        if after and f"{token.lower_} {after[0].lemma_.lower()}" in self.verbs:
            return True
        return token.tag_ in ("RB", "RBR", "RBS") and token.lower_ not in self.verbs

    def fit(self, summary: str, room: int) -> tuple[str, list[str]]:
        """A summary cut down to `room` characters by taking whole phrases off its end, a
        parenthesis first, and what was taken off. It may still be too long."""
        left: list[str] = []
        while len(summary) > room:
            doc = self(summary)
            if found := [*parentheses(doc)]:
                cut = found[-1]
                left.append(cut.text)
                summary = (doc[: cut.start].text_with_ws + doc[cut.end :].text).strip()
            elif (cut := trailing_phrase(doc)) is not None:
                left.insert(0, cut.text.strip(" ,;"))
                summary = doc[: cut.start].text.rstrip(" ,;")
            else:
                break
        return summary, left

    def is_imperative(self, verb: Token) -> bool:
        """Whether a verb of `leading_verb` is in the imperative, with the "do" before it, if
        there is one: "does not free it" is not."""
        before = {each.lower_ for each in verb.doc[1 : verb.i]}
        return before.isdisjoint(OTHER_DO) and self.is_base_form(verb)

    def is_base_form(self, verb: Token) -> bool:
        """Whether a verb is in its base form. "Bound", "read" and "put" are spelled like a past
        tense: a word the settings list as a verb counts as they write it."""
        written = verb.lower_
        return (
            written in self.verbs
            or verb.tag_ not in NOT_IMPERATIVE
            or written == verb.lemma_.lower()
        )

    def in_imperative(self, verb: Token) -> str:
        """The clause a verb of `leading_verb` begins, without its "I" and a "now", with the verb
        and those joined to it in the imperative: "now reads x and prints it" is "read x and
        print it"."""
        edits = {
            each.i: each.lemma_.lower()
            for each in [verb, *conjoined(verb)]
            if not self.is_base_form(each)
        }
        for each in verb.doc[1 : verb.i]:
            if each.lower_ in OTHER_DO:
                edits[each.i] = "do"
            elif each.lower_ in ("also", "now"):
                edits[each.i] = ""
        return render(verb.doc[1:], edits)


def parentheses(doc: Doc) -> Iterator[Span]:
    """The parentheses of a text, each after those that are inside it."""
    opened: list[int] = []
    for token in doc:
        if token.text == "(":
            opened.append(token.i)
        elif token.text == ")" and opened:
            yield doc[opened.pop() : token.i + 1]


def trailing_phrase(doc: Doc) -> Span | None:
    """The shortest phrase at the end of a clause that only adds to what comes before it ("when
    the file is empty", "with the options of the old one"), with the comma before it. A last
    piece the parser read as a sentence of its own comes first."""
    sentences = list(doc.sents)
    if len(sentences) > 1 and sentences[-1].start > 1:
        return doc[sentences[-1].start :]
    end = len(doc)
    while end and (doc[end - 1].is_punct or doc[end - 1].dep_ == "punct"):
        end -= 1
    found = [
        token
        for token in doc
        if token.dep_ in DATA["trailing"] and token.i > 1 and token.right_edge.i == end - 1
    ]
    if not found:
        return None
    start = max(token.left_edge.i for token in found)
    while start and doc[start - 1].dep_ in ("punct", "cc"):
        start -= 1
    return doc[start:] if start > 1 else None
