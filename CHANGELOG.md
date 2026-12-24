# Changelog

Versions follow [Semantic Versioning](https://semver.org). A new check, or a check that finds more
than before, counts as a new feature.

## 1.0.0 - 2026-12-24

The first release.

- `kernel-commit-msg` checks the message of a commit against the style of the Linux kernel: its
  subject, its body, how it cites other commits, and what a reader of the history could not follow.
- `kernel-code-style` checks the Python that a commit adds: the size of its functions, its names,
  and what its comments, docstrings and strings say.
- `kernel-commit-msg fix` puts a draft into the style as far as that needs no judgement.
- A project changes the checks in `pyproject.toml` or in `.kernel-style.toml`.
