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

Every step runs in the same time zone, the person's own: one at
+01:00 all year, the offset the clock reads in the table. Tally keeps
each time in UTC and prints a day in the person's time zone
([`history`](history.md), [`commands`](commands.md)), so step 5
prints the times the clock read when they were counted, whatever zone
the machine running the test is set to.

Each step is a process of its own, as it is for a person, and each
ends with exit code 0. Step 5 reads the first day back after the
second day was counted, so the second day's changes must stay out of
it. Step 6 asks for the Wednesday between the two: a day with nothing
in it, though there are counts on either side.

What is typed for a day, and what it prints, follow the owner's
answers to `history`'s open questions 3 to 5, which `commands`
carries out. How the test sets the clock follows the owner's answer
to this module's open question: `commands` takes the time of a count
from `TALLY_NOW`, so every step is typed as a person types it.

## 3. Interface

None of its own. It uses `python3 -m tally`, run from the empty
folder with the project's folder on Python's path and no
`TALLY_FILE` set. For a step that counts, it sets the clock in
`TALLY_NOW`, as the owner answered the open question, as
`TALLY_NOW=2026-12-08T09:14:03+01:00`. For every step it sets the
person's time zone in `TZ`, as `commands` says a test may, to
`TZ=CET-1`: +01:00, with no summer time. It holds on a system that
honours `TZ`, as the Linux the full check runs on does.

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
   this module's done-check.

Slice 2 covers all three.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| A new process for every step, as in `first-count`. Taken, and kept, as the owner answered on 10 December 2026, and the owner's answer to the open question keeps every step a real process | that is how a person uses it, and it shows the changes live in the files and not in memory | calling `main` once for each step in one process, which the question's third answer would bring |
| The two days are a Tuesday and a Thursday, and the empty day asked for is the Wednesday between them. Taken, and kept, as the owner answered on 10 December 2026 | the owner asks for "Tuesday" at the end of the week; an empty day between two counted ones shows that nothing is said plainly even with counts on either side | two days in a row, with the empty day before the first |
| It depends on `commands` as well as `history`. Taken, and kept, as the owner answered on 10 December 2026 | it types `day`, which `commands` reads and prints | `history` alone, as the stub had it |
| No step sits at midnight or crosses an offset. Taken, and kept, as the owner answered on 10 December 2026 | those are corners of `history`, and its own tests try them | a step at 23:59 and one at 00:00 |
| Every step is given the person's time zone, `TZ=CET-1`, +01:00 with no summer time, the clock's own offset in the table. Taken, for review | times are kept in UTC and a day is printed in the person's zone, so without it step 5 would print whatever the test machine's zone makes of them; a fixed zone needs no zone database on the machine | `TZ=Europe/Oslo`, which needs one; `TZ=UTC`, with step 5 printing `08:14` and `10:40`; the machine's own zone, which makes the test pass on some machines only |

## 6. Map

- The owner's words:
  [`../sources/first-plan.md`](../sources/first-plan.md#looking-back).
- What a change is, what a day is, and the owner's answers on what is
  typed and seen for a day: [`history`](history.md), Behaviour and
  Open questions.
- What each command prints, how `TALLY_FILE` and `TALLY_NOW` are
  read, and how a day finds the person's time zone, `TZ` for a test:
  [`commands`](commands.md), Behaviour and Interface.
- Why times are kept in UTC and shown in the person's zone:
  [`history`](history.md), Decisions.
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

**Look, after `history`'s fix 1f1d6f.** The fix keeps times in UTC
and shows a day in the person's own time zone, which `commands`
takes from the machine, or from `TZ` for a test. The table, the
acceptance lines and the owner's answers still hold, once the test
fixes the zone: Behaviour and Interface now say that every
step runs at +01:00, given as `TZ=CET-1`, the clock's own offset in
the table (under Decisions, for review). No step sits where UTC and
+01:00 fall on different days, so each change stays on the day the
table gives it. The look also put Behaviour, Interface, acceptance
line 3, the first decision and the Map in line with the owner's
answers, which they still wrote of as open.
