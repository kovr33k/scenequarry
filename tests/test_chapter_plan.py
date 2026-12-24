"""chapter-plan: every line gets footage, a graphic or a named gap, and code checks what the model planned."""

import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from _chapter import INTRO, ONE, SPEECH, THREE, TWO, make_project, save_catalogue, save_plan, video

from getbrolls import chapter_plan as planning
from getbrolls.chapter_catalog import chapter_beats, folder


def shot(kind, words, number="", **changes):
    row = {"kind": kind, "words": words, "shot": number, "alternatives": [], "why": "why", "queries": []}
    return {**row, "card": "none", "big": "", "label": "", "source": "", **changes}


class PlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        said = [{"beat": "speech", "from": 30.0, "to": 34.0, "says": "No bomb", "match": "same_quote"}]
        self.videos = [video(ONE, "Plant tour"), video(TWO, "Interview", speech=said, free=True)]
        save_catalogue(self.project, *self.videos)
        self.beats = chapter_beats(self.project, ["ch-1"])
        self.args = Namespace(
            project=self.project, chapter=["ch-1"], file=None, replace=False, beat=None, model="planner", effort="high"
        )
        self.good = {
            "beats": [
                {
                    "beat": "intro",
                    "shots": [
                        shot("footage", "El director habla", "1.1", alternatives=["2.1", "9.9"]),
                        shot(
                            "graphics", "La planta enriquece", card="number", big="60 %", label="U-235", source="Agency"
                        ),
                    ],
                },
                {"beat": "speech", "shots": [shot("footage", "Dijo", "2.s1")]},
            ]
        }

    def read(self, answer):
        refs, _text = planning.footage_table({v["id"]: v for v in self.videos})
        return planning.read_answer(self.beats, answer, refs)

    def test_the_planner_sees_sharp_unused_shots_with_their_origin(self):
        videos = {v["id"]: v for v in self.videos} | {THREE: video(THREE, same_as=ONE)}
        refs, text = planning.footage_table(videos, used={(ONE, 15.0)})
        self.assertEqual({"1.1", "2.1", "2.2", "2.s1"}, set(refs))
        self.assertEqual(34.0, refs["2.s1"]["to"])
        self.assertIn("Interview | Channel (official) | 20260101 | 2:00 | 1080p | free licence", text)
        self.assertIn("2.2 0:15 place: A plant from the air [text]", text)

    def test_places_follow_the_voice_and_keep_their_own_words(self):
        places, mistakes = self.read(self.good)
        self.assertEqual({}, mistakes)
        self.assertEqual(["intro-1", "intro-2", "speech-1"], [p["id"] for p in places])
        first, card, said = places
        self.assertEqual(("El director habla en Viena.", 0.0, 2.0), (first["line"], first["start_s"], first["seconds"]))
        self.assertEqual([ONE, TWO], [s["video"] for s in first["shots"]])
        self.assertEqual((2.0, 4.4), (card["start_s"], card["seconds"]))
        self.assertEqual({"kind": "number", "big": "60 %", "label": "U-235", "source": "Agency"}, card["card"])
        self.assertEqual((SPEECH, 30.0), (said["line"], said["shots"][0]["t"]))
        self.assertEqual(INTRO, f"{first['line']} {card['line']}")

    def test_a_card_never_shows_what_the_narration_does_not_say(self):
        graphic = self.good["beats"][0]["shots"][1]
        for change in ({"big": "90 %"}, {"big": "uranio"}, {"big": ""}, {"card": "none"}):
            graphic_before = dict(graphic)
            graphic.update(change)
            self.assertIsNone(self.read(self.good)[0][1]["card"], change)
            graphic.update(graphic_before)

    def test_code_names_every_mistake_of_a_plan(self):
        answer = {
            "beats": [
                {
                    "beat": "intro",
                    "shots": [
                        shot("footage", "El director", "7.7"),
                        shot("footage", "director habla", "1.1"),
                        shot("footage", "La planta", "1.1"),
                        shot("gap", "enriquece uranio"),
                        shot("graphics", "palabras inventadas"),
                    ],
                }
            ]
        }
        places, mistakes = self.read(answer)
        text = "; ".join(mistakes["intro"])
        for part in (
            "'7.7' is not in FOOTAGE",
            "1.1 is already used",
            "would last 0.4 s; merge it",
            "a gap needs at least one query",
            "'palabras inventadas' do not start",
        ):
            self.assertIn(part, text)
        self.assertEqual(["this line has no shots"], mistakes["speech"])
        self.assertEqual("gap", places[0]["kind"])

    def test_an_overlong_shot_is_split_unless_it_is_a_quote(self):
        refs = {"1.1": {"kind": "place", "t": 1}, "1.s1": {"kind": "person_speaking", "t": 1, "to": 12}}
        self.assertIn("split it", planning._wrong_shot(shot("footage", "x", "1.1"), 9.5, refs, set())[0])
        self.assertEqual([], planning._wrong_shot(shot("footage", "x", "1.s1"), 9.5, refs, set()))

    def test_only_the_wrong_lines_go_back_once(self):
        bad = json.loads(json.dumps(self.good))
        bad["beats"][1]["shots"][0]["shot"] = "8.8"
        answers = {"plan": bad, "plan-fix": {"beats": [self.good["beats"][1]]}}
        prompts = {}

        def ask(prompt, _schema, *, step, model, effort, **_options):
            self.assertEqual(("planner", "high"), (model, effort))
            prompts[step] = prompt
            return answers[step]

        with patch.object(planning, "ask", side_effect=ask):
            result = planning.plan_command(self.args)
        self.assertNotIn("[intro] ", prompts["plan-fix"].split("mistakes:")[1])
        self.assertIn("sources: Agency report, 12.05.2026", prompts["plan"])
        self.assertIn(
            "3 place(s) for 2 beat(s): 2 footage (0 found for gaps), 1 graphics, 0 still", result["summary"]["line"]
        )
        with self.assertRaisesRegex(ValueError, "--replace"):
            planning.plan_command(self.args)

    def test_a_saved_plan_file_replaces_only_its_chapter(self):
        save_plan(self.project, {"id": "later-1", "beat": "later", "chapter": "ch-2", "shots": [], "start_s": 0})
        source = Path(self.project) / "plan-by-hand.json"
        source.write_text(json.dumps(self.good), encoding="utf-8")
        self.args.file, self.args.replace = str(source), True
        planning.plan_command(self.args)
        self.assertEqual(
            ["intro-1", "intro-2", "speech-1", "later-1"], [p["id"] for p in planning.plan(self.project)["places"]]
        )

    def test_one_line_can_be_planned_again_without_touching_the_others(self):
        self.args.file = str(Path(self.project) / "plan.json")
        Path(self.args.file).write_text(json.dumps(self.good), encoding="utf-8")
        planning.plan_command(self.args)
        again = {"beats": [{"beat": "speech", "shots": [shot("graphics", "Dijo")]}]}
        Path(self.args.file).write_text(json.dumps(again), encoding="utf-8")
        self.args.beat, self.args.replace = ["speech"], True
        planning.plan_command(self.args)
        places = planning.plan(self.project)["places"]
        self.assertEqual(
            [("intro-1", "footage"), ("intro-2", "graphics"), ("speech-1", "graphics")],
            [(p["id"], p["kind"]) for p in places],
        )
        self.args.beat = ["later"]
        with self.assertRaisesRegex(ValueError, "No such beat"):
            planning.plan_command(self.args)

    def test_a_gap_is_searched_viewed_and_filled_only_by_the_very_thing(self):
        self.good["beats"][0]["shots"][0] = shot("gap", "El director", queries=["director vienna", "director speech"])
        places, _mistakes = self.read(self.good)
        fits = iter(["weak", "yes"])
        asked = []

        def ask(prompt, _schema, *, images, **_options):
            asked.append((prompt, images))
            row = {"picture": 1, "fits": next(fits), "cell": 3, "shows": "The director", "text_over": False}
            return {"pictures": [row, {**row, "picture": 7}]}

        def add(project, sources):
            self.assertEqual({THREE: ["gap:intro-1"]}, sources)
            save_catalogue(project, *self.videos, video(THREE, "Director"))
            return planning.catalogue(project), [THREE], []

        used = {(ONE, 5.0)}
        with (
            patch.object(planning, "ask", side_effect=ask),
            patch.object(planning, "add_videos", side_effect=add),
            patch.object(planning, "youtube_hits", return_value=[(THREE, "Director", "C")]) as search,
        ):
            filled = planning.fill_gaps(self.project, places, used, folder(self.project) / "usage.jsonl")
        self.assertEqual(1, filled)
        self.assertEqual(["director vienna", "director speech"], [c.args[0] for c in search.call_args_list])
        self.assertEqual(
            ("footage", THREE, 25.0), (places[0]["kind"], *[places[0]["shots"][0][k] for k in ("video", "t")])
        )
        self.assertIn((THREE, 25.0), used)
        self.assertIn("NEED: why", asked[0][0])

    def test_an_empty_catalogue_says_what_to_run(self):
        save_catalogue(self.project)
        with self.assertRaisesRegex(ValueError, "chapter-gather first"):
            planning.plan_command(self.args)


if __name__ == "__main__":
    unittest.main()
