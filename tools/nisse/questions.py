"""An open question of a module doc, as a script writes and answers it.

`nisse park` adds one, with the state `parked`. `nisse answer` writes
the owner's answer under it and takes the module on. A choice a helper
took for the owner's review is a row of the doc's Decisions table, and
`nisse answer` writes the owner's word on it into that row. A doc's
text is changed a line at a time, so that every other line stays as
its author wrote it.
"""

import re
import textwrap

import plan

SECTION = re.compile(r"^## (?:\d+\. )?Open questions[ \t]*\r?$", re.M)
HEADING = re.compile(r"^### +(.*?)[ \t]*\r?$", re.M)
DECIDED = re.compile(r"^Decided:[ \t]*(.*(?:\n[ \t]+\S.*)*)", re.M)
FLAGS = ("Blocks the build", "Can be undone", "Decides")
MARK = "(recommended)"
WIDTH = 72
ACCOUNT = re.compile(r"`([^`\s]+)`")
YES_NO = re.compile(r"(yes|no)\b", re.I)
UNDO = re.compile(r"^- Can be undone:\s*(yes|no)\s*$", re.M | re.I)
# A choice a helper took and left for the owner to review, as it marks
# it in a row of Decisions, and the words that take the mark's place
# once the owner has answered: kept, or to be changed.
DECISIONS = re.compile(r"^## (?:\d+\. )?Decisions[ \t]*\r?$", re.M)
REVIEW = re.compile(r"\b(t)aken, for review\b", re.I)
REVIEWED = re.compile(r"\b(t)aken, and (kept|to be changed), as the owner "
                      r"answered on ([0-9]{1,2} [A-Z][a-z]+ [0-9]{4})", re.I)
KEEP = ("keep", "keep it")


def one_line(text):
    return " ".join(plan.clean(text).split())


def wrong(question, answers, undo):
    """What is wrong with a question a helper asks to park with, each
    as a rule."""
    rules = []
    if not question or question.startswith("#"):
        rules.append("it was not given the question, in plain words on "
                     "one line")
    if not 2 <= len(answers) <= 4:
        rules.append(f"it was given {len(answers)} "
                     f"answer{'s' * (len(answers) != 1)}, and a question "
                     "has two to four for the owner to tap")
    for answer in answers:
        if answer.split(":")[0].strip() in FLAGS + ("Decided",) \
                or answer.startswith(("#", "-")):
            rules.append(f"the answer `{answer[:60]}` would not be read as "
                         "an answer")
    if len(set(answers)) < len(answers):
        rules.append("two of its answers are the same")
    if undo not in ("yes", "no"):
        rules.append("it was not told whether the choice can be undone "
                     "later, as `undo=yes` or `undo=no`")
    return rules


def parts(answer):
    """An answer's words and its reason: split at the first `: ` that
    is not inside backticks, as in "Yes, as `a: 3`: it shows"."""
    ticks = 0
    for at, char in enumerate(answer):
        if char == "`":
            ticks += 1
        elif answer.startswith(": ", at) and not ticks % 2:
            return answer[:at], answer[at + 2:]
    return answer, ""


def item(text):
    return "\n".join(textwrap.wrap(
        text, WIDTH, initial_indent="- ", subsequent_indent="  ",
        break_long_words=False, break_on_hyphens=False))


def block(question, answers, undo):
    """A question in the shape the docs check asks for: the answer the
    helper recommends first, and the owner to decide. It blocks the
    build: that is why its module is parked."""
    first, *rest = (one_line(one) for one in answers)
    if MARK not in first:
        what, why = parts(first)
        first = f"{what} {MARK}" + f": {why}" * bool(why)
    return "\n".join([
        f"### {question}", "", *map(item, [first, *rest]),
        "- Blocks the build: yes", f"- Can be undone: {undo}",
        "- Decides: the owner"])


def section(text):
    """Where a doc's Open questions section begins, under its heading,
    and where it ends. Nothing for a doc that has none."""
    found = SECTION.search(text)
    if not found:
        return None
    after = re.search(r"^## ", text[found.end():], re.M)
    return found.end(), found.end() + after.start() if after else len(text)


def added(text, asked):
    """A doc's text with a question added under Open questions, last.
    A section that said `None.` says it no longer. Nothing for a doc
    that has no such section."""
    span = section(text)
    if not span:
        return None
    start, end = span
    held = text[start:end].strip()
    if held.rstrip(".").strip() == "None":
        held = ""
    return (text[:start] + "\n\n" + (held + "\n\n") * bool(held) + asked
            + "\n" + ("\n" + text[end:]) * (end < len(text)))


def asked(text):
    """Each question of a doc: its title, where its heading ends, and
    the text under it, in the doc's order."""
    span = section(text)
    if not span:
        return []
    start, end = span
    heads = list(HEADING.finditer(text, start, end))
    return [{"title": one_line(head.group(1)), "at": head.end(),
             "rest": text[head.end():(heads[at + 1].start()
                                      if at + 1 < len(heads) else end)]}
            for at, head in enumerate(heads)]


def named(questions, title):
    """The questions a title stands for: the one that has it, letter
    for letter, or else every one that holds its words."""
    want = one_line(title).casefold()
    same = [one for one in questions if one["title"].casefold() == want]
    return same or [one for one in questions
                    if want and want in one["title"].casefold()]


def answers(rest):
    """The answers under a question, each on one line, as the docs
    check reads them."""
    lines = [re.sub(r"\s+", " ", line) for line in
             re.findall(r"^- (.+(?:\n  +.+)*)", rest, re.M)]
    return [line for line in lines if line.split(":")[0] not in FLAGS]


def blocks(rest):
    return bool(re.search(r"^- Blocks the build:\s*yes\s*$", rest,
                          re.M | re.I))


def decided(rest):
    """What a question's `Decided:` line says, or nothing."""
    found = DECIDED.search(rest)
    return one_line(found.group(1)) if found else ""


def chosen(rest, choice):
    """The answer a choice stands for: an answer by its number, in its
    own words without its reason, or the words that were typed. With
    it, or in its place, what is wrong with the choice."""
    offered = answers(rest)
    choice = one_line(choice)
    if re.fullmatch(r"[0-9]{1,3}", choice):
        if not 1 <= int(choice) <= len(offered):
            return "", (f"the question has {len(offered)} answers, and "
                        f"`{choice}` is none of them")
        said = parts(offered[int(choice) - 1])[0]
        return said.replace(MARK, "").strip().rstrip(".:"), ""
    said = choice.rstrip(".")
    return said, "" if said else "it was not told the owner's answer"


def answered(text, question, answer, when, who="the owner"):
    """A doc's text with the answer written under a question: the line
    that closes it."""
    line = "\n".join(textwrap.wrap(
        f"Decided: {answer}, by {who}, {when}.", WIDTH,
        subsequent_indent="  ", break_long_words=False,
        break_on_hyphens=False))
    return text[:question["at"]] + "\n\n" + line + text[question["at"]:]


def accounts(title, connectors):
    """The connected accounts of a module that a question's title
    names, in backticks."""
    return [name for name in ACCOUNT.findall(title) if name in connectors]


def unparked(module):
    """The state of a parked module once nothing holds it: what its
    slices say. `stub` before its design slice has landed, where it
    has one."""
    landed = [one for one in module.slices if one.state == "landed"]
    if module.slices and len(landed) == len(module.slices):
        return "built"
    if any(one.kind == "build" for one in landed):
        return "building"
    if any(one.kind == "design" for one in module.slices) and not any(
            one.kind == "design" for one in landed):
        return "stub"
    return "designed" if module.blocking() else "approved"


def undo(rest):
    """Whether a question's choice can be undone later: `yes`, `no`, or
    nothing where its doc does not say."""
    found = UNDO.search(rest)
    return found[1].lower() if found else ""


def waiting(text):
    """Each open question of a doc that has no answer yet: its title,
    its answers, whether it blocks the build and whether its choice can
    be undone."""
    return [{"question": one["title"], "answers": answers(one["rest"]),
             "blocks": blocks(one["rest"]), "undo": undo(one["rest"])}
            for one in asked(text) if not decided(one["rest"])]


def cells(line):
    """The cells of a table's row, each on one line."""
    return [one_line(cell) for cell in
            re.split(r"(?<!\\)\|", line.strip())[1:-1]]


def taken(text):
    """Each choice of a doc's Decisions table that a helper took for the
    owner's review, answered or not: its row's line, the choice, its
    why and what was considered, and how the owner answered it:
    `kept`, `to be changed`, or nothing yet."""
    found = DECISIONS.search(text)
    if not found:
        return []
    after = re.search(r"^## ", text[found.end():], re.M)
    part = text[found.end():found.end() + after.start() if after
                else len(text)]
    rows = []
    for line in part.split("\n"):
        said = REVIEWED.search(line)
        if not line.strip().startswith("|") or not (
                said or REVIEW.search(line)):
            continue
        held = cells(line) + ["", "", ""]
        rows.append({"line": line, "choice": held[0], "why": held[1],
                     "considered": held[2],
                     "answered": said[2].lower() if said else ""})
    return rows


def reviewing(rows, words):
    """The choices taken for review that words stand for: the one whose
    choice it is, letter for letter, or else every one that holds the
    words."""
    want = one_line(words).casefold()
    same = [one for one in rows if one["choice"].casefold() == want]
    return same or [one for one in rows
                    if want and want in one["choice"].casefold()]


def review_answer(row, choice):
    """What the owner's choice says of a choice taken for review: kept,
    or changed to an answer, with that answer. With it, or in its place,
    what is wrong with the choice. Answer 1 keeps it, and answer 2 is
    what was considered."""
    choice = one_line(choice)
    offered = ["keep"] + [row["considered"]] * bool(row["considered"])
    if re.fullmatch(r"[0-9]{1,3}", choice):
        if not 1 <= int(choice) <= len(offered):
            return None, "", (f"the choice has {len(offered)} answer"
                              f"{'s' * (len(offered) > 1)}, and `{choice}` "
                              "is none of them")
        choice = offered[int(choice) - 1]
    said = choice.rstrip(".")
    if not said:
        return None, "", "it was not told the owner's answer"
    if said.casefold() in KEEP:
        return True, "", ""
    return False, said, ""


def reviewed(text, row, kept, when):
    """A doc's text with the owner's word written into the row of a
    choice taken for review, in the place of its mark."""
    line = REVIEW.sub(lambda found: (
        f"{found[1]}aken, and {'kept' if kept else 'to be changed'}, as "
        f"the owner answered on {when}"), row["line"], count=1)
    at = text.index(row["line"])
    return text[:at] + line + text[at + len(row["line"]):]


def to_change(module, row, answer):
    """The defect line that a choice the owner would change leaves in
    the queue, for a fix to put right."""
    found = REVIEW.search(row["choice"])
    what = row["choice"][:found.start()].strip().rstrip(".,;") \
        if found and found.start() else row["choice"]
    return one_line(f"{module}: the owner would change a choice taken for "
                    f"review, \"{what}\", to: {answer}")


def accepted(proposal, run, when):
    """The line an analyst's proposal the owner said yes to leaves in the
    queue, under Ideas and discoveries, until adapt makes it."""
    return one_line(f"{proposal.rstrip('.')}. {proposed(run)}, and the "
                    f"owner said yes on {when}: a change to the process, "
                    "made through adapt.")


def proposed(run):
    return f"The analyst proposed it at the close of run {run}"
