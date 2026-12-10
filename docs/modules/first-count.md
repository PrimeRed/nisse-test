---
module: first-count
state: built
approved: 2026-12-08
kind: walkthrough
phase: 1
order: 3
depends: [store, commands]
files: [walkthroughs/__init__.py, walkthroughs/test_first_count.py]
sources: [docs/sources/first-plan.md#counting]
connectors: []
done_check: python3 -m unittest walkthroughs.test_first_count
review: false
slices:
  - {id: 1, kind: build, title: "a first count, from an empty folder to the totals", size: S, state: landed}
---

# first-count: the walkthrough of phase 1

## 1. Purpose

Show that phase 1 works as a whole: one test that counts the way a
person would, from an empty folder, through the real command line.
Every module passing alone does not show that.

Not its purpose: trying each command's corners. Those are in the
tests of `commands`.

## 2. Behaviour

The test starts in an empty folder and types these, in order:

| Step | Typed after `python3 -m tally` | Seen |
|---|---|---|
| 1 | `show` | `Nothing counted yet.` |
| 2 | `add coffee` | `coffee: 1` |
| 3 | `add boxes 12` | `boxes: 12` |
| 4 | `add coffee` | `coffee: 2` |
| 5 | `remove boxes 2` | `boxes: 10` |
| 6 | `show` | `boxes: 10`, then `coffee: 2` |
| 7 | `remove coffee 5` | `coffee: 0` |
| 8 | `show` | `boxes: 10` |

Each step is a process of its own, as it is for a person. At the
end the folder holds one file, `tally.json`.

## 3. Interface

None of its own. It uses `python3 -m tally`, run from the empty
folder with the project's folder on Python's path, and no
`TALLY_FILE` set.

## 4. Acceptance

1. WHEN the eight steps are typed in order, each SHALL print what
   the table says and end with exit code 0. Proved by
   `walkthroughs.test_first_count.FirstCount.test_each_step_prints_what_the_table_says_and_ends_with_0`.
2. Each step SHALL run as a process of its own. Proved by
   `walkthroughs.test_first_count.FirstCount.test_each_step_runs_as_a_process_of_its_own`.
3. At the end the folder SHALL hold `tally.json` and nothing else.
   Proved by
   `walkthroughs.test_first_count.FirstCount.test_the_folder_ends_with_tally_json_alone`.

## 5. Decisions

| Decision | Why | Considered |
|---|---|---|
| A new process for every step | that is how a person uses it, and it shows the counts live in the file and not in memory | calling `main` eight times in one process |
| It lives in `walkthroughs/`, outside the quick check | starting eight processes is slow beside a unit test | a place among the unit tests |

## 6. Map

- What each command does and prints: [`commands`](commands.md),
  Behaviour.
- Why every phase ends this way: [`../PLAN.md`](../PLAN.md), Phases.

## 7. Open questions

None.

## 8. Built

**Slice 1, a first count.** `walkthroughs/test_first_count.py`
types the eight steps once, each with `python3 -m tally` in a
process of its own in an empty folder, and three tests look at what
was seen: the lines and exit codes, that there were eight processes,
none of them the test's own, and that the folder ends with
`tally.json` alone. All eight steps pass with `commands` as built; the whole
walkthrough takes about 0.2 seconds. The build settled how acceptance 1
is read: the table's column is what a person sees, which takes in
the error stream, so a step's output must be exactly its lines and
its error stream empty.
