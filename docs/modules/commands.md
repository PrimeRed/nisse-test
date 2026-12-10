---
module: commands
state: built
approved: 2026-12-08
kind: command
phase: 1
order: 2
depends: [store]
files: [tally/commands.py, tally/__main__.py, tests/test_commands.py]
sources: [docs/sources/first-plan.md#counting, docs/sources/first-plan.md#looking-back]
connectors: []
done_check: python3 -m unittest tests.test_commands
review: false
slices:
  - {id: 1, kind: build, title: "add and show", size: S, state: landed}
  - {id: 2, kind: build, title: "remove and reset", size: S, state: landed}
---

# commands: what a person types

## 1. Purpose

Turn what a person types into a change to the tally and a line they
can read, and let them read back what they counted on one day. In the
owner's words: "Just `add coffee` and it goes up by one", and "At the
end of the week I want to see what I counted on Tuesday."

Not its purpose: reading or writing the tally file, which is
`store`'s, or keeping the changes and finding a day's, which is
`history`'s. `commands` gives each change its time, hands it to
`history`, and prints the day `history` gives back.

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
| `day <yyyy-mm-dd>` | nothing | one line for each change of that day, as `09:14 coffee +1`, in the order they happened. For a day with none, `Nothing counted on <yyyy-mm-dd>.` |
| anything else | nothing | on the error stream, `Try: add <name> [<n>], remove <name> [<n>], show, reset or day <yyyy-mm-dd>` |

The `day` row, the `Try:` line that names it, and remembering each
change, below, are designed and not yet built: Acceptance says
what holds them.

- `<n>` is a whole number above zero. Any other `<n>` counts as
  "anything else".
- A name that reaches zero leaves the tally, and its printed line
  reads `<name>: 0` (D3). So does the line for removing a name that
  was never counted.
- `<yyyy-mm-dd>` is a date on the calendar written as four digits,
  two and two, as `2026-12-08`. Any other day, as `tuesday` or
  `2026-12-32`, counts as "anything else".
- The tally file is the path in the environment variable
  `TALLY_FILE`. Without one, it is `tally.json` in the folder the
  command is run from. Its history is the file `history` finds beside
  it.
- WHEN `store` refuses the file, its message goes to the error
  stream and nothing is changed.

**Each change is remembered.** Every command that changes a count
hands `history` one change for each name whose count changed, by
what that count gained or lost: `add coffee` is `coffee +1`,
`remove boxes 5` on a count of 2 is `boxes -2`, and `reset` is one
change for each name it emptied, each by its whole count. A command that changes no count, as `show`, `day`, `remove` of
a name never counted or `reset` of an empty tally, remembers nothing.
Every change of one command has the same time: the time in
`TALLY_NOW` when it is set, as `TALLY_NOW=2026-12-08T09:14:03+01:00`,
and the machine's clock when it is not. An empty `TALLY_NOW` counts
as none set, as an empty `TALLY_FILE` does.

Each change is handed to `history` before the tally file is written.
WHEN `history` refuses a change, its message goes to the error
stream, the tally file is left as it was, and the exit code is 1, as
for a tally file `store` refuses. So a count is never kept without
its time.

**A day is read in the person's own time zone**: the machine's local
time zone, summer time included, as its clock is set. `day` prints
each change at its time in that zone, to the minute on a 24-hour
clock, with its name and what it gained or lost, signed. `TALLY_NOW`
sets only the time of a change, never the zone a day is read in. A
process given `TZ`, as a test may give it, reads its days in that
zone on a system that honours `TZ`, as Linux and macOS do. WHEN
`history` refuses the history file, its message goes to the error
stream and the exit code is 1.

Four things a person would see are not settled yet, and wait for
the owner when the slice that builds this is written, as
[`../QUEUE.md`](../QUEUE.md) says: what a `TALLY_NOW` that is not a
time does, the order of a `reset`'s changes within one time, whether
`day` answers when `store` refuses the tally file, and what a `reset`
whose later change is refused leaves in the history.

## 3. Interface

- `python3 -m tally <command> [<name> [<n>]]`, and
  `python3 -m tally day <yyyy-mm-dd>`. Exit codes: 0 done, 1 the
  tally file or its history is refused, 2 not understood.
- `tally.commands.main(argv, out, err, env, zone=UTC) -> int`: the
  words typed after `tally`, the two streams to print on, the
  environment as a mapping, and the person's time zone as a
  `datetime.tzinfo`. It returns the exit code. `tally/__main__.py`
  only calls it, and hands it the machine's local time zone.
- It calls `history.record` for each change and `history.on_day` for
  a day, and turns a `HistoryError` into a line and exit code 1, as it
  does a `StoreError`.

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

What `history` asks of `commands` has no slice yet, so it is not yet
numbered here: the line about it in [`../QUEUE.md`](../QUEUE.md)
holds it until the slice that builds it is written. The `Try:` line
that names `day` goes with it. When that slice is written, these
become lines 8 to 11, each proved by a test of `tests.test_commands`:

- WHEN a command changes a count, the history SHALL hold one more
  change for each name whose count changed, by what that count
  gained or lost; WHEN it changes none, the history SHALL hold
  nothing more.
- WHEN `TALLY_NOW` is set, each change SHALL have its time; WHEN it
  is not set, or is empty, the clock's.
- WHEN a person types `day <yyyy-mm-dd>`, each change of that day in
  the person's time zone SHALL be printed as `09:14 coffee +1`, at
  its time in that zone, in the order they happened, and a day with
  none SHALL print `Nothing counted on <yyyy-mm-dd>.`
- WHEN `history` refuses a change or the history file, its message
  SHALL go to the error stream, the tally file SHALL be as it was,
  and the exit code SHALL be 1.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| `main` is given its streams and its environment | its tests then run inside one process, in milliseconds | tests that start a new process each time |
| Every command that changes a count prints the new count | the person sees at once that it worked, and what a mistyped name did | printing nothing |
| The file's place comes from `TALLY_FILE` | a test and a walkthrough can each use a folder of their own | a `--file` option on every command |
| `<n>` is written in the digits 0 to 9 alone, so `+1`, `1_000` and ` 1` are not understood; `05` is five. One of more than 4300 digits, which Python will not read, is not understood either. Taken, and to be changed, as the owner answered on 10 December 2026 | what Python's `int` also takes would surprise a person reading the file | everything `int` accepts |
| An empty `TALLY_FILE` counts as none set. Taken, and kept, as the owner answered on 10 December 2026 | an empty path cannot be a file, and the default is what the person meant | refusing it as not understood |
| A command that leaves the counts as they were writes no file: `remove` of a name never counted, and `reset` of an empty tally. Taken, and kept, as the owner answered on 10 December 2026 | nothing changed, so there is nothing to keep, and no empty file appears where none was | writing the unchanged tally each time |
| Each change is handed to `history` before the tally file is written. Taken, for review | the owner's answer that a refused change leaves the count as it was: a count is never kept without its time | writing the tally first, which keeps a count whose time is lost |
| The person's time zone is the machine's local zone, summer time included, which `tally/__main__.py` hands to `main`. Taken, for review | it is what the owner's "the person's local time" means on the machine they type at, and `commands` reads the world outside only through what `__main__` hands it (RULES) | UTC; the offset in `TALLY_NOW`; a setting of its own, as `TALLY_ZONE` |
| `main`'s `zone` is UTC when it is not given. Taken, for review | the calls that print no day, and every test written before `day`, need no zone; `__main__` always gives one | a zone every call must give |

## 6. Map

- How the file is read and written, and the error it raises:
  [`store`](store.md), Behaviour and Interface.
- What a change is, where the history is kept, what a day is, and the
  owner's answers on what is typed and seen for a day:
  [`history`](history.md), Behaviour, Interface and Open questions.
- Why `TALLY_NOW` exists, and the walkthrough that types `day`:
  [`look-back`](look-back.md), Open questions.
- The pattern to take for code and tests:
  [`../../tally/store.py`](../../tally/store.py) and
  [`../../tests/test_store.py`](../../tests/test_store.py).
- Why a count stops at zero: [`../PLAN.md`](../PLAN.md), D3.
- Who reads the environment and who prints:
  [`../ARCHITECTURE.md`](../ARCHITECTURE.md).
- The owner's words:
  [`../sources/first-plan.md`](../sources/first-plan.md#counting)
  and [`../sources/first-plan.md`](../sources/first-plan.md#looking-back).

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

**Look, after `history` and `look-back`.** Their designs and the fix
that keeps times in UTC gave `commands` work that none of its slices
held: Behaviour, Interface and Acceptance now say that each change is
handed to `history` with its time, from `TALLY_NOW` or the clock, and
that `day <yyyy-mm-dd>` prints a day in the person's own time zone,
as the owner answered under `history`'s and `look-back`'s Open
questions and this doc's own. The look settled that a change is
recorded before the tally is written, and that the zone is the
machine's and `__main__` hands it (under Decisions, for review).
Four things a person would see it left for the owner, in
[`../QUEUE.md`](../QUEUE.md). `history` stays out of `depends` until
`history` drops `commands` from its own, which would make a loop.
What `history` asks of `commands` is under Acceptance, not yet
numbered, and has no slice yet.
