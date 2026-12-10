---
module: store
state: built
approved: 2026-12-08
kind: library
phase: 1
order: 1
depends: []
files: [tally/__init__.py, tally/store.py, tests/__init__.py, tests/test_store.py]
sources: [docs/sources/first-plan.md#counting]
connectors: []
done_check: python3 -m unittest tests.test_store
review: false
slices:
  - {id: 1, kind: build, title: "load and save the tally file", size: S, state: landed}
---

# store: the tally file

## 1. Purpose

Keep the counts in one file that a person can open and read (D2).
In the owner's words: "Keep it in a file I can open and read
myself."

Not its purpose: changing a count, or deciding where the file is.
The caller gives the path.

## 2. Behaviour

A tally is names, each a piece of text, mapped to whole numbers
above zero. In the file, a whole number may be written with a point
or an exponent, as `3.0` or `1e2`; `load` gives it as `3` or `100`.

| Operation | Given | Gives |
|---|---|---|
| `load` | a path with no file | an empty tally |
| `load` | a path to a tally file | its names and counts |
| `load` | a file that is not a tally | `StoreError`, naming the file and what is wrong with it |
| `save` | a path and a tally | the file, replaced whole: one name per line, in order |
| `save` | a path and something that is not a tally | `StoreError`; the file is left as it was |

`save` writes the new file beside the old one and then swaps them,
so a write that fails halfway leaves the old counts.

## 3. Interface

In [`tally/store.py`](../../tally/store.py):

- `load(path) -> dict[str, int]`
- `save(path, counts) -> None`
- `StoreError`, a `ValueError`

## 4. Acceptance

1. WHEN there is no file, `load` SHALL give an empty tally. Proved
   by `tests.test_store.Load.test_a_missing_file_is_an_empty_tally`.
2. WHEN the file is not JSON, or is not names mapped to whole
   numbers above zero, `load` SHALL raise `StoreError` naming the
   file. Proved by
   `tests.test_store.Load.test_a_file_that_is_not_a_tally_is_refused`.
3. WHEN a tally is saved and loaded again, it SHALL be the same.
   Proved by `tests.test_store.Save.test_what_is_saved_is_loaded_back`.
4. The file SHALL hold one name per line, in order of name. Proved
   by `tests.test_store.Save.test_the_file_has_one_name_per_line_in_order`.
5. WHEN a save has finished, no other file SHALL be left beside the
   tally. Proved by
   `tests.test_store.Save.test_nothing_is_left_beside_the_file`.
6. WHEN asked to save what is not a tally, `save` SHALL raise
   `StoreError` and leave the file as it was. Proved by
   `tests.test_store.Save.test_what_is_not_a_tally_is_not_saved`.
7. A person SHALL be able to open the file and read their counts.
   By hand.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| JSON, one name per line, in order | a person can read it, and two saves of one tally give the same file (D2) | a database file; JSON on a single line |
| Write beside the file, then swap | a failure halfway leaves the old counts whole | writing over the file in place |
| What is not a tally is refused, never repaired | a guess could lose the owner's counts without a word | dropping the entries that do not fit |
| A whole number written as `3.0` in the file is read as `3`; `save` still takes only whole numbers that are `int`s. Taken, for review | `3.0` is a whole number, and a person or another program may write it so; in code, a float is a mistake that should show where it is made | refusing `3.0` as before; letting `save` take `3.0` too |
| `save` refuses what `load` would refuse | the mistake shows where it is made, before a file is written that cannot be read back | checking on `load` alone |

## 6. Map

- Why one readable file: [`../PLAN.md`](../PLAN.md), D2.
- The owner's words on it:
  [`../sources/first-plan.md`](../sources/first-plan.md#counting).

## 7. Open questions

None.

## 8. Built

**Outcome.** `load`, `save` and `StoreError` landed in one slice on
8 December 2026, with six tests. The build settled two things the
design had left open: names are written in order, and `save` checks
the tally before it writes.

**fix-15297c, 10 December 2026.** A count written in the file as
`3.0` (or `1e2`) was refused as not a whole number. Cause: the JSON
reader gives any number written with a point or an exponent as a
float, and the check took only an `int`. Now `load` reads a whole one
exactly from its text, as an `int`, so `3.0` is `3` and
`12345678901234567.0` keeps every digit; `1.5`, `0.0`, `-2.0`, `NaN`
and one with more digits than Python reads in a plain number are
refused. Proved by
`tests.test_store.Load.test_a_whole_number_written_with_a_point_is_a_count`,
`tests.test_store.Load.test_a_large_count_with_a_point_is_read_exactly`
and `tests.test_store.Load.test_a_count_with_a_point_is_refused_unless_whole_and_above_zero`.
