"""What a helper's slice cost, from the helper's own record (D14).

A session's record is the file of every request it made and every
tool's answer, in its own container (F14). Only the helper can read
it, so `nisse finish` measures there, and so does the Stop hook. The
figures are counted the same way for every slice, at no cost, and a
slice is flagged when one passes its ceiling. Nothing here changes
anything but the session's own scratch folder.
"""

import json
import os
import re
import shlex
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

REVIEWER = "nisse-reviewer"     # The kit's reviewer, by its agent's name.
# What a token of each kind costs, counted in fresh input tokens: the
# ratios of the API's prices, which are the same for every model. So
# `cost` compares slices whatever model built them.
WEIGHTS = {"fresh": 1.0, "cached": 0.1, "written_5m": 1.25,
           "written_1h": 2.0, "output": 5.0}
# The kit's starting ceilings. They are guesses, to be replaced by the
# Phase 2 trial's figures. A figure over its ceiling flags the slice.
CEILINGS = {
    "steps": 10,            # requests the helper made. The Phase 2 trial: low on purpose
    "peak": 300000,         # tokens of context at the fullest
    "rereads": 6,           # files read more than once
    "full_checks": 8,       # runs of the full check, outside `finish`
    "cold": 1,              # times the whole context was cached anew
    "largest": 50000,       # characters of the largest tool output
    "per_line": 10000,      # cost per changed line, until medians stand
}
SAID = {"steps": "steps", "peak": "peak context, in tokens",
        "rereads": "files read more than once",
        "full_checks": "runs of the full check outside `finish`",
        "cold": "cold rebuilds of the cache",
        "largest": "characters of the largest tool output",
        "per_line": "cost per changed line"}
ENOUGH = 5      # Slices of a size before their median stands in.
TWICE = 2       # Past this many times the median, a slice is flagged.
KEPT = 25       # Figures of each size carried from run to run.
TOP = 3         # The largest outputs, and the files read again, named.
# A word that sends a command's output elsewhere: what follows a check
# that is run this way is still the check.
SENT = re.compile(r"[0-9&]?[<>]")


def located(session, folder=None):
    """The record of a session by its id, or nothing. A cloud session
    keeps it in Claude Code's own folder, `~/.claude` unless
    `CLAUDE_CONFIG_DIR` names another, under `projects/`, in a folder
    named for where it was started."""
    if not session or not re.fullmatch(r"[\w-]+", session):
        return None
    folder = Path(folder or Path.home() / ".claude") / "projects"
    try:
        found = [path for path in folder.glob(f"*/{session}.jsonl")
                 if path.is_file()]
    except OSError:
        return None
    return max(found, key=lambda path: path.stat().st_mtime, default=None)


def read(path):
    """The entries of a record, the oldest first. A line that is not a
    JSON object is passed over: a record being written may end in half
    a line."""
    found = []
    try:
        with open(path, encoding="utf-8", errors="replace") as lines:
            for line in lines:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    found.append(entry)
    except OSError:
        return []
    return found


def subagents(path):
    """The records of the subagents a session called, beside its own."""
    folder = Path(path).with_suffix("") / "subagents"
    try:
        return sorted(folder.glob("agent-*.jsonl"))
    except OSError:
        return []


def number(value):
    return value if type(value) is int and value >= 0 else 0


def requests(entries, sidechain=None):
    """Each request the session made, once, in the order made: its
    usage. A request's answer is written in parts, each with the usage
    so far, so the last part's stands."""
    found, order = {}, []
    for at, entry in enumerate(entries):
        message = entry.get("message")
        if entry.get("type") != "assistant" or not isinstance(message, dict):
            continue
        if sidechain is not None and bool(entry.get("isSidechain")) \
                != sidechain:
            continue
        key = message.get("id") if isinstance(message.get("id"), str) \
            else f"#{at}"
        if key not in found:
            order.append(key)
            found[key] = {}
        if isinstance(message.get("usage"), dict):
            found[key] = message["usage"]
    return [found[key] for key in order]


def tokens(usages):
    """Tokens by kind, and what they cost as fresh input tokens."""
    total = {"fresh": 0, "cached": 0, "written": 0, "output": 0}
    cost = 0.0
    for usage in usages:
        made = usage.get("cache_creation")
        made = made if isinstance(made, dict) else {}
        hour = number(made.get("ephemeral_1h_input_tokens"))
        written = number(usage.get("cache_creation_input_tokens"))
        five = max(written - hour, 0)
        kinds = {"fresh": number(usage.get("input_tokens")),
                 "cached": number(usage.get("cache_read_input_tokens")),
                 "output": number(usage.get("output_tokens"))}
        for kind, count in kinds.items():
            total[kind] += count
            cost += count * WEIGHTS[kind]
        total["written"] += written
        cost += five * WEIGHTS["written_5m"] + hour * WEIGHTS["written_1h"]
    return total, round(cost)


def context(usage):
    """The tokens a request was sent: all it held."""
    return (number(usage.get("input_tokens"))
            + number(usage.get("cache_read_input_tokens"))
            + number(usage.get("cache_creation_input_tokens")))


def cold(usages):
    """How often the whole context was cached anew: a request, after
    the first, that read from the cache less than half of what the one
    before it held. That is a cache that lapsed (F7), or a context
    that was compacted."""
    return sum(number(now.get("cache_read_input_tokens")) * 2
               < context(before)
               for before, now in zip(usages, usages[1:]))


def calls(entries):
    """Each tool the main conversation called: its name, what it was
    given, and what it answered, in the order called."""
    asked, answers, seen = [], {}, set()
    for entry in entries:
        message = entry.get("message")
        if entry.get("isSidechain") or not isinstance(message, dict) \
                or not isinstance(message.get("content"), list):
            continue
        for block in message["content"]:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and entry.get(
                    "type") == "assistant" and block.get("id") not in seen:
                seen.add(block.get("id"))
                asked.append(block)
            elif block.get("type") == "tool_result":
                answers[block.get("tool_use_id")] = block
    return [(block.get("name") if isinstance(block.get("name"), str)
             else "", block.get("input") if isinstance(
                 block.get("input"), dict) else {},
             answers.get(block.get("id"), {})) for block in asked]


def text(answer):
    """What a tool's answer put into the context, as text."""
    content = answer.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content
                       if isinstance(part, dict)
                       and isinstance(part.get("text"), str))
    return ""


def failed(answer):
    """True for a tool's answer that says it failed: a command that
    ended with an exit code other than 0."""
    said = text(answer)
    code = re.match(r"Exit code (\d+)", said)
    return answer.get("is_error") is True or bool(code and code[1] != "0")


def label(name, given):
    """What a tool call was about, in a few words."""
    for key in ("file_path", "path", "command", "pattern", "description",
                "subagent_type", "skill"):
        if isinstance(given.get(key), str) and given[key].strip():
            return " ".join(given[key].split())[:80]
    return name


def parts(command):
    """A shell command's simple commands, each as its words."""
    found = []
    for part in re.split(r"&&|\|\||[;|\n]", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        if words:
            found.append(words)
    return found


def sent(words):
    """True when the words only say where a command's output goes."""
    at = 0
    while at < len(words):
        if not SENT.match(words[at]):
            return False
        # A word that is no more than where to send, names it next.
        at += 2 if re.fullmatch(r"[0-9&]?[<>]+&?", words[at]) else 1
    return True


def runs(command, check):
    """True when a shell command runs the check: one of its simple
    commands is the check's words, with no more after them than where
    its output is sent."""
    want = check.split()
    return bool(want) and any(words[:len(want)] == want
                              and sent(words[len(want):])
                              for words in parts(command))


def finishes(command):
    """True when a shell command runs `nisse finish`."""
    return any(word.split("/")[-1] == "nisse"
               and words[at + 1:at + 2] == ["finish"]
               for words in parts(command) for at, word in enumerate(words))


def kind(path, entries, linked):
    """The name of the subagent whose record this is, or nothing. The
    record names it, or the main record's call that started it does."""
    for entry in entries:
        for key in ("attributionAgent", "agentType", "subagent_type"):
            if isinstance(entry.get(key), str) and entry[key]:
                return entry[key]
    found = re.fullmatch(r"agent-(.+)\.jsonl", Path(path).name)
    return linked.get(found[1], "") if found else ""


def started(entries):
    """The subagents the main conversation started: each one's id, as
    its call's answer gave it, with the name it was called by."""
    names, found = {}, {}
    for entry in entries:
        message = entry.get("message")
        for block in (message.get("content") if isinstance(message, dict)
                      and isinstance(message.get("content"), list) else []):
            if isinstance(block, dict) and block.get("type") == "tool_use" \
                    and isinstance(block.get("input"), dict):
                names[block.get("id")] = block["input"].get(
                    "subagent_type", "")
            if isinstance(block, dict) and block.get("type") == "tool_result":
                result = entry.get("toolUseResult")
                agent = result.get("agentId") if isinstance(
                    result, dict) else None
                if isinstance(agent, str) and names.get(
                        block.get("tool_use_id")):
                    found[agent] = names[block["tool_use_id"]]
    return found


def figures(path, full_check="", lines=None):
    """The slice's figures, from the record at `path` and its
    subagents' records. `full_check` is the project's full check, as
    docs/NISSE.md names it, and `lines` the lines the slice changed,
    None where they cannot be read. With no line known, the cost of
    one is unknown too, and is held to no ceiling."""
    entries = read(path)
    main = requests(entries, sidechain=False)
    linked = started(entries)
    agents = [(kind(one, them, linked), them) for one, them in
              ((one, read(one)) for one in subagents(path))]
    every = main + requests([entry for entry in entries
                             if entry.get("isSidechain")])
    every += [usage for _, them in agents for usage in requests(them)]
    total, cost = tokens(every)
    reads, checks, done, outputs = {}, [0, 0], [0, 0], []
    for name, given, answer in calls(entries):
        if name == "Read" and isinstance(given.get("file_path"), str):
            reads[given["file_path"]] = reads.get(given["file_path"], 0) + 1
        command = given.get("command") if name == "Bash" else None
        if isinstance(command, str):
            for count, said in ((checks, runs(command, full_check)),
                                (done, finishes(command))):
                if said:
                    count[0] += 1
                    count[1] += failed(answer)
        outputs.append((len(text(answer)), name, label(name, given)))
    again = sorted((path for path, count in reads.items() if count > 1),
                   key=lambda path: -reads[path])
    review = [them for name, them in agents if name == REVIEWER]
    review_cost = tokens([usage for them in review
                          for usage in requests(them)])[1]
    outputs.sort(key=lambda one: -one[0])
    return {
        "steps": len(main), "tokens": total, "cost": cost,
        "peak": max(map(context, main), default=0),
        "rereads": len(again), "reread": again[:TOP],
        "full_checks": {"runs": checks[0], "failed": checks[1]},
        "finishes": {"runs": done[0], "failed": done[1]},
        "largest": [{"tool": name, "what": what, "chars": chars}
                    for chars, name, what in outputs[:TOP] if chars],
        "cold": cold(main),
        "review": {"runs": len(review), "cost": review_cost},
        "subagents": len(agents),
        "lines": lines, "per_line": round(cost / lines) if lines else None}


def median(values):
    return round(statistics.median(values)) if values else None


def over(found, size, kept):
    """The counters of a slice's figures past their ceilings, each as
    {"counter", "value", "ceiling"}. Cost per changed line is held to
    twice the median of the project's slices of the same size, once
    there are five of them, and until then to the kit's own ceiling.
    `kept` holds those figures, by size, as the run's body has them."""
    values = {"steps": found["steps"], "peak": found["peak"],
              "rereads": found["rereads"],
              "full_checks": found["full_checks"]["runs"],
              "cold": found["cold"],
              "largest": max([one["chars"] for one in found["largest"]],
                             default=0),
              "per_line": found["per_line"]}
    ceilings = dict(CEILINGS)
    same = [value for value in (kept or {}).get(size, [])
            if type(value) in (int, float)]
    if len(same) >= ENOUGH:
        ceilings["per_line"] = TWICE * median(same)
    return [{"counter": name, "value": values[name],
             "ceiling": ceilings[name]}
            for name in CEILINGS if values[name] is not None
            and values[name] > ceilings[name]]


def carried(before, found):
    """The figures carried to the next run: the cost per changed line
    of the project's newest slices, by size, at most `KEPT` of each.
    `before` is what the run's body held, and `found` this run's
    landings as (size, cost per changed line)."""
    kept = {size: [value for value in values
                   if type(value) in (int, float)][-KEPT:]
            for size, values in (before or {}).items()
            if isinstance(values, list) and isinstance(size, str)}
    for size, value in found:
        kept[size] = (kept.get(size, []) + [value])[-KEPT:]
    return kept


def medians(kept):
    """The median of each size's figures, with how many there are."""
    return {size: {"per_line": median(values), "slices": len(values)}
            for size, values in sorted((kept or {}).items()) if values}


def changed_lines(root, base="origin/main"):
    """The lines the branch changed since it left `base`, added and
    taken out, its uncommitted work and new files counted. Git works
    on a copy of its index, so that asking changes nothing. None where
    the diff cannot be read."""
    def git(*args):
        run = subprocess.run(["git", "-C", str(root), *args],
                             capture_output=True, env=env)
        if run.returncode:
            raise OSError(run.stderr)
        return run.stdout.decode("utf-8", "replace")

    env = dict(os.environ)
    try:
        with tempfile.TemporaryDirectory() as scratch:
            index = Path(root, git("rev-parse", "--git-path", "index").strip())
            if index.is_file():
                shutil.copy(index, Path(scratch, "index"))
            env["GIT_INDEX_FILE"] = str(Path(scratch, "index"))
            fork = git("merge-base", base, "HEAD").strip()
            git("add", "-A")
            counts = git("diff", "--cached", "--numstat", "--no-renames",
                         fork)
    except OSError:
        return None
    return sum(int(word) for line in counts.splitlines()
               for word in line.split("\t")[:2] if word.isdigit())


def changed(found):
    """The lines changed, and the cost of each, in words."""
    if found["lines"] is None:
        return "unknown, as the diff could not be read"
    return f"{found['lines']:,}" + (
        f", so {found['per_line']:,} a line" if found["per_line"] else "")


def table(found, flagged=()):
    """The figures as a table, for a pull request."""
    tokens_ = found["tokens"]
    rows = [
        ("Steps", f"{found['steps']}"),
        ("Tokens", f"{tokens_['fresh']:,} fresh, {tokens_['cached']:,} "
                   f"cached, {tokens_['written']:,} written, "
                   f"{tokens_['output']:,} output"),
        ("Cost, in fresh input tokens", f"{found['cost']:,}"),
        ("Lines changed", changed(found)),
        ("Peak context", f"{found['peak']:,} tokens"),
        ("Files read more than once", f"{found['rereads']}" + (
            ": " + ", ".join(f"`{name}`" for name in found["reread"])
            if found["reread"] else "")),
        ("Full check, outside `finish`",
         f"{found['full_checks']['runs']} runs, "
         f"{found['full_checks']['failed']} failed"),
        ("`nisse finish`", f"{found['finishes']['runs']} runs, "
                           f"{found['finishes']['failed']} failed"),
        ("Largest tool outputs", "; ".join(
            f"{one['tool']} `{one['what']}`, {one['chars']:,} characters"
            for one in found["largest"]) or "none"),
        ("Cold rebuilds of the cache", f"{found['cold']}"),
        ("The review", f"{found['review']['runs']} run"
                       f"{'s' * (found['review']['runs'] != 1)}, cost "
                       f"{found['review']['cost']:,}"),
    ]
    lines = ["| Figure | Value |", "|---|---|"] + [
        f"| {name} | {value.replace('|', '/')} |" for name, value in rows]
    if flagged:
        lines += ["", "Flagged: " + "; ".join(
            f"{SAID[one['counter']]} {one['value']:,}, over "
            f"{one['ceiling']:,}" for one in flagged) + "."]
    return "\n".join(lines)
