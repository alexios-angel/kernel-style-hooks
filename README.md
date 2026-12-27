# kernel-style-hooks

Two [pre-commit](https://pre-commit.com) hooks for better commits and better commit messages, from
people and from AI coding agents: one checks the message, and one the code, against the style of the
Linux kernel. The code may be in C, C++, Java, Python or Rust, and a project can
[add other languages](#other-languages) in its settings.

## Before and after

An agent has worked from a plan and a conversation, and commits with this message:

```text
Implemented step 3 of PLAN.md as requested

This commit adds a retry loop to the download function, per your feedback, so that it doesnt fail when the server is busy.
```

The hook refuses it. Each line says where a problem is, which check found it, what is wrong, and
what to write instead:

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

The agent, or a person, reads the list and writes what a stranger needs to know. This passes:

```text
download: try again when the server is busy

A server that answered "503 Busy" once ended the whole run, although it
is mostly back within seconds. Try three times, and wait twice as long
after each answer.
```

## Install

You need Python 3.11 to 3.15 and pre-commit 3.2 or newer. Put this in `.pre-commit-config.yaml`:

```yaml
default_install_hook_types: [pre-commit, commit-msg]
repos:
  - repo: https://github.com/alexios-angel/kernel-style-hooks
    rev: v1.1.0
    hooks:
      - id: kernel-commit-msg
      - id: kernel-code-style
```

Then run:

```sh
pre-commit install
```

The first line of the file makes this command install the `commit-msg` hook too, which it does not
do by itself. In a repository that uses pre-commit already, add that line and run the command again.

`kernel-commit-msg` works in a repository of any language. `kernel-code-style` reads C, C++, Java,
Python and Rust, and each language that you add; it passes over all other files. Each hook works
without the other.

pre-commit keeps the two commands to itself. To run them by hand too, install them with
[uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io):

```sh
uv tool install git+https://github.com/alexios-angel/kernel-style-hooks@v1.1.0
```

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
  wrong at times. Of 10,993 commit messages of the kernel, 91% passed as they were. Most of the
  others were too long somewhere. When a good verb is refused, add it to `verbs`.
- A message of one line is refused, since it does not say why. Put `body-missing` in `disable` if
  your project wants such commits.
- [Conventional Commits](https://www.conventionalcommits.org) (`feat: ...`) are refused, since the
  kernel puts the part of the tree there. Put `subject-prefix` in `disable` to keep them, and the
  other checks still work.
- Code is read without a compiler, so a macro is not expanded, and syntax that is newer than the
  grammar is not known. What cannot be read is passed over, and the rest is checked. Of the
  functions with six lines or more in 4,800 files of well-known projects, about 97% in C, C++ and
  Rust were measured, and all in Java.
- pre-commit downloads about 72 MB once, most of it for spaCy, and keeps 270 MB on the disk. After
  that the hooks need no network. Each takes about a second, and `kernel-code-style` a fifth of that
  for a commit without code. These numbers are from Linux with Python 3.13.
- pre-commit runs hooks with its own Python. If that is older than 3.11, add
  `language_version: python3.13` to both hooks, with a version you have.
- All that the hooks use has ready-made packages for Linux with glibc, macOS and Windows, on Intel
  and on ARM processors.
- A repository in git's SHA-256 format cannot be read, because libgit2 does not support it. The
  hooks say so and refuse the commit.
- `pre-commit run --all-files` finds nothing with `kernel-code-style`, which looks at what is
  staged. Run `kernel-code-style check` for all files.

## Credits and licence

The checks run on [gitlint](https://jorisroovers.com/gitlint/), [spaCy](https://spacy.io) and its
model `en_core_web_sm`, [tree-sitter](https://tree-sitter.github.io) and its grammars,
[pygit2](https://www.pygit2.org) and [Pydantic](https://pydantic.dev).

This project is not affiliated with the Linux kernel project or the Linux Foundation. It follows
their documents, which are under the GPL-2.0, in its own words and holds no copy of them.

[MIT](LICENSE), © 2026 Alexios Angel.

[ai]: https://docs.kernel.org/process/coding-assistants.html
[matcher]: https://spacy.io/usage/rule-based-matching#matcher
[patches]: https://docs.kernel.org/process/submitting-patches.html
[style]: https://docs.kernel.org/process/coding-style.html
