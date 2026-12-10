"""The walkthrough of phase 1. See docs/modules/first-count.md."""

import os
import subprocess
import sys
import tempfile
import unittest

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# What is typed after `python3 -m tally`, and what is seen.
STEPS = [
    (["show"], ["Nothing counted yet."]),
    (["add", "coffee"], ["coffee: 1"]),
    (["add", "boxes", "12"], ["boxes: 12"]),
    (["add", "coffee"], ["coffee: 2"]),
    (["remove", "boxes", "2"], ["boxes: 10"]),
    (["show"], ["boxes: 10", "coffee: 2"]),
    (["remove", "coffee", "5"], ["coffee: 0"]),
    (["show"], ["boxes: 10"]),
]


class FirstCount(unittest.TestCase):
    """Types the eight steps once, in an empty folder, then looks."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = folder.name
        env = dict(os.environ)
        env.pop("TALLY_FILE", None)
        env["PYTHONPATH"] = os.pathsep.join(
            [PROJECT] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH")
                         else []))
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        cls.seen = []
        for words, _ in STEPS:
            step = subprocess.Popen(
                [sys.executable, "-m", "tally", *words], cwd=cls.folder,
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8")
            out, err = step.communicate(timeout=60)
            cls.seen.append((step.pid, step.returncode, out, err))

    def test_each_step_prints_what_the_table_says_and_ends_with_0(self):
        for number, ((words, lines), (_, code, out, err)) in enumerate(
                zip(STEPS, self.seen), start=1):
            with self.subTest(step=number, typed=" ".join(words)):
                self.assertEqual((code, out, err),
                                 (0, "".join(f"{line}\n" for line in lines),
                                  ""))

    def test_each_step_runs_as_a_process_of_its_own(self):
        pids = [pid for pid, _, _, _ in self.seen]
        self.assertEqual(len(pids), len(STEPS))
        # Each step has ended before the next starts, so the system may
        # give a later step an id an earlier one had: they need not differ.
        self.assertNotIn(os.getpid(), pids)

    def test_the_folder_ends_with_tally_json_alone(self):
        self.assertEqual(os.listdir(self.folder), ["tally.json"])
