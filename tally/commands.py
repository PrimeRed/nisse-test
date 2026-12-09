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
    if argv[:1] == ["add"] and len(argv) in (2, 3):
        name, n = argv[1], argv[2] if len(argv) == 3 else "1"
        if _is_count(n):
            return lambda path, counts: _add(path, counts, name, int(n))
    if argv == ["show"]:
        return _show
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


def _show(path, counts):
    if not counts:
        return [EMPTY]
    return [_line(name, counts[name]) for name in sorted(counts)]


def _line(name, count):
    return f"{name}: {count}"
