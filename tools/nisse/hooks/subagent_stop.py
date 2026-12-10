#!/usr/bin/env python3
"""The SubagentStop hook of a helper of the nisse: the review record.

When the kit's reviewer ends in a helper on a slice's branch, it keeps
what the reviewer was given and what it answered: the files of the
diff in `.git/nisse-review.diff`, that file's checksum, and the
answer. `nisse finish` asks for the record and puts the review in the
pull request. Any other subagent, and any other branch, it leaves
alone. It never holds a subagent back.

Claude Code gives it the subagent's name, its id, its last message and
the path of its record, as JSON on its input. A subagent may answer in
text or hand its answer back with a tool call, which leaves its last
message without text (F14): the record holds either. It leaves no
file in the checkout (F19).
"""

import runpy
import sys
from pathlib import Path

sys.dont_write_bytecode = True
# The kit, from its own source, as its command runs it.
runpy.run_path(str(Path(__file__).resolve().parents[1] / "nisse"),
               run_name="nisse")
import cli  # noqa: E402
import review  # noqa: E402


def main():
    data, root = cli.hooked(sys.stdin.read())
    if data.get("agent_type") != review.REVIEWER:
        return 0
    asked = cli.guarded(root)
    if not asked:
        return 0
    answer = review.chosen(data.get("last_assistant_message"),
                           data.get("agent_transcript_path"))
    review.keep(cli.scratch(), root, asked, data.get("agent_id"), answer)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:      # Never a turn held on the hook's fault.
        print(f"nisse: the hook stopped on a fault of its own: {error}",
              file=sys.stderr)
        sys.exit(1)
