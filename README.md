<h1 align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset=".github/banner.png">
    <img src=".github/banner.gif" width="100%" alt='kernel-style-hooks: Git hooks that read your commit like a strict stranger. "Implemented step 3 of PLAN.md as requested" gets a red "I don&#39;t have your plan". "download: try again when the server is busy" gets "now I get it".'>
  </picture>
</h1>

**Two git hooks for commits that a stranger can follow, whether a person wrote them or an AI agent.
One reads the message and one the code, and both say what to do better.**

[![CI](https://github.com/alexios-angel/kernel-style-hooks/actions/workflows/ci.yml/badge.svg)](https://github.com/alexios-angel/kernel-style-hooks/actions/workflows/ci.yml)
[![Python 3.11 to 3.15](https://img.shields.io/badge/Python-3.11%20to%203.15-blue)](#install)
[![pre-commit](https://img.shields.io/badge/pre--commit-hooks-blue)](https://pre-commit.com)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

A hook is a program that git starts before it takes a commit. These two go by the rules of the Linux
kernel, and [one small file](#install) switches them on.

What would they say about your own last ten commits? You can ask them in any repository. It takes
[uv](https://docs.astral.sh/uv/) and one command, and nothing in the repository changes:

```sh
uvx --python 3.13 --from git+https://github.com/alexios-angel/kernel-style-hooks@v1.1.0 \
  kernel-commit-msg lint HEAD~10..HEAD
```

In this repository the answer is `commits checked: 10, with problems: 0`. Don't worry if yours is
longer: each line of it says what to write instead.

## Before and after

An AI agent has worked from a plan and a chat. It commits with this message:

```text
Implemented step 3 of PLAN.md as requested

This commit adds a retry loop to the download function, per your feedback, so that it doesnt fail when the server is busy.
```

The hook sends it back. Each line says where, which check, what is wrong, and what to write instead:

```text
1: chat-leftover: "as requested" is left over from a conversation the reader was not in; say what was wanted, and why
1: plan-step: "step 3" points into a plan the reader does not have; say what it does instead
1: subject-imperative: "Implemented" is not in the imperative; write "Implement step 3 of PLAN.md as requested"
1: subject-prefix: the subject does not say what part of the tree changes; begin with "download: "
1: untracked-file: "PLAN.md" is not in this repository; say what it says instead
3: body-width: the line has 122 characters, 47 too many; wrap it, or indent it by four spaces if it is output
3: chat-leftover: "per your feedback" is left over from a conversation the reader was not in; say what was wanted, and why
3: contraction: "doesnt" has no apostrophe; write the contraction with it, or as two words
3: this-commit: "This commit adds" describes the commit; tell the code what to do, as in "add x", not "this commit adds x"
```

The agent reads the list, as a person would, and writes what a stranger needs to know. This passes:

```text
download: try again when the server is busy

A server that answered "503 Busy" once ended the whole run, although it
is mostly back within seconds. Try three times, and wait twice as long
after each answer.
```

## Why you may like them

- **They say what to write, not only what is wrong.** So an agent can mend its commit alone, and you
  don't have to explain the same thing twice.
- **They leave your old code alone.** Only what a commit adds is checked. You can begin today, in a
  project of any age.
- **They work on your computer, and ask no AI service.** The rules are lists that you can read, and a
  small model of English finds the verbs. The same message gets the same answer every time.
- **They know more than one language.** The code may be in C, C++, Java, Python or Rust, and you can
  [add others](#other-languages). Messages are checked in any repository.
- **They need no settings,** and nearly everything [can be set](#configuration).

They check how a commit is written. Whether it is right, they can't know.

**Contents:** [Install](#install) | [With AI agents](#use-with-ai-coding-agents) |
[When you don't agree](#when-you-dont-agree) | [What is checked](#what-is-checked) |
[In CI](#use-in-ci) | [Configuration](#configuration) | [Limits](#limits) |
[Contributing](#contributing)

## Install

The hooks are run by [pre-commit](https://pre-commit.com), version 3.2 or newer, with Python 3.11 to
3.15. If you don't have it yet: `uv tool install pre-commit`, or `pipx install pre-commit`.

1. Put this into a file `.pre-commit-config.yaml` at the top of your repository:

   ```yaml
   default_install_hook_types: [pre-commit, commit-msg]
   repos:
     - repo: https://github.com/alexios-angel/kernel-style-hooks
       rev: v1.1.0
       hooks:
         - id: kernel-commit-msg
         - id: kernel-code-style
   ```

2. Run this, once in each clone:

   ```sh
   pre-commit install
   ```

That is all. Your next commit is checked. It takes longer than the ones after it, because pre-commit
fetches the hooks first.

If you have such a file already, add its first line too, and run the command again. Without that line,
pre-commit installs no hook for messages. Each of the two hooks also works without the other.

pre-commit keeps the two commands to itself. To run them by hand too, install them with
[uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io):

```sh
uv tool install --python 3.13 git+https://github.com/alexios-angel/kernel-style-hooks@v1.1.0
```

## Use with AI coding agents

An agent sees the list like any other error, and can act on each line. Tell it to, in `AGENTS.md`
or `CLAUDE.md`:

```markdown
## Commits

- Hooks check each commit against the style of the Linux kernel. When a commit is refused, read
  every line of the list, fix the message or the code, and commit again. Never use `--no-verify`.
- Write for a reader who has this repository and nothing else. Name no step of a plan, no file
  that git does not track, and nothing that was said in the conversation.
- Say why the change is made, and then what it does, as an order to the code: "add x".
- One logical change to a commit. Do not add a `Signed-off-by` line.
```

Where the commands are installed by hand, an agent can also put a draft in a file and run
`kernel-commit-msg fix <file>`. It prints the draft with what needs no judgement put right, and
lists the rest.

The kernel has a page of its own on [AI coding assistants][ai]. It holds them to the same process as
everybody else, does not let them add `Signed-off-by`, and leaves the review and the responsibility
to the person who submits the work. These hooks do not do that part for you: they check how a commit
is written, not whether it is right.

## When you don't agree

| What happens | What helps |
| --- | --- |
| A good verb is refused: `the summary does not begin with a verb` | Add it to [`verbs`](#configuration). |
| `"feat" is a kind of change, not a part of the tree` | The kernel puts the part of the tree there. To keep [Conventional Commits](https://www.conventionalcommits.org) such as `feat: ...`, put `subject-prefix` into `disable`. The other checks still work. |
| `there is no body; say why the change is made` | A message of one line doesn't say why. If your project wants such commits, put `body-missing` into `disable`. |
| A name or a word of your project is refused | Look at `names`, `code-words`, `allowed-names` and `exempt` in the [configuration](#configuration). |
| A commit has to go through now | `SKIP=kernel-commit-msg git commit`, or `SKIP=kernel-code-style git commit` |
| Messages aren't checked at all | The line `default_install_hook_types` is missing, or `pre-commit install` hasn't run since it came. |
| `requires a different Python` | pre-commit runs hooks with its own Python. Add `language_version: python3.13` to both hooks, with a version that you have. |
| `pre-commit run --all-files` finds nothing in the code | The hook looks at what is staged. Run `kernel-code-style check` for all files. |

A false alarm is a bug. Please [open an issue](https://github.com/alexios-angel/kernel-style-hooks/issues)
with the message or the code, and with what the hook said.

## What is checked

The rules come from two documents of the kernel, [Submitting patches][patches] and [Coding
style][style].

`kernel-commit-msg` checks the message of a commit:

| Check | What it asks for |
| --- | --- |
| `subject-prefix` | The subject begins with the part of the tree that changes: `parser: add x`. `feat:` and `fix(parser):` name a kind of change instead. |
| `subject-imperative` | The rest of the subject begins with a verb, as an order to the code: "add x", not "added x" or "adds x". |
| `subject-length` | The subject has at most 75 characters. |
| `subject-period` | The subject has no period at its end. |
| `subject-case` | The verb begins in lower or in upper case. Off until you choose one with `summary-case`. |
| `blank-line` | A blank line follows the subject. |
| `body-missing` | A body says why the change is made. Trailers alone are no body. |
| `body-width` | A line of the body has at most 75 characters. A link, a quoted log, an indented or fenced block and a trailer may be longer. |
| `commit-citation` | Another commit is named by 12 digits of its id and its subject, in the body and in a `Fixes:` line. |
| `plan-step` | No "step 3", "phase 2", "task #7" or "per the plan". |
| `section-number` | No "section 4.2", unless the document it is in is named. |
| `untracked-file` | No `.md` file that git does not track. |
| `chat-leftover` | No "as requested", "as discussed", "per your feedback" or "the user asked". |
| `this-commit` | No "this commit adds x". |
| `first-person` | No "I added x". |
| `contraction` | No "dont" for "don't". |
| `empty-message` | There is a message. |
| `unfolded-fixup` | No `fixup!` commit is left in a range. You can still make one. |

The kernel asks that the description of a change be "self-contained". `plan-step`,
`section-number`, `untracked-file` and `chat-leftover` are this project's reading of that for work
that is done from a plan or in a chat, and go further than the kernel's own text. `contraction` is
this project's own.

Comments, the diff of `git commit -v`, the message of a merge, and the subject git writes for a
revert are left alone. So are trailers such as `Co-authored-by` and `Assisted-by`.

`kernel-code-style` checks the code that a commit adds. Code that was there before is left alone:
only the added lines count, and the functions that are new or grow further past a limit. The checks
are the same for every language, but for the two that say so.

| Check | What it asks for |
| --- | --- |
| `long-function` | A function has at most 48 lines, which is two screens of 24. |
| `deep-indentation` | A function has at most 3 levels of indentation. |
| `many-locals` | A function has at most 10 local variables. |
| `chained-assignment` | One assignment to a line, so no `a = b = 0`. |
| `mixed-case` | Names in lower case: `get_thing`, not `getThing`. Names of classes are left alone. Not for Java, whose own library has its names in mixed case. |
| `retired-term` | No "slave", "blacklist" or "whitelist" in names, comments and strings. |
| `contraction` | No "dont" in comments, docstrings and strings. |
| `modeline` | No settings of an editor in comments. |
| `section-number`, `untracked-file`, `chat-leftover` | As in a message, for comments and docstrings. |
| `unreadable` | Most of the file can be read as what its name says it is. Not for C and C++, where macros hide much of a file. |

## Use in CI

The hooks run on the machine of whoever commits, and can be left out there. Run the same checks on
the commits of a pull request:

```yaml
name: Style
on: pull_request
permissions:
  contents: read
jobs:
  style:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0
          persist-credentials: false
      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
      - env:
          BASE: origin/${{ github.base_ref }}
          HOOKS: git+https://github.com/alexios-angel/kernel-style-hooks@v1.1.0
        run: |
          uvx --from "$HOOKS" kernel-commit-msg lint "$BASE..HEAD"
          uvx --from "$HOOKS" kernel-code-style check --since "$BASE"
```

`fetch-depth: 0` fetches the commits to compare with. The commands exit with 0 when all is well,
with 1 when there are problems, and with 2 when they are used wrongly:

```text
kernel-commit-msg lint [<revisions>...]       check commits, and each one of a range A..B
kernel-commit-msg lint --message <file>       check the message in a file
kernel-commit-msg fix <file>                  print a draft put into the style
kernel-code-style check [<path>...]           check these files, or all that git tracks
kernel-code-style check --staged              check what the staged change adds
kernel-code-style check --since <revision>    check what was added since a branch or a commit
```

## Configuration

Nothing needs to be configured. To change something, write it in the table
`[tool.kernel-style-hooks]` of `pyproject.toml`:

```toml
[tool.kernel-style-hooks]
subject-length = 60
summary-case = "lower"
verbs = ["frobnicate"]
disable = ["body-missing"]
exempt = { mixed-case = ["src/gui/*"] }
prefixes = [{ match = 'plugins/(?P<name>\w+)/.*', prefix = "{name}" }]

[[tool.kernel-style-hooks.rules]]
name = "lead-in"
in = ["comment", "docstring"]
reason = "belongs in the issue tracker"
patterns = [[{ ORTH = { IN = ["TODO", "FIXME"] } }]]
```

A project without Python writes the same keys at the top level of a file `.kernel-style.toml`. A
number or a word replaces the default. A list or a table adds to it. A key that does not exist, or a
value of the wrong type, is an error that says which one it is.

| Key | What it holds |
| --- | --- |
| `disable` | Checks to switch off, by name. |
| `exempt` | Files that some checks of code leave alone, by the name of the check. |
| `exclude` | Files that `kernel-code-style` does not read. Generated and vendored code is left out already. |
| `subject-length`, `body-width` | The most characters in a subject and in a line of the body: 75 and 75. |
| `summary-case` | `"lower"`, `"upper"` or `"any"`, which is the default. |
| `function-lines`, `function-levels`, `function-locals` | The limits of a function: 48, 3 and 10. |
| `languages` | The languages that `kernel-code-style` reads, each a [table of its own](#other-languages). |
| `prefixes` | The prefix for paths whose folders do not say it. |
| `silent` | Names of folders and files that say nothing, such as `src`, and are left out of a prefix. |
| `kinds` | Words that are a kind of change and no prefix, such as `feat`. |
| `trailers` | Keys of trailers with no dash in them, such as `Fixes`. |
| `verbs` | Verbs that a subject may begin with. |
| `names`, `code-words`, `file-extensions` | What to read as a name, as code, and as the name of a file. |
| `allowed-names` | Names in mixed case that another library asks for, such as `setUp`. |
| `rules` | What prose may not say, each with its reason. A rule with the name of a built-in one replaces it. |

[`defaults.toml`](src/kernel_style_hooks/defaults.toml) holds every default with an explanation, and
all the rules on prose. Their patterns are those of [spaCy's Matcher][matcher].

### Other languages

A language is a table of the settings. It needs a [tree-sitter](https://tree-sitter.github.io)
grammar, which most languages have on PyPI, and a query that says what in its syntax is a comment, a
function or a local variable. This one adds Go:

```toml
[tool.kernel-style-hooks.languages.go]
files = ["*.go"]
grammar = "tree_sitter_go"
disable = ["mixed-case"]
query = '''
(comment) @comment
[(interpreted_string_literal_content) (raw_string_literal_content)] @string

(function_declaration name: (_) @function.name) @function
(method_declaration name: (_) @function.name) @function
(parameter_list) @parameters
(block) @level
[(expression_case) (default_case)] @level

(short_var_declaration left: (expression_list (identifier) @name @local))
(range_clause left: (expression_list (identifier) @name @local))
(var_spec name: (_) @name @local)
'''
```

Have pre-commit install the grammar with the hook, in the version you wrote the query for:

```yaml
      - id: kernel-code-style
        additional_dependencies: [tree-sitter-go==0.25.0]
```

By hand that is `--with tree-sitter-go==0.25.0`, after `uv tool install` or `uvx`.

[`languages.toml`](src/kernel_style_hooks/languages.toml) explains each key and each word of a
query, and holds the five languages that are built in, which are made in the same way. To see what a
grammar calls the parts of your code, paste some of it into tree-sitter's
[playground](https://tree-sitter.github.io/tree-sitter/7-playground.html).

A table with the name of a built-in language changes that one: `files = ["*.pyi"]` under
`languages.python` adds these files to those it has.

## Limits

- The hooks read English. A small model of the language looks for the verb of a subject, and it is
  wrong at times. Of the 10,832 commit messages between Linux 6.17 and 6.18, 84% passed as they
  were. More than half of the others were too long somewhere.
- Code is read without a compiler, so a macro is not expanded, and syntax that is newer than the
  grammar is not known. What cannot be read is passed over, and the rest is checked. Of the
  functions with six lines or more in 4,800 files of well-known projects, about 97% in C, C++ and
  Rust were measured, and all in Java.
- pre-commit downloads about 70 MB once, most of it for spaCy, and keeps about 280 MB on the disk.
  After that the hooks need no network. The one for messages takes about a second, and the one for
  code a third of that when a commit has no code in it. These numbers are from Linux with Python 3.13.
- All that the hooks use has ready-made packages for Linux with glibc, macOS and Windows, on Intel
  and on ARM processors.
- A repository in git's SHA-256 format cannot be read, because libgit2 does not support it. The
  hooks say so and refuse the commit.

## Contributing

`./check` runs all that CI runs, and needs [uv](https://docs.astral.sh/uv/) and git.
[CONTRIBUTING.md](CONTRIBUTING.md) says where a verb, a rule, a language or a check belongs, and
[CHANGELOG.md](CHANGELOG.md) what each version brought.

## Credits and license

The rules come from two documents of the kernel, [Submitting patches][patches] and [Coding
style][style]. They are under the GPL-2.0, so the hooks follow them in their own words and hold no
copy of them. This project is not affiliated with the Linux kernel project or the Linux Foundation.

The checks run on [gitlint](https://jorisroovers.com/gitlint/), [spaCy](https://spacy.io) and its
model `en_core_web_sm`, [tree-sitter](https://tree-sitter.github.io) and its grammars,
[pygit2](https://www.pygit2.org) and [Pydantic](https://pydantic.dev).

[MIT](LICENSE), © 2026 Alexios Angel.

[ai]: https://docs.kernel.org/process/coding-assistants.html
[matcher]: https://spacy.io/usage/rule-based-matching#matcher
[patches]: https://docs.kernel.org/process/submitting-patches.html
[style]: https://docs.kernel.org/process/coding-style.html
