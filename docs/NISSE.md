---
name: Tally
setup: ""
quick_check: python3 -m unittest discover -s tests -t .
full_check: python3 -m unittest discover
screenshot: ""
sensitive: [tally/store.py]
extra_sections: []
---

# The nisse's settings

What stays the same from run to run. This file is the owner's: it
changes only with the owner present. What one run may do is in that
run's issue, not here.

- `screenshot`: the one command that takes the screenshots, where
  the project has something to look at. Empty where it has not.
- `sensitive`: the paths where a change is worth showing a coder,
  such as sign-in, payments, stored data and deletion.
- `extra_sections`: the extra sections this project's module docs use.

## Publishing

None. Tally is run from its own folder.

## Risky changes

Nobody yet.
