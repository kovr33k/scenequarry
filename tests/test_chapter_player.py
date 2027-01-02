"""The chapter player on the Storyboard, and one choice per planned place."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import _isolation  # noqa: F401
from _chapter import ONE, TWO, make_project, place, save_catalogue, save_plan, video
from _cli import run_cli
from _paths import ROOT

from getbrolls.chapter_plan import plan
from getbrolls.chapter_player import chapter_player
from getbrolls.ledger import Ledger
from getbrolls.models import candidate
from getbrolls.review import _one_primary_per_beat
from getbrolls.visuals_export import _footage, _graphics, lay_out

LINE = "El director habla en Viena."


class PlayerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = make_project(temp.name)
        run_cli("init-rules", project=self.project)
        save_catalogue(self.project, video(ONE, free=True), video(TWO))
        save_plan(
            self.project,
            place("intro-1", line=LINE, seconds=3.0, why="Needs </script><b>"),
            place("intro-2", "graphics", graphic="intro-2", graphic_from_s=1.5),
            place("speech-1", "gap"),
        )

    def add(self, ident, line=LINE, place_id: str | None = "intro-1", rank=0, **changes):
        ledger = Ledger(self.project)
        c = candidate("youtube", f"{ident}:{rank}", "Plant", f"https://www.youtube.com/watch?v={ident}")
        draft = ledger.root / "previews" / f"{ident}-{rank}-draft.mp4"
        draft.parent.mkdir(exist_ok=True)
        draft.write_bytes(b"draft")
        c.update(source_id=ident, shot="intro", place=place_id, place_rank=rank, narration=line)
        c.update(state="awaiting_approval", check={"fits": "weak", "note": "Plant", "text_over": True, "filmed": False})
        c["segment"] = {"start_s": 5.0, "end_s": 7.0, "revision": 1}
        c["draft"] = {"path": f"previews/{draft.name}", "sha256": "0" * 64, "duration_s": 2.0}
        c.update(changes)
        ledger.add(c)
        ledger.save("test")
        return c

    def page(self):
        run_cli("review", project=self.project)
        return (Path(self.project) / "brolls" / "review.html").read_text(encoding="utf-8")

    def places(self, page):
        return self.payload(r'id="chapter-player-data">(.*?)</script>', page)

    def payload(self, pattern, page):
        return json.loads(re.findall(pattern, page)[0])

    def test_places_come_in_order_with_their_options(self):
        self.add(TWO, rank=1)
        self.add(ONE)
        self.add(ONE, line="Words of an older script", rank=5)
        page = self.page()
        first, graphic, gap = self.places(page)
        self.assertEqual(["intro-1", "intro-2", "speech-1"], [first["id"], graphic["id"], gap["id"]])
        self.assertEqual("Needs </script><b>", first["why"])
        self.assertEqual(
            [f"previews/{ONE}-0-draft.mp4", f"previews/{TWO}-1-draft.mp4"], [o["src"] for o in first["options"]]
        )
        best = first["options"][0]
        self.assertEqual(
            (True, True, False, "weak", True), tuple(best[k] for k in ("free", "short", "filmed", "fits", "text_over"))
        )
        self.assertEqual((None, 1.5), (graphic["graphic"], graphic["graphic_from"]))
        self.assertIn("GETBROLLS_CHOICE", page)
        self.assertLess(page.index("Chapter player"), page.index("<h2>Beats</h2>"))
        payload = self.payload(r"window.GETBROLLS_REVIEW=(.*?);</script>", page)
        self.assertEqual({"intro-1"}, {item["place"] for item in payload["items"]})

    def test_a_project_without_a_plan_has_no_player(self):
        save_plan(self.project)
        page = self.page()
        self.assertNotIn("data-chapter-player", page)
        self.assertNotIn("chapter-player-data", page)

    def test_every_place_of_a_beat_keeps_its_own_primary_clip(self):
        rows = [
            {"id": "a", "shot": "intro", "place": "intro-1", "review": {"primary": True}},
            {"id": "b", "shot": "intro", "place": "intro-2", "review": {"primary": True}},
        ]
        skipped = Mock()
        _one_primary_per_beat(rows, rows, skipped)
        skipped.assert_not_called()
        self.assertTrue(all(c["review"]["primary"] for c in rows))
        rows[1]["place"] = "intro-1"
        _one_primary_per_beat(rows, rows, skipped)
        self.assertEqual("intro-1", skipped.call_args.args[0])
        self.assertFalse(any(c["review"].get("primary") for c in rows))

    def test_the_assembler_gets_one_clip_per_place(self):
        approved = {"status": "approved", "by": "Editor", "at": "now", "revision": 1, "signature": "0"}
        self.add(ONE)
        self.add(TWO, rank=1, review={"primary": True})
        self.add(ONE, rank=2, place_id="intro-8", line="An older plan")
        self.add(ONE, rank=3, place_id="intro-9", line="La planta enriquece", approval=approved)
        self.add(ONE, rank=4, place_id=None, line="Found by hand", approval=approved)
        words = [{"text": w, "start_s": n * 0.4, "end_s": n * 0.4 + 0.3} for n, w in enumerate(LINE.split())]
        rows, missing = _footage(Ledger(self.project), {"intro": {"words": words}}, plan(self.project)["places"])
        self.assertEqual([], missing)
        chosen = {clip["place"]: clip for clip in rows["intro"]}
        # Options of an older plan stay out unless the person approved them; so do clips nobody chose.
        self.assertEqual({"intro-1", "intro-9", None}, set(chosen))
        self.assertTrue(chosen["intro-1"]["primary"])
        self.assertFalse(chosen["intro-1"]["ready"])
        self.assertEqual(3, len(rows["intro"]))

    def test_a_planned_picture_starts_at_its_own_place_and_not_with_the_beat(self):
        rows = [
            place("intro-1", "graphics", line="El director habla", graphic="intro-1", graphic_from_s=0.0),
            place("intro-2", "graphics", line="en", start_s=1.2, graphic="intro-1", graphic_from_s=1.2),
            place("intro-3", line="en Viena.", start_s=1.6),
        ]
        save_plan(self.project, *rows)
        self.add(ONE, place_id="intro-3", line="en Viena.")
        ledger = Ledger(self.project)
        made = ledger.root / "scene.mp4"
        made.write_bytes(b"scene")
        version = {"status": "complete", "artifact": {"path": made.name, "duration_s": 1.6}}
        ledger.data["graphics"] = {
            "occurrences": {i: {"occurrence_id": i, "current_version": "v1"} for i in ("intro-1", "intro-old")},
            "versions": {"v1": version},
        }
        words = [{"text": w, "start_s": n * 0.6, "end_s": n * 0.6 + 0.5} for n, w in enumerate(LINE.split())]
        voiced = {"intro": {"words": words}}
        clips, _missing = _footage(ledger, voiced, rows)
        with patch("getbrolls.graphics.version_readiness", return_value={"deliverable": False}):
            scenes, _missing = _graphics(ledger, voiced, rows)
        # The scene of an older plan is not exported.
        self.assertEqual([("graphic:intro-1", 0)], [(s["id"], s["line_ms"]) for s in scenes["intro"]])
        (_clip, start, _end), *others = lay_out(clips["intro"], 4000)[0]
        self.assertEqual((1800, []), (start, others))
        # Approved, it is exported. An approved opening or caption of the chapter is not: commands of their own put
        # them in.
        for ident in ("opening-ch-1", "opening-old", "caption-intro-1"):
            occurrence = {"occurrence_id": ident, "current_version": "v1", "narration": "El director habla"}
            ledger.data["graphics"]["occurrences"][ident] = occurrence
        with patch("getbrolls.graphics.version_readiness", return_value={"deliverable": True}):
            scenes, _missing = _graphics(ledger, voiced, rows)
        exported = ["graphic:intro-1", "graphic:intro-old", "graphic:opening-old"]
        self.assertEqual(exported, [scene["id"] for scene in scenes["intro"]])

    def test_a_quotation_begins_early_with_its_own_sound_in_player_and_export(self):
        rows = [
            place("intro-1", line="El director habla", seconds=2.4),
            place("intro-2", "document", line="en Viena.", start_s=2.4, graphic="q", graphic_from_s=0.0),
        ]
        rows[1]["graphic_lead_s"] = 0.5
        save_plan(self.project, *rows)
        ledger = Ledger(self.project)
        (ledger.root / "previews").mkdir(exist_ok=True)
        made = ledger.root / "previews" / "scene.mp4"
        made.write_bytes(b"scene")
        artifact = {"path": "previews/scene.mp4", "duration_s": 2.5}
        version = {"status": "complete", "artifact": artifact, "props": {"sound_cues": [{"file": "sounds/a.wav"}]}}
        ledger.data["graphics"] = {
            "occurrences": {"q": {"occurrence_id": "q", "current_version": "v1"}},
            "versions": {"v1": version},
        }
        first, quoted = self.places(chapter_player(ledger, {}, {}))
        self.assertEqual((0.0, 1.9, False), (first["start"], first["seconds"], first["graphic_sound"]))
        self.assertEqual((1.9, 2.5, True), (quoted["start"], quoted["seconds"], quoted["graphic_sound"]))
        self.assertEqual("previews/scene.mp4", quoted["graphic"])
        words = [{"text": w, "start_s": n * 0.6, "end_s": n * 0.6 + 0.5} for n, w in enumerate(LINE.split())]
        with patch("getbrolls.graphics.version_readiness", return_value={"deliverable": False}):
            scenes, _missing = _graphics(ledger, {"intro": {"words": words}}, rows)
        self.assertEqual([1300], [scene["line_ms"] for scene in scenes["intro"]])
        # A scene that opens its beat is timed from the silence before the voice, not from the first word.
        rows[1].update(start_s=0.0, graphic_lead_s=0.0, line="El director habla")
        late = {"intro": {"words": [{**w, "start_s": w["start_s"] + 0.9, "end_s": w["end_s"] + 0.9} for w in words]}}
        with patch("getbrolls.graphics.version_readiness", return_value={"deliverable": False}):
            scenes, _missing = _graphics(ledger, late, rows)
        self.assertEqual([0], [scene["line_ms"] for scene in scenes["intro"]])

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_the_scripts_are_valid_javascript(self):
        for name in ("player.js", "review.js"):
            subprocess.run(["node", "--check", str(ROOT / "assets" / name)], check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
