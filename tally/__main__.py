"""Run Tally as `python3 -m tally`. See docs/modules/commands.md."""

import os
import sys

from tally.commands import main

sys.exit(main(sys.argv[1:], sys.stdout, sys.stderr, os.environ))
