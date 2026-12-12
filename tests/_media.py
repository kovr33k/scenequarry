"""Synthetic media generation with FFmpeg (`lavfi`) for the real-cycle tests.

Gathers the ~16 blocks now spread over `test_cli.py`, `test_core.py`,
`test_inspect.py`, `test_guidance.py`, `test_nasa_spaced_urls.py`,
`test_instagram_recovery.py`, `test_social_recovery.py` and `test_workflow.py`.
The three `synth_*` call `subprocess.run(..., check=True)` without capturing
output, the same form every existing block uses, and the `ffmpeg` flags and their
order are the ones already in use, only parameterized.

`skip_unless_ffmpeg` is the same `unittest.skipUnless(shutil.which("ffmpeg"), …)`
repeated on every test method that synthesizes media; import it and apply it as a
decorator.
"""

import shutil
import subprocess
import unittest

skip_unless_ffmpeg = unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")


def synth_video(path, size="160x90", duration=6, rate=10, pattern="testsrc"):
    """Synthetic H.264/yuv420p video via `lavfi` (`testsrc` or `testsrc2`)."""
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"{pattern}=size={size}:duration={duration}:rate={rate}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )


def synth_image(path, color="red", size="64x64"):
    """Synthetic single-frame image via `lavfi` `color=`."""
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={size}",
            "-frames:v",
            "1",
            str(path),
        ],
        check=True,
    )


def synth_audio(path, frequency=440, duration=1):
    """Synthetic AAC audio via `lavfi` `sine=`."""
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={frequency}:duration={duration}",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
    )
