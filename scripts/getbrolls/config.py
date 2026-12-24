"""Explicit .env loading: no interpolation, evaluation or secret output."""

import os
from pathlib import Path

# Floating-point slack when comparing a range with the preview ceiling. `16.1 - 6.1`
# gives 10.000000000000002 in binary: without the slack, the `--end` that `inspect` itself
# suggests would be refused by `preview` right after. A range equal to the ceiling is valid.
CAP_EPSILON = 1e-6

RETIRED_KEYS = {"GEMINI_API_KEY", "XAI_API_KEY", "OPENROUTER_API_KEY", "GETBROLLS_AGY_BIN", "GETBROLLS_AGY_HOME"}

KEYS = {
    "GB_GIF_SCOPE",
    "GB_RULES_FILE",
    # Alternative path of the project's BRIEF.md; default `<project>/BRIEF.md`.
    "GB_BRIEF_FILE",
    # The skill's personal folder (global RULES.md and library); default ~/.getbrolls.
    "GB_HOME",
    # `off` turns off reading and writing of the global library.
    "GB_LIBRARY",
    "PEXELS_API_KEY",
    "PIXABAY_API_KEY",
    "YOUTUBE_API_KEY",
    "DVIDS_API_KEY",
    "DVIDS_CLIENT_SECRET",
    "EUROPEANA_API_KEY",
    "EUROPEANA_KEY_TYPE",
    "NARA_API_KEY",
    "MAPILLARY_TOKEN",
    "TELEGRAM_API_ID",
    "TELEGRAM_API_HASH",
    "TELEGRAM_SESSION",
    "BROLL_TELEGRAM_CHANNELS",
    "INWORLD_API_KEY",
    # Researcher root for dossier-videos (case materials and the video library).
    "GB_RESEARCHER_ROOT",
    # Seconds a command waits while another command uses the same project.
    "GB_LOCK_WAIT_S",
    "GB_PREVIEW_MODE",
    "GB_GIF_WIDTH",
    "GB_GIF_FPS",
    "GB_GIF_COLORS",
    "GB_GIF_MAX_MB",
    "GB_PREVIEW_MAX_SECONDS",
    # Ceiling of the whole-video sweep in `preview --scan`, in seconds.
    "GB_SCAN_MAX_SECONDS",
    "GB_STATIC_FRAMES",
    "GB_YTDLP_PATH",
    "GB_VENV_PATH",
    # Python with faster-whisper: chapter-gather uses it for videos that have no subtitles.
    "GB_WHISPER_PYTHON",
    "GB_FFMPEG_PATH",
    "GB_FFPROBE_PATH",
    # TrueType font to label the contact sheet (CLI and the YouTube Bash helpers).
    "GB_FONT_FILE",
    # Pace of the social queue (`queue`): interval and ceilings per provider.
    "GB_PACE_MIN_S",
    "GB_PACE_MAX_S",
    "GB_MAX_PER_HOUR",
    "GB_MAX_PER_DAY",
    # yt-dlp pauses between requests: "requests,min,max" in seconds.
    "GB_YTDLP_SLEEP",
    # `1` makes `deliver` copy instead of hardlinking: independent, editable copies.
    "GB_DELIVERY_COPY",
    # Local cache folder (drawtext, HTTP responses); default ~/.cache/getbrolls.
    # GETBROLLS_CACHE_DIR (old name) keeps working through the real environment, but
    # only the new name is accepted in `.env`.
    "GB_CACHE_DIR",
    # getbrolls.log level: DEBUG, INFO, WARNING, ERROR or off. Default INFO.
    "GB_LOG_LEVEL",
    # `1` mirrors the getbrolls.log lines to stderr, before the JSON envelope.
    "GB_LOG_STDERR",
}

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")

# Optional pins: an explicit path always wins over the usual discovery.
TOOL_PATH_KEYS = {
    "ffmpeg": "GB_FFMPEG_PATH",
    "ffprobe": "GB_FFPROBE_PATH",
    "yt-dlp": "GB_YTDLP_PATH",
}
PATH_KEYS = (*TOOL_PATH_KEYS.values(), "GB_VENV_PATH")


def load_env(path):
    path = Path(path)
    if not path.is_file():
        return
    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f".env: invalid line {number}.")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key in RETIRED_KEYS:
            continue
        if key not in KEYS:
            raise ValueError(
                f".env: unknown variable on line {number}: {key}. Accepted: " + ", ".join(sorted(KEYS)) + "."
            )
        if value[:1] in ('"', "'"):
            if len(value) < 2 or value[-1] != value[0]:  # noqa: PLR2004 - a pair of quotes: opening + closing
                raise ValueError(f".env: invalid quotes on line {number}.")
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _pinned(key):
    """Trimmed value of the pin, or None when the variable is unset or empty."""
    return (os.environ.get(key) or "").strip() or None


def executable_override(key):
    """Executable pinned by key, resolved to an absolute path; None when unset."""
    value = _pinned(key)
    if value is None:
        return None
    # Absolute before validating: the pin cannot depend on the current folder.
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        detail = "is not an executable file" if path.exists() else "does not exist"
        raise ValueError(f"{key}: {value} {detail}. Point it to the correct executable or remove the variable.")
    # On Windows executability comes from the extension; os.access(X_OK) accepts anything readable.
    if os.name != "nt" and not os.access(path, os.X_OK):
        raise ValueError(f"{key}: {value} is not executable. Adjust the permissions or remove the variable.")
    return str(path)


def venv_override():
    """Directory pinned by GB_VENV_PATH, resolved to an absolute path; None when unset."""
    value = _pinned("GB_VENV_PATH")
    if value is None:
        return None
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(
            f"GB_VENV_PATH: {value} is not an existing directory. Point it to the .venv folder or remove the variable."
        )
    return path


def tool_path(name):
    """Executable name honouring its GB_*_PATH pin; unchanged when unset."""
    key = TOOL_PATH_KEYS.get(name)
    if not key:
        return name
    return executable_override(key) or name


def pin_override(key):
    """Resolved value of one GB_*_PATH pin, whatever kind of path it holds."""
    return venv_override() if key == "GB_VENV_PATH" else executable_override(key)


def active_overrides():
    """Validated GB_*_PATH pins currently in effect, for doctor reporting."""
    resolved = {key: pin_override(key) for key in PATH_KEYS}
    return {key: str(value) for key, value in resolved.items() if value}


def cache_root():
    """Local cache folder: GB_CACHE_DIR wins; GETBROLLS_CACHE_DIR is the old fallback.

    An empty string counts as "not set" (the `or` falls to the old name,
    and then to the default) — that is on purpose: an exported empty variable
    must not force the cache to the root.
    """
    value = os.environ.get("GB_CACHE_DIR") or os.environ.get("GETBROLLS_CACHE_DIR")
    return Path(value) if value else Path.home() / ".cache" / "getbrolls"


def log_level():
    """Validated GB_LOG_LEVEL: DEBUG/INFO/WARNING/ERROR, or `OFF` to disable getbrolls.log.

    Same validation style as the rest of this module: an unrecognised value is a
    clear ValueError, not a silent fallback.
    """
    value = (os.getenv("GB_LOG_LEVEL") or "INFO").strip().upper()
    if value == "OFF":
        return "OFF"
    if value not in LOG_LEVELS:
        raise ValueError("GB_LOG_LEVEL: use DEBUG, INFO, WARNING, ERROR or off.")
    return value


def log_stderr():
    """Whether GB_LOG_STDERR is set truthy (`1`, `true`, `yes`, `on`); default off."""
    return (os.getenv("GB_LOG_STDERR") or "").strip().lower() in ("1", "true", "yes", "on")


def settings():
    def integer(key, default, lo, hi):
        try:
            value = int(os.getenv(key, str(default)))
        except ValueError:
            raise ValueError(key + ": use um inteiro.") from None
        if not lo <= value <= hi:
            raise ValueError(f"{key}: intervalo permitido {lo}–{hi}.")
        return value

    # Validated here too, like every other setting, so a bad GB_LOG_LEVEL fails
    # the command fast with the same shape as any other invalid .env value. The
    # logging setup itself (logs.configure()) re-reads it independently and
    # never raises — see logs.py for why.
    log_level()
    mode = os.getenv("GB_PREVIEW_MODE", "gif")
    if mode not in ("gif", "static"):
        raise ValueError("GB_PREVIEW_MODE: use gif or static.")
    scope = os.getenv("GB_GIF_SCOPE", "broll")
    if scope not in ("broll", "full"):
        raise ValueError("GB_GIF_SCOPE: use broll or full.")
    return {
        "scope": scope,
        "mode": mode,
        "width": integer("GB_GIF_WIDTH", 360, 160, 720),
        "fps": integer("GB_GIF_FPS", 8, 2, 18),
        "colors": integer("GB_GIF_COLORS", 128, 32, 256),
        "max_mb": integer("GB_GIF_MAX_MB", 5, 1, 30),
        "max_seconds": integer("GB_PREVIEW_MAX_SECONDS", 10, 1, 30),
        "frames": integer("GB_STATIC_FRAMES", 12, 1, 30),
        "scan_max_seconds": integer("GB_SCAN_MAX_SECONDS", 900, 30, 7200),
    }
