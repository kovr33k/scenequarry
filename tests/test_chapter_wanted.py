"""chapter-wanted: every line gets the picture it needs, before anybody knows what can be found."""

import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401
from _chapter import INTRO, SPEECH, make_project, save_wanted, wish
from _cli import run_cli

from getbrolls import chapter_wanted as wanting
from getbrolls.chapter_catalog import need_line
from getbrolls.chapter_script import chapter_beats
from getbrolls.runtime import SELF_LOCKING_COMMANDS


def row(kind, words, **changes):
    """One place as the picture editor's model answers it."""
    out = dict.fromkeys(wanting.PLACE_FIELDS, "") | {"kind": kind, "words": words, "names": ["Natanz", " "]}
    out |= {"purpose": "why", "shows": f"{kind} of {words}", "card": "none", "stand_in_kind": "none"}
    out |= {"queries": [] if kind == "graphics" else ["one", " ", "two", "three"]}
    out |= {"speaker": "The Leader", "occasion": "2018"} if kind == "speech" else {}
    return {**out, **changes}


class WantedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        self.beats = chapter_beats(self.project, ["ch-1"])
        self.args = Namespace(
            project=self.project, chapter=["ch-1"], beat=None, file=None, replace=False, model="planner", effort="high"
        )
        self.graphic = row("graphics", "La planta enriquece", card="number", big="60 %", label="U-235", source="Agency")
        self.good = {
            "beats": [
                {"beat": "intro", "places": [row("person", "El director habla"), self.graphic]},
                {"beat": "speech", "places": [row("speech", "Dijo")]},
            ]
        }

    def read(self, answer=None):
        return wanting.read_wanted(self.beats, answer or self.good)

    def run_command(self, *answers):
        rows, self.prompts = list(answers), []

        def ask(prompt, _schema, *, step, model, effort, **_options):
            self.assertEqual(("planner", "high"), (model, effort))
            self.prompts.append((step, prompt))
            return rows.pop(0)

        with patch.object(wanting, "ask", side_effect=ask):
            return wanting.wanted_command(self.args)

    def test_places_follow_the_voice_and_keep_their_own_words(self):
        places, mistakes = self.read()
        self.assertEqual({}, mistakes)
        first, card, said = places
        self.assertEqual(["intro-1", "intro-2", "speech-1"], [p["id"] for p in places])
        self.assertEqual(("El director habla en Viena.", 0.0, 2.0), (first["line"], first["start_s"], first["seconds"]))
        self.assertEqual((["one", "two"], ["Natanz"]), (first["queries"], first["names"]))
        self.assertEqual((2.0, 4.4, []), (card["start_s"], card["seconds"], card["queries"]))
        self.assertEqual({"kind": "number", "big": "60 %", "label": "U-235", "source": "Agency"}, card["card"])
        self.assertEqual((SPEECH, "The Leader"), (said["line"], said["speaker"]))
        self.assertEqual(INTRO, f"{first['line']} {card['line']}")

    def test_a_changed_wish_gets_a_new_key(self):
        before = self.read()[0][0]["need"]
        self.good["beats"][0]["places"][0]["purpose"] = "another reason"
        self.assertEqual(before, self.read()[0][0]["need"])
        self.good["beats"][0]["places"][0]["not_this"] = "the director elsewhere"
        self.assertNotEqual(before, self.read()[0][0]["need"])

    def test_a_card_never_shows_what_the_narration_does_not_say(self):
        for change in ({"big": "90 %"}, {"big": "uranio"}, {"big": ""}, {"card": "none"}):
            self.good["beats"][0]["places"][1] = {**self.graphic, **change}
            self.assertIsNone(self.read()[0][1]["card"], change)

    def test_code_names_every_mistake(self):
        answer = {
            "beats": [
                {
                    "beat": "intro",
                    "places": [
                        row("person", "El director", queries=[" "]),
                        row("speech", "director habla", speaker=""),
                        row("place", "La planta", stand_in="x", stand_in_kind="footage"),
                        row("event", "palabras inventadas"),
                    ],
                }
            ]
        }
        text = "; ".join(self.read(answer)[1]["intro"])
        for part in (
            "'El director' needs at least one query",
            "would last 0.4 s; merge it",
            "'director habla' needs its speaker",
            "needs a query for its footage stand-in",
            "'palabras inventadas' do not start",
        ):
            self.assertIn(part, text)
        self.assertEqual(["this line has no places"], self.read(answer)[1]["speech"])
        self.assertIn("split it", wanting._wrong(row("place", "x"), 9.5)[0])
        self.assertEqual([], wanting._wrong(row("speech", "x"), 9.5))

    def test_quoted_words_are_a_document_and_never_a_graphic(self):
        said = SPEECH.partition(" ")[2]
        page = row("document", "Dijo", card="quote", big=said, queries=[], speaker="The Leader", occasion="2018")
        self.good["beats"][1]["places"] = [page]
        places, mistakes = self.read()
        self.assertEqual(({}, "document", "quote"), (mistakes, places[-1]["kind"], places[-1]["card"]["kind"]))
        self.assertIn("in those days", need_line(places[-1]))
        self.good["beats"][1]["places"] = [{**page, "kind": "graphics"}]
        self.assertIn("makes a graphic of quoted words", self.read()[1]["speech"][0])
        self.good["beats"][1]["places"] = [{**page, "card": "none"}]
        self.assertIn("names no quoted words", self.read()[1]["speech"][0])

    def test_words_that_somebody_kept_repeating_are_only_told(self):
        said = SPEECH.partition(" ")[2]
        plain = row("person", "Dijo", card="told", big=said)
        self.good["beats"][1]["places"] = [plain]
        places, mistakes = self.read()
        self.assertEqual({}, mistakes)
        self.assertEqual((True, False), (wanting.told(places[-1]), wanting.quoted(places[-1])))
        self.assertEqual("told", wanting._as_row(places[-1], "Dijo")["card"])
        self.good["beats"][1]["places"] = [{**plain, "kind": "speech", "speaker": "The Leader"}]
        self.assertIn("only tells; want ordinary footage", self.read()[1]["speech"][0])

    def test_only_the_wrong_lines_go_back_once(self):
        bad = json.loads(json.dumps(self.good))
        bad["beats"][1]["places"][0]["speaker"] = ""
        result = self.run_command(bad, {"beats": [self.good["beats"][1]]})
        self.assertEqual(["wanted", "wanted-fix"], [step for step, _prompt in self.prompts])
        first, second = (prompt for _step, prompt in self.prompts)
        # It decides from the script and its sources; nothing that was found is shown to it.
        self.assertIn("sources: The plant enriches to 60 percent (Agency report, 12.05.2026)", first)
        self.assertIn("Return these lines: intro, speech.", first)
        self.assertNotIn("[intro]", second.split("mistakes:")[1])
        self.assertIn("3 place(s) for 2 beat(s): 1 speech, 1 person, 1 graphics.", result["summary"]["line"])
        self.assertEqual("The Leader", wanting.wanted(self.project)[2]["speaker"])

    def rewrite(self, gone="", **texts):
        """Import a script whose lines read differently; the voice of a changed line no longer counts."""
        path = Path(self.project).parent / "beats.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["beats"] = [beat for beat in data["beats"] if beat["id"] != gone]
        for beat in data["beats"]:
            beat["text"] = texts.get(beat["id"], beat["text"])
            beat["claims"] = [c for c in beat.get("claims") or [] if c["quote"] in beat["text"]]
        path.write_text(json.dumps(data), encoding="utf-8")
        run_cli("import-beats", "--beats", path, project=self.project)

    def test_after_a_rewrite_only_what_says_something_new_is_decided(self):
        self.run_command(self.good)
        before = {p["id"]: p for p in wanting.wanted(self.project)}
        # Nothing changed: nobody is asked, every key stays.
        result = self.run_command()
        self.assertEqual(([], []), (self.prompts, result["new"]))
        self.assertEqual(before, {p["id"]: p for p in wanting.wanted(self.project)})

        self.rewrite(intro="Cada día vigila el recinto. El director vuelve a hablar en Viena.")
        kept = {**row("place", "El director vuelve"), "keep": 1, "purpose": ""}
        new = row("place", "Cada día", keep=0)
        result = self.run_command({"beats": [{"beat": "intro", "places": [new, kept]}]})
        prompt = self.prompts[0][1]
        self.assertIn("Return these lines: intro.", prompt)
        self.assertIn("1. «El director habla en Viena.» -> person: person of El director habla", prompt)
        self.assertNotIn(f"«{SPEECH}» ->", prompt)
        after = {p["id"]: p for p in wanting.wanted(self.project)}
        self.assertEqual(before["intro-1"]["need"], after["intro-2"]["need"])
        self.assertEqual(("person", "why"), (after["intro-2"]["kind"], after["intro-2"]["purpose"]))
        self.assertEqual("El director vuelve a hablar en Viena.", after["intro-2"]["line"])
        self.assertEqual(before["speech-1"]["need"], after["speech-1"]["need"])
        self.assertEqual(["intro-1"], result["new"])
        self.assertIn("2 kept from the earlier script, 1 new", result["summary"]["line"])

        # The graphic nobody uses now is remembered, so a line that comes back brings it along.
        self.rewrite(intro=INTRO)
        self.run_command({"beats": [{"beat": "intro", "places": [row("place", "El director habla", keep=9)]}]})
        self.assertIn(before["intro-2"]["shows"], self.prompts[0][1])

    def test_a_line_that_left_the_script_is_no_longer_worked_on(self):
        self.run_command(self.good)
        self.rewrite(gone="speech")
        self.assertEqual(["intro"], [beat["id"] for beat in chapter_beats(self.project, ["ch-1"])])
        self.run_command()
        self.assertEqual({"intro"}, {p["beat"] for p in wanting.wanted(self.project)})

    def test_an_earlier_graphic_is_not_kept_for_other_numbers_nor_used_twice(self):
        old = self.read()[0][1]
        same, other = wanting._as_row(old, "La planta"), {**wanting._as_row(old, "La planta"), "was": "al 90 %"}
        places = [row("person", "El director habla"), other]
        self.assertIn(
            "numbers in its line are different",
            self.read({"beats": [{"beat": "intro", "places": places}]})[1]["intro"][0],
        )
        twice = {"beats": [{"beat": "intro", "places": [{**same, "words": "El", "was": ""}, same]}]}
        places, mistakes = self.read(twice)
        self.assertIn("another place already has", "; ".join(mistakes["intro"]))
        self.assertEqual(2, len({p["need"] for p in places}))

    def test_a_long_chapter_is_shared_out_with_the_whole_text_in_view(self):
        with patch.object(wanting, "LINES_PER_CALL", 1):
            self.run_command(*({"beats": [beat]} for beat in self.good["beats"]))
        self.assertEqual(3, len(wanting.wanted(self.project)))
        self.assertTrue(all("[intro]" in p and "[speech]" in p for _step, p in self.prompts))

    def test_one_line_can_be_decided_again_from_a_file(self):
        save_wanted(self.project, wish("intro-1"), wish("speech-1", "speech"), wish("later-1", chapter="ch-2"))
        source = Path(self.project) / "by-hand.json"
        source.write_text(
            json.dumps({"beats": [{"beat": "speech", "places": [row("graphics", "Dijo")]}]}), encoding="utf-8"
        )
        self.args.file, self.args.beat, self.args.replace = str(source), ["speech"], True
        wanting.wanted_command(self.args)
        self.assertEqual(
            [("intro-1", "place"), ("speech-1", "graphics"), ("later-1", "place")],
            [(p["id"], p["kind"]) for p in wanting.wanted(self.project)],
        )
        self.args.beat = ["later"]
        with self.assertRaisesRegex(ValueError, "No such beat"):
            wanting.wanted_command(self.args)
        self.assertIn("chapter-wanted", SELF_LOCKING_COMMANDS)


if __name__ == "__main__":
    unittest.main()
