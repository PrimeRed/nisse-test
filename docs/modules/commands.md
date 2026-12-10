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

In phase 2 it is also to hand each change to `history`, with the
time it happened, and to print the changes of a day a person asks
for. In the owner's words: "At the end of the week I want to see what
I counted on Tuesday."

Not its purpose: reading or writing the tally file, which is
`store`'s, or keeping the changes and finding a day's, which is
`history`'s.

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

### Phase 2, still to build

What `history` and `look-back` leave to `commands`, as the owner
answered their open questions. None of it is built, and no slice
holds it yet (Acceptance).

| Typed | Does | Prints |
|---|---|---|
| `day <day>` | nothing | one line for each change made on that day, as `09:14 coffee +1`, in the order they were recorded. For a day with none, `Nothing counted on <day>.` |
| anything else | nothing | on the error stream, `Try: add <name> [<n>], remove <name> [<n>], show, reset or day <yyyy-mm-dd>`, written for the recommended answer to the open question on the `Try:` line |

- `<day>` is a date written as `2026-12-08`: four digits, two and
  two, a real day on the calendar. Any other `<day>` counts as
  "anything else".
- **Each change, remembered.** A command that changes a count hands
  `history` one change for each name whose count it changed, before
  the tally file is written: for `add`, what was added; for
  `remove`, what the count lost, so `remove coffee 5` on a count of
  2 is `coffee -2`; for `reset`, one change for each name it
  emptied, in order of name, each by what that name lost. A command
  that leaves the counts as they were records nothing. Every change
  of one command has the same time.
- **The time of a change** is the one in the environment variable
  `TALLY_NOW` when it is set, written as
  `2026-12-08T09:14:03+01:00`, and the machine's clock, with its
  offset from UTC, when it is not. An empty `TALLY_NOW` counts as
  none set. Only a command that changes a count reads it. What one
  that is not a time with its offset does is an open question.
- **A day.** Each line is the time the change's own clock read, to
  the minute, its name, and its amount with its sign:
  `09:14 coffee +1`, `16:20 boxes -2`. The owner would have times
  kept in UTC and shown in the person's local time: a line in
  [`../QUEUE.md`](../QUEUE.md), not yet taken into `history`'s
  design, which would change these lines too. Whether a tally file
  that `store` refuses stops `day` is an open question.
- WHEN `history` refuses the history file, its message goes to the
  error stream, nothing is changed, and the exit code is 1, as for a
  tally file `store` refuses. Decisions says where that cannot hold.

## 3. Interface

- `python3 -m tally <command> [<name> [<n>]]`. Exit codes: 0 done,
  1 the file is not a tally, 2 not understood.
- `tally.commands.main(argv, out, err, env) -> int`: the words
  typed after `tally`, the two streams to print on, and the
  environment as a mapping. It returns the exit code.
  `tally/__main__.py` only calls it.

Phase 2, still to build: `python3 -m tally day <day>`, and exit code
1 for a history `history` refuses as for a tally file. `main` is to
read `TALLY_NOW` from the environment it is given, read the clock
itself, since `history` reads none, call `history.record` and
`history.on_day`, and catch `history.HistoryError` as it catches
`store.StoreError`.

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
Phase 2's part, under Behaviour, has no acceptance line or slice yet:
the line about it in [`../QUEUE.md`](../QUEUE.md) holds it until
start or adapt gives it one. Its lines are to say that each change is
recorded, by what the count gained or lost, at the time `TALLY_NOW`
or the clock gives; that `day` prints a day, or says plainly it has
none; and that a refused history, like a refused tally file, changes
nothing.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| `main` is given its streams and its environment | its tests then run inside one process, in milliseconds | tests that start a new process each time |
| Every command that changes a count prints the new count | the person sees at once that it worked, and what a mistyped name did | printing nothing |
| The file's place comes from `TALLY_FILE` | a test and a walkthrough can each use a folder of their own | a `--file` option on every command |
| `<n>` is written in the digits 0 to 9 alone, so `+1`, `1_000` and ` 1` are not understood; `05` is five. One of more than 4300 digits, which Python will not read, is not understood either. Taken, and to be changed, as the owner answered on 10 December 2026 | what Python's `int` also takes would surprise a person reading the file | everything `int` accepts |
| An empty `TALLY_FILE` counts as none set. Taken, and kept, as the owner answered on 10 December 2026 | an empty path cannot be a file, and the default is what the person meant | refusing it as not understood |
| A command that leaves the counts as they were writes no file: `remove` of a name never counted, and `reset` of an empty tally. Taken, and kept, as the owner answered on 10 December 2026 | nothing changed, so there is nothing to keep, and no empty file appears where none was | writing the unchanged tally each time |
| Phase 2: a change is handed to `history` before the tally file is written. Taken, for review | the refusal that can be foreseen, a tally whose name `history` will not take, then comes before anything is written, and the person sees one rule for both files: a message and exit code 1, with nothing changed. A `reset` whose later change `history` refuses, or a tally file that cannot be written after the history was, still leaves changes in the history that the tally lacks | writing the tally first, which would leave a count with no change behind it when the history is refused |
| Phase 2: `<day>` is written only as `2026-12-08`, in the digits 0 to 9, and must be a real date. Taken, for review | the one plain form the owner chose, and never a doubt about which day was meant | every form Python's `date.fromisoformat` reads, as `20261208` |
| Phase 2: an empty `TALLY_NOW` counts as none set. Taken, for review | as for `TALLY_FILE`, which the owner kept: an empty value cannot be a time, and the clock is what was meant | refusing it |

## 6. Map

- How the file is read and written, and the error it raises:
  [`store`](store.md), Behaviour and Interface.
- The pattern to take for code and tests:
  [`../../tally/store.py`](../../tally/store.py) and
  [`../../tests/test_store.py`](../../tests/test_store.py).
- Why a count stops at zero: [`../PLAN.md`](../PLAN.md), D3.
- What a change is, where the history is kept, what a day is, and
  the owner's answers on what is typed and seen for a day:
  [`history`](history.md), Behaviour, Interface and Open questions.
- Why the time can be set with `TALLY_NOW`, and the walkthrough that
  types `day`: [`look-back`](look-back.md), Open questions and
  Behaviour.
- The owner's words:
  [`../sources/first-plan.md`](../sources/first-plan.md#counting).

## 7. Open questions

### Should the `Try:` line name the new `day` command too?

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

### What should Tally do when `TALLY_NOW` holds something that is not a time with its offset?

- Change nothing, print `TALLY_NOW is not a time with its offset: <what
  it holds>` on the error stream, and end with exit code 2
  (recommended): a test that sets the time wrongly fails at once
- Count at the clock's time, as if it were not set: nothing new to read,
  but a wrong test passes without a word
- Change nothing and print the `Try:` line: no new line, but it says
  nothing of what is wrong
- Blocks the build: no
- Can be undone: yes
- Decides: the owner

### Should `day` still show a day when the tally file is broken?

- Yes, it reads only the history (recommended): a broken tally file does
  not hide what was counted
- No, it is refused as every other command is, with the tally file's
  message and exit code 1: one rule for every command
- Blocks the build: no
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

**The look, after `history` and `look-back`.** The design read again
against theirs, which landed after it and name `commands` on their
`affects:` lines. It now holds, under Behaviour, the work they leave
to `commands`, as the owner answered their questions: each change
handed to `history` with its time, `TALLY_NOW` for that time, and
`day` to print a day. None of it is built or has a slice. Three
choices for it are taken, for review, and three are open for the
owner: what the `Try:` line says, what a wrong `TALLY_NOW` does, and
whether a broken tally file stops `day`.
