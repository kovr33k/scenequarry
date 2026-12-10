"""import-beats: an approved beat file becomes BRIEF.md beats without losing authored decisions."""

import json
import tempfile
import unittest
from pathlib import Path

import _isolation  # noqa: F401
from _cli import run_cli

from getbrolls.beats_import import PENDING_TARGET, REMOVED_REASON, select_beats, text_sha256
from getbrolls.brief import load_brief

WORDS_10 = "one two three four five six seven eight nine ten"


def beat(identifier, text, conclusions=(), chapter="hook"):
    return {
        "id": identifier,
        "text": text,
        "chapter": chapter,
        "claims": [{"text": text, "conclusions": list(conclusions)}],
    }


class BeatsImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.episode = self.root / "episode"
        self.episode.mkdir()
        self.project = self.episode / "get-brolls"
        self.beats_path = self.episode / "beats.json"
        self.write_beats(
            [
                beat("hook-one", WORDS_10, ["conclusion:1"]),
                beat("hook-two", WORDS_10 + " eleven", ["conclusion:2", "conclusion:1"]),
                beat("body-one", WORDS_10 * 3, ["conclusion:3"], chapter="body"),
            ]
        )

    def write_beats(self, beats):
        data = {"format": 1, "episode": {"slug": "fixture-episode", "title": "Fixture episode"}, "beats": beats}
        self.beats_path.write_text(json.dumps(data), encoding="utf-8")

    def run_import(self, *extra):
        return run_cli("import-beats", "--beats", self.beats_path, *extra, project=self.project)

    def brief_beats(self):
        return {row["id"]: row for row in load_brief(self.project)["beats"]}

    def test_hash_matches_the_beat_format_normalization(self):
        self.assertEqual(text_sha256("A  b\n c "), text_sha256("A b c"))
        self.assertNotEqual(text_sha256("A b c"), text_sha256("A b d"))

    def test_minutes_keep_only_beats_that_end_inside_the_limit(self):
        beats = [beat("a", WORDS_10), beat("b", WORDS_10), beat("c", WORDS_10)]
        # Ten words at 148 wpm last about 4.05 s: a ends at 4.1 s, b at 8.5 s, c at 13.0 s.
        chosen, estimate = select_beats(beats, minutes=9 / 60, wpm=148)
        self.assertEqual(["a", "b"], [row["id"] for row in chosen])
        self.assertEqual(["a", "b"], [row["id"] for row in estimate])
        with self.assertRaisesRegex(ValueError, "not a beat id"):
            select_beats(beats, first="missing")
        with self.assertRaisesRegex(ValueError, "must not come before"):
            select_beats(beats, first="c", last="a")

    def test_new_brief_imports_text_conclusions_and_pending_route(self):
        result = self.run_import("--to", "hook-two")
        self.assertEqual(["hook-one", "hook-two"], result["added"])
        rows = self.brief_beats()
        self.assertEqual(WORDS_10, rows["hook-one"]["narration"])
        self.assertEqual(["conclusion:2", "conclusion:1"], rows["hook-two"]["conclusions"])
        self.assertEqual("pending", rows["hook-one"]["route"])
        self.assertEqual(PENDING_TARGET, rows["hook-one"]["target"])
        self.assertEqual(text_sha256(WORDS_10), rows["hook-one"]["source_sha256"])
        brief = load_brief(self.project)
        self.assertEqual(str(self.beats_path.resolve()), brief["source"]["beats_file"])
        self.assertIn("references/visual-routes.md", (self.project / "BRIEF.md").read_text(encoding="utf-8"))
        validated = run_cli("brief", "--validate", project=self.project)
        self.assertTrue(validated["valid"], validated)

    def test_reimport_keeps_authored_fields_flags_changes_and_blocks_removed_beats(self):
        self.run_import()
        brief_file = self.project / "BRIEF.md"
        raw = brief_file.read_text(encoding="utf-8")
        brief = load_brief(self.project)
        for row in brief["beats"]:
            if row["id"] == "hook-one":
                row.update(route="graphics", route_reason="A number on screen", target="Counter rising to 10")
        start = raw.index("```json\n") + len("```json\n")
        end = raw.index("\n```", start)
        brief_file.write_text(raw[:start] + json.dumps(brief, indent=2) + raw[end:], encoding="utf-8")
        old_hash = text_sha256(WORDS_10 + " eleven")
        self.write_beats(
            [
                beat("hook-one", WORDS_10, ["conclusion:1"]),
                beat("hook-two", WORDS_10 + " twelve", ["conclusion:2"]),
            ]
        )
        result = self.run_import()
        self.assertEqual(["hook-two"], result["changed"])
        self.assertEqual(["body-one"], result["removed"])
        rows = self.brief_beats()
        self.assertEqual("graphics", rows["hook-one"]["route"])
        self.assertEqual("Counter rising to 10", rows["hook-one"]["target"])
        self.assertEqual(old_hash, rows["hook-two"]["text_changed_from"])
        self.assertEqual(REMOVED_REASON, rows["body-one"]["blocked_reason"])
        self.assertTrue(raw.startswith("---\n"), "The prose around the JSON block survives")

    def test_dry_run_writes_nothing_and_bad_beat_files_are_refused(self):
        result = self.run_import("--dry-run")
        self.assertTrue(result["dry_run"])
        self.assertFalse((self.project / "BRIEF.md").exists())
        self.beats_path.write_text(json.dumps({"format": 2, "beats": []}), encoding="utf-8")
        error = run_cli("import-beats", "--beats", self.beats_path, project=self.project, expect=2)
        self.assertIn("format", error["error"])


if __name__ == "__main__":
    unittest.main()
