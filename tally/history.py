"""history: when each thing was counted. See docs/modules/history.md."""

import datetime
import json
import os
from collections import namedtuple

Change = namedtuple("Change", ["at", "name", "by"])
Change.__doc__ = """One change to a count.

`at` is a datetime with its offset from UTC, `name` is text, and `by`
is a whole number other than zero, above it for an add.
"""

_TAIL = 4096


class HistoryError(ValueError):
    """What was read or given is not a change."""


def record(tally_path, change):
    """Add `change` at the end of the history of the tally at `tally_path`.

    The history file is made if there is none. A last line cut off
    halfway is dropped first; a last line that reads as a change but
    has no end of line is kept, and the end of line added.
    """
    path = _history_path(tally_path)
    if os.path.abspath(path) == os.path.abspath(tally_path):
        raise HistoryError(
            f"{tally_path} cannot keep its own history: its name ends "
            f"in .history")
    _refuse_unless_change(change, path)
    line = _line(change, path)
    with open(path, "ab+") as file:
        _mend_the_end(file)
        file.write(line)


def _line(change, path):
    """The change as its line in the history file, in bytes."""
    text = json.dumps({"at": change.at.isoformat(timespec="seconds"),
                       "name": change.name, "by": change.by},
                      ensure_ascii=False) + "\n"
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as error:
        raise HistoryError(
            f"not a change for {path}: {change.name!r} is not a name "
            f"that can be written") from error


def _history_path(tally_path):
    """The history beside the tally: `tally.json` keeps `tally.history`."""
    return os.path.splitext(tally_path)[0] + ".history"


def _refuse_unless_change(change, path):
    if not isinstance(change, Change):
        raise HistoryError(f"not a change for {path}: {change!r}")
    at, name, by = change
    if not isinstance(name, str):
        raise HistoryError(f"not a change for {path}: {name!r} is not a name")
    if type(by) is not int or by == 0:
        raise HistoryError(
            f"not a change for {path}: {by!r} is not a whole number "
            f"other than zero")
    if not isinstance(at, datetime.datetime) or at.utcoffset() is None:
        raise HistoryError(
            f"not a change for {path}: {at!r} is not a time with its "
            f"offset from UTC")


def _mend_the_end(file):
    """Leave `file` ending in an end of line, or empty.

    A last line with no end of line is cut off at the last end of line
    when it does not read as a change, and ended when it does. Only the
    file's end is read.
    """
    size = file.seek(0, os.SEEK_END)
    start = size
    tail = b""
    while start > 0 and b"\n" not in tail:
        start = max(start - _TAIL, 0)
        file.seek(start)
        tail = file.read(size - start)
    if not tail or tail.endswith(b"\n"):
        return
    last = tail[tail.rfind(b"\n") + 1:]
    if _reads_as_change(last):
        file.seek(0, os.SEEK_END)
        file.write(b"\n")
    else:
        file.truncate(size - len(last))


def _reads_as_change(line):
    """True when `line`, as bytes, is one whole change."""
    try:
        item = json.loads(line.decode("utf-8"))
    except ValueError:
        return False
    if not isinstance(item, dict) or set(item) != {"at", "name", "by"}:
        return False
    try:
        at = datetime.datetime.fromisoformat(item["at"])
        _refuse_unless_change(Change(at, item["name"], item["by"]), "")
    except (TypeError, ValueError):
        return False
    return at.isoformat(timespec="seconds") == item["at"]
