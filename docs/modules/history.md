---
module: history
state: built
approved: 2026-12-10
kind: library
phase: 2
order: 1
depends: [store, commands]
files: [tally/history.py, tests/test_history.py]
sources: [docs/sources/first-plan.md#looking-back]
connectors: []
done_check: python3 -m unittest tests.test_history
review: false
slices:
  - {id: 1, kind: design, title: "the design of history", size: S, state: landed}
  - {id: 2, kind: build, title: "remember each change with its time", size: S, state: landed}
  - {id: 3, kind: build, title: "show the changes of one day", size: S, state: landed}
---

# history: when each thing was counted

## 1. Purpose

Remember when each change to a count happened, so that a person can
see what they counted on a given day. In the owner's words: "At the
end of the week I want to see what I counted on Tuesday."

Not its purpose: charts, totals over a week, or printing. It keeps
the changes and gives back one day's; `commands` turns them into
lines a person reads.

## 2. Behaviour

A change is one name, how much its count went up or down, and the
moment it happened: the day and the time to the second, kept in UTC,
whatever offset the machine's clock had then. What counts as the
amount, for a `remove` that stops at zero and for a `reset`, is open
question 2. This design is written for its recommended answer; the
other changes `Change` and the history's lines. A command that
changes nothing records nothing.

Where the changes live, and the form of their lines, is open
question 1. This design is written for its recommended answer: a
history file of their own, beside the tally file and found from the
tally file's path, with the tally file as `store` keeps it (D2). A
new change is added at the end, and what is there already is never
rewritten, so the file holds every change in the order it happened.

A line cut off halfway, as a write that stopped can leave, is a last
line with no end of line that does not read as a change. It counts as
never written. A last line with no end of line that does read as a
change, as a person's own edit can leave, is kept whole, and the end
of line is added before the next change.

A day is a date on the calendar in the person's own time zone, which
the caller gives: a change at 23:59 there belongs to that day, one at
00:00 to the next. Each change of the day comes back with its time in
that zone, so that it is shown in the person's local time.

| Operation | Given | Gives |
|---|---|---|
| `record` | the tally's path and a change | the change, its time in UTC, added at the end of the history file, which is made if there is none. A line cut off halfway is dropped first |
| `record` | something that is not a change: a name that is not text, an amount that is zero or not a whole number, a time with no offset | `HistoryError`; the history file is left as it was |
| `on_day` | the tally's path, a day and the person's time zone | that day's changes in that zone, in the order they were recorded, each with its time in that zone |
| `on_day` | a day that is not a date, or a zone that is not a time zone | `HistoryError` |
| `on_day` | a day with no changes, or a tally with no history file | an empty list |
| `on_day` | a history file that ends in a line cut off halfway | the changes before it, as if it were not there |
| `on_day` | a history file with a whole line that is not a change | `HistoryError`, naming the file and the line's number |

## 3. Interface

To be in `tally/history.py`:

- `Change(at, name, by)`: a named tuple. `at` is a `datetime` with
  its offset, `name` is text, and `by` is a whole number other than
  zero, above it for an add.
- `record(tally_path, change) -> None`
- `on_day(tally_path, day, zone) -> list[Change]`, where `day` is a
  `datetime.date` and `zone` is the person's own time zone, a
  `datetime.tzinfo`.
- `HistoryError`, a `ValueError`.

The caller gives the time of each change and the person's time zone:
`history` reads no clock and no setting of the machine. Turning what
a person typed into a day is `commands`' work.

## 4. Acceptance

Lines 1, 4 and 5 hold `history`'s part of the owner's three. The
rest of them, that every command which changes a count records it and
that a day is printed and an empty one said plainly, is `commands`'
work and has no acceptance line or slice yet: the line about it in
[`../QUEUE.md`](../QUEUE.md) holds it until it has. Slice 2 covers
lines 1, 2, 3, 7 and 9; slice 3 covers lines 4, 5, 6 and 8.

1. WHEN a change is recorded, the history file SHALL hold one more
   line, with its name, its amount, and its day and time to the
   second in UTC. Proved by `tests.test_history.Record`.
2. WHEN a change is recorded, the changes recorded before it SHALL be
   kept as they were. Proved by `tests.test_history.Record`.
3. WHEN asked to record what is not a change, `record` SHALL raise
   `HistoryError` and leave the file as it was. Proved by
   `tests.test_history.Record`.
4. WHEN asked for one day, `on_day` SHALL give that day's changes as
   they were recorded, and no others, in the order they were
   recorded, each with its time in the person's time zone. A change
   belongs to the date it falls on in that zone: one at 23:59 there
   to that day, one at 00:00 to the next, whatever offset its own
   clock had. Proved by `tests.test_history.OneDay`.
5. WHEN asked for a day with nothing in it, or when there is no
   history file, `on_day` SHALL give an empty list, so that
   `commands` can say so plainly. Proved by `tests.test_history.OneDay`.
6. WHEN the history file holds a whole line that is not a change,
   `on_day` SHALL raise `HistoryError` naming the file and the line's
   number. Proved by `tests.test_history.NotAHistory`.
7. WHEN the history file ends in a line cut off halfway, `record`
   SHALL drop that line before it adds its own; WHEN its last line
   lacks an end of line but reads as a change, `record` SHALL keep it
   and put its own on the next line. Proved by
   `tests.test_history.CutOff`.
8. WHEN the history file ends in a line cut off halfway, `on_day`
   SHALL pass over it. Proved by `tests.test_history.CutOff`.
9. A person SHALL be able to open the history file and read their
   changes, one line each. By hand.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| The caller gives the time; `history` reads no clock. Taken, and kept, as the owner answered on 10 December 2026 | its tests can give any day without waiting for one, and only `commands` reads the world outside (RULES) | reading the clock inside `record` |
| Times are kept in UTC, and shown converted to the person's local time: a day is the date in the person's time zone, which the caller gives, and each change of it comes back in that zone. The owner's answer, 10 December 2026 | the owner's choice, over the clock's own offset | a time keeping the clock's offset, with the day as that clock read it; times in UTC, with days in UTC |
| The person's time zone is a `datetime.tzinfo` that `on_day` is given, never one it finds or a default. Taken, for review | `history` reads nothing of the machine (RULES), and a day read in UTC by default would move a late change to the next day without a word | `on_day` reading the machine's zone; UTC when none is given |
| A line whose time has another offset from UTC, as one written before this fix, still reads as a change, at the same moment. Taken, for review | a history kept so far, or a test's own lines, stay readable, and the moment is the same | refusing every line not in UTC |
| `record` refuses a time that has no UTC a `datetime` can hold, in the first or last hours of the calendar. A line already kept whose time falls past the calendar's ends, in UTC or in the person's zone, is still a change, and on no day that can be asked. Taken, for review | no `datetime.date` can name its day, and a whole change already kept is never thrown away | an error from Python's own `datetime`; refusing such a line |
| A change is added at the end, and the file is never written whole again. Taken, and kept, as the owner answered on 10 December 2026 | a count costs one short write however long the history grows | writing the whole history beside it and swapping, as `store` does |
| A last line with no end of line that does not read as a change counts as never written, and `record` drops it; one that reads as a change is kept. Taken, and kept, as the owner answered on 10 December 2026 | a write that stopped halfway leaves just such a line, and refusing it would shut the person out of every day they ever counted; a whole change is never thrown away | refusing the whole file; keeping the cut line and writing after it |
| Any other line that is not a change is refused, never repaired. Taken, and kept, as the owner answered on 10 December 2026 | as for the tally (`store`): a guess could drop the owner's changes without a word | skipping the lines that do not fit |
| The history file is the tally file's path with its last extension made `.history`: `tally.json` keeps `tally.history`, `week.json` keeps `week.history`. A tally whose own name ends in `.history` is refused with `HistoryError`, since it would be its own history. Taken, and kept, as the owner answered on 10 December 2026 | it is the owner's answer to open question 1 for `tally.json`, and the design's "found from the tally file's path" for any other name: each tally has its own history, beside it, with no second setting to keep in step | one `tally.history` per folder, whatever the tally is called |
| A line reads as a change only when it holds exactly `at`, `name` and `by`, each as `record` would write it: a time with its offset, text, and a whole number other than zero. Taken, and kept, as the owner answered on 10 December 2026 | the same test for what `record` refuses, what it drops at the end, and what `on_day` refuses or passes over, so they never disagree | reading any line that has the three keys |
| `on_day` refuses a day that is not a `datetime.date`, a `datetime` among them, with `HistoryError`, and reads nothing. Taken, and kept, as the owner answered on 10 December 2026 | a `datetime` is a kind of date in Python but never equal to one, so it would give an empty list without a word, as if nothing were counted | giving whatever the comparison gives |

## 6. Map

- The owner's words:
  [`../sources/first-plan.md`](../sources/first-plan.md#looking-back).
- Which commands change a count, and by how much:
  [`commands`](commands.md), Behaviour.
- The pattern for a file and its error, to take for code and tests:
  [`store`](store.md), and
  [`../../tally/store.py`](../../tally/store.py).
- Why the counts stay in one readable file, and stop at zero:
  [`../PLAN.md`](../PLAN.md), D2 and D3.
- The contract every module meets, and who may print:
  [`../ARCHITECTURE.md`](../ARCHITECTURE.md).

## 7. Open questions

### Where should the changes be kept, and how should they look?

Decided: In `tally.history` beside `tally.json`, one line per change, as
  `{"at": "2026-12-08T09:14:03+01:00", "name": "coffee", "by": 1}`, by
  the owner, 10 December 2026.
- In `tally.history` beside `tally.json`, one line per change, as `{"at": "2026-12-08T09:14:03+01:00", "name": "coffee", "by": 1}` (recommended): the tally file stays as it is, every name fits on its line, and a person can read both files
- In the same second file, with plain lines as `2026-12-08 09:14:03 +1 coffee`: easier to read, but a name with odd characters in it could break a line
- Inside the tally file, beside the counts: one file for everything, but its form changes, `store` must change with it, and every tally written so far must be read in a new way
- Blocks the build: yes
- Can be undone: no
- Decides: the owner

### What should a day show for a `remove` that stopped at zero, and for a `reset`?

Decided: What the counts lost, by the owner, 10 December 2026.
- What the counts lost: `coffee -2` for `remove coffee 5` on a count of 2, and a line for each name a `reset` emptied (recommended): each line is a real change, so a day adds up
- What was typed: `coffee -5`, and one line that says `reset`: as the person remembers it, but the lines no longer add up to the counts, and a change must then hold a line with no name or amount, so `Change` and the file's lines change too
- Blocks the build: yes
- Can be undone: no
- Decides: the owner

### What should a person type to see one day?

Decided: `day 2026-12-08`, by the owner, 10 December 2026.
- `day 2026-12-08` (recommended): one plain form, and never a doubt about which Tuesday
- `day tuesday` for the last Tuesday, as well as a date: nearer the owner's words, and more to get wrong
- `show 2026-12-08`: one command fewer to learn
- Blocks the build: no
- Can be undone: yes
- Decides: the owner, for `commands`, which reads what is typed

### How should each change of a day read?

Decided: `09:14 coffee +1`, one line each, in the order they happened,
  by the owner, 10 December 2026.
- `09:14 coffee +1`, one line each, in the order they happened (recommended): the time, the name and what changed, and nothing more
- `09:14:03 coffee +1`, to the second: exact, but busier to read
- `9:14 am coffee +1`, on a 12-hour clock
- Blocks the build: no
- Can be undone: yes
- Decides: the owner, for `commands`, which prints

### What should a day with nothing in it say?

Decided: `Nothing counted on 2026-12-08.`, by the owner, 10 December
  2026.
- `Nothing counted on 2026-12-08.` (recommended): the same words as an empty tally, with the day
- `No changes on 2026-12-08.`
- Blocks the build: no
- Can be undone: yes
- Decides: the owner, for `commands`, which prints

## 8. Built

**Slice 1, the design.** Every section written, from the owner's
notes under Looking back. The design settled that `history` keeps
the changes and gives back a day's, and that `commands` records each
change and prints the day, so `commands` needs work that none of its
slices holds yet. Five questions are left for the owner: two that
hold this build, where the changes are kept and what a change's
amount is, and three for `commands`, what a person types and sees
for a day.

affects: commands, look-back

**Slice 2, remember each change with its time.** `Change`, `record`
and `HistoryError` in `tally/history.py`, for lines 1, 2, 3, 7 and 9:
each change is one line at the end of the history file, written as
the owner chose, with its time cut to the second and its offset kept.
`record` reads only the file's end, so a count costs one short write
however long the history grows; a line cut inside a letter's bytes is
a cut line like any other, and a name that cannot be written as
UTF-8 is refused before the file is touched. The build settled where
the history file is when the tally is not called `tally.json`, and
what reads as a change (both under Decisions). `on_day` is slice 3's. The owner's
wish to keep times in UTC, in [`../QUEUE.md`](../QUEUE.md), is not
built: this slice keeps the offset, as the design still says.

**Slice 3, show the changes of one day.** `on_day` in
`tally/history.py`, for lines 4, 5, 6 and 8: it reads the history
file line by line from the start and gives the changes whose own
clock read the day asked, as they were recorded, offset and all.
One test of what a line is serves `record` and `on_day` alike, so a
line `record` would keep is one `on_day` reads, and a cut last line
`record` would drop is one `on_day` passes over. A whole line that is
not a change is refused even when it lies on another day, so a
broken history is never half read. The build settled that a day must
be a `datetime.date` (under Decisions), and `on_day`, like `record`,
refuses a tally whose name ends in `.history`. Days are still the
clock's own, as Acceptance line 4 said then.

**Fix 1f1d6f, times kept in UTC.** The owner chose times kept in UTC
and shown in the person's local time over a choice taken for review.
The cause: the design took each change's own clock as the measure of
its day, so `record` wrote the offset as it was given, and `on_day`
read the date as that offset had it. Now `record` writes the time in
UTC, and `on_day` is given the person's time zone, picks the changes
whose date in that zone is the day asked, and gives each back with
its time there (Acceptance lines 1 and 4, corrected). The fix settled
that the zone is given and never a default, that a line written with
another offset still reads, and what a time at the calendar's ends
does (under Decisions).

affects: commands, look-back
