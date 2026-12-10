"""What `nisse finish` writes: the states a slice leaves in the module
docs, the count of its own failed attempts, and what it found, for the
slice's pull request.

A module doc's front matter is changed a line at a time, so that every
other line of the doc stays as its author wrote it.
"""

import json
import re
import textwrap
from collections import Counter

import docs_check
import measure
import plan

LIMIT = 3       # A step that fails this often in a row defers the slice.
COUNTS = "finish.json"
# What `finish` adds to a pull request's body starts here, and what
# `measure` adds before a `finish` has.
MARK = "<!-- nisse finish -->"
MEASURED = "<!-- nisse measure -->"
# A line of a Built entry that names the modules whose ground the slice
# changed, as `affects: history, look-back`.
AFFECTS = re.compile(r"^[ \t]*(?:[-*][ \t]+)?(?:\*\*)?affects:(?:\*\*)?"
                     r"[ \t]*(\S.*)$", re.I | re.M)
NONE = ("none", "nothing", "no module", "no other module")
DATED = re.compile(r"\d{4}-\d\d-\d\d")
WIDTH = 72      # The width a line the kit adds to a doc is wrapped to.


def matter(text):
    """A doc's lines, and the line that closes its front matter: 0 for
    a doc that has none."""
    lines = text.split("\n")
    bare = [line.rstrip() for line in lines]
    if bare[0].lstrip("﻿") != "---" or "---" not in bare[1:]:
        return lines, 0
    return lines, bare.index("---", 1)


def rewritten(line, new):
    """A line of front matter with new words. Its comment and its line
    ending stay."""
    written = line.rstrip()
    comment = written[len(docs_check.uncomment(written)):].strip()
    return new + ("  " + comment) * bool(comment) + line[len(written):]


def field(text, name, value):
    """A doc's text with one field of its front matter set. A field
    that is not there yet goes under the state."""
    lines, end = matter(text)
    for at in range(1, end):
        entry = docs_check.ENTRY.match(
            docs_check.uncomment(lines[at]).rstrip())
        if entry and entry.group(1) == name:
            lines[at] = rewritten(lines[at], f"{name}: {value}")
            return "\n".join(lines)
    if end:
        lines.insert(next((at + 1 for at in range(1, end)
                           if lines[at].startswith("state:")), end),
                     f"{name}: {value}" + "\r" * lines[0].endswith("\r"))
    return "\n".join(lines)


def landed(text, number, state="landed"):
    """A doc's text with one slice of its front matter set to `landed`,
    or to the state given."""
    lines, end = matter(text)
    for at in range(1, end):
        bare = docs_check.uncomment(lines[at]).rstrip()
        item = docs_check.ITEM.match(bare)
        inside = item.group(1).strip() if item else ""
        if inside[:1] != "{" or inside[-1:] != "}":
            continue
        parts = docs_check.split(inside[1:-1], ",")
        keys = [part.partition(":")[0].strip() for part in parts]
        held = {key: docs_check.scalar(part.partition(":")[2])
                for key, part in zip(keys, parts)}
        if plan.whole(held.get("id"), -1) == number and "state" in keys:
            where = keys.index("state")
            parts[where] = parts[where].partition(":")[0] + f": {state}"
            lines[at] = rewritten(lines[at], bare[:item.start(1)] + "{"
                                  + ",".join(parts) + "}")
            break
    return "\n".join(lines)


def affects(body):
    """The modules a doc's Built section names under `affects:`, each as
    often as it is named. A line that says `none` names none."""
    built = dict(docs_check.sections(body)).get("Built", "")
    names = []
    for line in AFFECTS.findall(docs_check.blank(docs_check.FENCE, built)):
        line = line.strip().rstrip(".").strip()
        if line.strip("`*").lower() not in NONE:
            names += [name.strip(" `*") for name in
                      re.split(r",|\band\b", line)]
    return [name for name in names if name]


def states(now, base, one, today):
    """The module docs as a finished slice leaves them.

    Gives {file: (field, value) pairs} for each doc that is to change,
    the state the slice's module gets, the modules to be looked over
    for it, and what is wrong with its `affects:` lines as (rule, fix)
    pairs. `now` is the plan the checkout gives and `base` the plan as
    main has it: a module is to be looked over when main says so, or
    when this slice names it under `affects:`.
    """
    module = now.named[one.module]
    state = module.after(one, bool(module.blocking()))
    mine = [("slice", one.id), ("state", state)]
    if state in docs_check.APPROVED and (
            module.state not in docs_check.APPROVED
            or not DATED.fullmatch(module.approved)):
        mine.append(("approved", today))
    if one.kind == "design" and module.review:
        mine.append(("review", "false"))    # It has been looked over.
    was = base.named.get(module.name)
    named = Counter(affects(module.body)) - Counter(
        affects(was.body) if was else [])
    wrong = [(f"its Built section says `affects: {plan.clean(name)}`, and "
              + ("a slice does not affect its own module"
                 if name == module.name else "that is no module"),
              f"In {module.file}, after `affects:` go the names of the "
              "other modules whose ground this slice changed, on one line "
              "with commas between, as `affects: history, look-back`. Each "
              "is the name of its doc. Where there is none, leave the line "
              "out") for name in named
             if name == module.name or name not in now.named]
    changes, review = {module.file: mine}, []
    for other in now.modules:
        before = base.named.get(other.name)
        if other is module:
            continue
        if other.name in named:
            review.append(other.name)
        want = other.name in named or (before.review if before
                                       else other.review)
        if want != other.review:
            changes[other.file] = [("review", "true" if want else "false")]
    return changes, state, review, wrong


def unqueued(text, line):
    """docs/QUEUE.md with one defect line taken out, as `plan.defects`
    reads a line: from its bullet to the next bullet, heading or blank
    line. The text as it was where the line is not there."""
    lines, inside, at = text.split("\n"), False, 0
    while at < len(lines):
        heading = re.match(r"## +(?:\d+\. +)?(.*?)\s*$", lines[at])
        if heading:
            inside = heading[1] == "Defects"
        elif inside and re.match(r"[-*] +", lines[at]):
            end = at + 1
            while end < len(lines) and lines[end].strip() \
                    and not re.match(r"[-*] +|#", lines[end]):
                end += 1
            said = " ".join(" ".join([re.sub(r"^[-*] +", "", lines[at])]
                                     + lines[at + 1:end]).split())
            if said == line:
                # The blank line that followed it goes with it.
                end += end < len(lines) and not lines[end].strip() and (
                    at > 0 and not lines[at - 1].strip())
                del lines[at:end]
                return "\n".join(lines)
            at = end
            continue
        at += 1
    return text


def queued(text, line, section="Defects"):
    """docs/QUEUE.md with a line added last under one of its sections,
    wrapped as its lines are. A section it lacks is added at its end.
    The text as it was where the section has the line already."""
    if line in plan.items(text, section):
        return text
    item = textwrap.wrap(line, WIDTH, initial_indent="- ",
                         subsequent_indent="  ", break_long_words=False,
                         break_on_hyphens=False)
    lines = text.split("\n")
    start = next((at for at, one in enumerate(lines) if re.fullmatch(
        rf"## +(?:\d+\. +)?{re.escape(section)}\s*", one)), None)
    if start is None:
        held = text.rstrip("\n")
        return "\n".join(([held, ""] if held else [])
                         + [f"## {section}", "", *item, ""])
    end = next((at for at in range(start + 1, len(lines))
                if re.match(r"#{1,6} ", lines[at])), len(lines))
    last = end
    while last > start + 1 and not lines[last - 1].strip():
        last -= 1
    # It joins a list that ends the section, or starts one of its own.
    head = last - 1
    while head > start and lines[head][:1] in (" ", "\t"):
        head -= 1
    listed = head > start and re.match(r"[-*] +", lines[head])
    return "\n".join(lines[:last] + [""] * (not listed) + item
                     + ([""] + lines[end:] if end < len(lines) else [""]))


def apply(text, changes):
    """A doc's text with the changes `states` gives for it."""
    for name, value in changes:
        text = landed(text, value) if name == "slice" \
            else field(text, name, value)
    return text


def counted(folder, name, step, failed):
    """How often in a row a step of `finish` has failed for a slice,
    this time counted in: a pass sets it back to nothing. Kept outside
    the checkout, in the session's own folder. With no step it only
    gives the step that has reached the limit, if one has."""
    try:
        kept = json.loads((folder / COUNTS).read_text(encoding="utf-8"))
        counts = {key: value for key, value in kept["failed"].items()
                  if type(value) is int} if kept["slice"] == name else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        counts = {}
    if not step:
        return next((key for key, value in counts.items()
                     if value >= LIMIT), "")
    counts[step] = counts.get(step, 0) + 1 if failed else 0
    try:
        (folder / COUNTS).write_text(json.dumps(
            {"slice": name, "failed": counts}), encoding="utf-8")
    except OSError:
        pass
    return counts[step]


def fit(line, most=160):
    """A line a command printed, fit to stand in a pull request."""
    return plan.clean(line).replace("```", "'''")[:most]


def found(commit, checks, said):
    """What `finish` found, for the slice's pull request: the checks
    that passed on the commit, the done-check's last lines as its
    evidence, and what the docs now say."""
    lines = ["## What `nisse finish` found", "",
             f"On the work of the commit {commit}, before it was pushed:", ""]
    for check in checks:
        command = fit(check["command"]).replace("`", "'")
        if check["exit"] is None:
            lines.append(f"- {check['step']}: not run, because "
                         + fit(check.get("why", "none is named")))
        else:
            lines.append(f"- {check['step']}: passed, `{command}`")
        if check.get("last"):
            lines += ["", "  ```text", *(f"  {fit(line)}" for line in
                                         check["last"]), "  ```"]
    return "\n".join(lines + ["", said])


def body(before, finding, signed):
    """A pull request's body with what `finish` found. What stood there
    before `finish` first wrote stays, and what an earlier `finish`
    wrote is replaced."""
    return opened(before, signed) + f"{MARK}\n{finding}{signed}"


def opened(before, signed):
    """What stood in a pull request's body before the kit wrote there,
    with room for what it writes next."""
    opening = plan.word(before).split(MARK)[0].split(MEASURED)[0]
    opening = opening.split(signed)[0] if signed in opening else opening
    return opening.rstrip() + "\n\n" if opening.strip() else ""


def costs(found, flagged, why):
    """What the helper's work cost, for the slice's pull request: the
    figures, and the helper's own words where the slice was flagged."""
    lines = ["", "", "## What it cost", ""]
    if not found:
        return "\n".join(lines + [
            "Not measured: no record of this session was found."])
    lines.append(measure.table(found, flagged))
    if flagged and why:
        lines += ["", "Why, in the helper's words:", "",
                  "> " + fit(why, 2000).replace("`", "'")]
    return "\n".join(lines)


def measured(before, table, signed):
    """A pull request's body with what `nisse measure` found, where no
    `finish` has written there yet."""
    return opened(before, signed) + (
        f"{MEASURED}\n## What the helper's work has cost so far\n\n{table}"
        f"{signed}")
