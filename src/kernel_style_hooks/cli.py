"""What the two commands share: how they end, and what they say when they are used wrongly."""

import io
import sys
from collections.abc import Callable


class UsageError(Exception):
    """What is wrong with what a command was asked, or with its settings, in one line."""


def run(command: str, action: Callable[[], int]) -> int:
    """The exit status of an action: its own, or 2 where the command was used wrongly."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):  # Windows may have another encoding
            stream.reconfigure(encoding="utf-8")
    try:
        return action()
    except UsageError as error:
        print(f"{command}: {error}", file=sys.stderr)
        return 2
