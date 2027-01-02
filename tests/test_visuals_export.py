"""visuals-export: the project's clips and graphics laid on the voice clock for the assembler."""

import json
import tempfile
import unittest
from pathlib import Path

import _isolation  # noqa: F401
from _cli import run_cli

from getbrolls.beats_import import text_sha256
from getbrolls.ledger import Ledger
from getbrolls.models import candidate
from getbrolls.visuals_export import _graphic_beat, lay_out, phrase_start_ms

TEXT = "En 1994 Ucrania firmó un memorando. En 2014 llegó la guerra."
BEATS = [
    {"id": "intro", "text": TEXT, "chapter": "ch-1"},
    {"id": "silent", "text": "Este bit aún no tiene voz.", "chapter": "ch-1"},
]


def _clip(name, line_ms, length_ms=10_000):
    return {"id": name, "line_ms": line_ms, "length_ms": length_ms}


def _spans(placed):
    return [(clip["id"], start, stop) for clip, start, stop in placed]


class LayoutTests(unittest.TestCase):
    def test_a_line_is_found_by_its_words_whatever_the_punctuation(self):
        words = [{"text": w, "start_s": i * 0.5, "end_s": i * 0.5 + 0.4} for i, w in enumerate(TEXT.split())]
        self.assertEqual(0, phrase_start_ms("en 1994, Ucrania", words))
        self.assertEqual(3000, phrase_start_ms("«En 2014 llegó", words))
        self.assertIsNone(phrase_start_ms("Another text", words))
        self.assertIsNone(phrase_start_ms("", words))

    def test_clips_of_one_line_share_its_time_until_the_next_line(self):
        placed, left_out = lay_out([_clip("a", 0), _clip("b", 0), _clip("c", 6000)], 9000)
        self.assertEqual([("a", 0, 3000), ("b", 3000, 6000), ("c", 6000, 9000)], _spans(placed))
        self.assertEqual([], left_out)

    def test_a_short_source_passes_its_rest_to_the_next_clip(self):
        placed, _ = lay_out([_clip("a", 0, 1000), _clip("b", 0)], 6000)
        self.assertEqual([("a", 0, 1000), ("b", 1000, 6000)], _spans(placed))

    def test_the_first_picture_opens_the_beat_and_extra_clips_are_reported(self):
        placed, left_out = lay_out([_clip("a", 2000), _clip("b", 2000), _clip("c", 2000)], 3500)
        self.assertEqual([("a", 0, 2000), ("b", 2000, 3500)], _spans(placed))
        self.assertEqual(["c"], [clip["id"] for clip in left_out])

    def test_a_graphic_belongs_to_the_beat_that_says_its_narration(self):
        words = [{"text": w, "start_s": i * 1.0, "end_s": i + 0.9} for i, w in enumerate(["Uno", "dos", "tres"])]
        voiced = {"intro": {"words": []}, "after": {"words": words}}
        self.assertEqual(("after", 1000), _graphic_beat({"occurrence_id": "x", "narration": "dos tres"}, voiced))
        self.assertEqual(("intro", 0), _graphic_beat({"occurrence_id": "intro-map", "narration": "Other"}, voiced))
        self.assertIsNone(_graphic_beat({"occurrence_id": "x", "narration": "Other"}, voiced))


class ExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.episode = Path(temp.name).resolve() / "episode"
        self.project = self.episode / "pictures"
        self.project.mkdir(parents=True)
        beats_file = self.episode / "beats.json"
        beats_file.write_text(
            json.dumps({"format": 1, "episode": {"slug": "episode", "language": "es-ES"}, "beats": BEATS}),
            encoding="utf-8",
        )
        run_cli("import-beats", "--beats", beats_file, project=self.project)
        self.write_voice(TEXT)

    def write_voice(self, text):
        words = [{"text": w, "start_s": i * 0.5, "end_s": i * 0.5 + 0.4} for i, w in enumerate(TEXT.split())]
        beat = {
            "id": "intro",
            "text_sha256": text_sha256(text),
            "take": "voice/intro/take-01.wav",
            "start_s": 4.0,
            "duration_s": 6.0,
            "pause_after_s": 0.5,
            "words": words,
        }
        path = self.episode / "voice" / "voice.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"format": 1, "episode": "episode", "beats": [beat]}), encoding="utf-8")

    def add(self, name, line, status="pending", *, fetched=False, primary=False):
        ledger = Ledger(self.project)
        item = candidate("youtube", name, name.title(), f"https://www.youtube.com/watch?v={name}")
        item.update(shot="intro", narration=line, state="awaiting_approval", local_start_s=20.0)
        source = self.episode / f"{name}.mp4"
        source.write_bytes(b"source")
        item["local_path"] = str(source)
        item["segment"] = {"start_s": 22.0, "end_s": 32.0, "revision": 1}
        item["approval"]["status"] = status
        if primary:
            item["review"] = {"primary": True}
        if fetched:
            clip = ledger.root / "clips" / f"{name}.mp4"
            clip.parent.mkdir(exist_ok=True)
            clip.write_bytes(b"clip")
            item["output"] = {"path": f"clips/{name}.mp4", "sha256": "0" * 64, "verified": True}
        ledger.add(item)
        ledger.save("test")

    def export(self):
        result = run_cli("visuals-export", project=self.project)
        self.assertEqual(self.episode / "visuals.json", Path(result["file"]))
        return result, json.loads((self.episode / "visuals.json").read_text(encoding="utf-8"))

    def test_pending_clips_are_a_draft_cut_from_the_local_source(self):
        self.add("first", "En 1994 Ucrania firmó un memorando.")
        self.add("second", "En 2014 llegó la guerra.")
        before = (self.project / "brolls" / "manifest.json").read_bytes()
        result, data = self.export()
        self.assertEqual(1, data["format"])
        self.assertEqual([(0.0, 3.0), (3.0, 3.5)], [(v["start_s"], v["duration_s"]) for v in data["visuals"]])
        first = data["visuals"][0]
        self.assertEqual({"id", "beat", "kind", "file", "start_s", "duration_s", "source_in_s", "approved"}, set(first))
        self.assertEqual(
            ("intro", "broll", "first.mp4", 2.0), tuple(first[k] for k in ("beat", "kind", "file", "source_in_s"))
        )
        self.assertFalse(first["approved"])
        self.assertEqual((0, 2), (result["approved"], result["draft"]))
        self.assertEqual(before, (self.project / "brolls" / "manifest.json").read_bytes())

    def test_a_fragment_of_a_speech_starts_on_the_words_when_it_is_a_plain_picture(self):
        self.add("first", "En 1994 Ucrania firmó un memorando.")
        ledger = Ledger(self.project)
        ledger.data["items"][0]["speech"] = {"from_s": 23.0, "to_s": 31.0}
        ledger.save("test")
        # The fragment begins at 22 s of its video, the words at 23 s.
        self.assertEqual(3.0, self.export()[1]["visuals"][0]["source_in_s"])

    def test_approved_clips_replace_the_other_candidates_of_the_beat(self):
        self.add("pending", TEXT)
        self.add("rejected", TEXT, "rejected")
        self.add("chosen", TEXT, "approved", fetched=True)
        _, data = self.export()
        self.assertEqual(
            [("pictures/brolls/clips/chosen.mp4", 0.0, True)],
            [(v["file"], v["source_in_s"], v["approved"]) for v in data["visuals"]],
        )

    def test_an_approved_clip_that_is_not_collected_yet_stays_a_draft(self):
        self.add("chosen", TEXT, "approved")
        _, data = self.export()
        self.assertEqual([("chosen.mp4", False)], [(v["file"], v["approved"]) for v in data["visuals"]])

    def test_the_primary_clip_goes_first(self):
        self.add("one", TEXT)
        self.add("two", TEXT, primary=True)
        _, data = self.export()
        self.assertEqual(["two.mp4", "one.mp4"], [v["file"] for v in data["visuals"]])

    def test_a_stale_beat_gets_no_pictures(self):
        self.add("first", TEXT)
        self.write_voice("Older text of the beat.")
        result, data = self.export()
        self.assertEqual([], data["visuals"])
        self.assertEqual(["intro"], result["stale_beats"])

    def test_a_missing_source_file_is_reported_not_written(self):
        self.add("first", TEXT)
        (self.episode / "first.mp4").unlink()
        result, data = self.export()
        self.assertEqual([], data["visuals"])
        self.assertEqual(1, len(result["no_local_file"]))
        self.assertEqual(["intro"], result["beats_without_pictures"])


if __name__ == "__main__":
    unittest.main()
