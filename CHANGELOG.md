# Changelog

Versions follow [Semantic Versioning](https://semver.org). A new check, or a check that finds more
than before, counts as a new feature.

## 1.1.0 - 2026-12-26

- `kernel-code-style` reads C, C++, Java and Rust too, and a project can add any other language with
  a table in its settings, or change one of these.
- One line that cannot be read no longer refuses a file: it is passed over, and the rest is checked.
  `unreadable` now says that most of a file cannot be read.
- `kernel-code-style check` says so when no file it is given is code, and no longer reads each as
  Python.
- The prefix that `kernel-commit-msg` suggests leaves out `com` and `org` in front of a Java package,
  and names a `Cargo.toml` or a `Makefile` by its folder.
- [tree-sitter](https://tree-sitter.github.io) takes the place of LibCST. Nothing that the hooks
  use has to be built any more, with any Python and on any system that they support.

## 1.0.0 - 2026-12-24

The first release.

- `kernel-commit-msg` checks the message of a commit against the style of the Linux kernel: its
  subject, its body, how it cites other commits, and what a reader of the history could not follow.
- `kernel-code-style` checks the Python that a commit adds: the size of its functions, its names,
  and what its comments, docstrings and strings say.
- `kernel-commit-msg fix` puts a draft into the style as far as that needs no judgement.
- A project changes the checks in `pyproject.toml` or in `.kernel-style.toml`.
