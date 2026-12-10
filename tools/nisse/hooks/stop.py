#!/usr/bin/env python3
"""The Stop hook of a helper of the nisse.

On a slice's branch, `nisse/<slice>`, it keeps the helper from ending
its turn until `nisse finish` has pushed the slice with nothing left
unpushed since, `nisse park` has parked it, or `nisse blocked` has
reported it; or until a subcommand found nothing here for the helper
to do. It blocks at most eight times in a row, the platform's limit
(F2), and then lets the turn end. On every stop it measures the
helper's work, so that a helper that ends badly still leaves its
figures. On any other branch it does nothing: the owner's own
conversations are not a helper's.

Claude Code gives it the session's id and the path of its record, as
JSON on its input. It leaves no file in the checkout (F19).
"""

import json
import runpy
import sys
from pathlib import Path

sys.dont_write_bytecode = True
# The kit, from its own source, as its command runs it.
runpy.run_path(str(Path(__file__).resolve().parents[1] / "nisse"),
               run_name="nisse")
import cli  # noqa: E402
import plan  # noqa: E402
import repo  # noqa: E402

LIMIT = 8               # Blocks in a row, at most (F2).
MEASURED = 60           # Seconds for the figures: the hook has 120.
STOPS = "stops.json"    # The blocks so far, in the session's folder.
FINISH = "`tools/nisse/nisse finish`"
ENDS = (f"Finish it with {FINISH}. A choice that is the owner's is parked "
        "with `tools/nisse/nisse park`, and a task or an environment that is "
        "broken is reported with `tools/nisse/nisse blocked`. Then end your "
        "turn")


def unfinished(root, asked):
    """Why the helper may not end its turn yet, as a rule and its fix,
    or nothing."""
    said = cli.ending(asked)
    word = said.get("word")
    if word in ("parked", "blocked", "nothing"):
        return None
    if word != "finished":
        return (f"the slice {asked} is not finished, parked or reported "
                "blocked", ENDS)
    head = repo.sha(root, "HEAD")
    if head != said.get("commit"):
        return (f"this checkout is at {head[:7]}, and {FINISH} pushed "
                f"{str(said.get('commit'))[:7]}", f"Run {FINISH} again: it "
                "checks the work and pushes it. Then end your turn")
    if repo.git(root, "status", "--porcelain").strip():
        return ("the checkout has work that is not committed, made since "
                f"{FINISH} pushed {head[:7]}", f"Run {FINISH} again: it "
                "checks the work and pushes it. Keep notes and scratch files "
                "outside the checkout. Then end your turn")
    return None


def main():
    data, root = cli.hooked(sys.stdin.read())
    asked = cli.guarded(root)
    if not asked:
        return 0
    try:
        why = unfinished(root, asked)
    except Exception:   # A fault of the hook's own never holds a turn.
        why = None
    held = cli.kept(STOPS)
    blocks = held.get("blocks", 0) if held.get("slice") == asked else 0
    if data.get("stop_hook_active") is False or not isinstance(blocks, int):
        blocks = 0      # A stop of a turn of its own: a new count.
    blocks = blocks + 1 if why and blocks < LIMIT else 0
    cli.keep_json(STOPS, {"slice": asked, "blocks": blocks})
    # The figures, on every stop, after the decision and in the time
    # the hook can spare, so that a slow GitHub cannot cost the decision.
    record = data.get("transcript_path")
    try:
        cli.bounded(MEASURED, lambda: cli.measure_(root, [
            "--record", record] if isinstance(record, str) and record
            else []), "the figures took too long")
    except Exception:
        pass
    if blocks:
        rule, fix = why
        print(json.dumps({"decision": "block", "reason": plan.clean(
            f"nisse: you may not end your turn yet: {rule}. {fix}.")}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:      # Never a turn held on the hook's fault.
        print(f"nisse: the hook stopped on a fault of its own: {error}",
              file=sys.stderr)
        sys.exit(1)
