"""chapter-fragments: planned shots become checked candidates that wait for the person."""

import os
import shutil
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401
from _chapter import ONE, THREE, TWO, make_project, place, save_catalogue, save_plan, video
from _cli import run_cli
from _media import skip_unless_ffmpeg

from getbrolls import chapter_fragments as fragments
from getbrolls import commands
from getbrolls.chapter_plan import plan
from getbrolls.cli import parse_args
from getbrolls.http import ProviderError, SourceRefusedError
from getbrolls.ledger import Ledger
from getbrolls.media import probe

PLAYLIST = """#EXTM3U
#EXT-X-MAP:URI="init.mp4"
#EXTINF:5.0,
piece-0.ts
#EXTINF:5.0,
#EXT-X-PROGRAM-DATE-TIME:2026-01-01T00:00:00Z
piece-1.ts
#EXTINF:4.0,
piece-2.ts
"""


def ffmpeg(*arguments):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, arguments)], check=True)


class PieceTests(unittest.TestCase):
    def test_the_window_covers_the_line_and_stays_inside_the_video(self):
        self.assertEqual((11.0, 24.0), fragments.window({"t": 15.0}, 3.0, 120))
        self.assertEqual((0.0, 11.0), fragments.window({"t": 2.0}, 3.0, 120))
        self.assertEqual((116.0, 120), fragments.window({"t": 120.0}, 3.0, 120))
        self.assertEqual((28.5, 42.5), fragments.window({"t": 30.0, "to": 42.0}, 5.0, 120))
        start, end = fragments.window({"t": 10.0, "to": 90.0}, 5.0, None)
        self.assertEqual(fragments.LONGEST_FRAGMENT_S, end - start)

    def test_only_the_needed_pieces_of_a_playlist_are_named(self):
        self.assertEqual((["piece-1.ts", "piece-2.ts"], 5.0, "init.mp4"), fragments._pieces(PLAYLIST, 6, 12))
        self.assertEqual(([], 0.0, "init.mp4"), fragments._pieces(PLAYLIST, 60, 70))

    def test_the_small_stream_is_h264_and_at_most_480_lines(self):
        def row(height, codec="avc1", protocol="m3u8_native"):
            return {"height": height, "width": height * 2, "vcodec": codec, "protocol": protocol, "url": str(height)}

        rows = [row(240), row(480), row(720), row(360, "vp9"), row(480, protocol="https")]
        self.assertEqual("480", fragments.small_stream({"formats": rows}))
        self.assertIsNone(fragments.small_stream({"formats": [row(720)]}))

    def test_a_stretch_never_contains_a_cut(self):
        self.assertEqual((0, 10), fragments.stretch([], 0, 10))
        self.assertEqual((3.1, 10), fragments.stretch([3.0], 0, 10))
        self.assertEqual((2.1, 6.9), fragments.stretch([2.0, 7.0], 0, 9))
        self.assertIsNone(fragments.stretch([1.0, 2.0], 0, 3))

    def test_a_quote_keeps_its_spoken_bounds_and_a_flat_start_is_skipped(self):
        base = {"start_s": 28.5, "length_s": 14.0, "cuts": [], "empty": []}
        said = {**base, "place": {"seconds": 3.0}, "shot": {"t": 30.0, "to": 40.0}}
        # The speaker is there a moment before the words, but never across a cut.
        self.assertEqual((0.3, 11.5), fragments._exact(said, 0, 0))
        self.assertEqual((1.1, 11.5), fragments._exact({**said, "cuts": [1.0]}, 0, 0))
        base = {"start_s": 29.5, "length_s": 13.0, "cuts": [], "empty": []}
        dark = {**base, "place": {"seconds": 3.0}, "shot": {"t": 33.0}, "empty": [0.0, 0.25, 0.5]}
        self.assertEqual((0.75, 4.75), fragments._exact(dark, 1, 12))
        self.assertIsNone(fragments._exact(dark, 0, 0))
        self.assertIsNone(fragments._exact(dark, 5, 40))

    @skip_unless_ffmpeg
    def test_cuts_black_seconds_and_missing_streams(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.mp4"
            sources = ["color=black:s=160x90:r=20:d=1", "testsrc=s=160x90:r=20:d=2", "mandelbrot=s=160x90:r=20"]
            inputs = [part for text in sources for part in ("-f", "lavfi", "-t", "2", "-i", text)]
            joined = "[0]format=yuv420p[a];[1]format=yuv420p[b];[2]format=yuv420p[c];[a][b][c]concat=n=3:v=1"
            ffmpeg(*inputs, "-filter_complex", joined, source)
            self.assertIn(3.0, [round(cut, 1) for cut in fragments.find_cuts(source)])
            empty = fragments.empty_seconds(source)
            self.assertEqual([0.0, 0.25, 0.5, 0.75], empty[:4])
            self.assertLess(max(empty), 1.1)

            def section(_url, target, start, end, **options):
                self.assertTrue(options["tolerant"])
                ffmpeg("-ss", start, "-i", source, "-t", end - start, target)

            target = root / "small.mp4"
            info = {"id": ONE, "webpage_url": "https://www.youtube.com/watch?v=" + ONE, "formats": []}
            with (
                patch.object(fragments.social, "download_segment", side_effect=section),
                patch.object(fragments, "record_warning") as warned,
            ):
                fragments.fetch_small(info, target, 1.0, 3.0)
            self.assertEqual("SMALL_COPY_FALLBACK", warned.call_args.args[0])
            self.assertAlmostEqual(2.0, probe(target)["duration_s"], delta=0.15)


@skip_unless_ffmpeg
class FragmentCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.media.cleanup)
        cls.clip = Path(cls.media.name) / "clip.mp4"
        ffmpeg("-f", "lavfi", "-i", "mandelbrot=size=320x180:rate=10", "-t", "13", "-pix_fmt", "yuv420p", cls.clip)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        run_cli("init-rules", project=self.project)
        save_catalogue(self.project, video(ONE, "Plant tour"), video(TWO, "Plant report", free=True), video(THREE))
        wanted = [{"video": ident, "t": 15.0, "kind": "place"} for ident in (ONE, TWO, ONE)]
        save_plan(self.project, place("intro-1", shots=wanted), place("intro-2", shots=[wanted[0] | {"video": THREE}]))
        self.args = Namespace(project=self.project, chapter=["ch-1"])
        self.verdicts = {"Plant tour": {}, "Plant report": {}, "A video": {"fits": "no"}}

    def ask(self, prompt, _schema, *, images, **_options):
        rows = []
        for line in prompt.splitlines():
            if line.startswith("Picture ") and " title: " in line:
                verdict = self.verdicts[line.rsplit("title: ", 1)[1]]
                row = {"picture": len(rows) + 1, "fits": "yes", "first": 1, "last": 12, "text_over": False}
                rows.append({**row, "filmed": True, "sharp": True, "note": "The plant", **verdict})
        self.assertEqual(len(images), len(rows))
        return {"pictures": rows}

    def fetch(self, info, target, _start, _end):
        if info["id"] in self.broken:
            raise ProviderError("gone")
        shutil.copyfile(self.clip, target)

    def run_command(self, broken=()):
        self.broken = broken
        metadata = [("--dump-single-json", i) for i in (ONE, TWO, THREE)]

        def social_run(arguments, **_options):
            ident = next(i for _flag, i in metadata if arguments[-1].endswith(i))
            return f'{{"id": "{ident}", "webpage_url": "{arguments[-1]}"}}', []

        with (
            patch.object(fragments.social, "run", side_effect=social_run),
            patch.object(fragments, "fetch_small", side_effect=self.fetch),
            patch.object(fragments, "ask", side_effect=self.ask),
        ):
            return fragments.fragments_command(self.args)

    def candidates(self):
        return Ledger(self.project, recover=False).data["items"]

    def test_checked_fragments_wait_for_the_person_and_failures_become_gaps(self):
        self.verdicts["Plant tour"] = {"text_over": True}
        result = self.run_command()
        self.assertIn(
            "2 place(s): 1 have a checked fragment, 2 option(s) in total, 1 lost their footage",
            result["summary"]["line"],
        )
        self.assertEqual(["intro-2"], result["lost_their_footage"])
        self.assertEqual(["footage", "gap"], [p["kind"] for p in plan(self.project)["places"]])
        best, second = sorted(self.candidates(), key=lambda c: c["place_rank"])
        # The clean picture wins over the one with a caption, whatever the planner preferred.
        self.assertEqual((TWO, ONE), (best["source_id"], second["source_id"]))
        for c in (best, second):
            self.assertEqual(("awaiting_approval", "pending"), (c["state"], c["approval"]["status"]))
            self.assertEqual(("intro", "intro-1"), (c["shot"], c["place"]))
            self.assertEqual((11.0, 14.0), (c["segment"]["start_s"], c["segment"]["end_s"]))
            self.assertAlmostEqual(3.0, c["draft"]["duration_s"], delta=0.15)
            self.assertTrue((Path(self.project) / "brolls" / c["draft"]["path"]).is_file())
            self.assertNotIn("local_path", c)
            self.assertFalse(c["output"].get("verified"))
        self.assertIn("Creative Commons", best["rights"]["license_name"])
        page = Path(result["review"]).read_text(encoding="utf-8")
        self.assertIn('id="chapter-player-data"', page)

    def test_an_animation_may_show_how_a_thing_works_but_never_an_event(self):
        self.verdicts["Plant tour"] = {"filmed": False, "text_over": True}
        self.verdicts["Plant report"] = {"filmed": False}
        self.assertIn("0 have a checked fragment", self.run_command()["summary"]["line"])
        self.assertEqual([], self.candidates())
        shots = [{"video": ident, "t": 15.0, "kind": "place"} for ident in (ONE, TWO)]
        save_plan(self.project, place("intro-1", wants="object", shots=shots))
        self.run_command()
        self.assertEqual([(TWO, False)], [(c["source_id"], c["check"]["filmed"]) for c in self.candidates()])

    def test_a_cut_file_that_ends_a_frame_late_is_still_previewed(self):
        def late(path):
            return {**probe(path), "duration_s": probe(path)["duration_s"] + 0.2}

        with (
            patch.dict(os.environ, {"GB_PREVIEW_MAX_SECONDS": "3"}),
            patch.object(fragments, "probe", side_effect=late),
        ):
            self.assertIn("1 have a checked fragment", self.run_command()["summary"]["line"])

    def test_a_finished_place_is_left_alone_and_a_rejected_option_stays_rejected(self):
        self.run_command()
        before = [c["id"] for c in self.candidates()]
        self.assertIn("0 place(s)", self.run_command()["summary"]["line"])
        run_cli("reject", "--candidate", before[0], "--reason", "No", project=self.project)
        # New words on the same place ask for new fragments; the person's refusal is not undone by them.
        data = plan(self.project)["places"]
        save_plan(self.project, place("intro-1", line="Otra frase", shots=data[0]["shots"]))
        self.run_command()
        states = {c["id"]: (c["state"], c["narration"]) for c in self.candidates()}
        self.assertEqual("rejected", states[before[0]][0])
        self.assertEqual(("awaiting_approval", "Otra frase"), states[before[1]])

    def test_a_line_planned_again_gets_the_new_shots_unless_one_was_approved(self):
        self.run_command()
        line = plan(self.project)["places"][0]["line"]
        later = [{"video": ONE, "t": 500.0, "kind": "person_speaking", "to": 508.0}]
        # The old moment is only an alternative now, and one video gives one option.
        later.append({"video": ONE, "t": 15.0, "kind": "place"})
        save_catalogue(self.project, video(ONE, "Plant tour", length_s=900), video(TWO, "Plant report"))
        save_plan(self.project, place("intro-1", line=line, shots=later))
        self.assertIn("1 place(s)", self.run_command()["summary"]["line"])
        self.assertEqual([(ONE, 498.8)], [(c["source_id"], c["segment"]["start_s"]) for c in self.candidates()])
        # The spoken words come first, even under a banner.
        save_plan(
            self.project, place("intro-1", line="Dijo", shots=[{"video": TWO, "t": 15.0, "kind": "place"}, *later])
        )
        self.verdicts["Plant tour"] = {"text_over": True, "fits": "weak"}
        self.run_command()
        best = min(self.candidates(), key=lambda c: c["place_rank"])
        self.assertEqual(ONE, best["source_id"])
        save_plan(self.project, place("intro-1", line="Dijo", shots=later))
        self.assertIn("0 place(s)", self.run_command()["summary"]["line"])

        ledger = Ledger(self.project)
        ledger.data["items"][0]["approval"]["status"] = "approved"
        ledger.save("test")
        said = ledger.data["items"][0]["narration"]
        save_plan(self.project, place("intro-1", line=said, shots=[{"video": THREE, "t": 15.0, "kind": "place"}]))
        self.assertIn("0 place(s)", self.run_command()["summary"]["line"])

    def test_one_video_that_cannot_be_fetched_does_not_stop_the_rest(self):
        self.run_command(broken=(TWO,))
        self.assertEqual([ONE], [c["source_id"] for c in self.candidates()])

    def test_a_refusal_by_the_source_stops_asking_and_keeps_the_plan(self):
        before, asked = plan(self.project), []

        def refuse(arguments, **_options):
            asked.append(arguments[-1])
            raise SourceRefusedError("too many requests")

        with patch.object(fragments.social, "run", side_effect=refuse), patch.object(fragments, "FETCH_WORKERS", 1):
            result = fragments.fragments_command(self.args)
        self.assertEqual(1, len(asked))
        self.assertIn("0 lost their footage. 2 wait", result["summary"]["line"])
        self.assertEqual(before, plan(self.project))
        self.assertIn("2 place(s): 1 have a checked fragment", self.run_command()["summary"]["line"])

    def test_full_quality_is_fetched_only_after_approval_and_covers_the_approved_seconds(self):
        self.run_command()
        c = self.candidates()[0]
        run = parse_args(["fetch", "--candidate", c["id"], "--project", str(self.project)])
        with self.assertRaisesRegex(ValueError, "approval missing"):
            commands.execute(run)
        run_cli("approve", "--candidate", c["id"], "--by", "Editor", "--statement", "Yes", project=self.project)
        run_cli("permit", "--candidate", c["id"], "--evidence", "Written permission", project=self.project)

        def section(url, target, start, end, **_options):
            self.assertEqual((c["source_url"], 11.0, 14.0), (url, start, end))
            shutil.copyfile(self.clip, target)

        with patch("getbrolls.social.download_segment", side_effect=section) as download:
            commands.execute(run)
        download.assert_called_once()
        done = Ledger(self.project).data["items"][0]
        self.assertTrue(done["output"]["verified"])
        self.assertAlmostEqual(3.0, done["output_media"]["duration_s"], delta=0.15)


if __name__ == "__main__":
    unittest.main()
