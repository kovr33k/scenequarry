"""chapter-gather: every search, look and listening serves one wanted picture of the chapter."""

import json
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from _chapter import ONE, THREE, TWO, make_project, save_catalogue, save_wanted, video, wish

from getbrolls import chapter_catalog as catalog
from getbrolls import chapter_script
from getbrolls.codex_agent import in_parallel, record, usage_since
from getbrolls.http import ProviderError
from getbrolls.runtime import SELF_LOCKING_COMMANDS

LEFT, RIGHT = 0x0F0F0F0F12345678, 0x123456789ABCDEF0


class PieceTests(unittest.TestCase):
    def test_publishers_come_from_the_cited_lines_only(self):
        body = "Plain (not a source).\nHe said it (CBS, 18.03.2018). [[material:a.txt]]\nAgain (CBS, 18.03.2018). [[material:b.txt]]"
        self.assertEqual("CBS, 18.03.2018", chapter_script.publishers(body))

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
        self.prompts, self.fits, self.says = {}, "exact", 30
        self.args = Namespace(project=self.project, chapter=["ch-1"], beat=None, url=None, limit=50)
        self.plant, self.quote = wish("intro-1", names=["Natanz plant"]), wish("speech-1", "speech", line="Dijo: no")
        save_wanted(self.project, self.plant, wish("intro-2", "graphics"), self.quote)

    def ask(self, prompt, _schema, *, step, images=(), log=None, **_options):
        self.prompts.setdefault(step, []).append(prompt)
        record(log, {"step": step, "model": "m", "effort": "high", "ok": True, "input_tokens": 1})
        shot = {"cell": 2, "shows": "The plant", "kind": "place", "text_over": False, "sharp": True}
        shots = [{**shot, "need": 1, "fits": self.fits}, {**shot, "cell": 3, "need": 9, "fits": "exact"}]
        beyond = {**shot, "cell": 99, "need": 0, "fits": "none"}
        return {
            "titles": {"pictures": [{"picture": n, "videos": [2, 1, 2, 9]} for n in range(1, 9)]},
            "view": {
                "pictures": [
                    {"picture": n, "source": "official", "logo": "", "shots": [*shots, beyond]}
                    for n in range(1, len(images) + 2)
                ]
            },
            "speakers": {"choices": [{"line": 1, "videos": [1, 40]}, {"line": 9, "videos": [1]}]},
            "speech": {
                "moments": [
                    {"line": 1, "start_s": self.says, "end_s": self.says + 4, "match": "same_quote"},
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
        return (
            [(ONE, "Plant tour", "Channel", 60), (THREE, "Broken", "Channel", 61)] if query.startswith("intro") else []
        )

    def gather(self):
        self.searched = []
        cues = [{"start_s": 30.0, "end_s": 34.0, "text": "no bomb"}]
        with (
            patch.object(catalog, "ask", side_effect=self.ask),
            patch.object(catalog.storyboard_sheets, "label_pictures", side_effect=lambda paths, _work: paths),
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

    def videos(self):
        return catalog.catalogue(self.project)["videos"]

    def test_every_search_serves_a_place_and_every_video_is_judged_for_it(self):
        result, _looked = self.gather()
        # The dossier's own video comes first; a broken one is only reported. A graphic is not searched.
        self.assertEqual([TWO, ONE], list(self.videos()))
        self.assertEqual([THREE], result["not_viewable"])
        self.assertEqual(
            {("intro-1 first", False), ("intro-1 second", False), ("intro-1 first", True)}
            | {("speech-1 first", False), ("speech-1 second", False)},
            set(self.searched),
        )
        self.assertEqual({"place:" + self.plant["need"]}, set(self.videos()[ONE]["found_by"]))
        self.assertIn("La planta desde el aire | names: Natanz plant | not: otra planta", self.prompts["view"][0])
        self.assertEqual(
            [(15.0, {self.plant["need"]: "exact"}), (25.0, {})],
            [(s["t"], s["fits"]) for s in self.videos()[ONE]["shots"]],
        )
        # The words come from the subtitles, not from the model.
        self.assertEqual(
            [(self.quote["need"], 30.0, 34.0, "no bomb")],
            [(s["need"], s["from"], s["to"], s["says"]) for s in self.videos()[TWO]["speech"]],
        )
        self.assertIn("| The Leader, a 2018 interview", self.prompts["speakers"][0])
        self.assertIn("2 of 2 wanted picture(s) seen, 1 of 1 of them speech", result["summary"]["line"])
        self.assertEqual([], result["speech_not_heard"])
        self.assertEqual({"titles", "view", "speakers", "speech"}, {row["step"] for row in result["models"]})

    def test_nothing_is_viewed_or_heard_twice_but_a_new_wish_is_judged_again(self):
        self.gather()
        _result, looked = self.gather()
        self.assertEqual([], looked.call_args_list)
        # Only the quote, for which YouTube had nothing, is searched once more.
        self.assertEqual({("speech-1 first", False), ("speech-1 second", False)}, set(self.searched))
        self.assertEqual((1, 1), (len(self.prompts["view"]), len(self.prompts["speech"])))

        changed = {**self.plant, "need": "intro-1:11111111", "shows": "La sala de control"}
        save_wanted(self.project, changed, self.quote)
        self.gather()
        self.assertIn("La sala de control", self.prompts["view"][1])
        self.assertIn("Picture 1:", self.prompts["view"][1])
        self.assertNotIn("Picture 2:", self.prompts["view"][1])
        shots = {shot["t"]: shot["fits"] for shot in self.videos()[ONE]["shots"]}
        self.assertEqual({self.plant["need"]: "exact", changed["need"]: "exact"}, shots[15.0])

    def test_an_interrupted_view_keeps_the_answers_it_has(self):
        with patch.object(catalog, "PICTURES_PER_LOOK", 1), patch.object(catalog, "in_parallel") as parallel:

            def first_only(work, jobs, *_workers):
                jobs = list(jobs)
                if work.__name__ == "look":
                    work(jobs[0])
                    raise KeyboardInterrupt
                return in_parallel(work, jobs)

            parallel.side_effect = first_only
            with self.assertRaises(KeyboardInterrupt):
                self.gather()
        self.assertEqual(1, sum("shots" in video for video in self.videos().values()))

    def test_frames_never_prove_speech_and_a_stand_in_must_have_been_named(self):
        speech, stand_in = {**self.quote, "beat": "intro"}, {**self.plant, "stand_in_kind": "footage"}
        picture = {"shots": [{"cell": 1, "need": 1, "fits": "exact", "shows": "", "kind": "person"}]}
        picture["shots"][0].update(text_over=False, sharp=True)

        def fits(place, grade):
            picture["shots"][0]["fits"] = grade
            return catalog._seen_shots(picture, [5.0], [place["need"]], {place["need"]: place})[0]["fits"]

        self.assertEqual({speech["need"]: "stand_in"}, fits(speech, "exact"))
        self.assertEqual({}, fits(speech, "stand_in"))
        self.assertEqual({}, fits(self.plant, "stand_in"))
        self.assertEqual({stand_in["need"]: "stand_in"}, fits(stand_in, "stand_in"))
        self.assertEqual({}, fits(stand_in, "none"))

    def test_a_query_too_long_for_youtube_is_shortened_until_it_finds_something(self):
        place = wish("intro-1")
        asked = []

        def hits(query, _limit, *, free=False):
            asked.append((query, free))
            return [(ONE, "Tour", "C", 60)] if "e" not in query.split() else []

        jobs = [("a b c d e f g h", place, False), ("a b c d e", place, True)]
        with (
            patch.object(catalog, "youtube_hits", side_effect=hits),
            patch.object(catalog, "ask", side_effect=ProviderError("busy")),
        ):
            found = catalog.search(self.project, jobs, None)
        # Without an answer about the titles the first results are viewed.
        self.assertEqual({ONE: ["place:" + place["need"]]}, found)
        self.assertEqual(
            {("a b c d e f g h", False), ("a b c d e f", False), ("a b c d", False), ("a b c d e", True)}, set(asked)
        )

    def test_only_videos_chosen_by_title_are_viewed_and_never_twice_for_one_place(self):
        place = wish("intro-1")
        save_catalogue(self.project, video(ONE, judged=[place["need"]]))
        rows = [(ONE, "Seen", "C", 60), (TWO, "Snow leopards", "C", 60), (THREE, "Leopard tanks", "C", 90)]
        titles = []

        def ask(prompt, _schema, **_options):
            titles.append(prompt)
            return {"pictures": [{"picture": 1, "videos": [2, 7]}]}

        with patch.object(catalog, "youtube_hits", return_value=rows), patch.object(catalog, "ask", side_effect=ask):
            found = catalog.search(self.project, [("leopard", place, False)], None)
        self.assertEqual({THREE: ["place:" + place["need"]]}, found)
        self.assertIn("  2. Leopard tanks | C | 1:30", titles[0])
        self.assertNotIn("Seen", titles[0])

    def test_speech_nobody_is_heard_saying_is_named(self):
        self.says = 700
        result, _looked = self.gather()
        self.assertEqual([("speech-1", "The Leader")], [(q["place"], q["speaker"]) for q in result["speech_not_heard"]])

    def test_a_link_given_for_a_line_is_judged_for_its_pictures(self):
        self.args.beat, self.args.url = ["intro"], ["https://youtu.be/" + TWO]
        self.gather()
        self.assertEqual(["place:" + self.plant["need"]], self.videos()[TWO]["found_by"])
        self.assertNotIn("speech", self.prompts)

    def test_a_line_without_a_wanted_picture_says_what_to_run(self):
        save_wanted(self.project, self.plant)
        with self.assertRaisesRegex(ValueError, "1 line.s. have no wanted picture, such as speech: run chapter-wanted"):
            self.gather()

    def test_links_must_be_youtube_and_chapters_must_exist(self):
        self.args.url = ["https://example.org/a"]
        with self.assertRaisesRegex(ValueError, "takes YouTube links"):
            self.gather()
        self.args.chapter = ["missing"]
        with self.assertRaisesRegex(ValueError, "Chapters in BRIEF.md: ch-1, ch-2"):
            self.gather()

    def test_beats_carry_their_voice_or_an_estimate(self):
        beats = {b["id"]: b for b in chapter_script.chapter_beats(self.project)}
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
            self.assertEqual([(ONE, "Good", "C", 60)], catalog.youtube_hits("plant", 3))
            self.assertEqual("ytsearch3:plant", run.call_args.args[0][-1])
            catalog.youtube_hits("plant", 3, free=True)
            self.assertIn(catalog.CREATIVE_COMMONS_FILTER, run.call_args.args[0][-1])

    def test_a_damaged_catalogue_is_kept_and_named(self):
        save_catalogue(self.project, video(ONE))
        path = chapter_script.folder(self.project) / catalog.CATALOGUE
        path.write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Keep the file"):
            catalog.catalogue(self.project)
        self.assertEqual("{broken", path.read_text(encoding="utf-8"))

    def test_long_chapter_commands_do_not_hold_the_project_lock(self):
        self.assertIn("chapter-gather", SELF_LOCKING_COMMANDS)
        self.assertEqual([], usage_since(chapter_script.folder(self.project) / chapter_script.USAGE))


if __name__ == "__main__":
    unittest.main()
