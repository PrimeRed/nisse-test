---
module: commands
state: built
approved: 2026-12-08
kind: command
phase: 1
order: 2
depends: [store, history]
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
| `day <yyyy-mm-dd>` | nothing | one line for each change of that day, as `<hh:mm> <name> <+n or -n>`, in the order they happened. For a day with none, `Nothing counted on <yyyy-mm-dd>.` |
| anything else | nothing | on the error stream, `Try: add <name> [<n>], remove <name> [<n>], show, reset or day <yyyy-mm-dd>` |

- `<n>` is a whole number above zero. Any other `<n>` counts as
  "anything else".
- A name that reaches zero leaves the tally, and its printed line
  reads `<name>: 0` (D3). So does the line for removing a name that
  was never counted.
- `<yyyy-mm-dd>` is a date on the calendar, written as four digits,
  two and two, as `2026-12-08`. Any other is "anything else".
- The tally file is the path in the environment variable
  `TALLY_FILE`. Without one, it is `tally.json` in the folder the
  command is run from.
- WHEN `store` refuses the file, its message goes to the error
  stream and nothing is changed.

Every command that changes a count also records the change, with
its time, in the history `history` keeps beside the tally file:

- `add` records the n it added.
- `remove` records what the count lost, so `remove coffee 5` on a
  count of 2 records `coffee -2`.
- `reset` records one change for each name it emptied: that name's
  count, taken away.
- A command that leaves the counts as they were records nothing.

The time of a change is the one in the environment variable
`TALLY_NOW`, written as `2026-12-08T09:14:03+01:00`, when it is set;
without it, it is the machine's clock, with its offset from UTC. A
test sets `TALLY_NOW` to count on a day of its choosing; a person
who never sets it sees nothing change. A `day` line shows the hour
and minute that the change's own clock read, and its day is the
date that clock read, as `history` says.

What a person sees when the history cannot be written or read is
open question 1, and what a `TALLY_NOW` that is not a time does is
open question 2. This design is written for the recommended answer
to each: as for a refused tally file, a line on the error stream and
nothing changed.

## 3. Interface

- `python3 -m tally <command> [<name> [<n>]]` and
  `python3 -m tally day <yyyy-mm-dd>`. Exit codes: 0 done, 1 a file
  Tally keeps cannot be used, the tally or its history, 2 not
  understood.
- `tally.commands.main(argv, out, err, env) -> int`: the words
  typed after `tally`, the two streams to print on, and the
  environment as a mapping, from which it reads `TALLY_FILE` and
  `TALLY_NOW`. It returns the exit code. `tally/__main__.py` only
  calls it.
- It calls `history`'s `record` for each change and `on_day` for
  `day`, and reads the clock itself when `TALLY_NOW` is not set:
  `history` reads none.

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

8. WHEN a command changes a count, the change SHALL be recorded in
   the history: the n an `add` added, what a `remove` took away, and
   one change for each name a `reset` emptied. WHEN a command leaves
   the counts as they were, nothing SHALL be recorded. Proved by
   `tests.test_commands.Records`.
9. WHEN `TALLY_NOW` is set, a change SHALL be recorded at its time;
   WHEN it is not, at the machine's clock, with its offset. Proved
   by `tests.test_commands.Clock`.
10. WHEN a person types `day <yyyy-mm-dd>`, that day's changes SHALL
    be printed, one line each as `<hh:mm> <name> <+n or -n>`, in the
    order they happened, and a day with none SHALL print `Nothing
    counted on <yyyy-mm-dd>.`, with exit code 0. Proved by
    `tests.test_commands.Day`.
11. WHEN the history cannot be written or read, its message SHALL go
    to the error stream, nothing SHALL change, and the exit code
    SHALL be 1. Proved by `tests.test_commands.HistoryRefuses`.
    Written for the recommended answer to open question 1.
12. WHEN `TALLY_NOW` is set to what is not a time with its offset,
    a line naming it SHALL go to the error stream, nothing SHALL
    change, and the exit code SHALL be 2. Proved by
    `tests.test_commands.Clock`. Written for the recommended answer
    to open question 2.

Slice 1 covers lines 1, 2, 5, 6 and 7. Slice 2 covers lines 3 and 4.
Lines 8 to 12, and line 5's `Try:` line with `day` in it, have no
slice yet: the line about them in [`../QUEUE.md`](../QUEUE.md) holds
them until they have.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| `main` is given its streams and its environment | its tests then run inside one process, in milliseconds | tests that start a new process each time |
| Every command that changes a count prints the new count | the person sees at once that it worked, and what a mistyped name did | printing nothing |
| The file's place comes from `TALLY_FILE` | a test and a walkthrough can each use a folder of their own | a `--file` option on every command |
| `<n>` is written in the digits 0 to 9 alone, so `+1`, `1_000` and ` 1` are not understood; `05` is five. One of more than 4300 digits, which Python will not read, is not understood either. Taken, and to be changed, as the owner answered on 10 December 2026 | what Python's `int` also takes would surprise a person reading the file | everything `int` accepts |
| An empty `TALLY_FILE` counts as none set. Taken, and kept, as the owner answered on 10 December 2026 | an empty path cannot be a file, and the default is what the person meant | refusing it as not understood |
| A command that leaves the counts as they were writes no file: `remove` of a name never counted, and `reset` of an empty tally. Taken, and kept, as the owner answered on 10 December 2026 | nothing changed, so there is nothing to keep, and no empty file appears where none was | writing the unchanged tally each time |
| A change is recorded before the tally is saved. Taken, for review | a record the history refuses then leaves the tally as it was, as open question 1's recommended answer asks; a save that fails after it, rarer since `store` swaps the file whole, leaves one change in the history that the tally lacks | saving first, which leaves a count with no time whenever the record fails |
| `reset` records the names it empties in order of name. Taken, for review | the same order as `show`, so its lines in a day read as the tally did | the order the tally file holds them in |
| `day` stops at a tally file `store` refuses, as every other command does. Taken, for review | one rule for every command, and the history is found from the tally file's path | reading the history whatever the tally holds |

## 6. Map

- How the file is read and written, and the error it raises:
  [`store`](store.md), Behaviour and Interface.
- The pattern to take for code and tests:
  [`../../tally/store.py`](../../tally/store.py) and
  [`../../tests/test_store.py`](../../tests/test_store.py).
- What a change is, where the history is kept, and what a day is:
  [`history`](history.md), Behaviour, Interface and Open questions.
- Why a test sets `TALLY_NOW`: [`look-back`](look-back.md), Open
  questions.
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

- Its message on the error stream, the count left as it was, and exit
  code 1, as for a tally file `store` refuses; `day` on a history it
  cannot read does the same (recommended): one rule for every file
  Tally keeps, and a count is never kept without its time
- The count kept and printed as usual, with a warning on the error
  stream that its time was not remembered, and exit code 0: counting
  never stops for the history, but that day is a line short
- The count kept and printed, and the history passed over without a
  word: the simplest, but a day can be wrong with nothing said
- Blocks the build: yes
- Can be undone: yes
- Decides: the owner

### What should a `TALLY_NOW` that is not a time do?

- A line on the error stream, `TALLY_NOW is not a time, as
  2026-12-08T09:14:03+01:00: <what it holds>`, nothing changed, and
  exit code 2 (recommended): a test that sets it wrong fails at once
  and says why
- The clock is read, as if it were not set: nothing stops, but a
  test can count on the wrong day without a word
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

**The look, after `history` and `look-back`.** Their designs gave
`commands` work none of its slices holds: recording each change with
its time, the `day` command and its lines, the `Try:` line with `day`
in it, and `TALLY_NOW`, as the owner answered there. Behaviour,
Interface and Acceptance now say so, `commands` depends on `history`,
and lines 8 to 12 wait for a slice. The look settled that a change is
recorded before the tally is saved (under Decisions, for review), and
left two questions for the owner: what a person sees when the history
cannot be written, and what a `TALLY_NOW` that is not a time does.
