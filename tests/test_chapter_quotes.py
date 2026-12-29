"""chapter-quotes: quoted words are shown at their source, in step with the voice."""

import json
import math
import shutil
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import _isolation  # noqa: F401
from _chapter import ONE, SPEECH, make_project, place, save_plan, save_wanted, wish
from _cli import run_cli
from _media import skip_unless_ffmpeg
from _paths import ROOT

from getbrolls import chapter_quotes as quotes
from getbrolls import graphics_author, page_capture, quote_media, quote_scenes, quote_texts
from getbrolls.chapter_plan import plan, screen_times
from getbrolls.chapter_wanted import wanted
from getbrolls.http import ProviderError
from getbrolls.ledger import Ledger

PARSER = bool(shutil.which("node") and (ROOT / "scripts/graphics/node_modules/@babel/parser").is_dir())
QUOTED = "No quiero ninguna bomba, pero haremos lo mismo"
CARD = {"kind": "quote", "big": QUOTED, "label": "El líder, 2018", "source": "Canal"}
URL = "https://example.org/speech"
LABELS = {
    "date": ["18 de marzo", "de 2018"],
    "name": "El Líder",
    "role": "Príncipe heredero",
    "where": "Discurso en la capital",
    "keys": [{"words": "haremos lo mismo", "main": True}, {"words": "ninguna", "main": False}],
    "pages": [URL],
}


def block(text, y, *, size=16.0, line=24.0, **changes):
    """One paragraph of a captured page, its words set in rows."""
    words, x, left, top = [], 20.0, 20.0, y
    for word in text.split():
        length = len(word) * size / 2
        if left + length > 460:  # noqa: PLR2004 - right edge of the column
            left, top = x, top + line
        words.append([word, left, top, length, size * 1.2, False])
        left += length + size / 4
    row = {"size": size, "line": line, "weight": 400, "color": "rgb(0, 0, 0)", "paper": "rgb(255, 255, 255)"}
    return {**row, "post": "", "words": words, **changes}


def page(*blocks, **changes):
    row = {"status": 200, "url": URL, "blocks": list(blocks), "shapes": [], "width": 480, "height": 3000}
    return {**row, "title": "", "site": "", "language": "en", "date": "", "paper": "rgb(255, 255, 255)", **changes}


SPOKEN = "I do not want any bomb, but we will do the same."
PAGE = page(
    block("The Leader speaks", 100, size=28.0, line=34.0),
    block("He was asked about the neighbours.", 160),
    block(SPOKEN + " Nobody asked again.", 200),
    block("Read more about the visit", 1200),
)


class TimingTests(unittest.TestCase):
    def beat(self, text=SPEECH):
        spoken = [{"text": w, "start_s": 5 + n * 0.5, "end_s": 5 + n * 0.5 + 0.4} for n, w in enumerate(text.split())]
        return {"id": "speech", "start_s": 5.0, "seconds": len(spoken) * 0.5, "text": text, "words": spoken}

    def test_a_page_is_seen_before_its_quotation_in_the_time_of_the_last_picture(self):
        text = "Lo dijo en la capital hace ocho años y nadie le hizo caso: " + QUOTED
        first = place("speech-1", line=" ".join(text.split()[:12]), seconds=6.0)
        second = place("speech-2", "document", line=QUOTED, start_s=6.5, seconds=4.0, card=CARD)
        times = quotes.timing(self.beat(text), [first, second], second, pause=0.7)
        self.assertEqual((3.9, 11.2), (times["start"], times["end"]))
        self.assertEqual((6.4, "No", "mismo"), (times["silence"], times["words"][0][0], times["words"][-1][0]))
        # The picture before keeps its shortest length, and a quotation before keeps all of its time.
        late = {**first, "start_s": 4.5}
        self.assertEqual(6.0, quotes.timing(self.beat(text), [late, second], second)["start"])
        told = {**first, "card": CARD}
        self.assertEqual(6.4, quotes.timing(self.beat(text), [told, second], second)["start"])

    def test_words_the_voice_does_not_say_are_refused(self):
        row = place("speech-1", "document", line=SPEECH, card={**CARD, "big": "otra cosa"})
        with self.assertRaisesRegex(ValueError, "does not say"):
            quotes.timing(self.beat(), [row], row)

    def test_a_beat_without_a_voice_is_spread_evenly(self):
        row = place("speech-1", "document", line=SPEECH, card=CARD)
        times = quotes.timing({**self.beat(), "words": [], "start_s": None}, [row], row)
        self.assertEqual((0.0, 0.5), (times["start"], times["words"][0][1]))

    def test_the_lead_is_taken_from_the_picture_before(self):
        rows = [place("a-1", seconds=5.0), place("a-2", start_s=5.0, seconds=4.0, graphic_lead_s=1.5), place("b-1")]
        self.assertEqual([(0.0, 3.5), (3.5, 5.5), (0.0, 2.0)], screen_times(rows))


class TextTests(unittest.TestCase):
    def test_a_translation_carries_the_quotation_word_for_word(self):
        quote = "la idea es absurda y crea una amenaza"
        texts = {1: "Dijo que ⟦la idea⟧ de castigar ⟦es absurda⟧.", 2: "Y además ⟦y crea una amenaza⟧ para todos."}
        self.assertEqual([], quote_texts.wrong_translation(texts, quote, 2))
        self.assertIn("paragraph 3 is missing", quote_texts.wrong_translation(texts, quote, 3))
        self.assertTrue(quote_texts.wrong_translation({**texts, 2: "⟦Crea una amenaza⟧"}, quote, 2))
        self.assertEqual(
            [("Dijo", False), ("que", False), ("«la", True), ("idea».", True)],
            quote_texts.marked_words("Dijo que ⟦«la idea»⟧."),
        )
        self.assertEqual([("Dijo:", False), ("«Eso", True)], quote_texts.marked_words("Dijo: «⟦Eso⟧"))

    def test_the_stressed_words_are_words_of_the_quotation(self):
        self.assertEqual([], quote_texts.wrong_labels(LABELS, QUOTED))
        wrong = {**LABELS, "name": " ", "date": [], "keys": [{"words": "otra bomba", "main": False}]}
        self.assertEqual(4, len(quote_texts.wrong_labels(wrong, QUOTED)))
        screen = {**LABELS, "date": ["18 de sept.", "de 2014"], "where": "ЭХО FM"}
        self.assertEqual(2, len(quote_texts.wrong_labels(screen, QUOTED)))
        everything = {**LABELS, "keys": [{"words": " ".join(["uno dos tres"] * 5), "main": True}]}
        self.assertTrue(quote_texts._too_long(everything, " ".join(["uno dos tres"] * 6)))

    def test_wrong_captions_are_asked_for_once_more(self):
        row = {**LABELS, "place": "speech-1", "pages": [URL, "https://invented.example/x"]}
        answers = [{"places": [{**row, "keys": []}]}, {"places": [row]}]
        job = (place("speech-1", card=CARD), {"text": SPEECH}, "A lecture | School", f"He says it <{URL}>")
        with patch.object(quote_texts, "ask", side_effect=answers) as asked:
            found = quote_texts.ask_labels([job], {})
        self.assertEqual([URL], found["speech-1"]["pages"])
        self.assertIn("no key carries the main thought", asked.call_args.args[0])
        self.assertIn("said on camera in: A lecture | School", asked.call_args.args[0])

    def test_the_post_itself_is_opened_when_a_search_shows_it(self):
        found = page(block(SPOKEN, 50, post="leader/134"))
        own = page(block(SPOKEN, 20), shapes=[{"x": 10, "y": 5, "w": 460, "h": 200, "r": 15}])
        said = {"found": True, "begins": "I do not want", "ends": "do the same", "translated": "Traducción"}
        record = {"labels": {"pages": ["https://t.me/s/leader?q=bomb"]}}
        with (
            patch.object(page_capture, "open_page", side_effect=[found, own]),
            patch.object(quote_texts, "ask", return_value=said),
        ):
            row, whole, area, word = quote_texts.find_page(record, QUOTED, {})
        self.assertEqual(("https://t.me/leader/134", own, "I"), (row["url"], whole, word[0]))
        self.assertTrue(area["from_start"])

    def test_stressed_words_that_follow_each_other_are_one_thought(self):
        words = [(w, float(n), n + 0.5) for n, w in enumerate(QUOTED.split())]
        keys = [{"words": "pero haremos", "main": True}, {"words": "lo mismo", "main": True}]
        marks = quote_scenes.key_marks(keys, words)
        self.assertEqual({4, 5, 6, 7}, set(marks))
        self.assertEqual({(1, True)}, set(marks.values()))
        times = {"start": 0.0, "end": 9.0, "words": words}
        lines = quote_scenes.key_lines(times, keys)
        self.assertEqual(["pero haremos lo mismo"], [line["text"] for line in lines[0]["lines"]])
        self.assertEqual((3.88, 10.0), (lines[0]["from"], lines[0]["to"]))


class PageTests(unittest.TestCase):
    def test_every_source_is_opened_where_its_text_can_be_read(self):
        post = page_capture.route("https://t.me/channel/134")
        self.assertEqual(("https://t.me/channel/134?embed=1&mode=tme", False), (post["url"], post["scripts"]))
        self.assertTrue(page_capture.route("https://x.com/name/status/20")["scripts"])
        self.assertEqual([], page_capture.route(URL)["shapes"])
        self.assertEqual("t.me/channel/134", page_capture.shown_link("https://t.me/channel/134?single"))
        self.assertEqual("example.org", page_capture.shown_link("https://www.example.org/" + "a" * 60))
        with self.assertRaises(ValueError):
            page_capture.open_page("http://127.0.0.1/private")

    def test_the_quotation_is_found_with_the_text_around_it(self):
        paras = page_capture.paragraphs(PAGE)
        span = page_capture.locate(paras, "I do not want", "do the same")
        self.assertEqual(((2, 0), (2, 11)), span)
        self.assertIsNone(page_capture.locate(paras, "never said", "do the same"))
        glued = page_capture.paragraphs(page(block("It was tested recently...What we have is ready.", 100)))
        self.assertEqual(((0, 3), (0, 7)), page_capture.locate(glued, "What we have", "is ready"))
        twice = page_capture.paragraphs(
            page(block("The decree of the parliament. The decree of the parliament is void.", 100))
        )
        self.assertEqual(((0, 5), (0, 11)), page_capture.locate(twice, "The decree of", "is void"))
        area = page_capture.region(paras, span)
        self.assertEqual([0, 1, 2], [para["number"] for para in area["paras"]])
        self.assertTrue(area["from_start"])
        self.assertEqual([0], [sheet["at"] for sheet in page_capture.sheets(PAGE, area)])

    def test_an_advertisement_beside_the_quotation_is_not_its_text(self):
        advertisement = {**block("Subscribe now", 100), "paper": "rgb(44, 44, 164)"}
        paras = page_capture.paragraphs(page(advertisement, block(SPOKEN, 160)))
        area = page_capture.region(paras, page_capture.locate(paras, "I do not", "the same"))
        self.assertEqual([1], [para["number"] for para in area["paras"]])
        self.assertFalse(area["from_start"])

    def test_a_quotation_far_down_the_page_gets_a_second_sheet(self):
        low = page(block("Title", 100), block(SPOKEN, 5000), height=9000)
        paras = page_capture.paragraphs(low)
        area = page_capture.region(paras, page_capture.locate(paras, "I do not", "the same"))
        head, body = page_capture.sheets(low, area)
        self.assertEqual((0, page_capture.HEAD), (head["at"], head["h"]))
        self.assertEqual((page_capture.HEAD + page_capture.SHEET_GAP, 4300), (body["at"], body["y"]))

    def test_a_wide_page_is_shown_by_its_column_and_without_its_empty_top(self):
        wide = {**page(block("Title", 100), block(SPOKEN, 5000), height=9000), "width": 200, "blank": 90}
        paras = page_capture.paragraphs(wide)
        area = page_capture.region(paras, page_capture.locate(paras, "I do not", "the same"))
        for sheet in page_capture.sheets(wide, area):
            self.assertGreaterEqual(sheet["x"] + sheet["w"], max(p["x"] + p["w"] for p in area["paras"]))
        self.assertEqual(90, page_capture.sheets(wide, area)[0]["y"])

    @skip_unless_ffmpeg
    def test_the_empty_top_of_a_page_is_measured(self):
        with tempfile.TemporaryDirectory() as folder:
            for band, blank in ((300, 100 - page_capture.BLANK_LEFT), (60, 0)):
                picture = Path(folder) / f"{band}.png"
                draw = f"drawbox=y={band}:w=40:h=40:color=black:t=fill"
                source = ["-f", "lavfi", "-i", f"color=white:s=90x600,{draw}"]
                subprocess.run(["ffmpeg", "-v", "error", *source, "-frames:v", "1", str(picture)], check=True)
                self.assertEqual(blank, page_capture._blank_top(picture))

    def test_small_print_is_translated_in_larger_type(self):
        def area(size):
            return {"paras": page_capture.paragraphs(page(block(SPOKEN, 100, size=size)))}

        self.assertEqual(1, quote_scenes._larger(area(16.0), 480))
        self.assertAlmostEqual(quote_scenes.READABLE, quote_scenes._larger(area(8.5), 480) * 8.5 * 1065 / 480)
        self.assertEqual(quote_scenes.LARGEST, quote_scenes._larger(area(4.0), 480))

    def test_an_institution_stands_before_the_footage_of_its_own_lines(self):
        there = place("un-1", shows="Un cartel en la ONU")
        near, page_place = place("crimea-1", shows="El Parlamento"), place("crimea-2", "document")
        ledger = SimpleNamespace(data={"items": []})
        with patch.object(quotes, "_candidate", side_effect=lambda _ledger, p: {"id": p["id"]}):

            def behind(name, *places):
                found = quotes.backdrop(ledger, [*places, page_place], page_place, {"labels": {"name": name}})
                return found and found["id"]

            self.assertEqual("crimea-1", behind("Consejo de Seguridad de la ONU", there, near))
            self.assertIsNone(behind("Consejo de Seguridad de la ONU", there))
            self.assertEqual("un-1", behind("Ana Cartel", there, near))

    def test_a_refusal_is_not_worked_around(self):
        def answer(command, **_options):
            job = json.loads(Path(command[2]).read_text(encoding="utf-8"))
            Path(job["answer"]).write_text(json.dumps({**PAGE, "status": 403}), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "", "")

        with (
            patch.object(page_capture, "_browser", return_value="browser"),
            patch.object(page_capture.subprocess, "run", side_effect=answer) as run,
            self.assertRaisesRegex(ProviderError, "refuses"),
        ):
            page_capture.open_page(URL)
        self.assertEqual(1, run.call_count)


class RecordingTests(unittest.TestCase):
    def test_a_longer_recording_ends_with_its_translation(self):
        self.assertEqual([(1.0, 5.0, 1.0)], quote_media.tempo(1.0, 5.0, [], 4.5))
        pieces = quote_media.tempo(0.0, 13.0, [(5.0, 6.0)], 11.0)
        self.assertEqual([1.125, 3.0, 1.125], [speed for _a, _b, speed in pieces])
        self.assertAlmostEqual(11.0, sum((b - a) / speed for a, b, speed in pieces), delta=0.02)
        self.assertEqual({1.2}, {speed for _a, _b, speed in quote_media.tempo(0.0, 30.0, [], 10.0)})

    def test_the_person_is_loud_until_the_translator_speaks(self):
        points = dict(quote_media.loudness({"heard": 1.0, "first": 2.0, "last": 6.0}, 8.0))
        self.assertEqual((1, quote_media.UNDER, quote_media.BETWEEN), (points[1.0], points[2.1], points[6.25]))
        at_once = quote_media.loudness({"heard": 0.0, "first": 0.1, "last": 6.0}, 6.1)
        self.assertNotIn(1, [volume for _t, volume in at_once])

    def loudest(self, path, start, seconds):
        """The highest level in dB between two seconds of a file; -91.0 is silence."""
        part = ["-ss", str(start), "-t", str(seconds), "-i", str(path), "-af", "volumedetect", "-f", "null", "-"]
        printed = subprocess.run(["ffmpeg", *part], capture_output=True, text=True, check=True).stderr
        return printed.split("max_volume: ")[1].split(" dB")[0]

    @skip_unless_ffmpeg
    def test_picture_and_voice_have_the_length_of_the_scene(self):
        with tempfile.TemporaryDirectory() as temp:
            source, video, voice = (Path(temp) / name for name in ("source.mp4", "cut.mp4", "cut.wav"))
            inputs = ["-f", "lavfi", "-i", "testsrc=s=160x90:r=25:d=9", "-f", "lavfi", "-i", "sine=d=9"]
            subprocess.run(["ffmpeg", "-v", "error", *inputs, "-pix_fmt", "yuv420p", str(source)], check=True)
            times = {"heard": 0.5, "first": 1.5, "last": 4.5, "level": quote_media.FINISHED}
            quote_media.cut_recording({"path": source, "first_s": 2.0, "last_s": 8.0}, times, 6.0, (video, voice))
            self.assertTrue(quote_media.has_sound(source))
            self.assertFalse(quote_media.has_sound(video))
            self.assertAlmostEqual(6.0, quote_media.sound_seconds(voice), delta=0.1)
            self.assertAlmostEqual(6.2, quote_media.sound_seconds(video), delta=0.1)

    @skip_unless_ffmpeg
    def test_a_file_that_begins_with_the_words_waits_for_its_moment(self):
        with tempfile.TemporaryDirectory() as temp:
            source, voice = Path(temp) / "source.mp4", Path(temp) / "cut.wav"
            inputs = ["-f", "lavfi", "-i", "testsrc=s=160x90:r=25:d=5", "-f", "lavfi", "-i", "sine=d=5"]
            subprocess.run(["ffmpeg", "-v", "error", *inputs, "-pix_fmt", "yuv420p", str(source)], check=True)
            times = {"heard": 3.6, "first": 4.6, "last": 6.7, "level": quote_media.FINISHED}
            quote_media.cut_recording({"path": source, "first_s": 0.05, "last_s": 1.5}, times, 7.5, (None, voice))
            self.assertAlmostEqual(7.5, quote_media.sound_seconds(voice), delta=0.05)
            self.assertEqual("-91.0", self.loudest(voice, 0.0, 3.5))
            self.assertGreater(float(self.loudest(voice, 3.7, 0.7)), -25)

    @skip_unless_ffmpeg
    def test_the_person_gives_way_to_the_translator_at_once(self):
        with tempfile.TemporaryDirectory() as temp:
            source, voice = Path(temp) / "source.mp4", Path(temp) / "cut.wav"
            inputs = ["-f", "lavfi", "-i", "testsrc=s=160x90:r=25:d=12", "-f", "lavfi", "-i", "sine=d=12"]
            subprocess.run(["ffmpeg", "-v", "error", *inputs, "-pix_fmt", "yuv420p", str(source)], check=True)
            times, span = {"heard": 0.1, "first": 1.1, "last": 5.0, "level": -24.0}, {"first_s": 2.0, "last_s": 9.0}
            quote_media.cut_recording({"path": source, **span}, times, 6.0, (None, voice))
            alone, under = quote_media.loudness_of(voice, 0.2, 0.9), quote_media.loudness_of(voice, 1.4, 2.8)
            self.assertAlmostEqual(-24.0 - quote_media.BESIDE, alone, delta=1.5)
            self.assertAlmostEqual(alone + 20 * math.log10(quote_media.UNDER), under, delta=1.5)
            # Another interpreter speaks from the third second of the file: the scene keeps only the person's own voice.
            quote_media.cut_recording({"path": source, **span, "own_to_s": 3.0}, times, 6.0, (None, voice))
            self.assertGreater(quote_media.loudness_of(voice, 0.2, 0.8), -30)
            self.assertEqual("-91.0", self.loudest(voice, 1.2, 4.0))


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        run_cli("init-rules", project=self.project)
        save_plan(self.project, place("speech-1", "graphics", line=SPEECH, seconds=3.6, card=CARD, wants="speech"))
        fields = {"beat": None, "file": None, "page": None, "replace": False, "materials": None, "workers": 1}
        self.args = Namespace(project=self.project, chapter=["ch-1"], model="m", effort="low", **fields)
        self.calls, self.rendered = [], []

    def ask(self, _prompt, _schema, *, step, **_options):
        self.calls.append(step)
        text = f"Dijo: ⟦{QUOTED}⟧. Nadie volvió a preguntar."
        return {
            "quote-labels": {"places": [{**LABELS, "place": "speech-1"}]},
            "quote-captions": {"pictures": [{"picture": 1, "top": 80}]},
            "quote-find": {"found": True, "begins": "I do not want", "ends": "do the same.", "translated": "Traducido"},
            "quote-translate": {
                "paragraphs": [{"n": 1, "text": "Habla"}, {"n": 2, "text": "Preguntaron."}, {"n": 3, "text": text}]
            },
        }[step]

    def open_page(self, url, clips=(), files=()):
        if "missing" in url:
            raise ProviderError("no text here")
        for number, file in enumerate(files):
            Path(file).write_bytes(b"page" + bytes([number]))
        return PAGE

    def run_command(self):
        def render(ledger, args):
            self.rendered.append(args.occurrence)
            raise RuntimeError("no renderer in this test")

        with (
            patch.object(quote_texts, "ask", side_effect=self.ask),
            patch.object(quote_texts, "materials", return_value=None),
            patch.object(page_capture, "open_page", side_effect=self.open_page),
            patch.object(graphics_author, "validate_jsx"),
            patch.object(quotes.graphics, "render_command", side_effect=render),
            patch.object(quotes, "record_warning"),
        ):
            return quotes.quotes_command(self.args)

    def occurrence(self):
        return Ledger(self.project, recover=False).data["graphics"]["occurrences"]["speech-1"]

    def test_a_written_quotation_becomes_its_page_with_the_translation(self):
        self.args.page = [f"speech-1={URL}"]
        result = self.run_command()
        self.assertEqual(["quote-labels", "quote-find", "quote-translate"], self.calls)
        self.assertEqual((["speech-1"], ["speech-1"], {}), (self.rendered, result["failed"], result["waiting"]))
        data = self.occurrence()["scene_content"]["data"]
        self.assertEqual((LABELS["name"], "example.org/speech"), (data["labels"]["name"], data["labels"]["link"]))
        read = [word for para in data["paras"] for word in para["words"] if "a" in word]
        self.assertEqual(QUOTED + ".", " ".join(word["t"] for word in read))
        self.assertEqual([word["a"] for word in read], sorted(word["a"] for word in read))
        self.assertEqual(["haremos", "lo", "mismo."], [word["t"] for word in read if word.get("main")])
        self.assertTrue(data["images"][0]["src"].startswith("refs/graphics-data/quotes/speech-1-"))
        use = {row["ref"]: row["rendered_use"] for row in self.occurrence()["material_use"]}
        self.assertEqual({"permitted"}, set(use.values()))
        shown = plan(self.project)["places"][0]
        self.assertEqual(("document", "speech-1", 0.0), (shown["kind"], shown["graphic"], shown["graphic_lead_s"]))

    def test_what_was_found_is_kept_and_can_be_corrected(self):
        self.args.page = [f"speech-1={URL}"]
        self.run_command()
        self.calls.clear()
        self.args.page = None
        self.args.file = str(Path(self.project) / "fix.json")
        fix = {"quotes": [{"place": "speech-1", "labels": {"role": "Rey"}}]}
        Path(self.args.file).write_text(json.dumps(fix), encoding="utf-8")
        before = self.occurrence()["scene_content"]["source_ref"]
        self.run_command()
        self.assertEqual([], self.calls)
        labels = self.occurrence()["scene_content"]["data"]["labels"]
        self.assertEqual(("Rey", LABELS["name"]), (labels["role"], labels["name"]))
        after = self.occurrence()["scene_content"]["source_ref"]
        self.assertNotEqual(before, after)
        self.args.file = None
        self.run_command()
        self.assertEqual(after, self.occurrence()["scene_content"]["source_ref"])

    def test_a_phrase_that_somebody_kept_repeating_goes_back_to_the_narrator(self):
        shot = {"video": ONE, "t": 30.0, "to": 34.0, "kind": "person_speaking"}
        row = place("speech-1", line=SPEECH, seconds=3.6, card=CARD, wants="speech", shots=[shot])
        save_plan(self.project, {**row, "graphic": "speech-1", "graphic_lead_s": 1.0, "recording": "page"})
        save_wanted(self.project, wish("speech-1", "speech", card=CARD))
        self.args.file = str(Path(self.project) / "fix.json")
        Path(self.args.file).write_text('{"quotes": [{"place": "speech-1", "told": true}]}', encoding="utf-8")
        for _again in range(2):
            self.assertIn("0 quotation(s)", self.run_command()["summary"]["line"])
            shown, wanted_ = plan(self.project)["places"][0], wanted(self.project)[0]
            self.assertEqual(("footage", "person", "told"), (shown["kind"], shown["wants"], shown["card"]["kind"]))
            self.assertEqual(("person", "told"), (wanted_["kind"], wanted_["card"]["kind"]))
            self.assertFalse({"graphic", "graphic_lead_s", "recording"} & set(shown))
        self.assertEqual(([], []), (self.calls, self.rendered))

    def test_a_quotation_can_begin_before_its_opening_mark(self):
        line = "El líder: otros la tienen, «pero yo no»."
        save_plan(self.project, place("speech-1", "document", line=line, card={**CARD, "big": "pero yo no"}))
        save_wanted(self.project, wish("speech-1", "document", line=line, card={**CARD, "big": "pero yo no"}))
        self.args.file = str(Path(self.project) / "fix.json")

        def recast(words):
            rows = {"quotes": [{"place": "speech-1", "words": words}]}
            Path(self.args.file).write_text(json.dumps(rows), encoding="utf-8")
            quotes._recast(self.args)
            return plan(self.project)["places"][0]["card"]["big"], wanted(self.project)[0]["card"]["big"]

        whole = "otros la tienen, pero yo no"
        self.assertEqual((whole, whole), recast(whole))
        with self.assertRaisesRegex(ValueError, "does not hold these words"):
            recast("otros la quieren")

    def test_a_quotation_without_its_page_waits_and_says_why(self):
        self.args.page = ["speech-1=https://example.org/missing"]
        result = self.run_command()
        self.assertEqual({"speech-1": "no text here"}, result["waiting"])
        self.assertIn("1 waiting", result["summary"]["line"])
        self.args.page = ["gone-9=" + URL]
        with self.assertRaisesRegex(ValueError, "gone-9"):
            self.run_command()

    def test_a_spoken_one_needs_its_checked_recording(self):
        shot = {"video": ONE, "t": 30.0, "to": 34.0, "kind": "person_speaking", "need": "speech-1:00000000"}
        row = place("speech-1", line=SPEECH, seconds=3.6, card=CARD, wants="speech", shots=[shot])
        save_plan(self.project, row)
        self.assertTrue(quotes.spoken_at_source(row))
        videos = {ONE: {"title": "A lecture", "channel": "School", "date": "20220616"}}
        self.assertEqual("A lecture | School | uploaded 20220616", quotes._heard_in(row, videos))
        self.assertEqual("", quotes._heard_in({**row, "kind": "document"}, videos))
        self.assertIn("chapter-fragments", self.run_command()["waiting"]["speech-1"])

    @skip_unless_ffmpeg
    def test_a_recording_from_elsewhere_is_shown_or_heard_behind_the_page(self):
        root = Path(self.project)
        film = root / "kremlin.mp4"
        inputs = ["-f", "lavfi", "-i", "testsrc=s=160x90:r=25:d=6", "-f", "lavfi", "-i", "sine=d=6"]
        subprocess.run(["ffmpeg", "-v", "error", *inputs, "-pix_fmt", "yuv420p", str(film)], check=True)
        own = {"file": str(film), "from_s": 1.0, "to_s": 4.0, "url": "http://example.org/video"}
        self.args.file = str(root / "own.json")

        def scene(**changes):
            rows = {"quotes": [{"place": "speech-1", "page": {"url": URL}, "recording": {**own, **changes}}]}
            Path(self.args.file).write_text(json.dumps(rows), encoding="utf-8")
            self.assertEqual({}, self.run_command()["waiting"])
            found = self.occurrence()
            effects = [effect for effect in found["audio"]["effects"] if effect["id"].startswith("quote-speech")]
            return found["scene_content"]["data"], [effect["rendered_use"] for effect in effects]

        data, voice = scene()
        self.assertEqual(("example.org/video", ["unknown"]), (data["labels"]["link"], voice))
        self.assertEqual((0.2, 1), (data["covered"], self.calls.count("quote-captions")))
        self.assertIn("video", data)
        # A voice that was cut again under the same name belongs to a new version of the scene.
        effect = self.occurrence()["audio"]["effects"][0]
        voice = Ledger(self.project, recover=False).root / effect["ref"]
        tone = ["-f", "lavfi", "-i", "sine=f=300:d=3", str(voice)]
        subprocess.run(["ffmpeg", "-v", "error", "-y", *tone], check=True)
        scene()
        self.assertNotEqual(effect["sha256"], self.occurrence()["audio"]["effects"][0]["sha256"])
        data, _voice = scene(url="http://example.org/official")
        self.assertEqual("example.org/official", data["labels"]["link"])
        shown = plan(self.project)["places"][0]
        self.assertEqual(("exact", True), (shown["grade"], quotes.spoken_at_source(shown)))
        data, voice = scene(voice_only=True, permitted=True)
        self.assertEqual(("example.org/speech", ["permitted"]), (data["labels"]["link"], voice))
        self.assertIn("paras", data)
        self.assertFalse(quotes.spoken_at_source(plan(self.project)["places"][0]))

    def test_a_recording_with_other_words_gives_way_to_the_page(self):
        def row(number, match):
            ident, need = f"speech-{number}", f"speech-{number}:00000000"
            shot = {"video": ONE, "t": 30.0, "to": 34.0, "kind": "person_speaking", "need": need}
            moments.append({"need": need, "from": 30.0, "to": 34.0, "says": f"heard {number}", "match": match})
            return place(ident, card=CARD, wants="speech", need=need, shots=[shot])

        moments = []
        rows = [row(1, "same_claim"), row(2, "same_claim"), row(3, "same_quote")]
        answer = {"places": [{"place": "speech-1", "said": False}, {"place": "speech-2", "said": True}]}

        def check():
            quotes._own_recordings(self.args, rows)
            quotes._check_words(self.args, rows, {})
            return [quotes.spoken_at_source(found) for found in rows]

        with (
            patch.object(quotes, "catalogue", return_value={"videos": {ONE: {"speech": moments}}}),
            patch.object(quote_texts, "ask", return_value=answer) as asked,
        ):
            self.assertEqual([False, True, True], check())
            self.assertEqual([False, True, True], check())
            self.assertEqual(1, asked.call_count)
            self.assertIn("HEARD: heard 1", asked.call_args.args[0])
            self.assertNotIn("speech-3", asked.call_args.args[0])
            self.args.file = str(Path(self.project) / "said.json")
            Path(self.args.file).write_text('{"quotes": [{"place": "speech-1", "said": true}]}', encoding="utf-8")
            self.assertEqual([True, True, True], check())
            self.assertEqual(1, asked.call_count)

    def test_captions_of_others_are_measured_once(self):
        clip = {"id": "clip-1", "check": {"text_over": True}}
        self.assertIsNone(quote_scenes.captions_height({}, clip))
        shot = {"video": ONE, "t": 30.0, "to": 34.0, "kind": "person_speaking", "need": "speech-1:00000000"}
        spoken = place("speech-1", card=CARD, wants="speech", shots=[shot])
        other = {**spoken, "id": "speech-2", "need": "speech-2:00000000"}
        records = {p["need"]: {} for p in (spoken, other)}
        jobs = [(p, {}, {}) for p in (spoken, other)]
        answer = {"pictures": [{"picture": 2, "top": 100}, {"picture": 1, "top": 68}]}

        def measure():
            quotes._measure_captions(None, jobs, records, {"project": self.project, "options": {}})

        with (
            patch.object(quotes, "_candidate", return_value=clip),
            patch.object(quotes, "recording_of", return_value={}),
            patch.object(quote_media, "three_frames"),
            patch.object(quotes, "label_pictures", side_effect=lambda pictures, _folder: pictures),
            patch.object(quote_texts, "ask", return_value=answer) as asked,
        ):
            measure()
            measure()
        self.assertEqual(1, asked.call_count)
        self.assertEqual([0.32, 0], [row["captions"]["height"] for row in records.values()])
        self.assertEqual(0.32, quote_scenes.captions_height(records[spoken["need"]], clip))
        self.assertIsNone(quote_scenes.captions_height(records[spoken["need"]], {**clip, "id": "clip-9"}))

    def test_a_plan_without_quotations_says_so(self):
        save_plan(self.project, place("speech-1"))
        with self.assertRaisesRegex(ValueError, "no quotation"):
            self.run_command()

    @unittest.skipUnless(PARSER, "The pinned graphics installation is missing")
    def test_the_scenes_obey_the_rules_for_authored_scenes(self):
        for name in ("document", "speech"):
            graphics_author.validate_jsx(quote_scenes.CARDS / f"{name}.jsx")


if __name__ == "__main__":
    unittest.main()
