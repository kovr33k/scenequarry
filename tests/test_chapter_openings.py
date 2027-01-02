"""chapter-openings: a film or a map between the last picture of a chapter and the first one of the next."""

import json
import shutil
import tempfile
import unittest
import wave
from argparse import Namespace
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import _isolation  # noqa: F401
from _chapter import BEATS, make_project, write_voice
from _cli import run_cli
from _media import skip_unless_ffmpeg, synth_audio, synth_image, synth_video
from _paths import ROOT

from getbrolls import chapter_openings as openings
from getbrolls import graphics_author, quote_media, quote_scenes
from getbrolls.ledger import Ledger
from getbrolls.models import candidate

PARSER = bool(shutil.which("node") and (ROOT / "scripts/graphics/node_modules/@babel/parser").is_dir())
WORDS = [("Y", 0.0), ("en", 0.4), ("Europa,", 0.8), ("Rusia.", 1.6)]


def row(name, beat, start, seconds, **changes):
    shown = {"id": name, "beat": beat, "kind": "broll", "file": f"{name}.mp4", "start_s": start}
    return {**shown, "duration_s": seconds, "source_in_s": 0.0, "approved": False, **changes}


def speak(path):
    """Seven seconds of a plain recording, silent in every other tenth."""
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        file.writeframes(array("h", [(n // 800 % 2) * (n % 16 - 8) * 1000 for n in range(56000)]).tobytes())


class TimesTests(unittest.TestCase):
    def test_a_second_is_a_number_or_counted_from_the_end_or_from_words(self):
        self.assertEqual(1.5, openings._second(1.5, WORDS, 8.0))
        self.assertEqual(6.7, openings._second(-1.3, WORDS, 8.0))
        self.assertEqual(0.5, openings._second(["en Europa", 0.1], WORDS, 8.0))
        with self.assertRaisesRegex(ValueError, "does not say 'China'"):
            openings._second(["China", 0], WORDS, 8.0)

    def test_every_second_of_a_map_is_read_and_nothing_else(self):
        described = {"to": [21.9, -54.2], "go_s": -1, "names": [{"rows": ["Polonia"], "from_s": ["Rusia", -0.3]}]}
        told = {"to": [21.9, -54.2], "go_s": 7.0, "names": [{"rows": ["Polonia"], "from_s": 1.3}]}
        self.assertEqual(told, openings._timed(described, WORDS, 8.0))

    def test_the_film_waits_for_a_scene_that_runs_into_the_silence(self):
        words = [{"text": text, "start_s": at} for text, at in WORDS]
        border = {"old": {"id": "one", "start_s": 10.0, "duration_s": 2.0, "words": words}}
        self.assertEqual((2.0, 3.3), openings.span(border, {}, [], 30))
        scene = {"beat": "one", "kind": "graphic", "to": 12.5}
        self.assertEqual((2.5, 3.3), openings.span(border, {}, [scene], 30))
        # A map begins on words of the old chapter and ends with the silence.
        begins, seconds = openings.span(border, {"starts_s": ["Y en Europa", 0], "silence_s": 3.0}, [], 30)
        self.assertEqual((0.0, 5.0), (begins, seconds))


class PicturesTests(unittest.TestCase):
    def test_a_graphic_is_seen_above_the_footage_under_it(self):
        rows = [row("under", "one", 0.0, 4.0, source_in_s=7.0), row("above", "one", 1.0, 2.0, kind="graphic")]
        shown = openings.placed(rows, Path("x"), {"one": 10.0})
        self.assertEqual(("under", 7.5), self.seen(shown, 10.5))
        self.assertEqual(("above", 0.5), self.seen(shown, 11.5))
        self.assertEqual(("under", 10.5), self.seen(shown, 13.5))
        with self.assertRaisesRegex(ValueError, "nothing is on the screen"):
            openings._seen(shown, 14.0)

    def seen(self, shown, when):
        found, at = openings._seen(shown, when)
        return found["id"], round(at, 3)

    def test_pictures_give_way_to_an_opening(self):
        rows = [row("a", "one", 0.0, 3.0), row("b", "one", 3.0, 3.0), row("c", "one", 6.0, 2.0), row("d", "two", 3, 1)]
        left = openings._without(rows, "one", 2.0, 7.0)
        self.assertEqual(
            [("a", 0.0, 2.0, 0.0), ("c", 7.0, 1.0, 1.0), ("d", 3, 1, 0.0)],
            [(r["id"], r["start_s"], r["duration_s"], r["source_in_s"]) for r in left],
        )

    def test_a_finished_opening_is_a_picture_of_the_old_beat(self):
        graphic = {
            "occurrences": {"opening-x": {"current_version": "v1"}},
            "versions": {"v1": {"artifact": {"path": "previews/opening.mp4"}}},
        }
        base = Path("episode").resolve()
        ledger = SimpleNamespace(root=base / "brolls", data={"graphics": graphic, "items": []})
        with patch.object(openings.graphics, "version_readiness", return_value={"deliverable": True}):
            made = openings.finished_row(ledger, "opening-x", ("one", 2.0, 3.3), base)
        self.assertEqual(("graphic:opening-x", "one", "graphic"), (made["id"], made["beat"], made["kind"]))
        self.assertEqual(
            ("brolls/previews/opening.mp4", 2.0, 3.3), tuple(made[k] for k in ("file", "start_s", "duration_s"))
        )
        self.assertTrue(made["approved"])


@skip_unless_ffmpeg
class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        self.episode = self.project.parent
        run_cli("init-rules", project=self.project)
        beats = json.loads((self.episode / "beats.json").read_text(encoding="utf-8"))
        beats["chapters"] = [{"id": "ch-1", "title": "Uno"}, {"id": "ch-2", "title": "Arabia y Turquía"}]
        (self.episode / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
        write_voice(self.episode, [beat["id"] for beat in BEATS])
        for beat in BEATS:
            speak(self.episode / "voice" / f"{beat['id']}.wav")
        for name in ("last", "next", "other"):
            synth_video(self.episode / f"{name}.mp4", size="64x64")
        self.visuals = self.episode / "visuals.json"
        self.write(row("last", "speech", 0.0, 3.6), row("next", "later", 0.0, 1.6))
        self.args = Namespace(project=self.project, chapter=None, voice=None, visuals=None, file=None)

    def write(self, *rows):
        self.visuals.write_text(json.dumps({"format": 1, "visuals": rows}), encoding="utf-8")

    def correct(self, **changes):
        path = self.episode / "openings-by-hand.json"
        path.write_text(json.dumps({"openings": [{"chapter": "ch-2", **changes}]}), encoding="utf-8")
        self.args.file = str(path)

    def run_command(self, failed=()):
        def finished(_ledger, ident, place, _base):
            return row("graphic:" + ident, place[0], place[1], place[2], kind="graphic")

        def draw(_project, ready):
            return [one for one in ready if one not in failed], [one for one in ready if one in failed]

        with (
            patch.object(graphics_author, "validate_jsx"),
            patch.object(openings, "_render", side_effect=draw),
            patch.object(openings, "finished_row", side_effect=finished),
        ):
            result = openings.openings_command(self.args)
        return result, json.loads(self.visuals.read_text(encoding="utf-8"))

    def occurrence(self):
        return Ledger(self.project, recover=False).data["graphics"]["occurrences"]["opening-ch-2"]

    def test_a_film_runs_from_the_last_picture_to_the_first_one_in_a_longer_silence(self):
        pack = self.episode / "style"
        (pack / "sounds").mkdir(parents=True)
        synth_audio(pack / "sounds" / "opening-film.m4a", duration=4)
        (self.project / "brolls" / ".graphics-style-path").write_text(str(pack), encoding="utf-8")
        result, data = self.run_command()
        self.assertEqual(({}, []), (result["waiting"], result["failed"]))
        opening = next(r for r in data["visuals"] if r["kind"] == "graphic")
        self.assertEqual(("speech", 3.6, 3.3), tuple(opening[k] for k in ("beat", "start_s", "duration_s")))
        self.assertEqual({"speech": 3.3}, data["pauses"])
        self.assertEqual([("last", 3.6), ("next", 1.6)], [(r["id"], r["duration_s"]) for r in data["visuals"][::2]])
        occ = self.occurrence()
        self.assertEqual(("ch-2", "Arabia y Turquía"), (occ["chapter_id"], occ["narration"]))
        shown = occ["scene_content"]["data"]
        self.assertEqual((2, "CAPÍTULO", "Arabia y Turquía"), tuple(shown[k] for k in ("number", "label", "title")))
        self.assertEqual((4900, 700), (len(shown["before"]), len(shown["after"])))
        # Before the recording begins there is silence, and its own silence is seen too.
        self.assertEqual(([0.0], 1.0), (sorted(set(shown["before"][:1400])), max(shown["before"])))
        self.assertEqual((0.0, 1.0), (shown["after"][50], max(shown["after"][100:200])))
        self.assertEqual(
            {"unknown"}, {use["rendered_use"] for use in occ["material_use"] if use["ref"].endswith("mp4")}
        )
        sound = occ["audio"]["effects"][0]
        self.assertEqual(("sounds/opening-film.m4a", 0, 3.3), (sound["ref"], sound["start_frame"], sound["duration_s"]))

    def test_it_is_made_once_for_one_export(self):
        self.write(row("last", "speech", 0.0, 3.6), row("graphic:opening-ch-2", "speech", 3.6, 3.3, kind="graphic"))
        with self.assertRaisesRegex(ValueError, "run visuals-export first"):
            self.run_command()

    def test_a_second_run_leaves_a_finished_opening_its_files(self):
        self.run_command()
        before = self.occurrence()
        self.assertTrue(before["asset_refs"])
        self.write(row("last", "speech", 0.0, 3.6), row("next", "later", 0.0, 1.6))
        self.run_command()
        self.assertEqual(before, self.occurrence())

    def test_a_map_takes_its_place_from_the_pictures_of_the_old_chapter(self):
        flight = {
            "from": [1, 2],
            "to": [3, 4],
            "low": 9,
            "go_s": 0.5,
            "land_s": -1,
            "looks": [],
            "lit": [],
            "names": [],
        }
        self.correct(starts_s=["pero haremos", 0], silence_s=2.0, map=flight, sounds=[["tick-ui", ["lo", 0], 0.3]])
        _result, data = self.run_command()
        last, opening, _next = data["visuals"]
        self.assertEqual((2.0, 2.0, 3.6), (last["duration_s"], opening["start_s"], opening["duration_s"]))
        self.assertEqual({"speech": 2.0}, data["pauses"])
        shown = self.occurrence()["scene_content"]["data"]
        self.assertEqual((0.5, 2.6), (shown["map"]["go_s"], shown["map"]["land_s"]))
        self.assertNotIn("before", shown)

    def test_a_person_can_name_another_first_picture(self):
        self.run_command()
        self.write(row("last", "speech", 0.0, 3.6), row("next", "later", 0.0, 1.6))
        ledger = Ledger(self.project)
        item = candidate("youtube", "other", "Other", "https://www.youtube.com/watch?v=other")
        source = {"local_path": str(self.episode / "other.mp4"), "local_start_s": 0.0}
        item.update(shot="later", narration="x", state="awaiting_approval", **source)
        item["segment"] = {"start_s": 1.0, "end_s": 5.0, "revision": 1}
        ledger.add(item)
        ledger.save("test")
        self.correct(next={"clip": item["id"], "until_s": ["aquí", 0], "zoom": 1.4, "focus": [0.5, 0.4]})
        _result, data = self.run_command()
        first = [r for r in data["visuals"] if r["beat"] == "later"]
        self.assertEqual([(0.0, 1.2, 1.0)], [(r["start_s"], r["duration_s"], r["source_in_s"]) for r in first[:1]])
        self.assertEqual(
            [("next", 1.2, 0.4, 1.2)], [(r["id"], r["start_s"], r["duration_s"], r["source_in_s"]) for r in first[1:]]
        )
        self.assertEqual(1.4, self.occurrence()["scene_content"]["data"]["next"]["zoom"])

    def test_without_a_picture_or_a_rendering_the_voice_goes_on_as_before(self):
        result, data = self.run_command(failed=("opening-ch-2",))
        self.assertEqual((["opening-ch-2"], {}), (result["failed"], data["pauses"]))
        self.write(row("last", "speech", 0.0, 3.6))
        result, data = self.run_command()
        self.assertIn("nothing is on the screen", result["waiting"]["ch-2"])
        self.assertEqual((1, {}), (len(data["visuals"]), data["pauses"]))

    def test_the_picture_goes_on_or_stands_still(self):
        target = self.episode / "cut.mp4"
        quote_media.cut_picture(self.episode / "last.mp4", 5.5, 1.0, target, still=False)
        found = quote_media.probe(target)
        self.assertEqual((1920, 1080, 1.2), (found["width"], found["height"], round(found["duration_s"], 2)))
        synth_image(self.episode / "still.png")
        quote_media.cut_picture(self.episode / "last.mp4", 0.02, 1.0, target, still=True)
        self.assertEqual(1.2, round(quote_media.probe(target)["duration_s"], 2))

    @unittest.skipUnless(PARSER, "The pinned graphics installation is missing")
    def test_the_scene_obeys_the_rules_for_authored_scenes(self):
        graphics_author.validate_jsx(openings.CARD)


class SoundTests(unittest.TestCase):
    def test_a_sound_can_be_heard_twice_and_keeps_its_level_beside_the_voice(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sounds").mkdir()
            (root / "sounds" / "tick.mp3").write_bytes(b"x")
            sounds = [("tick", 0.0, 0.5), ("tick", 1.0, 0.5), ("missing", 0.0, 0.5)]
            scene = SimpleNamespace(
                ledger=SimpleNamespace(root=root), times={"level": -22.0}, sounds=sounds, voice_of=None
            )
            with patch.object(quote_media, "sound_seconds", return_value=0.1):
                made = quote_scenes._effects(scene, 30, 60)
        self.assertEqual([("tick", 0), ("tick-1", 30)], [(e["id"], e["start_frame"]) for e in made])
        self.assertEqual([0.251, 0.251], [e["gain"] for e in made])


if __name__ == "__main__":
    unittest.main()
