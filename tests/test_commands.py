"""The tests of commands. See docs/modules/commands.md, Acceptance."""

import io
import os
import tempfile
import unittest

from tally import commands, store

TRY = ("Try: add <name> [<n>], remove <name> [<n>], show or reset\n")


class InAFolder(unittest.TestCase):
    """Gives each test an empty folder, and a tally file path in it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.path = os.path.join(self.folder, "tally.json")
        self.env = {"TALLY_FILE": self.path}

    def run_tally(self, *words, env=None):
        """Run `tally <words>`; give the exit code, out and err."""
        out, err = io.StringIO(), io.StringIO()
        code = commands.main(list(words), out, err,
                             self.env if env is None else env)
        return code, out.getvalue(), err.getvalue()

    def write(self, text):
        with open(self.path, "w", encoding="utf-8") as file:
            file.write(text)

    def read(self):
        with open(self.path, encoding="utf-8") as file:
            return file.read()


class Add(InAFolder):

    def test_add_counts_one_and_prints_the_new_count(self):
        self.assertEqual(self.run_tally("add", "coffee"),
                         (0, "coffee: 1\n", ""))
        self.assertEqual(self.run_tally("add", "coffee"),
                         (0, "coffee: 2\n", ""))

    def test_add_with_a_number_counts_that_many(self):
        self.assertEqual(self.run_tally("add", "boxes", "12"),
                         (0, "boxes: 12\n", ""))
        self.assertEqual(self.run_tally("add", "boxes", "3"),
                         (0, "boxes: 15\n", ""))

    def test_add_leaves_the_other_names_alone(self):
        store.save(self.path, {"coffee": 2, "dog": 1})
        self.run_tally("add", "boxes", "4")
        self.assertEqual(store.load(self.path),
                         {"coffee": 2, "dog": 1, "boxes": 4})


class Show(InAFolder):

    def test_show_prints_every_count_in_order_of_name(self):
        store.save(self.path, {"coffee": 2, "boxes": 12, "dog": 1})
        self.assertEqual(self.run_tally("show"),
                         (0, "boxes: 12\ncoffee: 2\ndog: 1\n", ""))

    def test_an_empty_tally_shows_nothing_counted_yet(self):
        self.assertEqual(self.run_tally("show"),
                         (0, "Nothing counted yet.\n", ""))

    def test_show_changes_nothing(self):
        self.run_tally("show")
        self.assertFalse(os.path.exists(self.path))
        store.save(self.path, {"coffee": 2})
        before = self.read()
        self.run_tally("show")
        self.assertEqual(self.read(), before)


class Remove(InAFolder):

    def test_remove_takes_one_away_and_prints_the_new_count(self):
        store.save(self.path, {"coffee": 3})
        self.assertEqual(self.run_tally("remove", "coffee"),
                         (0, "coffee: 2\n", ""))
        self.assertEqual(store.load(self.path), {"coffee": 2})

    def test_remove_with_a_number_takes_that_many_away(self):
        store.save(self.path, {"boxes": 12})
        self.assertEqual(self.run_tally("remove", "boxes", "5"),
                         (0, "boxes: 7\n", ""))
        self.assertEqual(store.load(self.path), {"boxes": 7})

    def test_remove_stops_at_zero_and_the_name_leaves_the_tally(self):
        store.save(self.path, {"coffee": 2, "dog": 1})
        self.assertEqual(self.run_tally("remove", "coffee", "5"),
                         (0, "coffee: 0\n", ""))
        self.assertEqual(store.load(self.path), {"dog": 1})
        self.assertEqual(self.run_tally("remove", "dog"),
                         (0, "dog: 0\n", ""))
        self.assertEqual(store.load(self.path), {})

    def test_removing_a_name_never_counted_prints_zero(self):
        store.save(self.path, {"coffee": 2})
        before = self.read()
        self.assertEqual(self.run_tally("remove", "tea"),
                         (0, "tea: 0\n", ""))
        self.assertEqual(self.read(), before)

    def test_removing_from_no_file_creates_none(self):
        self.assertEqual(self.run_tally("remove", "tea"),
                         (0, "tea: 0\n", ""))
        self.assertEqual(os.listdir(self.folder), [])

    def test_remove_leaves_the_other_names_alone(self):
        store.save(self.path, {"coffee": 2, "dog": 1, "boxes": 4})
        self.run_tally("remove", "boxes", "3")
        self.assertEqual(store.load(self.path),
                         {"coffee": 2, "dog": 1, "boxes": 1})


class Reset(InAFolder):

    def test_reset_empties_the_tally(self):
        store.save(self.path, {"coffee": 2, "boxes": 12})
        self.assertEqual(self.run_tally("reset"),
                         (0, "Nothing counted yet.\n", ""))
        self.assertEqual(store.load(self.path), {})
        self.assertEqual(self.run_tally("show"),
                         (0, "Nothing counted yet.\n", ""))

    def test_reset_of_an_empty_tally_creates_no_file(self):
        self.assertEqual(self.run_tally("reset"),
                         (0, "Nothing counted yet.\n", ""))
        self.assertEqual(os.listdir(self.folder), [])


class NotUnderstood(InAFolder):

    NOT_UNDERSTOOD = (
        (),
        ("count",),
        ("ADD", "coffee"),
        ("add",),
        ("add", "coffee", "0"),
        ("add", "coffee", "-1"),
        ("add", "coffee", "two"),
        ("add", "coffee", "1.5"),
        ("add", "coffee", "+1"),
        ("add", "coffee", " 1"),
        ("add", "coffee", "1_000"),
        ("add", "coffee", "\u0663"),
        ("add", "coffee", "9" * 5000),
        ("add", "coffee", "1", "2"),
        ("show", "coffee"),
        ("remove",),
        ("REMOVE", "coffee"),
        ("remove", "coffee", "0"),
        ("remove", "coffee", "-1"),
        ("remove", "coffee", "two"),
        ("remove", "coffee", "+1"),
        ("remove", "coffee", "9" * 5000),
        ("remove", "coffee", "1", "2"),
        ("reset", "coffee"),
        ("Reset",),
    )

    def test_what_is_not_understood_changes_nothing_and_exits_2(self):
        store.save(self.path, {"coffee": 2})
        before = self.read()
        for words in self.NOT_UNDERSTOOD:
            with self.subTest(words):
                self.assertEqual(self.run_tally(*words), (2, "", TRY))
                self.assertEqual(self.read(), before)

    def test_what_is_not_understood_creates_no_file(self):
        self.assertEqual(self.run_tally("add"), (2, "", TRY))
        self.assertEqual(os.listdir(self.folder), [])


class StoreRefuses(InAFolder):

    def test_a_file_that_is_not_a_tally_changes_nothing_and_exits_1(self):
        self.write('{"coffee": "two"}')
        for words in (("add", "coffee"), ("add", "coffee", "3"),
                      ("show",), ("remove", "coffee"),
                      ("remove", "coffee", "3"), ("reset",)):
            with self.subTest(words):
                code, out, err = self.run_tally(*words)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(self.path, err)
                self.assertIn("is not a tally", err)
                self.assertEqual(self.read(), '{"coffee": "two"}')
                self.assertEqual(os.listdir(self.folder), ["tally.json"])


class TheFile(InAFolder):

    def test_a_change_is_in_the_file_when_the_command_returns(self):
        self.run_tally("add", "coffee")
        self.assertEqual(store.load(self.path), {"coffee": 1})
        self.run_tally("add", "coffee", "4")
        self.assertEqual(store.load(self.path), {"coffee": 5})
        self.run_tally("remove", "coffee", "2")
        self.assertEqual(store.load(self.path), {"coffee": 3})
        self.run_tally("reset")
        self.assertEqual(store.load(self.path), {})

    def test_without_tally_file_it_is_tally_json_in_the_folder(self):
        here = os.getcwd()
        os.chdir(self.folder)
        self.addCleanup(os.chdir, here)
        self.assertEqual(self.run_tally("add", "coffee", env={}),
                         (0, "coffee: 1\n", ""))
        self.assertEqual(store.load(self.path), {"coffee": 1})

    def test_an_empty_tally_file_is_as_if_none_were_set(self):
        here = os.getcwd()
        os.chdir(self.folder)
        self.addCleanup(os.chdir, here)
        self.assertEqual(
            self.run_tally("add", "coffee", env={"TALLY_FILE": ""}),
            (0, "coffee: 1\n", ""))
        self.assertEqual(store.load(self.path), {"coffee": 1})


if __name__ == "__main__":
    unittest.main()
