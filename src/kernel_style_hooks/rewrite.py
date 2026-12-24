"""Put the draft of a commit message into the style, as far as that needs no judgement."""

import re
import textwrap
from collections.abc import Iterator

from spacy.tokens import Doc, Span

from kernel_style_hooks.checks import UNKNOWN, Draft, Linter
from kernel_style_hooks.english import FILLER, English, is_code, parentheses, upper_first
from kernel_style_hooks.message import Piece
from kernel_style_hooks.phrases import steps_in

# How a sentence begins that tells of the commit, or of who made it, and not of the code.
OPENING = re.compile(r"(?:this \w+(?: will)?|i(?:'ve| have)?) ", re.IGNORECASE)
TELLING = {"this-commit", "first-person"}


def rewrite(linter: Linter, draft: Draft) -> tuple[str, list[str]]:
    """A draft put into the style, and what is left to do by hand, one line for each thing."""
    subject, left = subject_in_style(linter, draft)
    steps = steps_in(piece.text for piece in draft.pieces)
    pieces = (piece_in_style(linter, draft, piece, steps) for piece in draft.pieces)
    body = "\n".join(line for lines in pieces for line in lines).strip("\n")
    trailers = "\n".join(fixes_in_style(linter, line) for line in draft.trailers.split("\n"))
    text = "\n\n".join(filter(None, [subject, body, trailers]))
    known = words_of(linter.english, body)
    unsaid = [each for each in left if not words_of(linter.english, each) <= known]
    notes = [f'1: the subject has no room for "{each}"; say it in the body' for each in unsaid]
    return text, notes + linter.problems(linter.take_apart(text))


def subject_in_style(linter: Linter, draft: Draft) -> tuple[str, list[str]]:
    """The subject of a draft, and the phrases there is no room for in it."""
    if not draft.text or draft.by_git or linter.is_let_through(draft):
        return draft.title, []
    lead = draft.lead
    if linter.wrong_lead(draft) and (prefix := linter.prefix_for(draft)):
        lead = f"{prefix}: "
    room = linter.settings.subject_length - len(lead)
    summary, left = linter.english.fit(linter.in_style(draft.summary), room)
    return lead + summary, left


def piece_in_style(linter: Linter, draft: Draft, piece: Piece, steps: set[str]) -> Iterator[str]:
    """The lines of one piece of the body, after the blank lines that stood before it. They
    stay as they were where nothing is changed and each of them fits."""
    lines = draft.text.split("\n")
    own = [lines[number - 1] for number in piece.numbers]
    if piece.line > 1 and not lines[piece.line - 2]:
        yield ""
    text = " ".join(piece.lines)
    if piece.kind == "quoted":
        yield from own
        return
    changed = text
    for found, instead in reversed([*linter.miscited(text)]):
        changed = changed[: found.start()] + instead + changed[found.end() :]
    changed = without_pointers(linter, draft, changed, steps)
    changed = as_orders(linter, draft, changed)
    width = linter.settings.body_width
    if changed == text and max(map(len, own)) <= width:
        yield from own
        return
    yield from textwrap.wrap(
        changed,
        width,
        initial_indent=piece.mark,
        subsequent_indent=" " * len(piece.mark),
        break_long_words=False,
        break_on_hyphens=False,
    )


def fixes_in_style(linter: Linter, line: str) -> str:
    """A trailer, with the commit cited in full where it is a Fixes: line."""
    instead = linter.fixes(line) if line.startswith("Fixes:") else ""
    return instead if instead not in ("", UNKNOWN) else line


def without_pointers(linter: Linter, draft: Draft, text: str, steps: set[str]) -> str:
    """Prose without a parenthesis that only points to what the reader does not have: "rank the
    same on every machine (see step 3 of the plan)." is "rank the same on every machine."."""
    doc = linter.english(text)
    found = linter.phrases.spans(doc, "message", steps, draft.change.tracks)
    covered = {token.i for span in found if span.label_ not in TELLING for token in span}
    idle = covered | {
        token.i for token in doc if token.is_punct or token.like_num or token.lower_ in FILLER
    }
    spans = [{token.i for token in span} for span in parentheses(doc)]
    return leave_out(doc, set().union(*(span for span in spans if span <= idle and span & covered)))


def leave_out(doc: Doc, dropped: set[int]) -> str:
    """A text without some of its tokens, and with no blank left before what ends a clause."""
    out = ""
    for token in doc:
        if token.i in dropped:
            continue
        if token.i - 1 in dropped and token.is_punct and token.text != "(":
            out = out.rstrip()
        out += token.text_with_ws
    return out.rstrip()


def as_orders(linter: Linter, draft: Draft, text: str) -> str:
    """Prose with each sentence that tells what the change does turned into an order to the
    code: "Adds x and drops y.", "This commit adds x and drops y." and "I added x and dropped
    y." are "Add x and drop y."."""
    doc = linter.english(text)
    found = linter.phrases.spans(doc, "message", set(), draft.change.tracks)
    told = {span.start for span in found if span.label_ in TELLING}
    out = []
    for sentence in doc.sents:
        blank = sentence.text_with_ws[len(sentence.text) :]
        out.append(as_order(linter.english, sentence, sentence.start in told) + blank)
    return "".join(out)


def as_order(english: English, sentence: Span, told: bool) -> str:
    text = sentence.text
    if told and (opening := OPENING.match(text)):
        text = text[opening.end() :]
    verb = english.leading_verb(text)
    if verb is None or not (told or (verb.tag_ == "VBZ" and not english.is_imperative(verb))):
        return sentence.text
    return upper_first(english.in_imperative(verb))


def words_of(english: English, text: str) -> set[str]:
    """The words of a text that carry its meaning, each in its base form."""
    return {
        token.text.lower() if is_code(token) else token.lemma_.lower()
        for token in english(text)
        if is_code(token) or (token.is_alpha and not token.is_stop)
    }
