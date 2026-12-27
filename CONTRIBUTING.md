# Contributing

You need [uv](https://docs.astral.sh/uv/) and git. Then:

```sh
uv sync
uv run pre-commit install
uv run pytest
```

The tests start git and install the hooks with pre-commit, so they take a few minutes and need the
network the first time.

Before you open a pull request, run what CI runs:

```sh
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
uv run kernel-code-style check
```

The repository uses its own two hooks, so your commits are held to the style they check: one logical
change each, a subject with the part of the tree in front, and a body that says why.

- **A false alarm** is a bug. Open an issue with the message or the code, and what the hook said.
- **A new verb, name or rule** belongs in
  [`defaults.toml`](src/kernel_style_hooks/defaults.toml), if it suits any project. Add a sentence
  it finds and one it must not find to the tests.
- **A new language** belongs in [`languages.toml`](src/kernel_style_hooks/languages.toml), if many
  projects use it; any other can be added in the settings of a project. Pin its grammar in
  `pyproject.toml`, since another version may give a part of the syntax another name. Then give it
  a row in each table of `tests/test_languages.py`: they hold a program with its measures, every
  kind of block, and every way to define a name.
- **A new check** needs a source in the kernel's documents. Say which in the pull request, and say
  the rule in your own words: those documents are under the GPL-2.0, and this project is under MIT.
