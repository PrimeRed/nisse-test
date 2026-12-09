"""The docs check: it holds a project's docs to their format.

It changes no file of the project. Every finding names the file, the
rule and the fix, so a rule need not be read before it is met.
`nisse check` runs it. Run alone, it takes the project's folder:

    python3 tools/nisse/docs_check.py [folder]

The format is the nisse's own unless docs/NISSE.md names the
project's: `sections`, `extra_sections`, `limits`, `module_docs`.
"""

import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import namedtuple
from pathlib import Path
from urllib.parse import unquote

STATES = ["stub", "designed", "approved", "building", "built", "parked"]
APPROVED = ["approved", "building", "built"]
KINDS = ["design", "build", "fix", "pin", "garden", "release"]
SECTIONS = ["Purpose", "Behaviour", "Interface", "Acceptance", "Decisions",
            "Map", "Open questions", "Built"]
SETTINGS = ["name", "setup", "quick_check", "full_check", "screenshot",
            "sensitive", "extra_sections", "sections", "limits",
            "module_docs"]
# In KB of 1000 bytes, or in lines. `module` is every module doc, and
# `must-read` is CLAUDE.md, docs/RULES.md and one module doc together.
LIMITS = {"CLAUDE.md": "200 lines", "docs/PLAN.md": "12 KB",
          "docs/ARCHITECTURE.md": "16 KB", "docs/RULES.md": "8 KB",
          "docs/NISSE.md": "4 KB", "module": "24 KB", "must-read": "40 KB"}

# Each field of a module doc, and what goes there.
FIELDS = {
    "module": "its short name, the same as the file's",
    "state": "one of " + ", ".join(STATES),
    "kind": "one of the project's own kinds",
    "phase": "the number of its phase in docs/PLAN.md",
    "order": "its place within the phase, a number",
    "depends": "the modules it builds on, as `[a, b]` or `[]`",
    "files": "globs for the files it owns, as `[src/x/**, tests/x/**]`",
    "sources": "its part of the shelf, as `[docs/sources/plan.md#part]` "
               "or `[]`",
    "connectors": "the connected accounts a helper may use here, as "
                  "`[name]` or `[]`",
    "done_check": "the one command that proves it, run by CI",
    "review": "`true` or `false`",
    "slices": "one line for each slice",
}
SLICE = {
    "id": "a number of its own",
    "kind": "one of " + ", ".join(KINDS),
    "title": "what the slice lands, in double quotes",
    "size": "S, M or L",
    "state": "todo, landed or deferred",
}

SHAPE = ("Front matter is lines of `name: value` between two lines of "
         "`---`. A list is `[a, b]`, and each slice is a line under "
         "`slices:`, as `  - {id: 1, kind: build, title: \"what it lands\", "
         "size: S, state: todo}`")
STATE_RULE = ("A module is `built` when every slice has landed, and "
              "`building` once a build slice has. Before that it is `stub`, "
              "`designed` or `approved`, and no longer `stub` once a design "
              "slice has landed. In a run, `nisse finish` writes these "
              "states")
QUESTION = """Write each open question as:
    ### <the question>
    - <the recommended answer> (recommended): <why>
    - <another answer>
    - Blocks the build: <yes or no>
    - Can be undone: <yes or no>
    - Decides: <who answers>
  Two to four answers. A line `Decided: <answer>, by <whom>, <when>` under
  the heading closes it. A section with nothing open says `None.` and no
  more"""
RAISE = "Only the owner raises a cap, under `limits` in docs/NISSE.md"
CUT = ("Cut it to what its readers need, and move what is reference to "
       "the shelf, docs/sources/, with a pointer. " + RAISE)

FENCE = re.compile(r"^(`{3,}|~{3,}).*?(?:^\1[^\n]*$|\Z)", re.M | re.S)
SPAN = re.compile(r"`[^`]+`")
LINK = re.compile(r"\[[^\]]*\]\(\s*(?:<([^>\n]*)>|([^)\s]+))[^)]*\)")
SLOT = re.compile(r"\bTODO\b|(?i:\b(?:TBD|FIXME|XXX)\b)")
ENTRY = re.compile(r"([a-z_]+):(?:\s+(.*))?$")
ITEM = re.compile(r"\s+-\s+(.*)$")
NUMBER = re.compile(r"[0-9]{1,9}")      # What int() reads, and no more.
BY_HAND = re.compile(r"(?i)(?:^|[.;:]\s+)(?:to try )?by hand\.?\s*$")

Finding = namedtuple("Finding", "file rule fix warning")


def listed(words, last="and"):
    words = [f"`{word}`" for word in words]
    return f" {last} ".join(filter(None, [", ".join(words[:-1]), words[-1]]))


def present(path, test=Path.exists):
    """`test(path)`, and False for a path that cannot even be asked about."""
    try:
        return test(path)
    except (OSError, ValueError):
        return False


def words(value):
    """True for a list of plain words, as `[a, b]` is read."""
    return isinstance(value, list) and all(
        isinstance(word, str) for word in value)


# Front matter: a small fixed subset of YAML, read with no library.

def split(text, mark):
    """Cut `text` at each `mark` that is not inside double quotes."""
    parts, start, quoted = [], 0, False
    for at, char in enumerate(text):
        if char == '"' and text[at - 1:at] != "\\":
            quoted = not quoted
        elif char == mark and not quoted:
            parts.append(text[start:at])
            start = at + 1
    return parts + [text[start:]]


def uncomment(line):
    """The line without a `# comment` at its end."""
    parts = split(line, "#")
    for at, part in enumerate(parts[:-1]):
        if not part or part[-1].isspace():
            return "#".join(parts[:at + 1])
    return line


def scalar(text):
    text = text.strip()
    if len(text) > 1 and text[0] == text[-1] == '"':
        return text[1:-1].replace('\\"', '"')
    return text


def value(text):
    """A word, a `[list]` or a `{map}`. Every leaf is a string."""
    text = text.strip()
    if text[:1] == "[" and text[-1:] == "]":
        return [scalar(part) for part in split(text[1:-1], ",")
                if part.strip()]
    if text[:1] == "{" and text[-1:] == "}":
        pairs = [part.partition(":") for part in split(text[1:-1], ",")
                 if part.strip()]
        if not all(colon for _, colon, _ in pairs):
            raise ValueError(text)
        return {key.strip(): scalar(word) for key, _, word in pairs}
    return scalar(text)


def read(text):
    """A doc's front matter, the text below it, and what cannot be read.

    A doc with no front matter at all gives None for its fields.
    """
    lines = [line.rstrip() for line in text.lstrip("\ufeff").split("\n")]
    if lines[0] != "---" or "---" not in lines[1:]:
        return None, text, ["it has no front matter"]
    end = lines.index("---", 1)
    fields, problems, items = {}, [], None
    for number, line in enumerate(lines[1:end], 2):
        line = uncomment(line).rstrip()
        entry, item = ENTRY.match(line), ITEM.match(line)
        try:
            if not line:
                continue
            if entry and entry.group(1) in fields:
                problems.append(f"line {number} gives `{entry.group(1)}` "
                                "a second time")
            elif entry and not entry.group(2):
                fields[entry.group(1)] = items = []
            elif entry:
                fields[entry.group(1)], items = value(entry.group(2)), None
            elif item and items is not None:
                items.append(value(item.group(1)))
            else:
                raise ValueError(line)
        except ValueError:
            problems.append(f"line {number} cannot be read: `{line.strip()}`")
    return fields, "\n".join(lines[end + 1:]), problems


# The body: sections, numbered lines, links.

def blank(code, text):
    """The text with every match of `code` emptied, line for line."""
    return code.sub(lambda found: "\n" * found.group().count("\n"), text)


def sections(body):
    """Each `## ` heading outside a code block, with the text under it.

    A number before the title, as in `## 4. Acceptance`, is dropped.
    """
    found = []
    for line, bare in zip(body.split("\n"), blank(FENCE, body).split("\n")):
        heading = re.match(r"## (?:\d+\. )?(.+)", bare)
        if heading:
            found.append([heading.group(1).strip(), []])
        elif found:
            found[-1][1].append(line)
    return [(title, "\n".join(lines).strip()) for title, lines in found]


def numbered(text):
    """Each numbered line of a section, up to the blank line that ends it."""
    return [(int(number), line.split("\n\n")[0]) for number, line in
            re.findall(r"^(\d+)\. (.*?)(?=^\d+\. |\Z)", text, re.M | re.S)]


def anchors(text):
    """The names a link can give after `#`, as GitHub makes them."""
    found, seen = [], {}
    for title in re.findall(r"^#{1,6} +(.+?)[ #]*$", blank(FENCE, text),
                            re.M):
        title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title)
        name = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        seen[name] = seen.get(name, -1) + 1
        found.append(f"{name}-{seen[name]}" if seen[name] else name)
    return found


def names_a_check(root, name):
    """True for a file in the project, or for a name inside one.

    `tests/test_a.py`, `tests/test_a.py::test_b` and `tests.test_a.B.test_c`
    are all read: the leading part is the file, and the rest are names
    that file holds.
    """
    path, *inside = name.split("::")
    tries = []
    try:
        if re.fullmatch(r"[\w.-]+(/[\w.-]+)*", path) and ".." not in path:
            tries.append((root / path, inside))
        if re.fullmatch(r"[\w-]+(\.[\w-]+)+", path):
            parts = path.split(".")
            for cut in range(len(parts), 0, -1):
                stem = root.joinpath(*parts[:cut])
                if stem.parent.is_dir():
                    tries += [(file, parts[cut:] + inside)
                              for file in sorted(stem.parent.iterdir())
                              if file.stem == stem.name]
        for file, inside in tries:
            if file.is_file() and all(inside):
                text = file.read_text(encoding="utf-8", errors="replace")
                if all(re.search(rf"\b{re.escape(word)}\b", text)
                       for word in inside):
                    return True
    except (OSError, ValueError):
        pass
    return False


# Who owns a file, and what a branch changed.

def matches(glob, path):
    pattern = re.escape(glob).replace(r"\*\*/", "(?:.*/)?")
    pattern = pattern.replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.fullmatch(pattern.replace(r"\?", "[^/]"), path) is not None


def owner(modules, path):
    """The module whose `files` claim `path`, or None.

    Where two globs match, the one with the longer fixed part before
    its first wildcard wins, and between equals the module that comes
    first by name. `modules` maps each name to its fields.
    """
    best, found = -1, None
    for name in sorted(modules):
        files = modules[name].get("files")
        for glob in files if words(files) else []:
            fixed = len(re.split(r"[*?]", glob)[0])
            if fixed > best and matches(glob, path):
                best, found = fixed, name
    return found


def changed_files(root, base="origin/main"):
    """The paths that differ from where the branch left `base`.

    Uncommitted work and new files count. None when the diff cannot
    be read, as when there is no `base`. Git works on a copy of its
    index, outside the project, so that asking changes nothing there.
    """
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
            names = git("diff", "--name-only", "--no-renames", "--relative",
                        "-z", fork)
            names += git("ls-files", "--others", "--exclude-standard", "-z")
    except OSError:
        return None
    return sorted(set(names.split("\0")) - {""})


class Check:
    """One pass over a project. `findings` is what it found."""

    def __init__(self, root, changed=None, index=None, base="origin/main"):
        self.root = Path(root).resolve()
        self.findings = []
        self.base, self.every = base, False
        if changed is None:
            changed = changed_files(self.root, base)
        if changed is None:
            self.every = True
            changed = [self.rel(path) for path in self.root.rglob("*")
                       if present(path, Path.is_file)
                       and not self.rel(path).startswith(".git/")]
        self.changed = sorted(changed)
        self.settings()
        self.modules, self.docs = {}, {}
        self.read_modules()
        for name in self.docs:
            self.module(name)
        self.ownership()
        self.sizes()
        if index:
            self.index(index)
        self.changed_docs()

    def rel(self, path):
        return path.relative_to(self.root).as_posix()

    def fail(self, file, rule, fix, warning=False):
        self.findings.append(Finding(file, rule, fix, warning))

    def data(self, file):
        """A file's bytes, by its path in the project, or none at all."""
        try:
            return (self.root / file).read_bytes()
        except (OSError, ValueError):
            return b""

    def text(self, file):
        return self.data(file).decode("utf-8", "replace")

    # The project's own format (docs/NISSE.md).

    def settings(self):
        file, fields = "docs/NISSE.md", {}
        if present(self.root / file, Path.is_file):
            fields, _, problems = read(self.text(file))
            for problem in problems:
                self.fail(file, problem, SHAPE)
        fields = fields or {}
        for name in fields:
            if name not in SETTINGS:
                self.fail(file, f"`{name}` is not a setting",
                          f"The settings are {listed(SETTINGS)}. Take it "
                          "out, or give it the name that was meant")
        self.sections = self.setting(
            fields, "sections", words, "a list, as `[Purpose, Design]`")
        self.own_sections = bool(self.sections)
        self.sections = self.sections or SECTIONS
        self.extra = self.setting(
            fields, "extra_sections", words, "a list, as `[Budget]`") or []
        self.folder = (self.setting(
            fields, "module_docs", lambda folder: isinstance(folder, str),
            "one folder, as `docs/modules`") or "docs/modules").strip("/")
        own = self.setting(
            fields, "limits", lambda limits: isinstance(limits, dict),
            "a map, as `{module: 40 KB}`") or {}
        self.limits = {}
        for key, limit in {**LIMITS, **own}.items():
            size = re.fullmatch(r"(\d+(?:\.\d+)?) ?(KB|lines)", limit)
            if key not in LIMITS and not present(self.root / key,
                                                 Path.is_file):
                self.fail(file, f"the limit for `{key}` is for no doc that "
                          "is there", "A limit is for a file, by its path "
                          "from the project's folder, or for `module` (every "
                          "module doc) or `must-read`")
                continue
            if not size:
                self.fail(file, f"the limit for `{key}` is `{limit}`",
                          "Give a number and `KB` or `lines`, as "
                          "`limits: {module: 40 KB, CLAUDE.md: 300 lines}`")
                if key not in LIMITS:
                    continue
                size = re.fullmatch(r"(.+) (.+)", LIMITS[key])
            number, unit = float(size.group(1)), size.group(2)
            self.limits[key] = (round(number * (1000 if unit == "KB" else 1)),
                                unit, f"{number:g} {unit}")

    def setting(self, fields, name, fits, shape):
        if name in fields and not fits(fields[name]):
            self.fail("docs/NISSE.md",
                      f"`{name}` is not {shape.split(',')[0]}",
                      f"Write it as {shape}")
            return None
        return fields.get(name)

    # Each module doc (acceptance 1, 3, 6).

    def read_modules(self):
        folder = self.root / self.folder
        if not present(folder, Path.is_dir):
            self.fail(self.folder, "the folder of module docs is not there",
                      "Module docs live in docs/modules/. A project that "
                      "keeps them elsewhere names the folder under "
                      "`module_docs` in docs/NISSE.md")
            return
        for path in sorted(folder.glob("*.md")):
            if path.name.lower() == "readme.md" or not present(
                    path, Path.is_file):
                continue
            fields, body, problems = read(self.text(self.rel(path)))
            for problem in problems:
                self.fail(self.rel(path), problem, SHAPE)
            self.docs[path.stem] = (self.rel(path), fields, body)
            self.modules[path.stem] = fields or {}

    def module(self, name):
        file, fields, body = self.docs[name]

        def fail(rule, fix):
            self.fail(file, rule, fix)

        def whole(word):
            return isinstance(word, str) and NUMBER.fullmatch(word)

        def text(word):
            return isinstance(word, str) and word != ""

        valid = {
            "module": lambda word: word == name, "kind": text,
            "state": lambda word: word in STATES,
            "phase": whole, "order": whole, "depends": words,
            "files": words, "sources": words, "connectors": words,
            "done_check": text,
            "review": lambda word: word in ("true", "false"),
            "slices": lambda rows: isinstance(rows, list) and rows != []
            and all(isinstance(row, dict) for row in rows),
        }
        if fields is None:      # No front matter: that is said already.
            return
        lacking = [field for field in FIELDS if field not in fields]
        if lacking:
            fail(f"its front matter lacks {listed(lacking)}",
                 "Add " + "; ".join(f"`{field}`, {FIELDS[field]}"
                                    for field in lacking))
        for field in fields:
            if field not in FIELDS and field != "approved":
                fail(f"`{field}` is not a field of a module doc",
                     f"The fields are {listed(FIELDS)}, and `approved` once "
                     "it is. Take it out, or give it the name that was meant")
            elif field in FIELDS and not valid[field](fields[field]):
                fail(f"its `{field}` is `{fields[field]}`"
                     if text(fields[field]) else
                     f"its `{field}` is empty or of the wrong shape",
                     f"`{field}` is {FIELDS[field]}")
        state = fields.get("state")
        if state in APPROVED and not re.fullmatch(
                r"\d{4}-\d\d-\d\d", str(fields.get("approved"))):
            fail(f"its state is `{state}` and `approved` gives no date",
                 "Add `approved: YYYY-MM-DD`, the day its last blocking "
                 "question was cleared")
        depends = fields.get("depends")
        for other in depends if words(depends) else []:
            if other == name or other not in self.docs:
                fail(f"it depends on `{other}`, which is not another module",
                     f"`depends` names modules by their docs in "
                     f"{self.folder}/. Name one that is there, or write "
                     f"its stub first")
        if valid["slices"](fields.get("slices")):
            self.slices(fail, state, fields["slices"])
        found = sections(body)
        self.headings(fail, [title for title, _ in found])
        for title, written in found:
            openings = ["Not designed yet.", "Draft."] * (
                state in ["designed"] + APPROVED)
            if title == "Built" and state in ("building", "built"):
                openings.append("Nothing yet.")
            for opening in openings:
                if written.startswith(opening):
                    fail(f"its state is `{state}` and its {title} section "
                         f"still opens \"{opening[:-1]}\"",
                         "Write the section. A module is `designed` when "
                         "every section is written, and each slice that "
                         "lands leaves its entry under Built")
        found = dict(found)
        if state == "built" and "Acceptance" in found:
            self.proofs(fail, found["Acceptance"])
        if "Open questions" in found:
            self.questions(fail, state, found["Open questions"])

    def slices(self, fail, state, slices):
        valid = {
            "id": NUMBER.fullmatch, "kind": KINDS.__contains__,
            "title": bool,
            "size": ["S", "M", "L"].__contains__,
            "state": ["todo", "landed", "deferred"].__contains__,
        }
        ids, bad = [row["id"] for row in slices if "id" in row], False
        for twice in sorted({one for one in ids if ids.count(one) > 1}):
            fail(f"two of its slices have the id {twice}",
                 "Give each slice a number of its own, counting up from 1")
            bad = True
        for row in slices:
            wrong = [key for key in SLICE if not valid[key](row.get(key, ""))]
            wrong += [key for key in row if key not in [*SLICE, "phase"]]
            if not NUMBER.fullmatch(row.get("phase", "0")):
                wrong.append("phase")
            if wrong:
                fail(f"slice {row.get('id', '?')} is wrong in "
                     f"{listed(wrong)}",
                     "A slice is `  - {id: 1, kind: build, title: \"what it "
                     "lands\", size: S, state: todo}`, with `phase: <n>` "
                     "added when it is not the module's own. "
                     + "; ".join(f"`{key}` is {SLICE[key]}" for key in SLICE))
                bad = True
        if bad:
            return
        landed = [row for row in slices if row["state"] == "landed"]
        if len(landed) == len(slices):
            fits = ["built"]
        elif any(row["kind"] == "build" for row in landed):
            fits = ["building"]
        elif any(row["kind"] == "design" for row in landed):
            fits = ["designed", "approved"]
        else:
            fits = ["stub", "designed", "approved"]
        if state in STATES and state not in fits + ["parked"]:
            fail(f"its state is `{state}`, and its slices make it "
                 f"{listed(fits, 'or')}",
                 f"Set `state:` to match, or put the slices' states right. "
                 f"{STATE_RULE}")

    def headings(self, fail, titles):
        def heading(title):
            if self.own_sections:
                return f"`## {title}`"
            return f"`## {self.sections.index(title) + 1}. {title}`"

        order = ", ".join(self.sections)
        for at, title in enumerate(self.sections):
            if title not in titles:
                fail(f"it has no {title} section",
                     f"Add the heading {heading(title)}"
                     + (f" after {self.sections[at - 1]}" if at else
                        " first") + f". A module doc has these sections, "
                     f"in this order: {order}")
        ours = [title for title in titles if title in self.sections]
        if ours != [title for title in self.sections if title in ours]:
            fail("its sections are out of order, or one comes twice",
                 f"Put them in this order, each once: {order}")
        for title in titles:
            if title not in self.sections + self.extra:
                fail(f"its section \"{title}\" is not one this project uses",
                     f"Fold it into one of: {order}. An extra section is "
                     "used only once the owner lists it under "
                     "`extra_sections` in docs/NISSE.md")

    def proofs(self, fail, text):
        """A built module's acceptance lines each name their check."""
        lines = numbered(text)
        if not lines:
            fail("it is `built` and its Acceptance section has no numbered "
                 "line", "Write each criterion as a numbered line, as "
                 "`1. WHEN ... SHALL ...`, and say in it how it is proved")
        for number, line in lines:
            proof = re.split(r"(?i)proved\s+by", line, maxsplit=1)[1:]
            checks = [word for code in SPAN.findall("".join(proof))
                      for word in code.strip("`").split()]
            if not BY_HAND.search(line) and not any(
                    names_a_check(self.root, word) for word in checks):
                fail(f"it is `built` and acceptance line {number} names "
                     "no check that exists",
                     "After the criterion write `Proved by` and its test "
                     "in backticks, as `tests.test_x.Class.test_name` or "
                     "`tests/test_x.py::test_name`. A line that only a "
                     "person can try ends with the sentence `By hand.` "
                     "instead")

    def questions(self, fail, state, text):
        lead, *questions = re.split(r"^### +", text, flags=re.M)
        if not questions and not lead.startswith(
                ("None", "Not designed yet.")):
            fail("its Open questions section holds text that is not a "
                 "question", QUESTION)
        for question in questions:
            title, _, rest = question.partition("\n")
            if re.search(r"^Decided:", rest, re.M):
                continue
            lines = [re.sub(r"\s+", " ", line) for line in
                     re.findall(r"^- (.+(?:\n  +.+)*)", rest, re.M)]
            flags = {key: line.split(":", 1)[1].strip().lower()
                     for line in lines
                     for key in ("Blocks the build", "Can be undone",
                                 "Decides") if line.startswith(key + ":")}
            answers = [line for line in lines
                       if line.split(":")[0] not in flags]
            lacks = []
            if not 2 <= len(answers) <= 4:
                lacks.append("two to four answers")
            if "(recommended)" not in "".join(answers[:1]):
                lacks.append("the recommended answer first, marked "
                             "(recommended)")
            for key in ("Blocks the build", "Can be undone"):
                if flags.get(key) not in ("yes", "no"):
                    lacks.append(f"`{key}: yes` or `no`")
            if not flags.get("Decides"):
                lacks.append("`Decides:` and who answers")
            if lacks:
                fail(f"its open question \"{title.strip()}\" lacks "
                     + "; ".join(lacks), QUESTION)
            elif state in APPROVED and flags["Blocks the build"] == "yes":
                fail(f"its state is `{state}` and the open question "
                     f"\"{title.strip()}\" blocks the build",
                     "A module is approved when no open question blocks "
                     "the build. Have the question answered, or set the "
                     "state to `designed`, or to `parked` when the "
                     "question came up while building")

    # A branch builds only on approved modules (acceptance 2).

    def ownership(self):
        early = {}
        for path in self.changed:
            name = owner(self.modules, path)
            if name and self.modules[name].get("state") not in APPROVED:
                early.setdefault(name, []).append(path)
        for name, paths in early.items():
            state = self.modules[name].get("state")
            more = f" and {len(paths) - 2} more" if len(paths) > 2 else ""
            self.fail(
                self.docs[name][0],
                f"{', '.join(paths[:2])}{more} changed, and the module that "
                f"owns {'it' if len(paths) == 1 else 'them'} is `{state}`",
                "Only a module that is approved, building or built is "
                "built on. Leave its files as they are on "
                f"{self.base}: its design, and the owner's answers, "
                "come first" + (
                    f". The diff against {self.base} could not be read, so "
                    "every file counts as changed: in CI, check out the "
                    "whole history (`fetch-depth: 0`)" if self.every else ""))

    # Sizes (acceptance 4).

    def sizes(self):
        def size(files, unit):
            data = [self.data(file) for file in files]
            if unit == "lines":
                return sum(len(part.splitlines()) for part in data)
            return sum(len(part) for part in data)

        def shown(used, unit):
            if unit == "lines":
                return f"{used} lines"
            # Rounded up, so that "over" never reads as equal.
            return f"{math.ceil(used / 100) / 10:.1f} KB"

        def cap(file, files, key, what, fix):
            most, unit, label = self.limits[key]
            used = size(files, unit)
            if used > most:
                self.fail(file, f"{what} {shown(used, unit)}, over the cap "
                          f"of {label}", fix)
            elif used * 10 >= most * 9:
                self.fail(file, f"{what} {shown(used, unit)} of a cap of "
                          f"{label}", "Nothing fails until it is over. "
                          + fix, warning=True)

        docs = [file for file, _, _ in self.docs.values()]
        for file in self.limits:
            if file not in docs + ["module", "must-read"]:
                if present(self.root / file, Path.is_file):
                    cap(file, [file], file, "it is", CUT)
        for file in docs:
            cap(file, [file], file if file in self.limits else "module",
                "it is", "Condense its Built entries, and move what is "
                "reference to the shelf with a pointer in its Map. "
                + RAISE + ", or splits a module")
        if docs:
            # Said once, for the largest module doc, on the largest part.
            unit = self.limits["must-read"][1]
            three = ["CLAUDE.md", "docs/RULES.md",
                     max(docs, key=lambda file: len(self.data(file)))]
            parts = ", ".join(f"{file} {shown(size([file], unit), unit)}"
                              for file in three)
            cap(max(three, key=lambda file: len(self.data(file))), three,
                "must-read", f"the must-read ({parts}) is",
                "A helper reads these three before it builds. Cut the "
                "largest of them. " + RAISE)

    # The generated index (acceptance 5).

    def index(self, write):
        file, wanted = "docs/INDEX.md", write(self.root)
        if not present(self.root / file, Path.is_file):
            self.fail(file, "it is not there", "Run `tools/nisse/nisse "
                      "index`, which writes it, and commit the file")
        elif self.text(file) != wanted:
            self.fail(file, "it is not what `nisse index` would write",
                      "Run `tools/nisse/nisse index` and commit the file. "
                      "It is generated: never edit it by hand")

    # Placeholders and links in the docs a branch changed (acceptance 7).

    def changed_docs(self):
        docs = {file for file, _, _ in self.docs.values()}
        for file in self.changed:
            ours = file == "CLAUDE.md" or file in docs or (
                file.startswith("docs/") and file.endswith(".md")
                and not file.startswith("docs/sources/")
                and file != "docs/INDEX.md")
            if not ours or not present(self.root / file, Path.is_file):
                continue
            prose = blank(SPAN, blank(FENCE, self.text(file)))
            slots = [str(number) for number, line in
                     enumerate(prose.split("\n"), 1) if SLOT.search(line)]
            if slots:
                self.fail(file, "a placeholder is left on line"
                          f"{'s' * (len(slots) > 1)} {', '.join(slots[:5])}"
                          + (" and further down" if len(slots) > 5 else ""),
                          "Write what belongs there. A slot from a template "
                          "reads `TODO:` and says what goes in its place. "
                          "Inside backticks the word is left alone")
            for link in LINK.finditer(prose):
                target = link.group(1) or link.group(2) or ""
                if not re.match(r"(?i)[a-z][a-z0-9+.-]*:|//", target):
                    self.link(file, target, Path(file).parent, "it links to")
            if file in docs:
                sources = self.modules[Path(file).stem].get("sources")
                for target in sources if words(sources) else []:
                    self.link(file, target, Path("."), "its `sources` name")

    def link(self, file, target, folder, what):
        path, _, section = unquote(target).partition("#")
        path = path.split("?")[0]
        there = self.root / file
        if path:
            there = self.root / (path.lstrip("/") if path.startswith("/")
                                 else folder / path)
        if not present(there):
            self.fail(file, f"{what} {target}, and there is no such file",
                      "Point it at a file that exists. A link's path "
                      "starts from the folder of the doc it is written in, "
                      "or with `/` from the project's folder, where a "
                      "`sources` entry always starts")
        elif section and there.suffix == ".md" and present(
                there, Path.is_file):
            names = anchors(self.text(there))
            if section not in names:
                self.fail(file, f"{what} {target}, and {there.name} has no "
                          f"section #{section}",
                          "After `#` goes a heading of that file in small "
                          "letters, with a hyphen for each space. "
                          + ("It has: " + ", ".join(names) if names else
                             "That file has no heading to point at"))


def check(root, changed=None, index=None, base="origin/main"):
    """Every finding in the project at `root`. No file there is changed.

    `changed` is the paths that differ from `base`; left out, git is
    asked, and when the diff cannot be read every file counts as
    changed. `index` is given the project's folder and returns the text
    `nisse index` would write to docs/INDEX.md; left out, the index is
    not checked.
    """
    return Check(root, changed, index, base).findings


def report(findings, most=36):
    """The lines to print, failures first, and the exit code.

    At most about `most` lines. A fix already given is not repeated.
    """
    failures = [found for found in findings if not found.warning]
    warnings = [found for found in findings if found.warning]
    lines, told, shown = [], {}, 0
    for found in failures + warnings:
        fix = f"{found.fix}."
        if found.fix in told:
            fix = f"as for {told[found.fix]}, above."
        entry = [f"{'warning: ' if found.warning else ''}{found.file}: "
                 f"{found.rule}.", *f"  Fix: {fix}".split("\n")]
        if lines and len(lines) + len(entry) > most:
            break
        told.setdefault(found.fix, found.file)
        lines += entry
        shown += 1
    if shown < len(findings):
        lines.append(f"... and {len(findings) - shown} more. Fix these and "
                     "run it again.")
    counts = [f"{len(group)} {word}" for group, word in
              ((failures, "to fix"), (warnings, "to watch")) if group]
    lines.append("docs check: " + (", ".join(counts) or "ok"))
    return lines, 1 if failures else 0


def main(argv=None):
    folder = (sys.argv[1:] if argv is None else argv) or ["."]
    lines, code = report(check(folder[0]))
    if hasattr(sys.stdout, "reconfigure"):      # An odd file name prints.
        sys.stdout.reconfigure(errors="replace")
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
