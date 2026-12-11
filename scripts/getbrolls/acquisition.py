"""Private working sources for review; final clips remain approval-gated."""

import contextlib
import json
import logging
import mimetypes
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import logs
from .ledger import digest
from .media import probe
from .models import id_stem
from .runtime import record_warning

INDEX_NAME = "index.json"

log = logs.get("acquisition")


def _load_index(cache):
    path = cache / INDEX_NAME
    if not path.is_file():
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        record_warning(
            "SOURCE_INDEX_UNREADABLE",
            f"Unreadable source index ({type(error).__name__}); treated as empty.",
        )
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        record_warning(
            "SOURCE_INDEX_UNREADABLE",
            "Corrupted source index (invalid JSON); renamed to .bad and treated as empty.",
        )
        with contextlib.suppress(OSError):
            path.replace(path.with_name(path.name + ".bad"))
        return {}
    return data if isinstance(data, dict) else {}


def _save_index(cache, index):
    """Atomic write via a unique temp file (mkstemp, not a fixed name shared by every writer)."""
    if not isinstance(index, dict):
        raise ValueError("Invalid source index: expected an object {candidate: [entries]}.")
    path = cache / INDEX_NAME
    fd, temp_name = tempfile.mkstemp(dir=str(cache), prefix=".index-", suffix=".tmp")
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(index, ensure_ascii=False))
        temp.chmod(0o600)
        temp.replace(path)
    except OSError:
        temp.unlink(missing_ok=True)
        raise


def _ensure_private_cache_dir(cache):
    """Create/reuse `.getbrolls-sources/` as 0700, same as `social.py`'s cache.

    `mkdir(exist_ok=True)` only applies `mode` to a directory it actually creates;
    an already-existing (looser) directory from before this fix would stay as-is
    without the explicit `chmod` below.
    """
    cache.mkdir(mode=0o700, exist_ok=True)
    cache.chmod(0o700)


def _covers(entry, start, end):
    entry_start = entry.get("start")
    entry_duration = entry.get("duration")
    if entry_start is None or entry_duration is None:
        return False
    try:
        return entry_start <= start and end <= entry_start + entry_duration + 0.05
    except TypeError:
        return False


def _reuse_from_index(cache, candidate_id, start, end):
    """A prior segment for this candidate — any of them, not just the last one — that already
    covers [start, end]; None when nothing qualifies or the file no longer checks out."""
    index = _load_index(cache)
    for entry in index.get(candidate_id, []):
        if not isinstance(entry, dict) or not _covers(entry, start, end):
            continue
        path = Path(entry.get("path") or "")
        if not path.is_file():
            continue
        if digest(path) != entry.get("sha"):
            record_warning(
                "SOURCE_CACHE_STALE",
                f"Source cache for {candidate_id} has a diverging sha; ignored, not reused.",
            )
            logs.event(log, logging.INFO, "source_cache", candidate=candidate_id, result="stale", reason="sha_mismatch")
            continue
        logs.event(log, logging.INFO, "source_cache", candidate=candidate_id, result="hit", reason="covers_range")
        return entry
    logs.event(log, logging.INFO, "source_cache", candidate=candidate_id, result="miss", reason="no_match")
    return None


def direct_media(candidate):
    """Does the source publish the file directly (mp4/jpg) instead of a page for yt-dlp?

    That is the case of the NASA archive and the image libraries: `source_url` is the item's
    page, and sending it to yt-dlp returns "Unsupported URL". Whoever has `media_url` and is not
    a yt-dlp route is read through the file itself.
    """
    method = (candidate.get("acquisition") or {}).get("method")
    return method in ("mapillary", "telethon") or (bool(candidate.get("media_url")) and method != "yt-dlp")


def cache_direct_media(ledger, candidate, refresh=True):  # noqa: C901, PLR0915 - identity/access checks and private typed-media cache transaction
    """Downloads the direct file once into the private cache and returns the local path.

    It only touches the cache: nothing is written to the candidate nor to `brolls/`, so `inspect`
    stays read-only about decision, range and rights.
    """
    from .broadcasts import refresh_working_item, require_access

    if refresh:
        refresh_working_item(ledger, candidate)
    require_access(ledger, candidate)
    cache = ledger.root.parent / ".getbrolls-sources"
    from .catalogs import NAMES

    if candidate.get("provider") in NAMES and candidate.get("acquisition", {}).get("status") != "available":
        raise ValueError("Catalog original is unavailable; cached thumbnails do not establish original access.")
    _ensure_private_cache_dir(cache)
    reused = _reuse_from_index(cache, candidate["id"], 0, 0)
    if reused is not None:
        reused_path = Path(reused["path"])
        logs.event(
            log,
            logging.INFO,
            "source_materialized",
            candidate=candidate["id"],
            bytes=reused_path.stat().st_size if reused_path.is_file() else None,
            ms=0,
            kind="local",
        )
        return reused_path
    url = candidate.get("media_url")
    account_transport = candidate.get("acquisition", {}).get("method") in ("mapillary", "telethon")
    if refresh and not account_transport:
        from .providers import refresh as refresh_candidate

        refreshed = refresh_candidate(candidate) or {}
        if candidate["provider"] == "archive" and refreshed.get("acquisition", {}).get("status") == "unavailable":
            raise ValueError("Selected Archive.org file requires separate access; public acquisition is unavailable.")
        url = refreshed.get("media_url") if candidate["provider"] in NAMES else refreshed.get("media_url") or url
    if not url and not account_transport:
        raise ValueError("The provider's file is no longer available.")
    from .http import download

    started = time.monotonic()
    with tempfile.TemporaryDirectory(dir=cache) as work:
        target = Path(work) / "source.bin"
        if account_transport:
            from .account_catalogs import acquire

            acquire(candidate, target)
        else:
            download(url, target)
        info = probe(target)
        sha = digest(target)
        suffix = ".mp4"
        if (candidate.get("media") or {}).get("kind") == "image":
            from .catalogs import IMAGE

            extension = Path(urlsplit(url or "").path).suffix.lower()
            catalog = candidate.get("catalog") or {}
            representation = next(
                (r for r in catalog.get("representations", []) if r.get("file") == catalog.get("selected_file")), {}
            )
            suffix = (
                extension
                if extension in IMAGE
                else mimetypes.guess_extension(representation.get("mime_type") or "") or ".img"
            )
        final = cache / (id_stem(candidate["id"]) + "-" + sha + suffix)
        if not final.exists():
            target.replace(final)
            final.chmod(0o600)
        elif digest(final) != sha:
            logs.event(
                log,
                logging.WARNING,
                "source_cache",
                candidate=candidate["id"],
                result="stale",
                reason="digest_mismatch",
            )
            raise ValueError("Inconsistent media cache; it was not overwritten.")
    logs.event(
        log,
        logging.INFO,
        "source_materialized",
        candidate=candidate["id"],
        bytes=final.stat().st_size,
        ms=round((time.monotonic() - started) * 1000),
        kind="remote",
    )
    index = _load_index(cache)
    entries = index.setdefault(candidate["id"], [])
    entries[:] = [e for e in entries if e.get("sha") != sha]
    entries.append(
        {
            "path": str(final.resolve()),
            "sha": sha,
            "start": 0,
            "duration": info["duration_s"],
        }
    )
    _save_index(cache, index)
    return final


# Over-cap originals fall back to a provider transcode no taller than this.
TRANSCODE_MAX_HEIGHT = 1080


def download_https_media(fresh, target, *, fallback=None):
    """Download the original; when it is over the cap, the tallest Full-HD-or-smaller transcode."""
    from . import http

    try:
        http.download(fresh["media_url"], target)
    except http.DownloadTooLargeError as too_big:
        rows = [
            row
            for row in (fresh.get("representations") or fallback or [])
            if isinstance(row, dict)
            and row.get("role") == "derivative"
            and str(row.get("mime") or "").startswith("video/")
            and isinstance(row.get("height"), int)
            and row["height"] <= TRANSCODE_MAX_HEIGHT
            and row.get("url")
        ]
        for row in sorted(rows, key=lambda r: r["height"], reverse=True):
            try:
                http.download(row["url"], target)
            except http.DownloadTooLargeError:
                continue
            return row["url"]
        raise http.ProviderError(str(too_big) + " The provider offers no smaller transcode under the cap.") from None
    return fresh["media_url"]


def prepare_source(ledger, candidate, start, end, tolerant=False):  # noqa: C901, PLR0912, PLR0915 - source-readiness states plus explicit provider access refusal
    """Gets the working media ready for [start, end] in source time.

    `tolerant=True` accepts a downloaded file shorter than requested — that is
    the case of the sweep, which asks for the whole video and cannot fail because the source
    delivered a few seconds less than the announced duration. Whoever calls with
    `tolerant` must reread `local_duration_s` before building the grid.
    """
    c = candidate
    from .broadcasts import refresh_working_item, require_access

    refresh_working_item(ledger, c)
    require_access(ledger, c)
    if c["provider"] == "archive" and c.get("acquisition", {}).get("status") == "unavailable":
        raise ValueError("Selected Archive.org file requires separate access; public acquisition is unavailable.")
    remote = c["provider"] != "local"
    if not remote:
        return
    path = c.get("local_path")
    if path and Path(path).is_file():
        if digest(path) != c["local_sha256"]:
            raise ValueError("Working source changed; import it again before reviewing.")
        offset = c.get("local_start_s", 0)
        duration = c.get("local_duration_s")
        if duration is not None and start >= offset and end <= offset + duration + 0.05:
            return
    cache = ledger.root.parent / ".getbrolls-sources"
    _ensure_private_cache_dir(cache)
    reused = _reuse_from_index(cache, c["id"], start, end)
    if reused is not None:
        info = probe(reused["path"])
        c.update(
            local_path=str(Path(reused["path"]).resolve()),
            local_sha256=reused["sha"],
            local_start_s=reused["start"],
            local_duration_s=reused["duration"],
        )
        c["media"].update(width=info["width"], height=info["height"], fps=info["fps"])
        reused_path = Path(reused["path"])
        logs.event(
            log,
            logging.INFO,
            "source_materialized",
            candidate=c["id"],
            bytes=reused_path.stat().st_size if reused_path.is_file() else None,
            ms=0,
            kind="local",
        )
        return
    started = time.monotonic()
    with tempfile.TemporaryDirectory(dir=cache) as work:
        target = Path(work) / "source.mp4"
        if c["acquisition"].get("method") == "yt-dlp":
            from .social import download_segment

            media_url = c.get("media_url") if c["provider"] == "ec_audiovisual" else None
            # Only a scan asks for tolerance; intervals keep the plain call.
            scan = {"tolerant": True} if tolerant else {}
            if media_url:
                download_segment(media_url, target, start, end, source_url=c["source_url"], **scan)
            else:
                download_segment(c["source_url"], target, start, end, **scan)
            offset = start
        elif c["acquisition"].get("method") in ("mapillary", "telethon"):
            from .account_catalogs import acquire

            acquire(c, target)
            offset = 0
        elif c["acquisition"].get("method") == "https":
            from .providers import refresh

            fresh = refresh(c)
            if not fresh.get("media_url"):
                raise ValueError("The provider's file is no longer available.")
            used = download_https_media(fresh, target, fallback=c.get("representations"))
            if used != fresh["media_url"]:
                record_warning(
                    "WORKING_FROM_TRANSCODE",
                    "The original is over the download cap; this preview works on the provider's smaller "
                    "transcode " + used + ". Fetch delivers from the same transcode.",
                )
            offset = 0
        else:
            method = c["acquisition"].get("method")
            raise ValueError(f"This source requires importing the local original (method={method!r}).")
        info = probe(target)
        from .social import SEGMENT_END_SLACK_S

        slack = SEGMENT_END_SLACK_S if c["acquisition"].get("method") == "yt-dlp" else 0.1
        if end - offset > info["duration_s"] + slack and not tolerant:
            raise ValueError("The original does not contain the requested range.")
        sha = digest(target)
        final = cache / (id_stem(c["id"]) + "-" + sha + ".mp4")
        if not final.exists():
            target.replace(final)
            final.chmod(0o600)
        elif digest(final) != sha:
            logs.event(
                log, logging.WARNING, "source_cache", candidate=c["id"], result="stale", reason="digest_mismatch"
            )
            raise ValueError("Inconsistent media cache; it was not overwritten.")
    c.update(
        local_path=str(final.resolve()), local_sha256=sha, local_start_s=offset, local_duration_s=info["duration_s"]
    )
    c["media"].update(width=info["width"], height=info["height"], fps=info["fps"])
    logs.event(
        log,
        logging.INFO,
        "source_materialized",
        candidate=c["id"],
        bytes=final.stat().st_size,
        ms=round((time.monotonic() - started) * 1000),
        kind="remote",
    )
    index = _load_index(cache)
    entries = index.setdefault(c["id"], [])
    entries[:] = [e for e in entries if e.get("sha") != sha]
    entries.append(
        {
            "path": str(final.resolve()),
            "sha": sha,
            "start": offset,
            "duration": info["duration_s"],
        }
    )
    _save_index(cache, index)
