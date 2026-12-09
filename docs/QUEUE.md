# Queue

New ideas, discoveries outside the task in hand, and open defects:
one line each. A line leaves when it is routed into a module doc, a
decision or a fix. Only open lines stay.

## Ideas and discoveries

- Sending the counts to a spreadsheet, and counting for more than
  one person: the owner's notes, under
  [Someday](sources/first-plan.md#someday). No module yet.

## Defects

Each line names its module: `- <module>: <what is wrong>`.

- store: a count written as `3.0` is refused, though it is a whole
  number.
- commands: a tally file that cannot be opened at all (a folder, or
  no permission) ends in a Python traceback, not a line and exit 1.
