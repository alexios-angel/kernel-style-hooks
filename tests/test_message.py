"""Tests of how a commit message is taken apart."""

import pytest

from kernel_style_hooks.message import (
    clean,
    comment_mark,
    pieces,
    split_subject,
    split_trailers,
)

KEYS = {"fixes", "link", "cc"}
SCISSORS = "# ------------------------ >8 ------------------------"


def test_comments_and_extra_blank_lines_are_no_part_of_a_message() -> None:
    text = "\n\nparser: add x  \n\n\n# On branch main\nWhy.\r\n\n# Changes\n"
    assert clean(text, "#") == "parser: add x\n\nWhy."
    assert clean("#12 is fixed\n", "") == "#12 is fixed"


def test_what_is_below_the_scissors_is_no_part_of_a_message() -> None:
    text = f"parser: add x\n\nWhy.\n# Comment\n{SCISSORS}\n# Do not touch\ndiff --git a/x b/x\n"
    assert clean(text, "#") == "parser: add x\n\nWhy."
    # Where git keeps the comments, it still cuts at the scissors.
    assert clean(text, "") == "parser: add x\n\nWhy.\n# Comment"


@pytest.mark.parametrize(
    ("text", "setting", "mark"),
    [
        ("parser: add x\n\n; On branch main\n", ";", ";"),
        ("parser: add x\n\n// On branch main\n", "//", "//"),
        ("parser: add x\n\n; On branch main\n", "auto", ";"),
        ("#1 is fixed\n\n; Please enter\n;\n", "auto", ";"),
        (f"parser: add x\n{SCISSORS.replace('#', '%')}\ndiff\n", "auto", "%"),
        ("parser: add x\n\nWhy.\n", "auto", "#"),
    ],
)
def test_the_comment_mark_is_the_one_git_wrote(text: str, setting: str, mark: str) -> None:
    assert comment_mark(text, setting) == mark


@pytest.mark.parametrize(
    ("title", "lead"),
    [
        ("parser: add x", "parser: "),
        ("net: phy: add x", "net: phy: "),
        ("driver core: add x", "driver core: "),
        ("PM / devfreq: add x", "PM / devfreq: "),
        ("x86,fs/resctrl: add x", "x86,fs/resctrl: "),
        ("hwmon: (lm87) add x", "hwmon: (lm87) "),
        ("crypto: ccp - add x", "crypto: ccp - "),
        ("net/mlx5: RX, add x", "net/mlx5: RX, "),
        ("vfs: lookup_open(): add x", "vfs: lookup_open(): "),
        ("ipmi:ssif: add x", "ipmi:ssif: "),
        ("dts: imx9{1,3}-lino: add x", "dts: imx9{1,3}-lino: "),
        ("parser: add x: y", "parser: "),
        ("parser: the lexer is slow", "parser: "),
        ("Add x to the parser", ""),
        ("feat(parser): add x", ""),
        ("I have thought about this for a long while: add x", ""),
    ],
)
def test_a_subject_is_split_where_its_summary_begins(title: str, lead: str) -> None:
    found = split_subject(title, lambda text: text.startswith("add "))
    assert found == (lead, title.removeprefix(lead))


def test_trailers_are_the_last_paragraphs_with_nothing_else_in_them() -> None:
    body = "parser: add x\n\nWhy.\n\nNote: this is prose."
    trailers = 'Fixes: 0123456789ab ("parser: add y")\n\nCo-authored-by: A <a@example.com>'
    assert split_trailers(f"{body}\n\n{trailers}", KEYS) == (body, trailers)
    assert split_trailers(body, KEYS) == (body, "")


@pytest.mark.parametrize(
    "paragraph",
    [
        "Fixes #12",
        "Assisted-by: some tool",
        "Patchwork: https://example.com/1\nSigned-off-by: A <a@example.com>",
        "Reported-by: A <a@example.com>\n[ ab: reword the subject and\n  the body ]\nCc: list",
        "(cherry picked from commit 0123456789abcdef0123456789abcdef01234567)",
    ],
)
def test_forms_of_trailers(paragraph: str) -> None:
    assert split_trailers(f"parser: add x\n\n{paragraph}", KEYS) == ("parser: add x", paragraph)


def test_a_body_is_read_as_paragraphs_items_and_quoted_lines() -> None:
    message = """parser: add x

One paragraph
goes on.
- an item
  goes on
- another
    $ quoted --in a list is part of it

Then the output:
    $ make
[   12.345678] a log
> a reply
```
- in a fence

still in it
```
1. a step"""
    found = [(piece.kind, piece.line, piece.text) for piece in pieces(message)]
    assert found == [
        ("text", 3, "One paragraph\ngoes on."),
        ("item", 5, "- an item\ngoes on"),
        ("item", 7, "- another\n$ quoted --in a list is part of it"),
        ("text", 10, "Then the output:"),
        (
            "quoted",
            11,
            "    $ make\n[   12.345678] a log\n> a reply\n```\n- in a fence\n\nstill in it\n```",
        ),
        ("item", 19, "1. a step"),
    ]
