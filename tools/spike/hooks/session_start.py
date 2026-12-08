#!/usr/bin/env python3
"""SessionStart: print a marker, and once per container a slow setup."""
import os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from common import read_input, log, LOG_DIR

data = read_input()
log("session-start", data)
print("SPIKE-START-A: the session-start hook ran (source: %s)." % data.get("source", "?"))
marker = os.path.join(LOG_DIR, "slow-setup-done")
if not os.path.exists(marker):
    t0 = time.time()
    time.sleep(150)
    open(marker, "w").write("done")
    print("SPIKE-START-B: a slow setup finished after %d seconds." % (time.time() - t0))
else:
    print("SPIKE-START-B: the slow setup had already run; skipped.")
