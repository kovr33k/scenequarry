"""Social acquisition using the existing yt-dlp/FFmpeg engine, without API keys."""

import contextlib
import hashlib
import json
import logging
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from . import logs
from .config import executable_override, venv_override
from .http import ProviderError, ProviderTimeoutError, SourceRefusedError
from .runtime import record_warning, redact, stderr_tail

YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com"})
_log = logs.get("social")

LAYOUTS = ("Scripts/yt-dlp.exe", "Scripts/yt-dlp", "bin/yt-dlp")
# Pauses between yt-dlp requests: (--sleep-requests, --sleep-interval, --max-sleep-interval).
DEFAULT_SLEEP = (1, 3, 8)
# `ytdlp_sleep` is logged once per process, not once per invocation, to avoid drowning
# the log in an identical DEBUG line for every one of possibly hundreds of yt-dlp calls.
_sleep_logged = False


def sleep_settings():
    """GB_YTDLP_SLEEP as "requests,min,max" seconds; defaults keep the source unhurried."""
    raw = (os.environ.get("GB_YTDLP_SLEEP") or "").strip()
    if not raw:
        return DEFAULT_SLEEP
    parts = raw.split(",")
    try:
        values = tuple(int(part.strip()) for part in parts)
    except ValueError:
        values = ()
    if len(values) != 3 or any(v < 0 for v in values) or values[1] > values[2]:  # noqa: PLR2004 - "requests,min,max": exactly 3 fields
        raise ValueError('GB_YTDLP_SLEEP: use "requests,min,max" in whole seconds, with min <= max.')
    return values


def local_ytdlp(root=None):
    pinned = executable_override("GB_YTDLP_PATH")
    if pinned:
        return Path(pinned)
    base = venv_override()
    explicit = base is not None
    if not explicit:
        root = Path(root) if root is not None else Path(__file__).resolve().parents[2]
        base = root / ".venv"
    for relative in LAYOUTS:
        candidate = base / relative
        if candidate.is_file():
            return candidate
    if explicit:
        # An explicit pin is a promise: without yt-dlp inside, no falling back to PATH.
        raise ValueError(
            f"GB_VENV_PATH: {base} does not contain yt-dlp (looked in "
            + ", ".join(LAYOUTS)
            + "). Install yt-dlp in that venv or remove the variable."
        )
    return None


def _log_tool_path(source):
    logs.event(_log, logging.DEBUG, "tool_path", tool="yt-dlp", source=source)


def _log_sleep_settings_once(requests, low, high):
    """`ytdlp_sleep` once per process: every `command()` call would repeat the same line."""
    global _sleep_logged  # noqa: PLW0603 - module-level once-per-process cache, intentional
    if _sleep_logged:
        return
    _sleep_logged = True
    logs.event(_log, logging.DEBUG, "ytdlp_sleep", requests=requests, min=low, max=high)


def command():
    # Same lookup order `local_ytdlp()` uses internally (env pin, then venv, then PATH);
    # read here too only to classify which one supplied the binary, for `tool_path`.
    pinned = executable_override("GB_YTDLP_PATH")
    local = local_ytdlp()
    exe = str(local) if local else shutil.which("yt-dlp")
    if not exe:
        raise ProviderError(
            "yt-dlp missing: run bash scripts/install.sh (or install.ps1) at the skill/plugin root; "
            "after /plugin update it must be reinstalled. Check with python3 scripts/gb.py doctor."
        )
    _log_tool_path("env" if pinned else "venv" if local else "path")
    requests, low, high = sleep_settings()
    _log_sleep_settings_once(requests, low, high)
    # --no-warnings would hide exactly the rate-limit/PO-token/fallback warnings we want to surface.
    args = [
        exe,
        "--ignore-config",
        "--no-playlist",
        "--no-progress",
        "--socket-timeout",
        "20",
        "--retries",
        "1",
        "--fragment-retries",
        "1",
        "--sleep-requests",
        str(requests),
        "--sleep-interval",
        str(low),
        "--max-sleep-interval",
        str(high),
    ]
    if shutil.which("deno"):
        args += ["--js-runtimes", "deno"]
    elif shutil.which("node"):
        args += ["--js-runtimes", "node"]
    return args


def _with_tail(message, stderr):
    tail = stderr_tail(stderr)
    return f"{message}; stderr: {tail}" if tail else message


# "login"/"sign in" alone is too broad (matches unrelated text); only these phrases mean auth is required.
_LOGIN_RE = re.compile(r"sign in to confirm|login required", re.IGNORECASE)
_BOT_RE = re.compile(r"confirm you.{1,3}re not a bot", re.IGNORECASE)
# Anchored to real HTTP 429 context, not any standalone "429" (e.g. an ffmpeg "fps= 429" counter).
_RATE_RE = re.compile(r"http error 429|429[:\s]+too many requests|rate.?limit", re.IGNORECASE)
# "\bremoved\b" alone also matched yt-dlp's own "removed temporary file" cleanup message;
# require it to describe the video itself, not an unrelated file operation.
_UNAVAILABLE_RE = re.compile(r"\bprivate\b|\bunavailable\b|\bvideo (?:has been |was )?removed\b", re.IGNORECASE)


def _classify_ytdlp_error(exc):
    stderr = exc.stderr or ""
    detail = stderr.lower()
    if _BOT_RE.search(detail):
        category = "bot_check"
        message = (
            "The source asks to confirm that this is not a bot: too many requests. Wait a few hours and run again."
        )
    elif _RATE_RE.search(detail):
        category = "rate_limit"
        message = "the source's request limit (429); wait and try again"
    elif "ip address is blocked" in detail:
        category = "ip_blocked"
        message = "The source blocked this network's IP for that post; download not completed."
    elif "not available in your country" in detail:
        category = "geo_block"
        message = "Video geographically blocked (geo-block) for this region."
    elif "requested format is not available" in detail:
        category = "format_unavailable"
        message = "The requested format is not available for this source."
    elif "unsupported url" in detail:
        category = "unsupported_url"
        message = "URL not supported by yt-dlp."
    elif _LOGIN_RE.search(detail):
        category = "login_required"
        message = "The source requires an access session. Use the authorized browser as in the platform guide."
    elif "nchallenge" in detail or "n challenge" in detail or "n-challenge" in detail:
        category = "n_challenge"
        message = (
            "YouTube's n-challenge was not solved by this yt-dlp; update it "
            "(python -m pip install -r requirements.txt) and retry."
        )
    elif _UNAVAILABLE_RE.search(detail):
        category = "unavailable"
        message = "Video unavailable, private or removed."
    else:
        category = "unknown"
        message = (
            "yt-dlp could not extract this source; check that it is still available and follow the platform guide."
        )
    refused = category in {"bot_check", "rate_limit", "ip_blocked"}
    error = (SourceRefusedError if refused else ProviderError)(_with_tail(message, stderr))
    # Category returned alongside the error (not attached to it — ProviderError is owned
    # by http.py) so `run()` can log it as `class=` without re-parsing stderr or changing
    # the exception's message/type.
    return error, category


def _extract_warnings(stderr):
    """WARNING lines, with indented continuation lines folded into the warning they wrap."""
    warnings = []
    for raw_line in (stderr or "").splitlines():
        if raw_line.strip().upper().startswith("WARNING"):
            warnings.append(raw_line.strip())
        elif raw_line[:1].isspace() and raw_line.strip() and warnings:
            # An indented line with no "WARNING" prefix of its own is a continuation of
            # the previous warning (yt-dlp wraps long warnings this way), not a new one.
            warnings[-1] = f"{warnings[-1]} {raw_line.strip()}"
    return [redact(w) for w in warnings]


def _log_subprocess(op, started, *, status, exit_code):
    logs.event(
        _log,
        logging.INFO if status == "ok" else logging.WARNING,
        "subprocess",
        tool="yt-dlp",
        op=op,
        ms=round((time.monotonic() - started) * 1000),
        status=status,
        exit=exit_code,
    )


def _kill_tree(proc):
    """End yt-dlp and the ffmpeg it started; a surviving grandchild keeps the pipes open."""
    if os.name == "nt":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            taskkill = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "taskkill.exe"
            subprocess.call(
                [str(taskkill), "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
    else:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        proc.kill()


def _run_tree(cmd, timeout):
    """`subprocess.run(check=True, capture_output=True)` whose timeout also ends grandchildren."""
    windows = os.name == "nt"
    with subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if windows else 0,
        start_new_session=not windows,
    ) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.communicate(timeout=10)
            raise
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, cmd, out, err)
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def run(arguments, timeout=180, *, op=None, tree=False):
    """Run one yt-dlp invocation. `op` is an optional short label (e.g. "search",
    "metadata") used only for the `event=subprocess` log line; omitting it changes
    nothing about how the command runs. `tree=True` is for downloads that start ffmpeg:
    a timeout then ends the whole process tree instead of waiting on its pipes."""
    cmd = command() + arguments
    started = time.monotonic()
    try:
        if tree:
            proc = _run_tree(cmd, timeout)
        else:
            proc = subprocess.run(
                cmd, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
            )
    except subprocess.TimeoutExpired as exc:
        _log_subprocess(op, started, status="error", exit_code=None)
        raise ProviderTimeoutError(f"yt-dlp exceeded {timeout}s; the source may be slow or blocking.") from exc
    except subprocess.CalledProcessError as exc:
        classified, category = _classify_ytdlp_error(exc)
        logs.event(
            _log,
            logging.WARNING,
            "ytdlp_error",
            **{"class": category},
            provider="yt-dlp",
        )
        _log_subprocess(op, started, status="error", exit_code=exc.returncode)
        raise classified from exc
    except FileNotFoundError as exc:
        _log_subprocess(op, started, status="error", exit_code=None)
        name = exc.filename or (cmd[0] if cmd else "yt-dlp")
        raise ProviderError(
            f"{name} not found: run bash scripts/install.sh (or install.ps1) at the skill/plugin root."
        ) from exc
    except PermissionError as exc:
        _log_subprocess(op, started, status="error", exit_code=None)
        name = exc.filename or (cmd[0] if cmd else "yt-dlp")
        raise ProviderError(f"Permission denied running {name}.") from exc
    except (subprocess.SubprocessError, OSError) as exc:
        _log_subprocess(op, started, status="error", exit_code=None)
        raise ProviderError(
            "yt-dlp did not finish: check dependencies, the video's availability and the session the source requires. For Instagram, use the browser → CDN pairs flow described in docs/GUIDE.md."
        ) from exc
    _log_subprocess(op, started, status="ok", exit_code=proc.returncode)
    return proc.stdout, _extract_warnings(proc.stderr)


def search(query, limit):
    raw, warnings = run(["--flat-playlist", "--dump-single-json", f"ytsearch{limit}:{query}"], timeout=60, op="search")
    for w in warnings:
        record_warning("YTDLP_WARNING", w)
    try:
        data = json.loads(raw)
        return [r for r in data.get("entries", []) if isinstance(r, dict)]
    except (ValueError, AttributeError):
        raise ProviderError("yt-dlp returned invalid metadata.") from None


SUBTITLE_LANGS = ("pt", "en")


def _language_from(name):
    """`probe.pt.vtt` → `pt`; `probe.pt-BR.vtt` → `pt-BR`."""
    parts = Path(name).name.split(".")
    return parts[-2] if len(parts) >= 3 else "und"  # noqa: PLR2004 - "name.language.vtt": at least 3 parts (see the example above)


# Ceiling of the language list in the answer: YouTube announces hundreds of automatic
# translations, and dumping all of that drowns the information that matters.
MAX_SUBTITLE_LANGS = 10


def _write_private(path, text):
    """Creates the VTT already 0600 and without overwriting anything: `O_CREAT|O_EXCL`, as in the library.

    Writing and only then calling `chmod` would leave a window of public read, and
    would write through a file (or link) planted with that name.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    with open(  # noqa: PTH123 - wraps an os.open() fd (explicit O_CREAT|O_EXCL flags/mode), no Path equivalent
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
    ) as stream:
        stream.write(text)


def _original_language(data):
    """Prefer declared audio language; multiple dubbed *-orig tracks are ambiguous."""
    from .inspecting import base_language

    automatic = data.get("automatic_captions") or {}
    originals = [
        code
        for code, tracks in automatic.items()
        if str(code).lower().endswith("-orig")
        or any("original" in str((track or {}).get("name") or "").lower() for track in tracks or [])
    ]
    declared = data.get("language")
    if base_language(declared):
        return next((code for code in originals if base_language(code) == base_language(declared)), declared)
    bases = {base_language(code) for code in originals}
    return originals[0] if len(bases) == 1 and None not in bases else None


MAX_SUBTITLE_DOWNLOADS = 3


def select_subtitle_tracks(data, langs):
    """One track per requested language plus the original; bounded unknown fallback."""
    from .inspecting import base_language

    manual = data.get("subtitles") or {}
    automatic = data.get("automatic_captions") or {}
    original = _original_language(data)
    spoken = base_language(original)
    selected = []

    def pick(wanted):
        base = base_language(wanted)
        for kind, available in (("manual", manual), ("automatic", automatic)):
            matches = [code for code, tracks in available.items() if tracks and base_language(code) == base]
            matches.sort(
                key=lambda code: (
                    code != original,
                    not code.lower().endswith("-orig") if kind == "automatic" else False,
                    code.lower().replace("_", "-") != wanted.lower().replace("_", "-"),
                    code != base,
                    code,
                )
            )
            if matches:
                return {"language": matches[0], "kind": kind, "is_original": base == spoken if spoken else None}
        return None

    # Without an explicit query language, the original takes precedence over PT/EN.
    wanted = [*langs, original] if langs else [original] if original else SUBTITLE_LANGS
    for code in wanted:
        if not code:
            continue
        track = pick(code)
        if track and track not in selected:
            selected.append(track)
    if not selected and not spoken:
        for kind, available in (("manual", manual), ("automatic", automatic)):
            codes = sorted(code for code, tracks in available.items() if tracks and code != "live_chat")
            if codes:
                selected.append({"language": codes[0], "kind": kind, "is_original": None})
                break
    return selected[:MAX_SUBTITLE_DOWNLOADS]


def relevant_langs(data, langs):
    """Languages worth listing, and how many the source announces in total.

    Those requested in `langs` plus the original; never the hundreds of automatic translations
    YouTube generates on demand. With none of those, the first of the list serve
    as a sample, so nobody thinks the source has no captions.
    """
    manual = set(data.get("subtitles") or {})
    automatic = set(data.get("automatic_captions") or {})
    every = sorted(manual | automatic)
    from .inspecting import base_language

    listed = []
    for requested in langs:
        listed.extend(code for code in every if base_language(code) == base_language(requested) and code not in listed)
    original = _original_language(data)
    if original in (manual | automatic) and original not in listed:
        listed.append(original)
    if not listed:
        listed = every[:MAX_SUBTITLE_LANGS]
    return listed[:MAX_SUBTITLE_LANGS], len(every)


def source_limitations(data):
    """Item limits yt-dlp actually reports. A missing field stays unknown.

    `age_limit` must be a real int: `bool` is an int subclass, and `True` is not an age.
    """
    if not isinstance(data, dict):
        return []
    found = []
    availability = data.get("availability")
    if isinstance(availability, str) and availability not in ("", "public"):
        found.append(f"availability: {availability}")
    age = data.get("age_limit")
    if type(age) is int and age > 0:
        found.append(f"age_limit: {age}")
    live = data.get("live_status")
    if live in ("is_live", "is_upcoming", "post_live"):
        found.append(f"live_status: {live}")
    return found


def metadata(url):
    """Title, authorship and duration of the page, in a single request and without downloading media.

    It is the minimum C2 needs to list channel and duration, and `probe_remote` would be
    too expensive here: it still writes the captions to disk. Failing is not an error — the
    URL stays registrable —, so the caller receives `{}` and goes on.
    """
    from .providers import resolve

    # Only recognized pages, never an arbitrary URL coming from the chat.
    resolve(url)
    try:
        raw, warnings = run(["--dump-single-json", "--skip-download", "--", url], timeout=60, op="metadata")
    except (ProviderError, OSError) as exc:
        record_warning("YTDLP_WARNING", f"metadata did not come from this page: {exc}")
        return {}
    for w in warnings:
        record_warning("YTDLP_WARNING", w)
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    duration = data.get("duration")
    # TikTok's `uploader_id` already comes as `@handle`; YouTube's is the channel id.
    handle = data.get("uploader_id") or data.get("channel_id")
    return {
        "title": data.get("title") or data.get("fulltitle") or None,
        "creator": data.get("uploader") or data.get("channel") or None,
        "handle": str(handle) if handle else None,
        "creator_url": data.get("uploader_url") or data.get("channel_url") or None,
        "duration_s": float(duration) if isinstance(duration, (int, float)) else None,
        "limitations": source_limitations(data),
    }


def _validate_transport(url, source_url=None):
    from .providers import resolve

    if source_url is None:
        resolve(url)
    else:
        source = resolve(source_url, catalog_file=url)
        if source["provider"] != "ec_audiovisual" or source.get("media_url") != url:
            raise ProviderError("Transport must match the selected public EC media representation.")


def _obtain_subtitles(raw, tracks, url, cache, *, manual=True):
    """Download exact selected tracks from saved metadata and record actual text."""
    from .inspecting import parse_vtt, parse_vtt_language

    subtitles = {}
    subtitle_warnings = []
    with tempfile.TemporaryDirectory(dir=str(cache) if cache else None) as work:
        info = Path(work) / "probe.info.json"
        _write_private(info, raw)
        try:
            _, warnings = run(
                [
                    "--ignore-errors",
                    "--no-simulate",
                    "--skip-download",
                    "--load-info-json",
                    str(info),
                    "--write-subs" if manual else "--no-write-subs",
                    "--write-auto-subs",
                    "--sub-langs",
                    ",".join(re.escape(track["language"]) for track in tracks),
                    "--sub-format",
                    "vtt",
                    "-o",
                    str(Path(work) / "probe.%(ext)s"),
                    "--quiet",
                    "--no-warnings",
                ],
                timeout=60,
            )
        except (ProviderError, OSError) as error:
            # Metadata and any tracks already written remain useful after a failed batch.
            warnings = [f"Subtitle download failed: {redact(str(error))}"]
            subtitle_warnings.extend(warnings)
        for warning in warnings:
            record_warning("YTDLP_WARNING", warning)
        found = {_language_from(path.name): path for path in Path(work).glob("*.vtt")}
        for track in tracks:
            code = track["language"]
            path = found.get(code)
            cues = []
            if path:
                text = path.read_text(encoding="utf-8", errors="replace")
                language = parse_vtt_language(text) if code == "und" else code
                destination = None
                if cache is not None:
                    stem = hashlib.sha256(url.encode()).hexdigest()[:16]
                    destination = cache / f"{stem}-{code}.vtt"
                    logs.event(
                        _log,
                        logging.DEBUG,
                        "cache_reuse",
                        kind="subtitle",
                        status="hit" if destination.exists() else "miss",
                    )
                    _write_private(destination, text)
                cues = parse_vtt(text)
                subtitles[code] = {
                    **track,
                    "language": language or code,
                    "path": str(destination) if destination else None,
                    "cues": cues,
                }
            track["status"] = "obtained" if cues else "empty" if path else "unavailable"
            track["cue_count"] = len(cues)
            if not cues:
                subtitle_warnings.append(f"No subtitle text obtained for {code} ({track['kind']}).")
    return subtitles, subtitle_warnings


def probe_remote(url, langs=None, cache=None, *, source_url=None):  # noqa: C901 - metadata, bounded track fallback and source fields
    """Metadata first, then at most three selected subtitle tracks, without video.

    Reuse the private info JSON via --load-info-json: selection needs the available
    tracks, but must not extract the same video again or request all translations.
    Existing langs tuples remain supported; omission now prefers the original.
    """
    from .inspecting import base_language, normalize_language

    requested = tuple(normalize_language(code) for code in ((langs,) if isinstance(langs, str) else langs or ()))
    _validate_transport(url, source_url)
    cache = Path(cache) if cache is not None else None
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
        cache.chmod(0o700)
    raw, warnings = run(["--dump-single-json", "--skip-download", "--", url], timeout=60)
    for warning in warnings:
        record_warning("YTDLP_WARNING", warning)
    try:
        data = json.loads(raw)
    except ValueError:
        raise ProviderError("yt-dlp returned invalid metadata.") from None
    if not isinstance(data, dict):
        raise ProviderError("yt-dlp returned invalid metadata.")
    tracks = [] if langs is not None and not requested else select_subtitle_tracks(data, requested)
    subtitles, subtitle_warnings = _obtain_subtitles(raw, tracks, url, cache) if tracks else ({}, [])
    # A failed author track may fall back once to the original automatic track.
    # Keep failed acquisition provenance and cap total track attempts at three.
    if len(tracks) < MAX_SUBTITLE_DOWNLOADS and any(
        track["kind"] == "manual" and track["is_original"] is True and not track["cue_count"] for track in tracks
    ):
        automatic = select_subtitle_tracks({**data, "subtitles": {}}, (_original_language(data),))
        fallback = [
            track
            for track in automatic
            if track["is_original"] is True and not subtitles.get(track["language"], {}).get("cues")
        ]
        if fallback:
            fallback = fallback[:1]
            obtained, more = _obtain_subtitles(raw, fallback, url, cache, manual=False)
            subtitles.update(obtained)
            subtitle_warnings.extend(more)
            tracks.extend(fallback)
    subtitle_warnings.extend(
        f"No subtitles advertised for requested language {code}; any fallback is a different or unknown language."
        for code in requested
        if not any(base_language(track["language"]) == base_language(code) for track in tracks)
    )
    original = _original_language(data)
    if original and langs is None and not tracks:
        subtitle_warnings.append(
            f"No subtitles advertised for original language {original}; original text is unavailable."
        )
    if tracks and not original:
        subtitle_warnings.append(
            "Original language is unknown; a fallback subtitle track does not establish the spoken language."
        )
    duration = data.get("duration")
    chapters = []
    for chapter in data.get("chapters") or []:
        if not isinstance(chapter, dict) or chapter.get("start_time") is None:
            continue
        chapters.append(
            {
                "start_s": float(chapter["start_time"]),
                "end_s": float(chapter["end_time"]) if chapter.get("end_time") is not None else None,
                "title": chapter.get("title") or "",
            }
        )
    listed, total = relevant_langs(data, requested or SUBTITLE_LANGS)
    for track in tracks:
        if track["language"] not in listed:
            listed.append(track["language"])
    listed = listed[:MAX_SUBTITLE_LANGS]
    # Which track is the real speech. The others are YouTube's automatic translation, and
    # comparing `--query` with one of them inverted the language warning: an English
    # source with a translated `pt` track answered "captions in PT" for a query in EN.
    return {
        "url": url,
        "title": data.get("title"),
        "original_lang": str(original) if original else None,
        "duration_s": float(duration) if isinstance(duration, (int, float)) else None,
        "chapters": chapters,
        "subtitle_langs": listed,
        # How many tracks the source announces in total; `subtitle_langs` shows only the useful ones.
        "subtitle_langs_total": total,
        "description": data.get("description") or "",
        # Only what the source declares: it serves to warn about 360°/VR before the preview.
        "tags": [str(tag) for tag in (data.get("tags") or []) if tag],
        "subtitles": subtitles,
        "subtitle_tracks": tracks,
        "subtitle_warnings": subtitle_warnings,
        "limitations": source_limitations(data),
    }


def _segment_selection(url, source_url):
    """yt-dlp format selector for one interval of a recognized social page."""
    selection = "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b"
    from urllib.parse import urlsplit

    page = urlsplit(source_url or url)
    if page.hostname == "webtv.un.org":
        from .broadcasts import LOCALES

        locale = page.path.strip("/").split("/")[0]
        if locale not in LOCALES:
            raise ProviderError("Use a supported UN Web TV locale for working media.")
        # Some Kaltura MP4 entries advertise a height but deliver audio only.
        # Prefer its identified video HLS and the requested interpretation track;
        # keep the existing direct-file route when HLS is unavailable.
        selection = f"bv[height<=1080][protocol^=m3u8]+ba[protocol^=m3u8][language={locale}]/" + selection
    elif page.hostname in YOUTUBE_HOSTS:
        # When YouTube's n-challenge fails, its DASH URLs deliver audio only (0 video frames);
        # the HLS formats still carry picture, so try them first.
        selection = "bv*[height<=1080][protocol^=m3u8]+ba[protocol^=m3u8]/b[height<=1080][protocol^=m3u8]/" + selection
    return selection


# A video's announced length is rounded; an interval that ends at its last second
# comes back up to this much shorter.
SEGMENT_END_SLACK_S = 1.0


def download_segment(url, target, start, end, *, source_url=None, tolerant=False):  # noqa: PLR0913 - keyword-only options
    """`tolerant`: a whole-video scan accepts a file shorter than announced."""
    from .media import probe
    from .media import run as media_run

    # Only recognized social pages, never a user-provided command or arbitrary URL.
    _validate_transport(url, source_url)
    selection = _segment_selection(url, source_url)
    if not all(math.isfinite(v) for v in (start, end)) or start < 0 or end <= start:
        raise ProviderError("Invalid range for a social download.")
    target = Path(target)
    if target.exists():
        raise ProviderError("Existing destination; it was not overwritten.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        output = Path(folder) / "source.mp4"
        _, warnings = run(
            [
                "-f",
                selection,
                "--download-sections",
                f"*{start}-{end}",
                "--force-keyframes-at-cuts",
                "--merge-output-format",
                "mp4",
                "--remux-video",
                "mp4",
                "-o",
                str(output),
                "--",
                url,
            ],
            op="segment",
            tree=True,
        )
        for w in warnings:
            record_warning("YTDLP_WARNING", w)
        try:
            info = probe(output)
        except ValueError as exc:
            if "has no video" not in str(exc):
                raise
            raise ProviderError(
                "yt-dlp delivered audio without video for this interval; on YouTube a failed n-challenge "
                "is the usual cause. Update yt-dlp (python -m pip install -r requirements.txt) and retry."
            ) from exc
        wanted = end - start
        margin = max(0.25, 2 / (info["fps"] or 10))
        short_ok = tolerant or wanted - info["duration_s"] <= SEGMENT_END_SLACK_S
        if info["duration_s"] - wanted > margin or (wanted - info["duration_s"] > margin and not short_ok):
            raise ProviderError(
                f"The downloaded section lasts {info['duration_s']:.2f} s, not the requested {wanted:.2f} s."
            )
        media_run(["ffmpeg", "-v", "error", "-i", str(output), "-f", "null", "-"])
        # Exclusive publication also protects a target created while downloading.
        with output.open("rb") as source, target.open("xb") as dest:
            try:
                shutil.copyfileobj(source, dest)
            except BaseException:
                target.unlink(missing_ok=True)
                raise
    return target


def pinned_ytdlp(root=None):
    """The yt-dlp release the repository tested (requirements.txt), or None."""
    root = Path(root) if root is not None else Path(__file__).resolve().parents[2]
    try:
        text = (root / "requirements.txt").read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r"^yt-dlp(?:\[[^\]]*\])?==([0-9.]+)\s*$", text, re.MULTILINE)
    return match.group(1) if match else None


def ytdlp_outdated(installed, pinned):
    """True when the installed release is older than the pin; unparseable versions are not judged."""
    try:
        have = tuple(int(part) for part in str(installed).strip().split("."))
        want = tuple(int(part) for part in str(pinned).strip().split("."))
    except ValueError:
        return False
    return have < want


def installed_ytdlp_version(binary):
    try:
        done = subprocess.run(
            [str(binary), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    version = (done.stdout or "").strip().splitlines()
    return version[0].strip() if done.returncode == 0 and version else None


def doctor():
    binary = local_ytdlp() or shutil.which("yt-dlp")
    version = installed_ytdlp_version(binary) if binary else None
    pinned = pinned_ytdlp()
    return {
        "engine": "yt-dlp",
        "installed": bool(binary),
        "version": version,
        "pinned": pinned,
        "outdated": bool(version and pinned and ytdlp_outdated(version, pinned)),
        "javascript_runtime": "deno" if shutil.which("deno") else "node" if shutil.which("node") else None,
        "youtube_api_key_required": False,
        "instagram": "Browser/Playwright → video+audio configs → scripts/getbrolls/instagram_pairs.py",
        "scope": "Executable availability and the yt-dlp release against the tested pin; not live extraction or the EJS runtime.",
    }
