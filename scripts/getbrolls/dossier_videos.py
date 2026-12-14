"""Videos a scenario's dossier cites, per beat, and the research case's topic videos.

Read only. A beat file links each beat's claims to dossier conclusion ids. Each conclusion
section in the dossier snapshot names its evidence: video URLs, `[[material:...]]` references
and clip timecodes. This module follows beat -> conclusions -> videos and returns, per beat,
the cited videos with the timecodes written next to them, plus ready resolve/preview commands.

The research case (named in the dossier header) keeps every video it collected, with
transcripts. They form the topic pool: videos the dossier did not cite for this beat can still
hold usable footage, and `--search` finds time-coded transcript passages in them.

A dossier timecode is a researcher's note, not an inspected interval: confirm it with
`inspect`/`preview` before presenting the footage, like any other candidate.
"""

import json
import os
import re
import shlex
import unicodedata
from pathlib import Path

from .brief import _cli_prefix, brief_path, load_brief

DOSSIER_DIRS = (("сценарий", "досье"), ("досье",), ("dossier",), ("scenario", "dossier"))
CONCLUSION_RE = re.compile(r"^###\s*\[\[(conclusion:[^\]]+)\]\]\s*(.*)$", re.MULTILINE)
SECTION_END_RE = re.compile(r"^#{1,3}\s", re.MULTILINE)
MATERIAL_RE = re.compile(r"\[\[material:([^\]]+)\]\]")
URL_RE = re.compile(r"https?://[^\s<>\"'`»«\]\[)(]+")
CASE_RE = re.compile(r"`(\d{4}-\d{2}-\d{2}-[a-z0-9-]+)`")
TIME = r"(?:\d{1,2}:)?\d{1,2}:\d{2}(?:\.\d+)?"
RANGE_RE = re.compile(rf"(?<![\d:.])({TIME})\s*[–—-]\s*({TIME})(?![\d:])")
MOMENT_RE = re.compile(rf"(?<![\d:.])({TIME})(?![\d:])")
CLIP_HINT_RE = re.compile(r"(клип|clip|для экрана|on screen|короткий вариант)[^.\n]{0,40}$", re.IGNORECASE)
YOUTUBE_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^\s#]*?&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
YT_MATERIAL_RE = re.compile(r"^youtube-([A-Za-z0-9_-]{11})-transcript(?:-[\d-]+)?\.txt$")
PLATFORM_PATTERNS = (
    ("instagram", re.compile(r"instagram\.com/(?:reels?|p|tv)/([A-Za-z0-9_-]+)")),
    ("tiktok", re.compile(r"tiktok\.com/@[^/\s]+/video/(\d+)")),
    ("telegram", re.compile(r"(?<![\w.])t\.me/(?:s/)?([A-Za-z0-9_]+/\d+)")),
    ("x", re.compile(r"(?:x|twitter)\.com/[A-Za-z0-9_]+/status/(\d+)")),
    ("vimeo", re.compile(r"vimeo\.com/(\d+)")),
    ("rutube", re.compile(r"rutube\.ru/video/([0-9a-f]+)")),
)
MEDIA_SUFFIXES = (".mp4", ".webm", ".mov", ".m3u8", ".mkv")
VIDEO_PLATFORMS = ("youtube", "instagram", "tiktok", "vimeo", "rutube", "media")
TRANSCRIPT_LINE_RE = re.compile(r"^\[(\d{1,2}):(\d{2}):(\d{2})\]\s*$")
EXCERPT_CHARS = 420
NOTED_MOMENTS = 12
MIN_TOKEN = 3
MERGE_GAP_S = 20
LINE_SPAN_S = 4
PREVIEW_MAX_S = 10


def _seconds(text):
    parts = [float(p) for p in text.split(":")]
    total = 0.0
    for part in parts:
        total = total * 60 + part
    return round(total, 2)


def _clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def classify_url(url):
    """(platform, key, canonical url) for a video URL, or None for anything else."""
    url = url.rstrip(".,;:!?")
    match = YOUTUBE_RE.search(url)
    if match:
        vid = match.group(1)
        return "youtube", f"youtube:{vid}", f"https://www.youtube.com/watch?v={vid}"
    for platform, pattern in PLATFORM_PATTERNS:
        match = pattern.search(url)
        if match:
            return platform, f"{platform}:{match.group(1)}", url
    if url.lower().split("?")[0].endswith(MEDIA_SUFFIXES):
        return "media", f"media:{url}", url
    return None


def _youtube_start(url):
    match = re.search(r"[?&#]t=(\d+)s?(?:\b|$)", url)
    return float(match.group(1)) if match else None


def find_dossier(path, beats_file):
    """The newest vN.md snapshot from an explicit file/folder or the beat file's episode folder."""
    candidates = []
    if path:
        candidates.append(Path(path).expanduser())
    elif beats_file:
        episode = Path(beats_file).expanduser().resolve().parent
        candidates += [episode.joinpath(*parts) for parts in DOSSIER_DIRS]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
        if candidate.is_dir():
            versions = sorted(
                (int(m.group(1)), f) for f in candidate.glob("v*.md") if (m := re.fullmatch(r"v(\d+)\.md", f.name))
            )
            if versions:
                return versions[-1][1].resolve()
    raise ValueError(
        "No dossier snapshot found. Pass --dossier with the snapshot file (vN.md) or its folder."
        if path or not beats_file
        else f"No dossier snapshot (vN.md) next to {beats_file}; pass --dossier."
    )


def parse_conclusions(text):
    """Map conclusion id -> (title, body) from `### [[conclusion:N]] title` sections."""
    found = {}
    matches = list(CONCLUSION_RE.finditer(text))
    for match in matches:
        start = match.end()
        end_match = SECTION_END_RE.search(text, start)
        body = text[start : end_match.start() if end_match else len(text)]
        found[match.group(1)] = (match.group(2).strip(), body.strip())
    return found


class MaterialIndex:
    """Lookup of research materials (.meta.json) and the researcher's video library."""

    def __init__(self, materials, library):
        self.materials = materials
        self.library = library
        self._meta = {}

    def meta(self, name):
        if self.materials is None:
            return None
        stem = re.sub(r"\.(txt|json|html)$", "", name)
        if stem not in self._meta:
            path = self.materials / f"{stem}.meta.json"
            try:
                self._meta[stem] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
            except (OSError, json.JSONDecodeError):
                self._meta[stem] = None
        return self._meta[stem]

    def library_entry(self, key):
        if self.library is None or not key.startswith("youtube:"):
            return None
        path = self.library / f"youtube-{key.split(':', 1)[1]}" / "video.json"
        try:
            return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        except (OSError, json.JSONDecodeError):
            return None

    def transcript(self, key):
        """Best transcript file for a YouTube key: library copy first, then case materials."""
        if not key.startswith("youtube:"):
            return None
        vid = key.split(":", 1)[1]
        if self.library is not None:
            path = self.library / f"youtube-{vid}" / "transcript.txt"
            if path.is_file():
                return path
        if self.materials is not None:
            files = sorted(self.materials.glob(f"youtube-{vid}-transcript*.txt"), key=lambda f: f.stat().st_size)
            if files:
                return files[-1]
        return None


def _material_video(name, index):
    match = YT_MATERIAL_RE.match(name)
    if match:
        vid = match.group(1)
        return "youtube", f"youtube:{vid}", f"https://www.youtube.com/watch?v={vid}"
    meta = index.meta(name) or {}
    url = meta.get("url")
    if isinstance(url, str):
        classified = classify_url(url)
        if classified and classified[0] in VIDEO_PLATFORMS:
            return classified
    return None


def _mentions(body, index):
    """(offset, (platform, key, url), url start) for each video URL or material reference."""
    mentions = []
    for match in URL_RE.finditer(body):
        classified = classify_url(match.group(0))
        if classified:
            mentions.append((match.start(), classified, _youtube_start(match.group(0))))
    for match in MATERIAL_RE.finditer(body):
        classified = _material_video(match.group(1), index)
        if classified:
            mentions.append((match.start(), classified, None))
    return sorted(mentions, key=lambda m: m[0])


def _ranges(body, owner, videos):
    taken = []
    for match in RANGE_RE.finditer(body):
        start, end = _seconds(match.group(1)), _seconds(match.group(2))
        if end <= start:
            continue
        taken.append((match.start(), match.end()))
        lead = body[max(0, match.start() - 60) : match.start()]
        videos[owner(match.start())]["ranges"].append(
            {
                "start": match.group(1),
                "end": match.group(2),
                "start_s": start,
                "end_s": end,
                "suggested_clip": bool(CLIP_HINT_RE.search(lead)),
                "snippet": _snippet(body, match.start(), match.end()),
            }
        )
    return taken


def _moments(body, owner, videos, taken):
    for match in MOMENT_RE.finditer(body):
        if any(a <= match.start() < b for a, b in taken):
            continue
        entry = videos[owner(match.start())]
        start = _seconds(match.group(1))
        if all(m["start_s"] != start for m in entry["moments"]):
            entry["moments"].append(
                {"start_s": start, "time": match.group(1), "snippet": _snippet(body, match.start(), match.end())}
            )


def conclusion_videos(body, index):
    """Videos mentioned in one conclusion body with the timecodes written after each mention.

    A timecode belongs to the nearest video mentioned before it (or the first one in the body).
    """
    mentions = _mentions(body, index)
    if not mentions:
        return []
    videos = {}
    for _offset, (platform, key, url), start in mentions:
        entry = videos.setdefault(key, {"key": key, "platform": platform, "url": url, "ranges": [], "moments": []})
        if start is not None and all(m["start_s"] != start for m in entry["moments"]):
            entry["moments"].append({"start_s": start, "time": _clock(start), "snippet": "URL start parameter"})

    def owner(offset):
        before = [m for m in mentions if m[0] <= offset]
        return (before[-1] if before else mentions[0])[1][1]

    _moments(body, owner, videos, _ranges(body, owner, videos))
    return list(videos.values())


def _snippet(text, start, end, pad=70):
    piece = text[max(0, start - pad) : min(len(text), end + pad)]
    return re.sub(r"\s+", " ", MATERIAL_RE.sub("", piece)).strip()


def _excerpt(body):
    clean = re.sub(r"\s+", " ", MATERIAL_RE.sub("", body)).strip()
    return clean[:EXCERPT_CHARS] + ("…" if len(clean) > EXCERPT_CHARS else "")


def _research_roots(args, case):
    materials = Path(args.materials).expanduser().resolve() if getattr(args, "materials", None) else None
    root = os.environ.get("GB_RESEARCHER_ROOT")
    if materials is None and root and case:
        guess = Path(root).expanduser() / "cases" / case / "materials"
        materials = guess.resolve() if guess.is_dir() else None
    library = None
    if root and (Path(root).expanduser() / "videos").is_dir():
        library = (Path(root).expanduser() / "videos").resolve()
    elif materials is not None and (materials.parents[2] / "videos").is_dir():
        library = (materials.parents[2] / "videos").resolve()
    if materials is not None and not materials.is_dir():
        raise ValueError(f"--materials is not a folder: {materials}.")
    return materials, library


def _describe(entry, index):
    """Fill title/channel/duration from the library entry or material metadata, never invented."""
    lib = index.library_entry(entry["key"])
    if lib:
        for field in ("title", "channel", "duration", "language", "date"):
            if lib.get(field) is not None:
                entry.setdefault(field, lib[field])
    if entry["key"].startswith("youtube:") and "title" not in entry:
        vid = entry["key"].split(":", 1)[1]
        meta = index.meta(f"youtube-{vid}-transcript.txt") or {}
        for field in ("title", "date", "duration", "language"):
            if meta.get(field) is not None:
                entry.setdefault(field, meta[field])
    return entry


def _read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _material_pool(index, pool):
    for meta_path in sorted(index.materials.glob("*.meta.json")):
        meta = _read_json(meta_path) or {}
        url = meta.get("url")
        classified = classify_url(url) if isinstance(url, str) else None
        if not classified or classified[0] not in VIDEO_PLATFORMS:
            continue
        platform, key, canonical = classified
        entry = pool.setdefault(key, {"key": key, "platform": platform, "url": canonical})
        for field in ("title", "date", "duration", "language"):
            if meta.get(field) is not None:
                entry.setdefault(field, meta[field])


def _library_pool(index, case, pool):
    for video_json in sorted(index.library.glob("*/video.json")):
        lib = _read_json(video_json) or {}
        classified = classify_url(lib.get("url") or "")
        if case not in (lib.get("cases") or {}) or not classified:
            continue
        entry = pool.setdefault(classified[1], {"key": classified[1], "platform": classified[0], "url": classified[2]})
        for field in ("title", "channel", "duration", "language", "date"):
            if lib.get(field) is not None:
                entry[field] = lib[field]
        facts = (lib["cases"][case] or {}).get("facts") or []
        entry["noted_moments"] = [
            {"time": f.get("timecode"), "note": f.get("text")} for f in facts if isinstance(f, dict)
        ][:NOTED_MOMENTS]


def topic_pool(index, case):
    """Every video the case collected: material metadata plus library entries tied to the case."""
    pool = {}
    if index.materials is not None:
        _material_pool(index, pool)
    if index.library is not None and case:
        _library_pool(index, case, pool)
    for entry in pool.values():
        transcript = index.transcript(entry["key"])
        entry["transcript"] = str(transcript) if transcript else None
    return pool


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def _matches(tokens, text):
    """Query words that begin a word of `text`: "nuclear" finds "nucleares", "ister" never finds "Minister"."""
    words = re.findall(r"\w+", _fold(text))
    return {t for t in tokens if any(word.startswith(t) for word in words)}


def _transcript_lines(path):
    """[(seconds, text)] from a `[HH:MM:SS]` transcript; headers above the first stamp are skipped."""
    lines, clock = [], None
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stamp = TRANSCRIPT_LINE_RE.match(raw.strip())
        if stamp:
            h, m, s = (int(g) for g in stamp.groups())
            clock = h * 3600 + m * 60 + s
        elif clock is not None and raw.strip():
            lines.append((clock, raw.strip()))
    return lines


def _transcript_hits(entry, tokens):
    """Time-coded windows of transcript lines that contain query words, merged when close."""
    hits, window = [], []

    def flush():
        if window:
            found = set().union(*(w[2] for w in window))
            hits.append(
                {
                    "key": entry["key"],
                    "url": entry["url"],
                    "title": entry.get("title"),
                    "where": "transcript",
                    "start": _clock(window[0][0]),
                    "end": _clock(window[-1][0] + LINE_SPAN_S),
                    "start_s": window[0][0],
                    "end_s": window[-1][0] + LINE_SPAN_S,
                    "matched": len(found),
                    "text": " ".join(w[1] for w in window)[:300],
                }
            )

    for clock, line in _transcript_lines(Path(entry["transcript"])):
        matched = _matches(tokens, line)
        if not matched:
            continue
        if window and clock - window[-1][0] > MERGE_GAP_S:
            flush()
            window = []
        window.append((clock, line, matched))
    flush()
    return hits


def search_pool(pool, query, limit):
    tokens = [t for t in re.findall(r"\w+", _fold(query)) if len(t) >= MIN_TOKEN]
    if not tokens:
        raise ValueError("--search needs at least one word of three or more letters.")
    hits = []
    for entry in pool.values():
        title_score = len(_matches(tokens, entry.get("title") or ""))
        if title_score:
            hits.append(
                {
                    "key": entry["key"],
                    "url": entry["url"],
                    "title": entry.get("title"),
                    "where": "title",
                    "matched": title_score,
                }
            )
        if entry.get("transcript"):
            hits += _transcript_hits(entry, tokens)
    hits.sort(key=lambda h: (-h["matched"], h["where"] != "title"))
    return [h for h in hits if h["matched"] >= min(2, len(tokens))][:limit] or hits[:limit]


def _commands(project, beat, video):
    prefix = _cli_prefix()
    quoted_project = shlex.quote(str(Path(project).expanduser().resolve()))
    narration = beat.get("narration")
    commands = {
        "resolve": f"{prefix} resolve --project {quoted_project} --url {shlex.quote(video['url'])} --shot {beat['id']}"
    }
    span = next((r for r in video["ranges"] if r["suggested_clip"]), None) or (
        video["ranges"][0] if video["ranges"] else None
    )
    if span:
        end = min(span["end_s"], span["start_s"] + PREVIEW_MAX_S)
        commands["preview"] = (
            f"{prefix} preview --project {quoted_project} --candidate ID "
            f"--start {span['start_s']:g} --end {end:g}"
            + (f" --narration {shlex.quote(narration)}" if narration else "")
        )
    elif narration:
        commands["inspect"] = (
            f"{prefix} inspect --project {quoted_project} --candidate ID --query {shlex.quote(narration[:120])}"
        )
    return commands


def _brief_beats(project):
    try:
        raw = load_brief(project)
    except ValueError:
        return None, None
    beats = [b for b in raw.get("beats") or [] if isinstance(b, dict) and b.get("id")]
    source = (raw.get("source") or {}).get("beats_file")
    return beats, source


def _selected_beats(args, brief_beats, by_id):
    wanted = list(getattr(args, "beat", None) or [])
    if wanted:
        unknown = [w for w in wanted if w not in by_id]
        if unknown:
            raise ValueError(f"Beat id(s) not in the beat file: {', '.join(unknown)}.")
        return wanted
    if brief_beats:
        return [b["id"] for b in brief_beats if b["id"] in by_id]
    return list(by_id)


def _beat_conclusion_ids(beat):
    ids = []
    for claim in beat.get("claims") or []:
        for conclusion in claim.get("conclusions") or []:
            if conclusion not in ids:
                ids.append(conclusion)
    return ids


def _beat_videos(context, beat_id, beat):
    """Cited videos of one beat with their dossier timecodes, evidence and ready commands."""
    conclusions, index, pool, project = context["conclusions"], context["index"], context["pool"], context["project"]
    ids = _beat_conclusion_ids(beat)
    videos, missing, silent = {}, [], []
    for conclusion in ids:
        if conclusion not in conclusions:
            missing.append(conclusion)
            continue
        title, body = conclusions[conclusion]
        found = conclusion_videos(body, index)
        if not found:
            silent.append({"conclusion": conclusion, "title": title})
        for video in found:
            entry = videos.setdefault(
                video["key"], {**video, "ranges": [], "moments": [], "conclusions": [], "evidence": []}
            )
            entry["ranges"] += video["ranges"]
            entry["moments"] += [m for m in video["moments"] if m not in entry["moments"]]
            entry["conclusions"].append(conclusion)
            entry["evidence"].append({"conclusion": conclusion, "title": title, "excerpt": _excerpt(body)})
            context["cited"].setdefault(video["key"], []).append(beat_id)
    for video in videos.values():
        _describe(video, index)
        for field in ("title", "channel", "date", "duration", "language", "transcript"):
            if pool.get(video["key"], {}).get(field) is not None:
                video.setdefault(field, pool[video["key"]][field])
        video["commands"] = _commands(project, {"id": beat_id, "narration": beat.get("text")}, video)
    listed = sorted(videos.values(), key=lambda v: (not any(r["suggested_clip"] for r in v["ranges"]), not v["ranges"]))
    return {
        "id": beat_id,
        "chapter": beat.get("chapter"),
        "conclusions": ids,
        "videos": listed,
        "conclusions_without_video": silent,
        "conclusions_missing_from_dossier": missing,
    }


def dossier_videos(args):
    project = args.project
    brief_beats, brief_source = _brief_beats(project)
    beats_file = getattr(args, "beats", None) or brief_source
    if not beats_file:
        raise ValueError(
            "No beat file: pass --beats with the approved beats.json, or import beats first with import-beats."
        )
    beat_data = json.loads(Path(beats_file).expanduser().read_text(encoding="utf-8"))
    by_id = {b["id"]: b for b in beat_data.get("beats") or [] if isinstance(b, dict) and b.get("id")}
    selected = _selected_beats(args, brief_beats, by_id)
    dossier = find_dossier(getattr(args, "dossier", None), beats_file)
    text = dossier.read_text(encoding="utf-8")
    case_match = CASE_RE.search("\n".join(text.splitlines()[:12]))
    case = case_match.group(1) if case_match else None
    materials, library = _research_roots(args, case)
    index = MaterialIndex(materials, library)
    context = {
        "conclusions": parse_conclusions(text),
        "index": index,
        "pool": topic_pool(index, case),
        "project": project,
        "cited": {},
    }
    pool = context["pool"]
    beats_out = [_beat_videos(context, beat_id, by_id[beat_id]) for beat_id in selected]
    for key, beat_ids in context["cited"].items():
        if key in pool:
            pool[key]["cited_by_beats"] = sorted(set(beat_ids), key=selected.index)
    result = {
        "summary": {
            "line": (
                f"{sum(1 for b in beats_out if b['videos'])} of {len(beats_out)} beat(s) cite dossier videos; "
                f"{sum(len(b['videos']) for b in beats_out)} cited video(s), {len(pool)} topic video(s) in the case."
            ),
            "next": (
                "Open the cited clips first: resolve each, preview the dossier interval and confirm what you see. "
                "Use --search to find moments in the topic videos for beats without a cited clip."
            ),
            "warning": (
                "Dossier timecodes are research notes, not inspected intervals; confirm them visually before use."
            ),
        },
        "dossier": str(dossier),
        "case": case,
        "materials": str(materials) if materials else None,
        "video_library": str(library) if library else None,
        "beats": beats_out,
    }
    if materials is None:
        result["summary"]["topic_pool_unavailable"] = (
            "Topic videos need the research case materials: set GB_RESEARCHER_ROOT or pass --materials."
        )
    limit = max(1, int(getattr(args, "limit", 20) or 20))
    query = getattr(args, "search", None)
    if query:
        result["search"] = {"query": query, "hits": search_pool(pool, query, limit)}
    else:
        ordered = sorted(pool.values(), key=lambda v: str(v.get("date") or ""), reverse=True)
        ordered.sort(key=lambda v: not v.get("cited_by_beats"))
        result["topic_videos"] = {"total": len(pool), "listed": ordered[:limit]}
    if brief_path(project).exists() and brief_beats is None:
        result["summary"]["brief_unreadable"] = "BRIEF.md could not be read; beats came from the beat file."
    return result
