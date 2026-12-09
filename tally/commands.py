"""commands: what a person types. See docs/modules/commands.md."""

from tally import store

TRY = "Try: add <name> [<n>], remove <name> [<n>], show or reset"
EMPTY = "Nothing counted yet."
DEFAULT_FILE = "tally.json"

DONE, NOT_A_TALLY, NOT_UNDERSTOOD = 0, 1, 2


def main(argv, out, err, env):
    """Run the command in `argv`, print on `out` and `err`.

    `env` is the environment as a mapping. Gives the exit code.
    """
    command = _understand(argv)
    if command is None:
        print(TRY, file=err)
        return NOT_UNDERSTOOD
    path = env.get("TALLY_FILE") or DEFAULT_FILE
    try:
        counts = store.load(path)
        lines = command(path, counts)
    except store.StoreError as error:
        print(error, file=err)
        return NOT_A_TALLY
    for line in lines:
        print(line, file=out)
    return DONE


def _understand(argv):
    """Give the function that does what `argv` asks, or None."""
    changes = {"add": _add, "remove": _remove}
    if argv[:1] and argv[0] in changes and len(argv) in (2, 3):
        change = changes[argv[0]]
        name, n = argv[1], argv[2] if len(argv) == 3 else "1"
        if _is_count(n):
            return lambda path, counts: change(path, counts, name, int(n))
    if argv == ["show"]:
        return _show
    if argv == ["reset"]:
        return _reset
    return None


def _is_count(text):
    """True when `text` is a whole number above zero, in digits 0-9.

    Python refuses to read a number of more than 4300 digits, so such
    a number is not understood either.
    """
    if not (text.isascii() and text.isdigit()):
        return False
    try:
        return int(text) > 0
    except ValueError:
        return False


def _add(path, counts, name, n):
    counts[name] = counts.get(name, 0) + n
    store.save(path, counts)
    return [_line(name, counts[name])]


def _remove(path, counts, name, n):
    """Take n away from the name's count, stopping at zero (D3).

    A name at zero leaves the tally. When nothing changes, as for a
    name never counted, the file is not written.
    """
    count = max(counts.get(name, 0) - n, 0)
    if name in counts:
        if count:
            counts[name] = count
        else:
            del counts[name]
        store.save(path, counts)
    return [_line(name, count)]


def _reset(path, counts):
    """Empty the tally. An empty tally is left as it is."""
    if counts:
        store.save(path, {})
    return [EMPTY]


def _show(path, counts):
    if not counts:
        return [EMPTY]
    return [_line(name, counts[name]) for name in sorted(counts)]


def _line(name, count):
    return f"{name}: {count}"
