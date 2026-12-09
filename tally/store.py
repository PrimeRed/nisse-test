"""store: the tally file. See docs/modules/store.md."""

import json
import os


class StoreError(ValueError):
    """What was read or given is not a tally."""


def load(path):
    """Return the tally in the file at `path`: names mapped to counts.

    A path with no file gives an empty tally.
    """
    try:
        with open(path, encoding="utf-8") as file:
            counts = json.load(file)
    except FileNotFoundError:
        return {}
    except ValueError as error:
        raise StoreError(f"{path} is not a tally: {error}") from error
    _refuse_unless_tally(counts, path)
    return counts


def save(path, counts):
    """Write the tally to `path`, replacing the file whole.

    The new file is written beside the old one and then swapped in,
    so a write that fails halfway leaves the old counts.
    """
    _refuse_unless_tally(counts, path)
    beside = f"{path}.new"
    try:
        with open(beside, "w", encoding="utf-8") as file:
            json.dump(counts, file, indent=2, sort_keys=True,
                      ensure_ascii=False)
            file.write("\n")
        os.replace(beside, path)
    except BaseException:
        if os.path.exists(beside):
            os.unlink(beside)
        raise


def _refuse_unless_tally(counts, path):
    if not isinstance(counts, dict):
        raise StoreError(f"{path} is not a tally: no names and counts")
    for name, count in counts.items():
        if not isinstance(name, str):
            raise StoreError(f"{path} is not a tally: {name!r} is not a name")
        if type(count) is not int or count < 1:
            raise StoreError(
                f"{path} is not a tally: the count of {name!r} is "
                f"{count!r}, not a whole number above zero")
