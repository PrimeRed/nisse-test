---
module: commands
state: built
approved: 2026-12-08
kind: command
phase: 1
order: 2
depends: [store]
files: [tally/commands.py, tally/__main__.py, tests/test_commands.py]
sources: [docs/sources/first-plan.md#counting]
connectors: []
done_check: python3 -m unittest tests.test_commands
review: true
slices:
  - {id: 1, kind: build, title: "add and show", size: S, state: landed}
  - {id: 2, kind: build, title: "remove and reset", size: S, state: landed}
---

# commands: what a person types

## 1. Purpose

Turn what a person types into a change to the tally and a line they
can read. In the owner's words: "Just `add coffee` and it goes up by
one."

Not its purpose: reading or writing the file, which is `store`'s, or
remembering when a change happened, which is `history`'s in phase 2.

## 2. Behaviour

Run as `python3 -m tally <command>`.

| Typed | Does | Prints |
|---|---|---|
| `add <name>` | adds one to the name's count | `<name>: <count>` |
| `add <name> <n>` | adds n to it | `<name>: <count>` |
| `show` | nothing | one line for each name, as `<name>: <count>`, in order of name. For an empty tally, `Nothing counted yet.` |
| `remove <name>` | takes one away | `<name>: <count>` |
| `remove <name> <n>` | takes n away, stopping at zero (D3) | `<name>: <count>` |
| `reset` | empties the tally | `Nothing counted yet.` |
| anything else | nothing | on the error stream, `Try: add <name> [<n>], remove <name> [<n>], show or reset` |

- `<n>` is a whole number above zero. Any other `<n>` counts as
  "anything else".
- A name that reaches zero leaves the tally, and its printed line
  reads `<name>: 0` (D3). So does the line for removing a name that
  was never counted.
- The tally file is the path in the environment variable
  `TALLY_FILE`. Without one, it is `tally.json` in the folder the
  command is run from.
- WHEN `store` refuses the file, its message goes to the error
  stream and nothing is changed.

## 3. Interface

- `python3 -m tally <command> [<name> [<n>]]`. Exit codes: 0 done,
  1 the file is not a tally, 2 not understood.
- `tally.commands.main(argv, out, err, env) -> int`: the words
  typed after `tally`, the two streams to print on, and the
  environment as a mapping. It returns the exit code.
  `tally/__main__.py` only calls it.

## 4. Acceptance

1. WHEN a person types `add <name>`, the count SHALL go up by one,
   or by `<n>` when given, and the new count SHALL be printed.
   Proved by `tests.test_commands.Add`.
2. WHEN a person types `show`, every count SHALL be printed in order
   of name, and an empty tally SHALL print `Nothing counted yet.`
   Proved by `tests.test_commands.Show`.
3. WHEN a person types `remove`, the count SHALL go down and stop at
   zero, and a name at zero SHALL leave the tally. Proved by
   `tests.test_commands.Remove`.
4. WHEN a person types `reset`, the tally SHALL be empty. Proved by
   `tests.test_commands.Reset`.
5. WHEN what is typed is not understood, nothing SHALL change, the
   `Try:` line SHALL go to the error stream, and the exit code
   SHALL be 2. Proved by `tests.test_commands.NotUnderstood`.
6. WHEN `store` refuses the tally file, nothing SHALL change and the
   exit code SHALL be 1. Proved by
   `tests.test_commands.StoreRefuses`.
7. WHEN a command returns, its change SHALL be in the tally file.
   Proved by `tests.test_commands.TheFile`.

Slice 1 covers lines 1, 2, 5, 6 and 7. Slice 2 covers lines 3 and 4.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| `main` is given its streams and its environment | its tests then run inside one process, in milliseconds | tests that start a new process each time |
| Every command that changes a count prints the new count | the person sees at once that it worked, and what a mistyped name did | printing nothing |
| The file's place comes from `TALLY_FILE` | a test and a walkthrough can each use a folder of their own | a `--file` option on every command |
| `<n>` is written in the digits 0 to 9 alone, so `+1`, `1_000` and ` 1` are not understood; `05` is five. One of more than 4300 digits, which Python will not read, is not understood either. Taken, and to be changed, as the owner answered on 10 December 2026 | what Python's `int` also takes would surprise a person reading the file | everything `int` accepts |
| An empty `TALLY_FILE` counts as none set. Taken, and kept, as the owner answered on 10 December 2026 | an empty path cannot be a file, and the default is what the person meant | refusing it as not understood |
| A command that leaves the counts as they were writes no file: `remove` of a name never counted, and `reset` of an empty tally. Taken, and kept, as the owner answered on 10 December 2026 | nothing changed, so there is nothing to keep, and no empty file appears where none was | writing the unchanged tally each time |

## 6. Map

- How the file is read and written, and the error it raises:
  [`store`](store.md), Behaviour and Interface.
- The pattern to take for code and tests:
  [`../../tally/store.py`](../../tally/store.py) and
  [`../../tests/test_store.py`](../../tests/test_store.py).
- Why a count stops at zero: [`../PLAN.md`](../PLAN.md), D3.
- The owner's words:
  [`../sources/first-plan.md`](../sources/first-plan.md#counting).

## 7. Open questions

### Should the `Try:` line name the new `day` command too?

Decided: `Try: add <name> [<n>], remove <name> [<n>], show, reset or day
  <yyyy-mm-dd>`, by the owner, 10 December 2026.

- `Try: add <name> [<n>], remove <name> [<n>], show, reset or day
  <yyyy-mm-dd>` (recommended): a person who types `day tuesday` sees how
  to ask for a day
- `Try: add <name> [<n>], remove <name> [<n>], show or reset`, as it is
  now: a shorter line, but `day` is found only in the docs
- `Try: add <name> [<n>], remove <name> [<n>], show, reset or day
  <date>`: shorter, but it does not show how a date is written
- Blocks the build: yes
- Can be undone: yes
- Decides: the owner

### When a change cannot be written into the history, what should the person see?

Decided: Its message on the error stream, the count left as it was, and
  exit code 1, as for a tally file that is refused; asking for a day
  whose history cannot be read does the same, by the owner, 10 December
  2026.

- Its message on the error stream, the count left as it was, and exit
  code 1, as for a tally file that is refused; asking for a day whose
  history cannot be read does the same (recommended): one rule for every
  file Tally keeps, and a count is never kept without its time
- The count kept and printed as usual, with a warning on the error
  stream that its time was not remembered, and exit code 0: counting
  never stops for the history, but that day is a line short
- The count kept and printed, and the history passed over without a
  word: the simplest, but a day can be wrong with nothing said
- Blocks the build: yes
- Can be undone: yes
- Decides: the owner

## 8. Built

**Slice 1, add and show.** `add`, `show`, the `Try:` line and the
refused file landed in `tally/commands.py` and `tally/__main__.py`,
with twelve tests that run in milliseconds. `remove` and `reset`
are still "anything else" until slice 2. The build settled what
counts as `<n>` and what an empty `TALLY_FILE` means (both under
Decisions, for review), and that a refused file's message is
`store`'s own, printed as it is.

**Slice 2, remove and reset.** `remove` and `reset` landed in
`tally/commands.py`, with eight tests of their own, and the
not-understood, refused-file and file tests now cover them too.
`<n>` for `remove` is read as for `add`. The build settled that a
command which leaves the counts as they were writes no file (under
Decisions, for review), and that a refused file stops `reset` as it
stops every other command.
