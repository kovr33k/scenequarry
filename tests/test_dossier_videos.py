"""dossier-videos: cited clips per beat with dossier timecodes, the case topic pool and transcript search."""

import json
import tempfile
import unittest
from pathlib import Path

import _isolation  # noqa: F401
from _cli import run_cli

from getbrolls.dossier_videos import MaterialIndex, classify_url, conclusion_videos, parse_conclusions

CASE = "2026-01-01-fixture-case"
CITED = "AAAAAAAAAAA"
TOPIC = "BBBBBBBBBBB"
DOSSIER = f"""# Dossier snapshot

Case `{CASE}`

### [[conclusion:1]] A leader said it on camera

The statement is in the speech https://www.youtube.com/watch?v={CITED}&t=125s at 00:03:40–00:03:57.
Clip for the screen: 00:03:43–00:03:57. [[material:youtube-{CITED}-transcript.txt]]

### [[conclusion:2]] A document without footage

Only an article supports this: https://example.org/article.

### [[conclusion:3]] Official video file

Footage of the meeting: https://media.example.org/files/meeting.mp4, moment 1:05.

## Unrelated section
"""


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class DossierVideoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.episode = root / "episode"
        self.project = self.episode / "visuals"
        (self.episode / "dossier").mkdir(parents=True)
        (self.episode / "dossier" / "v1.md").write_text("# old\n", encoding="utf-8")
        (self.episode / "dossier" / "v2.md").write_text(DOSSIER, encoding="utf-8")
        beats = [
            {"id": "said-it", "text": "He said it.", "claims": [{"text": "x", "conclusions": ["conclusion:1"]}]},
            {"id": "paper", "text": "A paper.", "claims": [{"text": "x", "conclusions": ["conclusion:2"]}]},
            {
                "id": "meeting",
                "text": "They met.",
                "claims": [{"text": "x", "conclusions": ["conclusion:3", "conclusion:9"]}],
            },
        ]
        self.beats = self.episode / "beats.json"
        write_json(self.beats, {"format": 1, "beats": beats})
        self.research = root / "researcher"
        materials = self.research / "cases" / CASE / "materials"
        write_json(
            materials / f"youtube-{CITED}-transcript.meta.json",
            {"url": f"https://www.youtube.com/watch?v={CITED}", "title": "Leader speech", "date": "2025-03-07"},
        )
        (materials / f"youtube-{CITED}-transcript.txt").write_text(
            "Title: Leader speech\n\n[00:03:40]\nWe will consider a nuclear umbrella\n[00:03:44]\nfor our country\n",
            encoding="utf-8",
        )
        write_json(
            materials / f"youtube-{TOPIC}-transcript.meta.json",
            {"url": f"https://youtu.be/{TOPIC}", "title": "Background interview", "date": "2024-01-01"},
        )
        write_json(materials / "article.meta.json", {"url": "https://example.org/article", "title": "Article"})
        write_json(
            self.research / "videos" / f"youtube-{TOPIC}" / "video.json",
            {
                "url": f"https://www.youtube.com/watch?v={TOPIC}",
                "title": "Background interview",
                "channel": "Fixture channel",
                "cases": {CASE: {"facts": [{"timecode": "00:01:00", "text": "Umbrella explained"}]}},
            },
        )
        (self.research / "videos" / f"youtube-{TOPIC}" / "transcript.txt").write_text(
            "[00:01:00]\nThe nuclear umbrella explained in detail\n", encoding="utf-8"
        )

    def run_videos(self, *extra, **kwargs):
        env = {"GB_RESEARCHER_ROOT": str(self.research)}
        return run_cli("dossier-videos", "--beats", self.beats, *extra, project=self.project, env=env, **kwargs)

    def test_urls_are_classified_without_guessing(self):
        youtube = classify_url(f"https://youtu.be/{CITED}?t=3")
        media = classify_url("https://media.example.org/a.mp4")
        assert youtube is not None and media is not None
        self.assertEqual(("youtube", "youtube:" + CITED), youtube[:2])
        self.assertEqual("media", media[0])
        self.assertIsNone(classify_url("https://example.org/article"))

    def test_timecodes_attach_to_the_video_mentioned_before_them(self):
        conclusions = parse_conclusions(DOSSIER)
        self.assertEqual({"conclusion:1", "conclusion:2", "conclusion:3"}, set(conclusions))
        videos = conclusion_videos(conclusions["conclusion:1"][1], MaterialIndex(None, None))
        self.assertEqual(["youtube:" + CITED], [v["key"] for v in videos])
        ranges = videos[0]["ranges"]
        self.assertEqual(
            [(220, 237, False), (223, 237, True)], [(r["start_s"], r["end_s"], r["suggested_clip"]) for r in ranges]
        )
        self.assertEqual([125], [m["start_s"] for m in videos[0]["moments"]])
        media = conclusion_videos(conclusions["conclusion:3"][1], MaterialIndex(None, None))
        self.assertEqual([65], [m["start_s"] for m in media[0]["moments"]])

    def test_beats_get_cited_clips_ready_commands_and_the_topic_pool(self):
        result = self.run_videos()
        beats = {row["id"]: row for row in result["beats"]}
        cited = beats["said-it"]["videos"][0]
        self.assertEqual("Leader speech", cited["title"])
        self.assertIn("--start 223 --end 233", cited["commands"]["preview"])
        self.assertIn("--shot said-it", cited["commands"]["resolve"])
        self.assertEqual(
            [{"conclusion": "conclusion:2", "title": "A document without footage"}],
            beats["paper"]["conclusions_without_video"],
        )
        self.assertEqual(["conclusion:9"], beats["meeting"]["conclusions_missing_from_dossier"])
        self.assertEqual("media", beats["meeting"]["videos"][0]["platform"])
        self.assertTrue(result["dossier"].endswith("v2.md"), "The newest snapshot wins")
        self.assertEqual(CASE, result["case"])
        topic = result["topic_videos"]
        self.assertEqual(2, topic["total"])
        self.assertEqual("youtube:" + CITED, topic["listed"][0]["key"], "Cited videos come first")
        interview = topic["listed"][1]
        self.assertEqual("Fixture channel", interview["channel"])
        self.assertEqual([{"time": "00:01:00", "note": "Umbrella explained"}], interview["noted_moments"])
        self.assertIn("not inspected", result["summary"]["warning"])

    def test_search_finds_transcript_moments_and_one_beat_can_be_selected(self):
        result = self.run_videos("--search", "nuclear umbrella", "--beat", "said-it")
        self.assertEqual(["said-it"], [row["id"] for row in result["beats"]])
        hits = result["search"]["hits"]
        self.assertEqual({"youtube:" + CITED, "youtube:" + TOPIC}, {hit["key"] for hit in hits})
        speech = next(hit for hit in hits if hit["key"] == "youtube:" + CITED)
        self.assertEqual("00:03:40", speech["start"])
        error = self.run_videos("--beat", "unknown-beat", expect=2)
        self.assertIn("unknown-beat", error["error"])

    def test_without_research_root_the_cited_clips_still_work(self):
        result = run_cli("dossier-videos", "--beats", self.beats, project=self.project, env={"GB_RESEARCHER_ROOT": ""})
        self.assertIn("topic_pool_unavailable", result["summary"])
        self.assertEqual(0, result["topic_videos"]["total"])
        self.assertEqual(1, len({row["id"]: row for row in result["beats"]}["said-it"]["videos"]))


class PoolSearchWordTests(unittest.TestCase):
    def test_query_words_match_word_starts_not_substrings(self):
        from getbrolls.dossier_videos import search_pool

        pool = {
            "a": {"key": "a", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa", "title": "Prime Minister speech"},
            "b": {
                "key": "b",
                "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb",
                "title": "Armas nucleares en Europa",
            },
        }
        self.assertEqual([], search_pool(pool, "ister", 10))
        self.assertEqual(["b"], [hit["key"] for hit in search_pool(pool, "nuclear", 10)])


if __name__ == "__main__":
    unittest.main()
