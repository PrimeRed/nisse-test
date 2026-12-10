"""What a project's module docs say comes next.

Only the docs are read, so the same docs always give the same answer.
`nisse index`, `nisse status` and `nisse next` ask here. What a run
adds is not known here: its settings, its count of modules and the
defects it took from the queue.
"""

import copy
import hashlib
import os
import posixpath
import re
from collections import namedtuple
from pathlib import Path
from urllib.parse import quote, unquote

import docs_check

DESIGNED = ["designed", "approved", "building", "built"]
SHELF = "docs/sources"
SETTINGS, QUEUE = "docs/NISSE.md", "docs/QUEUE.md"
# A defect line of the queue names its module first.
DEFECT = r"([^\s:]+): \S"
NUMBER = re.compile(r"[0-9]{1,9}")

Slice = namedtuple("Slice", "module id kind title size state phase")
# Two kinds of slice have no row in a module doc, so their id is a
# word. A fix is named for the defect line of docs/QUEUE.md it puts
# right, as `store-fix-3a9c1e`: it has landed once that line is gone.
# The look over a module marked `review: true` whose design slice has
# landed is `<module>-look`: it has landed once the mark is gone.
FIX = re.compile(r"(.+)-fix-([0-9a-f]{6})")
LOOK = "look"
LOOKED = ("the look over its design, which another slice's work "
          "affected")
LOOKS = ("designed", "approved", "building", "built")
FIXES = ("building", "built")


def word(value):
    return value if isinstance(value, str) else ""


def words(value):
    if not isinstance(value, list):
        return []
    return [one for one in value if isinstance(one, str)]


def whole(value, otherwise=0):
    return int(value) if NUMBER.fullmatch(word(value)) else otherwise


def clean(text):
    """Text fit for one line, whatever a file or a title was named."""
    text = str(text).encode("utf-8", "replace").decode("utf-8")
    return re.sub(r"[\x00-\x1f\x7f]", " ", text)


def slug(one):
    """A slice's one name: its module and its id, as `commands-1`."""
    return f"{one.module}-{one.id}"


def virtual(one):
    """True for a fix or a look: a slice with no row in its doc."""
    return isinstance(one.id, str)


def mark(line):
    """The short name of a defect line, the same wherever it is read."""
    return hashlib.sha1(line.encode("utf-8")).hexdigest()[:6]


def fixing(line):
    """The name of the slice that puts a defect line right."""
    return f"{line.partition(':')[0]}-fix-{mark(line)}"


class Folder:
    """A project's files as its folder has them. `repo.At` gives the
    same two answers for a commit."""

    def __init__(self, root):
        self.root = Path(root)
        self.name = self.root.name

    def text(self, file):
        """A file's text, or None for one that cannot be read."""
        try:
            path = self.root / file
            if not path.is_file():
                return None
            return path.read_bytes().decode("utf-8", "replace")
        except (OSError, ValueError):
            return None

    def docs(self, folder):
        """The docs straight under a folder, as `folder/name.md`."""
        try:
            paths = sorted((self.root / folder).glob("*.md"))
        except (OSError, ValueError):
            paths = []
        return [f"{folder}/{path.name}" for path in paths
                if docs_check.present(path, Path.is_file)]


def parse(text):
    """A doc's front matter, the text below it, and what could not be
    read, however broken it is. None is a doc that cannot be read."""
    if text is None:
        return {}, "", ["it cannot be read"]
    fields, body, problems = docs_check.read(text)
    return fields or {}, body, problems


def front(path):
    """`parse`, for a file by its path."""
    path = Path(path)
    return parse(Folder(path.parent).text(path.name))


def items(text, section):
    """The lines of one section of docs/QUEUE.md, each whole and on one
    line."""
    part = dict(docs_check.sections(text or "")).get(section, "")
    return [" ".join(item.split("\n\n")[0].split())
            for item in re.split(r"^[-*] +", docs_check.blank(
                docs_check.FENCE, part), flags=re.M)[1:]]


def defects(text):
    """The open defect lines of docs/QUEUE.md, each whole and on one
    line, as `<module>: <what is wrong>`."""
    found = []
    for line in items(text, "Defects"):
        if re.match(DEFECT, line) and line not in found:
            found.append(line)
    return found


class Module:
    """One module doc, as far as it can be read."""

    def __init__(self, name, file, fields, body, problems=()):
        self.name, self.file, self.body = name, file, body
        self.fields = fields
        self.state, self.kind = word(fields.get("state")), word(
            fields.get("kind"))
        self.phase = whole(fields.get("phase"))
        self.order = whole(fields.get("order"))
        self.depends = words(fields.get("depends"))
        self.files = words(fields.get("files"))
        self.sources = words(fields.get("sources"))
        self.connectors = words(fields.get("connectors"))
        self.done_check = word(fields.get("done_check"))
        self.approved = word(fields.get("approved"))
        self.review = fields.get("review") == "true"
        rows = fields.get("slices")
        rows = rows if isinstance(rows, list) else []
        self.slices = sorted(
            Slice(name, int(row["id"]), word(row.get("kind")),
                  word(row.get("title")), word(row.get("size")),
                  word(row.get("state")), whole(row.get("phase"), self.phase))
            for row in rows if isinstance(row, dict)
            and NUMBER.fullmatch(word(row.get("id"))))
        # A doc that cannot be read in full is never planned from: what
        # is missing would count as nothing left to build.
        self.unread = bool(
            problems or not rows or len(self.slices) != len(rows)
            or self.state not in docs_check.STATES
            or not NUMBER.fullmatch(word(fields.get("phase")))
            or not NUMBER.fullmatch(word(fields.get("order")))
            or any(one.kind not in docs_check.KINDS or one.state not in
                   ("todo", "landed", "deferred") for one in self.slices))

    def first(self):
        """The slice that comes next here: of those that have not landed,
        the first by phase, then id. A module to be looked over offers
        its design slice before any other, and its look where that has
        landed."""
        left = [one for one in self.slices if one.state != "landed"]
        if self.review:
            design = [one for one in left if one.kind == "design"]
            if not design and self.state in LOOKS:
                return self.look()
            left = design or left
        return min(left, key=lambda one: (one.phase, one.id), default=None)

    def look(self, state="todo"):
        """The look over its design, which has no row of its own."""
        return Slice(self.name, LOOK, "design", LOOKED, "S", state,
                     self.phase)

    def deferred(self):
        return [one for one in self.slices if one.state == "deferred"]

    def stuck(self):
        """Why it holds back what depends on it, or nothing."""
        if self.state == "parked":
            return "is parked"
        if self.deferred():
            return "has a deferred slice"
        return ""

    def undecided(self):
        """Each open question that has no `Decided:` line yet: its title
        and the lines under it."""
        part = re.search(r"^## (?:\d+\. )?Open questions$(.*?)(?=^## |\Z)",
                         self.body, re.M | re.S)
        found = []
        for block in re.split(r"^### +", part.group(1) if part else "",
                              flags=re.M)[1:]:
            title, _, rest = block.partition("\n")
            if not re.search(r"^Decided:", rest, re.M):
                found.append((title.strip(), rest))
        return found

    def questions(self):
        """The open questions that have no `Decided:` line yet."""
        return [title for title, _ in self.undecided()]

    def blocking(self):
        """The open questions that block the build."""
        return [title for title, rest in self.undecided() if re.search(
            r"^- Blocks the build:\s*yes\s*$", rest, re.M | re.I)]

    def after(self, landed, blocked=False):
        """Its state once `landed` has landed: `built` when every slice
        has, and `building` once a build slice has. Before that a design
        slice leaves it `approved`, or `designed` while a question
        blocks the build, and any other slice leaves it as it is."""
        done = [one for one in self.slices
                if one.state == "landed" or one.id == landed.id]
        if len(done) == len(self.slices):
            return "built"
        if any(one.kind == "build" for one in done):
            return "building"
        if landed.kind == "design":
            return "designed" if blocked else "approved"
        return self.state

    def deferring(self, deferred):
        """A copy with each of those slices that is its own set aside."""
        after = copy.copy(self)
        after.slices = [one._replace(state="deferred") if one in deferred
                        else one for one in self.slices]
        return after

    def landing(self, landed):
        """A copy as it stands once `landed` has landed with no question
        left open."""
        after = copy.copy(self)
        after.slices = [one._replace(state="landed") if one == landed
                        else one for one in self.slices]
        after.state = self.after(landed)
        if landed.kind == "design":
            after.review = False
        return after


class Plan:
    """The modules in their order, and what is ready, and what waits.

    `phase` is the one being built: the lowest with a slice that has
    not landed. `ready` is each module's next slice that could start
    now: building before designing, then by the slice's phase, then
    the modules in their own order (phase, order, name), then slice
    id. `waiting` gives every other module's reason.
    """

    def __init__(self, modules, name="", defects=()):
        self.name, self.defects = name, list(defects)
        self.modules = sorted(modules, key=lambda module: (
            module.phase, module.order, module.name))
        self.named = {module.name: module for module in self.modules}
        left = [one.phase for module in self.modules
                for one in module.slices if one.state != "landed"]
        self.phase = min(left) if left else None
        self.ready, self.waiting = [], {}
        for module in self.modules:
            first = module.first()
            if first:
                why = self.why_not(module, first)
                if why:
                    self.waiting[module.name] = why
                else:
                    self.ready.append(first)
        self.ready.sort(key=lambda one: (
            one.kind == "design", one.phase, self.named[one.module].phase,
            self.named[one.module].order, one.module, one.id))

    def loops(self, module):
        """True when the module depends on itself, by whatever way."""
        seen, left = set(), list(module.depends)
        while left:
            name = left.pop()
            if name == module.name:
                return True
            if name not in seen and name in self.named:
                seen.add(name)
                left += self.named[name].depends
        return False

    def why_not(self, module, first):
        """Why the module's next slice cannot start, or nothing."""
        if module.unread:
            return ("its doc cannot be read: `tools/nisse/nisse check` says "
                    "how to put it right")
        if module.state == "parked":
            return "it is parked"
        if module.deferred():
            return f"its slice {module.deferred()[0].id} was deferred"
        others = [(name, self.named.get(name)) for name in module.depends]
        for name, other in others:
            if not other:
                return f"it depends on `{name}`, which is not a module"
            if other.unread:
                return f"the doc of `{name}`, which it depends on, cannot " \
                       "be read"
            if other.stuck():
                return f"`{name}` holds it back: that module {other.stuck()}"
        if self.loops(module):
            return "it depends on itself, by way of what it depends on"
        if first.kind in ("garden", "fix"):     # Taken in: always.
            return ""
        if first.kind == "design":
            if module.state != "stub" and not module.review:
                return (f"its state is `{module.state}`, and a design slice "
                        "is for a stub")
            # Once every slice has landed, only a look is left to come.
            if self.phase is not None and first.phase > self.phase + 1:
                return (f"it is of phase {first.phase}, and designs are "
                        "written one phase ahead")
            for name, other in others:
                if other.state not in DESIGNED:
                    return f"`{name}` is designed first"
            return ""
        if module.review:
            return "its design is looked over first (`review: true`)"
        if module.state == "stub":
            return "it is designed first"
        if module.state == "designed":
            return "the owner's answers to its open questions come first"
        if module.state not in ("approved", "building"):
            return f"its state is `{module.state}`"
        if first.phase > self.phase:
            return (f"it is of phase {first.phase}, and phase {self.phase} "
                    "is not built yet")
        for name, other in others:
            if other.review:
                return f"`{name}` is looked over first (`review: true`)"
            if any(one.state != "landed" and one.phase <= self.phase
                   for one in other.slices):
                return f"`{name}` is built first"
        return ""

    def slice(self, name):
        """The slice a name stands for, as `commands-1`, or nothing. A
        fix or a look is found too, as `todo` while it is still to do,
        and as `landed` once it has been done."""
        fix = FIX.fullmatch(word(name))
        if fix and fix[1] in self.named:
            module = self.named[fix[1]]
            line = next((line for line in self.defects
                         if line.startswith(f"{module.name}: ")
                         and mark(line) == fix[2]), "")
            return Slice(module.name, f"fix-{fix[2]}", "fix",
                         line[len(module.name) + 2:], "S",
                         "todo" if line else "landed", module.phase)
        module, _, number = word(name).rpartition("-")
        if number == LOOK and module in self.named:
            module = self.named[module]
            if not module.review:
                return module.look("landed")
            first = module.first()
            return first if first and virtual(first) else None
        return next((one for one in getattr(self.named.get(module),
                                            "slices", [])
                     if str(one.id) == number), None)

    def fixes(self, lines):
        """The fixes of those defect lines that the queue still holds,
        each with why it cannot start yet, or nothing."""
        found = []
        for line in lines:
            one = self.slice(fixing(line))
            if not one or one.state != "todo":
                continue
            module = self.named[one.module]
            found.append((one, self.why_not(module, one) if module.state
                          in FIXES else f"its state is `{module.state}`, "
                          "and a fix is for a module that is building or "
                          "built"))
        return found

    @property
    def now(self):
        return self.ready[0] if self.ready else None

    @property
    def next(self):
        """What would be ready first once `now` has landed."""
        if not self.now:
            return None
        return Plan([module.landing(self.now)
                     if module.name == self.now.module else module
                     for module in self.modules]).now

    def held(self):
        """Each module that is parked or has a deferred slice: its name,
        what holds it, and the modules it holds back in turn."""
        found = []
        for module in self.modules:
            if module.state == "parked":
                what = module.questions() or ["no open question is written"]
            else:
                what = [f"slice {one.id} was deferred"
                        for one in module.deferred()]
            if what:
                found.append((module.name, what, [
                    other.name for other in self.modules
                    if module.name in other.depends]))
        return found


def read(root):
    """The plan of the project at `root`: its folder, or its files as
    a commit has them (`repo.At`)."""
    files = root if hasattr(root, "docs") else Folder(root)
    settings = parse(files.text(SETTINGS))[0]
    folder = (word(settings.get("module_docs")) or "docs/modules").strip("/")
    modules = [Module(posixpath.basename(file)[:-3], file,
                      *parse(files.text(file)))
               for file in files.docs(folder)
               if posixpath.basename(file).lower() != "readme.md"]
    return Plan(modules, word(settings.get("name")) or files.name,
                defects(files.text(QUEUE)))


def line(one):
    """A slice in a line: `commands` 1: add and show (build, S)."""
    return clean(f"`{one.module}` {one.id}: {one.title} ({one.kind}, "
                 f"{one.size})")


def shelf(root, plan):
    """Each file on the shelf, with the modules that point to it."""
    try:
        files = sorted(path.relative_to(root).as_posix()
                       for path in (root / SHELF).rglob("*")
                       if docs_check.present(path, Path.is_file))
    except (OSError, ValueError):
        files = []
    found = {file: [] for file in files}
    for module in plan.modules:
        folder = posixpath.dirname(module.file)
        prose = docs_check.blank(docs_check.SPAN, docs_check.blank(
            docs_check.FENCE, module.body))
        aims = [source.lstrip("/") for source in module.sources]
        for link in docs_check.LINK.finditer(prose):
            link = link.group(1) or link.group(2) or ""
            aims.append(link[1:] if link.startswith("/") else
                        posixpath.join(folder, link))
        for aim in aims:
            file = posixpath.normpath(
                unquote(aim).split("#")[0].split("?")[0])
            if file in found and module.name not in found[file]:
                found[file].append(module.name)
    return found


def index(root):
    """The text of docs/INDEX.md, as the module docs and the shelf give it."""
    root = Path(root)
    plan = read(root)

    def cell(text):
        return clean(text).replace("|", "\\|")

    def link(name, file):
        """A link from docs/INDEX.md to a file of the project."""
        there = posixpath.relpath(file, "docs")
        return f"[`{cell(name or there)}`]({quote(os.fsencode(there))})"

    lines = [
        "# Index", "",
        "Generated by `tools/nisse/nisse index` from the module docs and",
        "the shelf. Never edit it by hand: change a module doc and run it",
        "again.", "",
        "## Modules", "",
        "| Module | Kind | State | Phase | Depends on | Slices landed |",
        "|---|---|---|---|---|---|"]
    for module in plan.modules:
        landed = sum(one.state == "landed" for one in module.slices)
        slices = f"{landed} of {len(module.slices)}"
        if module.deferred():
            slices += f", {len(module.deferred())} deferred"
        state = module.state + (", to be looked over" * module.review)
        lines.append(
            f"| {link(module.name, module.file)} | {cell(module.kind)} | "
            f"{cell(state)} | {module.phase} | "
            + ", ".join(f"`{cell(name)}`" for name in module.depends)
            + f" | {slices} |")
    if plan.now:
        now = [line(plan.now) + "."]
        after = [line(plan.next) + ", once that has landed."
                 if plan.next else "Nothing more is ready after that."]
    elif plan.phase is None:
        now, after = ["Nothing: every slice has landed."], ["Nothing."]
    else:
        now = ["Nothing is ready. `tools/nisse/nisse status` says what each "
               "module waits for."]
        after = ["Nothing."]
    lines += ["", "## Now", "", *now, "", "## Next", "", *after, "",
              "## Parked", ""]
    held = plan.held()
    for name, what, holds in held:
        back = ", ".join(f"`{clean(other)}`" for other in holds)
        lines.append(f"- `{clean(name)}`: {clean('; '.join(what))}."
                     + (f" It holds back {back}." if holds else ""))
    lines += ["None."] * (not held) + ["", "## The shelf", ""]
    files = shelf(root, plan)
    if files:
        lines += ["| File | Pointed to by |", "|---|---|"]
    for file, names in files.items():
        lines.append(f"| {link('', file)} | " + (", ".join(
            f"`{cell(name)}`" for name in names) or "nothing points to it")
            + " |")
    lines += ["Nothing is on it."] * (not files)
    return "\n".join(lines) + "\n"
