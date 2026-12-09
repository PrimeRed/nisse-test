"""What the keeper does next: one action, from what the run's log,
the docs on main and the slice's pull request say.

The same state always gives the same action. This kit knows the plain
path: `start`, `land`, `wait` and `close`. Where a later kit answers
`send_back`, `rerun`, `recover` or `review`, this one closes the run
and says which of them it stood in for.
"""

import math
import re
from datetime import datetime, timedelta, timezone

import docs_check
import plan
import repo

HELPERS = ["none", "working", "idle", "stuck", "failed", "limit"]
# Minutes from now to the wake a `wait` gives.
CHECK_IN = 50       # Under a working helper: the keeper's check-in.
CHECKS = 10         # While a pull request's checks run.
UNCHECKED = 20      # A finished push with no check by then closes the run.
LISTED = 5          # A pull request just opened is in GitHub's listing by then.
TURN = 5            # While a helper with no slice ends its turn.
# The entries that only the path beyond the plain one writes or reads.
BEYOND = ["sent_back", "rerun", "recovered", "deferred", "parked", "blocked"]
NOT_YET = "is not built into this kit yet"
# A check that ended in one of these did not fail.
PASSED = ("success", "skipped", "neutral")
GONE = {"none": "is gone", "idle": "has stopped", "stuck": "is stuck",
        "failed": "has failed"}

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
request's checks failed, or that it conflicts with main. Then fix the \
cause and run `tools/nisse/nisse finish` again. That needs no further \
go-ahead from anyone.

{accounts}"""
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


def flight(project, entries):
    """The slice in flight: its name, the slice as the docs on main
    have it, and its entries since it took off. It is the newest that
    the log says was started, or pushed by `finish`, and that has
    landed neither in the log nor in the docs on main. Docs that no
    longer name it do not end its flight: they close the run."""
    since = {}
    for at, entry in enumerate(entries):
        name = entry.get("slice")
        if not isinstance(name, str):
            continue
        if entry["event"] == "landed":
            since.pop(name, None)
        elif entry["event"] in ("started", "pr"):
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


def choose(project, settings, entries):
    """The slice to start now. With none: why the run closes, and what
    holds each module that waits.

    Building comes before designing. Once the run's count of modules
    is built, or its phase where the run stops there, only the designs
    one phase ahead are left to write.
    """
    here = [project.slice(name) for name in landed(project, entries)]
    built = {one.module for one in here
             if project.named[one.module].state == "built"}
    began = min([one.phase for one in here]
                + [project.phase] * (project.phase is not None), default=None)
    full = len(built) >= settings["modules"]
    ended = settings["stop_at_phase_end"] and began is not None and (
        project.phase is None or project.phase > began)
    held = []
    for one in project.ready:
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


def message(project, title, one):
    """The first message of the helper of a slice. A module's accounts
    are leave only once its design is approved: until then the owner
    has not been asked (D33)."""
    module = project.named[one.module]
    accounts = module.connectors * (module.state in docs_check.APPROVED)
    return MESSAGE.format(
        title=title, project=plan.clean(project.name), slice=plan.slug(one),
        what=plan.clean(one.title), kind=one.kind, module=one.module,
        branch=repo.BRANCHES + plan.slug(one),
        accounts=ACCOUNTS.format(plan.clean(", ".join(accounts)))
        if accounts else NO_ACCOUNT)


def verdict(runs):
    """`green`, `red`, `running` or `none`, and the checks that failed.

    Green is every check ended and none failed, with one at least
    that passed. A commit with no check, or with nothing but skipped
    ones, has not been checked."""
    if any(run["status"] != "completed" for run in runs):
        return "running", []
    failed = [run["name"] for run in runs if run["conclusion"] not in PASSED]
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
        """While usage is at a limit there is one wake, when it lifts."""
        until = max(self.reset or self.now + timedelta(minutes=minutes),
                    self.now + timedelta(minutes=1))
        return {"action": "wait", "why": why, "wake": stamp(until),
                "minutes": math.ceil((until - self.now).total_seconds() / 60),
                **more}

    def close(self, reason, **more):
        return {"action": "close", "reason": plain(reason), **more}

    def action(self):
        name, one, since = flight(self.project, self.entries)
        return self.aloft(name, one, since) if name else self.grounded()

    def left(self, entry, minutes):
        """The minutes left until `minutes` after an entry was written.
        None is left when the entry does not say when that was."""
        written = moment(entry.get("at"))
        return minutes - (self.now - written).total_seconds() / 60 \
            if written else 0

    def aloft(self, name, one, since):
        """A slice is in flight: its pull request and its helper decide."""
        name = plain(name)
        if not one or one.state != "todo":
            return self.close(
                f"the log says {name} is in flight, and the docs on main "
                + ("name no such slice" if not one else
                   "say it was deferred" if one.state == "deferred" else
                   "do not say it is still to build"), slice=name)
        beyond = next((entry["event"] for entry in since
                       if entry["event"] in BEYOND), None)
        if beyond:
            return self.close(f"the log has a {beyond} entry for {name}, "
                              f"and what follows one {NOT_YET}", slice=name)
        pull = self.github.pull(name)
        if not pull:
            # GitHub's listing may not name one opened a moment ago.
            left = self.left(since[0], LISTED)
            if left > 0:
                return self.wait("GitHub does not list the pull request "
                                 f"of {name} yet", min(LISTED,
                                                       math.ceil(left)),
                                 slice=name)
            return self.close(
                f"{name} was started and has no pull request, and "
                f"recovering a slice {NOT_YET}", slice=name,
                instead_of="recover")
        about = {"slice": name, "pr": pull["number"]}
        if pull["state"] != "open":
            return self.close(
                f"pull request {pull['number']} of {name} was "
                + ("merged before the slice was finished"
                   if pull["state"] == "merged" else
                   "closed without merging"), **about)
        logged = next((entry for entry in reversed(since)
                       if entry["event"] == "pr"), {})
        commit = plan.word(logged.get("commit"))
        if len(commit) >= 7 and pull["head"].startswith(commit):
            return self.checked(pull, logged, about, one)
        if self.helper == "working":
            return self.wait(f"the helper of {name} is working", CHECK_IN,
                             **about)
        if self.helper == "limit" and self.reset:
            return self.wait(f"the helper of {name} was cut off by a usage "
                             "limit", **about)
        return self.close(f"the helper of {name} " + (
            "was cut off by a usage limit that has lifted, and taking "
            f"its slice up again {NOT_YET}" if self.helper == "limit" else
            f"{GONE[self.helper]} and left no finished push, and "
            f"recovering a slice {NOT_YET}"), instead_of="recover", **about)

    def checked(self, pull, logged, about, one):
        """The head of the pull request is the commit `finish` logged:
        its checks decide, and then the rules `nisse land` keeps."""
        number, name = pull["number"], about["slice"]
        checks = self.github.checks(pull)
        if checks["conflicts"]:
            return self.close(
                f"pull request {number} of {name} conflicts with main, "
                f"and sending a slice back {NOT_YET}",
                instead_of="send_back", **about)
        said, failed = verdict(checks["runs"])
        left = self.left(logged, UNCHECKED)
        if said == "green" and checks["conflicts"] is None and left > 0:
            return self.wait("GitHub has not said yet whether pull request "
                             f"{number} can be merged", 1, **about)
        if said == "green":
            refused = self.github.refused(pull, one, checks["runs"])
            if refused:
                return self.close(
                    f"pull request {number} of {name} is green and may not "
                    f"land: {refused[0]}. Sending a slice back {NOT_YET}",
                    instead_of="send_back", **about)
            return {"action": "land", **about, "commit": pull["head"]}
        if said == "red":
            return self.close(
                f"pull request {number} of {name} failed its checks "
                f"({', '.join(failed[:3])}), and running a failed check "
                f"again {NOT_YET}", instead_of="rerun", **about)
        if said == "running":
            return self.wait(f"the checks of pull request {number} are "
                             "running", CHECKS, **about)
        if left <= 0:
            return self.close(
                f"pull request {number} of {name} went unchecked: no check "
                f"ran on its last commit in {UNCHECKED} minutes", **about)
        return self.wait(f"no check has started on pull request {number} "
                         "yet", min(CHECKS, math.ceil(left)), **about)

    def grounded(self):
        """No slice is in flight: start the next one, or close."""
        entries = self.entries
        if self.helper == "working":
            return self.wait("a helper is still in its turn, and no slice "
                             "is in flight", TURN)
        one, reason, held = choose(self.project, self.settings, entries)
        if not one:
            return self.close(reason, **({"held": held} if held else {}))
        name = plan.slug(one)
        if any(entry["event"] == "landed" and entry.get("slice") == name
               for entry in entries):
            return self.close(f"the log says {name} landed, and the docs "
                              "on main do not", slice=name)
        last = landed(self.project, entries)[-2:]
        if len(last) == 2 and all(any(
                entry["event"] == "flagged" and entry.get("slice") == each
                for entry in entries) for each in last):
            return self.close("two slices in a row were flagged, and the "
                              f"analyst's look {NOT_YET}",
                              instead_of="review")
        if self.reset:
            return self.wait("usage is at a limit")
        count = sum(entry["event"] == "started" for entry in entries)
        title = plan.clean(f"{self.project.name}-helper {count + 1}")
        return {"action": "start", "slice": name, "module": one.module,
                "kind": one.kind, "title": title,
                "model": self.settings["tidy_model" if one.kind == "garden"
                                       else "model"],
                "effort": self.settings["effort"],
                "message": message(self.project, title, one)}


def decide(project, settings, entries, helper, reset, now, github):
    """The keeper's one next action.

    `helper` is what the keeper sees of the helper's session, `reset`
    the time a usage limit lifts or None, and `github` answers `pull`
    for a slice's name, `checks` for its pull request, and `refused`
    with the rules of `nisse land` that a green one does not keep. A
    `wait` always gives its wake time.
    """
    return Wake(project, settings, entries, helper, reset, now,
                github).action()
