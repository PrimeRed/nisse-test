"""Shared by the spike hooks: read the hook's input and log it."""
import json, os, sys, time

LOG_DIR = "/tmp/spike-hooks"


def read_input():
    raw = sys.stdin.read()
    try:
        return json.loads(raw) if raw.strip() else {}
    except ValueError:
        return {"_unparsed": raw[:2000]}


def log(name, entry):
    os.makedirs(LOG_DIR, exist_ok=True)
    entry = dict(entry)
    entry["_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(os.path.join(LOG_DIR, name + ".jsonl"), "a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")


def record_facts(path):
    """Can this process read the conversation record at path?"""
    facts = {"path": path, "exists": False, "readable": False}
    if not path:
        return facts
    facts["exists"] = os.path.exists(path)
    try:
        with open(path) as f:
            lines = f.readlines()
        facts["readable"] = True
        facts["lines"] = len(lines)
        facts["bytes"] = sum(len(x) for x in lines)
    except OSError as e:
        facts["error"] = str(e)
    return facts
