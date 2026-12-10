"""What the keeper does next: one action, from what the run's log,
the docs on main and the slice's pull request say.

The same state always gives the same action, and nothing is changed
here: where the log must say what was decided, the keeper writes it.
"""

import math
import re
from datetime import datetime, timedelta, timezone

import docs_check
import plan
import pulls
import repo

HELPERS = ["none", "working", "idle", "stuck", "failed", "limit"]
# Minutes from now to the wake a `wait` gives.
CHECK_IN = 50       # Under a working helper: the keeper's check-in.
CHECKS = 10         # While a pull request's checks run.
UNCHECKED = 20      # A finished push with no check by then closes the run.
LISTED = 5          # A pull request just opened is listed by then.
TURN = 5            # While a helper with no slice ends its turn.
LIFTED = 5          # A wake at a usage limit comes this long after it
                    # lifts, so that it falls outside it (S8's fallback).
# A slice gets its first helper's try and this many more in a run,
# whether it is sent back or taken up by a fresh helper. Then it is
# deferred.
TRIES = 2
PASSED = pulls.PASSED
GONE = {"none": "is gone", "idle": "has stopped", "stuck": "is stuck",
        "failed": "has failed", "working": "is working",
        "limit": "was cut off by a usage limit that has lifted"}
# The helper's own last word on its slice is the newest of these.
WORDS = ("pr", "parked", "blocked")

# A helper's first message, which the keeper passes on unchanged. Only
# a session's first message counts as the owner's word, so it states
# the goal and gives every leave the helper needs.
MESSAGE = """\
You are {title}, a helper of the nisse on {project}. You have one \
task: the slice {slice}, "{what}" ({kind}), of the module {module}.

The goal: land that slice. Do its work on its own branch, {branch}, \
and push it to that branch's pull request, which is open already. You \
have leave to commit on that branch and to push it.

Start with `tools/nisse/nisse begin {slice}`. It puts you on the \
branch and gives the details of the slice. When the work is done, run \
`tools/nisse/nisse finish`: it checks the work, commits it and pushes \
it to the pull request. Then end your turn. Send no message to the \
keeper or to any other session, and do not wait for the checks or the \
merge: the keeper of this run sees the pull request's checks by itself.

Leave given in advance: the keeper may tell you later that the pull \
request's checks failed, that it conflicts with main, or that it breaks \
a rule a slice keeps. Then fix the cause and run `tools/nisse/nisse \
finish` again. That needs no further go-ahead from anyone.

{again}{accounts}"""
# Added for a helper that takes a slice up after another.
AGAIN = ("An earlier helper began this slice and stopped before it was "
         "done. What it pushed is on the branch, and `begin` says how much. "
         "Read that work before you build, and go on from it.{}\n\n")
# What the keeper sends a helper whose work cannot land as it is.
BACK = ("From the keeper of this run, about your slice {slice}: {what} Fix "
        "the cause on the slice's branch and run `tools/nisse/nisse finish` "
        "again. Then end your turn, as before. Your first message gave "
        "leave for this in advance.")
CONFLICTS = ("pull request {} conflicts with main, which has moved on. Take "
             "main in with `git fetch origin main` and `git merge "
             "origin/main`, and settle what conflicts.")
NO_ACCOUNT = ("Use none of the owner's connected accounts (connectors) in "
              "this session.")
ACCOUNTS = ("The module's design names these connected accounts "
            "(connectors) of the owner's, and you may use them for this "
            "slice: {}. Use no other.")


def moment(text):
    """A time as GitHub or the keeper gives it: ISO 8601, or seconds
    since 1970. None when it is neither."""
    text = plan.word(text).strip()
    try:
        if re.fullmatch(r"[0-9]{9,14}", text):     # Seconds, or thousandths.
            return datetime.fromtimestamp(
                int(text) / (1000 if len(text) > 11 else 1), timezone.utc)
        # Parts of a second are dropped: older Pythons read few forms.
        found = datetime.fromisoformat(re.sub(
            r"[zZ]$", "+00:00", re.sub(r"(:\d\d)[.,]\d+", r"\1", text)))
    except (ValueError, OverflowError, OSError):
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def stamp(when):
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plain(text):
    """Words fit for one line of a log and for a shell's quotes."""
    return re.sub(r"[`\"$\\]", "", plan.clean(text)).strip()


def names(entry, commit):
    """True when an entry names a commit, whole or by its start."""
    said = plan.word(entry.get("commit"))
    return len(said) >= 7 and commit.startswith(said)


def flight(project, entries):
    """The slice in flight: its name, the slice as the docs on main
    have it, and its entries since it took off. It is the newest that
    the log says was started, or pushed by `finish`, and that has
    landed neither in the log nor in the docs on main. A slice that
    was deferred is in flight no longer, and nor is one whose parking
    `land` has merged. Docs that no longer name it do not end its
    flight: they close the run."""
    since = {}
    for at, entry in enumerate(entries):
        name = entry.get("slice")
        if not isinstance(name, str):
            continue
        if entry["event"] in ("landed", "deferred") or (
                entry["event"] == "parked" and entry.get("merge")):
            since.pop(name, None)
        elif entry["event"] in ("started", "pr", "recovered"):
            since.setdefault(name, at)
    for name in sorted(since, key=since.get, reverse=True):
        one = project.slice(name)
        if not one or one.state != "landed":
            return name, one, [entry for entry in entries[since[name]:]
                               if entry.get("slice") == name]
    return "", None, []


def landed(project, entries):
    """The slices that landed in this run, in their order: those the
    log says landed, and those it says took off that the docs on main
    say have landed."""
    found = []
    for entry in entries:
        one = project.slice(entry.get("slice"))
        if one and plan.slug(one) not in found and (
                entry["event"] == "landed" or one.state == "landed"
                and entry["event"] in ("started", "pr")):
            found.append(plan.slug(one))
    return found


def set_aside(project, entries):
    """The plan with every slice that this run deferred marked so. The
    docs on main say it only once the run has closed, and until then
    the slice's module holds back what depends on it all the same."""
    names = {entry.get("slice") for entry in entries
             if entry["event"] == "deferred"
             and isinstance(entry.get("slice"), str)}
    found = [one for one in map(project.slice, names)
             if one and one.state == "todo"]
    if not found:
        return project
    return plan.Plan([module.deferring(found) for module in project.modules],
                     project.name, project.defects)


def choose(project, settings, entries):
    """The slice to start now. With none: why the run closes, and what
    holds each module that waits.

    Building comes before designing. Once the run's count of modules
    is built, or its phase where the run stops there, only the designs
    one phase ahead are left to write.
    """
    # A fix or a look builds no module, and starts no phase.
    here = [one for one in map(project.slice, landed(project, entries))
            if not plan.virtual(one)]
    built = {one.module for one in here
             if project.named[one.module].state == "built"}
    began = min([one.phase for one in here]
                + [project.phase] * (project.phase is not None), default=None)
    full = len(built) >= settings["modules"]
    ended = settings["stop_at_phase_end"] and began is not None and (
        project.phase is None or project.phase > began)
    held = []
    # The defects the owner took into the run come first, whatever the
    # run has built. One the run deferred is left for the next.
    left = {entry.get("slice") for entry in entries
            if entry["event"] == "deferred"}
    for one, why in project.fixes(settings["queue"]):
        if plan.slug(one) in left:
            continue
        if one.module in settings["leave_alone"]:
            why = "this run leaves it alone"
        if why or "fix" not in settings["may_do"]:
            held.append({"module": one.module, "why": why or (
                "a fix of it waits, and this run may not do fix slices")})
        else:
            return one, "", []
    for one in project.ready:
        if plan.virtual(one) and plan.slug(one) in left:
            held.append({"module": one.module, "why": "this run deferred "
                         "the look over its design"})
            continue
        if one.module in settings["leave_alone"]:
            held.append({"module": one.module,
                         "why": "this run leaves it alone"})
        elif one.kind not in settings["may_do"]:
            held.append({"module": one.module, "why": "its next slice is a "
                         f"{one.kind} slice, which this run may not do"})
        elif not (full or ended) or (one.kind == "design"
                                     and one.phase <= began + 1):
            return one, "", []
    if full:
        count = settings["modules"]
        return None, (f"the {count} modules for this run are built"
                      if count > 1 else
                      "the 1 module for this run is built"), []
    if ended:
        return None, f"the phase has ended: phase {began} is built", []
    if project.phase is None:
        return None, ("every slice has landed" if project.modules else
                      "the project has no module doc"), []
    held = [{"module": name, "why": plain(why)}
            for name, why in project.waiting.items()] + held
    said = "; ".join(f"{one['module']}: {one['why']}" for one in held[:3])
    more = f"; and {len(held) - 3} more" if len(held) > 3 else ""
    return None, "nothing is ready" + (f": {said}{more}" if said else ""), \
        held


def message(project, title, one, again=None):
    """The first message of the helper of a slice. A module's accounts
    are leave only once its design is approved: until then the owner
    has not been asked (D33). `again` is given for a helper that takes
    the slice up after another: what is wrong with the work as it
    stands, or nothing."""
    module = project.named[one.module]
    accounts = module.connectors * (module.state in docs_check.APPROVED)
    return MESSAGE.format(
        title=title, project=plan.clean(project.name), slice=plan.slug(one),
        what=plan.clean(one.title), kind=one.kind, module=one.module,
        branch=repo.BRANCHES + plan.slug(one),
        again="" if again is None else AGAIN.format(
            f" As it stands, {plan.clean(again)}" if again else ""),
        accounts=ACCOUNTS.format(plan.clean(", ".join(accounts)))
        if accounts else NO_ACCOUNT)


def verdict(runs):
    """`green`, `red`, `running` or `none`, and the checks that failed.

    Green is every check ended and none failed, with one at least
    that passed. A commit with no check, or with nothing but skipped
    ones, has not been checked."""
    if any(run["status"] != "completed" for run in runs):
        return "running", []
    failed = [run["name"] for run in pulls.failed(runs)]
    if failed:
        return "red", failed
    passed = any(run["conclusion"] == "success" for run in runs)
    return "green" if passed else "none", []


class Wake:
    """One wake of the keeper: what it was told, what the log and the
    docs on main say, and what it can ask of GitHub."""

    def __init__(self, project, settings, entries, helper, reset, now,
                 github):
        self.project, self.settings, self.entries = project, settings, entries
        self.helper, self.reset, self.now = helper, reset, now
        self.github = github

    def wait(self, why, minutes=0, **more):
        """While usage is at a limit there is one wake, a few minutes
        after it lifts."""
        until = max(self.reset + timedelta(minutes=LIFTED) if self.reset
                    else self.now + timedelta(minutes=minutes),
                    self.now + timedelta(minutes=1))
        return {"action": "wait", "why": why, "wake": stamp(until),
                "minutes": math.ceil((until - self.now).total_seconds() / 60),
                **more}

    def close(self, reason, **more):
        return {"action": "close", "reason": plain(reason), **more}

    def action(self):
        stray = self.github.strays(
            next((plan.word(entry.get("main")) for entry in self.entries
                  if entry["event"] == "opened"), ""),
            {plan.word(entry.get("merge")) for entry in self.entries
             if entry["event"] in ("landed", "parked")})
        if stray:
            # The guard that stands in for spike S17 (D38).
            return self.close("main has changed by something that is no "
                              f"landing of this run: {stray}", stray=True)
        name, one, since = flight(self.project, self.entries)
        return self.aloft(name, one, since) if name else self.grounded()

    def left(self, entry, minutes):
        """The minutes left until `minutes` after an entry was written.
        None is left when the entry does not say when that was."""
        written = moment(entry.get("at"))
        return minutes - (self.now - written).total_seconds() / 60 \
            if written else 0

    def helper_of(self, since):
        """The session of the slice's newest helper, as the log names
        it, or nothing."""
        return next((plan.clean(entry["session"]).strip()
                     for entry in reversed(since)
                     if entry["event"] in ("started", "recovered")
                     and isinstance(entry.get("session"), str)), "")

    def stuck(self, since):
        """A helper that waits on a question nobody will answer is
        interrupted before anything else is done about its slice."""
        session = self.helper_of(since)
        return {"interrupt": session} if self.helper == "stuck" \
            and session else {}

    def defer(self, about, since, why):
        return {"action": "defer", **about, "why": plain(why),
                **self.stuck(since)}

    def again(self, one, about, since, why, wrong=""):
        """A slice whose helper will not finish it: a fresh helper
        takes it up from the pushed branch, until its tries are spent.
        `wrong` is what is wrong with the work as it stands."""
        name = about["slice"]
        tries = sum(entry["event"] in ("sent_back", "recovered")
                    for entry in since)
        if tries >= TRIES:
            return self.defer(about, since, f"{why}, and {name} has had "
                              f"its {TRIES} more tries")
        if self.reset:
            return self.wait("usage is at a limit", **about)
        title = self.title()
        return {"action": "recover", **about, "module": one.module,
                "kind": one.kind, "title": title, "model": self.model(one),
                "effort": self.settings["effort"], "why": plain(why),
                "message": message(self.project, title, one, wrong),
                **self.stuck(since)}

    def title(self):
        """A helper's title: each one a run starts has a number."""
        count = sum(entry["event"] in ("started", "recovered")
                    for entry in self.entries)
        return plan.clean(f"{self.project.name}-helper {count + 1}")

    def model(self, one):
        return self.settings["tidy_model" if one.kind == "garden"
                             else "model"]

    def aloft(self, name, one, since):
        """A slice is in flight: its helper's last word, its pull
        request and its helper's session decide."""
        name = plain(name)
        if not one or one.state != "todo":
            return self.close(
                f"the log says {name} is in flight, and the docs on main "
                + ("name no such slice" if not one else
                   "say it was deferred" if one.state == "deferred" else
                   "do not say it is still to build"), slice=name)
        word = next((entry for entry in reversed(since)
                     if entry["event"] in WORDS), {})
        if word.get("event") == "blocked":
            about = {"slice": name, **({"pr": word["pr"]} if type(
                word.get("pr")) is int else {})}
            what = plain(plan.word(word.get("what"))) or "it did not say what"
            step = plain(plan.word(word.get("step")))
            if step:
                return self.defer(about, since, f"finish gave up on {name} "
                                  f"at {step}: {what}")
            return self.close(f"the helper of {name} reports that the task "
                              f"or the environment is broken: {what}",
                              **about)
        pull = self.github.pull(name)
        if not pull:
            # GitHub's listing may not name one opened a moment ago.
            left = self.left(since[0], LISTED)
            if left > 0:
                return self.wait("GitHub does not list the pull request "
                                 f"of {name} yet", min(LISTED,
                                                       math.ceil(left)),
                                 slice=name)
            if self.helper == "working":
                return self.wait(f"the helper of {name} is working",
                                 CHECK_IN, slice=name)
            return self.again(one, {"slice": name}, since, f"{name} was "
                              "started and has no pull request")
        about = {"slice": name, "pr": pull["number"]}
        if pull["state"] != "open":
            return self.close(
                f"pull request {pull['number']} of {name} was "
                + ("merged before the slice was finished"
                   if pull["state"] == "merged" else
                   "closed without merging"), **about)
        commit = plan.word(word.get("commit"))
        logged = len(commit) >= 7 and pull["head"].startswith(commit)
        if word.get("event") == "parked" and not logged:
            return self.close(
                f"pull request {pull['number']} of {name} has a commit "
                "that was pushed after its module was parked", **about)
        if logged:
            return self.checked(pull, word, about, one, since)
        if self.helper == "working":
            return self.wait(f"the helper of {name} is working", CHECK_IN,
                             **about)
        if self.helper == "limit" and self.reset:
            return self.wait(f"the helper of {name} was cut off by a usage "
                             "limit", **about)
        return self.again(one, about, since, f"the helper of {name} "
                          f"{GONE[self.helper]} and left no finished push")

    def checked(self, pull, logged, about, one, since):
        """The head of the pull request is the commit its helper
        logged, with `finish` or with `park`: its checks decide, and
        then the rules `nisse land` keeps. Work that cannot land goes
        back to its helper. A parking that cannot land closes the run:
        its helper has ended, and nothing of the slice is in it."""
        number, name = pull["number"], about["slice"]
        parks = logged["event"] == "parked"
        checks = self.github.checks(pull)
        said, failed = verdict(checks["runs"])
        left = self.left(logged, UNCHECKED)
        if checks["conflicts"]:
            why = f"pull request {number} of {name} conflicts with main"
            wrong = lambda: CONFLICTS.format(number)        # noqa: E731
        elif said == "green":
            if checks["conflicts"] is None and left > 0:
                return self.wait("GitHub has not said yet whether pull "
                                 f"request {number} can be merged", 1,
                                 **about)
            refused = self.github.refused(pull, one, checks["runs"], parks)
            if not refused:
                return {"action": "land", **about, "commit": pull["head"],
                        **({"parks": one.module} if parks else {})}
            why = (f"pull request {number} of {name} is green and may not "
                   f"land: {refused[0]}")
            wrong = lambda: (                               # noqa: E731
                f"pull request {number} is green and may not land as it "
                "is: " + "; ".join(refused) + ".")
        elif said == "red":
            again = self.rerun(pull, logged, about, since, checks["runs"])
            if again:
                return again
            why = (f"pull request {number} of {name} failed its checks "
                   f"({', '.join(failed[:3])})")
            wrong = lambda: (                               # noqa: E731
                f"the checks of pull request {number} failed on the commit "
                f"{pull['head'][:7]}: " + "; ".join(self.github.failures(
                    pull, checks["runs"])) + ".")
        elif said == "running":
            return self.wait(f"the checks of pull request {number} are "
                             "running", CHECKS, **about)
        elif left <= 0:
            return self.close(
                f"pull request {number} of {name} went unchecked: no check "
                f"ran on its last commit in {UNCHECKED} minutes", **about)
        else:
            return self.wait(f"no check has started on pull request "
                             f"{number} yet", min(CHECKS, math.ceil(left)),
                             **about)
        if parks:
            return self.close(f"{why}, and it only parks {one.module}",
                              **about)
        return self.mend(pull, logged, about, one, since, why, wrong)

    def rerun(self, pull, logged, about, since, runs):
        """A red run on work that passed its checks where it was built
        is run again, once for a commit. Nothing when that is not to
        be done, or has been."""
        head = pull["head"]
        done = [entry for entry in since if entry["event"] == "rerun"
                and names(entry, head)]
        if done:
            # GitHub lists the new run in place of the old one within
            # seconds. Until it does, the failure seen is the old one.
            asked, left = moment(done[-1].get("at")), self.left(done[-1],
                                                                 CHECKS)
            ended = [moment(run.get("ended")) for run in pulls.failed(runs)]
            if asked and left > 0 and all(end and end <= asked
                                          for end in ended):
                return self.wait(f"the failed checks of pull request "
                                 f"{pull['number']} are being run again",
                                 min(CHECKS, math.ceil(left)), **about)
            return None
        again = [] if logged.get("main") else self.github.reruns(runs)
        return {"action": "rerun", **about, "commit": head,
                "rerun": again} if again else None

    def mend(self, pull, logged, about, one, since, why, wrong):
        """Work that cannot land as it is goes back to its helper,
        once for a commit. A helper that was told and has pushed
        nothing since is waited for while it works, and replaced once
        it has stopped."""
        name, head = about["slice"], pull["head"]
        after = since[next(at for at, entry in enumerate(since)
                           if entry is logged) + 1:]
        told = [entry for entry in after if entry["event"] == "recovered"
                or entry["event"] == "sent_back" and names(entry, head)]
        session = self.helper_of(since)
        if told and self.helper == "working":
            return self.wait(f"the helper of {name} is working", CHECK_IN,
                             **about)
        if self.helper == "limit" and self.reset:
            return self.wait(f"the helper of {name} was cut off by a usage "
                             "limit", **about)
        if told and self.helper in ("idle", "none") \
                and self.left(told[-1], TURN) > 0:
            return self.wait(f"the helper of {name} was told a moment ago",
                             min(TURN, math.ceil(self.left(told[-1], TURN))),
                             **about)
        if told or self.helper not in ("idle", "working") or not session:
            return self.again(one, about, since, f"{why}, and its helper "
                              f"{GONE[self.helper]}", wrong())
        if sum(entry["event"] in ("sent_back", "recovered")
               for entry in since) >= TRIES:
            return self.defer(about, since, f"{why}, and {name} has had "
                              f"its {TRIES} more tries")
        if self.reset:
            return self.wait("usage is at a limit", **about)
        return {"action": "send_back", **about, "commit": head,
                "session": session, "why": plain(why),
                "message": plan.clean(BACK.format(slice=name, what=wrong()))}

    def looked(self):
        """The analyst's look, where the last two slices that landed
        were both flagged since it last looked. Or nothing."""
        last = landed(self.project, self.entries)[-2:]
        flags = [[(at, entry) for at, entry in enumerate(self.entries)
                  if entry["event"] == "flagged"
                  and entry.get("slice") == each] for each in last]
        seen = max((at for at, entry in enumerate(self.entries)
                    if entry["event"] == "reviewed"), default=-1)
        if len(last) < 2 or not all(found and found[-1][0] > seen
                                    for found in flags):
            return None
        return {"action": "review", "slices": last, "flagged": [{
            "slice": name, "pr": found[-1][1].get("pr"),
            "over": plan.words(found[-1][1].get("over")),
            "why": plan.word(found[-1][1].get("why")),
            "figures": self.figured(name)}
            for name, found in zip(last, flags)],
            "why": f"two slices in a row were flagged: {' and '.join(last)}"}

    def figured(self, name):
        """What the newest `pr` entry of a slice says its work cost, or
        nothing."""
        return next((entry["figures"] for entry in reversed(self.entries)
                     if entry["event"] == "pr" and entry.get("slice") == name
                     and isinstance(entry.get("figures"), dict)), None)

    def grounded(self):
        """No slice is in flight: start the next one, or close."""
        entries = self.entries
        if self.helper == "working":
            return self.wait("a helper is still in its turn, and no slice "
                             "is in flight", TURN)
        said = next((entry for entry in reversed(entries)
                     if entry["event"] == "reviewed"), {})
        if said.get("answer") == "close":
            why = plain(plan.word(said.get("why")))
            return self.close("the analyst's look found that the run should "
                              "close" + (f": {why}" if why else ""))
        one, reason, held = choose(self.project, self.settings, entries)
        if not one:
            return self.close(reason, **({"held": held} if held else {}))
        name = plan.slug(one)
        told = [entry.get("slice") for entry in entries
                if entry["event"] == "landed"]
        # A look or a fix is due again once a later landing has marked
        # its module, or queued its line, anew.
        if name in (told[-1:] if plan.virtual(one) else told):
            return self.close(f"the log says {name} landed, and the docs "
                              "on main do not", slice=name)
        if self.reset:
            return self.wait("usage is at a limit")
        looked = self.looked()
        if looked:
            return looked
        title = self.title()
        return {"action": "start", "slice": name, "module": one.module,
                "kind": one.kind, "title": title, "model": self.model(one),
                "effort": self.settings["effort"],
                "message": message(self.project, title, one)}


def decide(project, settings, entries, helper, reset, now, github):
    """The keeper's one next action.

    `helper` is what the keeper sees of the helper's session, `reset`
    the time a usage limit lifts or None, and `github` answers `pull`
    for a slice's name, `checks` for its pull request, `refused` with
    the rules of `nisse land` that a green one does not keep,
    `failures` and `reruns` for checks that failed, and `strays` with
    what main holds that is no landing of the run. A `wait` always
    gives its wake time.
    """
    return Wake(set_aside(project, entries), settings, entries, helper,
                reset, now, github).action()
