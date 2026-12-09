---
module: look-back
state: stub
kind: walkthrough
phase: 2
order: 2
depends: [history]
files: [walkthroughs/test_look_back.py]
sources: [docs/sources/first-plan.md#looking-back]
connectors: []
done_check: python3 -m unittest walkthroughs.test_look_back
review: false
slices:
  - {id: 1, kind: design, title: "the design of the look back", size: S, state: todo}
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

1. A person who counted on two days can read the first day back.
2. A day on which nothing was counted says so plainly.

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
