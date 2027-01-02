"""chapter-graphics: planned graphics become scenes with exact time, exact facts and a ready template."""

import json
import shutil
import tempfile
import threading
import time
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401
from _chapter import INTRO, SPEECH, make_project, place, save_plan, write_voice
from _cli import run_cli
from _paths import ROOT
from test_graphics_style import pack_fixture

from getbrolls import chapter_graphics as scenes
from getbrolls import graphics_author
from getbrolls.chapter_plan import plan
from getbrolls.ledger import Ledger
from getbrolls.models import candidate
from getbrolls.runtime import project_lock

PARSER = bool(shutil.which("node") and (ROOT / "scripts/graphics/node_modules/@babel/parser").is_dir())
FIRST, SECOND = "El director habla en Viena.", "La planta enriquece uranio al 60 % desde hace un año."
QUOTED = "No quiero ninguna bomba, pero haremos lo mismo"


class PieceTests(unittest.TestCase):
    def test_neighbours_of_one_beat_share_a_scene_up_to_its_longest_length(self):
        rows = [
            place("a-1", "graphics", seconds=5.0),
            place("a-2", "graphics", seconds=5.0),
            place("a-3", "graphics", seconds=5.0),
            place("a-4"),
            place("a-5", "graphics"),
            place("b-1", "graphics"),
        ]
        self.assertEqual(
            [["a-1", "a-2"], ["a-3"], ["a-5"], ["b-1"]], [[p["id"] for p in group] for group in scenes.scenes(rows)]
        )

    def test_neighbours_that_are_all_cards_need_no_author(self):
        def row(ident, card):
            return {"id": ident, "beat": "a", "kind": "graphics", "seconds": 3.0, "card": card}

        def ids(*rows):
            return [[p["id"] for p in group] for group in scenes.scenes(rows)]

        card = {"kind": "number", "big": "60 %"}
        self.assertEqual([["a-1"], ["a-2"]], ids(row("a-1", card), row("a-2", card)))
        self.assertEqual([["a-1", "a-2"]], ids(row("a-1", card), row("a-2", None)))

    def test_anchors_end_at_punctuation_or_after_a_few_words(self):
        said = [
            (w, float(n))
            for n, w in enumerate(["Uno", "dos,", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve"])
        ]
        self.assertEqual(
            [(0.0, "Uno dos,"), (2.0, "tres cuatro cinco seis siete ocho"), (8.0, "nueve")], scenes.anchors(said)
        )

    def test_facts_keep_the_dossier_wording_and_name_its_publishers(self):
        body = "The agency reports 60 percent (Agency report, 12.05.2026). [[material:report.pdf]]"
        claims = [
            {"quote": "enriquece uranio al 60 %", "degree": "confirmed", "conclusions": ["conclusion:1", "gone:2"]},
            {"quote": "otra cosa distinta que nadie dice", "conclusions": ["conclusion:1"]},
        ]
        record = scenes.facts(claims, {"conclusion:1": ("It enriches", body)}, SECOND)
        self.assertEqual(1, len(record["values"]))
        value, source = record["values"][0], record["sources"][0]
        self.assertEqual("enriquece uranio al 60 %", value["value"])
        self.assertEqual(
            "confirmed: It enriches. The agency reports 60 percent (Agency report, 12.05.2026).", value["definition"]
        )
        self.assertEqual(("Agency report, 12.05.2026", [source["id"]]), (source["title"], value["source_ids"]))

    def test_the_number_is_found_in_the_spoken_words(self):
        said = [(w, n * 0.4) for n, w in enumerate(SECOND.split())]
        self.assertEqual([("60", 2.0), ("%", 2.4)][:1], scenes._find("60 %", said)[:1])
        self.assertEqual(said, scenes._find("sesenta", said))


class GraphicsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        run_cli("init-rules", project=self.project)
        number = {"kind": "number", "big": "60 %", "label": "Uranio 235", "source": "Agencia, 2026"}
        quote = {"kind": "quote", "big": QUOTED, "label": "El líder, 2018", "source": ""}
        save_plan(
            self.project,
            place("intro-1", "graphics", line=FIRST, seconds=2.0),
            place("intro-2", line="x"),
            place("intro-3", "graphics", line=SECOND, start_s=2.0, seconds=4.4, card=number),
            place("speech-1", "graphics", line=SPEECH, seconds=3.6, card=quote),
            place("speech-2", "graphics", line=SPEECH, seconds=3.6, card=number),
        )
        self.args = Namespace(
            project=self.project, chapter=["ch-1"], author=0, workers=2, model="first", fallback="second"
        )
        self.rendered = []

    def render(self, ledger, args):
        self.rendered.append((args.occurrence, args.repair))
        raise RuntimeError("no renderer in this test")

    def run_command(self):
        with (
            patch.object(graphics_author, "validate_jsx"),
            patch.object(scenes.graphics, "render_command", side_effect=self.render),
            patch.object(scenes, "record_warning"),
        ):
            return scenes.graphics_command(self.args)

    def occurrences(self):
        return Ledger(self.project, recover=False).data["graphics"]["occurrences"]

    def content(self, ident):
        folder = next((Path(self.project) / "brolls" / "graphics-data" / "cards").glob(f"{ident}-*"))
        return json.loads((folder / "content.json").read_text(encoding="utf-8"))

    def test_another_command_gets_the_project_between_two_scenes(self):
        order = []

        def other():
            with project_lock(self.project, timeout=20):
                order.append("other")

        def slow(_ledger, args):
            if not order:
                thread.start()
            order.append(args.occurrence)
            time.sleep(0.3)
            raise RuntimeError("no renderer in this test")

        thread = threading.Thread(target=other)
        with patch.object(self, "render", slow):
            self.run_command()
        thread.join(30)
        self.assertEqual(["intro-3", "other", "speech-2"], order)

    def test_a_project_with_footage_needs_its_frame_rate_first(self):
        ledger = Ledger(self.project)
        ledger.data["items"].append(candidate("youtube", "abcdefghijk", "Visit"))
        ledger.save("test")
        with self.assertRaisesRegex(ValueError, "graphics-style --confirm-fps"):
            self.run_command()

    def test_scenes_get_the_voice_clock_the_facts_and_their_template(self):
        result = self.run_command()
        self.assertIn("3 scene(s): 2 from templates, 1 need an author", result["summary"]["line"])
        self.assertEqual((["intro-1"], ["intro-3", "speech-2"]), (result["waiting"], sorted(result["failed"])))
        found = self.occurrences()
        timing = found["intro-3"]["timing"]
        self.assertEqual(("explicit", 12.0, 4.4), (timing["basis"], timing["start_s"], round(timing["duration_s"], 3)))
        self.assertIn("Vista", found["intro-1"]["purpose"].replace("La planta desde el aire", "Vista"))
        self.assertIn("(es-ES)", found["intro-1"]["purpose"])
        self.assertIn(INTRO, found["intro-1"]["chapter_context"])
        self.assertIn("facts", found["intro-3"])
        card = self.content("intro-3")
        self.assertEqual({"label": "Uranio 235", "source": "Agencia, 2026", "big": "60 %"}, card["data"])
        self.assertEqual(14.0, card["beats"][0]["at_s"])
        # Quoted words are never a graphic, not even in a plan made when they were.
        self.assertNotIn("speech-1", found)
        places = {p["id"]: p for p in plan(self.project)["places"]}
        self.assertEqual(("intro-1", 0.0), (places["intro-1"]["graphic"], places["intro-1"]["graphic_from_s"]))
        self.assertNotIn("graphic", places["intro-2"])

    def test_a_pack_may_want_every_number_designed(self):
        pack = Path(self.project).parent / "pack"
        manifest = pack_fixture(pack)
        (pack / "style.json").write_text(json.dumps({**manifest, "numbers": "scene"}))
        run_cli("graphics-style", "--pack", pack, project=self.project)
        result = self.run_command()
        self.assertIn("3 scene(s): 0 from templates, 3 need an author", result["summary"]["line"])
        found = self.occurrences()
        self.assertIn("The number to remember: 60 % (Uranio 235; Agencia, 2026).", found["intro-3"]["purpose"])
        self.assertNotIn("scene_content", found["intro-3"])
        number = {"id": "a-1", "beat": "a", "kind": "graphics", "seconds": 3.0, "card": {"kind": "number"}}
        rows = [number, {**number, "id": "a-2"}]
        self.assertEqual([1, 1], [len(group) for group in scenes.scenes(rows)])
        self.assertEqual([2], [len(group) for group in scenes.scenes(rows, cards=False)])

    def test_running_again_changes_nothing_until_the_voice_moves(self):
        self.run_command()
        before = json.dumps(self.occurrences(), sort_keys=True)
        self.run_command()
        self.assertEqual(before, json.dumps(self.occurrences(), sort_keys=True))
        write_voice(Path(self.project).parent, beats=("speech",))
        self.run_command()
        self.assertEqual(10.0, self.occurrences()["speech-2"]["timing"]["start_s"])
        self.assertEqual("estimated", self.occurrences()["intro-3"]["timing"]["basis"])

    def test_only_the_asked_number_of_scenes_reaches_a_model(self):
        self.args.author = 1
        with patch.object(scenes, "make_scene", return_value="first") as make:
            result = self.run_command()
        self.assertEqual([("intro-1", ["first", "second"])], [call.args[1:] for call in make.call_args_list])
        self.assertEqual({"intro-1": "first"}, result["authored"])

    def test_a_scene_is_repaired_once_then_given_to_the_fallback(self):
        self.run_command()
        turns = []

        def author(_project, _ident, model, repair):
            turns.append((model, repair))
            if model == "first":
                raise ValueError("bad scene")

        for failed, expected in (
            (True, [("first", True), ("first", True), ("second", True)]),
            (False, [("first", False), ("second", False)]),
        ):
            turns.clear()
            with (
                patch.object(scenes, "_author", side_effect=author),
                patch.object(scenes, "_failed_render", return_value=failed),
                patch.object(scenes, "record_warning"),
            ):
                self.assertEqual("second", scenes.make_scene(self.project, "intro-1", ["first", "second"]))
            self.assertEqual(expected, turns)

    def test_a_plan_without_graphics_says_so(self):
        save_plan(self.project, place("intro-1"))
        with self.assertRaisesRegex(ValueError, "no graphics"):
            self.run_command()

    @unittest.skipUnless(PARSER, "The pinned graphics installation is missing")
    def test_the_templates_obey_the_rules_for_authored_scenes(self):
        for card in sorted(scenes.CARDS.glob("*.jsx")):
            graphics_author.validate_jsx(card)
        self.assertEqual(
            {"caption.jsx", "number.jsx", "opening.jsx", "quote.jsx"},
            {card.name for card in scenes.CARDS.glob("*.jsx")},
        )


if __name__ == "__main__":
    unittest.main()
