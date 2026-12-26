"""voice-timing: Voiceover's voice.json gives each beat its narration-clock window and word times."""

import json
import tempfile
import unittest
from pathlib import Path

import _isolation  # noqa: F401
from _cli import run_cli

from getbrolls.beats_import import text_sha256

BEATS = [
    {"id": "intro", "text": "En 1994 Ucrania firmó.", "chapter": "ch-1"},
    {"id": "after", "text": "En 2014 llegó la guerra.", "chapter": "ch-1"},
    {"id": "silent", "text": "Este bit aún no tiene voz.", "chapter": "ch-1"},
]


def _words(text, start=0.0, step=0.5):
    out, offset = [], 0
    for index, word in enumerate(text.split()):
        offset = text.index(word, offset)
        out.append(
            {
                "text": word,
                "char_start": offset,
                "char_end": offset + len(word),
                "start_s": round(start + index * step, 3),
                "end_s": round(start + index * step + 0.4, 3),
            }
        )
        offset += len(word)
    return out


def _voice_beat(beat, start_s, duration_s, *, text=None, flagged=False):
    text = text or beat["text"]
    return {
        "id": beat["id"],
        "chapter": beat["chapter"],
        "order": 1,
        "text_sha256": text_sha256(text),
        "take": f"voice/{beat['id']}/take-01.wav",
        "start_s": start_s,
        "duration_s": duration_s,
        "pause_after_s": 0.4,
        "words": _words(text),
        "takes": 1,
        "flags": {"flagged": flagged, "reasons": ["word: distorted"] if flagged else [], "obsolete": False},
    }


class VoiceTimingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.episode = root / "episode"
        self.project = self.episode / "visuals"
        self.project.mkdir(parents=True)
        self.beats_file = self.episode / "beats.json"
        self.beats_file.write_text(
            json.dumps({"format": 1, "episode": {"slug": "episode", "language": "es-ES"}, "beats": BEATS}),
            encoding="utf-8",
        )
        run_cli("import-beats", "--beats", self.beats_file, project=self.project)
        self.voice = self.episode / "voice" / "voice.json"
        self.write_voice(
            [_voice_beat(BEATS[0], 0.0, 2.5), _voice_beat(BEATS[1], 2.9, 2.6, flagged=True)],
        )

    def write_voice(self, beats):
        self.voice.parent.mkdir(parents=True, exist_ok=True)
        self.voice.write_text(
            json.dumps({"format": 1, "episode": "episode", "duration_s": 5.5, "beats": beats}), encoding="utf-8"
        )

    def test_voiced_beats_get_absolute_windows_and_word_times(self):
        result = run_cli("voice-timing", project=self.project)
        beats = {b["id"]: b for b in result["beats"]}
        self.assertEqual({"intro", "after", "silent"}, set(beats))
        self.assertEqual((2.9, 5.5), (beats["after"]["start_s"], beats["after"]["end_s"]))
        self.assertEqual("voiced", beats["after"]["status"])
        self.assertTrue(beats["after"]["flagged"])
        self.assertEqual("2014", beats["after"]["words"][1]["text"])
        self.assertEqual(3.4, beats["after"]["words"][1]["start_s"])
        self.assertEqual("not_voiced", beats["silent"]["status"])
        self.assertIsNone(beats["silent"]["start_s"])
        line = result["summary"]["line"]
        self.assertIn("2 of 3", line)
        self.assertIn("after", line)

    def test_beat_filter_and_default_path_from_the_imported_beat_file(self):
        result = run_cli("voice-timing", "--beat", "intro", project=self.project)
        self.assertEqual(["intro"], [b["id"] for b in result["beats"]])
        self.assertEqual(str(self.voice.resolve()), result["voice"])

    def test_a_voice_with_translated_quotations_is_used_while_it_matches_the_voice(self):
        dubbed = self.episode / "voice-dubbed" / "voice.json"
        dubbed.parent.mkdir()
        data = {"format": 1, "made_from_layout_sha256": "one", "beats": [_voice_beat(BEATS[0], 0.0, 4.0)]}
        dubbed.write_text(json.dumps(data), encoding="utf-8")
        plain = json.loads(self.voice.read_text(encoding="utf-8"))
        self.voice.write_text(json.dumps({**plain, "assembly_layout_sha256": "one"}), encoding="utf-8")
        result = run_cli("voice-timing", "--beat", "intro", project=self.project)
        self.assertEqual((str(dubbed.resolve()), 4.0), (result["voice"], result["beats"][0]["end_s"]))
        self.voice.write_text(json.dumps({**plain, "assembly_layout_sha256": "two"}), encoding="utf-8")
        refused = run_cli("voice-timing", project=self.project, expect=2)
        self.assertIn("made from an earlier voice", json.dumps(refused))

    def test_a_take_of_older_text_is_stale_not_a_timing(self):
        self.write_voice([_voice_beat(BEATS[0], 0.0, 2.5, text="Texto anterior del bit.")])
        result = run_cli("voice-timing", "--beat", "intro", project=self.project)
        beat = result["beats"][0]
        self.assertEqual("stale", beat["status"])
        self.assertIsNone(beat["start_s"])
        self.assertIn("stale", result["summary"]["line"])

    def test_missing_voice_file_says_where_it_looked(self):
        self.voice.unlink()
        error = run_cli("voice-timing", project=self.project, expect=2)
        self.assertIn("voice.json", json.dumps(error))

    def test_graphics_assign_takes_explicit_timing_from_a_voiced_beat(self):
        result = run_cli(
            "graphics-assign",
            "--scene",
            "history",
            "--template",
            "timeline",
            "--occurrence",
            "history-01",
            "--chapter",
            "ch-1",
            "--chapter-context",
            "Original scenario dates are separate narrative passages.",
            "--purpose",
            "Explain dated context",
            "--narration",
            BEATS[1]["text"],
            "--timing",
            "explicit",
            "--voice-beat",
            "after",
            "--claim-status",
            "unverified_scenario",
            project=self.project,
        )
        timing = result["occurrence"]["timing"]
        self.assertEqual(("explicit", 2.9, 5.5), (timing["basis"], timing["start_s"], timing["end_s"]))

    def test_graphics_assign_refuses_a_stale_or_unvoiced_beat(self):
        for beat in ("silent", "missing"):
            error = run_cli(
                "graphics-assign",
                "--scene",
                "history",
                "--template",
                "timeline",
                "--occurrence",
                "history-01",
                "--chapter",
                "ch-1",
                "--chapter-context",
                "Context.",
                "--purpose",
                "Purpose",
                "--narration",
                "Narration.",
                "--timing",
                "explicit",
                "--voice-beat",
                beat,
                "--claim-status",
                "unverified_scenario",
                project=self.project,
                expect=2,
            )
            self.assertIn(beat, json.dumps(error))


if __name__ == "__main__":
    unittest.main()
