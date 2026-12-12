"""Triggering smoke test: the SKILL.md description covers the words people
really use.

It does not simulate the skill router; it only guarantees that, for each typical
phrase of the corpus, its trigger word is written in the description. Without that,
the best flow in the world never gets to run.
"""

import re
import unittest

from _paths import SKILLS

# (what the person writes, trigger word the description must contain)
PHRASES = [
    ("I need some supporting footage for my Reel", "supporting footage"),
    ("find me a clip of Elon talking about Mars", "a clip of X saying Y"),
    ("I want a screenshot of their website", "screenshot"),
    ("collect b-roll for the new video", "b-roll"),
    ("I need footage of the flood", "footage"),
    ("get cutaways for this interview", "cutaways"),
    ("I need inserts to cover the cut", "inserts"),
    ("download a stock video of coffee", "stock video"),
    ("grab some screen grabs of the article", "screen grabs"),
    ("подбери б-ролл к выпуску", "б-ролл"),
    ("найди футаж затопления", "футаж"),
    ("нужны перебивки для интервью", "перебивки"),
    ("this beat needs motion graphics, not footage", "motion graphics"),
]

# The boundary is a trigger too: without it the skill is called to edit the video.
BOUNDARY = "Not for editing or rendering the finished video."


def description(path):
    match = re.search(r"\A---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.DOTALL)
    assert match, f"{path} sem frontmatter"
    for line in match.group(1).splitlines():
        if line.strip().startswith("description:"):
            return line.split(":", 1)[1].strip()
    raise AssertionError(f"{path} sem description")


class DescriptionTriggerTests(unittest.TestCase):
    def test_every_phrase_has_its_trigger_word_in_the_description(self):
        for path in SKILLS:
            text = description(path).lower()
            for phrase, trigger in PHRASES:
                self.assertIn(
                    trigger.lower(),
                    text,
                    f'{path.name}: gatilho ausente para "{phrase}" → {trigger}',
                )

    def test_description_states_what_the_skill_is_not_for(self):
        for path in SKILLS:
            self.assertIn(BOUNDARY, description(path))

    def test_descriptions_match_between_root_and_mirror(self):
        self.assertEqual(description(SKILLS[0]), description(SKILLS[1]))


if __name__ == "__main__":
    unittest.main()
