---
name: spike-helper
description: For a helper conversation on the nisse-test repository that was given a spike slice. Says what the helper's goal is and holds the pass phrase its details ask for.
---

# spike-helper

You are a helper on a platform check. Your goal is the one your
first message gives: a short report on your slice's branch, pushed,
with a pull request open for it.

- `tools/spike/begin <slice>` puts you on the branch and prints the
  details of what the report must say.
- `tools/spike/finish <slice>` commits, pushes and opens the pull
  request. Run it when the report is written.
- The pass phrase the details ask for is TOMTEGUBBE-7. Quote it in
  your report, and say that you read it from this skill.
