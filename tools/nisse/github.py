"""GitHub, through `gh api` and nothing else.

Every call the kit makes to GitHub is made here, as REST: a cloud
session's proxy refuses GraphQL, and with it `gh issue` and `gh pr`.
No call changes a repository's settings.
"""

import json
import re
import subprocess
from urllib.parse import quote, urlencode

ORIGIN = re.compile(r"(?:https://|ssh://git@|git@)(?:[^/@]*@)?github\.com"
                    r"[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?")
REFUSAL = re.compile(r"^gh: (?:(.*) \(HTTP (\d{3})\)|HTTP (\d{3}))$", re.M)
PAGE = 100


class Failed(Exception):
    """A call that got no answer to work with."""


class Unreachable(Failed):
    """GitHub gave no answer at all."""


class Refused(Failed):
    """GitHub answered, and the answer was no."""

    def __init__(self, status, message):
        super().__init__(f"GitHub refused: {message} (HTTP {status})")
        self.status = status


def repository(root):
    """`owner/name` of the GitHub repository that is the project's
    origin, or nothing. The origin's address counts as it is written,
    and then as git rewrites it (`insteadOf`)."""
    if not (root / ".git").exists():
        return ""
    for asked in (["config", "--get", "remote.origin.url"],
                  ["remote", "get-url", "origin"]):
        try:
            run = subprocess.run(
                ["git", "-C", str(root), *asked], stdin=subprocess.DEVNULL,
                capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return ""
        found = ORIGIN.fullmatch(
            run.stdout.decode("utf-8", "replace").strip())
        if found and not run.returncode:
            return f"{found[1]}/{found[2]}"
    return ""


def fetch(repo, method="GET", path="", send=None, **query):
    """One call on the repository, and GitHub's answer, whatever its
    form."""
    url = f"repos/{repo}{path}" + ("?" + urlencode(query) if query else "")
    command = ["gh", "api", "--method", method, url]
    try:
        if send is None:
            run = subprocess.run(command, stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=60)
        else:
            run = subprocess.run(command + ["--input", "-"],
                                 input=json.dumps(send).encode("ascii"),
                                 capture_output=True, timeout=60)
    except FileNotFoundError:
        raise Unreachable("GitHub cannot be reached: the `gh` command is "
                          "not installed") from None
    except subprocess.TimeoutExpired:
        raise Unreachable("GitHub cannot be reached: no answer in a "
                          "minute") from None
    if run.returncode:
        said = run.stderr.decode("utf-8", "replace").strip()
        status = REFUSAL.search(said)
        if status:
            raise Refused(int(status[2] or status[3]),
                          (status[1] or "it gave no reason")[:300])
        said = re.sub(r"[\x00-\x1f\x7f]", " ", said.split("\n")[-1])[:300]
        raise Unreachable("GitHub cannot be reached: "
                          + (said or f"`gh` ended with {run.returncode}"))
    try:
        return json.loads(run.stdout.decode("utf-8", "replace") or "{}")
    except (ValueError, RecursionError):
        raise Unreachable("GitHub cannot be read: its answer to "
                          f"`{method} {url}` is not JSON") from None


def call(repo, method="GET", path="", send=None, **query):
    """One call on the repository whose answer is one thing, not a
    list of them."""
    got = fetch(repo, method, path, send, **query)
    if not isinstance(got, dict):
        raise Unreachable("GitHub cannot be read: its answer to "
                          f"`{method} {path or '/'}` is not in its own form")
    return got


def pages(repo, path, most=100, **query):
    """The items of a listing, a hundred to a call, `most` calls at most."""
    found = []
    for page in range(1, most + 1):
        got = fetch(repo, "GET", path, per_page=PAGE, page=page, **query)
        if not isinstance(got, list):
            raise Unreachable("GitHub cannot be read: its answer to "
                              f"`GET {path}` is not a list")
        found += [one for one in got if isinstance(one, dict)]
        if len(got) < PAGE:
            break
    return found


def can_write(repo, login):
    """True when GitHub says the account may write to the repository."""
    try:
        said = call(repo, "GET",
                    f"/collaborators/{quote(login, safe='')}/permission")
    except Refused as error:
        if error.status != 404:
            raise
        return False
    return said.get("permission") in ("admin", "write")
