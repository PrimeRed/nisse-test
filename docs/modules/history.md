---
module: history
state: stub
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
  - {id: 1, kind: design, title: "the design of history", size: S, state: todo}
  - {id: 2, kind: build, title: "remember each change with its time", size: S, state: todo}
  - {id: 3, kind: build, title: "show the changes of one day", size: S, state: todo}
---

# history: when each thing was counted

## 1. Purpose

Remember when each change happened, so that a person can see what
they counted on a given day. In the owner's words: "At the end of
the week I want to see what I counted on Tuesday."

Not its purpose: charts, or totals over a week.

## 2. Behaviour

Not designed yet. This section will say what the module does, as
someone outside would see it: a state table for anything
interactive, operations as input and output for a service or
library.

## 3. Interface

Not designed yet. This section will give its public surface in prose
and signatures. It links to the source and does not copy it.

## 4. Acceptance

Draft. The design makes each line observable and says how it is
proved: a test, a trial, or by hand.

1. Every change to a count is remembered with its day and time.
2. A person can ask for one day and see that day's changes in order.
3. A day with nothing in it says so plainly.

## 5. Decisions

Not designed yet. This section will be a table: the decision, why,
and what else was considered. A decision that is replaced is marked
superseded, never rewritten.

## 6. Map

Not designed yet. This section will say where to look when the need
arises, and what each place is good for: a document and section, a
shelf file, a source file, the built module to take the pattern
from. Paths are relative to this doc.

## 7. Open questions

Not designed yet. Each question here will be ready to tap: two to
four answers with the recommended one first and its reason, whether
it blocks the build, whether it can be undone later, and who
answers.

## 8. Built

Nothing yet. Each slice will leave one short entry: what landed,
what the build settled that the design had not, the measured
figures, and `affects:` any other module whose ground it changed.
