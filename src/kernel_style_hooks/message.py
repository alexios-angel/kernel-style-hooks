"""A commit message taken apart: its subject, the pieces of its body, and its trailers."""

import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, field

# How the line ends that `git commit -v` puts above the change it shows in the editor.
SCISSORS = " ------------------------ >8 ------------------------"
# The characters git picks from when core.commentChar is "auto".
AUTOMATIC = "#;@!$%^&|:"

# A prefix with its colon: "net: ", "driver core: ", "drm/i915: ", "bpf, sockmap: ". One may
# stand inside another ("net: phy: add x"), and a name between it and the summary: "hwmon: (lm87)
# add x", "crypto: ccp - add x", "net/mlx5: RX, add x".
PART = r"[\w.,/+#@*&|{}\[\]-]"
WORD = rf"[\w.@{{]{PART}*(?::{PART}+)*(?:\(\))?"
PREFIX = re.compile(rf"{WORD}(?: (?:/ )?{WORD}){{0,3}}: +")
ASIDE = re.compile(rf"\([^()]+\):? +|{WORD}(?: -|(?<=,)) +")
# "Key: value", or the "Fixes #12" that GitHub reads.
TRAILER = re.compile(r"(?P<key>[A-Za-z][\w-]*)(?:: *| (?=#\d|https?://))\S.*")
CHERRY_PICK = "(cherry picked from commit "

ITEM = re.compile(r"(?P<indent> *)(?:[-*+•]|\d{1,2}[.)]|\(\d{1,2}\)) +(?=\S)")
FENCE = re.compile(r" *(?:```|~~~)")
# What begins a line that is quoted as it was printed: a blank, the mark of a reply or a table,
# a prompt, or the time in a log.
QUOTED = re.compile(r"\s|[>|]|\$ |\[ *\d+\.\d+\]|\d{4}-\d\d-\d\d[T ]\d\d:")


@dataclass
class Piece:
    """A piece of a body: a paragraph of "text", an "item" of a list, or "quoted" lines.
    `line` is the line of the message it begins on, and `mark` what an item begins with."""

    kind: str
    line: int
    mark: str = ""
    lines: list[str] = field(default_factory=list)

    @property
    def numbers(self) -> range:
        """The lines of the message it is on."""
        return range(self.line, self.line + len(self.lines))

    @property
    def text(self) -> str:
        return " ".join([*self.mark.split(), "\n".join(self.lines)])


def comment_mark(text: str, setting: str) -> str:
    """What begins a comment in the file git's editor left, by git's core.commentChar."""
    if setting != "auto":
        return setting
    last = text.partition(SCISSORS)[0].rstrip().rpartition("\n")[2][:1]
    return last if last and last in AUTOMATIC else "#"


def clean(text: str, comment: str = "") -> str:
    """The message git makes of the file its editor left: without the comments, the change
    below the scissors line, the blanks that end a line, and the blank lines at either end or
    after another."""
    kept: list[str] = []
    for line in map(str.rstrip, text.split("\n")):
        if line.endswith(SCISSORS):
            break
        if comment and line.startswith(comment):
            continue
        if line or (kept and kept[-1]):
            kept.append(line)
    return "\n".join(kept).rstrip("\n")


def split_subject(title: str, is_summary: Callable[[str], bool]) -> tuple[str, str]:
    """A subject's prefix, with its colon and blank ("" when it has none), and its summary. Of
    prefixes that stand one inside another all are taken, up to where `is_summary` says that a
    summary begins."""

    def begins(at: int) -> bool:
        # A word before another colon is one more prefix, although it may be a verb too.
        return not re.match(r"[\w-]+: ", title[at:]) and is_summary(title[at:])

    split = 0
    while found := PREFIX.match(title, split):
        split = found.end()
        aside = ASIDE.match(title, split)
        start = next(filter(begins, [split, aside.end() if aside else split]), None)
        if start is not None:
            return title[:start], title[start:]
    return title[:split], title[split:]


def is_trailer(line: str, keys: Collection[str]) -> bool:
    """Whether a line is surely a trailer: its key has a dash in it, or is one of `keys`, which
    are in lower case."""
    found = TRAILER.fullmatch(line)
    if found is None:
        return line.startswith(CHERRY_PICK)
    return "-" in found["key"] or found["key"].lower() in keys


def holds_trailers(paragraph: str, keys: Collection[str]) -> bool:
    """Whether a paragraph is one of trailers: one line surely is, and each of the others has
    the form of one, goes on with the one before it, or is a note in brackets, as the kernel's
    maintainers leave them: "[ ab: reword the subject ]"."""
    lines = paragraph.split("\n")
    return any(is_trailer(line, keys) for line in lines) and all(
        TRAILER.fullmatch(line) or line[:1] in (" ", "\t", "[", "(") for line in lines
    )


def split_trailers(message: str, keys: Collection[str]) -> tuple[str, str]:
    """A message without the paragraphs of trailers at its end, and those."""
    trailers: list[str] = []
    while True:
        text, _, last = message.rpartition("\n\n")
        if not text or not holds_trailers(last, keys):
            return message, "\n\n".join(trailers)
        message = text
        trailers.insert(0, last)


def kind_of(line: str, before: Piece | None) -> str:
    """The kind of piece a line is in, after the piece `before` (None after a blank line). A
    line indented below an item of a list goes on with it."""
    in_list = before is not None and before.kind == "item"
    item = ITEM.match(line)
    if item and (in_list or len(item["indent"]) < 4):
        return "item"
    if in_list and line.startswith(" "):
        return "item"
    return "quoted" if QUOTED.match(line) else "text"


def pieces(message: str) -> list[Piece]:
    """The pieces of a message's body, in order; what stands between two fences is quoted."""
    found: list[Piece] = []
    piece: Piece | None = None
    fenced = False
    for number, line in enumerate(message.split("\n")[1:], start=2):
        fence = bool(FENCE.match(line))
        if not (fenced or fence or line):
            piece = None
            continue
        kind = "quoted" if fenced or fence else kind_of(line, piece)
        fenced ^= fence
        mark = found_mark[0] if kind == "item" and (found_mark := ITEM.match(line)) else ""
        if piece is None or piece.kind != kind or mark:
            piece = Piece(kind, number, mark)
            found.append(piece)
        piece.lines.append(line if kind == "quoted" else line[len(mark) :].strip())
    return found
