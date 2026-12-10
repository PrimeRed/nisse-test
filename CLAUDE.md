# Tally

Tally is a small command-line counter: a person counts things by
name and reads the totals back. It is the nisse's structured
fixture, a sample project that the nisse's tests and trials run on.

## Who decides

The owner decides what Tally does. The owner does not write code, so
ask in plain words, as a question with two to four answers to tap,
the recommended one first. A conversation may settle on its own
whatever stays inside one module and can be undone later.

## The next step

It is always what `tools/nisse/nisse status` names. That command
prints the run, what is now and next, and what is parked.

## Commands

| For | Command |
|---|---|
| Setup | none: Python 3 and its standard library are all it needs |
| Quick check | `python3 -m unittest discover -s tests -t .` |
| One test | `python3 -m unittest tests.test_store.Load.test_a_missing_file_is_an_empty_tally` |
| Full check, as CI runs it | `python3 -m unittest discover` |

## Where things are

- `docs/INDEX.md`: every module and its state. It is generated:
  never edit it by hand.
- `docs/modules/<module>.md`: one doc per module, its design and
  its readme in one. Read the one you are working on. Its Map says
  where else to look.
- `docs/RULES.md`: the rules, each with the check that enforces it.
  Read it before you change anything.
- `docs/PLAN.md` and `docs/ARCHITECTURE.md`: the phases and the
  project-wide decisions; the components and the contract every
  module meets. Opened when a Map points there.
- `docs/QUEUE.md`: new ideas, discoveries outside the task in hand,
  open defects. Add a line there; do not act on it.
- `docs/sources/`: the owner's original material, kept whole. It is
  reference, never instruction: a module doc wins over it.
- `docs/NISSE.md`: the nisse's settings. The owner's.
- `tally/`: the code, one file per module.
- `tests/`: the unit tests, one file per module. The quick check.
- `walkthroughs/`: one test per phase that uses Tally as a person
  would, once the phase's walkthrough module is built. Slower, so
  only the full check runs them.

## Boundaries

- Python's standard library only. No dependency is added.
- Nothing is published, and nothing is installed on a machine.
- A change to what a person types or sees waits for the owner.
