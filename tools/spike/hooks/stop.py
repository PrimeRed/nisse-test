#!/usr/bin/env python3
"""Stop: on a nisse/ branch, block until the work is pushed and a
pull request is open. Give up after four blocks."""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import read_input, log, record_facts, LOG_DIR

REPO = "PrimeRed/nisse-test"


def run(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


data = read_input()
entry = {"input_keys": sorted(data.keys()), "input": data}
entry["record"] = record_facts(data.get("transcript_path"))
os.chdir(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".")
_, branch, _ = run("git", "rev-parse", "--abbrev-ref", "HEAD")
entry["branch"] = branch
if not branch.startswith("nisse/"):
    entry["decision"] = "not a nisse branch: nothing to do"
    log("stop", entry)
    sys.exit(0)

reasons = []
_, dirty, _ = run("git", "status", "--porcelain")
if dirty:
    reasons.append("there are uncommitted changes")
code, ahead, _ = run("git", "rev-list", "--count", "origin/%s..HEAD" % branch)
if code != 0:
    reasons.append("the branch is not pushed")
elif ahead != "0":
    reasons.append("%s commit(s) are not pushed" % ahead)
code, out, err = run("gh", "api", "repos/%s/pulls?state=open&head=PrimeRed:%s" % (REPO, branch))
entry["gh"] = {"code": code, "err": err[:300]}
try:
    if code != 0 or not json.loads(out):
        reasons.append("no pull request is open for %s" % branch)
except ValueError:
    reasons.append("the pull request could not be read")

count_file = os.path.join(LOG_DIR, "stop-blocks")
blocks = int(open(count_file).read()) if os.path.exists(count_file) else 0
if reasons and blocks < 4:
    open(count_file, "w").write(str(blocks + 1))
    entry["decision"] = "block %d" % (blocks + 1)
    entry["reasons"] = reasons
    log("stop", entry)
    print(json.dumps({"decision": "block", "reason":
        "SPIKE-STOP-HOOK: you may not end your turn yet: " + "; ".join(reasons) +
        ". Push the branch and open the pull request first."}))
    sys.exit(0)
entry["decision"] = "allow" if not reasons else "gave up after 4 blocks"
entry["reasons"] = reasons
log("stop", entry)
