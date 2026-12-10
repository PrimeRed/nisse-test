"""The gate a pull request passes before `nisse land` merges it.

The keeper runs `land` from its own checkout of main, so the rules
here are main's and no helper can change them. Each one reads the pull
request's head commit as GitHub has it, and none changes anything.
`nisse finish` asks the same rules of a helper's own work before it is
pushed, so that the helper learns of a refusal while it can still put
it right.
"""

import docs_check
import plan
import pulls
import repo

# What a slice may not change. These change only with the owner
# present, through start or adapt.
PROTECTED = ("tools/nisse/", ".claude/", ".github/workflows/",
             "docs/sources/", "docs/NISSE.md")
# Files Claude Code reads from a project as it does `.claude/`: guarded
# in every folder.
ANYWHERE = ("CLAUDE.md", "CLAUDE.local.md", ".mcp.json")
OWNERS = ("the kit (tools/nisse/ and .claude/), CLAUDE.md, CLAUDE.local.md, "
          ".mcp.json, the CI workflows (.github/workflows/), the shelf "
          "(docs/sources/) and docs/NISSE.md change only with the owner "
          "present, through start or adapt")
# The steps of CI that a green run must hold, by their names.
STEPS = ("nisse check", "nisse done-checks")
# Of another module's front matter a slice sets one field, to `true`.
MARK = "review"


def guarded(path):
    """True for a path a slice may not change. `.claude/` and the
    files of `ANYWHERE` are guarded in any folder, the rest where the
    project's own folder has them."""
    parts = path.split("/")
    return ".claude" in parts or parts[-1] in ANYWHERE or any(
        path.startswith(one) or path == one[:-1] if one.endswith("/")
        else path == one for one in PROTECTED)


def protected(paths):
    return [path for path in paths if guarded(path)]


def listed(paths, most=3):
    """A few paths in words, and how many more there are."""
    more = f" and {len(paths) - most} more" if len(paths) > most else ""
    return plan.clean(", ".join(paths[:most])) + more


def proofs(before, after, one, field="done_check"):
    """The modules whose done-check a slice changed and may not: one
    that differs between the two plans, and one whose doc is gone or
    cannot be read. Only a design slice sets a done-check, and only
    its own module's (D28). The same goes for another `field`."""
    return sorted(
        name for name, module in before.named.items()
        if not (one.kind == "design" and name == one.module) and getattr(
            after.named.get(name), field, None) != getattr(module, field))


def leaves(before, after, one):
    """The modules whose `connectors` a slice changed and may not. They
    are the owner's leave to use a connected account, given with the
    design (D33, D35). A doc that is gone is told of as its proof."""
    return [name for name in proofs(before, after, one, "connectors")
            if name in after.named]


def asked(before, after, one):
    """The accounts a design slice gives its own module that the module
    did not have. Only the owner gives that leave (D33), so such a
    design is not approved by the slice that wrote it: it lands as
    `designed`, with its question to the owner open."""
    if one.kind != "design":
        return []
    return sorted(
        set(getattr(after.named.get(one.module), "connectors", []))
        - set(getattr(before.named.get(one.module), "connectors", [])))


def accounts(names):
    return (f"the connected account{'s' * (len(names) > 1)} "
            f"{docs_check.listed(names)}")


def others(before, after, one, main=None):
    """What a slice did to the front matter of modules that are not its
    own (D35): the modules whose it changed, and the module docs it
    added. A slice may mark another module to be looked over, and no
    more. With `main`, the plan as main has it, taking a mark off that
    main still has counts as a change; `nisse finish` asks without it,
    since it sets each mark itself. A done-check, `connectors` and a
    doc that is gone are told of by their own rules."""
    apart = (MARK, "done_check", "connectors")

    def rest(module):
        return {key: value for key, value in module.fields.items()
                if key not in apart}

    changed = sorted(
        name for name, module in before.named.items()
        if name != one.module and name in after.named and (
            rest(after.named[name]) != rest(module)
            or main is not None and module.review
            and not after.named[name].review
            and getattr(main.named.get(name), "review", False)))
    return changed, sorted(name for name in after.named
                           if name not in before.named and name != one.module)


PROOF = ("a module's proof is its design's: only a design slice of that "
         "module sets it")
LEAVE = ("they are the owner's leave to use a connected account: only a "
         "design slice of that module sets them")
OTHER = ("of another module's a slice sets only `review: true`, by an "
         "`affects:` line under Built in its own doc")
ADDED = ("a slice adds no module: the plan's modules change only with the "
         "owner present, through start or adapt")
WAITS = ("only the owner gives that leave: such a design lands as "
         "`designed`, with a question open for the owner that blocks the "
         "build and names the account in backticks")
PARKS = ("a parking changes its module's doc and the index, and of the "
         "doc's front matter the state alone: `nisse park` writes it")
ANSWER = ("only the owner's answer to its open questions takes a module on "
          "from there, written by `nisse answer`")


LIST = ("of that list a slice sets only its own state, to `landed`: start "
        "or adapt writes the list, with the owner present")


def recut(before, after, one):
    """True when a slice changed its own module's list of slices: a
    slice added, taken out, or given another kind, title, size, phase
    or state. Its own state is its own, and nothing else there (D37)."""
    def rows(module):
        rows = module.fields.get("slices")
        return [{key: value for key, value in row.items() if not (
            key == "state" and plan.whole(row.get("id"), -1) == one.id)}
            if isinstance(row, dict) else row for row in rows] \
            if isinstance(rows, list) else rows

    was, now = before.named.get(one.module), after.named.get(one.module)
    return bool(was and now and rows(was) != rows(now))


def unnamed(module, accounts):
    """Those of the accounts that no open question of the module asks
    the owner for: one that blocks the build and names the account in
    backticks. `nisse answer` finds the account by that name, and
    takes it out again when the owner says no."""
    return [name for name in accounts if not any(
        f"`{name}`" in title for title in module.blocking())]


def unasked(before, after, one):
    """The accounts a design slice names and does not leave to the
    owner: its module is not `designed`, or no question that blocks
    its build asks for the account."""
    module, new = after.named.get(one.module), asked(before, after, one)
    return unnamed(module, new) if module and module.state == "designed" \
        else new


def answered(before, after, one):
    """True when a slice takes its own module out of `designed`. That
    state waits for the owner, and no slice ends the wait."""
    was, now = before.named.get(one.module), after.named.get(one.module)
    return bool(was and now and was.state == "designed" != now.state)


def diff(root, head, one):
    """What the diff of a slice's pull request may not hold, as rules:
    a protected path, and front matter that is not the slice's to
    change. Also the paths it changed."""
    try:
        fork, paths = repo.changed(root, head)
    except repo.Unrelated as error:
        return [f"{error}, so what it changes cannot be told"], []
    rules = []
    held = protected(paths)
    if held:
        rules.append(f"it changes {listed(held)}, and {OWNERS}")
    before, after = plan.read(repo.At(root, fork)), plan.read(
        repo.At(root, head))
    changed, added = others(before, after, one, plan.read(
        repo.At(root, f"origin/{repo.MAIN}")))
    for names, what, why in (
            (proofs(before, after, one), "changes the done-check", PROOF),
            (leaves(before, after, one), "changes the connectors", LEAVE),
            (changed, "changes the front matter", OTHER),
            (added, "adds the module doc", ADDED)):
        if names:
            rules.append(f"it {what} of {docs_check.listed(names)}, and {why}")
    name, new = plan.clean(one.module), unasked(before, after, one)
    if new:
        rules.append(f"its design gives `{name}` {accounts(new)} and does "
                     f"not leave it to the owner, and {WAITS}")
    if answered(before, after, one):
        rules.append(f"it takes `{name}` out of `designed`, and {ANSWER}")
    if recut(before, after, one):
        rules.append(f"it changes the list of slices of `{name}`, and {LIST}")
    return rules, paths


def parking(root, head, one):
    """What the diff of a parking may not hold, as rules. A parking is
    what `nisse park` pushed: its module's doc with the state `parked`
    and the question open, the index, and nothing of the slice's
    work."""
    try:
        fork, paths = repo.changed(root, head)
    except repo.Unrelated as error:
        return [f"{error}, so what it changes cannot be told"]
    before, after = plan.read(repo.At(root, fork)), plan.read(
        repo.At(root, head))
    was, now = before.named.get(one.module), after.named.get(one.module)
    name, rules = plan.clean(one.module), []

    def rest(module):
        return {key: value for key, value in module.fields.items()
                if key != "state"}

    more = [path for path in paths
            if path not in (getattr(was, "file", ""), "docs/INDEX.md")]
    if more:
        rules.append(f"it parks `{name}` and changes {listed(more)} too, "
                     f"and {PARKS}")
    if not was or not now or rest(was) != rest(now):
        rules.append(f"it parks `{name}` and changes more of its front "
                     f"matter than the state, and {PARKS}")
    if not now or now.state != "parked" or not now.questions():
        rules.append(f"the docs of its head commit do not say that `{name}` "
                     "is parked with a question open, which `nisse park` "
                     "writes")
    return rules


def unproved(name, head, checked):
    """The steps a green run must hold that the run on this commit
    does not: each must be there by its name, and have passed."""
    steps = pulls.steps(name, head, checked)
    return [step for step in STEPS if (step, "success") not in steps]


def refusals(root, name, head, one, checked, parks=False):
    """The rules of the gate that a commit may fail though its checks
    are green, one line for each it does fail. `one` is the slice as
    main has it, and `checked` the commit's check runs. With no slice,
    for what start or adapt wrote with the owner present, only the
    steps of CI are asked for. With `parks`, the commit is one that
    `nisse park` logged: it parks the slice's module and lands nothing
    of the slice."""
    if parks:
        rules = parking(root, head, one)
    else:
        rules = diff(root, head, one)[0] if one else []
    after = one and plan.read(repo.At(root, head)).slice(plan.slug(one))
    if one and not parks and (not after or after.state != "landed"):
        rules.append(f"the docs of its head commit do not say that "
                     f"{plan.slug(one)} has landed, which `nisse finish` "
                     "writes")
    missing = unproved(name, head, checked)
    if missing:
        rules.append(
            f"the run that checked it has no step {docs_check.listed(missing)}"
            " that passed, and the project's CI runs the kit's two commands "
            "as steps of those names")
    return rules


class Seen(pulls.Seen):
    """What `nisse next` asks about the slice in flight: of GitHub, and
    of the gate, so that it never says `land` for a pull request that
    `nisse land` would refuse."""

    def __init__(self, name, root):
        super().__init__(name)
        self.root = root

    def refused(self, pull, one, checked, parks=False):
        repo.fetch(self.root, pull["branch"])
        return refusals(self.root, self.name, pull["head"], one, checked,
                        parks)

    def strays(self, base, merges):
        """What main has taken on since the run opened that is no
        landing of the run, in words, or nothing. `base` is the commit
        main had then, and `merges` the commits that `nisse land`
        logged for what it merged. With no `base` nothing is watched:
        a run that an older kit opened did not note it."""
        if not base:
            return ""
        found = repo.since(self.root, base)
        if found is None:
            return (f"it no longer holds {plan.clean(base)[:7]}, the "
                    "commit it had when the run opened")
        strays = [one for one in found if one[0] not in merges]
        if not strays:
            return ""
        commit, subject = strays[-1]        # The first that came.
        return plan.clean(f"the commit {commit[:7]} ({subject[:80]})") + (
            f" and {len(strays) - 1} after it" if len(strays) > 1 else "")


def brought(root, head, logged):
    """True when `head` is the commit `finish` logged, brought up to
    date with main and nothing else: a merge of that commit, first,
    with a commit of main, that holds just what git's own merge of
    the two gives."""
    parents = repo.parents(root, head)
    return (len(logged) >= 7 and len(parents) == 2
            and parents[0].startswith(logged)
            and not repo.lacks(root, f"origin/{repo.MAIN}", parents[1])
            and repo.merges_to(root, head, *parents))


def owners(root, paths, fork=""):
    """The modules that own the paths a branch changed, each with its
    done-check, in the modules' order, and any that owned one where
    the branch left main and has no doc here. A path counts for the
    module that owns it as the docs here say, and for the one that
    owned it at that fork: a branch cannot take a file out of its
    module's proof by rewriting who owns it."""
    here = plan.read(root)
    sets = [{module.name: {"files": module.files}
             for module in here.modules}]
    if fork:
        sets.append({module.name: {"files": module.files} for module in
                     plan.read(repo.At(root, fork)).modules})
    names = {docs_check.owner(modules, path)
             for modules in sets for path in paths} - {None}
    return [(module.name, module.done_check) for module in here.modules
            if module.name in names], sorted(names - set(here.named))
