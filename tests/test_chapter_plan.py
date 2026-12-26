"""chapter-plan: found footage is measured against the wish, and what is missing goes down in plain sight."""

import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from _chapter import ONE, THREE, TWO, make_project, place, save_catalogue, save_plan, save_wanted, video, wish

from getbrolls import chapter_plan as planning
from getbrolls.chapter_script import folder
from getbrolls.chapter_wanted import quoted


def pick(place, grade="exact", shot="", **changes):
    row = {"place": place, "grade": grade, "shot": shot, "alternatives": [], "missing": "", "queries": []}
    return {**row, **changes}


class PlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        self.plant = wish("intro-1", stand_in="Otra vista", stand_in_kind="footage", stand_in_query="plant gate")
        self.graphic, self.quote = wish("intro-2", "graphics", start_s=3.0), wish("speech-1", "speech")
        self.wishes = [self.plant, self.graphic, self.quote]
        save_wanted(self.project, *self.wishes)
        said = [{"need": self.quote["need"], "from": 30.0, "to": 34.0, "says": "No bomb", "match": "same_quote"}]
        self.tour, self.interview = video(ONE, "Plant tour"), video(TWO, "Interview", speech=said, free=True)
        self.tour["shots"][0]["fits"] = {self.plant["need"]: "exact"}
        self.videos = {ONE: self.tour, TWO: self.interview}
        save_catalogue(self.project, *self.videos.values())
        self.args = Namespace(
            project=self.project, chapter=["ch-1"], file=None, replace=False, beat=None, model="planner", effort="high"
        )
        self.good = [pick("intro-1", shot="1.1", alternatives=["2.1", "9.9"]), pick("speech-1", shot="2.s1")]

    def read(self, *rows):
        refs, _text = planning.footage_table(self.videos, self.wishes)
        return planning.read_choice(self.wishes, {"places": list(rows)}, refs, self.videos, set())

    def by_hand(self, *rows):
        self.args.file = str(Path(self.project) / "choice.json")
        Path(self.args.file).write_text(json.dumps({"places": list(rows)}), encoding="utf-8")

    def run_command(self, hits=()):
        """Run with a search that finds `hits`, already viewed; returns the result and the queries."""
        searched = []

        def search(_project, jobs, _log):
            searched.extend(job[0] for job in jobs)
            return {row["id"]: ["place:x"] for row in hits}

        with (
            patch.object(planning, "search", side_effect=search),
            patch.object(
                planning, "add_videos", side_effect=lambda p, _s: save_catalogue(p, *self.videos.values(), *hits)
            ),
            patch.object(planning, "view"),
            patch.object(planning, "find_speech"),
        ):
            return planning.plan_command(self.args), searched

    def places(self):
        return {p["id"]: p for p in planning.plan(self.project)["places"]}

    def test_the_planner_sees_sharp_unused_shots_with_the_first_opinion(self):
        videos = self.videos | {THREE: video(THREE, same_as=ONE)}
        refs, text = planning.footage_table(videos, self.wishes, used={(ONE, 15.0)})
        self.assertEqual({"1.1", "2.1", "2.2", "2.s1"}, set(refs))
        self.assertEqual(34.0, refs["2.s1"]["to"])
        self.assertIn("Interview | Channel (official) | 20260101 | 2:00 | 1080p | free licence", text)
        self.assertIn("A person at a desk [exact for intro-1]", text)
        self.assertIn("says for speech-1 (same_quote): No bomb", text)

    def test_a_choice_keeps_the_wish_beside_what_was_found(self):
        places, mistakes = self.read(*self.good)
        self.assertEqual({}, mistakes)
        first, graphic, said = places
        self.assertEqual(
            ("footage", "exact", [ONE, TWO]), (first["kind"], first["grade"], [s["video"] for s in first["shots"]])
        )
        self.assertEqual({"video": ONE, "t": 5.0, "kind": "person_speaking"}, first["shots"][0])
        self.assertEqual(("graphics", "exact"), (graphic["kind"], graphic["grade"]))
        self.assertEqual((30.0, 34.0), (said["shots"][0]["t"], said["shots"][0]["to"]))

        first = self.read(pick("intro-1", "stand_in", "2.2", missing="La planta misma", queries=["a", "b", "c"]))[0][0]
        self.assertEqual(
            ("stand_in", "Otra vista", "La planta desde el aire"), (first["grade"], first["why"], first["shows"])
        )
        self.assertEqual(("La planta misma", ["a", "b"]), (first["missing"], first["queries"]))

    def test_a_person_elsewhere_is_not_the_person_saying_it(self):
        places, mistakes = self.read(self.good[0], pick("speech-1", shot="2.1"))
        self.assertIn("not marked as saying the words", mistakes["speech-1"][0])
        self.assertEqual(("gap", "none"), (places[2]["kind"], places[2]["grade"]))
        _places, mistakes = self.read(self.good[0], pick("speech-1", "stand_in", "2.1"))
        self.assertIn("no footage stand-in", mistakes["speech-1"][0])
        # The very occasion, seen but not heard, may stand in for the words.
        self.interview["shots"][0]["fits"] = {self.quote["need"]: "stand_in"}
        places, mistakes = self.read(self.good[0], pick("speech-1", "stand_in", "2.1"))
        self.assertEqual(({}, "stand_in"), (mistakes, places[2]["grade"]))

    def test_code_names_every_other_mistake(self):
        self.wishes.append(wish("speech-2"))
        _places, mistakes = self.read(
            pick("intro-1", shot="7.7"), pick("speech-1", "none"), pick("speech-2", shot="1.1", queries=["x"])
        )
        self.assertIn("'7.7' is not in FOOTAGE", mistakes["intro-1"][0])
        self.assertEqual(["needs new queries"], mistakes["speech-1"])
        _places, mistakes = self.read(self.good[0], pick("speech-2", shot="1.1"))
        self.assertIn("1.1 is already used", mistakes["speech-2"][0])
        self.assertEqual(["this place has no answer"], mistakes["speech-1"])

    def test_only_the_wrong_places_go_back_once(self):
        answers = {"plan": [self.good[0], pick("speech-1", shot="8.8")], "plan-fix": [self.good[1]]}
        prompts = {}

        def ask(prompt, _schema, *, step, model, effort, **_options):
            self.assertEqual(("planner", "high"), (model, effort))
            prompts[step] = prompt
            return {"places": answers[step]}

        with patch.object(planning, "ask", side_effect=ask):
            result, searched = self.run_command()
        self.assertNotIn("[intro-1] ", prompts["plan-fix"].split("mistakes:")[1])
        self.assertIn("not: otra planta | stand-in: Otra vista", prompts["plan"])
        self.assertIn("2 of them want footage: 2 have the wanted picture", result["summary"]["line"])
        self.assertEqual(([], []), (searched, result["not_as_wanted"]))

    def test_a_choice_stays_when_its_line_moves_and_only_new_wishes_are_planned(self):
        self.by_hand(*self.good)
        self.run_command()
        with self.assertRaisesRegex(ValueError, "--replace"):
            self.run_command()
        self.args.file, before = None, self.places()["intro-1"]
        moved = {**self.plant, "id": "speech-1", "beat": "speech", "line": "La planta sigue", "start_s": 1.5}
        new = wish("intro-1", need="intro-1:22222222", shows="La sala de control")
        save_wanted(self.project, new, moved)
        prompts = []

        def ask(prompt, _schema, **_options):
            prompts.append(prompt)
            return {"places": [pick("intro-1", "none")]}

        with patch.object(planning, "ask", side_effect=ask):
            result, _searched = self.run_command()
        self.assertIn("La sala de control", prompts[0])
        self.assertNotIn("La planta sigue", prompts[0])
        self.assertIn("1 place(s) keep their earlier choice", result["summary"]["line"])
        after = self.places()["speech-1"]
        self.assertEqual((before["shots"], "La planta sigue", 1.5), (after["shots"], after["line"], after["start_s"]))

    def test_a_missing_picture_is_searched_in_other_words(self):
        self.by_hand(pick("intro-1", "none", queries=["again", "and again"]), self.good[1])
        found = video(THREE, "The plant itself")
        found["shots"][1]["fits"] = {self.plant["need"]: "exact"}
        result, searched = self.run_command([found])
        self.assertEqual(["again", "plant gate"], searched)
        self.assertIn("2 have the wanted picture (1 after another search)", result["summary"]["line"])
        place = self.places()["intro-1"]
        # The planner saw the shot marked before the search and turned it down; it does not come back.
        self.assertEqual(("exact", [THREE]), (place["grade"], [s["video"] for s in place["shots"]]))

    def test_what_stays_missing_goes_down_one_step_at_a_time(self):
        self.tour["shots"][0]["fits"] = {}
        rows = [pick("intro-1", "none", missing="Todo", queries=["again"]), pick("speech-1", "none", queries=["words"])]
        self.by_hand(*rows)
        self.args.replace = True
        gate = video(THREE, "The gate")
        gate["shots"][1]["fits"] = {self.plant["need"]: "stand_in"}
        self.interview["speech"] = []
        result, _searched = self.run_command([gate])
        place, said = self.places()["intro-1"], self.places()["speech-1"]
        self.assertEqual(("footage", "stand_in", THREE), (place["kind"], place["grade"], place["shots"][0]["video"]))
        self.assertEqual(("gap", "none"), (said["kind"], said["grade"]))
        self.assertIn(
            "0 have the wanted picture (0 after another search), 1 a stand-in, 0 a graphic", result["summary"]["line"]
        )
        self.assertEqual(["intro-1", "speech-1"], [row["place"] for row in result["not_as_wanted"]])
        self.assertEqual("Todo", result["not_as_wanted"][0]["missing"])

        save_wanted(self.project, {**self.plant, "stand_in_kind": "graphics"}, self.graphic, self.quote)
        self.run_command()
        place = self.places()["intro-1"]
        self.assertEqual(("graphics", "stand_in", "Otra vista"), (place["kind"], place["grade"], place["why"]))
        # After a failed fragment check the same step is taken for the place.
        wishes = {self.quote["need"]: {**self.quote, "stand_in_kind": "graphics"}}
        self.assertEqual("graphics", planning.next_step_down(said, wishes)["kind"])
        self.assertEqual("gap", planning.next_step_down(said, {})["kind"])

    def test_quoted_words_without_their_recording_go_on_the_original_page(self):
        card, shot = (
            {"kind": "quote", "big": "No bomb", "label": "", "source": ""},
            {"video": ONE, "t": 5.0, "kind": "x"},
        )

        def settled(wish_, grade, shots):
            row = planning._settle({"card": card}, wish_, grade, shots)
            return row["kind"], row["grade"], len(row["shots"])

        speech = {**self.quote, "stand_in_kind": "graphics"}
        self.assertEqual(("document", "stand_in", 0), settled(speech, "none", []))
        self.assertEqual(("document", "stand_in", 1), settled(speech, "stand_in", [shot]))
        self.assertEqual(("footage", "exact", 1), settled(speech, "exact", [shot]))
        written = {**self.quote, "kind": "document"}
        self.assertEqual(("document", "exact", 1), settled(written, "exact", [shot]))
        self.assertEqual([], planning._wrong_choice(pick("speech-1", "none"), written, {}, set()))
        # A plan made when quotations were graphics is read the same way.
        save_plan(self.project, place("speech-1", "graphics", card=card), place("intro-1", "graphics"))
        self.assertEqual(["document", "graphics"], [p["kind"] for p in planning.plan(self.project)["places"]])

    def test_words_in_quotation_marks_are_noticed_without_the_model(self):
        shots, line = [{"video": ONE, "t": 5.0, "to": 9.0, "kind": "speech"}], "Y añadió: «No habrá ninguna bomba»."

        def card(grade, said, **changes):
            row = {"line": said, "card": None, **changes}
            planning._settle(row, self.quote, grade, shots if grade == "exact" else [])
            return (row["card"] or {}).get("big")

        self.assertEqual("No habrá ninguna bomba", card("exact", line))
        # Without the recording a short term in quotation marks is only a way of speaking.
        self.assertIsNone(card("none", "Está «a días de lograrlo»."))
        self.assertEqual("No habrá ninguna bomba en Viena", card("none", "Dijo: «No habrá ninguna bomba en Viena»."))
        self.assertIsNone(card("exact", "Habló de la «bomba»."))
        old = place("speech-1", line=line, wants="speech", grade="exact")
        save_plan(self.project, old, place("intro-1", line=line, wants="event", grade="exact"))
        self.assertEqual([True, False], [quoted(p) for p in planning.plan(self.project)["places"]])

    def test_one_line_can_be_planned_again_without_touching_the_others(self):
        self.by_hand(*self.good)
        save_plan(self.project, {"id": "later-1", "beat": "later", "chapter": "ch-2", "shots": [], "start_s": 0})
        self.run_command()
        self.by_hand(pick("speech-1", "none", queries=["x"]))
        self.args.beat, self.args.replace = ["speech"], True
        self.run_command()
        self.assertEqual(
            [("intro-1", "footage"), ("intro-2", "graphics"), ("speech-1", "gap"), ("later-1", None)],
            [(ident, place.get("kind")) for ident, place in self.places().items()],
        )

    def test_missing_inputs_say_what_to_run(self):
        save_catalogue(self.project)
        with self.assertRaisesRegex(ValueError, "chapter-gather first"):
            planning.plan_command(self.args)
        (folder(self.project) / "wanted.json").unlink()
        with self.assertRaisesRegex(ValueError, "chapter-wanted first"):
            planning.plan_command(self.args)


if __name__ == "__main__":
    unittest.main()
