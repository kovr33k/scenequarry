"""Overview pictures of whole videos, built from storyboard sheets without downloading the video."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401
from _media import skip_unless_ffmpeg

from getbrolls import storyboard_sheets as sheets
from getbrolls.http import ProviderError
from getbrolls.media import probe


def board(width=53, height=30, rows=2, columns=5, **changes):
    row = {"format_note": "storyboard", "width": width, "height": height, "rows": rows, "columns": columns, "fps": 0.5}
    return {**row, "fragments": [{"url": "sheet-1"}, {"url": "sheet-2"}], **changes}


class StoryboardTests(unittest.TestCase):
    def test_the_widest_storyboard_is_used_and_its_frame_count_follows_the_length(self):
        info = {"duration": 30, "formats": [board(width=48), board(width=160), {"format_note": "720p"}]}
        chosen = sheets.pick(info) or {}
        self.assertEqual((160, 2.0, 15), (chosen["width"], chosen["step_s"], chosen["count"]))
        self.assertIsNone(sheets.pick({"duration": 30, "formats": []}))
        self.assertIsNone(sheets.pick({"formats": [board()]}))

    def test_cells_come_from_the_middle_of_equal_stretches(self):
        self.assertEqual([0, 1, 2], sheets.spread(3, 24))
        chosen = sheets.spread(240, 24)
        self.assertEqual((24, 5, 235), (len(chosen), chosen[0], chosen[-1]))

    def test_flat_frames_have_no_hash(self):
        self.assertIsNone(sheets.difference_hash(bytes([10] * 72)))
        self.assertIsNotNone(sheets.difference_hash(bytes(range(72))))

    def test_a_copy_is_found_by_near_frames_and_different_videos_share_nothing(self):
        original = [0x0F0F0F0F12345678 + n * 0x0101010101010101 for n in range(10)]
        copy = {"cell_hashes": [original[2] ^ 0b111, original[5], None], "hashes": [original[2] ^ 0b111, original[5]]}
        other = {"cell_hashes": [0xFFFFFFFFFFFFFFFF], "hashes": [0xFFFFFFFFFFFFFFFF]}
        found = sheets.coverage(
            {"original": {"cell_hashes": original, "hashes": original}, "copy": copy, "other": other}
        )
        self.assertEqual(1.0, found["copy", "original"])
        self.assertNotIn(("other", "original"), found)

    def test_a_still_camera_is_not_a_copy_of_a_video_with_one_similar_frame(self):
        speech = {"cell_hashes": [0x0F0F0F0F12345678] * 20, "hashes": [0x0F0F0F0F12345678] * 200}
        long_film = {"cell_hashes": [], "hashes": [0x0F0F0F0F12345678 ^ 1, *range(1, 900, 7)]}
        found = sheets.coverage({"speech": speech, "copy": dict(speech), "film": long_film})
        self.assertEqual(1.0, found["speech", "copy"])
        self.assertEqual(1 / 20, found["speech", "film"])

    @skip_unless_ffmpeg
    def test_every_picture_carries_its_own_number(self):
        with tempfile.TemporaryDirectory() as temp:
            plain = Path(temp) / "plain.jpg"
            source = "color=black:size=320x180:duration=1:rate=1"
            command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-frames:v", "1", str(plain)]
            subprocess.run(command, check=True)
            first, second = sheets.label_pictures([plain, plain], temp)
            size = probe(second)
            self.assertEqual((320, 224), (size["width"], size["height"]))
            self.assertNotEqual(first.read_bytes(), second.read_bytes())

    @skip_unless_ffmpeg
    def test_odd_sized_sheets_become_one_numbered_picture(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, cells, rows in (("sheet-1", 10, 2), ("sheet-2", 5, 1)):
                source = f"testsrc=size=53x30:rate={cells}:duration=1"
                layout = f"tile=5x{rows}"
                arguments = ["-f", "lavfi", "-i", source, "-vf", layout, "-frames:v", "1", str(root / f"{name}.jpg")]
                subprocess.run(["ffmpeg", "-v", "error", *arguments], check=True)

            def download(url, target, **_options):
                shutil.copyfile(root / f"{url}.jpg", target)
                return Path(target)

            info = {"duration": 30, "formats": [board()]}
            with patch.object(sheets, "download", side_effect=download):
                result = sheets.build(info, root / "overviews" / "one.jpg")
            self.assertEqual([n * 2.0 for n in range(15)], result["cells"])
            self.assertEqual((15, 15), (len(result["hashes"]), len(result["cell_hashes"])))
            picture = probe(root / "overviews" / "one.jpg")
            self.assertGreater(picture["width"], 6 * sheets.CELL_WIDTH)
            with self.assertRaisesRegex(ProviderError, "no storyboard"):
                sheets.build({"duration": 30, "formats": []}, root / "none.jpg")


if __name__ == "__main__":
    unittest.main()
