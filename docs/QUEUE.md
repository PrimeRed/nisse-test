# Queue

New ideas, discoveries outside the task in hand, and open defects:
one line each. A line leaves when it is routed into a module doc, a
decision or a fix. Only open lines stay.

## Ideas and discoveries

- Sending the counts to a spreadsheet, and counting for more than
  one person: the owner's notes, under
  [Someday](sources/first-plan.md#someday). No module yet.
- `commands` has no slice for what `history` asks of it: recording
  each change, `TALLY_NOW`, the `day` command and a refused history,
  with the `Try:` line that names `day`, as
  [`commands`](modules/commands.md) is now designed. The walkthrough
  [`look-back`](modules/look-back.md) waits on them. No slice yet.
  When it is written, the owner settles four things a person would
  see: what a `TALLY_NOW` that is not a date and time with its offset
  does (the `Try:` line and exit 2, or a message that names it); the
  order of a `reset`'s changes, which share one time, on its `day`;
  whether `day` answers when `store` refuses the tally file; and
  whether a `reset` whose later change `history` refuses keeps its
  earlier ones in the history while the tally stays as it was.
- `history` still says `depends: [store, commands]`, though as
  designed it calls neither and `commands` calls it. `commands` names
  `history` among its own only once that is put right: both at once
  would be a loop, and the run would start no slice of either.
- Two tally files that differ only in their last extension, as
  `notes.json` and `notes.txt` in one folder, share one history, as
  [`history`](modules/history.md) finds it. No one is known to keep
  two such tallies; nothing refuses it yet.
- The brief of a look names no slice whose `affects:` line set it, so
  a helper greps every module doc and reads each in full to find
  what changed; naming that slice would save the search.

## Defects

Each line names its module: `- <module>: <what is wrong>`.

- commands: a tally file that cannot be opened at all (a folder, or
  no permission) ends in a Python traceback, not a line and exit 1.
  A history file that cannot be opened will do the same once
  `commands` records changes.
- commands: the owner would change a choice taken for review, "`<n>` is
  written in the digits 0 to 9 alone, so `+1`, `1_000` and ` 1` are not
  understood; `05` is five. One of more than 4300 digits, which Python
  will not read, is not understood either", to: everything `int` accepts
- commands: history depends line still names commands, so adding history
  to commands depends makes a loop, and a look slice may not add a
  slice. This cost commands-look a second pass after review, 2.44
  dollars, the dearest slice of the run.
