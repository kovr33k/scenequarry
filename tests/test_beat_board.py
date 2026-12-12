"""Storyboard laid out by script beats: voice window, the agent's picks first, the rest folded."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _isolation  # noqa: F401
from _paths import ROOT

from getbrolls.ledger import Ledger
from getbrolls.models import candidate
from getbrolls.rendering import render

BEATS = [
    {"id": "intro", "chapter": "hook", "narration": "First beat about the summit.", "route": "footage"},
    {"id": "numbers", "chapter": "hook", "narration": "Second beat with a number.", "route": "graphics"},
]


def _project(folder, *, voice=True):
    root = Path(folder)
    episode = root / "episode"
    (episode / "voice" / "01-intro").mkdir(parents=True)
    beats_file = episode / "beats.json"
    beats_file.write_text("{}", encoding="utf-8")
    brief = {
        "video": {"title": "Fixture"},
        "source": {"language": "es-ES", "beats_file": str(beats_file)},
        "beats": [{**beat, "source_sha256": "a" * 64} for beat in BEATS],
    }
    project = root / "project"
    project.mkdir()
    (project / "BRIEF.md").write_text("# Brief\n\n```json\n" + json.dumps(brief) + "\n```\n", encoding="utf-8")
    if voice:
        (episode / "voice" / "01-intro" / "take-01.wav").write_bytes(b"RIFF fixture take")
        (episode / "voice" / "voice.json").write_text(
            json.dumps(
                {
                    "format": 1,
                    "beats": [
                        {
                            "id": "intro",
                            "text_sha256": "a" * 64,
                            "take": "voice/01-intro/take-01.wav",
                            "start_s": 0.0,
                            "duration_s": 6.5,
                            "words": [],
                            "flags": {"flagged": True, "reasons": ["recognizer mismatch"]},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
    return project


def _clip(ledger, shot, source_id, title, *, proposed):
    row = candidate("youtube", source_id, title, "https://www.youtube.com/watch?v=" + source_id)
    row["id"] = f"youtube:{source_id}:shot:{shot}"
    row["shot"] = shot
    if proposed:
        poster = ledger.root / "previews" / (source_id + ".jpg")
        poster.write_bytes(b"jpeg")
        row["preview"]["poster_path"] = "previews/" + poster.name
        row["segment"] = {"start_s": 10.0, "end_s": 15.0, "revision": 1}
        row["state"] = "awaiting_approval"
    ledger.data["items"].append(row)
    return row


def _page(project, ledger):
    return Path(render(ledger)).read_text(encoding="utf-8")


def _board(page):
    return page.split('<section class="beat-board"', 1)[1].split("</section><!-- /beat-board -->", 1)[0]


def _beat(board, beat_id):
    return board.split(f'data-beat="{beat_id}"', 1)[1].split("</article>", 1)[0]


class BeatBoardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = _project(self.tmp.name)
        self.ledger = Ledger(self.project)
        self.ledger.data["project_id"] = "beat-board-test"

    def test_beats_come_first_in_script_order_with_voice_window_and_text(self):
        _clip(self.ledger, "numbers", "bbb", "Number footage", proposed=True)
        _clip(self.ledger, "intro", "aaa", "Summit footage", proposed=True)
        page = _page(self.project, self.ledger)
        board = _board(page)
        self.assertLess(page.index('class="beat-board"'), page.index("<template data-shot"))
        self.assertLess(board.index('data-beat="intro"'), board.index('data-beat="numbers"'))
        intro = _beat(board, "intro")
        self.assertIn("0:00–0:06", intro)
        self.assertIn("First beat about the summit.", intro)
        self.assertIn("footage", intro)
        self.assertIn("Voiceover flagged this take", intro)
        self.assertIn("Not voiced yet", _beat(board, "numbers"))

    def test_voice_take_is_copied_into_previews_and_played_from_there(self):
        page = _page(self.project, self.ledger)
        match = re.search(r'<audio[^>]+src="(previews/voice/[^"]+\.wav)"', _beat(_board(page), "intro"))
        assert match is not None
        self.assertEqual(b"RIFF fixture take", (self.ledger.root / match.group(1)).read_bytes())

    def test_only_three_picks_show_and_raw_hits_are_folded(self):
        for n in range(4):
            _clip(self.ledger, "intro", f"pick{n}", f"Pick {n}", proposed=True)
        for n in range(5):
            _clip(self.ledger, "intro", f"raw{n}", f"Raw hit {n}", proposed=False)
        intro = _beat(_board(_page(self.project, self.ledger)), "intro")
        shown, folded = intro.split('<details class="beat-more"', 1)
        self.assertEqual(3, shown.count('class="shot beat-pick"'))
        self.assertIn("Show 6 more", folded)
        self.assertIn("Pick 3", folded)
        self.assertIn("Raw hit 4", folded)
        self.assertNotIn("image only", intro)

    def test_pick_without_a_preview_says_so_instead_of_an_empty_box(self):
        row = _clip(self.ledger, "intro", "noprev", "No preview clip", proposed=True)
        row["preview"]["poster_path"] = None
        intro = _beat(_board(_page(self.project, self.ledger)), "intro")
        self.assertIn("No preview", intro)
        self.assertIn("youtube.com", intro)

    def test_clips_outside_the_beats_go_to_their_own_folded_section(self):
        _clip(self.ledger, "intro", "aaa", "Summit footage", proposed=True)
        _clip(self.ledger, "old-beat", "zzz", "Leftover footage", proposed=True)
        page = _page(self.project, self.ledger)
        self.assertNotIn("Leftover footage", _board(page))
        self.assertIn("Not tied to a beat (1)", page)

    def test_cards_open_the_clip_viewer_in_a_dialog(self):
        _clip(self.ledger, "intro", "aaa", "Summit footage", proposed=True)
        page = _page(self.project, self.ledger)
        self.assertIn('<dialog class="shot-dialog" id="shot-dialog"', page)
        match = re.search(r'class="shot beat-pick" data-index="(\d+)"', page)
        assert match is not None
        index = match.group(1)
        self.assertIn(f'<template data-shot id="shot-{index}"', page)

    def test_project_without_beats_keeps_the_flat_storyboard(self):
        (self.project / "BRIEF.md").unlink()
        _clip(self.ledger, "intro", "aaa", "Summit footage", proposed=True)
        page = _page(self.project, self.ledger)
        self.assertNotIn('class="beat-board"', page)
        self.assertNotIn("<dialog", page)
        self.assertIn('<div class="gallery">', page)

    def test_rendering_the_board_does_not_change_the_ledger(self):
        _clip(self.ledger, "intro", "aaa", "Summit footage", proposed=True)
        before = json.dumps(self.ledger.data, sort_keys=True)
        _page(self.project, self.ledger)
        self.assertEqual(before, json.dumps(self.ledger.data, sort_keys=True))


class BeatGraphicsTest(unittest.TestCase):
    def test_graphic_belongs_to_the_beat_its_window_starts_in(self):
        from getbrolls.beat_board import beat_for_window

        windows = {"intro": (0.0, 6.5), "numbers": (6.9, 14.6)}
        self.assertEqual("numbers", beat_for_window(windows, 6.894, ids=("intro", "numbers")))
        self.assertEqual("intro", beat_for_window(windows, 2.0, ids=("intro", "numbers")))
        self.assertIsNone(beat_for_window(windows, 99.0, ids=("intro", "numbers")))


class PrimaryMarkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = _project(self.tmp.name, voice=False)
        self.ledger = Ledger(self.project)
        self.ledger.data["project_id"] = "primary-test"
        self.a = _clip(self.ledger, "intro", "aaa", "A", proposed=True)
        self.b = _clip(self.ledger, "intro", "bbb", "B", proposed=True)
        self.ledger.save("fixture")

    def _import(self, items):
        from getbrolls.models import signature
        from getbrolls.review import import_review, review_epoch

        rows = [
            {
                "id": row["id"],
                "signature": signature(row),
                "reviewEpoch": review_epoch(row),
                "state": state,
                "comment": "",
                "suggestion": "",
                **({"primary": True} if primary else {}),
            }
            for row, state, primary in items
        ]
        path = Path(self.tmp.name) / "decisions.json"
        path.write_text(
            json.dumps({"type": "getbrolls-review", "templateVersion": 2, "project": "primary-test", "items": rows}),
            encoding="utf-8",
        )
        return import_review(self.ledger, str(path), "author")

    def test_primary_is_kept_on_an_approved_clip_and_shown_on_its_card(self):
        self._import([(self.a, "approved", True), (self.b, "approved", False)])
        items = {row["id"]: row for row in self.ledger.data["items"]}
        self.assertTrue(items[self.a["id"]]["review"]["primary"])
        self.assertFalse(items[self.b["id"]]["review"].get("primary", False))
        intro = _beat(_board(_page(self.project, self.ledger)), "intro")
        self.assertEqual(1, intro.count('class="primary-tag"'))

    def test_primary_needs_an_approved_clip(self):
        self._import([(self.a, "rejected", True)])
        items = {row["id"]: row for row in self.ledger.data["items"]}
        self.assertFalse(items[self.a["id"]]["review"].get("primary", False))

    def test_two_primaries_in_one_beat_keep_neither(self):
        result = self._import([(self.a, "approved", True), (self.b, "approved", True)])
        items = {row["id"]: row for row in self.ledger.data["items"]}
        self.assertFalse(items[self.a["id"]]["review"].get("primary", False))
        self.assertFalse(items[self.b["id"]]["review"].get("primary", False))
        self.assertEqual("approved", items[self.a["id"]]["approval"]["status"])
        self.assertIn("primary", json.dumps(result, ensure_ascii=False).lower())


@unittest.skipUnless(shutil.which("node"), "Node.js required")
class BeatBoardScriptTest(unittest.TestCase):
    def test_storyboard_script_parses(self):
        for name in ("storyboard.js", "review.js"):
            subprocess.run(["node", "--check", str(ROOT / "assets" / name)], check=True)


if __name__ == "__main__":
    unittest.main()
