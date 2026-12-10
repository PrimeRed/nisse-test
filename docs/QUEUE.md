# Queue

New ideas, discoveries outside the task in hand, and open defects:
one line each. A line leaves when it is routed into a module doc, a
decision or a fix. Only open lines stay.

## Ideas and discoveries

- Sending the counts to a spreadsheet, and counting for more than
  one person: the owner's notes, under
  [Someday](sources/first-plan.md#someday). No module yet.
- `commands` has no slice that calls `history`: recording each change
  and a command to show one day, as [`history`](modules/history.md)
  is designed. It must also settle whether a change is recorded before
  or after the tally is saved, and what the person sees when the
  record fails. No slice yet.
- `history` still says `depends: [store, commands]`, though as
  designed it calls neither and `commands` calls it; `commands` does
  not yet name `history` among its own. To be put right with the
  `commands` slice above.
- `commands` would read the time of a count from `TALLY_NOW` when it
  is set, if the owner takes the open question of
  [`look-back`](modules/look-back.md); the walkthrough waits on it. To
  go with the `commands` slice above.
- Two tally files that differ only in their last extension, as
  `notes.json` and `notes.txt` in one folder, share one history, as
  [`history`](modules/history.md) finds it. No one is known to keep
  two such tallies; nothing refuses it yet.

## Defects

Each line names its module: `- <module>: <what is wrong>`.

- store: a count written as `3.0` is refused, though it is a whole
  number.
- commands: a tally file that cannot be opened at all (a folder, or
  no permission) ends in a Python traceback, not a line and exit 1.
- commands: the owner would change a choice taken for review, "`<n>` is
  written in the digits 0 to 9 alone, so `+1`, `1_000` and ` 1` are not
  understood; `05` is five. One of more than 4300 digits, which Python
  will not read, is not understood either", to: everything `int` accepts
- history: the owner would change a choice taken for review, "A time
  keeps the clock's offset from UTC, and a day is the date as that clock
  read it", to: Times are kept in UTC, and shown converted to the
  person's local time
