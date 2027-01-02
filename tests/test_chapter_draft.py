"""chapter-draft: the chapter as a film, with the problems that code and a watching model find."""

import json
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock, patch

import _isolation  # noqa: F401
from _chapter import ONE, TWO, make_project, place, save_catalogue, save_plan, video
from _cli import run_cli
from _media import skip_unless_ffmpeg, synth_video

from getbrolls import chapter_draft as draft
from getbrolls.chapter_catalog import folder
from getbrolls.codex_agent import usage_since
from getbrolls.http import ProviderError
from getbrolls.ledger import Ledger
from getbrolls.media import probe
from getbrolls.models import candidate


def shown(ident=ONE, start=0.0, end=5.0, **check):
    c = {"source_id": ident, "segment": {"start_s": start, "end_s": end}, "check": check}
    return {"file": Path("x.mp4"), "from_s": 0.0, "length_s": end - start, "candidate": c}


class CheckTests(unittest.TestCase):
    def test_code_finds_holes_repeats_and_weak_footage(self):
        speaking = [{"kind": "person_speaking", "t": 1.0}]
        places = [
            place("a-1", "graphics"),
            place("a-2", "gap"),
            place("a-3"),
            place("a-4"),
            place("a-5", seconds=12.0),
            place("a-6", seconds=12.0, shots=[{"kind": "person_speaking", "t": 1.0, "to": 20.0}]),
        ]
        pictures = [None, None, shown(fits="yes"), shown(start=4.0, end=8.0, fits="weak"), shown(TWO, 0, 12)]
        found = draft.check(places, [*pictures, shown(TWO, 40, 60, filmed=False)])
        self.assertEqual(
            [
                ("a-1", "graphic not made yet"),
                ("a-2", "no footage found"),
                ("a-4", "footage is only related to its line"),
                ("a-4", "same footage as a-3"),
                ("a-5", "one shot stays on screen for 12.0 s"),
                ("a-6", "computer animation instead of real footage"),
            ],
            found,
        )
        rows = [place(f"b-{n}", shots=speaking, seconds=5.8) for n in range(1, 4)]
        found = draft.check(rows, [shown(ONE, n * 10, n * 10 + 5) for n in range(3)])
        self.assertIn(("b-1", "picture is 0.8 s shorter than its line"), found)
        self.assertIn(("b-3", "speaking person number 3 in a row"), found)


@skip_unless_ffmpeg
class DraftTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        run_cli("init-rules", project=self.project)
        save_catalogue(self.project, video(ONE))
        episode = Path(self.project).parent
        for beat, seconds in (("intro", 6.4), ("speech", 3.6)):
            tone = ["-f", "lavfi", "-i", f"sine=duration={seconds}", str(episode / "voice" / f"{beat}.wav")]
            subprocess.run(["ffmpeg", "-v", "error", *tone], check=True)
        self.places = [
            place("intro-1", seconds=2.0),
            place("intro-2", "graphics", seconds=4.4, line="enriquece uranio"),
            place("speech-1", "gap", seconds=3.6, line="No quiero"),
        ]
        save_plan(self.project, *self.places)
        ledger = Ledger(self.project)
        c = candidate("youtube", ONE, "Plant", f"https://www.youtube.com/watch?v={ONE}")
        (ledger.root / "previews").mkdir(exist_ok=True)
        synth_video(ledger.root / "previews" / "one.mp4", duration=1)
        c.update(shot="intro", place="intro-1", narration="La planta", state="awaiting_approval")
        c["segment"] = {"start_s": 5.0, "end_s": 6.0, "revision": 1}
        c["draft"] = {"path": "previews/one.mp4", "sha256": "0" * 64, "duration_s": 1.0}
        ledger.add(c)
        ledger.save("test")
        self.args = Namespace(project=self.project, chapter=None, no_watch=False, model="watcher")
        self.log = folder(self.project) / "usage.jsonl"

    def test_the_draft_keeps_step_with_the_voice_and_reports_both_kinds_of_problems(self):
        seen = {}

        def look(work, prompt, model):
            seen.update(files=sorted(p.name for p in work.iterdir()), prompt=prompt, model=model)
            seen["lines"] = (work / "lines.txt").read_text(encoding="utf-8")
            problems = [
                {"place": 1, "problem": "wrong_subject", "why": "A test card"},
                {"place": 44, "problem": "clash", "why": "Nowhere"},
                {"place": 1, "problem": "invented", "why": "Unknown kind"},
            ]
            text = "Here it is:\n```json\n" + json.dumps({"watched": True, "problems": problems}) + "\n```"
            return text, {"input_tokens": 10, "output_tokens": 2, "cache_read_tokens": 3}

        before = (Path(self.project) / "brolls" / "manifest.json").read_bytes()
        with patch.object(draft, "look", side_effect=look):
            result = draft.draft_command(self.args)
        self.assertEqual(["draft.mp4", "lines.txt"], seen["files"])
        self.assertIn("1. 0.0-2.0: La planta\n2. 2.0-6.9 [empty]: enriquece uranio", seen["lines"])
        chapter = result["chapters"][0]
        self.assertEqual(
            (3, 1, 2, 11.0), tuple(chapter[k] for k in ("places", "with_picture", "voiced_beats", "seconds"))
        )
        self.assertAlmostEqual(11.0, probe(chapter["draft"])["duration_s"], delta=0.1)
        self.assertEqual(
            [
                ("intro-1", "code", 0.0),
                ("intro-1", "model", 0.0),
                ("intro-2", "code", 2.0),
                ("speech-1", "code", 6.9),
            ],
            [(row["place"], row["found_by"], round(row["at_s"], 1)) for row in chapter["problems"]],
        )
        self.assertEqual("wrong_subject: A test card", chapter["problems"][1]["problem"])
        self.assertEqual(
            [("watch", "watcher", 10)], [(m["step"], m["model"], m["input_tokens"]) for m in result["models"]]
        )
        self.assertEqual(before, (Path(self.project) / "brolls" / "manifest.json").read_bytes())

    def test_still_frames_are_checked_when_the_model_cannot_watch(self):
        answer = {
            "problems": [
                {"picture": 1, "place": 1, "problem": "quality", "why": "Blurred"},
                {"picture": 1, "place": 2, "problem": "quality", "why": "An empty place"},
            ]
        }
        blind = ('{"watched": false, "problems": []}', {})
        for failure in (Mock(return_value=blind), Mock(side_effect=OSError("no program"))):
            with (
                patch.object(draft, "look", failure),
                patch.object(draft, "ask", return_value=answer) as ask,
                patch.object(draft, "record_warning") as warned,
            ):
                problems = draft.draft_command(self.args)["chapters"][0]["problems"]
            self.assertEqual("DRAFT_NOT_WATCHED", warned.call_args.args[0])
            self.assertEqual(["intro-1"], [row["place"] for row in problems if row["found_by"] == "model"])
            self.assertEqual(1, len(ask.call_args.kwargs["images"]))
        self.assertEqual([2], [row["failed"] for row in usage_since(self.log)])

    def test_footage_of_another_colour_standard_does_not_change_the_film_midway(self):
        root, shown = Path(self.project), []
        for standard in ("bt709", "smpte170m"):
            source = ["-f", "lavfi", "-i", "testsrc=size=160x90:duration=1:rate=10", "-pix_fmt", "yuv420p"]
            target = root / f"{standard}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", *source, "-colorspace", standard, str(target)], check=True)
            shown.append({"file": target, "from_s": 0})
        places = [place(f"intro-{n}", seconds=1.0) for n in range(3)]
        draft.build(root / "draft.mp4", places, [*shown, None], {"intro": {"pause_s": 0.0}})
        asked = ["-select_streams", "v", "-show_entries", "frame=color_space,color_range", "-of", "csv=p=0"]
        frames = subprocess.run(
            ["ffprobe", "-v", "error", *asked, str(root / "draft.mp4")], check=True, capture_output=True, text=True
        ).stdout.split()
        # The filters that pick the still frames would start counting anew where it changes.
        self.assertEqual((75, {"tv,bt709"}), (len(frames), {frame.rstrip(",") for frame in frames}))

    def test_a_quotation_brings_its_own_sound_at_its_early_start(self):
        root = Path(self.project)
        source = ["-f", "lavfi", "-i", "testsrc=size=160x90:duration=3:rate=10", "-f", "lavfi", "-i", "sine=duration=3"]
        scene = root / "scene.mp4"
        subprocess.run(["ffmpeg", "-v", "error", *source, "-pix_fmt", "yuv420p", str(scene)], check=True)
        places = [place("intro-1"), place("intro-2", start_s=2.0, graphic_lead_s=0.5)]
        shown = [None, {"file": scene, "from_s": 0, "sound": True}]
        exact = draft.build(root / "draft.mp4", places, shown, {"intro": {"pause_s": 0.0}})
        self.assertEqual([1.52, 2.48], exact)
        found = ["-af", "silencedetect=noise=-50dB:d=0.3", "-f", "null", "-"]
        report = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", str(root / "draft.mp4"), *found],
            check=True,
            capture_output=True,
            text=True,
        ).stderr
        self.assertAlmostEqual(1.52, float(report.split("silence_end: ")[1].split()[0]), delta=0.1)

    def test_a_quotation_still_waiting_for_its_source_is_reported(self):
        card = {"kind": "quote", "big": "No", "label": "", "source": ""}
        shown = {"file": "x", "from_s": 0, "length_s": 9.0, "candidate": {"check": {}}, "sound": False}
        quoted = place("intro-1", "document", card=card)
        self.assertEqual([draft.NOT_AT_SOURCE], draft._of_one_place(quoted, None))
        self.assertEqual([draft.NOT_AT_SOURCE], draft._of_one_place(quoted, shown))
        self.assertEqual([], draft._of_one_place(quoted, {**shown, "candidate": None}))

    def test_a_long_chapter_is_watched_in_short_stretches_without_the_empty_ones(self):
        shown = [{"file": "x"}] * 3 + [None] + [{"file": "x"}] * 3
        film = [({"id": str(n)}, picture, n * 30.0, 30.0) for n, picture in enumerate(shown)]
        # One minute fits into a stretch, a minute and a half does not.
        self.assertEqual(["01", "23", "45", "6"], ["".join(row[0]["id"] for row in p) for p in draft._parts(film)])
        self.assertEqual([], draft._parts(film[3:4]))

    def test_the_code_checks_work_without_any_model(self):
        self.args.no_watch = True
        with patch.object(draft, "look") as look:
            result = draft.draft_command(self.args)
        look.assert_not_called()
        self.assertEqual([], result["models"])

    def test_a_broken_picture_stops_the_draft_and_keeps_the_last_one(self):
        self.args.no_watch = True
        target = Path(draft.draft_command(self.args)["chapters"][0]["draft"])
        kept = target.read_bytes()
        (Path(self.project) / "brolls" / "previews" / "one.mp4").write_bytes(b"broken")
        with patch("getbrolls.codex_agent.record_warning"), self.assertRaisesRegex(ValueError, "could not be built"):
            draft.draft_command(self.args)
        self.assertEqual(kept, target.read_bytes())

    def test_a_missing_plan_says_what_to_run(self):
        save_plan(self.project)
        with self.assertRaisesRegex(ValueError, "chapter-plan first"):
            draft.draft_command(self.args)
        self.assertTrue(issubclass(ProviderError, ValueError))


if __name__ == "__main__":
    unittest.main()
