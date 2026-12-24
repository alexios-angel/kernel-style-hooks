"""What prose may not say: the rules of the settings, looked for in messages and in code."""

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from spacy.matcher import Matcher
from spacy.tokens import Doc, Span
from spacy.util import filter_spans

from kernel_style_hooks.english import English
from kernel_style_hooks.settings import Pattern, Rule, Settings, SettingsError

# How a line begins that counts a step: "1. ", "(1) ", "Step 1: ", "- 1) ".
COUNTED = re.compile(r"\W*(?:step |phase |part )?\W*(\d+)(?:[.):\]]+| -)(?: |$)", re.IGNORECASE)
# A paragraph longer than this is data, and no prose.
LONGEST = 20_000


def steps_in(texts: Iterable[str]) -> set[str]:
    """The numbers of the steps that texts count themselves, from 1 up."""
    lines = (line for text in texts for line in text.split("\n"))
    counted = {found[1] for line in lines if (found := COUNTED.match(line))}
    return counted if "1" in counted else set()


@dataclass(frozen=True)
class Prose:
    """A paragraph: the kind of place it is in, the line it begins on, and its lines."""

    kind: str
    line: int
    text: str


@dataclass(frozen=True)
class Found:
    """What a rule found, and why it may not be said."""

    line: int
    rule: str
    said: str


def matches(matcher: Matcher, doc: Doc) -> list[Span]:
    """What a matcher finds in a text; spaCy warns of one that has no pattern."""
    return matcher(doc, as_spans=True) if len(matcher) else []


class Phrases:
    """The rules, but for those that are switched off."""

    def __init__(self, settings: Settings, english: English) -> None:
        self.english = english
        self.rules = {
            each.name: each for each in settings.rules if each.name not in settings.disable
        }
        self.banned, self.excused = Matcher(english.nlp.vocab), Matcher(english.nlp.vocab)
        for rule in self.rules.values():
            self.add(self.banned, rule, rule.patterns)
            self.add(self.excused, rule, rule.unless)

    def add(self, matcher: Matcher, rule: Rule, patterns: list[Pattern]) -> None:
        """Add the patterns of a rule to a matcher, which finds them under the rule's name."""
        tokenizer = self.english.nlp.tokenizer
        for pattern in patterns:
            if isinstance(pattern, str):
                pattern = [{"LOWER": word.lower_} for word in tokenizer(pattern)]
            trial = Matcher(self.english.nlp.vocab, validate=True)
            try:
                trial.add(rule.name, [pattern])
                trial(self.english("word"))  # an unknown `_` is only missed when it is asked for
            except (ValueError, AttributeError, re.error) as error:
                reason = " ".join(str(error).split())
                raise SettingsError(f"rules: {rule.name}: {pattern}: {reason}") from None
            matcher.add(rule.name, [pattern])

    def find(self, pieces: Iterable[Prose], tracked: Callable[[str], bool]) -> Iterator[Found]:
        """What the rules find in each piece; `tracked` says whether git tracks a file. A text
        that is there more than once is read once."""
        pieces = [each for each in pieces if each.text.strip() and len(each.text) < LONGEST]
        texts = dict.fromkeys(each.text.replace("\n", " ") for each in pieces)
        docs = dict(zip(texts, self.english.nlp.pipe(texts), strict=True))
        steps = steps_in(each.text for each in pieces)
        for piece in pieces:
            doc = docs[piece.text.replace("\n", " ")]
            for span in self.spans(doc, piece.kind, steps, tracked):
                line = piece.line + piece.text.count("\n", 0, span.start_char)
                rule = self.rules[span.label_]
                # The model may take the end of a link's text for a part of the file's name.
                named = self.english.file_names(span.text) if rule.untracked else []
                yield Found(line, rule.name, f'"{(named or [span.text])[0]}" {rule.reason}')

    def spans(
        self, doc: Doc, kind: str, steps: set[str], tracked: Callable[[str], bool]
    ) -> Iterator[Span]:
        """The words of a text that a rule for this kind of text finds and nothing excuses."""
        found = [each for each in matches(self.banned, doc) if kind in self.rules[each.label_].in_]
        if not found:
            return
        excuses = [
            (each.label_, each.sent)
            for each in matches(self.excused, doc)
            if all(map(tracked, self.english.file_names(each.text)))
        ]
        names = dict.fromkeys(each.label_ for each in found)
        longest = (filter_spans(each for each in found if each.label_ == name) for name in names)
        for span in (span for spans in longest for span in spans):
            rule = self.rules[span.label_]
            counted = rule.numbered and any(each.text in steps for each in span)
            known = rule.untracked and all(map(tracked, self.english.file_names(span.text)))
            if not (counted or known or (span.label_, span.sent) in excuses):
                yield span
