"""Characterization of approval invalidation.

Pins the candidate's whole dictionary, field by field, for the two paths that
today invalidate an approval already given: `set_segment` (models.py) and the
`sync_formats` loop (rules.py). The two paths are NOT identical today; this file
proves exactly where they diverge, so that extracting a shared helper does not
unify them by accident.
"""

import copy
import tempfile
import unittest

import _isolation  # noqa: F401  (import side effect: sets GB_HOME)
from _paths import ROOT  # noqa: F401  (import side effect: adds scripts/ to sys.path)

from getbrolls.ledger import Ledger
from getbrolls.models import approve, candidate, set_segment
from getbrolls.rules import format_report, load_rules, sync_formats


class SetSegmentInvalidationTests(unittest.TestCase):
    """`set_segment` when an already approved interval changes (models.py:73-90)."""

    def _approved_candidate(self):
        c = candidate("local", "x", "X", "https://example.org/a")
        set_segment(c, 0, 1)
        approve(c, "Human", "chat", "Aprovo este trecho.")
        # Fills extra fields to prove exactly what survives the
        # rebuild of `preview` and what is dropped.
        c["preview"]["poster_path"] = "should-be-dropped.jpg"
        c["preview"]["contact_sheet_path"] = "should-be-dropped-sheet.jpg"
        c["preview"]["poster_url"] = "kept-poster-url.jpg"
        c["preview"]["embed_url"] = "kept-embed"
        c["preview"]["seek_mode"] = "kept-mode"
        c["review"] = {"state": "approved", "signature": "whatever", "at": "2026-01-01T00:00:00+00:00"}
        return c

    def test_changing_the_interval_pins_the_exact_resulting_dict(self):
        c = self._approved_candidate()
        before = copy.deepcopy(c)
        self.assertEqual(before["approval"]["status"], "approved")
        self.assertIn("review", before)
        self.assertEqual(before["segment"]["revision"], 1)

        set_segment(c, 0, 2)

        expected = copy.deepcopy(before)
        # `preview` is rebuilt: only the poster_url/embed_url/seek_mode keys
        # survive, in the order they had in the original dict; poster_path
        # and contact_sheet_path are dropped.
        expected["preview"] = {
            "poster_url": "kept-poster-url.jpg",
            "embed_url": "kept-embed",
            "seek_mode": "kept-mode",
        }
        # `review` is removed (pop), not just emptied.
        del expected["review"]
        expected["segment"] = {"start_s": 0, "end_s": 2, "revision": 2}
        expected["approval"] = {"status": "pending", "by": None, "at": None, "revision": None}
        expected["state"] = "awaiting_approval"
        expected["output"] = {"path": None, "sha256": None, "verified": False}

        self.assertEqual(c, expected)
        # Checks in particular that nothing beyond the list above changed.
        for key in before:
            if key not in ("preview", "review", "segment", "approval", "state", "output"):
                self.assertEqual(c.get(key), before[key], key)

    def test_unchanged_interval_touches_nothing(self):
        c = self._approved_candidate()
        before = copy.deepcopy(c)

        set_segment(c, 0, 1)

        self.assertEqual(c, before)


class SyncFormatsInvalidationTests(unittest.TestCase):
    """The `sync_formats` loop (rules.py:276-294) when `video_format` changes."""

    def _approved_project(self, folder):
        ledger = Ledger(folder)
        rules = load_rules(folder)
        c = candidate("local", "fixture", "Synthetic", "https://example.org/a")
        c["media"].update(width=1920, height=1080)
        set_segment(c, 0, 1)
        c["format"] = format_report(c, rules)
        approve(c, "Human", "chat", "Aprovo este trecho para o vídeo.")
        # Same extra preview/review fields as the `set_segment`
        # characterization, to compare the two paths side by side.
        c["preview"]["poster_path"] = "previews/should-be-dropped-if-set_segment.jpg"
        c["preview"]["contact_sheet_path"] = "previews/should-be-dropped-if-set_segment.jpg"
        c["preview"]["poster_url"] = "kept-poster-url.jpg"
        c["preview"]["embed_url"] = "kept-embed"
        c["preview"]["seek_mode"] = "kept-mode"
        c["review"] = {"state": "approved", "signature": "whatever", "at": "2026-01-01T00:00:00+00:00"}
        ledger.add(c)
        ledger.save("approve", c)
        return ledger, rules

    def test_format_change_pins_the_exact_resulting_dict(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger, rules = self._approved_project(folder)
            c = ledger.data["items"][0]
            before = copy.deepcopy(c)
            self.assertEqual(before["approval"]["status"], "approved")
            self.assertIn("review", before)
            self.assertEqual(before["segment"]["revision"], 1)

            rules["video_format"] = "reels"
            sync_formats(ledger, rules, confirm=True)

            c = ledger.data["items"][0]
            expected = copy.deepcopy(before)
            # Unlike `set_segment`, `preview` is NOT touched: it survives
            # whole, including the keys `set_segment` would drop.
            expected["preview"] = before["preview"]
            # `review` is removed (pop), same as `set_segment`.
            del expected["review"]
            # `segment` is NOT rewritten: start_s/end_s stay as they were, only the
            # revision is incremented in place.
            expected["segment"] = {
                "start_s": before["segment"]["start_s"],
                "end_s": before["segment"]["end_s"],
                "revision": before["segment"]["revision"] + 1,
            }
            expected["approval"] = {"status": "pending", "by": None, "at": None, "revision": None}
            expected["state"] = "awaiting_approval"
            expected["output"] = {"path": None, "sha256": None, "verified": False}
            expected["format"] = format_report(before, rules)

            self.assertEqual(c, expected)
            for key in before:
                if key not in ("review", "segment", "approval", "state", "output", "format"):
                    self.assertEqual(c.get(key), before[key], key)

    def test_no_format_change_leaves_approval_and_review_untouched(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger, rules = self._approved_project(folder)
            before = copy.deepcopy(ledger.data["items"][0])

            sync_formats(ledger, rules, confirm=True)

            c = ledger.data["items"][0]
            self.assertEqual(c["approval"], before["approval"])
            self.assertEqual(c.get("review"), before.get("review"))
            self.assertEqual(c["segment"], before["segment"])
            self.assertEqual(c["preview"], before["preview"])


class BothPathsDifferenceTests(unittest.TestCase):
    """Documents side by side the real difference between the two paths."""

    def test_set_segment_rebuilds_preview_sync_formats_does_not(self):
        # set_segment: preview is filtered down to poster_url/embed_url/seek_mode.
        c1 = candidate("local", "x", "X")
        set_segment(c1, 0, 1)
        c1["preview"]["poster_path"] = "survives-nothing.jpg"
        c1["preview"]["contact_sheet_path"] = "survives-nothing.jpg"
        set_segment(c1, 0, 2)
        self.assertNotIn("poster_path", c1["preview"])
        self.assertNotIn("contact_sheet_path", c1["preview"])

        # sync_formats: preview is untouched and survives whole.
        with tempfile.TemporaryDirectory() as folder:
            ledger = Ledger(folder)
            rules = load_rules(folder)
            c2 = candidate("local", "fixture", "Synthetic", "https://example.org/a")
            c2["media"].update(width=1920, height=1080)
            set_segment(c2, 0, 1)
            c2["format"] = format_report(c2, rules)
            approve(c2, "Human", "chat", "Aprovo este trecho para o vídeo.")
            c2["preview"]["poster_path"] = "previews/survives.jpg"
            c2["preview"]["contact_sheet_path"] = "previews/survives.jpg"
            ledger.add(c2)
            ledger.save("approve", c2)

            rules["video_format"] = "reels"
            sync_formats(ledger, rules, confirm=True)
            c2 = ledger.data["items"][0]
            self.assertEqual(c2["preview"]["poster_path"], "previews/survives.jpg")
            self.assertEqual(c2["preview"]["contact_sheet_path"], "previews/survives.jpg")

    def test_set_segment_rewrites_segment_sync_formats_only_bumps_revision(self):
        # set_segment: start_s/end_s change together with the revision.
        c1 = candidate("local", "x", "X")
        set_segment(c1, 0, 1)
        set_segment(c1, 5, 9)
        self.assertEqual(c1["segment"], {"start_s": 5, "end_s": 9, "revision": 2})

        # sync_formats: start_s/end_s stay as they were, only the revision goes up.
        with tempfile.TemporaryDirectory() as folder:
            ledger = Ledger(folder)
            rules = load_rules(folder)
            c2 = candidate("local", "fixture", "Synthetic", "https://example.org/a")
            c2["media"].update(width=1920, height=1080)
            set_segment(c2, 3, 7)
            c2["format"] = format_report(c2, rules)
            approve(c2, "Human", "chat", "Aprovo este trecho para o vídeo.")
            ledger.add(c2)
            ledger.save("approve", c2)

            rules["video_format"] = "reels"
            sync_formats(ledger, rules, confirm=True)
            c2 = ledger.data["items"][0]
            self.assertEqual(c2["segment"], {"start_s": 3, "end_s": 7, "revision": 2})


if __name__ == "__main__":
    unittest.main()
