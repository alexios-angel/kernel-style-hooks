"""The checks of a commit message, which gitlint runs."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

import pygit2
from gitlint import rules
from gitlint.config import LintConfig, RuleCollection
from gitlint.git import GitCommit, GitCommitMessage, GitContext
from gitlint.lint import GitLinter
from pygit2.enums import RepositoryState

from kernel_style_hooks import message as parts
from kernel_style_hooks.english import English, upper_first
from kernel_style_hooks.phrases import Phrases, Prose
from kernel_style_hooks.repository import Change, find_commit
from kernel_style_hooks.settings import MESSAGE_CHECKS, Settings

# The subjects that git writes itself.
MERGE = re.compile(r"Merge (?:branch|branches|tag|commit|pull request|remote-tracking branch)\b")
REVERT = re.compile(r'(?:Revert|Reapply) "')
FIXUP = re.compile(r"(?:fixup|squash|amend)! ")
# "feat(parser)!: ", which says what kind of change it is, and in parentheses where.
KIND = re.compile(r"(?P<kind>[\w-]+)(?P<scope>\([^()]*\))?(?P<breaking>!)?: +")
# The number of a pull request, which GitHub puts after the subject of a squashed commit.
PULL_REQUEST = re.compile(r" \(#\d+\)$")
# A commit named by its id, with the subject it is cited by.
COMMIT = re.compile(
    r'(?:\b(?P<word>commit)\s+)?\b(?P<id>[0-9a-f]{7,40})\b(?:\s+\("(?P<subject>.*?)"\))?',
    re.IGNORECASE | re.DOTALL,
)
CITED = re.compile(r'[0-9a-f]{12,40} \(".+"\)')
# What git writes before a whole id: "This reverts commit", "reversing changes made to".
BY_GIT = re.compile(r"(?:\b(?:reverts|reapplies)|\bchanges\s+made\s+to)\s+$")
# What a Fixes: line may name besides a commit: an issue, or an address.
ISSUE = re.compile(r"[\w./-]*#\d+|[A-Z][A-Z0-9]*-\d+|https?://\S+")
# What to write in one whose commit is not known.
UNKNOWN = 'Fixes: <12 digits of its id> ("<its subject>")'


@dataclass(frozen=True)
class Draft:
    """A commit message taken apart, and the change it describes. `lead` is the prefix with its
    colon and blank, "" where there is none."""

    text: str
    lead: str
    summary: str
    pieces: list[parts.Piece]
    trailers: str
    change: Change

    @property
    def title(self) -> str:
        return self.lead + self.summary

    @property
    def by_git(self) -> bool:
        """Whether git wrote the subject, and so its own words stand in it."""
        return bool(REVERT.match(self.title))


class Context(GitContext):
    """What gitlint tells a check of the commit besides its message."""

    def __init__(self, draft: Draft) -> None:
        super().__init__()
        self.draft = draft


class Linter:
    """The checks of a repository's settings, for one message after another."""

    def __init__(self, repo: pygit2.Repository, settings: Settings) -> None:
        self.repo = repo
        self.settings = settings
        self.english = English(
            settings.verbs, settings.names, settings.code_words, settings.file_extensions
        )
        self.phrases = Phrases(settings, self.english)
        self.trailers = {key.lower() for key in settings.trailers}

    def take_apart(self, text: str, commit: pygit2.Commit | None = None) -> Draft:
        """The parts of a message: that of a commit, or one for what is staged."""
        body, trailers = parts.split_trailers(text, self.trailers)
        title = text.partition("\n")[0].strip()
        lead, summary = parts.split_subject(title, self.begins_with_a_verb)
        if not lead and (kind := KIND.match(title)):
            lead, summary = kind[0], title[kind.end() :]
        change = Change(self.repo, self.settings, commit)
        return Draft(text, lead, summary, parts.pieces(body), trailers, change)

    def begins_with_a_verb(self, text: str) -> bool:
        return self.english.leading_verb(text) is not None

    def is_merge(self, draft: Draft) -> bool:
        """Whether a merge is described, by git's own words or those of who made it."""
        commit = draft.change.commit
        if commit is not None:
            return len(commit.parents) > 1
        return self.repo.state() == RepositoryState.MERGE or bool(MERGE.match(draft.title))

    def is_let_through(self, draft: Draft) -> bool:
        """Whether a message is not checked: that of a merge, and that of a commit about to be
        made to be folded into another, which is not kept."""
        folded = draft.change.commit is None and FIXUP.match(draft.title)
        return bool(folded) or self.is_merge(draft)

    def problems(self, draft: Draft) -> list[str]:
        """What is wrong with a message, one line for each problem."""
        if self.is_let_through(draft):
            return []
        config = LintConfig()
        config.rules = RuleCollection(CHECKS if draft.text else [EmptyMessage], {"linter": self})
        config.ignore = list(self.settings.disable)
        if draft.by_git:
            config.ignore += [name for name in MESSAGE_CHECKS if name.startswith("subject-")]
        for kind in ("merge", "revert", "fixup", "fixup_amend", "squash"):
            setattr(config, f"ignore_{kind}_commits", False)
        title, _, body = draft.text.partition("\n")
        context = Context(draft)
        said = GitCommitMessage(context, draft.text, draft.text, title, body.split("\n"))
        violations = GitLinter(config).lint(GitCommit(context, said))
        return [f"{each.line_nr}: {each.rule_id}: {each.message}" for each in violations]

    def wrong_lead(self, draft: Draft) -> str:
        """What is wrong with how a subject begins, before its summary; "" for nothing."""
        if not draft.lead:
            return "the subject does not say what part of the tree changes"
        kind = KIND.match(draft.lead)
        if kind is None:
            return ""
        known = kind["kind"].lower() in self.settings.kinds
        if kind["scope"] or kind["breaking"] or (known and not draft.change.has_part(kind["kind"])):
            return f'"{kind[0].rstrip(": ")}" is a kind of change, not a part of the tree'
        return ""

    def prefix_for(self, draft: Draft) -> str:
        """The prefix a subject should have, without its colon: the one that stands after the
        kind of change it gives, the scope it gives in parentheses where the tree has a part of
        that name, or the part of the tree the change is in."""
        kind = KIND.match(draft.lead)
        after = draft.lead[kind.end() :].rstrip(": ") if kind else ""
        scope = (kind["scope"] or "").strip("()") if kind else ""
        return after or (scope if draft.change.has_part(scope) else "") or draft.change.prefix

    def in_style(self, summary: str) -> str:
        """A summary with its verb in the imperative and in the case the settings ask for, and
        without a period at its end."""
        verb = self.english.leading_verb(summary)
        case = self.settings.summary_case
        if verb is not None:
            capital = case == "upper" or (case == "any" and summary[:1].isupper())
            summary = self.english.in_imperative(verb)
            summary = upper_first(summary) if capital else summary
        return summary.rstrip(".")

    def miscited(self, text: str) -> Iterator[tuple[re.Match[str], str]]:
        """Each commit of the repository that a text names other than by its id and subject,
        with the way to cite it."""
        for found in COMMIT.finditer(text):
            if BY_GIT.search(text, 0, found.start()):
                continue
            commit = find_commit(self.repo, found["id"])
            if commit is None or not str(commit.id).startswith(found["id"].lower()):
                continue  # a number, a tag such as 20260131, or a commit of another repository
            subject = subject_of(commit)
            given = " ".join((found["subject"] or "").split())
            if len(found["id"]) < 12 or given != subject:
                word = found["word"] or "commit"
                yield found, f'{word} {str(commit.id)[:12]} ("{subject}")'

    def fixes(self, line: str) -> str:
        """What to write for a line that begins with "Fixes:", which tools read as the commit
        with the bug; "" when it is right as it is."""
        named = line.removeprefix("Fixes:").strip()
        if named and all(ISSUE.fullmatch(each) for each in re.split(r"[, ]+", named)):
            return ""
        for _, instead in self.miscited(named):
            return "Fixes:" + instead.removeprefix("commit")
        return "" if CITED.fullmatch(named) else UNKNOWN


def subject_of(commit: pygit2.Commit) -> str:
    """A commit's first paragraph on one line, which is what git shows as its subject."""
    return " ".join(text_of(commit).strip().partition("\n\n")[0].split())


def text_of(commit: pygit2.Commit) -> str:
    """A commit's message, whatever its encoding is."""
    try:
        return commit.raw_message.decode(commit.message_encoding or "utf-8", "replace")
    except LookupError:
        return commit.raw_message.decode("utf-8", "replace")


class Check(rules.CommitRule):
    """One check. `problems` gives each line of a message with something wrong on it, and what
    to say of it."""

    linter: Linter

    def __init_subclass__(cls) -> None:
        cls.name = cls.id  # gitlint finds a rule by either

    def validate(self, commit: GitCommit) -> list[rules.RuleViolation]:
        assert isinstance(commit.context, Context)
        found = self.problems(commit.context.draft)
        return [rules.RuleViolation(self.id, said, None, line) for line, said in found]

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        raise NotImplementedError


class EmptyMessage(Check):
    """There is a message."""

    id = "empty-message"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        if not draft.text:
            yield 1, "the message is empty but for comments; write a subject and a body"


class SubjectPrefix(Check):
    """The subject begins with the part of the tree that changes."""

    id = "subject-prefix"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        if wrong := self.linter.wrong_lead(draft):
            prefix = self.linter.prefix_for(draft)
            instead = f'"{prefix}: "' if prefix else 'that part, as in "parser: add x"'
            yield 1, f"{wrong}; begin with {instead}"


class SubjectImperative(Check):
    """The summary begins with a verb in the imperative."""

    id = "subject-imperative"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        verb = self.linter.english.leading_verb(draft.summary)
        if verb is None:
            wrong = "the summary does not begin with a verb"
            yield 1, f'{wrong}; say what the change does to the code, as in "add x" or "fix y"'
        elif not self.linter.english.is_imperative(verb):
            word = draft.summary[verb.idx - len("I ") :][: len(verb)]
            instead = self.linter.in_style(draft.summary)
            yield 1, f'"{word}" is not in the imperative; write "{instead}"'


class SubjectCase(Check):
    """The summary begins in the case the settings ask for."""

    id = "subject-case"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        case = self.linter.settings.summary_case
        first = draft.summary[:1]
        wrong = {"lower": first.isupper(), "upper": first.islower(), "any": False}[case]
        if wrong and self.linter.begins_with_a_verb(draft.summary):
            instead = self.linter.in_style(draft.summary)
            yield 1, f'the summary does not begin in {case} case; write "{instead}"'


class SubjectLength(Check):
    """The subject fits on a line of the history."""

    id = "subject-length"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        title = PULL_REQUEST.sub("", draft.title)
        room = self.linter.settings.subject_length
        if len(title) <= room:
            return
        _, left = self.linter.english.fit(draft.summary, room - len(draft.lead))
        details = f'"{left[0]}"' if left else "the details"
        yield 1, f"{too_long('the subject', len(title), room)}; move {details} to the body"


class SubjectPeriod(Check):
    """The subject has no period at its end."""

    id = "subject-period"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        if draft.title.endswith("."):
            yield 1, "the subject ends with a period; leave it out"


class BlankLine(Check):
    """A blank line stands between the subject and the body."""

    id = "blank-line"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        if draft.text.split("\n")[1:2] not in ([], [""]):
            yield 2, "the subject runs on into the body; put a blank line after it"


class BodyMissing(Check):
    """There is a body, which trailers alone are not."""

    id = "body-missing"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        if not draft.pieces:
            yield 2, "there is no body; say why the change is made, and what it does about that"


class BodyWidth(Check):
    """The lines of the body are wrapped, but for a trailer, what is quoted, and a word that
    has no room on a line of its own."""

    id = "body-width"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        width = self.linter.settings.body_width
        lines = draft.text.split("\n")
        prose = (each for each in draft.pieces if each.kind != "quoted")
        for number in (at for each in prose for at in each.numbers):
            line = lines[number - 1]
            if runs_over(line, width) and not parts.is_trailer(line, self.linter.trailers):
                wrong = too_long("the line", len(line), width)
                yield number, f"{wrong}; wrap it, or indent it by four spaces if it is output"


class CommitCitation(Check):
    """Another commit is cited by its id and its subject, so that it can be found although the
    history is rewritten, and a reader need not look it up."""

    id = "commit-citation"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        for number, line in enumerate(draft.text.split("\n"), start=1):
            if line.startswith("Fixes:") and (instead := self.linter.fixes(line)):
                yield number, f'"{line}" does not name a commit as tools read it; write {instead}'
        for piece in draft.pieces:
            if piece.kind == "quoted" or piece.lines[0].startswith("Fixes:"):
                continue
            for found, instead in self.linter.miscited(piece.text):
                line = piece.line + piece.text.count("\n", 0, found.start("id"))
                yield line, f'"{found["id"]}" is not enough to cite a commit; write {instead}'


class UnfoldedFixup(Check):
    """No commit is left that was made to be folded into another."""

    id = "unfolded-fixup"

    def problems(self, draft: Draft) -> Iterator[tuple[int, str]]:
        if FIXUP.match(draft.title):
            yield 1, "this commit is to be folded into another; run git rebase --autosquash"


class ProseRules(Check):
    """Nothing is said that a rule of the settings is against."""

    id = "prose"

    def validate(self, commit: GitCommit) -> list[rules.RuleViolation]:
        assert isinstance(commit.context, Context)
        draft = commit.context.draft
        prose = [] if draft.by_git else [Prose("message", 1, draft.title)]
        read = (each for each in draft.pieces if each.kind != "quoted")
        prose += [Prose("message", each.line, each.text) for each in read]
        found = self.linter.phrases.find(prose, draft.change.tracks)
        return [rules.RuleViolation(each.rule, each.said, None, each.line) for each in found]


def runs_over(line: str, width: int) -> bool:
    """Whether a line is too long, and would be shorter if it were wrapped: an address and a
    word that is longer than the line stay whole."""
    words = [each for each in line.split() if "://" not in each and len(each) <= width]
    return min(len(line), len(" ".join(words))) > width


def too_long(what: str, length: int, room: int) -> str:
    return f"{what} has {length} characters, {length - room} too many"


CHECKS = [
    EmptyMessage,
    SubjectPrefix,
    SubjectImperative,
    SubjectCase,
    SubjectLength,
    SubjectPeriod,
    BlankLine,
    BodyMissing,
    BodyWidth,
    CommitCitation,
    UnfoldedFixup,
    ProseRules,
]
