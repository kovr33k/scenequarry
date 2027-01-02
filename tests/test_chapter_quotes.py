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
from getbrolls import graphics_author, page_capture, quote_media, quote_scenes, quote_texts, visuals_export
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
        self.assertEqual((6.4, "«No", "mismo»"), (times["silence"], times["words"][0][0], times["words"][-1][0]))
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
            row, whole, quoted = quote_texts.find_page(record, QUOTED, {})
        self.assertEqual(("https://t.me/leader/134", own, "I"), (row["url"], whole, quoted["words"][0][0]))

    def test_stressed_words_that_follow_each_other_are_one_thought(self):
        keys = [{"words": "pero haremos", "main": True}, {"words": "lo mismo", "main": True}]
        marks = quote_scenes.key_marks(keys, QUOTED.split())
        self.assertEqual({4, 5, 6, 7}, set(marks))
        self.assertEqual({(1, True)}, set(marks.values()))

    def test_the_date_does_not_wait_for_a_late_word(self):
        record = {"labels": LABELS}
        for first, opens in ((1.2, quote_scenes.SOONEST_S), (3.12, 2.0), (7.0, quote_scenes.ALONE_S)):
            said = [(w, first + n, first + n + 0.9) for n, w in enumerate(QUOTED.split())]
            spread = quote_scenes._spread(record, {"start": 0.0, "end": 20.0, "words": said}, URL)
            self.assertEqual(opens, spread["opens"])

    def test_the_sheet_holds_every_word_with_its_time(self):
        said = [(w, 2.0 + n, 2.9 + n) for n, w in enumerate((QUOTED + "»,").split())]
        words = quote_scenes.read_words({"start": 1.0, "end": 12.0, "words": said}, LABELS["keys"])
        self.assertEqual(QUOTED + "»", " ".join(word["t"] for word in words))
        self.assertEqual({"t": "No", "a": 0.88, "b": 1.38}, words[0])
        self.assertEqual({"t": "mismo»", "a": 7.88, "b": 8.38, "key": 1, "main": True}, words[-1])
        self.assertEqual([(2, False)], [(word["key"], word["main"]) for word in words if word["t"] == "ninguna"])

    def test_the_whole_sheet_stands_in_one_pair_of_marks(self):
        cases = {
            "Otros los tienen, «pero yo no. Eso no lo acepto».": "«Otros los tienen, pero yo no. Eso no lo acepto».",
            "Nadie lo consideraba una amenaza.": "«Nadie lo consideraba una amenaza».",
            "«¿Y si lo hacemos?": "«¿Y si lo hacemos?»",
            "«Lo llamó “un error”, y ya»,": "«Lo llamó “un error”, y ya»,",
        }
        for said, shown in cases.items():
            self.assertEqual(shown, " ".join(quotes.in_marks(said.split())))

    def test_a_face_and_foreign_captions_are_read_in_shares_of_the_picture(self):
        rows = [
            {"picture": 2, "x": 0, "y": 0, "tall": 0, "top": 100},
            {"picture": 1, "x": 54, "y": 26, "tall": 31, "top": 68},
        ]
        who = ["recording 1, quoted: A", "recording 1, quoted: A", "recording 2, quoted: B"]
        with patch.object(quote_texts, "ask", return_value={"pictures": rows}) as asked:
            found = quote_texts.ask_look(["one.jpg", "two.jpg", "three.jpg"], who, {})
        self.assertIn("PICTURE 3: recording 2, quoted: B", asked.call_args.args[0])
        # A banner is seen only roughly, so a little more of the picture is kept out.
        self.assertEqual({"height": 0.35, "face": [0.54, 0.26, 0.31]}, found[0])
        self.assertEqual([{"height": 0, "face": None}] * 2, found[1:])

    def test_the_person_behind_a_page_is_seen_beside_it(self):
        clip = {"id": "clip-1"}
        self.assertEqual(quote_scenes.BEHIND, quote_scenes._view_behind({}, clip))
        # A person in the left half is seen on the left of the page, one in the right half on its right.
        for middle, beside in ((0.5, quote_scenes.BESIDE_PAGE["x"]), (0.6, 1 - quote_scenes.BESIDE_PAGE["x"])):
            view = quote_scenes._view_behind({"face": {"clip": "clip-1", "at": [middle, 0.33, 0.3]}}, clip)
            self.assertEqual(1.9, view["zoom"])
            self.assertAlmostEqual(quote_scenes.BESIDE_PAGE["y"], view["y"] / 100 + 0.33 * 1.9, places=3)
            self.assertAlmostEqual(max(beside, middle * 1.9 - 0.9), view["x"] / 100 + middle * 1.9, places=3)
        # The edge of the footage never comes into the picture, and a view given by hand stays.
        edge = {"face": {"at": [0.05, 0.9, 0.3]}, "view": {"zoom": 1.5}}
        self.assertEqual({"zoom": 1.5, "x": 0.0, "y": -90.0}, quote_scenes._view_behind(edge, clip))
        self.assertEqual(
            quote_scenes.BEHIND, quote_scenes._view_behind({"face": {"clip": "other", "at": [0, 0, 1]}}, clip)
        )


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
        quoted = page_capture.passage(paras, span)
        self.assertEqual(SPOKEN, " ".join(word[0] for word in quoted["words"]))
        self.assertEqual((16.0, 200, 100), (quoted["size"], quoted["top"], quoted["begins"]))
        self.assertEqual([0], [sheet["at"] for sheet in page_capture.sheets(PAGE, quoted)])

    def test_the_rows_of_the_quotation_are_found_in_the_picture(self):
        words = [["We", 200, 50, 30, 18], ["want", 240, 50, 40, 18], ["1", 282, 46, 6, 10], ["peace", 20, 74, 60, 18]]
        self.assertEqual(
            [{"x": 200, "y": 47.5, "w": 88, "h": 23}, {"x": 20, "y": 71.5, "w": 60, "h": 23}],
            page_capture.rows(words, 24),
        )

    def test_a_column_beside_the_quotation_is_not_its_text(self):
        beside = block("Subscribe now", 210)
        beside["words"] = [[word, x + 700, y, w, h, new] for word, x, y, w, h, new in beside["words"]]
        paras = page_capture.paragraphs(
            page(block("I do not want any bomb,", 200), beside, block("but the same.", 224))
        )
        quoted = page_capture.passage(paras, page_capture.locate(paras, "I do not", "the same"))
        self.assertEqual("I do not want any bomb, but the same.", " ".join(word[0] for word in quoted["words"]))
        self.assertLess(quoted["right"], 700)

    def test_the_column_is_that_of_the_text_around_the_quotation(self):
        """An inset quotation is shown with the whole lines of the paragraphs above and below it."""
        inset = block("I do not want any bomb, but the same.", 300)
        inset["words"] = [[word, x + 60, y, w, h, new] for word, x, y, w, h, new in inset["words"]]
        wide = [block(" ".join(["neighbours"] * 9), y) for y in (200, 400)]
        caption = block("A caption of other size that is no text", 340, size=12.0)
        paras = page_capture.paragraphs(page(wide[0], inset, caption, wide[1]))
        quoted = page_capture.passage(paras, page_capture.locate(paras, "I do not", "the same"))
        self.assertEqual([20.0, max(x + w for _t, x, _y, w, _h, _n in wide[0]["words"])], quoted["column"])

    def test_a_quotation_far_down_the_page_gets_a_second_sheet(self):
        low = page(block("Title", 100), block(SPOKEN, 5000), height=9000)
        paras = page_capture.paragraphs(low)
        quoted = page_capture.passage(paras, page_capture.locate(paras, "I do not", "the same"))
        head, body = page_capture.sheets(low, quoted)
        self.assertEqual((0, page_capture.HEAD), (head["at"], head["h"]))
        self.assertEqual((page_capture.HEAD + page_capture.SHEET_GAP, 4300), (body["at"], body["y"]))

    def test_a_wide_page_is_shown_by_its_column_and_without_its_empty_top(self):
        wide = {**page(block("Title", 100), block(SPOKEN, 5000), height=9000), "width": 200, "blank": 90}
        paras = page_capture.paragraphs(wide)
        quoted = page_capture.passage(paras, page_capture.locate(paras, "I do not", "the same"))
        for sheet in page_capture.sheets(wide, quoted):
            self.assertGreaterEqual(sheet["x"] + sheet["w"], quoted["right"])
        self.assertEqual(90, page_capture.sheets(wide, quoted)[0]["y"])

    def test_a_page_begins_with_its_headline_and_not_with_an_advertisement(self):
        def first_view(title, starts="", at=1400):
            shown = page(
                block("Menu of the paper", 20), block("The Leader speaks", title, size=28.0), block(SPOKEN, at)
            )
            paras = page_capture.paragraphs(shown)
            quoted = page_capture.passage(paras, page_capture.locate(paras, "I do not", "the same"))
            return page_capture.sheets(shown, quoted, starts)[0]["y"]

        above = page_capture.ABOVE
        self.assertEqual([0, 560 - above], [first_view(title) for title in (300, 560)])
        self.assertEqual(200 - above, first_view(200, starts="The Leader speaks"))
        # The quotation itself is never left out above the first view.
        self.assertEqual(600 - above, first_view(660, at=600))
        with self.assertRaisesRegex(ValueError, "starts with these words"):
            first_view(200, starts="No such words")

    @skip_unless_ffmpeg
    def test_the_empty_top_of_a_page_is_measured(self):
        with tempfile.TemporaryDirectory() as folder:
            for band, blank in ((300, 100 - page_capture.BLANK_LEFT), (60, 0)):
                picture = Path(folder) / f"{band}.png"
                draw = f"drawbox=y={band}:w=40:h=40:color=black:t=fill"
                source = ["-f", "lavfi", "-i", f"color=white:s=90x600,{draw}"]
                subprocess.run(["ffmpeg", "-v", "error", *source, "-frames:v", "1", str(picture)], check=True)
                self.assertEqual(blank, page_capture._blank_top(picture))

    def test_an_institution_stands_before_the_footage_of_its_own_lines(self):
        there = place("un-1", shows="Un cartel en la ONU")
        near, page_place = place("crimea-1", shows="El Parlamento"), place("crimea-2", "document")
        street = place("crimea-3", shows="Una calle", wants="place")
        ledger, covered = SimpleNamespace(data={"items": []}), set()

        def candidate(_ledger, p):
            return {"id": p["id"], "check": {"text_over": p["id"] in covered}}

        with patch.object(quotes, "_candidate", side_effect=candidate):

            def behind(name, *places):
                found = quotes.backdrop(ledger, [*places, page_place], page_place, {"labels": {"name": name}})
                return found and found["id"]

            self.assertEqual("crimea-1", behind("Consejo de Seguridad de la ONU", there, near))
            self.assertIsNone(behind("Consejo de Seguridad de la ONU", there))
            self.assertEqual("un-1", behind("Ana Cartel", there, near))
            # Any footage of the same lines serves an institution or an author whom nobody filmed, people first.
            self.assertEqual(["crimea-1", "crimea-3"], [behind("Ana Díaz", street, near), behind("Ana Díaz", street)])
            # Captions of others go out of the picture beside a person, but not behind an institution.
            covered.update({"un-1", "crimea-1"})
            self.assertEqual("un-1", behind("Ana Cartel", there, near))
            self.assertIsNone(behind("Consejo de Seguridad de la ONU", there, near))

    def test_the_footage_behind_a_page_can_come_from_elsewhere(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "own.mp4"
            file.write_bytes(b"film")
            own = {"file": str(file), "from_s": 2, "to_s": 7.5, "url": "https://example.org/film"}
            clip = quotes.backdrop(SimpleNamespace(data={"items": []}), [], {}, {"backdrop": own}) or {}
            self.assertEqual((file, 2.0, 5500, False), visuals_export._clip_source(Path(temp), clip))
        self.assertEqual(("https://example.org/film", "unknown"), (clip["id"], clip["rights"]["status"]))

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

    def test_the_person_is_seen_while_the_recording_shows_somebody_else(self):
        played = [(7.0, 8.0, 1.0), (8.0, 12.0, 1.25), (20.0, 24.0, 1.0)]
        self.assertEqual(played, quote_media._seen(played, None))
        seen = quote_media._seen(played, [[22.0, 30.0, 1.0], [7.5, 9.0, 5.0]])
        self.assertEqual(
            [(7.0, 7.5, 1.0), (5.0, 5.5, 1.0), (5.5, 6.5, 1.25), (9.0, 12.0, 1.25), (20.0, 22.0, 1.0), (1.0, 3.0, 1.0)],
            seen,
        )
        # The picture stays as long as the voice, and the face is looked up where the picture comes from.
        for pieces in (played, seen):
            self.assertAlmostEqual(8.2, sum((b - a) / speed for a, b, speed in pieces))
        self.assertAlmostEqual(5.75, quote_media.played_second(1.2, seen, 0.0))

    @skip_unless_ffmpeg
    def test_a_part_of_the_picture_is_kept_when_labels_stand_at_its_sides(self):
        window = [0.25, 0.1, 0.5]
        with tempfile.TemporaryDirectory() as temp:
            source, video, voice = (Path(temp) / name for name in ("source.mp4", "cut.mp4", "cut.wav"))
            inputs = ["-f", "lavfi", "-i", "testsrc=s=160x96:r=25:d=5", "-f", "lavfi", "-i", "sine=d=5"]
            subprocess.run(["ffmpeg", "-v", "error", *inputs, "-pix_fmt", "yuv420p", str(source)], check=True)
            times = {"heard": 0.2, "first": 0.5, "last": 2.5, "level": quote_media.FINISHED}
            span = {"path": source, "first_s": 1.0, "last_s": 3.0, "window": window}
            quote_media.cut_recording(span, times, 3.0, (video, voice))
            kept = quote_media.probe(video)
        self.assertEqual((80, 48), (kept["width"], kept["height"]))
        # The face was measured in the whole picture.
        faces = quote_scenes._faces({"at": [0.5, 0.35, 0.3]}, {"window": window}, None, None)
        self.assertEqual([{"from": 0, "at": [0.5, 0.5, 0.6]}], faces)
        nobody = quote_scenes._faces({"at": None}, {"window": window}, None, None)
        self.assertEqual([{"from": 0, "at": quote_scenes.NO_FACE}], nobody)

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
    def test_the_face_is_followed_from_shot_to_shot(self):
        with tempfile.TemporaryDirectory() as temp:
            source, video = Path(temp) / "source.mp4", Path(temp) / "cut.mp4"
            # Three shots: until the third second, until the fifth, until the tenth.
            looks = [f"color={name}:s=160x90:r=25:d={n}" for name, n in (("white", 3), ("black", 2), ("white", 5))]
            inputs = [part for look in looks for part in ("-f", "lavfi", "-i", look)]
            joined = ["-filter_complex", "[0][1][2]concat=n=3:v=1[v]", "-map", "[v]", "-map", "3:a"]
            sound = ["-f", "lavfi", "-i", "sine=d=10"]
            made = ["ffmpeg", "-v", "error", *inputs, *sound, *joined, "-pix_fmt", "yuv420p", str(source)]
            subprocess.run(made, check=True)
            self.assertEqual([(2.0, 3.0), (3.0, 5.0), (5.0, 9.0)], quote_media.shots(source, 2.0, 9.0))
            # A cut next to an edge makes no shot of its own.
            self.assertEqual([(2.9, 4.9)], quote_media.shots(source, 2.9, 4.9))
            recording = {"path": source, "first_s": 2.0, "last_s": 8.0}
            when = {"heard": 0.5, "first": 1.5, "last": 4.5, "level": quote_media.FINISHED}
            quote_media.cut_recording(recording, when, 6.0, (video, Path(temp) / "cut.wav"))
            scene = SimpleNamespace(times={}, seconds=6.0)
            shots = [(0.0, [0.3, 0.3, 0.4]), (3.0, None), (5.0, [0.7, 0.3, 0.4])]
            face = {"shots": [{"from_s": start, "at": at} for start, at in shots]}
            with patch.object(quote_scenes, "_when", return_value=when):
                faces = quote_scenes._faces(face, recording, scene, video)
            self.assertEqual([[0.3, 0.3, 0.4], quote_scenes.NO_FACE, [0.7, 0.3, 0.4]], [shot["at"] for shot in faces])
            # Its six seconds of speech begin at half a second and are played a little faster.
            speed = 6.0 / (4.5 + quote_media.TAIL_S - 0.5)
            for shot, at in zip(faces, (0.0, 0.5 + 1 / speed, 0.5 + 3 / speed), strict=True):
                self.assertAlmostEqual(at, shot["from"], delta=0.05)
            self.assertEqual([{"from": 0, "at": [1, 1, 1]}], quote_scenes._faces({"at": [1, 1, 1]}, {}, scene, video))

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
        return {
            "quote-labels": {"places": [{**LABELS, "place": "speech-1"}]},
            "quote-look": {"pictures": [{"picture": 1, "x": 40, "y": 30, "tall": 35, "top": 80}]},
            "quote-find": {"found": True, "begins": "I do not want", "ends": "do the same.", "translated": "Traducido"},
            "quote-stressed": {"phrases": [{"n": 1, "words": "do the same"}]},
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

    def test_a_written_quotation_becomes_its_page_beside_the_translation(self):
        self.args.page = [f"speech-1={URL}"]
        result = self.run_command()
        self.assertEqual(["quote-labels", "quote-find", "quote-stressed"], self.calls)
        self.assertEqual((["speech-1"], ["speech-1"], {}), (self.rendered, result["failed"], result["waiting"]))
        data = self.occurrence()["scene_content"]["data"]
        self.assertEqual((LABELS["name"], "example.org/speech"), (data["labels"]["name"], data["labels"]["link"]))
        words, original = data["words"], data["page"]
        self.assertEqual(f"«{QUOTED}».", " ".join(word["t"] for word in words))
        self.assertEqual([word["a"] for word in words], sorted(word["a"] for word in words))
        self.assertEqual(["haremos", "lo", "mismo»."], [word["t"] for word in words if word.get("main")])
        self.assertEqual((1, 200), (len(original["rows"]), round(original["rows"][0]["y"], -1)))
        marked = original["stressed"][0]
        self.assertEqual((words[5]["a"], words[7]["b"]), (marked["a"], marked["b"]))
        self.assertLess(marked["rows"][0]["w"], original["rows"][0]["w"])
        self.assertTrue(original["images"][0]["src"].startswith("refs/graphics-data/quotes/speech-1-"))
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
        self.assertEqual((0.23, 0), (data["video"]["covered"], data["video"]["above"]))
        self.assertEqual([{"from": 0, "at": [0.4, 0.3, 0.35]}], data["video"]["faces"])
        self.assertEqual(1, self.calls.count("quote-look"))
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
        self.assertIn("page", data)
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

    def test_every_picture_is_looked_at_once(self):
        clip, behind = {"id": "clip-1", "check": {"text_over": True}}, {"id": "clip-2"}
        self.assertIsNone(quote_scenes.captions_height({}, clip))
        shot = {"video": ONE, "t": 30.0, "to": 34.0, "kind": "person_speaking", "need": "speech-1:00000000"}
        spoken = place("speech-1", card=CARD, wants="speech", shots=[shot])
        written = {**place("speech-2", "document", card=CARD), "need": "speech-2:00000000"}
        records = {spoken["need"]: {"captions": {"height": 0.1}}, written["need"]: {"labels": LABELS}}
        times = {"end": 9.0, "words": [("Una", 1.0, 1.4), ("palabra", 1.5, 7.0)]}
        jobs = [(p, {}, times) for p in (spoken, written)]
        looks = [
            {"picture": 3, "x": 0, "y": 0, "tall": 0, "top": 100},
            {"picture": 1, "x": 50, "y": 30, "tall": 40, "top": 68},
            {"picture": 2, "x": 70, "y": 30, "tall": 40, "top": 100},
        ]

        def look():
            quotes._look(SimpleNamespace(root=None), jobs, records, {"project": "", "places": [], "options": {}})

        with (
            patch.object(quotes, "_candidate", return_value=clip),
            patch.object(quotes, "backdrop", return_value=behind),
            patch.object(quotes, "recording_of", return_value={"path": "own.mp4", "first_s": 3.0, "last_s": 8.0}),
            patch.object(quote_media, "shots", return_value=[(2.0, 4.0), (4.0, 10.0)]) as shots,
            patch.object(quotes, "_clip_source", return_value=("film.mp4", 2.0, 30000, True)),
            patch.object(quote_media, "three_frames") as frames,
            patch.object(quotes, "label_pictures", side_effect=lambda pictures, _folder: pictures),
            patch.object(quote_texts, "ask", return_value={"pictures": looks}) as asked,
        ):
            look()
            look()
        self.assertEqual(1, asked.call_count)
        # Every shot that the scene can show is one picture, of the footage behind a page only its beginning.
        shots.assert_called_once_with("own.mp4", 2.0, 10.0)
        seen = sorted(call.args[:3] for call in frames.mock_calls)
        self.assertEqual([("film.mp4", 2.0, 14.0), ("own.mp4", 2.0, 4.0), ("own.mp4", 4.0, 10.0)], seen)
        self.assertIn(f"PICTURE 3: recording 2, quoted: {LABELS['name']}", asked.call_args.args[0])
        # What was given by hand stays, and a face that nobody saw is not looked for again.
        seen = records[spoken["need"]]
        faces = [{"from_s": 2.0, "at": [0.5, 0.3, 0.4]}, {"from_s": 4.0, "at": [0.7, 0.3, 0.4]}]
        self.assertEqual((0.1, faces), (seen["captions"]["height"], seen["face"]["shots"]))
        self.assertEqual({"clip": "clip-2", "at": None}, records[written["need"]]["face"])
        self.assertIsNone(quote_scenes.measured(seen, "face", {**clip, "id": "clip-9"}))

    def test_a_plan_without_quotations_says_so(self):
        save_plan(self.project, place("speech-1"))
        with self.assertRaisesRegex(ValueError, "no quotation"):
            self.run_command()

    @unittest.skipUnless(PARSER, "The pinned graphics installation is missing")
    def test_the_scene_obeys_the_rules_for_authored_scenes(self):
        graphics_author.validate_jsx(quote_scenes.CARD)


if __name__ == "__main__":
    unittest.main()
