"""The review of a helper's slice, and the record a hook keeps of it
(see the `helper` module, D9).

A helper writes its slice's whole diff into git's own folder, where
git never counts it as work, and calls the kit's reviewer on it. When
the reviewer ends, the SubagentStop hook keeps what it was given and
what it answered, in the session's own folder outside the checkout
(F19, F20). `nisse finish` asks for that record before it pushes, and
puts the review in the pull request. The review is an aid, not a gate:
a helper set on getting round it could.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import measure

REVIEWER = measure.REVIEWER     # The kit's reviewer, by its agent's name.
# Where the helper's skill has git write the diff, from the project's
# folder: `git diff --merge-base origin/main --output=.git/nisse-review.diff`.
DIFF = ".git/nisse-review.diff"
KEPT = "review.json"            # The record, in the session's folder.
LONGEST = 6000                  # The most of an answer that is kept.
NEWEST = 20                     # The reviews kept, the newest.
SHOWN = 40                      # The most lines of an answer shown.


def git(root, *args, env=None):
    """What one git command prints, as bytes, or None where it fails."""
    try:
        run = subprocess.run(["git", "-C", str(root), *args],
                             stdin=subprocess.DEVNULL, capture_output=True,
                             timeout=120, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None if run.returncode else run.stdout


def paths(root, diff):
    """The files a diff changes, as git reads them from it: under its
    new name where it moved one. None where git cannot read the file
    as a diff, or it changes nothing."""
    said = git(root, "apply", "--numstat", "-z", str(diff))
    if not said:
        return None
    found = []
    for one in said.decode("utf-8", "surrogateescape").split("\0"):
        parts = one.split("\t", 2)
        if len(parts) == 3 and parts[2]:
            found.append(parts[2])
    return sorted(set(found)) or None


def work(root, base="origin/main"):
    """The files the slice's work changes now, read as the review's
    diff would give them. Git works on a copy of its index, outside the
    project, so that asking changes nothing there. None where the diff
    cannot be read."""
    env = dict(os.environ)
    with tempfile.TemporaryDirectory() as scratch:
        index = git(root, "rev-parse", "--git-path", "index")
        if index is None:
            return None
        index = Path(root, index.decode().strip())
        if index.is_file():
            shutil.copy(index, Path(scratch, "index"))
        env["GIT_INDEX_FILE"] = str(Path(scratch, "index"))
        diff = Path(scratch, "work.diff")
        if git(root, "add", "-N", ".", env=env) is None or git(
                root, "diff", "--merge-base", base, f"--output={diff}",
                env=env) is None:
            return None
        return paths(root, diff) or []


HANDBACK = "SubagentHandback"   # The tool a subagent answers by (F14).


def said(block):
    """What one block of a subagent's message says: its text, or what
    it hands back to its caller with `SubagentHandback`."""
    if not isinstance(block, dict):
        return ""
    text = block.get("text") if block.get("type") == "text" else None
    if block.get("type") == "tool_use" and block.get("name") == HANDBACK:
        given = block.get("input")
        text = given.get("message") if isinstance(given, dict) else None
    return text if isinstance(text, str) else ""


def answered(path):
    """The reviewer's answer: what its record's last answer said, in
    text or handed back."""
    for entry in reversed(measure.read(path) if path else []):
        message = entry.get("message")
        if entry.get("type") != "assistant" or not isinstance(message, dict):
            continue
        content = message.get("content")
        told = content if isinstance(content, str) else "".join(
            map(said, content)) if isinstance(content, list) else ""
        if told.strip():
            return told.strip()
    return ""


def chosen(given, path):
    """The answer a review is kept with: of what the hook was given as
    the last message and what the record says, the first in the
    reviewer's form, else the first that says anything."""
    answers = [given.strip() if isinstance(given, str) else "",
               answered(path if isinstance(path, str) else "")]
    return next((one for one in answers if form(one)), None) or next(
        (one for one in answers if one), "")


FORM = re.compile(r"[#*\s]*(?:Findings: (\d+)|(No review:.*?))[*.\s]*")


def form(answer):
    """The answer's first line in the reviewer's form: `Findings: <n>`,
    or `No review:` and why. A line of its own before it is let pass."""
    return next((found for found in map(FORM.fullmatch, str(
        answer).splitlines()) if found), None)


def findings(answer):
    """Whether the answer reviewed anything, and the count of its
    findings. An answer with no line in the reviewer's form, an empty
    one among them, reviewed nothing."""
    found = form(answer)
    return bool(found and found[1]), int(found[1]) \
        if found and found[1] else None


def read(folder, name):
    """The reviews this session's record holds of a slice, oldest
    first."""
    try:
        kept = json.loads((Path(folder) / KEPT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [one for one in kept if isinstance(one, dict)
            and one.get("slice") == name] if isinstance(kept, list) else []


def keep(folder, root, name, agent, answer):
    """Record a review of a slice that has just ended: what it was
    given, by the files its diff changes and the diff's checksum, and
    what it answered."""
    diff = Path(root) / DIFF
    try:
        data = diff.read_bytes()
    except OSError:
        data = b""
    reviewed, count = findings(answer)
    one = {"slice": name, "agent": str(agent or ""),
           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "diff": hashlib.sha256(data).hexdigest() if data else "",
           "paths": (paths(root, diff) or []) if data else [],
           "reviewed": reviewed, "findings": count,
           "answer": answer[:LONGEST]}
    path = Path(folder) / KEPT
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        kept = kept if isinstance(kept, list) else []
    except (OSError, ValueError):
        kept = []
    path.write_text(json.dumps((kept + [one])[-NEWEST:]), encoding="utf-8")
    return one


COMMAND = ("git add -N . && git diff --merge-base origin/main "
           f"--output={DIFF}")
WRITE = (f"Write the slice's whole diff with `{COMMAND}`, call the subagent "
         f"`{REVIEWER}` on it as your skill says, fix what it finds that is "
         "real, and run `tools/nisse/nisse finish` again")
AGAIN = (f"Write the diff again with `{COMMAND}`, call `{REVIEWER}` on it "
         "once more, fix what it finds that is real, and run "
         "`tools/nisse/nisse finish` again")


def wanted(reviews, now):
    """What is wrong with a slice's reviews, as (rule, fix) pairs: none
    in this session, the newest reviewed nothing, or it saw an older
    diff, one without a file the work now changes. `now` is the files
    the work changes, as `work` gives them."""
    if not reviews:
        return [("no review of this slice is recorded in this session. "
                 "Every kind of slice but garden is reviewed once by the "
                 "kit's reviewer, before it is finished", WRITE)]
    newest = reviews[-1]
    if not newest.get("reviewed") or not newest.get("paths"):
        found = form(newest.get("answer", ""))
        why = (found[2] if found and found[2] else "its answer has no line "
               "in the reviewer's form, neither `Findings: <n>` nor `No "
               "review:`") if not newest.get("reviewed") else (
            f"the diff's file {DIFF} was missing or empty, or no diff git "
            "can read")
        return [("the newest review reviewed nothing: " + why, WRITE)]
    unseen = sorted(set(now or []) - set(newest["paths"]))
    if unseen:
        more = f" and {len(unseen) - 3} more" if len(unseen) > 3 else ""
        return [("the newest review saw an older diff: the work now "
                 f"changes {', '.join(unseen[:3])}{more}, which that diff "
                 "did not", AGAIN)]
    return []


def told(reviews):
    """The review, for the slice's pull request: how often the reviewer
    was called, and its last answer."""
    if not reviews:
        return ""
    newest = reviews[-1]
    lines = [line.rstrip()[:400].replace("```", "'''") for line in str(
        newest.get("answer", "")).strip().splitlines()]
    if len(lines) > SHOWN:
        lines[SHOWN:] = [f"... and {len(lines) - SHOWN} more lines."]
    times = len(reviews)
    return "\n".join([
        "", "", "## The review", "",
        f"The kit's reviewer, `{REVIEWER}`, was called "
        f"{'once' if times == 1 else f'{times} times'} on this slice. Its "
        f"last answer, on a diff of {len(newest.get('paths', []))} "
        f"file{'s' * (len(newest.get('paths', [])) != 1)}:", "",
        "```text", *lines, "```"])


def summed(reviews):
    """The reviews in figures, for `finish`'s answer."""
    if not reviews:
        return None
    return {"runs": len(reviews), "findings": reviews[-1].get("findings")}
