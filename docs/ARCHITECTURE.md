# Architecture

## Components

| Part | Does | Talks to |
|---|---|---|
| `tally/store.py` | reads and writes the tally file | the disk |
| `tally/commands.py` | turns what a person types into a change and a printed line | `store`; `history` (phase 2) |
| `tally/history.py` | remembers when each change happened (phase 2) | the disk; `commands` calls it |

`python3 -m tally` runs `tally/__main__.py`, which only hands
`commands` what was typed, the streams to print on, the
environment and the machine's local time zone. No other module prints or reads the environment.

## The contract every module meets

- Its code is one file under `tally/`, and its tests are
  `tests/test_<module>.py`. `commands` also owns
  `tally/__main__.py`. A walkthrough is one test file under
  `walkthroughs/` and has no code of its own.
- Its done-check is its own test file, run alone.
- For bad input it raises an error of its own, by name, and never
  prints. `commands` alone turns such an error into a line for the
  person and an exit code.
- Python's standard library only (D1 in [`PLAN.md`](PLAN.md)).

## What the build refuses

- A failing unit test or walkthrough: the full check runs them all.
- A doc out of format: `tools/nisse/nisse check`.
