"""The `nisse` command: what in a run needs no judgment.

    nisse <subcommand> [arguments] [--json]

Each subcommand can be run twice safely and prints at most about 40
lines. A failure names the file or the step, the rule and the fix.
It exits 0 when done, 1 when a check failed, 2 to stop and report, and
3 when the environment is broken. tools/nisse/SCHEMA.md gives the
arguments and the `--json` forms.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import decide
import docs_check
import finish
import github
import kit
import land
import plan
import pulls
import repo
import run as runs

HOME = Path(__file__).resolve().parents[2]      # The folder the kit is in.
INDEX = "docs/INDEX.md"
LONG, WIDE = 44, 600        # The most lines printed, and the widest.


def project(start=None):
    """The project's folder: the nearest one, upward, that git keeps."""
    here = Path(start or os.getcwd()).resolve()
    return next((folder for folder in [here, *here.parents]
                 if (folder / ".git").exists()), here)


def scratch():
    """A folder outside the checkout, for this session alone (F19, F20)."""
    session = (os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID")
               or os.environ.get("CLAUDE_CODE_SESSION_ID") or "local")
    folder = Path(tempfile.gettempdir(),
                  "nisse-" + re.sub(r"[^\w-]", "", session))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def keep(name, text):
    """Write the whole of something too long to print, and give its path."""
    try:
        path = scratch() / name
        path.write_text(text, encoding="utf-8", errors="replace")
        return str(path)
    except OSError:
        return ""


def told(file, rule, fix):
    return [f"{plan.clean(file)}: {rule}.", f"  Fix: {fix}."]


def stop(step, problems, code=2):
    """A subcommand that cannot go on. Each problem is its rule and its
    fix; a fix that follows itself is said once."""
    lines = []
    for at, (rule, fix) in enumerate(problems):
        lines.append(f"{step}: {rule}.")
        if at + 1 == len(problems) or fix != problems[at + 1][1]:
            lines.append(f"  Fix: {fix}.")
    return code, lines, {
        "stopped": "; ".join(rule for rule, _ in problems),
        "fix": "; ".join(dict.fromkeys(fix for _, fix in problems))}


def options(args, *names):
    """The `--name value` options among the arguments, and the rest."""
    found, rest, at = {}, [], 0
    while at < len(args):
        if args[at][:2] == "--" and args[at][2:] in names \
                and at + 1 < len(args):
            found[args[at][2:]] = plan.clean(args[at + 1]).strip()
            at += 2
        else:
            rest.append(args[at])
            at += 1
    return found, rest


def write(root, file, data, fix):
    """Write a file only when it differs. Whether it was written, and
    the lines to print when it cannot be."""
    path = root / file
    try:
        written = not path.is_file() or path.read_bytes() != data
        if written:
            path.write_bytes(data)
    except OSError as error:
        return False, told(file, "it cannot be written "
                           f"({error.strerror or error})", fix)
    return written, []


# nisse check

def check_kit(root):
    """The kit that is running, held to its checksums."""
    at = "" if HOME == root else os.path.relpath(HOME, root) + "/"
    if HOME == root:
        fix = ("Put the kit back as it is on origin/main: `git checkout "
               "origin/main -- tools/nisse .claude`. The kit changes only "
               "with the owner present, through start or adapt")
    else:
        fix = (f"Run `{at}tools/nisse/nisse manifest` and commit "
               f"{at}{kit.MANIFEST}, once the change is one you meant")
    return [{"file": plan.clean(at + file), "rule": rule, "fix": fix}
            for file, rule in kit.verify(HOME)]


def ran(root, command, name):
    """Run one of the project's own commands: its exit code, how long
    it took, the file that keeps all it printed when it failed, and
    its last lines.

    What it prints goes to a file outside the checkout, never through a
    pipe: a pipe would wait on anything the command left running.
    Python is told to write at once, so that the last lines are the
    verdict, and to leave no bytecode behind.
    """
    start = time.monotonic()
    try:
        kept = open(scratch() / f"{name}.txt", "w+b")
    except OSError:
        kept = tempfile.TemporaryFile()
    with kept:
        run = subprocess.run(
            command, shell=True, cwd=root, stdin=subprocess.DEVNULL,
            stdout=kept, stderr=subprocess.STDOUT,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                     PYTHONUNBUFFERED="1"))
        kept.seek(max(0, kept.seek(0, os.SEEK_END) - 8000))
        output = kept.read().decode("utf-8", "replace")
    whole = kept.name if isinstance(kept.name, str) else ""
    if not run.returncode and whole:
        os.unlink(whole)
        whole = ""
    last = [re.sub(r"[^\x20-\x7e\xa0-\uffff]", "?", line)[:160]
            for line in output.splitlines() if line.strip()][-10:]
    return {"command": command, "exit": run.returncode,
            "seconds": round(time.monotonic() - start, 1),
            "output": whole}, last


def checked(root, what, command, fix):
    """One of the project's own checks, run: its result, its last
    lines, and the lines to print. Only a failure's lines are passed
    on."""
    result, last = ran(root, command, re.sub(r"[^\w-]+", "-", what))
    if not result["exit"]:
        return result, last, [f"{what}: ok, in {result['seconds']} s"]
    whole = result["output"]
    return result, last, [
        f"{what}: `{command}` failed (exit {result['exit']}). "
        "Its last lines:", *(f"  {line}" for line in last),
        f"  Fix: {fix}" + (f". All it printed: {whole}" * bool(whole)) + "."]


def own_check(root, what, name, fix):
    """The check docs/NISSE.md names under `name`, run where it names
    one."""
    setting = plan.front(root / "docs" / "NISSE.md")[0].get(name)
    command = plan.word(setting)
    result = {"command": command, "exit": None, "seconds": 0, "output": ""}
    if setting and not command:
        result["exit"] = 1
        return result, [], told(
            "docs/NISSE.md", f"its `{name}` is not one command",
            f"Write the command on the line, as `{name}: make test`")
    if not command:
        return result, [], [f"{what}: none. docs/NISSE.md names no "
                            f"`{name}`"]
    return checked(root, what, command, fix)


def check_quick(root):
    """The project's quick check."""
    result, _, lines = own_check(
        root, "quick check", "quick_check", "make it pass. It is the "
        "`quick_check` of docs/NISSE.md, and CI runs it")
    return result, lines


def check(root):
    """The docs check, the kit's checksums, then the quick check."""
    found = docs_check.check(root, index=plan.index)
    lines, code = docs_check.report(found, most=20)
    broken = check_kit(root)
    cut = len(broken) > 5 or any(line.startswith("... and ")
                                 for line in lines[-2:-1])
    lines += [f"{one['file']}: {one['rule']}." for one in broken[:5]]
    if len(broken) > 5:
        lines.append(f"... and {len(broken) - 5} more kit files.")
    if broken:      # One fix puts every kit file right.
        lines.append(f"  Fix: {broken[0]['fix']}.")
    lines.append(f"kit: {len(broken)} to fix" if broken else
                 f"kit: ok, version {kit.version(HOME)}")
    if cut:
        kept = keep("check.txt", "\n".join(
            docs_check.report(found, most=10 ** 6)[0]
            + [f"{one['file']}: {one['rule']}." for one in broken]) + "\n")
        lines += [f"Every finding: {kept}"] * bool(kept)
    quick, said = check_quick(root)
    failed = code or broken or quick["exit"]
    return 1 if failed else 0, lines + said, {
        "ok": not failed,
        "docs": [one._asdict() for one in found],
        "kit": broken, "quick_check": quick}


# nisse index

def index(root):
    """Write docs/INDEX.md from the module docs and the shelf."""
    if not (root / "docs").is_dir():
        return 1, told("docs", "the project's docs folder is not there",
                       "Run it in the project's folder. A project gets its "
                       "docs from start or adapt"), {
            "file": INDEX, "written": False}
    written, failed = write(
        root, INDEX, plan.index(root).encode("utf-8"),
        "Make the file one that can be written, and run it again")
    return 2 if failed else 0, failed or [f"{INDEX}: " + (
        "written" if written else "already what the module docs say")], {
        "file": INDEX, "written": written}


# nisse status

def known(repo):
    """The number of the run issue this session opened or closed, where
    it did. A listing may not have caught up with it yet."""
    try:
        kept = json.loads((scratch() / "run.json").read_text(
            encoding="utf-8"))
        return kept["issue"] if kept["repo"] == repo \
            and type(kept["issue"]) is int else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def the_run(root):
    """The run, for `nisse status`: what its line says, the lines that
    end the screen, and both as data. GitHub is read, never written."""
    data = {"run": None, "last_run": None, "reminder": None, "github": ""}
    repo = github.repository(root)
    if not repo:
        return 0, ("none. No GitHub repository is this folder's origin, so "
                   "no run can be open here."), [], data
    try:
        seen = runs.Issues(repo, known(repo))
        issue, others = seen.open()
        if issue:
            it, last = runs.Run(issue), None
            entries = seen.entries(it.number)
        else:
            last = next(iter(seen.closed()), None)
        remind = runs.reminder(repo)
    except github.Failed as error:
        data["github"] = str(error)
        return 3, (f"it cannot be read. {error}.\n  Fix: Run it again in a "
                   f"minute. {BROKEN}."), [], data
    data["reminder"], end = remind, [remind["say"]] if remind else []
    if not issue:
        last = last and runs.Run(last)
        data["last_run"] = last and {
            "issue": last.number, "closed": last.closed,
            "settings": last.settings}
        return 0, "none is open. " + (
            f"The last was issue {last.number}, closed on "
            f"{last.closed[:10]}." if last else "None has been."), end, data
    # A landing may be told in two entries: `nisse land` writes the
    # first, and the keeper adds the cost. It is when the first was.
    told_ = [one for one in entries if one["event"] == "landed"]
    landed = {name: value for one in told_[::-1]
              if one.get("slice") == told_[-1].get("slice")
              for name, value in one.items()
              if name not in ("event", "by")} or None
    stopped = any(one["event"] == "stop" for one in entries)
    data["run"] = {
        "issue": it.number, "url": it.url, "keeper": it.keeper,
        "settings": it.settings, "stop": stopped, "others": others,
        "landed": landed}
    if it.settings:
        count = it.settings["modules"]
        line = (f"issue {it.number}, kept by {it.keeper}, for {count} "
                f"module{'s' * (count != 1)}.")
    else:
        line = (f"issue {it.number}, whose settings cannot be read: its "
                "body is not what `nisse run open` wrote.")
    line += " It has been told to stop." * stopped
    end.insert(0, "Last landing: " + (plan.clean(
        f"{landed.get('slice')}"
        + (f", pull request {landed['pr']}" if "pr" in landed else "")
        + f", on {landed['at'][:10]}.")
        if landed else "none yet in this run."))
    if others:
        end.insert(0, "More than one run issue is open: "
                   + ", ".join(map(str, others)) + " too. The oldest is the "
                   "run. Close the others by hand.")
    return 0, line, end, data


def status(root):
    """One screen: the run, what is now and next, what is parked, and
    the last landing."""
    now = plan.read(root)
    code, run_line, end, seen = the_run(root)

    def said(one):
        return plan.line(one).replace("`", "") if one else "nothing"

    def names(some):
        return plan.clean(", ".join(some))

    def form(one):
        return one and {"module": one.module, "slice": one.id,
                        "kind": one.kind, "title": one.title,
                        "size": one.size, "phase": one.phase}

    built = sum(module.state == "built" for module in now.modules)
    held = now.held()
    unread = [module.name for module in now.modules if module.unread]
    waiting = {name: why for name, why in now.waiting.items()
               if name not in [parked for parked, _, _ in held]}
    lines = [f"{plan.clean(now.name)}: " + (
        "every slice has landed" if now.phase is None and now.modules
        else f"phase {now.phase}" if now.modules else "no module doc yet")
        + f". {built} of {len(now.modules)} modules built.",
        f"Run:  {run_line}",
        f"Now:  {said(now.now)}", f"Next: {said(now.next)}"]
    for name, what, holds in held[:8]:
        lines.append(plan.clean(f"Parked: {name}: {'; '.join(what)}")
                     + (f" (holds back {names(holds)})" if holds else ""))
    if len(held) > 8:
        lines.append(f"... and {len(held) - 8} more parked.")
    if not held:
        lines.append("Parked: nothing")
    if unread:
        lines.append(f"Cannot be read: {names(unread[:8])}"
                     + (" and more" * (len(unread) > 8)) + ". `tools/nisse/"
                     "nisse check` says how to put a doc right.")
    if not now.now and waiting:
        lines.append("Nothing is ready:")
        lines += [plan.clean(f"  {name}: {why}").replace("`", "")
                  for name, why in list(waiting.items())[:8]]
        if len(waiting) > 8:
            lines.append(f"  ... and {len(waiting) - 8} more. "
                         "`nisse status --json` lists them all.")
    return code, lines + end, {
        **seen, "project": now.name, "phase": now.phase,
        "modules": len(now.modules), "built": built,
        "now": form(now.now), "next": form(now.next),
        "parked": [{"module": name, "why": what, "holds": holds}
                   for name, what, holds in held],
        "waiting": [{"module": name, "why": why.replace("`", "")}
                    for name, why in now.waiting.items()],
        "unread": unread}


# nisse manifest

def manifest(root):
    """Write the kit's list of checksums, in the kit's own folder."""
    fix = "Make the kit's files ones that can be read and written"
    try:
        text = kit.manifest(HOME, own=HOME != root).encode("utf-8")
    except OSError as error:
        text, failed = b"", told(error.filename or kit.MANIFEST, "it cannot "
                                 f"be read ({error.strerror or error})", fix)
    else:
        written, failed = write(HOME, kit.MANIFEST, text, fix)
    count = len(text.splitlines())
    return 2 if failed else 0, failed or [f"{kit.MANIFEST}: " + (
        "written" if written else "already right") + f", {count} files"], {
        "file": kit.MANIFEST, "written": not failed and written,
        "files": count}


# nisse run open, nisse run close, nisse log

NO_ORIGIN = [("no GitHub repository is this folder's origin",
              "Run it in the project's folder. The nisse works on a "
              "project that GitHub holds, and on no other")]
BROKEN = ("If GitHub still says the same, the environment is broken. Do "
          "not work around it: report these words")


def run_open(root, args):
    """Open the run issue, or find this keeper's run open already."""
    step = "nisse run open"
    given, pairs = options(args, "me")
    me, repo = given.get("me"), github.repository(root)
    if not me:
        return stop(step, [(
            "it was not told which session is the keeper",
            "Run it as `tools/nisse/nisse run open --me <your session id> "
            "[setting=value ...]`")])
    if not repo:
        return stop(step, NO_ORIGIN, 3)
    # Asked first: with its Issues switched off, a repository has no
    # listing of them to read.
    now, about = plan.read(root), github.call(repo)
    cannot = ("its Issues are switched off" if about.get("has_issues")
              is False else "this session may not write to it" if (
                  about.get("permissions") or {}).get("push") is False
              else "")
    if cannot:
        return stop(step, [(
            f"the run issue cannot be opened in {repo}: {cannot}",
            "Only the owner can change that, on github.com, in the "
            "repository's Settings. A run's log is an issue there")], 3)
    seen = runs.Issues(repo, known(repo))
    issue, opened = seen.open()[0], False
    if issue and runs.Run(issue).keeper != me:
        return stop(step, [(
            f"a run is open already, in issue {issue['number']}, and its "
            f"keeper is {runs.Run(issue).keeper or 'not named'}",
            "One run at a time. Its own keeper closes it with `tools/nisse/"
            "nisse run close`, or the owner closes the issue by hand")])
    if not issue:
        # As last time: as the newest closed run that can be read had it.
        last = next((runs.Run(one).settings for one in seen.closed()
                     if runs.Run(one).settings), None)
        settings, problems = runs.settle(pairs, last, list(now.named),
                                         now.defects)
        if problems:
            return stop(step, problems)
        issue, opened = runs.open_issue(repo, now.name, me, settings), True
        keep("run.json", json.dumps({"repo": repo,
                                     "issue": issue.get("number")}))
    it = runs.Run(issue)
    if not any(one["event"] == "opened" for one in seen.entries(it.number)):
        runs.write(repo, it.number, {"event": "opened", "keeper": me})
    remind = runs.reminder(repo, about)
    lines = [f"run: {'opened' if opened else 'open already'}, as issue "
             f"{it.number}, kept by {me}. {it.url}"]
    if it.settings:
        lines.append(f"  Its settings: {runs.describe(it.settings)}.")
    if pairs and not opened:
        lines.append("  It keeps the settings it was opened with. A run's "
                     "settings do not change.")
    return 0, lines + ([remind["say"]] if remind else []), {
        "issue": it.number, "url": it.url, "opened": opened,
        "keeper": me, "settings": it.settings, "reminder": remind}


def run_close(root, args):
    """Write why the run closes into its log, and close its issue."""
    step = "nisse run close"
    given, words = options(args, "me")
    me, repo = given.get("me"), github.repository(root)
    reason = plan.clean(" ".join(words)).strip().rstrip(".")
    if not me or not reason:
        return stop(step, [(
            "it was not told " + ("why the run closes" if me else
                                  "which session is closing the run"),
            "Run it as `tools/nisse/nisse run close --me <your session id> "
            "\"<the reason `nisse next` gave>\"`")])
    if not repo:
        return stop(step, NO_ORIGIN, 3)
    seen = runs.Issues(repo, known(repo))
    issue = seen.open()[0] or next(iter(seen.closed()), None)
    if not issue:
        return stop(step, [("no run has been opened here, so there is none "
                            "to close", "Nothing needs doing. `tools/nisse/"
                            "nisse run open` opens a run")])
    it = runs.Run(issue)
    if it.keeper != me:
        return stop(step, [(
            f"the run in issue {it.number} is kept by "
            f"{it.keeper or 'nobody its body names'}, not by {me}",
            "Only a run's keeper closes it with this command. The owner "
            "can close the issue by hand")])
    done = [one for one in seen.entries(it.number)
            if one["event"] == "closed"]
    if not done:
        runs.write(repo, it.number, {"event": "closed", "reason": reason})
    if it.number != seen.known:     # Until the listings name it as closed.
        keep("run.json", json.dumps({"repo": repo, "issue": it.number}))
    if it.open:
        github.call(repo, "PATCH", f"/issues/{it.number}",
                    {"state": "closed"})
    said = plan.clean(done[0].get("reason", "")) if done else reason
    changed = it.open or not done
    return 0, [f"run: closed{'' if changed else ' already'}, issue "
               f"{it.number}: {said}."], {
        "issue": it.number, "url": it.url, "closed": changed,
        "reason": said}


def log(root, args):
    """Append one entry to the open run's issue."""
    entry, problems = runs.entry(args[0] if args else "", args[1:],
                                 plan.read(root))
    repo = github.repository(root)
    if problems:
        return stop("nisse log", problems)
    if not repo:
        return stop("nisse log", NO_ORIGIN, 3)
    seen = runs.Issues(repo, known(repo))
    issue = seen.open()[0]
    if not issue:
        return stop("nisse log", [(
            "no run is open, so there is no log to write to",
            "An entry belongs to an open run. `tools/nisse/nisse status` "
            "says whether one is open")])
    before = [runs.bare(one) for one in seen.entries(issue["number"])]
    # Run twice, it writes once. A run is told to stop once.
    written = entry not in before[-1:] and not (
        entry["event"] == "stop"
        and any(one["event"] == "stop" for one in before))
    if written:
        runs.write(repo, issue["number"], entry)
    return 0, [f"log: {'written to' if written else 'already in'} issue "
               f"{issue['number']}: {runs.say(entry)}"], {
        "issue": issue["number"], "written": written, "entry": entry}


# nisse next, nisse open, nisse begin

NEXT = ("Run it as `tools/nisse/nisse next --me <your session id> --helper "
        "<" + "|".join(decide.HELPERS) + "> --usage <ok|limit:<when it "
        "lifts>>`. The time is as the session's figures give it: ISO 8601, "
        "or seconds since 1970")
SWITCHED_OFF = "the run was switched off"
# What `nisse open` writes: the branch's first commit, and the pull
# request's title and body.
FIRST = ("{title}\n\nThe first commit of this slice's branch. It changes "
         "nothing, so that the slice's pull request is open before the "
         "work starts.")
PULL = ("The slice `{module}` {id} of {project}: {what} ({kind}). Its "
        "helper pushes the work to this branch, and the run's keeper lands "
        "it once its checks are green. The run's log is #{run}.")
ROOM = 30       # The most lines of a module's acceptance a brief prints.
DONE = {"landed": "has landed already", "deferred": "was deferred"}


def not_todo(one):
    """Why a slice that is not `todo` is none to open or to begin."""
    return DONE.get(one.state, f"has the state `{plan.clean(one.state)}`, "
                    "and only a slice that is `todo` is built")


def on_main(root):
    """The plan as GitHub's main has it now, read with no checkout."""
    repo.fetch(root)
    return plan.read(repo.At(root, f"origin/{repo.MAIN}"))


def the_slice(step, args, whose):
    """The slice a subcommand was given, as `commands-1`, or the lines
    that stop it."""
    asked = plan.clean(args[0]).strip() if len(args) == 1 else ""
    return asked, [] if asked else [(
        "it was not told which slice, or was told more than that",
        f"Run it as `tools/nisse/nisse {step.split()[1]} <slice>`, with the "
        f"slice {whose} names, as `commands-1`")]


def next_(root, args):
    """The keeper's one next action. It changes nothing on GitHub."""
    step = "nisse next"
    given, rest = options(args, "me", "helper", "usage")
    me, helper, usage = (given.get(name, "") for name in
                         ("me", "helper", "usage"))
    reset = decide.moment(usage[6:]) if usage.startswith("limit:") else None
    wrong = (f"`{plan.clean(rest[0])}` is no argument of its" if rest else
             "it was not told which session is the keeper" if not me else
             "it was not told what the helper's session is doing: "
             f"`--helper` is `{helper}`" if helper not in decide.HELPERS
             else "it was not told whether usage is at a limit: `--usage` "
             f"is `{usage}`" if usage != "ok" and not reset else "")
    if wrong:
        return stop(step, [(wrong, NEXT)])
    name = github.repository(root)
    if not name:
        return stop(step, NO_ORIGIN, 3)
    seen = runs.Issues(name, known(name))
    issue = seen.open()[0]
    last = None if issue else next(iter(seen.closed()), None)
    it = runs.Run(issue or last) if issue or last else None
    if not it or it.keeper != me:
        return stop(step, [(
            f"the run in issue {it.number} is kept by "
            f"{it.keeper or 'nobody its body names'}, not by {me}"
            if issue else "no run is open that this session keeps",
            "Only the keeper a run's issue names acts on the run. Do "
            "nothing more for it. A run is opened with `tools/nisse/nisse "
            "run open`, on the owner's word")])
    entries = seen.entries(it.number)
    done = [one for one in entries if one["event"] == "closed"]
    written = plan.clean(done[0].get("reason", "")) if done else ""
    if not issue:       # Closed by hand, or by this keeper before now.
        action = {"action": "close", "closed": bool(written),
                  "reason": written or f"{SWITCHED_OFF}: its issue was "
                  "closed by hand"}
    elif done:          # Its log says it closed: its issue is yet to be.
        action = {"action": "close", "reason": written or SWITCHED_OFF}
    elif any(one["event"] == "stop" for one in entries):
        action = {"action": "close", "reason": SWITCHED_OFF}
    elif not it.settings:
        return stop(step, [(
            f"the settings of the run in issue {it.number} cannot be read: "
            "its body is not what `nisse run open` wrote",
            "The owner closes that issue by hand, and a new run is opened "
            "with `tools/nisse/nisse run open`")])
    else:
        action = decide.decide(
            on_main(root), it.settings, entries, helper, reset,
            datetime.now(timezone.utc), land.Seen(name, root))
    return 0, [json.dumps(action)], action


def open_(root, args):
    """Make a slice's branch and open its pull request, before its
    helper starts. Nothing in this checkout is touched."""
    step = "nisse open"
    asked, problems = the_slice(step, args, "`nisse next`")
    name = github.repository(root)
    if problems:
        return stop(step, problems)
    if not name:
        return stop(step, NO_ORIGIN, 3)
    issue = runs.Issues(name, known(name)).open()[0]
    if not issue:
        return stop(step, [(
            "no run is open, and a slice's pull request is opened for a run",
            "A run's keeper runs it, once `tools/nisse/nisse next` has "
            "said `start`. `tools/nisse/nisse status` says what is open")])
    now = on_main(root)
    one = now.slice(asked)
    if not one or one.state != "todo":
        return stop(step, [(
            f"{asked} {not_todo(one)}" if one else
            f"`{asked}` is no slice of this project",
            "Open the slice that `tools/nisse/nisse next` names with "
            "`start`, by its module and its id, as `commands-1`")])
    branch = repo.BRANCHES + asked
    title = plan.clean(f"{one.module} {one.id}: {one.title}")
    head = repo.remote(root, branch)
    made = not head
    if made:
        head = repo.start(root, branch, FIRST.format(title=title))
    pull = None if made else next(iter(pulls.of(name, branch, "open")), None)
    opened = not pull
    if opened:
        body = PULL.format(
            module=one.module, id=one.id, project=plan.clean(now.name),
            what=plan.clean(one.title), kind=one.kind, run=issue["number"])
        try:
            pull = pulls.create(name, branch, title, body + runs.SIGNED)
        except github.Refused as error:     # Opened in the meantime.
            pull = next(iter(pulls.of(name, branch, "open")), None)
            if error.status != 422 or not pull:
                raise
            opened = False
    return 0, [
        f"open: pull request {pull['number']} is "
        f"{'open' if opened or made else 'open already'} for {asked}, on "
        f"the branch {branch}. {pull['url']}"], {
        "slice": asked, "branch": branch, "pr": pull["number"],
        "url": pull["url"], "commit": pull["head"] or head,
        "opened": opened or made}


def begin(root, args):
    """Put a helper on its slice's branch, and print its brief: copied
    from the module doc, never composed."""
    step = "nisse begin"
    asked, problems = the_slice(step, args, "your first message")
    if not problems and not plan.read(root).slice(asked):
        problems = [(f"`{asked}` is no slice of this project",
                     "Give the slice your first message names, by its "
                     "module and its id, as `commands-1`")]
    if problems:
        return stop(step, problems)
    branch = repo.BRANCHES + asked
    try:
        head, built = repo.checkout(root, branch)
    except repo.Missing as error:
        return stop(step, [(
            str(error), "The run's keeper opens a slice's branch before its "
            "helper starts. Do not make the branch yourself: say that it "
            "is missing, and end your turn")])
    # Whether it is still to build is main's to say: on its own branch
    # a slice that `finish` has been run on says `landed` already.
    now = plan.read(root)
    one = now.slice(asked)
    was = plan.read(repo.At(root, f"origin/{repo.MAIN}")).slice(asked) or one
    if not one or was.state != "todo":
        return stop(step, [(
            f"{asked} {not_todo(was)}" if one else
            f"the docs on the branch {branch} have no slice {asked}",
            "There is nothing here for you to build. Say so, and end your "
            "turn")])
    module = now.named[one.module]
    must = [file for file in ("CLAUDE.md", module.file, "docs/RULES.md")
            if docs_check.present(root / file, Path.is_file)]
    sources = module.sources if one.kind == "design" else []
    accept = dict(docs_check.sections(module.body)).get("Acceptance", "")
    accept = accept.split("\n") if accept else []
    lines = [
        f"begin: on the branch {branch}" + (
            "." if built is None else ", with nothing built on it yet."
            if not built else
            f", with {built} commit{'s' * (built > 1)} of work on it "
            "already."),
        f"Slice: {plan.line(one)}",
        f"Done-check: {plan.clean(module.done_check) or 'none is named'}",
        "Must-read:", *(f"  {file}" for file in must)]
    if sources:
        lines += ["Sources, on the shelf:",
                  *(f"  {plan.clean(source)}" for source in sources)]
    if len(accept) > ROOM:
        lines.append(f"Acceptance: {len(accept)} lines, too many to print "
                     f"here. They are in {module.file}, under Acceptance.")
    elif accept:
        lines += [f"Acceptance, as {module.file} has it:",
                  *(f"  {line}".rstrip() for line in accept)]
    return 0, lines, {
        "slice": asked, "module": one.module, "kind": one.kind,
        "title": one.title, "size": one.size, "branch": branch,
        "commit": head, "commits": built, "done_check": module.done_check,
        "must_read": must, "sources": sources, "acceptance": accept}


# nisse done-checks

TRIAL = re.compile(r"trial:[\w.-]+")


def done_checks(root):
    """The done-check of every module whose files the branch changed.
    CI runs it, as a step of its own."""
    paths = docs_check.changed_files(root)
    fork = repo.fork(root) if paths is not None else ""
    if not fork:
        return stop("nisse done-checks", [(
            "the diff against origin/main cannot be read, so it cannot "
            "tell which modules' files the branch changed",
            "Run it in a clone that has origin/main and the history back to "
            "where the branch left it. In CI, check out the whole history "
            "(`fetch-depth: 0`)")], 3)
    owned, gone = land.owners(root, paths, fork)
    lines, tried, left = [], [], []
    for name in gone:
        lines += told(f"done-check of {name}", "its module doc is gone from "
                      "this branch, and the module owned a file the branch "
                      "changed", "Put the doc back as main has it. A module's "
                      "done-check is its proof, and its doc names it")
    commands = {}
    for name, command in owned:
        commands.setdefault(command, []).append(name)
    for command, names in commands.items():
        what = plan.clean(f"done-check of {', '.join(names)}")
        if not command or TRIAL.fullmatch(command):
            left.append({"modules": names, "command": command})
            lines.append(f"{what}: " + (
                f"`{command}` is a trial's to prove, and no command. Not run"
                if command else "its doc names none. Not run") + ".")
            continue
        result, _, said = checked(
            root, what, command, "make it pass. It is the `done_check` of "
            "its module doc, and it proves the module")
        tried.append(dict(result, modules=names))
        lines += said
    failed = len(gone) + sum(bool(one["exit"]) for one in tried)
    lines.append(
        "done-checks: " + (f"{failed} to fix" if failed else
                           f"ok, {len(tried)} ran" if tried else
                           "none to run" + ("" if owned else ". No module "
                                            "owns a file the branch changed")))
    return 1 if failed else 0, lines, {
        "ok": not failed, "changed": len(paths), "ran": tried,
        "not_run": left, "gone": gone}


# nisse finish

END = ("End your turn now. Send nothing to anyone: the run's keeper sees "
       "the pull request's checks by itself")
SAY = "Say so as your last message, and end your turn"
DEFER = ("Do not try again, and do not work around it. Commit what you "
         "have and push it to the slice's branch with `git push origin "
         "HEAD`, so that it is kept. Then say as your last message which "
         "step failed and what it printed, and end your turn")
THE = {"rules": "the rules a slice keeps", "quick check": "the quick check",
       "full check": "the full check", "done-check": "the done-check",
       "docs": "the docs"}
COMMIT = ("{title}\n\nFinished with `tools/nisse/nisse finish`: the checks "
          "passed on this work.")


def finish_(root):
    """Finish a helper's slice: the checks, the states in the docs, the
    commit, the push, and what was found, for the pull request."""
    step = "nisse finish"
    on = repo.branch(root)
    asked = on[len(repo.BRANCHES):] if on.startswith(repo.BRANCHES) else ""
    now = plan.read(root)
    one, name = now.slice(asked), github.repository(root)
    if not one:
        return stop(step, [(
            (f"this checkout is on the branch `{plan.clean(on)}`" if on else
             "this checkout is on no branch") + ", which is no slice's own",
            "A helper finishes its slice on the slice's branch. "
            "`tools/nisse/nisse begin <slice>` puts you there, with the "
            "slice your first message names")])
    if not name:
        return stop(step, NO_ORIGIN, 3)
    module, folder = now.named[one.module], scratch()
    about = {"slice": asked, "branch": on}
    spent = finish.counted(folder, asked, "", False)
    if spent:
        rule = (f"stop: defer this slice. {THE[spent].capitalize()} failed "
                f"{finish.LIMIT} times in a row")
        return 2, [f"{rule}.", f"  Fix: {DEFER}."], dict(
            about, stopped=rule, fix=DEFER, failed=spent, deferred=True)
    repo.fetch(root)
    try:
        there = repo.fetch(root, on)
    except repo.Missing as error:
        return stop(step, [(str(error), "The run's keeper opens a slice's "
                            "branch before its helper starts. Do not push "
                            f"the branch yourself. {SAY}")])
    base = plan.read(repo.At(root, f"origin/{repo.MAIN}"))
    was = base.slice(asked)
    if (was and was.state == "landed") or module.state == "parked":
        return stop(step, [(
            f"{asked} has landed already, as main has it" if was
            and was.state == "landed" else
            f"the module `{one.module}` is parked, and a parked slice is "
            "not finished", f"There is nothing here to finish. {SAY}")])
    behind = repo.lacks(root, "HEAD", f"origin/{on}")
    if behind:
        return stop(step, [(
            f"GitHub's branch {on} has {behind} "
            f"commit{'s' * (behind > 1)} that this checkout lacks",
            f"Take in what was pushed there, with `git merge origin/{on}`, "
            "and run it again")])
    pull = next(iter(pulls.of(name, on, "open")), None)
    if not pull:
        return stop(step, [(
            f"no pull request is open for the branch {on}",
            "The run's keeper opens a slice's pull request before its "
            f"helper starts. Do not open one yourself. {SAY}")])
    about.update(pr=pull["number"], url=pull["url"])
    seen = runs.Issues(name, known(name))
    issue = seen.open()[0]
    logged = next((plan.word(entry.get("commit")) for entry in reversed(
        seen.entries(issue["number"]) if issue else [])
        if entry["event"] == "pr" and entry.get("slice") == asked), "")
    head = repo.sha(root, "HEAD")
    if len(logged) >= 7 and head.startswith(logged) and there == head \
            and not repo.git(root, "status", "--porcelain").strip():
        return 0, [f"finish: nothing has changed since {head[:7]} was "
                   f"pushed to pull request {pull['number']} and logged. "
                   f"{END}."], dict(
            about, commit=head, pushed=False, logged=False,
            state=module.state, review=[], checks=[])
    lines, checks = [], []

    def shown():
        """The checks that were run, without what only the pull request
        is told."""
        return [{key: value for key, value in check.items()
                 if key not in ("last", "why")} for check in checks]

    def failed(what, said):
        """A step that failed: counted, and the slice deferred at the
        third time in a row."""
        times = finish.counted(folder, asked, what, True)
        data = dict(about, failed=what, times=times, checks=shown(),
                    deferred=times >= finish.LIMIT)
        said = lines + said + [f"finish: stopped at {THE[what]}. Nothing "
                               "was committed or pushed."]
        if times < finish.LIMIT:
            return 1, said, data
        rule = (f"stop: defer this slice. {THE[what].capitalize()} failed "
                f"{times} times in a row")
        return 2, said + [f"{rule}.", f"  Fix: {DEFER}."], dict(
            data, stopped=rule, fix=DEFER)

    # What `nisse land` would refuse is said here, while it can be put right.
    held = land.protected(docs_check.changed_files(root) or [])
    fork = repo.fork(root)
    before = plan.read(repo.At(root, fork)) if fork else base
    said = told(land.listed(held), "a slice may not change "
                f"{'it' if len(held) == 1 else 'these'}: {land.OWNERS}",
                "Put each back as main has it, with `git checkout "
                "origin/main -- <path>`, or take out with `git rm` one that "
                "the slice added") if held else []
    mine = was or one       # The slice as main has it, as `land` asks.
    changed, added = land.others(before, now, mine)
    back = "Put the line back as main has it"
    for names, rule, fix in (
            (land.proofs(before, now, mine), "its `done_check` is not what "
             "main has, or the doc cannot be read. A module's proof is its "
             "design's, and only a design slice of that module sets it",
             back),
            (land.leaves(before, now, mine), "its `connectors` are not what "
             "main has. They are the owner's leave to use a connected "
             "account, and only a design slice of that module sets them",
             back),
            (changed, "its front matter is not what main has, and it is "
             "another module's. Of another module's a slice sets only "
             "`review: true`, and `finish` does that from an `affects:` "
             "line under Built in the slice's own doc", "Put its front "
             "matter back as main has it"),
            (added, f"it is a new module doc, and {land.ADDED}",
             "Take the file out of the slice")):
        for other in names:
            said += told(getattr(now.named.get(other), "file",
                                 f"the doc of {other}"), rule, fix)
    new, left = land.asked(before, now, mine), module.after(
        mine, bool(module.blocking()))
    if new and left != "designed":
        it = "it" if len(new) == 1 else "them"
        said += told(
            module.file, f"its design names {land.accounts(new)}, and "
            f"nothing in it waits for the owner's yes. {land.WAITS[0].upper()}"
            f"{land.WAITS[1:]}",
            f"Ask the owner for {it} under Open questions, with `Blocks the "
            "build: yes`" if module.after(mine, True) == "designed" else
            f"Take {it} out of `connectors`, and say under Open questions "
            f"that the design wants {it}. This slice leaves the module "
            f"`{left}`, which cannot wait for an answer, so it takes an "
            "account only with the owner present")
    if getattr(before.named.get(one.module), "state", "") == "designed" \
            and left != "designed":
        said += told(
            module.file, f"this slice would leave the module `{left}`, and "
            f"main has it `designed`: {land.ANSWER}", "Leave its state, and "
            "the questions that block its build, as main has them")
    if land.recut(before, now, mine):
        said += told(
            module.file, "its list of slices is not what main has, beyond "
            f"this slice's own state. {land.LIST[0].upper()}{land.LIST[1:]}",
            "Put the lines under `slices:` back as main has them. `finish` "
            "sets this slice to `landed` itself. Where the list is wrong, "
            "say so under Open questions")
    if said:
        return failed("rules", said)
    finish.counted(folder, asked, "rules", False)
    full = ("make it pass, and run `tools/nisse/nisse finish` again. It is "
            "the `{}` of {}, and CI runs it")
    for what, setting in (("quick check", "quick_check"),
                          ("full check", "full_check")):
        result, _, said = own_check(root, what, setting, full.format(
            setting, "docs/NISSE.md"))
        checks.append(dict(result, step=what,
                           why=f"docs/NISSE.md names no `{setting}`"))
        if result["exit"]:
            return failed(what, said)
        finish.counted(folder, asked, what, False)
        lines += said
    proof = module.done_check
    why = ("a design slice builds nothing for it to prove yet"
           if one.kind == "design" else
           f"{module.file} names no `done_check`" if not proof else
           f"`{proof}` is a trial's to prove, and no command"
           if TRIAL.fullmatch(proof) else "")
    if why:
        checks.append({"command": proof, "exit": None, "seconds": 0,
                       "output": "", "step": "done-check", "why": why})
        lines.append(plan.clean(f"done-check: not run, because {why}."))
    else:
        result, last, said = checked(root, "done-check", proof, full.format(
            "done_check", module.file))
        checks.append(dict(result, step="done-check", last=last))
        if result["exit"]:
            return failed("done-check", said)
        lines += said
    finish.counted(folder, asked, "done-check", False)
    # The states, the index, and then the docs check on what they give.
    changes, state, review, wrong = finish.states(
        now, base, one, datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    said = [line for rule, fix in wrong
            for line in told(module.file, rule, fix)]
    kept = {}       # Each file as the helper had it, or nothing for none.
    for file in [] if said else [*changes, INDEX]:
        kept[file] = (root / file).read_bytes() \
            if (root / file).is_file() else None
    for file, change in {} if said else changes.items():
        said += write(root, file, finish.apply(kept[file].decode(
            "utf-8", "surrogateescape"), change).encode(
            "utf-8", "surrogateescape"), "Make the file one that can be "
            "written, and run it again")[1]
    if not said:
        code, written, _ = index(root)
        said = written if code else []
    if not said:
        found = docs_check.check(root, index=plan.index)
        report, code = docs_check.report(found, most=20)
        said = report if code else []
    if said:
        # A slice that is not finished does not say that it has landed.
        for file, data in kept.items():
            try:
                if data is None:
                    (root / file).unlink(missing_ok=True)
                elif (root / file).read_bytes() != data:
                    (root / file).write_bytes(data)
            except OSError:
                pass
        return failed("docs", said + [plan.clean(
            "The docs were checked as this slice would leave them, with "
            f"`{one.module}` {one.id} landed, and are put back as you had "
            "them.")] * bool(kept))
    finish.counted(folder, asked, "docs", False)
    docs = (f"`{one.module}` {one.id} is landed and `{one.module}` is "
            f"{state}" + (". To be looked over, as its `affects:` says: "
                          + docs_check.listed(review) if review else ""))
    lines += [f"docs: {plan.clean(docs)}. {INDEX} is written.",
              "docs check: ok"]
    title = plan.clean(f"{one.module} {one.id}: {one.title}")
    head, _ = repo.commit(root, COMMIT.format(title=title))
    pushed = head != there
    if pushed:
        repo.push(root, on)
    about.update(commit=head, pushed=pushed, state=state, review=review,
                 checks=shown())
    if not issue:
        rule = (f"{head[:7]} is pushed to pull request {pull['number']}, "
                "and no run is open, so there is no log to write it to and "
                "no keeper to land it")
        fix = f"The work is kept on its branch. {SAY}"
        return 2, lines + [f"{step}: {rule}.", f"  Fix: {fix}."], dict(
            about, logged=False, stopped=rule, fix=fix)
    # The entry is written last: it is what tells the keeper that the
    # push is finished, and a `finish` cut short before it runs again.
    whole = pulls.read(name, pull["number"])[0] or pull
    pulls.describe(name, whole, finish.body(
        whole.get("body"), finish.found(head, checks, docs + "."),
        runs.SIGNED))
    logs = pushed or not (len(logged) >= 7 and head.startswith(logged))
    if logs:
        runs.write(name, issue["number"], {
            "event": "pr", "slice": asked, "pr": pull["number"],
            "commit": head})
    return 0, lines + [
        f"finish: {head[:7]} is " + ("pushed" if pushed else "on GitHub "
                                     "already") + f", in pull request "
        f"{pull['number']}, and " + ("logged" if logs else "was logged "
                                     "before") + f" in the run's issue "
        f"{issue['number']}. {pull['url']}", f"  {END}."], dict(
        about, logged=logs)


# nisse land

LAND = ("Run it as `tools/nisse/nisse land <the pull request's number> --me "
        "<your session id>`, with the number `tools/nisse/nisse next` gave. "
        "What start or adapt wrote lands with `--setup` in place of `--me`, "
        "with the owner present")
ASK_NEXT = ("Do not merge it by hand. Run `tools/nisse/nisse next` again, "
            "and do what it prints")
BY_SETUP = ("Nothing was merged. Put it right on the pull request's branch, "
            "with the owner, and run it again")
MOVES = (0, 1, 2, 3, 4)     # Seconds to wait, in turn, for a branch to move.


def refused(number, rules, fix, about):
    """`nisse land` saying no: each rule on a line, and one fix."""
    return 1, [f"nisse land: pull request {number}: {rule}."
               for rule in rules] + [f"  Fix: {fix}."], dict(
        about, result="refused", refused=rules, fix=fix)


def moved(root, branch, old):
    """The commit a branch has once GitHub has moved it on from `old`,
    or nothing when it has not in ten seconds."""
    for wait in MOVES:
        time.sleep(wait)
        new = repo.remote(root, branch)
        if new and new != old:
            return new
    return ""


def land_(root, args):
    """Prove a pull request safe to merge, and merge it."""
    step = "nisse land"
    setup = "--setup" in args
    given, rest = options([arg for arg in args if arg != "--setup"], "me")
    me = given.get("me", "")
    number = plan.whole(rest[0]) if len(rest) == 1 else 0
    if not number or not (me or setup):
        return stop(step, [(
            "it was not told which pull request to land, or was told more "
            "than that" if not number else
            "it was not told which session is the keeper", LAND)])
    name = github.repository(root)
    if not name:
        return stop(step, NO_ORIGIN, 3)
    seen = runs.Issues(name, known(name))
    issue = seen.open()[0]
    it = runs.Run(issue) if issue else None
    if setup and it:
        return stop(step, [(
            f"a run is open, in issue {it.number}, and `--setup` lands "
            "nothing while one is", "What changes the kit, the hooks, CI, "
            "CLAUDE.md, the shelf or docs/NISSE.md lands between runs, with "
            "the owner present. The run's keeper closes the run first")])
    if not setup and (not it or it.keeper != me):
        return stop(step, [(
            f"the run in issue {it.number} is kept by "
            f"{it.keeper or 'nobody its body names'}, not by {me}"
            if it else "no run is open that this session keeps",
            "Only the keeper a run's issue names lands a slice of the run. "
            "Do nothing more for it")])
    pull, why = pulls.read(name, number)
    if not pull:
        return stop(step, [(why, "Land the pull request that "
                            "`tools/nisse/nisse next` names with `land`, by "
                            "its number")])
    entries = seen.entries(it.number) if it else []
    asked = pull["branch"][len(repo.BRANCHES):] \
        if pull["branch"].startswith(repo.BRANCHES) else ""
    about = {"pr": number, "slice": None if setup else asked,
             "commit": pull["head"]}
    base = on_main(root)
    one = base.slice(asked)
    if not setup and not one:
        return stop(step, [(
            f"pull request {number} is on the branch {pull['branch']}, "
            "which is no slice's branch", "In a run, only a slice's pull "
            "request lands. " + LAND.partition(". ")[2])])

    def logged_landing(merge):
        """The landing in the run's log, written once."""
        if not it or any(entry["event"] == "landed" and entry.get("slice")
                         == asked for entry in entries):
            return False
        runs.write(name, it.number, {
            "event": "landed", "slice": asked, "pr": number,
            "commit": pull["head"], **({"merge": merge} if merge else {})})
        return True

    if pull["state"] == "merged":
        logged_landing(pull["merge"])
        return 0, [f"land: pull request {number} was landed already."], dict(
            about, result="landed already", merge=pull["merge"])
    if pull["state"] != "open":
        return stop(step, [(
            f"pull request {number} was closed without merging",
            "A closed pull request lands nothing. `tools/nisse/nisse next` "
            "says what becomes of its slice" if not setup else
            "Open it again on github.com, or open a new one")])
    fix = BY_SETUP if setup else ASK_NEXT
    try:
        there = repo.fetch(root, pull["branch"])
    except repo.Missing:
        there = ""
    if there != pull["head"]:
        return refused(number, [
            f"its branch {pull['branch']} has moved since GitHub was asked "
            "for its head commit"], fix, about)
    if not setup:
        if one.state != "todo":
            return refused(number, [
                f"{asked} {not_todo(one)}, as main has it"], fix, about)
        commit = next((plan.word(entry.get("commit")) for entry in reversed(
            entries) if entry["event"] == "pr"
            and entry.get("slice") == asked), "")
        if not (len(commit) >= 7 and there.startswith(commit)):
            if not land.brought(root, there, commit):
                return refused(number, [
                    f"its head commit {there[:7]} is not one that `nisse "
                    "finish` logged, and a push that is not finished lands "
                    "nothing"], fix, about)
            # The commit `finish` logged, as an earlier `land` had
            # GitHub bring it up to date with main.
            runs.write(name, it.number, {
                "event": "pr", "slice": asked, "pr": number, "commit": there,
                "main": repo.parents(root, there)[1]})
    checked_ = pulls.runs(name, there)
    said, red = decide.verdict(checked_)
    if said != "green":
        return refused(number, (
            [f"its check `{check}` failed" for check in red[:8]] + [
                f"and {len(red) - 8} more failed"] * (len(red) > 8)
            if said == "red" else
            ["its checks are still running"] if said == "running" else
            [f"no check has run on its head commit {there[:7]}, and "
             "nothing merges unchecked"]), fix, about)
    rules = land.refusals(root, name, there, None if setup else one,
                          checked_)
    if rules:
        return refused(number, rules, fix, about)
    behind = repo.lacks(root, there, f"origin/{repo.MAIN}")
    if behind and pull["conflicts"]:
        return refused(number, ["it conflicts with main, which has moved "
                                "on since the branch left it"], fix, about)
    if behind:
        try:
            pulls.update(name, pull)
        except github.Refused as error:
            if error.status not in (409, 422):
                raise
            return refused(number, [
                "main has moved on, and GitHub would not bring the branch "
                f"up to date with it ({error})"], fix, about)
        new = moved(root, pull["branch"], there)
        if not new:
            return stop(step, [(
                f"GitHub took the request to bring pull request {number} up "
                "to date with main, and its branch has not moved yet",
                "Run it again in a minute: it goes on from the new "
                "commit")], 3)
        repo.fetch(root, pull["branch"])
        if it and land.brought(root, new, there):
            runs.write(name, it.number, {
                "event": "pr", "slice": asked, "pr": number, "commit": new,
                "main": repo.parents(root, new)[1]})
        return 0, [f"land: wait. Main had moved on, so the branch of pull "
                   f"request {number} was brought up to date with it, and "
                   f"its checks run again, on {new[:7]}. Nothing is merged "
                   "yet." + (" `tools/nisse/nisse next` says when to look "
                             "again." if it else " Run it again once they "
                             "are green.")], dict(
            about, result="updated", commit=new)
    merge, why, status = pulls.merge(name, pull, plan.clean(
        f"{pull['title']} (#{number})"))
    if not merge and status != 409 and not repo.lacks(
            root, there, repo.fetch(root)):
        # Nothing has moved, so asking again would get the same answer.
        return stop(step, [(
            f"GitHub will not merge pull request {number} at {there[:7]}, "
            f"though its checks are green and it is up to date with main "
            f"({why})", "Nothing was merged, and asking again will not help: "
            "a setting or a rule of the repository stands in the way, such "
            "as merge commits switched off or a rule on main, and only the "
            "owner can change one, on github.com. " + (
                "Put it to the owner" if setup else
                "Close the run with this as its reason, and report it"))], 3)
    if not merge:
        return refused(number, [f"GitHub would not merge it at {there[:7]}, "
                                f"the commit that was checked ({why})"],
                       fix, about)
    logged_landing(merge)
    return 0, [f"land: pull request {number} is merged into main, as "
               f"{merge[:7]}. Its checks were green on {there[:7]}"
               + (f", and {asked} has landed." if it else ".")], dict(
        about, result="landed", merge=merge)


COMMANDS = {
    "check": (check, "the docs check, the kit's checksums and the quick "
              "check. Writes nothing"),
    "index": (index, "writes docs/INDEX.md from the module docs and the "
              "shelf"),
    "status": (status, "the run, what is now and next, and what is parked"),
    "manifest": (manifest, "writes the kit's checksums. For the kit's own "
                 "build, never for a helper"),
    "run open": (run_open, "opens the run issue, for the keeper. Takes "
                 "`--me <session>` and the run's settings, each as "
                 "`name=value`"),
    "run close": (run_close, "closes the run, for its keeper. Takes `--me "
                  "<session>` and the reason, in quotes"),
    "log": (log, "appends one entry to the run issue. Takes the event and "
            "its fields, each as `name=value`"),
    "next": (next_, "decides the keeper's next action and prints it as "
             "JSON. Takes `--me <session>`, `--helper <state>` and `--usage "
             "<state>`"),
    "open": (open_, "makes a slice's branch and opens its pull request, "
             "for the keeper. Takes the slice, as `commands-1`"),
    "begin": (begin, "puts a helper on its slice's branch and prints its "
              "brief. Takes the slice, as `commands-1`"),
    "finish": (finish_, "checks a helper's slice, writes its states into "
               "the docs, and commits and pushes it to its pull request"),
    "land": (land_, "proves a pull request safe to merge and merges it, "
             "for the keeper. Takes its number and `--me <session>`, or "
             "`--setup` between runs"),
    "done-checks": (done_checks, "runs the done-check of every module "
                    "whose files the branch changed. For CI"),
}
# These take arguments.
TAKES = ("run open", "run close", "log", "next", "open", "begin", "land")


def run(args):
    """The exit code, the lines to print, and the same as data."""
    usage = ["nisse <subcommand> [arguments] [--json]"] + [
        f"  {name}: {what[1]}" for name, what in COMMANDS.items()]
    if not args or args[0] in ("help", "-h", "--help"):
        return 0 if args else 2, usage, {"subcommands": list(COMMANDS)}
    name = " ".join(args[:2]) if args[0] == "run" else args[0]
    rest = args[len(name.split()):]
    if name not in COMMANDS or (rest and name not in TAKES):
        stopped = (f"`nisse {plan.clean(' '.join(args))}` is not in this "
                   f"kit, version {kit.version(HOME) or 'unknown'}")
        fix = ("Run one of these. Only a subcommand that says so takes "
               "an argument besides `--json`")
        return 2, [f"nisse: {stopped}.", f"  Fix: {fix}.", *usage], {
            "stopped": stopped, "fix": fix}
    try:
        if name in TAKES:
            return COMMANDS[name][0](project(), rest)
        return COMMANDS[name][0](project())
    except github.Failed as error:
        return stop(f"nisse {name}", [(
            str(error), "Run it again in a minute: what it did before it "
            f"stopped is not done twice. {BROKEN}")], 3)
    except repo.Failed as error:
        return stop(f"nisse {name}", [(
            str(error), "Put right what git names, and run it again: what "
            "it did before it stopped is not done twice. If git still says "
            "the same, the environment is broken. Do not work around it: "
            "report these words")], 3)
    except Exception:       # A fault of the kit's own must still teach.
        kept = keep(f"{name.replace(' ', '-')}-fault.txt",
                    traceback.format_exc())
        stopped = ("stopped on a fault in the kit, not in your work: "
                   + plan.clean(traceback.format_exc(limit=0).strip()))
        fix = ("Do not work around it. Report it to the owner with the file "
               "that says where it stopped: "
               + (kept or "it could not be kept"))
        return 2, [f"nisse {name}: {stopped}.", f"  Fix: {fix}."], {
            "stopped": stopped, "fix": fix}


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    asked = [arg for arg in args if arg != "--json"]
    # The keeper's next action is read by a script's rules: always JSON.
    as_json = len(asked) < len(args) or asked[:1] == ["next"]
    code, lines, data = run(asked)
    # However much there is to say, a screen is all that is printed.
    lines = [line if len(line) <= WIDE else line[:WIDE] + " ..."
             for line in "\n".join(lines).split("\n")]
    if len(lines) > LONG:
        lines[LONG - 1:] = [f"... and {len(lines) - LONG + 1} more lines. "
                            "`--json` gives everything."]
    try:
        if hasattr(sys.stdout, "reconfigure"):  # An odd file name prints.
            sys.stdout.reconfigure(errors="replace")
        print(json.dumps(data) if as_json else "\n".join(lines))
        sys.stdout.flush()
    except OSError:         # Nobody is reading: that is no fault.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return code
