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
import threading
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
import measure
import plan
import pulls
import questions
import report
import repo
import review as reviews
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


# What the hooks and a helper's subcommands share, in the session's
# own folder (F19, F20).
LIVE = "hooks.json"     # The session-start hook ran in this session.
ENDED = "ended.json"    # What a helper's subcommand last told it.
# The kit's hooks, by the event Claude Code runs each on.
HOOKS = {"SessionStart": "session_start.py", "Stop": "stop.py",
         "SubagentStop": "subagent_stop.py"}


def kept(name):
    """What the session's folder keeps under a name, or nothing."""
    try:
        found = json.loads((scratch() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def keep_json(name, data):
    try:
        (scratch() / name).write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def hooked(text):
    """What a hook was given, and the project it runs in. A hook whose
    session gives it no id of its own takes the one it was given, so
    that it shares the session's folder with the subcommands."""
    try:
        data = json.loads(text)
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    session = data.get("session_id")
    if isinstance(session, str) and session and not (
            os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID")
            or os.environ.get("CLAUDE_CODE_SESSION_ID")):
        os.environ["CLAUDE_CODE_SESSION_ID"] = session
    where = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd")
    return data, project(where if isinstance(where, str) and where
                         else None)


def ended(asked, word, commit=""):
    """Tell the Stop hook how a helper's subcommand left the slice:
    `finished` at a commit, `parked`, `blocked`, or `nothing` here to
    do."""
    keep_json(ENDED, {"slice": asked, "word": word, "commit": commit})


def ending(asked):
    """How a helper's subcommand last left this slice, or nothing."""
    said = kept(ENDED)
    return said if said.get("slice") == asked else {}


def guarded(root):
    """The slice a helper's hooks guard: the one its branch names, where
    main's docs or the checkout's have it. Main's count, so a helper
    that breaks its own module doc is still guarded. Nothing off a
    slice's branch."""
    _, asked = own(root)
    for docs in (repo.At(root, f"origin/{repo.MAIN}"), root) if asked else ():
        try:
            if plan.read(docs).slice(asked):
                return asked
        except Exception:   # Docs that cannot be read name no slice.
            continue
    return ""


def bounded(seconds, work, late):
    """What `work()` gives within `seconds`: a hook's time is the
    platform's to cut off, and GitHub can be slow. Past them it raises
    `TimeoutError(late)`, and the work is dropped when the hook ends."""
    said = []

    def run():
        try:
            said.append((True, work()))
        except Exception as error:
            said.append((False, error))
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    if not said:
        raise TimeoutError(late)
    done, value = said[0]
    if not done:
        raise value
    return value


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

BY_INDEX = "Run `tools/nisse/nisse index`"
LATER = ("Leave it. On a slice's branch `tools/nisse/nisse finish` writes "
         "it, with the slice's states, before it commits")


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


TIMED_OUT = 124        # The exit code of a command stopped at its limit.


def ran(root, command, name, limit=None):
    """Run one of the project's own commands: its exit code, how long
    it took, the file that keeps all it printed when it failed, and
    its last lines. A command still running after `limit` seconds is
    stopped, and ends with the code `timeout` gives.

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
        try:
            code = subprocess.run(
                command, shell=True, cwd=root, stdin=subprocess.DEVNULL,
                stdout=kept, stderr=subprocess.STDOUT, timeout=limit,
                env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                         PYTHONUNBUFFERED="1")).returncode
        except subprocess.TimeoutExpired:
            code = TIMED_OUT
            kept.write(f"\nStopped after {limit} seconds.\n".encode())
        kept.seek(max(0, kept.seek(0, os.SEEK_END) - 8000))
        output = kept.read().decode("utf-8", "replace")
    whole = kept.name if isinstance(kept.name, str) else ""
    if not code and whole:
        os.unlink(whole)
        whole = ""
    last = [re.sub(r"[^\x20-\x7e\xa0-\uffff]", "?", line)[:160]
            for line in output.splitlines() if line.strip()][-10:]
    return {"command": command, "exit": code,
            "seconds": round(time.monotonic() - start, 1),
            "output": whole}, last


def checked(root, what, command, fix, limit=None):
    """One of the project's own checks, run: its result, its last
    lines, and the lines to print. Only a failure's lines are passed
    on."""
    result, last = ran(root, command, re.sub(r"[^\w-]+", "-", what), limit)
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


def own(root):
    """The branch the checkout is on, and the slice whose branch that
    is, as `commands-1`, or nothing."""
    try:
        on = repo.branch(root)
    except repo.Failed:
        on = ""
    return on, on[len(repo.BRANCHES):] if on.startswith(repo.BRANCHES) else ""


def check(root):
    """The docs check, the kit's checksums, then the quick check."""
    found = docs_check.check(root, index=plan.index)
    if own(root)[1]:
        # On a slice's branch the index is `finish`'s to write.
        found = [one._replace(fix=LATER, warning=True) if one.file == INDEX
                 and one.fix.startswith(BY_INDEX) else one for one in found]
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


def the_run(root, now):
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
    name, _, since = decide.flight(now, entries)
    helper = next((one for one in reversed(since)
                   if one["event"] in ("started", "recovered")), {})
    flight = name and {"slice": name,
                       "session": plan.word(helper.get("session")),
                       "title": plan.word(helper.get("title"))}
    data["run"] = {
        "issue": it.number, "url": it.url, "keeper": it.keeper,
        "settings": it.settings, "stop": stopped, "others": others,
        "landed": landed, "flight": flight or None}
    if it.settings:
        count = it.settings["modules"]
        line = (f"issue {it.number}, kept by {it.keeper}, for {count} "
                f"module{'s' * (count != 1)}.")
    else:
        line = (f"issue {it.number}, whose settings cannot be read: its "
                "body is not what `nisse run open` wrote.")
    line += " It has been told to stop." * stopped
    if flight:
        line += plan.clean(f" In flight: {name}" + (
            f", with {flight['title']} ({flight['session']})"
            if flight["session"] else "") + ".")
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
    code, run_line, end, seen = the_run(root, now)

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
        issue, opened = runs.open_issue(repo, now.name, me, settings,
                                        carried_over(root, seen)), True
        keep("run.json", json.dumps({"repo": repo,
                                     "issue": issue.get("number")}))
    it = runs.Run(issue)
    if not any(one["event"] == "opened" for one in seen.entries(it.number)):
        # Where main is now: `next` closes the run when main takes on
        # anything since that is no landing of the run's (D38).
        main = pulls.tip(repo)
        runs.write(repo, it.number, {"event": "opened", "keeper": me,
                                     **({"main": main} if main else {})})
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


def carried_over(root, seen):
    """The cost per changed line of the project's newest landings, by
    size, as the newest closed run left it: in its closing entry, or,
    for a run closed by hand, worked out from its log."""
    last = next(iter(seen.closed()), None)
    if not last:
        return {}
    it, entries = runs.Run(last), seen.entries(last["number"])
    said = next((one["per_line"] for one in reversed(entries)
                 if one["event"] == "closed"
                 and isinstance(one.get("per_line"), dict)), None)
    return measure.carried(said, []) if said is not None else \
        measure.carried(it.per_line, report.landings(
            report.rows(entries, plan.read(root))))


CLOSE = ("Run it as `tools/nisse/nisse run close --me <your session id> "
         "\"<the reason `nisse next` gave>\"`, then any of the analyst's "
         "proposals, at most three in all, each as `queue=\"<module>: <the "
         "missing fact, with its figure>\"` or `ask=\"<the change, with its "
         "figure>\"`, and what publishing gave, as `published=\"<the "
         "link>\"`")
# What `run close` takes besides its reason: the analyst's proposals at
# the close, each once, and what publishing gave.
PROPOSED = ("queue", "ask")
MOST_PROPOSED = 3


def closing(words, project):
    """What `nisse run close` was given: the reason, the analyst's
    proposals, and what publishing gave. With what is wrong: a list of
    (rule, fix). A line for the queue names a module of the project."""
    reason, proposed, published, wrong = [], {"queue": [], "ask": []}, \
        None, []
    for word in words:
        name, mark, text = word.partition("=")
        if not mark or name not in PROPOSED + ("published",):
            reason.append(word)
            continue
        text = " ".join(plan.clean(text).split())
        if not text or name == "published" and published is not None:
            wrong.append((f"`{name}={text[:60]}` is not a field with its "
                          "value" + ", given once" * bool(text), CLOSE))
        elif name == "published":
            published = text
        elif docs_check.SLOT.search(text):
            wrong.append((f"`{name}={text[:60]}` holds a word that the docs "
                          "check reads as a gap still to fill", "Say it "
                          "without TODO, TBD, FIXME or XXX"))
        elif name == "queue" and not re.match(plan.DEFECT, text):
            wrong.append((f"the line for the queue `{text[:60]}` does not "
                          "name its module first", CLOSE))
        elif name == "queue" and re.match(plan.DEFECT, text)[1] \
                not in project.named:
            wrong.append((f"the line for the queue `{text[:60]}` names "
                          f"`{re.match(plan.DEFECT, text)[1]}`, which is no "
                          "module of this project", "Name the module the "
                          "missing fact belongs to, by its doc, as "
                          "`queue=\"store: <the fact>\"`"))
        elif text not in proposed[name]:
            proposed[name].append(text)
    if sum(map(len, proposed.values())) > MOST_PROPOSED:
        wrong.append((f"it was given {sum(map(len, proposed.values()))} "
                      "proposals, and the analyst gives at most "
                      f"{MOST_PROPOSED}", CLOSE))
    return plan.clean(" ".join(reason)).strip().rstrip("."), proposed, \
        published, wrong


def run_close(root, args):
    """Write why the run closes into its log, with the analyst's
    proposals and what publishing gave, and close its issue."""
    step = "nisse run close"
    given, words = options(args, "me")
    me, repo = given.get("me"), github.repository(root)
    reason, proposed, published, wrong = closing(words, plan.read(root))
    if not me or not reason:
        return stop(step, [(
            "it was not told " + ("why the run closes" if me else
                                  "which session is closing the run"),
            CLOSE)])
    if wrong:
        return stop(step, wrong)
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
    entries = seen.entries(it.number)
    done = [one for one in entries if one["event"] == "closed"]
    if done:        # What was written the first time stands.
        proposed, published = runs.proposals(done[0]), plan.word(
            done[0].get("published")) or None
    # A slice's size is the same in every checkout.
    found = report.rows(entries, plan.read(root))
    kept = measure.carried(it.per_line, report.landings(found))
    # The deferred slices' states, and the analyst's lines for the
    # queue, go to main in one pull request of their own, which lands
    # through the gate once the run is closed.
    deferred = [one["slice"] for one in found if one["end"] == "deferred"]
    pull = left_behind(root, repo, it.number, on_main(root), deferred,
                       proposed["queue"]) \
        if deferred or proposed["queue"] else None
    if not done:
        runs.write(repo, it.number, {
            "event": "closed", "reason": reason, "per_line": kept,
            "medians": measure.medians(kept),
            **({"proposals": proposed}
               if any(proposed.values()) else {}),
            **({"published": published} if published else {}),
            **({"pr": pull["number"]} if pull else {})})
    if it.number != seen.known:     # Until the listings name it as closed.
        keep("run.json", json.dumps({"repo": repo, "issue": it.number}))
    if it.open:
        github.call(repo, "PATCH", f"/issues/{it.number}",
                    {"state": "closed"})
    said = plan.clean(done[0].get("reason", "")) if done else reason
    changed = it.open or not done
    return 0, [f"run: closed{'' if changed else ' already'}, issue "
               f"{it.number}: {said}."] + ([
        f"  What the run leaves behind it is written in pull request "
        f"{pull['number']}. Once its checks are green, it lands with "
        f"`tools/nisse/nisse land {pull['number']} --setup`. {pull['url']}"]
        if pull else []), {
        "issue": it.number, "url": it.url, "closed": changed,
        "reason": said, "pr": pull["number"] if pull else None,
        "medians": measure.medians(kept), "proposals": proposed,
        "published": published or ""}


LEFT = ("Closing run {run}\n\nWhat run {run} leaves behind it, as `nisse "
        "run close` wrote it.")
LEFT_PULL = ("What run #{run} leaves behind it.{deferred}{queue} This lands "
             "with `tools/nisse/nisse land <this pull request's number> "
             "--setup`, once the run is closed.")
DEFERRED = (" The slices it deferred: {slices}. Each one's state in its "
            "module's doc is `deferred`, and the index says so. A slice's "
            "work stays on its own pull request.")
QUEUED = (" The analyst's lines for docs/QUEUE.md, each a fact it found "
          "missing, under Defects: {lines}.")


def left_behind(root, name, number, now, deferred, lines):
    """The pull request that writes what a run leaves behind it: the
    states of its deferred slices, and the analyst's lines for the
    queue. Opened once. Nothing where main has all of it already: a
    fix or a look has no row to write its state in."""
    branch = f"{repo.BRANCHES}close-{number}"
    pull = next(iter(pulls.of(name, branch, "open")), None)
    ones = [one for one in map(now.slice, deferred)
            if one and not plan.virtual(one) and one.state == "todo"]
    lines = [line for line in lines if line not in now.defects]
    if pull or not ones and not lines:
        return pull
    listed = docs_check.listed([plan.slug(one) for one in ones]) \
        if ones else ""
    main = repo.sha(root, f"origin/{repo.MAIN}")
    with repo.aside(root, main) as folder:
        for one in ones:
            path = folder / now.named[one.module].file
            path.write_bytes(finish.landed(path.read_bytes().decode(
                "utf-8", "surrogateescape"), one.id, "deferred").encode(
                "utf-8", "surrogateescape"))
        if lines:
            path = folder / plan.QUEUE
            text = path.read_bytes().decode("utf-8", "surrogateescape") \
                if path.is_file() else "# Queue\n"
            for line in lines:
                text = finish.queued(text, line)
            path.write_bytes(text.encode("utf-8", "surrogateescape"))
        if ones:
            (folder / INDEX).write_bytes(plan.index(folder).encode("utf-8"))
        commit = repo.made(root, repo.tree(folder), [main],
                           LEFT.format(run=number))
    try:
        repo.send(root, commit, branch)
    except repo.Failed:
        if not repo.remote(root, branch):
            raise               # Pushed before: that one is opened.
    said = LEFT_PULL.format(
        run=number, deferred=DEFERRED.format(slices=listed) * bool(ones),
        queue=QUEUED.format(lines="; ".join(
            f"`{line}`" for line in lines)) * bool(lines))
    try:
        return pulls.create(name, branch, f"Closing run {number}" + (
            f": deferred {listed}" if ones else ""), said + runs.SIGNED)
    except github.Refused as error:     # Opened in the meantime.
        pull = next(iter(pulls.of(name, branch, "open")), None)
        if error.status != 422 or not pull:
            raise
        return pull


def run_take(root, args):
    """Write this session in as the keeper of the open run."""
    step = "nisse run take"
    given, rest = options(args, "me")
    me, repo = given.get("me"), github.repository(root)
    if not me or rest:
        return stop(step, [(
            "it was not told which session takes the run over, or was told "
            "more than that", "Run it as `tools/nisse/nisse run take --me "
            "<your session id>`, on the owner's word")])
    if not repo:
        return stop(step, NO_ORIGIN, 3)
    seen = runs.Issues(repo, known(repo))
    issue = seen.open()[0]
    it = runs.Run(issue) if issue else None
    if not it or not it.settings:
        return stop(step, [(
            f"the run in issue {it.number} cannot be read: its body is not "
            "what `nisse run open` wrote" if it else
            "no run is open, so there is none to take over",
            "The owner closes that issue by hand, and a new run is opened "
            "with `tools/nisse/nisse run open`" if it else
            "A run is opened with `tools/nisse/nisse run open`, on the "
            "owner's word")])
    took = it.keeper != me
    if took:
        github.call(repo, "PATCH", f"/issues/{it.number}",
                    {"body": runs.handed(issue.get("body"), me)})
    # The entry is written last, and by a second call where the first
    # was cut short before it.
    last = next((plan.word(one.get("keeper")) for one in reversed(
        seen.entries(it.number)) if one["event"] in ("opened", "taken")), "")
    if last != me:
        runs.write(repo, it.number, {"event": "taken", "keeper": me,
                                     "from": it.keeper if took else last})
    was = it.keeper if took else last if last != me else ""
    return 0, [f"run: issue {it.number} is kept by {me}"
               + (f" now, and by {was} no longer. That session's `next` "
                  "and `land` are refused from here on." if took else
                  " already.") + f" {it.url}"], {
        "issue": it.number, "url": it.url, "keeper": me, "taken": took,
        "from": was, "settings": it.settings}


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
TAKEN_UP = ("{title}\n\nThe work in hand again, as `nisse park` kept it. "
            "A parking of this slice did not land before its run closed, "
            "so the slice goes on from its work. The question it asked is "
            "in the commit before this one.")
PULL = ("The slice `{module}` {id} of {project}: {what} ({kind}). Its "
        "helper pushes the work to this branch, and the run's keeper lands "
        "it once its checks are green. The run's log is #{run}.")
ROOM = 30       # The most lines of a module's acceptance a brief prints.
# What a helper does with a choice about what the user sees, by the
# run's `choices` setting.
CHOICES = {
    "park": "this run parks a choice about what the user sees. Park each "
            "one, with `tools/nisse/nisse park`",
    "decide": "this run decides choices about what the user sees. One "
              "that can be undone later is yours to decide and log",
    "": "no run's settings can be read here, so park a choice about what "
        "the user sees"}
NO_PROOF = ("none is run for a design slice, which builds nothing for it "
            "to prove yet. `finish` runs the docs check, the quick check "
            "and the full check")
DONE = {"landed": "has landed already", "deferred": "was deferred"}
FIXED = ("Put it right, with a test that fails without the fix, and say "
         "its cause in the module's Built section. `finish` takes the line "
         "out of the queue")
LOOKING = ("Another slice's work changed ground its design stands on: an "
           "`affects:` line under Built in that slice's own module doc "
           "names this module. Read the design against what landed, and put "
           "the doc right where it no longer holds. `finish` takes the mark "
           "off. A question for the owner parks the module")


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


def choices(root):
    """The open run's `choices` setting, or nothing where no run's
    settings can be read. A brief is printed all the same."""
    name = github.repository(root)
    try:
        issue = runs.Issues(name, known(name)).open()[0] if name else None
    except github.Failed:
        return ""
    held = (runs.Run(issue).settings or {}) if issue else {}
    return held.get("choices", "")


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
    pull = next(iter(pulls.of(name, branch, "open")), None) if head else None
    if head and not pull:
        # A branch that an earlier pull request left behind, with all of
        # it in main already, starts again from main.
        repo.fetch(root, branch)
        head = head * bool(repo.lacks(root, f"origin/{repo.MAIN}", head))
    made, taken = not head, ""
    if made:
        head = repo.start(root, branch, FIRST.format(title=title))
    opened = not pull
    body = PULL.format(
        module=one.module, id=one.id, project=plan.clean(now.name),
        what=plan.clean(one.title), kind=one.kind, run=issue["number"])
    if pull and head:
        taken = taken_up(root, name, issue, pull, branch, head, title,
                         body + runs.SIGNED)
        head = taken or head
    if opened:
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
        f"the branch {branch}. {pull['url']}"] + [
        f"  It held a parking that its run closed on. The work in hand is "
        f"on the branch again, as {taken[:7]}, so that the slice goes on "
        "from it."] * bool(taken), {
        "slice": asked, "branch": branch, "pr": pull["number"],
        "url": pull["url"], "commit": taken or pull["head"] or head,
        "opened": opened or made, "taken_up": bool(taken)}


def taken_up(root, name, issue, pull, branch, head, title, body):
    """Where the branch's head is a parking that an earlier run closed
    on, a commit on top that puts back the work in hand it kept: the
    tree of its first parent. Gives that commit, or nothing. A parking
    of the open run's own is the keeper's to land, and is left."""
    repo.fetch(root, branch)
    said = repo.git(root, "log", "-1", "--format=%B", head)
    if PARKED_BY not in said or any(
            one["event"] == "parked" and decide.names(one, head)
            for one in runs.Issues(name, known(name)).entries(
                issue["number"])):
        return ""
    kept = repo.parents(root, head)[0]
    commit = repo.made(root, repo.git(root, "rev-parse",
                                      f"{kept}^{{tree}}").strip(),
                       [head], TAKEN_UP.format(title=title))
    repo.send(root, commit, branch)
    pulls.describe(name, pull, body)
    return commit


SETTINGS = ".claude/settings.json"
UNGUARDED = ("Do not work around it: the environment is broken, and only "
             "the owner can put it right. Run `tools/nisse/nisse blocked "
             "\"<what this line says>\"`, and end your turn")


def unhooked(root):
    """What keeps the kit's hooks from guarding this session: each is
    to be named in the project's settings with its script there, and
    the session-start hook to have run in this session."""
    try:
        settings = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = None
    if not isinstance(settings, dict):
        return [f"{SETTINGS} is not there or cannot be read, so the kit's "
                "hooks are not installed"]
    hooks = settings.get("hooks")
    hooks = hooks if isinstance(hooks, dict) else {}
    found = []
    for event, script in HOOKS.items():
        path = f"tools/nisse/hooks/{script}"
        groups = hooks.get(event) if isinstance(hooks.get(event),
                                                list) else []
        named = any(isinstance(one, dict) and isinstance(
            one.get("command"), str) and path in one["command"]
            for group in groups if isinstance(group, dict)
            and isinstance(group.get("hooks"), list)
            for one in group["hooks"])
        if not named or not (root / path).is_file():
            found.append(f"the kit's {event} hook is not installed: "
                         f"{SETTINGS} does not name {path}, or the script "
                         "is not there")
    if not found and not kept(LIVE):
        found.append("the kit's hooks did not run in this session: its "
                     "session-start hook left no mark. A session runs a "
                     "project's hooks only when it was started with that "
                     "one repository")
    return found


STARTS = 60     # Seconds `begin` gives the quick check to show it starts.


def unstarted(root):
    """Whether the project's quick check cannot start here at all: a
    command the shell cannot find or run is a broken environment,
    whatever the work does. A check that starts and fails is the
    work's."""
    setting = plan.front(root / "docs" / "NISSE.md")[0].get("quick_check")
    command = plan.word(setting)
    if setting and not command:
        return ["the `quick_check` of docs/NISSE.md is not one command"]
    if not command:
        return []
    # Started is enough: one still running after a minute has started.
    result, _ = ran(root, command, "begin-quick-check", limit=STARTS)
    return [plan.clean(
        f"the quick check `{command}` cannot start here: the shell ended "
        f"it with {result['exit']}, as it does for a command it cannot "
        "find or run")] if result["exit"] in (126, 127) else []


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
        ended(asked, "nothing")
        return stop(step, [(
            f"{asked} {not_todo(was)}" if one else
            f"the docs on the branch {branch} have no slice {asked}",
            "There is nothing here for you to build. Say so, and end your "
            "turn")])
    # The hooks guard the helper, and the checks start (step 2).
    broken = unhooked(root) + unstarted(root)
    if broken:
        return stop(step, [(rule, UNGUARDED) for rule in broken])
    module = now.named[one.module]
    must = [file for file in ("CLAUDE.md", module.file, "docs/RULES.md")
            if docs_check.present(root / file, Path.is_file)]
    sources = module.sources if one.kind == "design" else []
    accept = dict(docs_check.sections(module.body)).get("Acceptance", "")
    accept = accept.split("\n") if accept else []
    choose = choices(root)
    lines = [
        f"begin: on the branch {branch}" + (
            "." if built is None else ", with nothing built on it yet."
            if not built else
            f", with {built} commit{'s' * (built > 1)} of work on it "
            "already."),
        f"Slice: {plan.line(one)}",
        "Done-check: " + (NO_PROOF if one.kind == "design" else plan.clean(
            module.done_check) or "none is named"),
        f"Choices: {CHOICES[choose]}.",
        *([plan.clean(f"Defect, from {plan.QUEUE}: {one.module}: "
                      f"{one.title.rstrip('.')}. {FIXED}.")]
          if one.kind == "fix" else []),
        *([plan.clean(f"The look: `{one.module}` is marked `review: true`. "
                      f"{LOOKING}.")] if plan.virtual(one)
          and one.kind == "design" else []),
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
        "choices": choose, "must_read": must, "sources": sources,
        "acceptance": accept}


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
DEFER = ("Do not try again, and do not work around it. Run `tools/nisse/"
         "nisse blocked \"<which step failed, and what it printed>\"`: it "
         "keeps your work on the slice's branch and tells the run. Then end "
         "your turn")
THE = {"rules": "the rules a slice keeps", "quick check": "the quick check",
       "full check": "the full check", "done-check": "the done-check",
       "docs": "the docs", "review": "the review"}
UNREVIEWED = ("garden",)    # The kinds of slice that are not reviewed.
COMMIT = ("{title}\n\nFinished with `tools/nisse/nisse finish`: the checks "
          "passed on this work.")


def helping(step, root, does):
    """The slice a helper's subcommand is run for: the branch the
    checkout is on, the slice's name, the plan as the checkout has it,
    and the slice. Or, last, what stops it: the branch is no slice's."""
    on, asked = own(root)
    now = plan.read(root)
    one = now.slice(asked)
    return on, asked, now, one, None if one else stop(step, [(
        (f"this checkout is on the branch `{plan.clean(on)}`" if on else
         "this checkout is on no branch") + ", which is no slice's own",
        f"A helper {does} its slice on the slice's branch. "
        "`tools/nisse/nisse begin <slice>` puts you there, with the "
        "slice your first message names")])


def put_back(root, kept):
    """Each file as the helper had it: written back, or taken away
    where it had none."""
    for file, data in kept.items():
        try:
            if data is None:
                (root / file).unlink(missing_ok=True)
            elif (root / file).read_bytes() != data:
                (root / file).write_bytes(data)
        except OSError:
            pass


def finish_(root, args=()):
    """Finish a helper's slice: the checks, the states in the docs, the
    figures, the commit, the push, and what was found, for the pull
    request. A slice over a ceiling is finished only with its helper's
    word on why, given as `--why`."""
    step = "nisse finish"
    given, rest = options(args, "why")
    words = given.get("why", "")
    if rest or "why" in given and not words or len(words) > SAID:
        return stop(step, [(
            f"`{plan.clean(rest[0])}` is no argument of its" if rest else
            "its `--why` is empty" if not words else
            f"its `--why` is longer than {SAID:,} characters",
            "Run it as `tools/nisse/nisse finish`, or as `tools/nisse/nisse "
            "finish --why \"<at most five lines>\"` where it asked why")])
    on, asked, now, one, stopped = helping(step, root, "finishes")
    name = github.repository(root)
    if stopped:
        return stopped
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
        ended(asked, "nothing")
        return stop(step, [(str(error), "The run's keeper opens a slice's "
                            "branch before its helper starts. Do not push "
                            f"the branch yourself. {SAY}")])
    base = plan.read(repo.At(root, f"origin/{repo.MAIN}"))
    was = base.slice(asked)
    if (was and was.state == "landed") or module.state == "parked":
        ended(asked, "nothing")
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
        ended(asked, "nothing")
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
        ended(asked, "finished", head)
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
    new = new if left != "designed" else land.unnamed(module, new)
    if new:
        it = "it" if len(new) == 1 else "them"
        said += told(
            module.file, f"its design names {land.accounts(new)}, and no "
            f"open question asks the owner for {it}. {land.WAITS[0].upper()}"
            f"{land.WAITS[1:]}",
            f"Ask the owner for {it} under Open questions: a question for "
            "each account, with the account's name in backticks in its "
            "heading, as `gmail`, and `Blocks the build: yes`"
            if module.after(mine, True) == "designed" else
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
    # The files the helper's own work changes, before `finish` writes
    # the docs: what the review has to have seen.
    reviewed = one.kind not in UNREVIEWED
    work = reviews.work(root) if reviewed else None
    # The states, the index, and then the docs check on what they give.
    changes, state, review, wrong = finish.states(
        now, base, one, datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    said = [line for rule, fix in wrong
            for line in told(module.file, rule, fix)]
    kept = {}       # Each file as the helper had it, or nothing for none.
    fixed = one.kind == "fix" and plan.virtual(one)
    for file in [] if said else [*changes, INDEX] + [plan.QUEUE] * fixed:
        kept[file] = (root / file).read_bytes() \
            if (root / file).is_file() else None
    for file, change in {} if said else changes.items():
        said += write(root, file, finish.apply(kept[file].decode(
            "utf-8", "surrogateescape"), change).encode(
            "utf-8", "surrogateescape"), "Make the file one that can be "
            "written, and run it again")[1]
    if fixed and not said and kept[plan.QUEUE] is not None:
        # The defect is put right, so its line leaves the queue.
        said += write(root, plan.QUEUE, finish.unqueued(
            kept[plan.QUEUE].decode("utf-8", "surrogateescape"),
            f"{one.module}: {one.title}").encode("utf-8", "surrogateescape"),
            "Make the file one that can be written, and run it again")[1]
    if not said:
        code, written, _ = index(root)
        said = written if code else []
    if not said:
        found = docs_check.check(root, index=plan.index)
        report, code = docs_check.report(found, most=20)
        said = report if code else []
    if said:
        # A slice that is not finished does not say that it has landed.
        put_back(root, kept)
        return failed("docs", said + [plan.clean(
            "The docs were checked as this slice would leave them, with "
            f"`{one.module}` {one.id} landed, and are put back as you had "
            "them.")] * bool(kept))
    finish.counted(folder, asked, "docs", False)
    # The review: one in this session, of a diff that has every file the
    # work changes (D9). Fixes to those files after it are the helper's.
    held = reviews.read(folder, asked) if reviewed else []
    said = [line for rule, fix in (reviews.wanted(held, work) if reviewed
                                   else []) for line in told(
        "review", rule, fix)]
    if said:
        put_back(root, kept)
        return failed("review", said + [
            "The docs are put back as you had them."])
    finish.counted(folder, asked, "review", False)
    # The figures. A slice over a ceiling waits for its helper's own
    # word on why, while what it holds is still cached (D14).
    figures, over = figured(root, one, issue and runs.Run(issue), record())
    if over and not words:
        put_back(root, kept)
        rule = f"the slice is flagged: {flags(over)}"
        fix = FLAG.format(file=module.file)
        return 1, lines + [f"finish: {rule}.", f"  Fix: {fix}.",
                           "  The docs are put back as you had them, and "
                           "nothing was committed or pushed."], dict(
            about, failed="flag", flagged=over, figures=figures,
            checks=shown())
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
                 checks=shown(), reviewed=reviews.summed(held),
                 figures=figures, flagged=over)
    if not issue:
        ended(asked, "finished", head)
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
        whole.get("body"), finish.found(head, checks, docs + ".")
        + reviews.told(held) + finish.costs(figures, over, words),
        runs.SIGNED))
    logs = pushed or not (len(logged) >= 7 and head.startswith(logged))
    if logs and over:
        runs.write(name, issue["number"], {
            "event": "flagged", "slice": asked, "pr": pull["number"],
            "commit": head, "over": [one["counter"] for one in over],
            "why": questions.one_line(words)[:SAID]})
    if logs:
        runs.write(name, issue["number"], {
            "event": "pr", "slice": asked, "pr": pull["number"],
            "commit": head, **({"figures": figures} if figures else {})})
    # Only now is the slice finished, for the Stop hook too.
    ended(asked, "finished", head)
    return 0, lines + [
        f"finish: {head[:7]} is " + ("pushed" if pushed else "on GitHub "
                                     "already") + f", in pull request "
        f"{pull['number']}, and " + ("logged" if logs else "was logged "
                                     "before") + f" in the run's issue "
        f"{issue['number']}. {pull['url']}", f"  {END}."], dict(
        about, logged=logs)


# nisse measure

NO_RECORD = ("no record of this session's own was found, so nothing was "
             "measured")
ELSEWHERE = ("Run it in a helper's own session, which keeps its record, or "
             "give the record's path, as `--record <path>`")
FLAG = ("Say why in at most five lines: what cost most, and which missing "
        "fact would have prevented it. Where that fact belongs in the Map "
        "of {file}, put it there. Where it belongs elsewhere, add a line "
        "for it to docs/QUEUE.md. Then run `tools/nisse/nisse finish --why "
        "\"<your five lines>\"`")


def record(given=""):
    """The helper's own record: the file a hook was given, or this
    session's, found by its id."""
    if given:
        path = Path(given)
        return path if path.is_file() else None
    return measure.located(os.environ.get("CLAUDE_CODE_SESSION_ID", ""),
                           os.environ.get("CLAUDE_CONFIG_DIR"))


def figured(root, one, run, path):
    """The figures of the helper's work so far, and the counters past
    their ceilings. Nothing without a record."""
    if not path:
        return None, []
    full = plan.word(plan.front(root / "docs" / "NISSE.md")[0].get(
        "full_check"))
    found = measure.figures(path, full, measure.changed_lines(root))
    return found, measure.over(found, one.size if one else "",
                               run.per_line if run else {})


def flags(over):
    """The counters past their ceilings, in words."""
    return "; ".join(f"{measure.SAID[one['counter']]} {one['value']:,}, "
                     f"over {one['ceiling']:,}" for one in over)


REPORT = ("Run it as `tools/nisse/nisse report` for the open run or the "
          "last one, `tools/nisse/nisse report --run <its issue's number>` "
          "for another, or `tools/nisse/nisse report --all` for every run")


def report_(root, args):
    """What runs cost, added up from their logs: the open run, or the
    last one, or the run asked for, or every run."""
    step = "nisse report"
    every = "--all" in args
    given, rest = options([arg for arg in args if arg != "--all"], "run")
    asked = given.get("run")
    if rest or asked is not None and (every or not plan.whole(asked)):
        return stop(step, [((f"`{plan.clean(rest[0])}` is no argument of "
                             "its" if rest else "it was told more than one "
                             "run to add up" if every else
                             f"`--run` is `{asked}`, and no issue's number"),
                            REPORT)])
    name = github.repository(root)
    if not name:
        return stop(step, NO_ORIGIN, 3)
    seen = runs.Issues(name, known(name))
    going = seen.open()[0]
    if asked is not None:
        chosen = [seen.read(int(asked))]
        if not chosen[0]:
            return stop(step, [(f"issue {asked} is no run of the nisse's",
                                "Give the number of an issue labelled "
                                f"`{runs.LABEL}`. " + REPORT)])
    else:
        closed = seen.closed()
        chosen = ([going] if going else []) + (
            closed if every else closed[:1] * (not going))
    # The keeper's checkout is not brought up to date: what is built
    # is what main says.
    now, found, looked, begun = on_main(root), [], [], False
    for issue in chosen:
        entries = seen.entries(issue["number"])
        found += report.rows(entries, now, issue["number"])
        looked += report.looks(entries)
        begun |= issue is chosen[0] and any(
            entry["event"] == "publishing" for entry in entries)
    # The medians the newest of them gives the run after it.
    newest = chosen[0] if chosen else None
    kept = measure.carried(runs.Run(newest).per_line, report.landings(
        [one for one in found if one["run"] == newest["number"]])) \
        if newest else {}
    said = dict({"runs": [issue["number"] for issue in chosen]},
                **report.total(found, now, kept, looked), publishing=begun)
    if not chosen:
        return 0, ["report: no run has been opened here, so there is "
                   "nothing to add up."], said
    which = (f"every run, {len(chosen)} in all" if every else
             f"run {newest['number']}, " + (
                 "open" if newest.get("state") == "open" else "closed"))
    return 0, report.lines(said, which), said


def measure_(root, args):
    """The figures of the helper's work so far, from its own record.
    On a slice's branch whose pull request has no `finish` yet, they
    are written into its body too."""
    step = "nisse measure"
    given, rest = options(args, "record")
    if rest:
        return stop(step, [(f"`{plan.clean(rest[0])}` is no argument of "
                            "its", "Run it as `tools/nisse/nisse measure "
                            "[--record <path>]`")])
    path = record(given.get("record", ""))
    if not path:
        return stop(step, [(NO_RECORD, ELSEWHERE)])
    _, asked = own(root)
    one = plan.read(root).slice(asked) if asked else None
    name, run, pull, said = github.repository(root), None, None, ""
    try:
        if one and name:
            issue = runs.Issues(name, known(name)).open()[0]
            run = runs.Run(issue) if issue else None
            pull = next(iter(pulls.of(name, repo.BRANCHES + asked, "open")),
                        None)
    except github.Failed as error:
        said = str(error)
    found, over = figured(root, one, run, path)
    keep("measure.json", json.dumps(found))
    written = False
    try:
        whole = pull and (pulls.read(name, pull["number"])[0] or pull)
        if whole and finish.MARK not in plan.word(whole.get("body")):
            written = pulls.describe(name, whole, finish.measured(
                whole.get("body"), measure.table(found, over), runs.SIGNED))
    except github.Failed as error:
        said = str(error)
    steps = found["steps"]
    lines = [plan.clean(
        f"measure: {asked or 'this session'}: {steps} step"
        f"{'s' * (steps != 1)}, cost {found['cost']:,} in fresh input "
        f"tokens; lines changed: {measure.changed(found)}.")]
    lines.append(f"  Over a ceiling: {flags(over)}." if over else
                 "  No figure is over its ceiling.")
    if written:
        lines.append(f"  Written into pull request {pull['number']}.")
    if said:
        lines.append(plan.clean(f"  GitHub could not be asked: {said}."))
    return 0, lines, {"slice": asked, "record": str(path), "figures": found,
                      "flagged": over, "written": written, "github": said,
                      **({"pr": pull["number"]} if pull else {})}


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


MERGED = ("Do not log it by hand. What merged did not pass through the "
          "gate: close the run with this as its reason, and report it")


def unlanded(root, name, pull, word):
    """Why a merged pull request is no landing of the run's: its head is
    not the commit its helper's last word names, or one that `land`
    brought up to date, or its checks were not green. Nothing where it
    is one that `land` merged and was cut short in logging."""
    head, commit = pull["head"], plan.word(word.get("commit"))
    repo.fetch(root)
    try:
        ours = len(commit) >= 7 and (head.startswith(commit)
                                     or land.brought(root, head, commit))
    except repo.Failed:
        ours = False
    if not ours:
        return (f"its head commit {head[:7]} is not one that `nisse finish` "
                "or `nisse park` logged")
    if decide.verdict(pulls.runs(name, head))[0] != "green":
        return f"its checks on {head[:7]} were not green"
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

    # The helper's last word on the slice: a finished push, or a parking.
    word = next((entry for entry in reversed(entries)
                 if entry["event"] in ("pr", "parked")
                 and entry.get("slice") == asked
                 and not entry.get("merge")), {}) if one else {}
    parks = word.get("event") == "parked"
    event = "parked" if parks else "landed"

    def logged():
        """True when the log holds the landing. A parking that landed
        is told apart from the helper's own entry by its merge."""
        return any(entry["event"] == event and entry.get("slice") == asked
                   and (entry.get("merge") or not parks)
                   for entry in entries)

    def logged_landing(merge):
        """The landing in the run's log, written once."""
        if not it or logged():
            return False
        runs.write(name, it.number, {
            "event": event, "slice": asked, "pr": number,
            "commit": pull["head"], **({"merge": merge} if merge else {})})
        return True

    if pull["state"] == "merged":
        # A merge the log lacks is the run's own only where `land` was
        # cut short before it logged it: the run's guard (D38) trusts
        # every merge the log names.
        wrong = unlanded(root, name, pull, word) if it and not logged() \
            else ""
        if wrong:
            return stop(step, [(f"pull request {number} was merged, and the "
                                f"run's log has no landing of it: {wrong}",
                                MERGED)])
        logged_landing(pull["merge"])
        return 0, [f"land: pull request {number} was landed already."], dict(
            about, result="parked already" if parks else "landed already",
            merge=pull["merge"])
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
        commit = plan.word(word.get("commit"))
        if not (len(commit) >= 7 and there.startswith(commit)):
            if not land.brought(root, there, commit):
                return refused(number, [
                    f"its head commit {there[:7]} is not one that `nisse "
                    f"{'park' if parks else 'finish'}` logged, and a push "
                    "that is not finished lands nothing"], fix, about)
            # The commit that was logged, as an earlier `land` had
            # GitHub bring it up to date with main.
            runs.write(name, it.number, {
                "event": word["event"], "slice": asked, "pr": number,
                "commit": there, "main": repo.parents(root, there)[1]})
    more = setup and kept_to_docs(pull["branch"]) and strange(root, there)
    if more:
        return refused(number, [
            f"its branch {pull['branch']} changes {more}, and `nisse "
            "answer` and `nisse run close` write only module docs, the "
            "index and the queue there: something else wrote to it"],
            fix, about)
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
                          checked_, parks)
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
                "event": word["event"], "slice": asked, "pr": number,
                "commit": new, "main": repo.parents(root, new)[1]})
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
               + (f". It parks `{one.module}`: {asked} has not landed, and "
                  "waits for the owner's answer." if parks else
                  f", and {asked} has landed." if it else ".")], dict(
        about, result=event if parks else "landed", merge=merge)


# nisse park, nisse blocked

PARK = ("Run it as `tools/nisse/nisse park \"<the question>\" \"<the answer "
        "you recommend>: <why>\" \"<another answer>: <why>\" undo=<yes|no>`"
        ". Two to four answers, each in its own quotes, and `undo` for "
        "whether the choice can be undone later")
BLOCKED = ("Run it as `tools/nisse/nisse blocked \"<what is broken, and what "
           "showed it>\"`")
KEPT = ("Work in hand on {slice}\n\nKept by `tools/nisse/nisse {by}` as it "
        "stood. It is not finished.")
PARKED_BY = "Parked with `tools/nisse/nisse park`"
PARKING = ("{title}\n\n" + PARKED_BY + ": the module waits for the owner's "
           "answer to a question. Nothing of the slice's work is in this "
           "commit.")
ASKED = ("## Parked by `nisse park`\n\nThe module `{module}` is parked. It "
         "waits for the owner's answer to this question, which is in its "
         "doc under Open questions:\n\n{asked}\n\nThis pull request holds "
         "the question and the module's state, and nothing of the slice's "
         "work.")
NO_BRANCH = ("The run's keeper opens a slice's branch before its helper "
             "starts. Do not push the branch yourself")
SAID = 2000     # The most characters of a helper's own words in an entry.


def last_word(entries, asked):
    """The newest entry a helper's own subcommand wrote for a slice."""
    return next((entry for entry in reversed(entries)
                 if entry["event"] in decide.WORDS
                 and entry.get("slice") == asked
                 and not entry.get("merge")), {})


def park(root, args):
    """Park a helper's slice behind a question for the owner: the
    module's state and the question, pushed to the slice's pull request
    with nothing of the slice's work."""
    step = "nisse park"
    undo = [arg[5:].strip().lower() for arg in args
            if arg.startswith("undo=")]
    words = [questions.one_line(arg) for arg in args
             if not arg.startswith("undo=")]
    question, answers = "".join(words[:1]), words[1:]
    rules = questions.wrong(question, answers,
                            undo[0] if len(undo) == 1 else "")
    if rules:
        return stop(step, [(rule, PARK) for rule in rules])
    on, asked, now, one, stopped = helping(step, root, "parks")
    name = github.repository(root)
    if stopped:
        return stopped
    if not name:
        return stop(step, NO_ORIGIN, 3)
    main = repo.fetch(root)
    try:
        there = repo.fetch(root, on)
    except repo.Missing as error:
        ended(asked, "nothing")
        return stop(step, [(str(error), f"{NO_BRANCH}. {SAY}")])
    base = plan.read(repo.At(root, main))
    was, module = base.slice(asked), base.named.get(one.module)
    nothing = f"There is nothing here to park. {SAY}"
    if not was or was.state != "todo" or module.state == "parked":
        ended(asked, "nothing")
        return stop(step, [(
            f"the docs on main have no slice {asked}" if not was else
            f"{asked} {not_todo(was)}, as main has it" if was.state != "todo"
            else f"the module `{one.module}` is parked already, as main "
            "has it", nothing)])
    behind = repo.lacks(root, "HEAD", f"origin/{on}")
    if behind:
        return stop(step, [(
            f"GitHub's branch {on} has {behind} "
            f"commit{'s' * (behind > 1)} that this checkout lacks",
            f"Take in what was pushed there, with `git merge origin/{on}`, "
            "and run it again")])
    pull = next(iter(pulls.of(name, on, "open")), None)
    if not pull:
        ended(asked, "nothing")
        return stop(step, [(
            f"no pull request is open for the branch {on}",
            "The run's keeper opens a slice's pull request before its "
            f"helper starts. Do not open one yourself. {SAY}")])
    about = {"slice": asked, "branch": on, "module": one.module,
             "question": question, "pr": pull["number"], "url": pull["url"]}
    title = plan.clean(f"{one.module} {one.id}: {one.title}")
    block = questions.block(question, answers, undo[0])
    try:
        figures = figured(root, one, None, record())[0]
    except Exception:       # The parking counts, whatever the figures do.
        figures = None
    mine = now.named[one.module]
    if mine.state == "parked":
        # This branch holds a parking already: a `park` cut short goes
        # on from it, and nothing else is added to it.
        if question not in mine.questions() \
                or repo.git(root, "status", "--porcelain").strip():
            ended(asked, "parked", repo.sha(root, "HEAD"))
            return stop(step, [(
                f"this branch parks `{one.module}` already, behind the "
                "question \"" + plan.clean("; ".join(mine.questions()))
                + "\"", "One question parks a slice, and nothing is added "
                f"to its branch after it. {SAY}")])
        commit = repo.sha(root, "HEAD")
    else:
        if question in [each["title"] for each in questions.asked(
                module.body)]:
            return stop(step, [(
                f"{module.file} has a question of that name already",
                "Word the question so that it is told apart from those the "
                "doc holds, and run it again")])
        head, _ = repo.commit(root, KEPT.format(slice=asked, by="park"))
        with repo.aside(root, main) as folder:
            path = folder / module.file
            text = questions.added(finish.field(path.read_bytes().decode(
                "utf-8", "surrogateescape"), "state", "parked"), block)
            if text is None:
                return stop(step, [(
                    f"{module.file} has no section Open questions to write "
                    "the question into", "A module doc has one. Run "
                    "`tools/nisse/nisse blocked` and say that this one "
                    "does not")])
            path.write_bytes(text.encode("utf-8", "surrogateescape"))
            (folder / INDEX).write_bytes(plan.index(folder).encode("utf-8"))
            report, code = docs_check.report(
                docs_check.check(folder, index=plan.index), most=20)
            tree = "" if code else repo.tree(folder)
        if code:
            return 1, report + [
                "park: stopped at the docs, as the parking would leave "
                "them. Nothing was pushed. Word the question so that the "
                "docs check passes, and run it again."], dict(
                about, failed="docs")
        commit = repo.made(
            root, tree, [head] + [main] * bool(repo.lacks(root, head, main)),
            PARKING.format(title=title))
        repo.forward(root, commit)
    kept = repo.parents(root, commit)[0]
    try:
        work = bool(repo.changed(root, kept)[1])
    except repo.Failed:
        work = True
    pushed = commit != there
    if pushed:
        repo.push(root, on)
    about.update(commit=commit, pushed=pushed, kept=kept if work else "")
    lines = [f"  Your work in hand is kept in the branch's history, as "
             f"{kept[:7]}. None of it is in what lands."] * work
    seen = runs.Issues(name, known(name))
    issue = seen.open()[0]
    if not issue:
        ended(asked, "parked", commit)
        rule = (f"{commit[:7]} is pushed to pull request {pull['number']}, "
                f"and parks `{one.module}`, and no run is open, so there is "
                "no log to write it to and no keeper to land it")
        fix = f"The parking is kept on its branch. {SAY}"
        return 2, [f"{step}: {rule}.", *lines, f"  Fix: {fix}."], dict(
            about, logged=False, stopped=rule, fix=fix)
    # The entry is written last: it tells the keeper that the push is
    # finished, and a `park` cut short before it runs again.
    whole = pulls.read(name, pull["number"])[0] or pull
    pulls.describe(name, whole, finish.body(
        whole.get("body"), ASKED.format(module=one.module, asked=block),
        runs.SIGNED))
    logs = not decide.names(last_word(seen.entries(issue["number"]), asked),
                            commit)
    if logs:
        runs.write(name, issue["number"], {
            "event": "parked", "slice": asked, "pr": pull["number"],
            "commit": commit, "question": question,
            **({"kept": kept} if work else {}),
            **({"figures": figures} if figures else {})})
    ended(asked, "parked", commit)
    return 0, [
        f"park: `{one.module}` is parked behind your question, as "
        f"{commit[:7]}, in pull request {pull['number']}, and "
        + ("logged" if logs else "was logged before") + " in the run's "
        f"issue {issue['number']}. {pull['url']}", *lines, f"  {END}."], dict(
        about, logged=logs)


def blocked(root, args):
    """Tell the run that a helper's task or its environment is broken,
    with the work in hand kept on the slice's branch."""
    step = "nisse blocked"
    what = questions.one_line(" ".join(args))[:SAID]
    if not what:
        return stop(step, [("it was not told what is broken", BLOCKED)])
    on, asked, _, one, stopped = helping(step, root, "reports on")
    name = github.repository(root)
    if stopped:
        return stopped
    if not name:
        return stop(step, NO_ORIGIN, 3)
    try:
        figures = figured(root, one, None, record())[0]
    except Exception:       # The report counts, whatever the figures do.
        figures = None
    # A broken environment may not take a commit or a push: the report
    # is what counts.
    try:
        head, _ = repo.commit(root, KEPT.format(slice=asked, by="blocked"))
        uncommitted = False
    except repo.Failed:
        head, uncommitted = repo.sha(root, "HEAD"), True
    try:
        there = repo.fetch(root, on)
        if there != head and not repo.lacks(root, "HEAD", f"origin/{on}"):
            repo.push(root, on)
            there = head
    except repo.Failed:
        there = ""
    kept = ("Your work in hand could not be committed, and stays in this "
            "checkout as it is. What was committed before is " if uncommitted
            else "Your work in hand is ") + (
        f"on the slice's branch on GitHub, as {head[:7]}" if there == head
        else f"committed in this checkout, as {head[:7]}, and could not be "
        "pushed") + "."
    spent = finish.counted(scratch(), asked, "", False)
    ended(asked, "blocked", head)
    about = {"slice": asked, "branch": on, "what": what, "commit": head,
             "pushed": there == head, "step": spent}
    seen = runs.Issues(name, known(name))
    issue = seen.open()[0]
    if not issue:
        rule = "no run is open, so there is no log to write it to"
        fix = f"{kept} {SAY}"
        return 2, [f"{step}: {rule}.", f"  Fix: {fix}."], dict(
            about, logged=False, stopped=rule, fix=fix)
    pull = next(iter(pulls.of(name, on, "open")), None)
    entry = {"event": "blocked", "slice": asked,
             **({"pr": pull["number"]} if pull else {}), "what": what,
             "commit": head, **({"step": THE[spent]} if spent else {})}
    # Run again, it writes nothing more: the figures grow as it is run.
    logs = entry != {name: value for name, value in runs.bare(last_word(
        seen.entries(issue["number"]), asked)).items() if name != "figures"}
    entry.update({"figures": figures} if figures else {})
    if logs:
        runs.write(name, issue["number"], entry)
    return 0, [
        "blocked: the run " + ("is told" if logs else "was told before")
        + f", in its issue {issue['number']}: {what}", f"  {kept}",
        f"  {END}."], dict(about, logged=logs,
                           **({"pr": pull["number"]} if pull else {}))


# nisse answer

ANSWERS = repo.BRANCHES + "answers"     # The branch the answers wait on.
ANSWER = ("Run it as `tools/nisse/nisse answer <module> \"<the question>\" "
          "<choice>`: the question, or a choice taken for review, by its "
          "words in the module's doc, and the choice as the number of the "
          "answer the owner tapped, from 1, or the owner's own words in "
          "quotes. `tools/nisse/nisse answer` alone lists what waits on the "
          "owner")
PROCESS = ("Run it as `tools/nisse/nisse answer --process \"<the "
           "proposal>\"`, with words of one of the changes the analyst "
           "proposed at the close of the last run, once the owner has said "
           "yes to it")
WRITTEN = ("The owner's answer for {module}\n\n{question}\n{answer}\n\n"
           "Written with `tools/nisse/nisse answer`.")
ANSWERED = ("The owner's answers to open questions",
            "The owner's answers to open questions of the module docs, to "
            "choices taken for review, and to the analyst's proposals, each "
            "written with `tools/nisse/nisse answer`, with the owner "
            "present. It lands between runs, with `tools/nisse/nisse land "
            "<this pull request's number> --setup`.")
# What the answers' branch may change.
ANSWERABLE = re.compile(r"docs/INDEX\.md|docs/QUEUE\.md|docs/modules/[^/]+\.md")


def kept_to_docs(branch):
    """True for a branch that only `nisse answer` or `nisse run close`
    writes, which lands with `--setup` and no one present."""
    return branch == ANSWERS or bool(re.fullmatch(
        re.escape(repo.BRANCHES) + r"close-[0-9]+", branch))


def strange(root, head):
    """What a branch of `kept_to_docs` changes besides module docs,
    the index and the queue, listed, or nothing."""
    try:
        return land.listed([path for path in repo.changed(root, head)[1]
                            if not ANSWERABLE.fullmatch(path)])
    except repo.Unrelated:
        return "what it holds, with none of main's history"


def today():
    now = datetime.now(timezone.utc)
    return f"{now.day} {now:%B} {now.year}"


def answering(root, step, name):
    """Where an answer is written: on the answers' branch where it
    holds answers that wait to land, or else on main. With it, whether
    answers wait; or, in their place, the lines that stop it."""
    main, there = repo.fetch(root), repo.remote(root, ANSWERS)
    if there:
        repo.fetch(root, ANSWERS)
    # Answers that wait to land are built on. Once they have landed,
    # the next start from main.
    waiting = bool(there) and repo.lacks(root, main, there) > 0
    if waiting and not any(pulls.of(name, ANSWERS, "open")):
        return None, False, stop(step, [(
            f"the branch {ANSWERS} holds answers that main lacks, and no "
            "open pull request carries them", "The owner closed that pull "
            "request without merging. Ask the owner: open it again on "
            f"github.com, or delete the branch {ANSWERS} there to start "
            "again from main. Then run this again")])
    if waiting:
        more = strange(root, there)
        if more:
            return None, False, stop(step, [(
                f"the branch {ANSWERS} changes {more}, and `nisse answer` "
                "writes only module docs, the index and the queue",
                "Do not land it: something else wrote there. Put it to the "
                f"owner, who deletes the branch {ANSWERS} on github.com to "
                "start again from main")])
    return (there if waiting else main), waiting, None


def between_runs(step, name):
    """The lines that stop an answer while a run is open, or nothing."""
    going = runs.Issues(name, known(name)).open()[0]
    return stop(step, [(
        f"a run is open, in issue {going['number']}, and an answer is "
        "written between runs", "What `answer` writes lands with "
        "`tools/nisse/nisse land --setup`, which lands nothing while a "
        "run is open. The run's keeper closes the run first")]) \
        if going else None


def waits(name, lines, about, written, waiting):
    """An answer's last lines, and its pull request: opened once, with
    every answer since the last landing."""
    if not written and not waiting:
        return 0, lines + ["  It is in the docs on main already."], dict(
            about, pr=None)
    pull = next(iter(pulls.of(name, ANSWERS, "open")), None)
    opened = not pull
    if opened:
        try:
            pull = pulls.create(name, ANSWERS, ANSWERED[0],
                                ANSWERED[1] + runs.SIGNED)
        except github.Refused as error:     # Opened in the meantime.
            pull = next(iter(pulls.of(name, ANSWERS, "open")), None)
            if error.status != 422 or not pull:
                raise
            opened = False
    return 0, lines + [
        f"  It waits in pull request {pull['number']}, on the branch "
        f"{ANSWERS}, with any other answer given since the last landing. "
        f"Land it with `tools/nisse/nisse land {pull['number']} --setup` "
        f"once its checks are green. {pull['url']}"], dict(
        about, pr=pull["number"], url=pull["url"], opened=opened)


def checked_in(root, folder, base, message):
    """Commit what an answer wrote in its own tree onto the answers'
    branch, once the docs check passes it. The commit, or the lines
    that stop it."""
    (folder / INDEX).write_bytes(plan.index(folder).encode("utf-8"))
    report, code = docs_check.report(
        docs_check.check(folder, index=plan.index), most=20)
    if code:
        return None, (1, report + [
            "answer: stopped at the docs, as the answer would leave them. "
            "Nothing was written."])
    commit = repo.made(root, repo.tree(folder), [base], message)
    repo.send(root, commit, ANSWERS)
    return commit, None


def waiting_answers(root):
    """What waits on the owner's answer: each open question of the
    module docs, those that block a build first, and each choice taken
    for the owner's review."""
    step = "nisse answer"
    name = github.repository(root)
    if not name:
        return stop(step, NO_ORIGIN, 3)
    base, _, stopped = answering(root, step, name)
    if stopped:
        return stopped
    now, asked, chosen = plan.read(repo.At(root, base)), [], []
    for module in now.modules:
        text = repo.At(root, base).text(module.file) or ""
        asked += [dict({"module": module.name}, **one)
                  for one in questions.waiting(text)]
        chosen += [{"module": module.name, "choice": one["choice"],
                    "why": one["why"], "considered": one["considered"]}
                   for one in questions.taken(text) if not one["answered"]]
    asked.sort(key=lambda one: not one["blocks"])
    lines = [f"answer: {len(asked)} question{'s' * (len(asked) != 1)} and "
             f"{len(chosen)} choice{'s' * (len(chosen) != 1)} taken for "
             "review wait on the owner" + ("." if asked or chosen else
                                           ": nothing waits.")]
    lines += [f"  `{one['module']}`: {one['question']}"
              + " It blocks the build." * one["blocks"] for one in asked]
    lines += [f"  `{one['module']}`, taken for review: {one['choice']}"
              for one in chosen]
    return 0, lines, {"questions": asked, "choices": chosen}


def answer_process(root, args):
    """Keep the owner's yes to one of the changes to the process that
    the analyst proposed at the close of the last run: a line under
    Ideas and discoveries in the queue, until adapt makes the change."""
    step = "nisse answer"
    words = questions.one_line(" ".join(args))
    if not words:
        return stop(step, [("it was not told which proposal the owner said "
                            "yes to", PROCESS)])
    name = github.repository(root)
    if not name:
        return stop(step, NO_ORIGIN, 3)
    stopped = between_runs(step, name)
    if stopped:
        return stopped
    seen = runs.Issues(name, known(name))
    last = next(iter(seen.closed()), None)
    closing = next((one for one in reversed(
        seen.entries(last["number"]) if last else [])
        if one["event"] == "closed"), {})
    offered = runs.proposals(closing)["ask"]
    found = [one for one in offered if one.casefold() == words.casefold()] \
        or [one for one in offered if words.casefold() in one.casefold()]
    if len(found) != 1:
        return stop(step, [(
            (f"the last run, issue {last['number']}, has " if last else
             "no run has closed here, so there is ")
            + ("more than one proposal" if found else "no proposal")
            + f" \"{words[:60]}\"", "Give the proposal by its words. "
            + ("The analyst's proposals for the owner were: " + "; ".join(
                f"\"{one}\"" for one in offered) if offered else
               "The last run's analyst proposed no change to the process")
            + ". " + PROCESS)])
    proposal, number = found[0], last["number"]
    base, waiting, stopped = answering(root, step, name)
    if stopped:
        return stopped
    about = {"proposal": proposal, "run": number}
    text = repo.At(root, base).text(plan.QUEUE) or "# Queue\n"
    before = any(line.startswith(f"{proposal.rstrip('.')}. "
                                 f"{questions.proposed(number)}")
                 for line in plan.items(text, "Ideas and discoveries"))
    commit = base
    if not before:
        line = questions.accepted(proposal, number, today())
        with repo.aside(root, base) as folder:
            (folder / plan.QUEUE).write_bytes(finish.queued(
                text, line, "Ideas and discoveries").encode(
                "utf-8", "surrogateescape"))
            commit, stopped = checked_in(root, folder, base, (
                f"The owner's yes to the analyst's proposal\n\n{line}\n\n"
                "Written with `tools/nisse/nisse answer`."))
        if stopped:
            return stopped[0], stopped[1], dict(about, failed="docs")
    about.update(written=not before, commit=commit)
    return waits(name, ["answer: " + (
        "the owner's yes was written before" if before else
        "the owner's yes is written") + f" in {plan.QUEUE}, under Ideas and "
        f"discoveries: {proposal}"], about, not before, waiting)


def answer_(root, args):
    """Write the owner's answer under an open question of a module doc,
    and take the module on when no question blocks its build any more;
    or into the row of a choice taken for review. Given nothing, list
    what waits on the owner. It works on a branch of its own, and
    touches nothing in the checkout."""
    step = "nisse answer"
    if not args:
        return waiting_answers(root)
    if args[0] == "--process":
        return answer_process(root, args[1:])
    given = [questions.one_line(arg) for arg in args]
    if len(given) != 3 or not all(given):
        return stop(step, [("it was not told the module, the question and "
                            "the owner's choice, and those only", ANSWER)])
    wanted, title, choice = given
    name = github.repository(root)
    if not name:
        return stop(step, NO_ORIGIN, 3)
    stopped = between_runs(step, name)
    if stopped:
        return stopped
    base, waiting, stopped = answering(root, step, name)
    if stopped:
        return stopped
    module = plan.read(repo.At(root, base)).named.get(wanted)
    if not module:
        return stop(step, [(
            f"`{wanted}` is no module of this project", "Name the module "
            "by its doc, as `history`. `tools/nisse/nisse answer` lists what "
            "waits on the owner")])
    about = {"module": wanted, "file": module.file}
    with repo.aside(root, base) as folder:
        path = folder / module.file
        text = path.read_bytes().decode("utf-8", "surrogateescape")
        held = questions.asked(text)
        found = questions.named(held, title)
        rows = questions.taken(text)
        both = questions.reviewing(rows, title)
        if found and both:
            return stop(step, [(
                f"\"{title}\" is in a question of {module.file} and in a "
                "choice taken for review there", "Give more of its words, "
                "so that they stand for the one meant and not the other")])
        if not found and len(both) == 1:
            return review(root, folder, base, waiting, name, module, text,
                          both[0], choice)
        if len(found) != 1:
            many = found or both
            return stop(step, [(
                f"{module.file} has " + ("more than one question" if found
                                         else "more than one choice taken "
                                         "for review" if many else
                                         "no question and no choice taken "
                                         "for review") + f" \"{title}\"",
                "Give the question by its heading, or the choice by its "
                "words. " + (
                    "Its questions are: " + "; ".join(
                        f"\"{one['title']}\"" for one in held)
                    if held else "That doc has no question")
                + (". Its choices taken for review are: " + "; ".join(
                    f"\"{one['choice']}\"" for one in rows) if rows else ""))])
        question = found[0]
        answer, wrong = questions.chosen(question["rest"], choice)
        if wrong:
            return stop(step, [(wrong, ANSWER)])
        accounts = questions.accounts(question["title"], module.connectors)
        said = questions.YES_NO.match(answer)
        if accounts and not said:
            return stop(step, [(
                f"the question asks for {land.accounts(accounts)}, and the "
                f"answer `{answer}` does not begin with Yes or No",
                "Give the owner's yes or no first, as `Yes` or `\"No, not "
                "yet\"`. A No takes the account out of the module's "
                "`connectors`")])
        about.update(question=question["title"], answer=answer)
        before = questions.decided(question["rest"])
        if before and not before.startswith(f"{answer}, by "):
            return stop(step, [(
                f"that question is decided already: Decided: {before}",
                "An answer is written once. To change one, the owner says "
                "so, and the line in the module's doc is edited with the "
                "owner present")])
        state, dropped, commit = module.state, [], base
        if not before:
            text = questions.answered(text, question, answer, today())
            after = plan.Module(module.name, module.file, *plan.parse(text))
            # Approved on the answer it is given, never on a `Decided:`
            # line it finds.
            if questions.blocks(question["rest"]) and not after.blocking():
                state = {"designed": "approved",
                         "parked": questions.unparked(after)}.get(state, state)
            if said and said[1].lower() == "no":
                dropped = accounts
            left = [one for one in module.connectors if one not in dropped]
            if dropped:
                text = finish.field(text, "connectors",
                                    "[" + ", ".join(left) + "]")
            if state != module.state:
                text = finish.field(text, "state", state)
            if state in docs_check.APPROVED and (
                    module.state == "designed"
                    or not finish.DATED.fullmatch(module.approved)):
                text = finish.field(
                    text, "approved",
                    datetime.now(timezone.utc).strftime("%Y-%m-%d"))
            after = plan.Module(module.name, module.file, *plan.parse(text))
            if after.state != state or after.connectors != left:
                return stop(step, [(
                    f"the front matter of {module.file} is not written so "
                    "that its `state` and its `connectors` can be set, each "
                    "on a line of its own", "Write `connectors` on one "
                    "line, as `connectors: [gmail]`, with the owner "
                    "present, and run it again")])
            path.write_bytes(text.encode("utf-8", "surrogateescape"))
            commit, stopped = checked_in(root, folder, base, WRITTEN.format(
                module=wanted, question=question["title"],
                answer=questions.decided(questions.named(questions.asked(
                    text), question["title"])[0]["rest"])))
            if stopped:
                return stopped[0], stopped[1], dict(about, failed="docs")
    about.update(state=state, written=not before, commit=commit,
                 connectors_removed=dropped)
    lines = ["answer: " + ("written" if not before else "it was written "
                            "before") + f" under \"{question['title']}\" in "
             f"{module.file}: {answer}."]
    if state != module.state:
        lines.append(f"  `{wanted}` goes from `{module.state}` to `{state}`.")
    elif not before and state in ("designed", "parked"):
        lines.append(f"  `{wanted}` stays `{state}`: " + (
            "a question still blocks its build."
            if after.blocking() else "this question did not block its "
            "build."))
    if dropped:
        lines.append(f"  Taken out of its `connectors`: "
                     f"{docs_check.listed(dropped)}.")
    return waits(name, lines, about, not before, waiting)


def review(root, folder, base, waiting, name, module, text, row, choice):
    """Write the owner's word on a choice taken for review into its row:
    kept, or to be changed. A change leaves a defect line in the queue,
    for a fix to put right."""
    step = "nisse answer"
    kept, answer, wrong = questions.review_answer(row, choice)
    if wrong:
        return stop(step, [(wrong, ANSWER)])
    said = "kept" if kept else "to be changed"
    about = {"module": module.name, "file": module.file,
             "choice": row["choice"], "kept": kept, "answer": answer}
    if row["answered"] and row["answered"] != said:
        return stop(step, [(
            f"that choice is answered already: {row['answered']}",
            "An answer is written once. To change one, the owner says so, "
            "and the row in the module's doc is edited with the owner "
            "present")])
    commit, before = base, bool(row["answered"])
    line = "" if kept else questions.to_change(module.name, row, answer)
    if not before:
        (folder / module.file).write_bytes(questions.reviewed(
            text, row, kept, today()).encode("utf-8", "surrogateescape"))
        if line:
            queue = folder / plan.QUEUE
            held = queue.read_bytes().decode("utf-8", "surrogateescape") \
                if queue.is_file() else "# Queue\n"
            queue.write_bytes(finish.queued(held, line).encode(
                "utf-8", "surrogateescape"))
        commit, stopped = checked_in(root, folder, base, (
            f"The owner's answer for {module.name}\n\n{row['choice']}\n"
            + ("Kept." if kept else f"To be changed: {answer}") + "\n\n"
            "Written with `tools/nisse/nisse answer`."))
        if stopped:
            return stopped[0], stopped[1], dict(about, failed="docs")
    about.update(written=not before, commit=commit, queued=line)
    return waits(name, ["answer: " + (
        "written" if not before else "it was written before")
        + f" in the row of a choice taken for review in {module.file}: "
        + ("kept." if kept else f"to be changed, to: {answer}.")] + (
        [f"  The change waits in {plan.QUEUE}, as a defect line for a fix: "
         f"{line}"] if line else []), about, not before, waiting)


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
    "run take": (run_take, "hands the open run to another keeper, on the "
                 "owner's word. Takes `--me <session>`"),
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
               "the docs, measures it, and commits and pushes it to its pull "
               "request. Takes `--why \"<five lines>\"` where it asks why"),
    "measure": (measure_, "the figures of a helper's work so far, from its "
                "own record. Takes `--record <path>` where a hook names it"),
    "report": (report_, "what a run cost, added up from its log: the open "
               "run, or the last. Takes `--run <issue>`, or `--all` for "
               "every run"),
    "land": (land_, "proves a pull request safe to merge and merges it, "
             "for the keeper. Takes its number and `--me <session>`, or "
             "`--setup` between runs"),
    "park": (park, "parks a helper's slice behind a question for the "
             "owner. Takes the question, two to four answers and "
             "`undo=<yes|no>`"),
    "blocked": (blocked, "tells the run that a helper's task or "
                "environment is broken. Takes what is broken, in quotes"),
    "answer": (answer_, "writes the owner's answer to an open question, "
               "or to a choice taken for review, into a module doc, between "
               "runs. Takes the module, the question and the choice; or "
               "`--process` and a proposal of the analyst's the owner said "
               "yes to. Given nothing, lists what waits on the owner"),
    "done-checks": (done_checks, "runs the done-check of every module "
                    "whose files the branch changed. For CI"),
}
# These take arguments.
TAKES = ("run open", "run close", "run take", "log", "next", "open", "begin",
         "finish", "measure", "report", "land", "park", "blocked", "answer")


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
