"""The project's git repository, as a run uses it.

Every git command a run needs is run here: what `origin/main` holds,
a slice's branch with its empty first commit, a helper's checkout of
that branch, the commit and the push that finish a slice, and what a
branch changed. Only `checkout` and `forward` change the files of a
working tree, for a helper, and only `commit` and `push` add to a
branch from one. What the keeper's commands write, they write in a
working tree of their own (`aside`), and its checkout is left alone.
"""

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

MAIN = "main"
BRANCHES = "nisse/"         # A slice's branch is `nisse/<module>-<id>`.
# Git never stops to ask for a name or a password, and it answers in
# the words this file looks for.
ASKS_NOTHING = {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}


class Failed(Exception):
    """A git command that did not do what was asked, in git's words."""


class Missing(Failed):
    """A branch that GitHub does not have."""


class Unrelated(Failed):
    """A commit that shares no history with main."""


def git(root, *args, ok=(0,)):
    """What one git command prints. It fails in git's own words."""
    try:
        run = subprocess.run(
            ["git", "-C", str(root), *args], stdin=subprocess.DEVNULL,
            capture_output=True, timeout=300,
            env=dict(os.environ, **ASKS_NOTHING))
    except FileNotFoundError:
        raise Failed("git cannot be run: it is not installed") from None
    except subprocess.TimeoutExpired:
        raise Failed(f"`git {args[0]}` gave no answer in five "
                     "minutes") from None
    if run.returncode not in ok:
        said = [line.strip() for line in run.stderr.decode(
            "utf-8", "replace").splitlines() if line.strip()]
        told = next((line for line in said if line.startswith(
            ("fatal:", "error:"))), said[-1] if said else "")
        raise Failed(f"`git {args[0]}` failed: " + (re.sub(
            r"[\x00-\x1f\x7f`]", " ", told)[:300]
            or f"it ended with {run.returncode}"))
    return run.stdout.decode("utf-8", "replace")


def sha(root, name):
    """The commit a name stands for in this clone, or nothing."""
    return git(root, "rev-parse", "--verify", "--quiet",
               f"{name}^{{commit}}", ok=(0, 1, 128)).strip()


def remote(root, branch):
    """The commit GitHub has for a branch, or nothing."""
    said = git(root, "ls-remote", "origin", f"refs/heads/{branch}").split()
    return said[0] if said else ""


def fetch(root, branch=MAIN):
    """Bring `origin/<branch>` up to date with GitHub, and give its
    commit. Nothing in the working tree changes."""
    try:
        git(root, "fetch", "--quiet", "origin",
            f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    except Failed as error:
        if "couldn't find remote ref" not in str(error):
            raise
        raise Missing(f"GitHub has no branch `{branch}` for this "
                      "project") from None
    return sha(root, f"origin/{branch}")


class At:
    """A project's files as a commit has them, read with no checkout."""

    def __init__(self, root, name):
        self.root, self.at, self.name = root, name, Path(root).name

    def text(self, file):
        """A file's text, or None when the commit has no such file.
        Any other failure of git's is a failure, not a missing file."""
        try:
            return git(self.root, "cat-file", "blob", f"{self.at}:{file}")
        except Failed as error:
            if not re.search(r"does not exist in|exists on disk, but not in",
                             str(error)):
                raise
            return None

    def docs(self, folder):
        """The docs straight under a folder, as `folder/name.md`. A
        link counts: a checkout would read through it, so it is a doc
        here too, one that cannot be read."""
        listed = git(self.root, "ls-tree", "-z", self.at, f"{folder}/")
        found = []
        for entry in listed.split("\0"):
            about, _, file = entry.partition("\t")
            if about.split()[1:2] == ["blob"] and file.endswith(".md"):
                found.append(file)
        return sorted(found)


def made(root, tree, parents, message):
    """A commit of a tree on top of other commits, made with no
    checkout. It is signed where this clone signs its commits:
    `commit-tree` does not by itself."""
    signs = git(root, "config", "--type=bool", "--get", "commit.gpgsign",
                ok=(0, 1)).strip() == "true"
    return git(root, "commit-tree", tree,
               *(arg for parent in parents for arg in ("-p", parent)),
               *["-S"] * signs, "-m", message).strip()


def start(root, branch, message):
    """Make a slice's branch on GitHub: one commit that changes
    nothing, on top of main as GitHub has it. Gives the commit the
    branch has. No file and no branch of this clone is touched. A
    branch that an earlier pull request left behind, with nothing on
    it that main lacks, is moved on to that commit."""
    base = sha(root, f"origin/{MAIN}")
    commit = made(root, git(root, "rev-parse", f"{base}^{{tree}}").strip(),
                  [base], message)
    try:
        send(root, commit, branch)
    except Failed:
        there = remote(root, branch)
        if not there:
            raise
        return there            # Made in the meantime: it is there.
    return commit


def send(root, commit, branch):
    """Put a commit on a branch of GitHub's, from no checkout. Nothing
    there is overwritten: git refuses a push that would."""
    git(root, "push", "--quiet", "origin", f"{commit}:refs/heads/{branch}")


@contextlib.contextmanager
def aside(root, commit):
    """A working tree of its own at a commit, outside the checkout,
    for as long as it is used. What is written there touches no file
    and no branch of the checkout, and nothing of it is left."""
    held = tempfile.mkdtemp(prefix="nisse-tree-")
    folder = Path(held) / Path(root).resolve().name
    try:
        git(root, "worktree", "add", "--quiet", "--detach", str(folder),
            commit)
        yield folder
    finally:
        try:
            git(root, "worktree", "remove", "--force", str(folder),
                ok=range(256))
            shutil.rmtree(held, ignore_errors=True)
            git(root, "worktree", "prune", ok=range(256))
        except Failed:
            pass


def tree(folder):
    """The tree that a working tree's files make, as git would commit
    them: everything there that git does not ignore."""
    git(folder, "add", "-A")
    return git(folder, "write-tree").strip()


def forward(root, commit):
    """Move the working tree and its branch on to a commit that was
    made on top of where they are."""
    git(root, "merge", "--quiet", "--ff-only", commit)


def since(root, base, head=f"origin/{MAIN}"):
    """What main has taken on since it was at `base`: each commit of
    its own line, the newest first, with its first line. None when
    main's history no longer holds `base`."""
    if not sha(root, base):     # A clone may be younger than the run.
        git(root, "fetch", "--quiet", "origin", base, ok=range(256))
    if not sha(root, base) or git(root, "merge-base", base, head,
                                  ok=(0, 1)).strip() != sha(root, base):
        return None
    listed = git(root, "log", "--first-parent", "--format=%H%x09%s",
                 f"{base}..{head}")
    return [tuple(line.split("\t", 1)) for line in listed.splitlines()]


def checkout(root, branch):
    """Put a helper's working tree on a slice's branch. A branch this
    clone has already keeps what was built on it here, and takes in
    what was pushed to it since where that only adds to it. Gives the
    commit it is at, and how many commits of work the branch has,
    beyond its empty first one: None where this clone's history is
    too short to tell."""
    fetch(root)
    fetch(root, branch)
    on = git(root, "symbolic-ref", "--quiet", "--short", "HEAD",
             ok=(0, 1, 128)).strip()
    if not sha(root, f"refs/heads/{branch}"):
        git(root, "checkout", "--quiet", "-b", branch, f"origin/{branch}")
    else:
        if on != branch:
            git(root, "checkout", "--quiet", branch)
        ahead, behind = (int(git(root, "rev-list", "--count", span).strip())
                         for span in (f"origin/{branch}..HEAD",
                                      f"HEAD..origin/{branch}"))
        if behind and not ahead:
            git(root, "merge", "--quiet", "--ff-only", f"origin/{branch}")
    base = fork(root)
    count = git(root, "rev-list", "--count", f"{base}..HEAD") if base else ""
    return sha(root, "HEAD"), max(0, int(count) - 1) if base else None


def branch(root):
    """The branch the working tree is on, or nothing where it is on
    none."""
    return git(root, "symbolic-ref", "--quiet", "--short", "HEAD",
               ok=(0, 1, 128)).strip()


def lacks(root, commit, other):
    """How many commits of `other` the commit `commit` does not have."""
    return int(git(root, "rev-list", "--count", f"{commit}..{other}"))


def parents(root, commit):
    """The commits a commit was made on, in their order."""
    return git(root, "rev-list", "--parents", "-n", "1", commit).split()[1:]


def fork(root, head="HEAD", base=f"origin/{MAIN}"):
    """The commit where a branch left main, or nothing where this
    clone's history does not reach it."""
    return git(root, "merge-base", base, head, ok=(0, 1)).strip()


def changed(root, head):
    """Where a commit left main, and every path it has changed since: a
    path added, changed or removed, and a file that was moved under
    both of its names."""
    left = fork(root, head)
    if not left and git(root, "rev-parse", "--is-shallow-repository"
                        ).strip() != "true":
        raise Unrelated("it shares no history with main")
    if not left:
        raise Failed("this clone's history is too short to tell what the "
                     "branch changed: `git fetch --unshallow origin` brings "
                     "the rest")
    names = git(root, "diff", "--name-only", "--no-renames", "-z", left,
                head)
    return left, sorted(set(names.split("\0")) - {""})


def merges_to(root, head, one, other):
    """True when a commit holds just what git's own merge of two
    commits gives: nothing was put in by hand. False too where they
    conflict, and where this git cannot say."""
    try:
        made = git(root, "merge-tree", "--write-tree", one, other,
                   ok=(0, 1)).split("\n")[0].strip()
    except Failed:
        return False
    return bool(made) and made == git(
        root, "rev-parse", f"{head}^{{tree}}").strip()


def commit(root, message):
    """Commit everything the working tree holds that git does not
    ignore. Gives the commit the branch is at, and whether one was
    made."""
    git(root, "add", "-A")
    made = bool(git(root, "status", "--porcelain").strip())
    if made:
        git(root, "commit", "--quiet", "-m", message)
    return sha(root, "HEAD"), made


def push(root, branch):
    """Push the working tree's branch to its branch on GitHub. Nothing
    there is overwritten: git refuses a push that would."""
    git(root, "push", "--quiet", "origin", f"HEAD:refs/heads/{branch}")
