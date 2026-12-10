"""store: the tally file. See docs/modules/store.md."""

import decimal
import json
import os
import sys


class StoreError(ValueError):
    """What was read or given is not a tally."""


def load(path):
    """Return the tally in the file at `path`: names mapped to counts.

    A path with no file gives an empty tally.
    """
    try:
        with open(path, encoding="utf-8") as file:
            counts = json.load(file, parse_float=_whole_as_int)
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


def _whole_as_int(text):
    """Read a number written with a point or an exponent, as `3.0`.

    A whole one is a count like any other, so it is given as an int,
    read exactly from the text. Any other, or one with more digits
    than Python reads in a number written without a point, stays a
    float, for the check to refuse.
    """
    number = decimal.Decimal(text)
    limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
    if number == number.to_integral_value() and (
            not limit or number.adjusted() < limit):
        return int(number)
    return float(text)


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
