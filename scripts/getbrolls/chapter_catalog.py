"""Everything a chapter could show, found and viewed before its picture plan is written.

The order is: who and what the chapter names, the videos that may show it, one overview per
video, one look by the viewing model, and the exact seconds where a quoted person says the
quoted words. The model only describes what it sees and points at cell numbers; ids, times,
licences and repeats are worked out by code. Nothing here approves or downloads footage.
"""

import json
import re
import subprocess
import tempfile
import urllib.parse
from argparse import Namespace
from pathlib import Path

from . import social, storyboard_sheets
from .beats_import import estimated_seconds
from .brief import load_brief
from .codex_agent import FLAG, INTEGER, TEXT, array, ask, enum, in_parallel, obj, usage_lines, usage_since
from .config import executable_override
from .http import ProviderError
from .ledger import atomic_write
from .runtime import command_lock_wait, project_lock, record_warning

SECTION = "chapter"
CATALOGUE, HASHES, USAGE = "catalogue.json", "hashes.json", "usage.jsonl"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
SHORTEST_S, LONGEST_S = 5, 3 * 3600
SEARCH_RESULTS, FREE_RESULTS = 5, 4
CREATIVE_COMMONS_FILTER = "EgQQATAB"  # YouTube's own results filter: videos under Creative Commons.
FETCH_WORKERS = 6
PICTURES_PER_LOOK = 8
SHOTS_PER_VIDEO = 6
SAME_VIDEO = 0.6
QUOTE = re.compile(r"[«“\"]([^»”\"]{20,})[»”\"]")
SPEAKERS_PER_QUOTE = 3
RECORDING_QUERIES, RECORDING_NOTES_CHARS = 2, 900
TRANSCRIPT_CHARS = 90_000
LONGEST_STATEMENT_S, NAMED_WITHIN_S = 30, 2
KINDS = (
    "person_speaking",
    "person",
    "event",
    "place",
    "object_or_machine",
    "document_or_screen",
    "map_or_animation",
    "studio",
    "other",
)


def folder(project):
    return Path(project).expanduser().resolve() / "brolls" / SECTION


def read(project, name, default):
    path = folder(project) / name
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise ValueError(f"{path} is not valid JSON. Keep the file and restore a good copy.") from None


def update(project, name, default, change):
    """Read, change and write one chapter file under the project lock; other work runs without the lock."""
    with project_lock(project, timeout=command_lock_wait()):
        data = read(project, name, default)
        change(data)
        folder(project).mkdir(parents=True, exist_ok=True)
        atomic_write(folder(project) / name, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    return data


def catalogue(project):
    return read(project, CATALOGUE, {"format": 1, "cast": {}, "videos": {}})


def chapter_beats(project, chapters=None):
    """BRIEF beats of the asked chapters in script order, with their spoken length and words."""
    from .voice_timing import beat_timings

    beats = [b for b in load_brief(project).get("beats") or [] if isinstance(b, dict) and b.get("id")]
    known = list(dict.fromkeys(str(b["chapter"]) for b in beats if b.get("chapter")))
    unknown = [c for c in chapters or [] if c not in known]
    if unknown:
        raise ValueError(f"Unknown chapter(s): {', '.join(unknown)}. Chapters in BRIEF.md: {', '.join(known)}.")
    if not beats:
        raise ValueError("BRIEF.md has no beats: run import-beats first.")
    try:
        voiced = {row["id"]: row for row in beat_timings(project)[1] if row["status"] == "voiced"}
    except (ValueError, OSError):
        voiced = {}
    out = []
    for beat in beats:
        if chapters and beat.get("chapter") not in chapters:
            continue
        text, row = beat.get("narration") or "", voiced.get(beat["id"])
        out.append(
            {
                "id": beat["id"],
                "chapter": beat.get("chapter"),
                "text": text,
                "seconds": round(row["duration_s"] if row else estimated_seconds(text), 1),
                "start_s": row["start_s"] if row else None,
                "words": row["words"] if row else [],
                "conclusions": beat.get("conclusions") or [],
                "queries": beat.get("queries") or [],
            }
        )
    return out


def dossier_conclusions(project):
    """{conclusion id: (title, body)} of the episode's dossier, or {} when the project has none."""
    from .dossier_videos import find_dossier, parse_conclusions

    source = (load_brief(project).get("source") or {}).get("beats_file")
    try:
        return parse_conclusions(find_dossier(None, source).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def publishers(body):
    """The publisher notes of a dossier conclusion, such as "CBS, 18.03.2018", from its cited lines."""
    cited = [line for line in body.splitlines() if "[[material:" in line]
    return "; ".join(dict.fromkeys(note for line in cited for note in re.findall(r"\(([^()]{5,160})\)", line)))


CAST_PROMPT = """You prepare the footage search for one chapter of a documentary. Below are its narration lines and the titles of the research conclusions behind them.
List what real footage could show:
- people: everyone the lines name or clearly mean, with their role at that time.
- places: cities, buildings, sites.
- events: dated events, each with its date.
Give people, places and events by the name used for them internationally, so that a search and a video title can match it.
- searches: up to {searches} YouTube queries, most useful first. One query looks for one visible thing: a person at an event, a place, a machine, a ceremony. Write it in the language in which that footage was most likely uploaded, and add the year when the event has one. Set `official` when an institution (government, army, international body) probably published it itself.
Do not list abstractions such as "deterrence", and never a query for a map, chart or animation.

"""


def find_cast(beats, conclusions, searches, log):
    """People, places, events and queries of the chapter, named once and used by every later step."""
    titles = [conclusions[c][0] for beat in beats for c in beat["conclusions"] if c in conclusions]
    prompt = (
        CAST_PROMPT.replace("{searches}", str(searches))
        + "Narration:\n"
        + "\n".join(f"[{b['id']}] {b['text']}" for b in beats)
        + "\n\nResearch conclusions:\n"
        + "\n".join(f"- {title}" for title in dict.fromkeys(titles))
    )
    schema = obj(
        people=array(obj(name=TEXT, role=TEXT)),
        places=array(TEXT),
        events=array(obj(name=TEXT, date=TEXT)),
        searches=array(obj(query=TEXT, official=FLAG)),
    )
    return ask(prompt, schema, step="cast", log=log)


RECORDING_PROMPT = """A documentary quotes real people. For each numbered line work out how to find on YouTube the very recording in which the person says those words.
- spoken: false when the words come from a written text, such as an article, a post, a treaty or a law.
- speaker: who says it. occasion: where or to whom, and when.
- queries: two YouTube queries for spoken words, the more promising first, otherwise none. Name the speaker, the programme or event and the key words of the statement; add the year. Write one in the speaker's own language and one in English.
Every line gives the quoted words, then the narration they stand in, the research conclusion behind them and its source.

"""


def find_recordings(beats, conclusions, log):
    """For every quoted line: is it spoken, by whom and when, and the queries that should find the recording."""
    lines = quotes(beats)
    if not lines:
        return []
    rows = []
    for number, (ident, words) in enumerate(lines, 1):
        beat = next(b for b in beats if b["id"] == ident)
        behind = [conclusions[c] for c in beat["conclusions"] if c in conclusions]
        known = [beat["text"], *(title for title, _body in behind), *(publishers(body) for _title, body in behind)]
        rows.append(f"{number}. {words}\n   " + " | ".join(note for note in known if note)[:RECORDING_NOTES_CHARS])
    schema = obj(
        lines=array(obj(line=INTEGER, spoken=FLAG, speaker=TEXT, occasion=TEXT, queries=array(TEXT))),
    )
    answer = ask(RECORDING_PROMPT + "\n".join(rows), schema, step="recordings", log=log)
    told = {row["line"]: row for row in answer["lines"]}
    out = []
    for number, (ident, words) in enumerate(lines, 1):
        row = told.get(number) or {"spoken": True, "speaker": "", "occasion": "", "queries": []}
        queries = [q.strip() for q in row["queries"] if q.strip()][:RECORDING_QUERIES] if row["spoken"] else []
        out.append({**row, "beat": ident, "words": words, "queries": queries})
    return out


def cast_text(cast):
    people = ", ".join(f"{p['name']} ({p['role']})" if p["role"] else p["name"] for p in cast.get("people") or [])
    events = "; ".join(f"{e['name']} ({e['date']})" if e["date"] else e["name"] for e in cast.get("events") or [])
    places = ", ".join(cast.get("places") or [])
    return f"People who may appear: {people}.\nPlaces: {places}.\nEvents: {events}."


def youtube_id(url):
    from .dossier_videos import classify_url

    found = classify_url(url)
    return found[1].split(":", 1)[1] if found and found[0] == "youtube" else None


def youtube_hits(query, limit, *, free=False):
    """[(id, title, channel)] of plausible videos for a query; `free` keeps only Creative Commons ones."""
    if free:
        page = {"search_query": query, "sp": CREATIVE_COMMONS_FILTER}
        target = "https://www.youtube.com/results?" + urllib.parse.urlencode(page)
        arguments = ["--flat-playlist", "--playlist-end", str(limit), "--dump-single-json", "--", target]
    else:
        arguments = ["--flat-playlist", "--dump-single-json", f"ytsearch{limit}:{query}"]
    raw, _warnings = social.run(arguments, timeout=60, op="search")
    try:
        rows = json.loads(raw).get("entries") or []
    except (ValueError, AttributeError):
        raise ProviderError("yt-dlp returned invalid search results.") from None
    return [
        (row["id"], row.get("title") or "", row.get("channel") or "")
        for row in rows
        if isinstance(row, dict)
        and VIDEO_ID.fullmatch(str(row.get("id") or ""))
        and SHORTEST_S <= (row.get("duration") or 0) <= LONGEST_S
    ]


def _dossier_sources(project, beats, cast):
    """Videos the dossier cites for these beats, then case videos whose title names someone from the cast."""
    from .dossier_videos import _fold, dossier_videos

    asked = Namespace(project=project, beat=[b["id"] for b in beats], beats=None, dossier=None, limit=100_000)
    try:
        found = dossier_videos(asked)
    except (ValueError, OSError) as exc:
        record_warning("DOSSIER_UNAVAILABLE", str(exc))
        return [], {}
    sources, moments = [], {}
    for beat in found["beats"]:
        for video in beat["videos"]:
            ident = youtube_id(video["url"])
            if ident:
                sources.append((ident, "dossier:" + beat["id"]))
                times = [r["start_s"] for r in video["ranges"]] + [m["start_s"] for m in video["moments"]]
                moments.setdefault(beat["id"], {}).setdefault(ident, []).extend(times)
    names = [p["name"] for p in cast.get("people") or []] + [e["name"] for e in cast.get("events") or []]
    surnames = {word for name in names for word in re.findall(r"\w{5,}", _fold(name))}
    for video in found["topic_videos"]["listed"]:
        ident = youtube_id(video["url"])
        if ident and surnames & set(re.findall(r"\w{5,}", _fold(video.get("title") or ""))):
            sources.append((ident, "dossier-topic"))
    return sources, moments


def find_sources(args, beats, cast, recordings):
    """(ordered {video id: [why it is here]}, dossier moments).

    The order decides what `--limit` cuts off: dossier, given links, recordings of the quoted lines,
    free licences, searches.
    """
    listed, moments = _dossier_sources(args.project, beats, cast)
    for url in args.url or []:
        ident = youtube_id(url)
        if not ident:
            raise ValueError(f"--url takes YouTube links, got: {url}")
        listed.append((ident, "link"))
    subjects = [p["name"] for p in cast.get("people") or []] + [e["name"] for e in cast.get("events") or []]
    official = [s["query"] for s in cast.get("searches") or [] if s["official"]]
    usual = [s["query"] for s in cast.get("searches") or [] if not s["official"]]
    named = dict.fromkeys(subjects + list(cast.get("places") or []))
    jobs = [(query, SEARCH_RESULTS, "quote:" + row["beat"]) for row in recordings for query in row["queries"]]
    jobs += [(name, FREE_RESULTS, "free:" + name) for name in named]
    jobs += [(query, SEARCH_RESULTS, "search:" + query) for query in dict.fromkeys(official + usual)]
    for (_query, _limit, why), hits in in_parallel(
        lambda job: youtube_hits(job[0], job[1], free=job[2].startswith("free:")), jobs, FETCH_WORKERS
    ):
        listed += [(hit[0], why) for hit in hits or []]
    sources = {}
    for ident, why in listed:
        sources.setdefault(ident, []).append(why)
    kept = dict(list(sources.items())[: args.limit])
    if len(sources) > len(kept):
        record_warning("CHAPTER_LIMIT", f"{len(sources) - len(kept)} found video(s) left out by --limit {args.limit}.")
    return kept, moments


def look_up(project, ident):
    """Catalogue row and frame hashes of one video: metadata and the overview picture, no media download."""
    url = "https://www.youtube.com/watch?v=" + ident
    raw, _warnings = social.run(
        ["--dump-single-json", "--skip-download", "--ignore-no-formats-error", "--", url], timeout=90, op="metadata"
    )
    info = json.loads(raw)
    heights = [
        f["height"] for f in info.get("formats") or [] if f.get("vcodec") not in (None, "none") and f.get("height")
    ]
    overview = folder(project) / "overviews" / f"{ident}.jpg"
    sheet = storyboard_sheets.build(info, overview)
    row = {
        "id": ident,
        "url": url,
        "title": info.get("title") or ident,
        "channel": info.get("channel") or info.get("uploader") or "",
        "verified": bool(info.get("channel_is_verified")),
        "date": info.get("upload_date") or "",
        "length_s": info.get("duration"),
        "height": max(heights, default=0),
        "free": "creative commons" in str(info.get("license") or "").lower(),
        "limits": social.source_limitations(info),
        "cells": sheet["cells"],
    }
    return row, {"hashes": sheet["hashes"], "cell_hashes": sheet["cell_hashes"]}


def add_videos(project, sources):
    """Look up the videos the catalogue does not have yet, several at once, and save them."""
    known = catalogue(project)["videos"]
    fresh = [ident for ident in sources if ident not in known]
    found = [(i, r) for i, r in in_parallel(lambda i: look_up(project, i), fresh, FETCH_WORKERS) if r]
    update(project, HASHES, {}, lambda data: data.update({ident: hashes for ident, (_row, hashes) in found}))

    def change(data):
        for ident, (row, _hashes) in found:
            data["videos"].setdefault(ident, {**row, "found_by": []})
        for ident, reasons in sources.items():
            if ident in data["videos"]:
                rows = data["videos"][ident]["found_by"]
                rows += [why for why in reasons if why not in rows]
        mark_repeats(data["videos"], read(project, HASHES, {}))

    data = update(project, CATALOGUE, catalogue(project), change)
    return data, [ident for ident, _row in found], [ident for ident in fresh if ident not in data["videos"]]


def mark_repeats(videos, hashes):
    """`same_as` on every re-upload, pointing at the copy to use: free licence first, then verified, then sharper."""

    def rank(ident):
        video = videos[ident]
        return (video["free"], video["verified"], min(video["height"], 1080), video["length_s"] or 0, ident)

    for video in videos.values():
        video["same_as"] = None
    shares = storyboard_sheets.coverage({i: hashes[i] for i in videos if i in hashes})
    for ident in sorted(videos, key=rank):
        # A copy hides behind a better one that holds nearly all of it; chains end at the best copy.
        better = [b for (a, b), share in shares.items() if a == ident and share >= SAME_VIDEO and rank(b) > rank(a)]
        if better:
            videos[ident]["same_as"] = max(better, key=rank)
    for video in videos.values():
        while video["same_as"] and videos[video["same_as"]]["same_as"]:
            video["same_as"] = videos[video["same_as"]]["same_as"]


VIEW_PROMPT = """You catalogue footage for a documentary archive. Each attached picture is an overview of ONE whole video: evenly spaced frames in order, each with its number in the corner. Judge the pictures in order (picture 1..{count}).
{cast}
For each picture give:
- source: who published it. "official" for a government, army, company or international body showing its own footage; "agency" for a news agency; "broadcaster" for a TV channel or newspaper; "creator" for anyone else.
- logo: the agency or channel whose logo or watermark is visible, or an empty string.
- shots: up to {shots} visually different shots worth cutting out, most useful first. Skip title cards, black frames and near-identical frames. For each shot:
  - cell: the number in the corner of the frame.
  - shows: up to 22 English words, only what the frame shows. Name the person, place or event when the title and the frame together make it clear; add "probably" when you are not certain; never name anyone the frame does not show.
  - kind: one value.
  - text_over: true only when a caption, banner, subtitle or title covers part of the picture. Ignore channel logos and watermarks.
  - sharp: false when the frame is blurred, mid-transition or black.

Titles:
"""
VIEW_SCHEMA = obj(
    pictures=array(
        obj(
            picture=INTEGER,
            source=enum("official", "agency", "broadcaster", "creator"),
            logo=TEXT,
            shots=array(obj(cell=INTEGER, shows=TEXT, kind=enum(*KINDS), text_over=FLAG, sharp=FLAG)),
        )
    )
)


def title_line(number, video):
    return f"Picture {number}: {video['title']} | {video['channel']} | {video['date']}"


def overview_path(project, ident):
    return folder(project) / "overviews" / f"{ident}.jpg"


def view(project, log):
    """Let the viewing model describe every video that nobody has looked at yet, whole."""
    data = catalogue(project)
    videos = data["videos"]
    waiting = [i for i, v in videos.items() if "shots" not in v and not v["same_as"]]
    batches = [waiting[i : i + PICTURES_PER_LOOK] for i in range(0, len(waiting), PICTURES_PER_LOOK)]

    def look(batch):
        prompt = (
            VIEW_PROMPT.replace("{count}", str(len(batch)))
            .replace("{shots}", str(SHOTS_PER_VIDEO))
            .replace("{cast}", cast_text(data["cast"]))
        )
        prompt += "\n".join(title_line(n, videos[ident]) for n, ident in enumerate(batch, 1))
        return ask(prompt, VIEW_SCHEMA, step="view", images=[overview_path(project, i) for i in batch], log=log)

    seen = {}
    for batch, answer in in_parallel(look, batches):
        for picture in (answer or {}).get("pictures") or []:
            if 1 <= picture["picture"] <= len(batch):
                ident = batch[picture["picture"] - 1]
                cells = videos[ident]["cells"]
                shots = [
                    {"t": cells[s["cell"] - 1], **{k: s[k] for k in ("shows", "kind", "text_over", "sharp")}}
                    for s in picture["shots"][:SHOTS_PER_VIDEO]
                    if 1 <= s["cell"] <= len(cells)
                ]
                seen[ident] = {"source": picture["source"], "logo": picture["logo"], "shots": shots}

    def change(fresh):
        for ident, row in seen.items():
            fresh["videos"][ident].update(row)

    update(project, CATALOGUE, data, change)
    return len(seen), len(waiting)


SPEAKER_PROMPT = """A documentary quotes real people. For each quoted line, followed by who said it and when, choose up to {limit} videos in which that very person most likely says those words on camera: the original interview, speech or press conference first, then a news report with the recording. Judge by title, channel and date. Leave the list empty when no video fits. Refer to videos by number.

Quoted lines:
{lines}

Videos:
{videos}
"""
SPEECH_PROMPT = """Below are timed subtitles of one video (second, words in the original language). For each quoted script line find the moments, at most two per line, where a speaker says what the line quotes; the script is a translation, so compare meaning, not words. Give the seconds of the first and the last subtitle line of the whole statement; do not repeat the words. Return nothing for a line that nobody says.
match: "same_quote" for these very words, "same_claim" when the speaker says the same thing in other words, "related" for the same topic only.

Script lines:
{lines}

Subtitles:
{subtitles}
"""


def _transcript(project, video):
    """[(start, end, words)] from subtitles in the spoken language, else from local speech recognition."""
    probed = social.probe_remote(video["url"], None, folder(project) / "subtitles")
    tracks = sorted((probed.get("subtitles") or {}).values(), key=lambda t: t.get("is_original") is not True)
    cues = next((t["cues"] for t in tracks if t.get("cues")), [])
    if cues:
        return [(c["start_s"], c["end_s"], c["text"]) for c in cues]
    return _recognise(video)


def _recognise(video):
    """Speech recognition in the Python that GB_WHISPER_PYTHON names; [] when it is not set up."""
    python = executable_override("GB_WHISPER_PYTHON")
    if not python:
        record_warning(
            "NO_SUBTITLES", f"{video['id']} has no subtitles; set GB_WHISPER_PYTHON to recognise its speech locally."
        )
        return []
    with tempfile.TemporaryDirectory(prefix="gb-speech-") as work:
        social.run(
            ["-f", "ba[abr<=80]/ba/b", "-o", str(Path(work) / "sound.%(ext)s"), "--", video["url"]],
            timeout=600,
            op="audio",
            tree=True,
        )
        sound = next(Path(work).glob("sound.*"), None)
        if sound is None:
            raise ProviderError(f"{video['id']} has no sound to recognise.")
        done = subprocess.run(
            [python, str(Path(__file__).with_name("speech_worker.py")), str(sound)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=1800,
            check=False,
        )
    if done.returncode:
        raise ProviderError(f"Local speech recognition failed for {video['id']}: {done.stderr[-300:]}")
    return [tuple(row) for row in json.loads(done.stdout)]


def quotes(beats):
    """[(beat id, quoted words)] for the lines where the script quotes somebody."""
    return [(b["id"], match.group(1)) for b in beats for match in QUOTE.finditer(b["text"])]


def _said(number, row):
    who = ", ".join(note for note in (row["speaker"], row["occasion"]) if note)
    return f"{number}. {row['words']}" + (f" | {who}" if who else "")


def _speakers(lines, recordings, videos, moments, log):
    """{video id: [quote numbers]}: the dossier's own source first, then the model's choice by title."""
    wanted = {}
    for number, (beat, _words) in enumerate(lines):
        for ident in moments.get(beat, {}):
            if ident in videos:
                wanted.setdefault(videos[ident]["same_as"] or ident, []).append(number)
    order = [i for i, v in videos.items() if not v["same_as"]]
    spoken = [_said(n, row) for n, row in enumerate(recordings, 1) if row["spoken"]]
    if not spoken:
        return {ident: sorted(set(numbers)) for ident, numbers in wanted.items()}
    answer = ask(
        SPEAKER_PROMPT.replace("{limit}", str(SPEAKERS_PER_QUOTE))
        .replace("{lines}", "\n".join(spoken))
        .replace(
            "{videos}",
            "\n".join(
                f"{n}. {videos[i]['title']} | {videos[i]['channel']} | {videos[i]['date']}"
                for n, i in enumerate(order, 1)
            ),
        ),
        obj(choices=array(obj(line=INTEGER, videos=array(INTEGER)))),
        step="speakers",
        log=log,
    )
    for choice in answer["choices"]:
        for pick in choice["videos"][:SPEAKERS_PER_QUOTE]:
            if 1 <= choice["line"] <= len(lines) and 1 <= pick <= len(order):
                wanted.setdefault(order[pick - 1], []).append(choice["line"] - 1)
    return {ident: sorted(set(numbers)) for ident, numbers in wanted.items()}


def find_statement(cues, start, end):
    """(from, to, words) of the whole subtitle lines the model named by their seconds, or None when there are none.

    The model reads the start of every line, so the nearest start is the line it means. One line more
    would put the interviewer's question on screen instead of the answer.
    """
    if not cues or end < start:
        return None
    first, last = (min(range(len(cues)), key=lambda n: abs(cues[n][0] - second)) for second in (start, end))
    inside = cues[first : last + 1]
    if cues[first][0] > start + NAMED_WITHIN_S or cues[last][1] < end - NAMED_WITHIN_S:
        return None
    if cues[first][1] < start - NAMED_WITHIN_S or inside[-1][1] - inside[0][0] > LONGEST_STATEMENT_S:
        return None
    return round(inside[0][0], 2), round(inside[-1][1], 2), " ".join(cue[2] for cue in inside)


def find_speech(project, beats, recordings, moments, log):
    """Find the seconds where the quoted people say the quoted lines, by meaning and in any language.

    Returns the ids of the beats whose words were found.
    """
    lines = [(row["beat"], row["words"]) for row in recordings]
    videos = catalogue(project)["videos"]
    if not lines or not videos:
        return set()
    # Only seconds are asked for: told to copy the words of a broadcast too, the model returns nothing at all.
    schema = obj(
        moments=array(
            obj(
                line=INTEGER,
                start_s={"type": "number"},
                end_s={"type": "number"},
                match=enum("same_quote", "same_claim", "related"),
            )
        )
    )

    def listen(job):
        ident, numbers = job
        cues = _transcript(project, videos[ident])
        rows, found = [f"{start:.0f} {words}" for start, _end, words in cues], []
        while rows:
            part, size = [], 0
            while rows and size < TRANSCRIPT_CHARS:
                size += len(rows[0])
                part.append(rows.pop(0))
            asked = "\n".join(_said(n + 1, recordings[n]) for n in numbers)
            prompt = SPEECH_PROMPT.replace("{lines}", asked)
            answer = ask(prompt.replace("{subtitles}", "\n".join(part)), schema, step="speech", log=log)
            for moment in answer["moments"]:
                span = find_statement(cues, moment["start_s"], moment["end_s"])
                if moment["line"] - 1 in numbers and span and moment["match"] != "related":
                    found.append(
                        {"beat": lines[moment["line"] - 1][0], "from": span[0], "to": span[1]}
                        | {"says": span[2], "match": moment["match"]}
                    )
        return found

    heard = in_parallel(listen, _speakers(lines, recordings, videos, moments, log).items())

    def change(data):
        for (ident, _numbers), found in heard:
            if found is not None:
                old = [
                    s for s in data["videos"][ident].get("speech") or [] if s["beat"] not in {b["id"] for b in beats}
                ]
                data["videos"][ident]["speech"] = old + found

    update(project, CATALOGUE, catalogue(project), change)
    return {s["beat"] for _job, found in heard for s in found or []}


def _merge_cast(old, new):
    merged = {}
    for key in ("people", "places", "events", "searches"):
        rows = (old.get(key) or []) + (new.get(key) or [])
        merged[key] = list({json.dumps(row, sort_keys=True): row for row in rows}.values())
    return merged


def gather_command(args):
    """Find, view and describe the footage a chapter could use, before anything is planned."""
    project = args.project
    beats = chapter_beats(project, args.chapter)
    log = folder(project) / USAGE
    before = usage_lines(log)
    conclusions = dossier_conclusions(project)
    cast = {} if args.quotes else find_cast(beats, conclusions, args.searches, log)
    recordings = find_recordings(beats, conclusions, log)
    update(project, CATALOGUE, catalogue(project), lambda d: d.update(cast=_merge_cast(d["cast"], cast)))
    sources, moments = find_sources(args, beats, cast, recordings)
    _data, added, failed = add_videos(project, sources)
    viewed, waiting = view(project, log)
    located = find_speech(project, beats, recordings, moments, log)
    spoken = list(dict.fromkeys(row["beat"] for row in recordings if row["spoken"]))
    videos = catalogue(project)["videos"]
    repeats = sum(1 for v in videos.values() if v["same_as"])
    free = sum(1 for v in videos.values() if v["free"] and not v["same_as"])
    hours = sum(videos[i]["length_s"] or 0 for i in added) / 3600
    line = (
        f"{len(videos)} video(s) in the catalogue, {len(added)} new ({hours:.1f} h): {repeats} repeat(s) set aside, "
        f"{free} under a free licence, {viewed} of {waiting} viewed now; "
        f"{len(located)} of {len(located | set(spoken))} spoken quote(s) found in speech."
    )
    return {
        "summary": {"line": line, "next": "Plan the pictures with chapter-plan."},
        "catalogue": str(folder(project) / CATALOGUE),
        "beats": len(beats),
        "not_viewable": failed,
        "quotes_not_heard": [
            {name: row[name] for name in ("beat", "speaker", "occasion", "queries")}
            for row in recordings
            if row["spoken"] and row["beat"] not in located
        ],
        "models": usage_since(log, before),
        "shots": sum(len(v.get("shots") or []) for v in videos.values()),
    }
