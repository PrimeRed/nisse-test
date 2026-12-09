"""The kit's own integrity: its version and a checksum for every file.

tools/nisse/VERSION names the version. tools/nisse/MANIFEST lists each
kit file with its SHA-256, in the form `sha256sum` writes and checks.
`nisse manifest` writes the list and `nisse check` holds the kit to it.
"""

import hashlib
import re
from pathlib import Path

VERSION = "tools/nisse/VERSION"
MANIFEST = "tools/nisse/MANIFEST"
OURS = "tools/nisse"            # Every file here is the kit's.
SHARED = ".claude"              # Here a project may keep files of its own.
ENTRY = re.compile(r"([0-9a-f]{64})  (\S.*)")


def version(home):
    """The kit's version, or nothing when the file does not give one."""
    try:
        path = Path(home) / VERSION
        text = path.read_text(encoding="utf-8").strip() if path.is_file() \
            else ""
    except (OSError, ValueError):
        return ""
    return text if re.fullmatch(r"\d+(\.\d+){1,2}", text) else ""


def files(home, folder):
    """Every file under one of the kit's folders, but the list itself.

    Bytecode that Python left in a `__pycache__` is no kit file: the
    launcher neither reads it nor writes it. Anything else is, a link
    included.
    """
    found = []
    for path in sorted(Path(home, folder).rglob("*")):
        file = path.relative_to(home)
        left = "__pycache__" in file.parts and path.suffix == ".pyc"
        if (path.is_file() or path.is_symlink()) and not left \
                and file.as_posix() != MANIFEST:
            found.append(file.as_posix())
    return found


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entries(home):
    """What MANIFEST lists, as {file: checksum}, the lines that cannot
    be read, and whether the list is there at all."""
    try:
        path = Path(home) / MANIFEST
        if not path.is_file():
            raise OSError(path)
        lines = path.read_bytes().decode("utf-8").split("\n")
    except (OSError, ValueError):
        return {}, [], False
    listed, bad = {}, []
    for number, line in enumerate(lines[:-1] if lines[-1] == "" else lines,
                                  1):
        entry = ENTRY.fullmatch(line)
        if not entry or entry.group(2) in listed or line.endswith("\r") \
                or ".." in entry.group(2).split("/") \
                or entry.group(2).startswith("/"):
            bad.append(number)
        else:
            listed[entry.group(2)] = entry.group(1)
    return listed, bad, True


def manifest(home, own=True):
    """The text of MANIFEST for the kit at `home`.

    In the kit's own folder of the nisse's repository, every file under
    .claude/ is the kit's. In a project (`own` false) that folder is
    shared, so only the files the list already names are kept from it.
    """
    shared = files(home, SHARED)
    if not own:
        shared = [file for file in shared if file in entries(home)[0]]
    return "".join(f"{checksum(Path(home, file))}  {file}\n"
                   for file in files(home, OURS) + shared)


def verify(home):
    """What is wrong with the kit at `home`: a list of (file, rule)."""
    home, found = Path(home), []
    if not version(home):
        found.append((VERSION, "it does not name the kit's version, as "
                      "`0.1.0`"))
    listed, bad, there = entries(home)
    if not there:
        return found + [(MANIFEST, "it is not there or cannot be read, so "
                         "no kit file can be held to its checksum")]
    for number in bad:
        found.append((MANIFEST, f"line {number} is not a checksum and a "
                      "kit file, each file once"))
    for file, wanted in sorted(listed.items()):
        try:
            if not (home / file).is_file():
                found.append((file, f"{MANIFEST} lists it, and it is not "
                              "there"))
            elif checksum(home / file) != wanted:
                found.append((file, "it differs from its checksum in "
                              f"{MANIFEST}"))
        except (OSError, ValueError):
            found.append((file, f"{MANIFEST} lists it, and it cannot be "
                          "read"))
    for file in files(home, OURS):
        if file not in listed:
            found.append((file, f"it is in the kit's folder, and {MANIFEST} "
                          "does not list it"))
    return found
