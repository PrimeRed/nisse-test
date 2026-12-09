"""The tests of store. See docs/modules/store.md, Acceptance."""

import os
import tempfile
import unittest

from tally import store


class InAFolder(unittest.TestCase):
    """Gives each test an empty folder, and a path for a tally in it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.path = os.path.join(self.folder, "tally.json")

    def write(self, text):
        with open(self.path, "w", encoding="utf-8") as file:
            file.write(text)

    def read(self):
        with open(self.path, encoding="utf-8") as file:
            return file.read()


class Load(InAFolder):

    def test_a_missing_file_is_an_empty_tally(self):
        self.assertEqual(store.load(self.path), {})

    def test_a_file_that_is_not_a_tally_is_refused(self):
        for text in ("", "not json", "[1, 2]", '{"coffee": "two"}',
                     '{"coffee": 0}', '{"coffee": -1}', '{"coffee": true}',
                     '{"coffee": 1.5}'):
            with self.subTest(text):
                self.write(text)
                with self.assertRaises(store.StoreError) as refused:
                    store.load(self.path)
                self.assertIn(self.path, str(refused.exception))


class Save(InAFolder):

    def test_what_is_saved_is_loaded_back(self):
        counts = {"coffee": 2, "boxes": 12, "smörgås": 1}
        store.save(self.path, counts)
        self.assertEqual(store.load(self.path), counts)

    def test_the_file_has_one_name_per_line_in_order(self):
        store.save(self.path, {"coffee": 2, "boxes": 12})
        self.assertEqual(self.read(), '{\n  "boxes": 12,\n  "coffee": 2\n}\n')

    def test_nothing_is_left_beside_the_file(self):
        store.save(self.path, {"coffee": 2})
        store.save(self.path, {"coffee": 3})
        self.assertEqual(os.listdir(self.folder), ["tally.json"])

    def test_what_is_not_a_tally_is_not_saved(self):
        store.save(self.path, {"coffee": 2})
        for counts in ({"coffee": 2, "boxes": 0}, {"coffee": 2, 7: 1},
                       ["coffee"]):
            with self.subTest(counts):
                with self.assertRaises(store.StoreError):
                    store.save(self.path, counts)
        self.assertEqual(store.load(self.path), {"coffee": 2})
        self.assertEqual(os.listdir(self.folder), ["tally.json"])


if __name__ == "__main__":
    unittest.main()
