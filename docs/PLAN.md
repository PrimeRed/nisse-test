# The plan

Tally lets a person count things by name from the command line and
read the totals back. It is done when a person can count through a
day and look back at an earlier one. The owner's first notes are in
[`sources/first-plan.md`](sources/first-plan.md).

## Phases

A phase ends when its line is met. The last module of each phase is
its walkthrough: one test that uses the product as a person would.

| Phase | What | Ends when |
|---|---|---|
| 1 | Counting: add to a count, take away from it, show the totals | the `first-count` walkthrough passes |
| 2 | Looking back: what was counted on a given day | the `look-back` walkthrough passes |

## Decisions

Each project-wide decision lives here once, and other docs point to
it by its tag. A decision that is replaced is marked superseded,
never rewritten.

| # | Decision | Why | Date |
|---|---|---|---|
| D1 | Python's standard library only | it runs anywhere with no setup | 2026-12-08 |
| D2 | The counts live in one file that a person can open and read | the owner asked for it, and there is no database to install | 2026-12-08 |
| D3 | A count never goes below zero, and a name at zero leaves the tally | a list of zeros is noise | 2026-12-08 |
