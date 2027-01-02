"""chapter-captions: who is seen, where and when, on the clips that the film shows."""

import json
import shutil
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401
from _chapter import make_project, place, save_plan
from _cli import run_cli
from _media import skip_unless_ffmpeg, synth_video
from _paths import ROOT

from getbrolls import chapter_captions as captions
from getbrolls import graphics_author, quote_media
from getbrolls.ledger import Ledger
from getbrolls.media import run
from getbrolls.models import candidate

PARSER = bool(shutil.which("node") and (ROOT / "scripts/graphics/node_modules/@babel/parser").is_dir())


def clip(name, title="Visit", **check):
    c = candidate("youtube", name, title)
    c |= {"place": name, "check": {"fits": "yes", "text_over": False, "note": "Two men shake hands.", **check}}
    c["creator"]["name"] = "Archive"
    return c


def shown(name, start, seconds, **changes):
    row = {"id": f"youtube:{name}", "beat": "intro", "kind": "broll", "start_s": start, "duration_s": seconds}
    seen = {"from": start, "to": start + seconds}
    return {**row, "file": f"{name}.mp4", "source_in_s": 0.0, "approved": False, **seen, **changes}


def answered(number, kind="event", **texts):
    row = {
        "clip": number,
        "kind": kind,
        "where": "",
        "date": "",
        "day": "",
        "who": "",
        "what": "",
        "channel": "",
        "proof": [],
    }
    return {**row, **texts}


class WordsTests(unittest.TestCase):
    def picture(self, title, uploaded="", told="", **place):
        said = {"id": "a-1", "line": "Boris Yeltsin llega a Kyiv en mayo.", "grade": "exact", **place}
        return {"clip": clip("a-1", title), "place": said, "uploaded": uploaded, "told": told or said["line"]}

    def test_every_word_of_a_caption_has_to_be_proved(self):
        picture = self.picture("Yeltsin and Kuchma, Kyiv, 31.05.97")
        date = {"date": "31 de mayo de 1997", "day": "1997-05-31"}
        right = answered(1, where="Kyiv", who="Boris Yeltsin", proof=["Kyiv,  31.05.97"], **date)
        self.assertEqual([], captions.wrong(right, picture))
        for changes, problem in (
            ({"proof": []}, "proof is empty"),
            ({"proof": ["in the Mariinskyi Palace"]}, "these words are not there: 'in the Mariinskyi Palace'"),
            ({"date": "30 de mayo de 1997", "day": "1997-05-30"}, "nothing confirms this part of the date: 30"),
            ({"date": "31 de mayo"}, "the date needs its year"),
            ({"what": "Visita número 7"}, "nothing says these numbers: 7"),
            ({"who": "x" * 70}, "is longer than 62"),
            ({"where": "", "date": "", "who": ""}, "neither who nor where nor when"),
        ):
            with self.subTest(changes=changes):
                self.assertIn(problem, "; ".join(captions.wrong({**right, **changes}, picture)))

    def test_a_date_that_only_the_plan_names_needs_a_witness(self):
        row = answered(1, where="Kyiv", date="8 de julio de 2024", day="2024-07-08", proof=["Strike"])
        wanted = "El hospital de Kyiv tras el misil del 8 de julio de 2024."
        for uploaded, sure in (("20240709", True), ("20240707", False), ("20250301", False), ("", False)):
            with self.subTest(uploaded=uploaded):
                problems = captions.wrong(row, self.picture("Strike", uploaded, shows=wanted))
                self.assertEqual(sure, not problems, problems)
        # A stand-in does not show what was wanted, so its date says nothing about this clip.
        stand_in = self.picture("Strike", "20240709", shows=wanted, grade="stand_in")
        self.assertIn("nothing confirms", captions.wrong(row, stand_in)[0])
        # The year may also come from what the narrator has said in the chapter before.
        summit = answered(1, where="Tokio", date="julio de 1993", day="1993-07", proof=["Summit"])
        shows = "La cumbre de Tokio, julio de 1993."
        said = self.picture("Summit", "20150721", shows=shows, told="En 1993 los precios subieron. Y en julio")
        self.assertEqual([], captions.wrong(summit, said))
        self.assertTrue(captions.wrong(summit, self.picture("Summit", "20150721", shows=shows)))

    def test_the_lines_stand_from_the_place_to_the_office(self):
        record = {"where": "Kyiv", "date": "1997", "who": "Boris Yeltsin", "what": "Presidente de Rusia", "zoom": 1.2}
        self.assertEqual(["Kyiv, 1997", "Boris Yeltsin", "Presidente de Rusia"], captions.lines(record))
        self.assertEqual(["Octubre de 2025", "Lee"], captions.lines({"date": "octubre de 2025", "who": "Lee"}))


class FilmTests(unittest.TestCase):
    def setUp(self):
        self.places = [place(f"intro-{n}") for n in range(1, 7)] + [place("later-1", chapter="ch-2")]
        self.places[3]["graphic"] = "intro-4"
        self.ledger = Namespace(data={"items": [clip(p["id"], text_over=p["id"] == "intro-5") for p in self.places]})

    def test_only_a_clip_that_is_seen_long_enough_can_take_a_caption(self):
        rows = [
            shown("intro-1", 0.0, 3.0),
            shown("intro-2", 3.0, 1.0),
            shown("intro-3", 4.0, 4.0),
            shown("x", 6.0, 3.0, id="graphic:intro-4", kind="graphic"),
            shown("intro-5", 9.0, 3.0),
            shown("intro-1", 12.0, 3.0),
            shown("x", 15.0, 3.0, id="graphic:opening-ch-2", kind="graphic"),
            shown("later-1", 18.0, 3.0),
        ]
        chapters = captions.film(self.ledger, self.places, rows)
        self.assertEqual(
            [("intro-1", True), ("intro-2", False), ("intro-3", False), ("intro-4", False), ("intro-5", True)],
            [(p["place"]["id"], p["able"]) for p in chapters["ch-1"][:5]],
        )
        # Shown again a moment later, it needs no second caption.
        self.assertEqual([("intro-1", False)], [(p["place"]["id"], p["able"]) for p in chapters["ch-1"][5:]])
        self.assertEqual(["ch-2"], list(captions.film(self.ledger, self.places, rows, ["ch-2"])))
        lettered = [p for p in chapters["ch-1"] if p["clip"] and captions.lettered(p, {})]
        self.assertEqual(["intro-5"], [p["place"]["id"] for p in lettered])
        self.assertFalse(captions.lettered(lettered[0], {"youtube:intro-5": {"zoom": 1.3}}))

    def test_the_model_reads_the_film_in_its_order_and_wrong_captions_are_asked_again(self):
        rows = [shown("intro-1", 0.0, 3.0), shown("intro-2", 3.0, 3.0), shown("intro-3", 6.0, 3.0)]
        rows.append(shown("x", 9.0, 3.0, id="graphic:intro-4", kind="graphic"))
        pictures = captions.film(self.ledger, self.places, rows)["ch-1"]
        first = {"captions": [answered(1, who="Ana", proof=["nobody"]), answered(2, "other")]}
        second = {"captions": [answered(1, who="Ana", proof=["Visit"])]}
        known, asked = {"youtube:intro-2": {"who": "Eva"}}, []

        def ask(prompt, _schema, *, step):
            asked.append((step, prompt))
            return first if len(asked) == 1 else second

        with patch.object(captions, "ask", side_effect=ask):
            found = captions.ask_captions(pictures, known, "es-ES", {})
        self.assertEqual({"youtube:intro-1": {"who": "Ana"}, "youtube:intro-3": {}}, found)
        self.assertEqual(["captions", "captions-fix"], [step for step, _prompt in asked])
        self.assertIn("PICTURE 1: these words are not there: 'nobody'", asked[1][1])
        text = asked[0][1]
        order = [
            text.index(part) for part in ("PICTURE 1 (3 s)", "the caption: Eva", "PICTURE 2 (3 s)", "a scene with")
        ]
        self.assertEqual(sorted(order), order)
        self.assertIn("Write in es-ES", text)
        # Everything is decided: no model is asked, also where the decision was that no caption is needed.
        with patch.object(captions, "ask", side_effect=AssertionError):
            self.assertEqual({}, captions.ask_captions(pictures, {**known, **found}, "es-ES", {}))


@skip_unless_ffmpeg
class EdgesTests(unittest.TestCase):
    def test_black_edges_count_only_in_pairs(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, box, shares in (
                ("old", "240:180:40:0", (0.75, 1.0)),
                ("cinema", "320:140:0:20", (1.0, 0.78)),
                ("night", "200:180:120:0", (1.0, 1.0)),
                ("black", "2:2:0:0", (1.0, 1.0)),
            ):
                with self.subTest(name=name):
                    path = Path(folder) / f"{name}.mp4"
                    wide, high, left, top = box.split(":")
                    draw = f"drawbox={left}:{top}:{wide}:{high}:gray:fill"
                    source = ["-f", "lavfi", "-i", "color=black:s=320x180:d=1:r=10"]
                    run(["ffmpeg", "-v", "error", "-y", *source, "-vf", draw, str(path)], op="test")
                    for share, found in zip(shares, quote_media.without_edges(path, 0, 1), strict=True):
                        self.assertAlmostEqual(share, found, delta=0.02)

    def test_a_small_picture_between_edges_on_all_sides_fills_the_frame(self):
        with patch.object(quote_media, "without_edges", return_value=(0.75, 0.9)):
            crop = captions._crop({"path": "x", "source_in_s": 0}, 1, {})
        zoom, middle = crop["zoom"], crop["focus"][1]
        self.assertGreater(zoom, 1 / 0.75)
        self.assertAlmostEqual(0.05, middle - 0.5 / zoom, delta=0.002)


@skip_unless_ffmpeg
class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        self.episode = self.project.parent
        run_cli("init-rules", project=self.project)
        run_cli("graphics-style", "--confirm-fps", "30", project=self.project)
        save_plan(self.project, *(place(f"intro-{n}") for n in (1, 2, 3)))
        ledger = Ledger(self.project)
        ledger.data["items"] = [clip("intro-1"), clip("intro-2"), clip("intro-3", text_over=True)]
        ledger.save("test")
        synth_video(self.episode / "intro-1.mp4", size="64x48")
        synth_video(self.episode / "intro-2.mp4", size="64x36")
        shutil.copyfile(self.episode / "intro-2.mp4", self.episode / "intro-3.mp4")
        self.visuals = self.episode / "visuals.json"
        rows = [shown("intro-1", 0.0, 2.5), shown("intro-2", 2.5, 2.5), shown("intro-3", 5.0, 2.5)]
        keys = ("id", "beat", "kind", "file", "start_s", "duration_s", "source_in_s", "approved")
        self.rows = [{key: row[key] for key in keys} for row in rows]
        self.export()
        names = {"chapter": None, "voice": None, "visuals": None, "file": None, "replace": False}
        self.args = Namespace(project=self.project, model="x", effort="high", **names)
        event = {"where": "Kyiv", "date": "1997", "day": "1997", "proof": ["Visit"]}
        self.answers = [answered(1, who="Ana", **event), answered(2, who="Eva", **event)]

    def export(self):
        self.visuals.write_text(json.dumps({"format": 1, "visuals": self.rows}), encoding="utf-8")

    def correct(self, *rows):
        path = self.episode / "captions-by-hand.json"
        path.write_text(json.dumps({"captions": rows}), encoding="utf-8")
        self.args.file = str(path)

    def run_command(self):
        def finished(_ledger, ident, spot, _base):
            row = {"id": "graphic:" + ident, "beat": spot[0], "kind": "graphic", "start_s": spot[1]}
            return {**row, "duration_s": spot[2]}

        with (
            patch.object(graphics_author, "validate_jsx"),
            patch.object(captions, "wrong", return_value=[]),
            patch.object(captions, "ask", return_value={"captions": self.answers}) as ask,
            patch.object(captions, "_render", side_effect=lambda _project, ready: (ready, [])),
            patch.object(captions, "finished_row", side_effect=finished),
        ):
            result = captions.captions_command(self.args)
        return result, json.loads(self.visuals.read_text(encoding="utf-8"))["visuals"], ask.call_count

    def scene(self, name):
        return Ledger(self.project, recover=False).data["graphics"]["occurrences"][f"caption-{name}"]

    def test_a_caption_gives_way_to_the_scenes_beside_it(self):
        scene = {"beat": "intro", "kind": "graphic"}
        rows = [{**scene, "start_s": 0.0, "duration_s": 2.516}, {**scene, "start_s": 4.99, "duration_s": 2.0}]
        beat, begins, seconds = captions._spot(shown("intro-2", 2.5, 2.5), rows)
        self.assertEqual(("intro", 2.516, 2.474), (beat, begins, round(seconds, 3)))
        elsewhere = [{**row, "beat": "later"} for row in rows]
        self.assertEqual(("intro", 2.5, 2.5), captions._spot(shown("intro-2", 2.5, 2.5), elsewhere))

    def test_finished_scenes_take_the_places_of_their_clips(self):
        result, rows, _asked = self.run_command()
        self.assertEqual(
            ["graphic:caption-intro-1", "graphic:caption-intro-2", "youtube:intro-3"], [r["id"] for r in rows]
        )
        self.assertEqual([(0.0, 2.5), (2.5, 2.5)], [(r["start_s"], r["duration_s"]) for r in rows[:2]])
        self.assertIn("2 of 3 clip(s) have a caption", result["summary"]["line"])
        self.assertIn("1 left alone because letters of others", result["summary"]["line"])
        first, second = (self.scene(f"intro-{n}")["scene_content"]["data"] for n in (1, 2))
        self.assertEqual((["Kyiv, 1997", "Ana"], False, "Archive"), (first["lines"], first["stands"], first["credit"]))
        # The picture of the same event keeps the first line; an old recording is enlarged to fill the frame.
        self.assertEqual((True, 1), (second["stands"], second["zoom"]))
        self.assertAlmostEqual(1.34, first["zoom"], delta=0.03)
        # The top of the recording stays at the top of the frame.
        self.assertEqual([0.5, round(0.5 / first["zoom"], 3)], first["focus"])
        self.assertEqual(10.0, self.scene("intro-1")["timing"]["start_s"])
        with self.assertRaisesRegex(ValueError, "has its captions already"):
            self.run_command()

    def test_decisions_are_kept_and_corrected_by_hand(self):
        self.run_command()
        before = self.scene("intro-1")
        self.export()
        self.assertEqual(0, self.run_command()[2])
        # A second run leaves a finished scene its files and their rights, or nothing could render or deliver it.
        self.assertEqual(before, self.scene("intro-1"))
        self.assertEqual(2, len(before["asset_refs"]))
        self.export()
        self.correct({"place": "intro-1", "none": True}, {"place": "intro-3", "zoom": 1.3, "who": "Eva"})
        result, rows, asked = self.run_command()
        self.assertEqual(0, asked)
        self.assertEqual(
            ["youtube:intro-1", "graphic:caption-intro-2", "graphic:caption-intro-3"], [r["id"] for r in rows]
        )
        self.assertEqual(1.3, self.scene("intro-3")["scene_content"]["data"]["zoom"])
        self.assertFalse(self.scene("intro-2")["scene_content"]["data"]["stands"])
        self.assertIn("0 left alone", result["summary"]["line"])
        self.correct({"place": "intro-9", "who": "Eva"})
        self.export()
        with self.assertRaisesRegex(ValueError, "stands at: intro-9"):
            self.run_command()

    @unittest.skipUnless(PARSER, "The pinned graphics installation is missing")
    def test_the_card_obeys_the_rules_for_authored_scenes(self):
        graphics_author.validate_jsx(captions.Caption.card)


if __name__ == "__main__":
    unittest.main()
