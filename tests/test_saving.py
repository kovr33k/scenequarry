"""Saving a project file while another program looks at it."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401

from getbrolls import ledger


class SavingTests(unittest.TestCase):
    def save(self, refusals):
        """Save over a file that Windows reports as busy `refusals` times."""
        replace, left = Path.replace, [refusals]

        def busy(path, target):
            if left[0]:
                left[0] -= 1
                raise PermissionError(13, "busy")
            return replace(path, target)

        with patch.object(Path, "replace", busy), patch.object(ledger.time, "sleep"):
            ledger.atomic_write(self.file, "new")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "manifest.json"
        self.file.write_text("old", encoding="utf-8")

    def test_a_file_that_is_being_read_is_saved_a_moment_later(self):
        self.save(2)
        self.assertEqual("new", self.file.read_text(encoding="utf-8"))

    def test_a_file_that_stays_busy_keeps_its_content_and_leaves_nothing_behind(self):
        with self.assertRaises(PermissionError):
            self.save(99)
        self.assertEqual(["old"], [path.read_text(encoding="utf-8") for path in self.file.parent.iterdir()])


if __name__ == "__main__":
    unittest.main()
