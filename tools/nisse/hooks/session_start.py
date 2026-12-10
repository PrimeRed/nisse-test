#!/usr/bin/env python3
"""The session-start hook of a project with the nisse's kit.

Every conversation in the project begins with the state in view and a
working checkout: it prints `nisse status` and runs the project's
setup, the `setup` that docs/NISSE.md names. Claude Code adds what it
prints to the conversation, up to 10,000 characters, and runs it again
on a resume (F2). The setup runs once in a session: run again, the hook
leaves the checkout as one run did. It also marks that the project's
hooks run in this session, which `nisse begin` asks before a helper
builds anything.

It leaves no file in the checkout (F19). What it keeps is in the
session's own folder (F20).
"""

import runpy
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
# The kit, from its own source, as its command runs it.
runpy.run_path(str(Path(__file__).resolve().parents[1] / "nisse"),
               run_name="nisse")
import cli  # noqa: E402
import plan  # noqa: E402

LONGEST = 9000          # Characters printed: the platform takes 10,000.
LIMIT = 540             # Seconds the setup may take: the hook has 600.
STATUS = 45             # Seconds for the state, which GitHub gives.
SETUP = "setup.json"    # The setup's last run, in the session's folder.


def setup(root):
    """The project's setup, run unless it ran already in this session:
    the lines that say how it went."""
    setting = plan.front(root / "docs" / "NISSE.md")[0].get("setup")
    command = plan.word(setting)
    if setting and not command:
        return ["setup: the `setup` of docs/NISSE.md is not one command, "
                "so it was not run."]
    if not command:
        return []
    done = cli.kept(SETUP)
    if done.get("command") == command and done.get("exit") == 0:
        return ["setup: ran already in this session."]
    result, _, said = cli.checked(
        root, "setup", command, "it is the `setup` of docs/NISSE.md, which "
        "readies a fresh clone. Until it passes, the checks may not start "
        "here", limit=LIMIT)
    cli.keep_json(SETUP, {"command": command, "exit": result["exit"]})
    return said


def main():
    data, root = cli.hooked(sys.stdin.read())
    cli.keep_json(cli.LIVE, {
        "source": str(data.get("source") or ""),
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    lines = []
    for part in (lambda: cli.bounded(STATUS, lambda: cli.status(root)[1], (
            f"GitHub did not answer in {STATUS} s, so the state is not "
            "shown. `tools/nisse/nisse status` gives it")),
            lambda: setup(root)):
        try:
            lines += part()
        except Exception as error:      # The rest still runs.
            lines.append(plan.clean(f"nisse: a part of the session-start "
                                    f"hook stopped: {error}"))
    said = "\n".join(lines)
    print(said if len(said) <= LONGEST else said[:LONGEST] + " ...")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:      # Never a turn held on the hook's fault.
        print(f"nisse: the hook stopped on a fault of its own: {error}",
              file=sys.stderr)
        sys.exit(1)
