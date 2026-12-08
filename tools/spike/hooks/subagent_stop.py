#!/usr/bin/env python3
"""SubagentStop: log what the hook is told about the subagent."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import read_input, log, record_facts

data = read_input()
entry = {"input_keys": sorted(data.keys()), "input": data}
for key in ("transcript_path", "agent_transcript_path"):
    if data.get(key):
        entry["record_" + key] = record_facts(data[key])
log("subagent-stop", entry)
