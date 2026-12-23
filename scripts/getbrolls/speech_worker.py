"""Speech recognition of one file, run by the Python that GB_WHISPER_PYTHON names.

That Python has faster-whisper and its GPU libraries; the CLI itself stays free of dependencies.
Prints a JSON list of [start_s, end_s, words].
"""

import json
import sys


def main(path):
    from faster_whisper import WhisperModel  # pyright: ignore[reportMissingImports]

    model = WhisperModel("small", device="auto", compute_type="default")
    segments, _info = model.transcribe(path, vad_filter=True)
    rows = [[round(s.start, 2), round(s.end, 2), s.text.strip()] for s in segments]
    sys.stdout.reconfigure(encoding="utf-8")  # pyright: ignore[reportAttributeAccessIssue]
    json.dump(rows, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
