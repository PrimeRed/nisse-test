"""A slice's pull request, as GitHub has it.

The keeper's script opens it on the slice's branch before the helper
starts. Only a pull request from a branch of the repository itself
counts: nobody outside can push one there, so a stranger's pull
request from a copy of the repository is never taken for a slice's.
"""

import re

import github
import plan
import repo

PAGES = 10      # The most calls for one commit's check runs.
# A check that ended in one of these did not fail.
PASSED = ("success", "skipped", "neutral")
TOLD = 5        # The most failed checks a helper is told of by name.
# Where GitHub Actions keeps a check run: a job of one workflow run.
JOB = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/actions/runs/(\d+)"
                 r"/job/\d+")


def shaped(one, name, branch):
    """A pull request in the few words the kit uses, or nothing for
    one that is not this repository's own, from that branch to main."""
    head, base = one.get("head"), one.get("base")
    head = head if isinstance(head, dict) else {}
    home = head.get("repo") if isinstance(head.get("repo"), dict) else {}
    if type(one.get("number")) is not int or head.get("ref") != branch \
            or plan.word(home.get("full_name")).lower() != name.lower() \
            or not plan.word(head.get("sha")) \
            or not isinstance(base, dict) or base.get("ref") != repo.MAIN:
        return None
    return {"number": one["number"], "url": plan.word(one.get("html_url")),
            "head": head["sha"], "branch": branch,
            "state": "open" if one.get("state") == "open" else
            "merged" if one.get("merged_at") else "closed"}


def failed(checked):
    """The check runs that ended and did not pass."""
    return [run for run in checked if run["status"] == "completed"
            and run["conclusion"] not in PASSED]


def tip(name, branch=repo.MAIN):
    """The commit GitHub has for a branch, asked of its API, or
    nothing where it has no such branch."""
    try:
        said = github.call(name, "GET", f"/git/ref/heads/{branch}")
    except github.Refused as error:
        if error.status not in (404, 409):      # 409: it holds nothing yet.
            raise
        return ""
    held = said.get("object")
    return plan.word(held.get("sha")) if isinstance(held, dict) else ""


def of(name, branch, state="all"):
    """The pull requests of a branch, the newest first."""
    found = github.pages(
        name, "/pulls", most=1, state=state, sort="created",
        direction="desc", head=f"{name.split('/')[0]}:{branch}")
    return [one for one in (shaped(each, name, branch) for each in found)
            if one]


def current(name, branch):
    """The open pull request of a branch. With none open, the newest
    that was. With none at all, nothing."""
    found = of(name, branch)
    return next((one for one in found if one["state"] == "open"),
                found[0] if found else None)


def create(name, branch, title, body):
    """Open the pull request of a branch, into main."""
    made = github.call(name, "POST", "/pulls", {
        "title": title, "head": branch, "base": repo.MAIN, "body": body})
    return shaped(made, name, branch) or {
        "number": made.get("number"), "url": plan.word(made.get("html_url")),
        "head": "", "branch": branch, "state": "open"}


def conflicts(about):
    """Whether GitHub says a pull request conflicts with main: yes, no,
    or nothing while GitHub has not worked it out."""
    can = about.get("mergeable")
    return (not can) if isinstance(can, bool) else None


def read(name, number):
    """A pull request by its number, with what a listing leaves out:
    its title, its body, whether it conflicts with main, and the
    commit that merged it. With it, or in its place, why it is none of
    the kit's to land."""
    try:
        about = github.call(name, "GET", f"/pulls/{number}")
    except github.Refused as error:
        if error.status != 404:
            raise
        return None, f"{name} has no pull request {number}"
    head = about.get("head")
    one = shaped(about, name, head.get("ref") if isinstance(head, dict)
                 else None)
    if not one or one["number"] != number:
        return None, (f"pull request {number} is not from a branch of "
                      f"{name} itself into {repo.MAIN}")
    return dict(one, title=plan.clean(plan.word(about.get("title"))),
                body=plan.word(about.get("body")),
                conflicts=conflicts(about),
                merge=plan.word(about.get("merge_commit_sha"))
                if one["state"] == "merged" else ""), ""


def runs(name, commit):
    """The check runs of a commit. One that GitHub Actions made names
    the workflow run it is a job of, where that run is this
    repository's."""
    found, given = [], 0
    for page in range(1, PAGES + 1):    # A hundred to a call.
        said = github.call(name, "GET", f"/commits/{commit}/check-runs",
                           per_page=100, page=page)
        got, total = said.get("check_runs"), said.get("total_count")
        got = got if isinstance(got, list) else []
        found += [run for run in got if isinstance(run, dict)]
        given += len(got)
        if not got or type(total) is not int or given >= total:
            break
    shaped = []
    for run in found:
        app = run.get("app") if isinstance(run.get("app"), dict) else {}
        job = JOB.fullmatch(plan.word(run.get("details_url")))
        ours = job and app.get("slug") == "github-actions" \
            and job[1].lower() == name.lower()
        shaped.append({"name": plan.clean(plan.word(run.get("name"))),
                       "status": run.get("status"),
                       "conclusion": run.get("conclusion"),
                       "id": run.get("id"),
                       "ended": plan.word(run.get("completed_at")),
                       "run": int(job[2]) if ours else None})
    return shaped


def checks(name, pull):
    """What the checks on a pull request's head commit say, and
    whether GitHub says it conflicts with main: yes, no, or nothing
    while GitHub has not worked it out."""
    about = github.call(name, "GET", f"/pulls/{pull['number']}")
    return {"conflicts": conflicts(about), "runs": runs(name, pull["head"])}


def jobs(name, commit, checked):
    """The jobs that checked a commit, each as its id and its steps
    with how they ended. Only a job that is one of the commit's own
    check runs is read, by way of the workflow run that check run
    names."""
    found = {}
    for run in sorted({run["run"] for run in checked if run["run"]}):
        ids = {one["id"] for one in checked if one["run"] == run}
        for job in github.call(name, "GET", f"/actions/runs/{run}/jobs",
                               per_page=100).get("jobs") or []:
            if not isinstance(job, dict) or job.get("id") not in ids \
                    or job.get("head_sha") != commit:
                continue
            found[job["id"]] = [
                (plan.word(step.get("name")), step.get("conclusion"))
                for step in job.get("steps") or [] if isinstance(step, dict)]
    return found


def steps(name, commit, checked):
    """The steps of the jobs that checked a commit, each with how it
    ended."""
    return [step for held in jobs(name, commit, checked).values()
            for step in held]


def failures(name, commit, checked):
    """The checks of a commit that failed, each in words for the
    helper that is to mend it: the check, the step it failed at, and
    the call that prints all it said. A log is named and never
    copied: it would pass through the keeper."""
    red = failed(checked)
    held = jobs(name, commit, red[:TOLD])
    lines = []
    for run in red[:TOLD]:
        at = [step for step, ended in held.get(run["id"], [])
              if ended == "failure"]
        lines.append(plan.clean(
            f"the check `{run['name']}` failed"
            + (f" at its step `{at[0]}`" if at else "")
            + (f" (`gh api repos/{name}/actions/jobs/{run['id']}/logs` "
               "prints all it said)" if run["run"] else "")))
    return lines + [f"and {len(red) - TOLD} more checks failed"] * (
        len(red) > TOLD)


def reruns(name, checked):
    """The calls that run a commit's failed jobs again: one for each
    workflow run of this repository's that holds one."""
    return [f"repos/{name}/actions/runs/{run}/rerun-failed-jobs"
            for run in sorted({run["run"] for run in failed(checked)
                               if run["run"]})]


def merge(name, pull, title):
    """Merge a pull request whose head is still the commit that was
    checked: GitHub refuses any other. Gives the commit main has for
    it, or nothing with GitHub's reason and the status it answered:
    409 for a head that has moved."""
    try:
        said = github.call(name, "PUT", f"/pulls/{pull['number']}/merge", {
            "sha": pull["head"], "merge_method": "merge",
            "commit_title": title})
    except github.Refused as error:
        if error.status not in (405, 409, 422):
            raise
        return "", str(error), error.status
    return plan.word(said.get("sha")), "", 200


def update(name, pull):
    """Ask GitHub to bring a pull request's branch up to date with
    main, while its head is still the commit that was checked."""
    github.call(name, "PUT", f"/pulls/{pull['number']}/update-branch",
                {"expected_head_sha": pull["head"]})


def describe(name, pull, body):
    """Write a pull request's body, where it is not that already."""
    if body == pull.get("body"):
        return False
    github.call(name, "PATCH", f"/pulls/{pull['number']}", {"body": body})
    return True


class Seen:
    """What `nisse next` asks of GitHub about the slice in flight, and
    asks only when the decision turns on it."""

    def __init__(self, name):
        self.name = name

    def pull(self, slice_name):
        return current(self.name, repo.BRANCHES + slice_name)

    def checks(self, pull):
        return checks(self.name, pull)

    def failures(self, pull, checked):
        return failures(self.name, pull["head"], checked)

    def reruns(self, checked):
        return reruns(self.name, checked)
