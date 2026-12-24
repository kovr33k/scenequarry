"""chapter-gather: what a chapter could show is found, viewed and described before anything is planned."""

import json
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from _chapter import ONE, THREE, TWO, make_project, save_catalogue, video

from getbrolls import chapter_catalog as catalog
from getbrolls.codex_agent import record, usage_since
from getbrolls.http import ProviderError
from getbrolls.runtime import SELF_LOCKING_COMMANDS

LEFT, RIGHT = 0x0F0F0F0F12345678, 0x123456789ABCDEF0


class PieceTests(unittest.TestCase):
    def test_publishers_come_from_the_cited_lines_only(self):
        body = "Plain (not a source).\nHe said it (CBS, 18.03.2018). [[material:a.txt]]\nAgain (CBS, 18.03.2018). [[material:b.txt]]"
        self.assertEqual("CBS, 18.03.2018", catalog.publishers(body))

    def test_a_statement_keeps_whole_subtitle_lines_and_must_be_in_the_transcript(self):
        cues = [(10.0, 12.0, "a"), (12.0, 15.0, "b"), (15.0, 18.0, "c"), (90.0, 95.0, "d")]
        self.assertEqual((12.0, 18.0, "b c"), catalog.find_statement(cues, 12, 15))
        self.assertEqual((10.0, 12.0, "a"), catalog.find_statement(cues, 9.6, 10.4))
        self.assertIsNone(catalog.find_statement([], 0, 1))
        self.assertIsNone(catalog.find_statement(cues, 300, 304))
        self.assertIsNone(catalog.find_statement(cues, 40, 50))
        self.assertIsNone(catalog.find_statement(cues, 10, 90))

    def test_the_best_copy_of_a_repeat_stays(self):
        videos = {
            ONE: video(ONE, height=720),
            TWO: video(TWO, height=1080),
            THREE: video(THREE, height=360, free=True),
        }
        same = {"hashes": [LEFT, RIGHT], "cell_hashes": [LEFT, RIGHT]}
        catalog.mark_repeats(videos, {ONE: same, TWO: same, THREE: same})
        self.assertEqual([THREE, THREE, None], [videos[i]["same_as"] for i in (ONE, TWO, THREE)])
        catalog.mark_repeats(videos, {ONE: same, TWO: {"hashes": [], "cell_hashes": []}, THREE: same})
        self.assertIsNone(videos[TWO]["same_as"])


class GatherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        self.prompts = {}
        self.args = Namespace(project=self.project, chapter=["ch-1"], url=None, searches=5, limit=50, quotes=False)
        self.recording = {"line": 1, "spoken": True, "speaker": "The Leader", "occasion": "a 2018 interview"}

    def ask(self, prompt, _schema, *, step, images=(), log=None, **_options):
        self.prompts.setdefault(step, []).append(prompt)
        record(log, {"step": step, "model": "m", "effort": "high", "ok": True, "input_tokens": 1})
        shot = {"cell": 2, "shows": "The plant", "kind": "place", "text_over": False, "sharp": True}
        beyond = {**shot, "cell": 99}
        return {
            "cast": {
                "people": [{"name": "The Director", "role": "agency"}],
                "places": ["Vienna"],
                "events": [],
                "searches": [{"query": "plant tour", "official": False}],
            },
            "recordings": {"lines": [{**self.recording, "queries": ["leader no bomb 2018", " "]}]},
            "view": {
                "pictures": [
                    {"picture": n, "source": "official", "logo": "", "shots": [shot, beyond]}
                    for n in range(1, len(images) + 2)
                ]
            },
            "speakers": {"choices": [{"line": 1, "videos": [1, 40]}, {"line": 9, "videos": [1]}]},
            "speech": {
                "moments": [
                    {"line": 1, "start_s": 30, "end_s": 34, "match": "same_quote"},
                    {"line": 1, "start_s": 500, "end_s": 504, "match": "same_quote"},
                    {"line": 1, "start_s": 30, "end_s": 34, "match": "related"},
                ]
            },
        }[step]

    def look_up(self, _project, ident):
        if ident == THREE:
            raise ProviderError("This video has no storyboard")
        row = {k: v for k, v in video(ident).items() if k not in ("shots", "source", "logo", "found_by", "same_as")}
        value = LEFT if ident == ONE else RIGHT
        return row, {"hashes": [value], "cell_hashes": [value]}

    def hits(self, query, _limit, *, free=False):
        self.searched.append((query, free))
        return [] if free else [(ONE, "Plant tour", "Channel"), (THREE, "Broken", "Channel")]

    def gather(self):
        self.searched = []
        cues = [{"start_s": 30.0, "end_s": 34.0, "text": "no bomb"}]
        with (
            patch.object(catalog, "ask", side_effect=self.ask),
            patch.object(catalog, "look_up", side_effect=self.look_up) as looked,
            patch.object(catalog, "youtube_hits", side_effect=self.hits),
            patch.object(
                catalog.social,
                "probe_remote",
                return_value={"subtitles": {"en": {"is_original": True, "cues": cues}}},
            ),
        ):
            result = catalog.gather_command(self.args)
        return result, looked

    def test_a_chapter_is_searched_viewed_and_listened_to_once(self):
        result, looked = self.gather()
        videos = catalog.catalogue(self.project)["videos"]
        # The dossier's own video comes first, then free licences, then searches; a broken one is only reported.
        self.assertEqual([TWO, ONE], list(videos))
        self.assertEqual([THREE], result["not_viewable"])
        self.assertIn("dossier:speech", videos[TWO]["found_by"])
        self.assertEqual(
            {("leader no bomb 2018", False), ("The Director", True), ("Vienna", True), ("plant tour", False)},
            set(self.searched),
        )
        self.assertEqual([15.0], [shot["t"] for shot in videos[ONE]["shots"]])
        speech = videos[TWO]["speech"]
        # The words come from the subtitles, not from the model.
        self.assertEqual(
            [("speech", 30.0, 34.0, "no bomb")], [(s["beat"], s["from"], s["to"], s["says"]) for s in speech]
        )
        self.assertNotIn("Otro capítulo", self.prompts["cast"][0])
        self.assertIn("1 of 1 spoken quote(s) found in speech", result["summary"]["line"])
        self.assertEqual([], result["quotes_not_heard"])
        steps = {"cast", "recordings", "view", "speakers", "speech"}
        self.assertEqual(steps, {row["step"] for row in result["models"]})

        _result, looked = self.gather()
        self.assertEqual([THREE], [call.args[1] for call in looked.call_args_list])
        self.assertEqual(1, len(self.prompts["view"]))
        self.assertEqual(1, len(catalog.catalogue(self.project)["videos"][TWO]["speech"]))

    def test_the_recording_of_a_quote_is_searched_by_speaker_and_occasion(self):
        self.args.quotes = True
        # A tight limit must not cut off the recordings.
        self.args.limit = 2
        result, _looked = self.gather()
        videos = catalog.catalogue(self.project)["videos"]
        self.assertEqual([("leader no bomb 2018", False)], self.searched)
        self.assertEqual(["quote:speech"], videos[ONE]["found_by"])
        self.assertNotIn("cast", self.prompts)
        for note in ("No quiero ninguna bomba", "The leader said it on camera", "Channel, 18.03.2018"):
            self.assertIn(note, self.prompts["recordings"][0])
        self.assertIn("| The Leader, a 2018 interview", self.prompts["speakers"][0])
        self.assertEqual([], result["quotes_not_heard"])

    def test_a_quote_nobody_is_heard_saying_is_named_and_a_written_one_is_not(self):
        with patch.object(catalog, "find_speech", return_value=set()):
            result, _looked = self.gather()
            self.assertEqual(
                [("speech", "The Leader")], [(q["beat"], q["speaker"]) for q in result["quotes_not_heard"]]
            )
            self.recording["spoken"] = False
            result, _looked = self.gather()
        self.assertEqual([], result["quotes_not_heard"])
        self.assertNotIn(("leader no bomb 2018", False), self.searched)

    def test_links_must_be_youtube_and_chapters_must_exist(self):
        self.args.url = ["https://example.org/a"]
        with self.assertRaisesRegex(ValueError, "takes YouTube links"):
            self.gather()
        self.args.chapter = ["missing"]
        with self.assertRaisesRegex(ValueError, "Chapters in BRIEF.md: ch-1, ch-2"):
            self.gather()

    def test_beats_carry_their_voice_or_an_estimate(self):
        beats = {b["id"]: b for b in catalog.chapter_beats(self.project)}
        self.assertEqual((10.0, 6.4), (beats["intro"]["start_s"], beats["intro"]["seconds"]))
        self.assertIsNone(beats["later"]["start_s"])
        self.assertGreater(beats["later"]["seconds"], 0)

    def test_speech_without_subtitles_needs_the_named_python(self):
        with patch.object(catalog, "record_warning") as warned:
            self.assertEqual([], catalog._recognise(video(ONE)))
        self.assertIn("GB_WHISPER_PYTHON", warned.call_args.args[1])

        def download(arguments, **_options):
            Path(arguments[arguments.index("-o") + 1].replace("%(ext)s", "webm")).write_bytes(b"sound")
            return "", []

        spoken = subprocess.CompletedProcess([], 0, '[[1.0, 2.0, "hola"]]', "")
        with (
            patch.object(catalog, "executable_override", return_value="python"),
            patch.object(catalog.social, "run", side_effect=download),
            patch.object(catalog.subprocess, "run", return_value=spoken) as worker,
        ):
            self.assertEqual([(1.0, 2.0, "hola")], catalog._recognise(video(ONE)))
        self.assertTrue(worker.call_args.args[0][1].endswith("speech_worker.py"))
        with (
            patch.object(catalog, "executable_override", return_value="python"),
            patch.object(catalog.social, "run", return_value=("", [])),
            self.assertRaisesRegex(ProviderError, "no sound"),
        ):
            catalog._recognise(video(ONE))

    def test_search_results_without_a_usable_length_are_dropped(self):
        entries = [
            {"id": ONE, "title": "Good", "channel": "C", "duration": 60},
            {"id": TWO, "title": "Live", "duration": None},
            {"id": "short", "duration": 60},
        ]
        with patch.object(catalog.social, "run", return_value=(json.dumps({"entries": entries}), [])) as run:
            self.assertEqual([(ONE, "Good", "C")], catalog.youtube_hits("plant", 3))
            self.assertEqual("ytsearch3:plant", run.call_args.args[0][-1])
            catalog.youtube_hits("plant", 3, free=True)
            self.assertIn(catalog.CREATIVE_COMMONS_FILTER, run.call_args.args[0][-1])

    def test_a_damaged_catalogue_is_kept_and_named(self):
        save_catalogue(self.project, video(ONE))
        path = catalog.folder(self.project) / catalog.CATALOGUE
        path.write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Keep the file"):
            catalog.catalogue(self.project)
        self.assertEqual("{broken", path.read_text(encoding="utf-8"))

    def test_long_chapter_commands_do_not_hold_the_project_lock(self):
        self.assertIn("chapter-gather", SELF_LOCKING_COMMANDS)
        self.assertEqual([], usage_since(catalog.folder(self.project) / catalog.USAGE))


if __name__ == "__main__":
    unittest.main()
