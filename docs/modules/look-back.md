---
module: look-back
state: approved
approved: 2026-12-10
kind: walkthrough
phase: 2
order: 2
depends: [history, commands]
files: [walkthroughs/test_look_back.py]
sources: [docs/sources/first-plan.md#looking-back]
connectors: []
done_check: python3 -m unittest walkthroughs.test_look_back
review: false
slices:
  - {id: 1, kind: design, title: "the design of the look back", size: S, state: landed}
  - {id: 2, kind: build, title: "counting over two days and reading the first one back", size: S, state: todo}
---

# look-back: the walkthrough of phase 2

## 1. Purpose

Show that phase 2 works as a whole: one test that counts over two
days and reads the first day back, the way a person would at the end
of a week.

Not its purpose: trying the corners of `history`. Those are in its
own tests.

## 2. Behaviour

The test starts in an empty folder, sets the clock of each step that
counts, and types these, in order:

| Step | The clock reads | Typed after `python3 -m tally` | Seen |
|---|---|---|---|
| 1 | Tuesday 2026-12-08, 09:14:03 +01:00 | `add coffee` | `coffee: 1` |
| 2 | Tuesday 2026-12-08, 11:40:27 +01:00 | `add boxes 12` | `boxes: 12` |
| 3 | Thursday 2026-12-10, 08:02:51 +01:00 | `add coffee` | `coffee: 2` |
| 4 | Thursday 2026-12-10, 16:20:09 +01:00 | `remove boxes 2` | `boxes: 10` |
| 5 | not set | `day 2026-12-08` | `09:14 coffee +1`, then `11:40 boxes +12` |
| 6 | not set | `day 2026-12-09` | `Nothing counted on 2026-12-09.` |

Each step is a process of its own, as it is for a person, and each
ends with exit code 0. Step 5 reads the first day back after the
second day was counted, so the second day's changes must stay out of
it. Step 6 asks for the Wednesday between the two: a day with nothing
in it, though there are counts on either side.

What is typed for a day, and what it prints, are not settled yet:
they are `history`'s open questions 3 to 5, which `commands` will
carry out. The table is written for their recommended answers, and
follows whatever the owner answers there. How the test sets the clock
is this module's open question, and the table, acceptance line 3 and
the first decision are written for its recommended answer. For its
second answer, the test writes steps 1 and 2 into the history file
instead of typing them, and lines 1 and 3 hold for the steps that
are typed. For its third, every step runs inside the test's own process:
line 3 then asks only that each step counts at the clock the test
sets, and the first decision is superseded.

## 3. Interface

None of its own. It uses `python3 -m tally`, run from the empty
folder with the project's folder on Python's path and no
`TALLY_FILE` set. For a step that counts, it sets the clock as the
open question settles: for its recommended answer, `TALLY_NOW`, as
`TALLY_NOW=2026-12-08T09:14:03+01:00`.

## 4. Acceptance

1. WHEN a person has counted on two days and asks for the first,
   steps 1 to 5 SHALL each print what the table says and end with
   exit code 0: that day's changes, one line each, in the order
   they happened, and none of the second day's. A test: this
   module's done-check, `walkthroughs.test_look_back`.
2. WHEN a person asks for a day on which nothing was counted, Tally
   SHALL print `Nothing counted on <day>.`, as step 6 says, and end
   with exit code 0. A test: this module's done-check.
3. Each step SHALL run as a process of its own, and a step that
   counts SHALL take its time from the clock the test sets. A test:
   this module's done-check. Written for the recommended answer to
   the open question; Behaviour says how it changes with the others.

Slice 2 covers all three.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| A new process for every step, as in `first-count`. Taken, and kept, as the owner answered on 10 December 2026, and only if the owner takes the recommended answer to the open question | that is how a person uses it, and it shows the changes live in the files and not in memory | calling `main` once for each step in one process, which the question's third answer would bring |
| The two days are a Tuesday and a Thursday, and the empty day asked for is the Wednesday between them. Taken, and kept, as the owner answered on 10 December 2026 | the owner asks for "Tuesday" at the end of the week; an empty day between two counted ones shows that nothing is said plainly even with counts on either side | two days in a row, with the empty day before the first |
| It depends on `commands` as well as `history`. Taken, and kept, as the owner answered on 10 December 2026 | it types `day`, which `commands` reads and prints | `history` alone, as the stub had it |
| No step sits at midnight or crosses an offset. Taken, and kept, as the owner answered on 10 December 2026 | those are corners of `history`, and its own tests try them | a step at 23:59 and one at 00:00 |

## 6. Map

- The owner's words:
  [`../sources/first-plan.md`](../sources/first-plan.md#looking-back).
- What a change is, what a day is, and the open questions on what is
  typed and seen for a day: [`history`](history.md), Behaviour and
  Open questions.
- What each command prints, and how `TALLY_FILE` is read:
  [`commands`](commands.md), Behaviour and Interface.
- The pattern to take for the test: [`first-count`](first-count.md),
  and its test once it is built.
- The `commands` work this walkthrough waits on, with no slice yet:
  [`../QUEUE.md`](../QUEUE.md).
- Why every phase ends this way: [`../PLAN.md`](../PLAN.md), Phases.

## 7. Open questions

### How should the test set the day and time of each count?

Decided: `commands` takes the time from `TALLY_NOW`, as
  `TALLY_NOW=2026-12-08T09:14:03+01:00`, when it is set, and reads the
  clock when it is not, by the owner, 10 December 2026.
- `commands` takes the time from `TALLY_NOW`, as `TALLY_NOW=2026-12-08T09:14:03+01:00`, when it is set, and reads the clock when it is not (recommended): every step stays a real process, as for a person, in the same way a test already sets `TALLY_FILE`; a person who never sets it sees nothing change
- The test writes the first day's changes into the history file itself, and counts only the second day through Tally: nothing new in `commands`, but the first day is never counted the way a person counts
- The test runs `commands` inside its own process and hands it a clock: nothing new to type, but the steps no longer run as a person runs them, as `first-count`'s do
- Blocks the build: yes
- Can be undone: yes
- Decides: the owner, for `commands`, which reads the clock and the environment

## 8. Built

**Slice 1, the design.** Every section written, from the owner's
notes under Looking back. The walkthrough counts on a Tuesday and a
Thursday, reads the Tuesday back and asks for the empty Wednesday.
The design settled that it needs two things from `commands` that no
slice holds yet: the `day` command `history` is designed for, and a
way for a test to set the clock of a count. The second is open for
the owner and holds the build. Four choices are taken, for review,
among them that the module depends on `commands` too.

affects: commands
