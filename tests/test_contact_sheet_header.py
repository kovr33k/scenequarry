"""Contact sheet header: a hostile title must not bring the banner down.

Executor r3 of the blind round ended with 1 of 5 sheets without a header. Its title
contained `%`: `drawtext` read the `textfile` with expansion on, tried to expand a
`%{...}` that does not exist, and gave up on the filter. The sheet came out, the
header did not.
"""

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

# The skill's personal folder goes to a temporary one: no test touches ~/.getbrolls.
import _isolation  # noqa: F401  (import side effect: sets GB_HOME)
from _paths import ROOT  # noqa: F401  (import side effect: adds scripts/ to sys.path)

from getbrolls import media

# Colons separate filter options, single quotes delimit values and `%` opens
# an expansion: the three characters that have already broken the banner.
HOSTILE = "NASA: “Artemis” 100% real — o 'foguete' às 10:30 \\ teste"


class DrawtextEscapingTests(unittest.TestCase):
    def sheet_call(self, title):
        """Runs `review_preview` with a fake ffmpeg and returns (filter, banner text)."""
        seen: dict[str, Any] = {}

        def fake_run(args):
            if "-vf" in args:
                flt = args[args.index("-vf") + 1]
                if "tile=" in flt:
                    seen["filter"] = flt
                    for part in flt.split("textfile='")[1:]:
                        path = part.split("'")[0].replace("\\:", ":")
                        seen["banner"] = Path(path).read_text(encoding="utf-8")
                        self.assertNotIn(
                            b"\r", Path(path).read_bytes(), "FFmpeg treats CR as a banner control character"
                        )
            Path(args[-1]).write_bytes(b"x")
            return ""

        with tempfile.TemporaryDirectory() as tmp:
            previews = Path(tmp) / "brolls" / "previews"
            previews.mkdir(parents=True)
            config: dict[str, Any] = dict(media_settings())
            config["frames"] = 4
            config["mode"] = "static"
            with (
                patch.object(media, "run", fake_run),
                patch.object(media, "drawtext_available", return_value=True),
                patch.object(media, "find_font", return_value="/tmp/Fonte Teste.ttf"),
            ):
                media.review_preview(
                    "/tmp/origem.mp4",
                    previews,
                    "x",
                    0,
                    2,
                    config,
                    label={"title": title, "id": "youtube:abc", "duration": 95},
                )
        return seen.get("filter", ""), seen.get("banner", "")

    def test_the_banner_is_drawn_without_expansion(self):
        flt, _ = self.sheet_call(HOSTILE)
        self.assertIn("expansion=none", flt)
        # The per-cell counter still expands: it is what numbers the frames.
        self.assertIn("%{eif", flt)

    def test_the_hostile_title_never_lands_inside_the_filter_string(self):
        flt, banner = self.sheet_call(HOSTILE)
        self.assertNotIn(HOSTILE, flt)
        self.assertNotIn("100% real", flt)
        self.assertNotIn("'foguete'", flt)
        # It arrives whole through the file, which is the safe path.
        self.assertIn(HOSTILE, banner)
        self.assertIn("[youtube:abc]", banner)
        self.assertIn("clip 0:00.0–0:02.0 of 1:35.0", banner)

    def test_control_characters_never_break_the_banner_lines(self):
        _, banner = self.sheet_call("Linha um\nlinha dois\x00\ttab")
        self.assertNotIn("\x00", banner)
        first = banner.splitlines()[0]
        self.assertEqual("Linha um linha dois  tab", first)
        # The id and the cut stay on a single line, below the title.
        self.assertEqual(2, len(banner.splitlines()))

    def test_a_plain_title_is_untouched(self):
        _, banner = self.sheet_call("Foguete decolando")
        self.assertTrue(banner.startswith("Foguete decolando\n["))


def media_settings():
    from getbrolls.config import settings

    return settings()


if __name__ == "__main__":
    unittest.main()
