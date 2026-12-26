"""The footage for the wanted pictures of a chapter: found, viewed and listened to.

Every search serves one place. Each video gets one overview picture and one look, and the
viewing model judges it against the pictures it was found for: the very thing, a stand-in or
neither. For speech, the exact seconds are found where the person says the words. The model only
points at cells and seconds; ids, times, licences and repeats are worked out by code. Nothing
here approves or downloads footage.
"""

import json
import re
import subprocess
import tempfile
import threading
import urllib.parse
from argparse import Namespace
from pathlib import Path

from . import social, storyboard_sheets
from .chapter_script import USAGE, folder, read, update
from .chapter_wanted import QUOTED_KINDS, asked_beats, wanted
from .codex_agent import FLAG, INTEGER, TEXT, array, ask, enum, in_parallel, obj, usage_lines, usage_since
from .config import executable_override
from .http import ProviderError
from .runtime import record_warning

CATALOGUE, HASHES = "catalogue.json", "hashes.json"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
SHORTEST_S, LONGEST_S = 5, 3 * 3600
SEARCH_RESULTS, FREE_RESULTS = 10, 4
PICKS_PER_PLACE, PLACES_PER_PICK = 6, 15
SHORTER_QUERIES = (6, 4, 3)  # Words that are kept when YouTube finds nothing for a longer query.
CREATIVE_COMMONS_FILTER = "EgQQATAB"  # YouTube's own results filter: videos under Creative Commons.
FETCH_WORKERS = 3  # YouTube asks for a sign-in when one computer sends too much at once
PICTURES_PER_LOOK = 8
SHOTS_PER_VIDEO, NEEDS_PER_VIDEO = 6, 4
SAME_VIDEO = 0.6
SPEAKERS_PER_QUOTE = 3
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


def catalogue(project):
    return read(project, CATALOGUE, {"format": 1, "videos": {}})


def wanted_footage(project, beats):
    """The wanted pictures of these beats that a camera must have filmed."""
    asked = {beat["id"] for beat in beats}
    places = [p for p in wanted(project) if p["beat"] in asked]
    missing = asked - {p["beat"] for p in places}
    if missing:
        first = next(beat["id"] for beat in beats if beat["id"] in missing)
        raise ValueError(f"{len(missing)} line(s) have no wanted picture, such as {first}: run chapter-wanted first.")
    return [p for p in places if p["kind"] != "graphics"]


def youtube_id(url):
    from .dossier_videos import classify_url

    found = classify_url(url)
    return found[1].split(":", 1)[1] if found and found[0] == "youtube" else None


def youtube_hits(query, limit, *, free=False):
    """[(id, title, channel, length)] of plausible videos for a query; `free` keeps only Creative Commons ones."""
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
        (row["id"], row.get("title") or "", row.get("channel") or "", row["duration"])
        for row in rows
        if isinstance(row, dict)
        and VIDEO_ID.fullmatch(str(row.get("id") or ""))
        and SHORTEST_S <= (row.get("duration") or 0) <= LONGEST_S
    ]


def _surnames(names):
    from .dossier_videos import _fold

    return {word for name in names for word in re.findall(r"\w{5,}", _fold(name))}


def _dossier_sources(project, beats, places):
    """Videos the dossier cites for these beats, then case videos whose title names somebody who is wanted."""
    from .dossier_videos import dossier_videos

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
    names = _surnames(name for place in places for name in place["names"])
    for video in found["topic_videos"]["listed"]:
        ident = youtube_id(video["url"])
        if ident and names & _surnames([video.get("title") or ""]):
            sources.append((ident, "dossier-topic"))
    return sources, moments


def _hits_for(job):
    """Hits for one job; YouTube returns nothing at all for a long query, so it is shortened until it does."""
    query, _place, free = job
    limit = FREE_RESULTS if free else SEARCH_RESULTS
    words = query.split()
    for kept in dict.fromkeys([len(words), *(n for n in SHORTER_QUERIES if n < len(words))]):
        hits = youtube_hits(" ".join(words[:kept]), limit, free=free)
        if hits or free:
            return hits
    return []


PICK_PROMPT = """You prepare the viewing of footage for a documentary. For each wanted picture there is a list of videos that a search found. Choose up to {limit} videos per picture that most likely contain it or its stand-in, the most promising first. Judge by title, channel and length: the raw recording, an agency or a local channel that was there before a summary or a talk about it. Leave out videos about something else, games, cartoons and compilations of rumours; an empty list is a good answer. Refer to videos by the numbers of their own picture.

"""


def search(project, jobs, log):
    """{video id: [why it is here]} for (query, place, free) jobs: many results, chosen by title before viewing.

    Looking at a video costs far more than reading its title, and the right one is often far down the results.
    Videos already judged for a place are not offered for it again.
    """
    known = catalogue(project)["videos"]
    found, places = {}, {}
    for (_query, place, _free), hits in in_parallel(_hits_for, jobs, FETCH_WORKERS):
        places[place["need"]] = place
        fresh = [h for h in hits or [] if place["need"] not in known.get(h[0], {}).get("judged", [])]
        found.setdefault(place["need"], {}).update({hit[0]: hit for hit in fresh})
    filled = [need for need, hits in found.items() if hits]
    batches = [filled[i : i + PLACES_PER_PICK] for i in range(0, len(filled), PLACES_PER_PICK)]

    def pick(batch):
        prompt = PICK_PROMPT.replace("{limit}", str(PICKS_PER_PLACE))
        for number, need in enumerate(batch, 1):
            prompt += f"Picture {number}: {need_line(places[need])}\n"
            for n, (_ident, title, channel, length) in enumerate(found[need].values(), 1):
                prompt += f"  {n}. {title} | {channel} | {int(length) // 60}:{int(length) % 60:02d}\n"
        schema = obj(pictures=array(obj(picture=INTEGER, videos=array(INTEGER))))
        return {row["picture"]: row["videos"] for row in ask(prompt, schema, step="titles", log=log)["pictures"]}

    sources = {}
    for batch, chosen in in_parallel(pick, batches):
        for number, need in enumerate(batch, 1):
            idents = list(found[need])
            # Without an answer the first results are viewed, as a person would do.
            picks = range(1, PICKS_PER_PLACE + 1) if chosen is None else chosen.get(number, [])
            for n in list(picks)[:PICKS_PER_PLACE]:
                if 1 <= n <= len(idents):
                    sources.setdefault(idents[n - 1], []).append("place:" + need)
    return sources


def find_sources(args, beats, places, log):
    """(ordered {video id: [why it is here]}, dossier moments): dossier and given links, then the searches."""
    listed, moments = _dossier_sources(args.project, beats, places)
    for url in args.url or []:
        ident = youtube_id(url)
        if not ident:
            raise ValueError(f"--url takes YouTube links, got: {url}")
        # A link given for a few lines is judged for their pictures.
        listed += [(ident, "place:" + p["need"]) for p in places] if args.beat else [(ident, "link")]
    # What was searched before stays found; chapter-plan searches again for what is still missing.
    searched = {why for video in catalogue(args.project)["videos"].values() for why in video["found_by"]}
    fresh = [place for place in places if "place:" + place["need"] not in searched]
    jobs = [(query, place, False) for place in fresh for query in place["queries"]]
    jobs += [(p["queries"][0], p, True) for p in fresh if p["queries"] and p["kind"] != "speech"]
    sources = {}
    for ident, why in listed:
        sources.setdefault(ident, []).append(why)
    for ident, reasons in search(args.project, jobs, log).items():
        sources.setdefault(ident, []).extend(reasons)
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


VIEW_PROMPT = """You look for footage for a documentary. Each attached picture is an overview of ONE whole video: evenly spaced frames in order, each with its number in the corner. The band above each picture carries its number, 1..{count}: read it there and give it as "picture". Judge the pictures in order.
NEEDS lists the pictures the documentary wants: what must be seen, what would be wrong although it looks alike, and the stand-in that is accepted when the picture itself cannot be found. TITLES names each video, its channel, the day it was uploaded and the needs it was found for. Recordings are often uploaded long after the event, so only an upload before the event rules a video out.
For each picture give:
- source: who published it. "official" for a government, army, company or international body showing its own footage; "agency" for a news agency; "broadcaster" for a TV channel or newspaper; "creator" for anyone else.
- logo: the agency or channel whose logo or watermark is visible, or an empty string.
- shots: up to {shots} visually different shots worth cutting out, first the ones that serve a need. Skip title cards, black frames and near-identical frames. For each shot:
  - cell: the number in the corner of the frame.
  - shows: up to 22 English words, only what the frame shows. Name the person, place or event when the title and the frame together make it clear; add "probably" when you are not certain; never name anyone the frame does not show.
  - kind: one value.
  - text_over: true only when a caption, banner, subtitle or title covers part of the picture. Ignore channel logos and watermarks.
  - sharp: false when the frame is blurred, mid-transition or black.
  - need: the number of the need this shot serves best, 0 when none.
  - fits: "exact" when the frame, together with the title, shows what the need names: the very person, place, object or event. "stand_in" when it shows the named stand-in. "none" otherwise: the right person or subject in another situation is "none". A picture named after "not" is never exact, nor is a presenter, a slide or a map about the thing. When the title names another event, it is "none".

"""
VIEW_SCHEMA = obj(
    pictures=array(
        obj(
            picture=INTEGER,
            source=enum("official", "agency", "broadcaster", "creator"),
            logo=TEXT,
            shots=array(
                obj(
                    cell=INTEGER,
                    shows=TEXT,
                    kind=enum(*KINDS),
                    text_over=FLAG,
                    sharp=FLAG,
                    need=INTEGER,
                    fits=enum("exact", "stand_in", "none"),
                )
            ),
        )
    )
)


def need_line(place):
    """One wanted picture in words, for a model that looks at videos."""
    speaks = f"{place['speaker']} on camera, {place['occasion']}"
    if place["kind"] == "document":
        speaks = f"{place['speaker']} in those days, to be seen behind the page: {place['occasion']}"
    parts = [speaks if place["speaker"] and place["kind"] in QUOTED_KINDS else place["shows"]]
    parts += ["names: " + ", ".join(place["names"])] if place["names"] else []
    parts += ["not: " + place["not_this"]] if place["not_this"] else []
    parts += ["stand-in: " + place["stand_in"]] if place["stand_in_kind"] == "footage" else []
    return " | ".join(parts)


def _overview_path(project, ident):
    return folder(project) / "overviews" / f"{ident}.jpg"


def _open_needs(videos, places):
    """{video id: [needs]} of the videos to look at: never viewed, or found since for another picture."""
    known, reasons = {p["need"] for p in places}, {}
    for ident, video in videos.items():
        # What a repeat was found for is judged on the copy that stays.
        reasons.setdefault(video["same_as"] or ident, []).extend(video["found_by"])
    out = {}
    for ident, found_by in reasons.items():
        video = videos[ident]
        beats = {why.removeprefix("dossier:") for why in found_by if why.startswith("dossier:")}
        needs = [why.removeprefix("place:") for why in found_by if why.startswith("place:")]
        needs += [p["need"] for p in places if p["beat"] in beats]
        if "shots" not in video:
            title = _surnames([video["title"]])
            needs += [p["need"] for p in places if title & _surnames(p["names"])]
        judged = video.get("judged") or []
        fresh = [need for need in dict.fromkeys(needs) if need in known and need not in judged]
        if fresh or "shots" not in video:
            out[ident] = fresh[:NEEDS_PER_VIDEO]
    return out


def _merge_shots(old, new):
    """Shots of one video by second; a second look adds shots and verdicts, it takes nothing away."""
    shots = {shot["t"]: shot for shot in old}
    for shot in new:
        known = shots.setdefault(shot["t"], shot)
        known["fits"] = {**known.get("fits", {}), **shot["fits"]}
    return list(shots.values())


def _seen_shots(picture, cells, asked, places):
    """Catalogue rows of the shots a model pointed at in one overview; `asked` are its needs by number."""
    shots = []
    for shot in picture["shots"][:SHOTS_PER_VIDEO]:
        if not 1 <= shot["cell"] <= len(cells):
            continue
        fits = {}
        if 1 <= shot["need"] <= len(asked) and shot["fits"] != "none":
            need = asked[shot["need"] - 1]
            place, grade = places[need], shot["fits"]
            if place["kind"] == "speech" and grade == "exact":
                fits = {need: "stand_in"}  # The very occasion; still frames cannot tell what somebody says.
            elif grade == "exact" or place["stand_in_kind"] == "footage":
                fits = {need: grade}
        row = {key: shot[key] for key in ("shows", "kind", "text_over", "sharp")}
        shots.append({"t": cells[shot["cell"] - 1], **row, "fits": fits})
    return shots


def view(project, places, log):
    """Let the viewing model judge every video that has not been seen for the pictures it was found for."""
    videos = catalogue(project)["videos"]
    by_need = {p["need"]: p for p in places}
    waiting = _open_needs(videos, places)
    # Videos found for the same picture are judged side by side.
    order = sorted(waiting, key=lambda ident: waiting[ident][:1])
    batches = [order[i : i + PICTURES_PER_LOOK] for i in range(0, len(order), PICTURES_PER_LOOK)]
    saving = threading.Lock()

    def look(batch):
        """Ask about one batch and save the answer at once: an interrupted run keeps what it paid for."""
        asked = list(dict.fromkeys(need for ident in batch for need in waiting[ident]))
        prompt = VIEW_PROMPT.replace("{count}", str(len(batch))).replace("{shots}", str(SHOTS_PER_VIDEO))
        prompt += (
            "NEEDS\n"
            + "\n".join(f"{n}. {need_line(by_need[need])}" for n, need in enumerate(asked, 1))
            + "\n\nTITLES\n"
        )
        for n, ident in enumerate(batch, 1):
            video, numbers = videos[ident], [asked.index(need) + 1 for need in waiting[ident]]
            needs = "needs " + ", ".join(map(str, numbers)) if numbers else "no need yet"
            prompt += f"Picture {n}: {video['title']} | {video['channel']} | {video['date']} | {needs}\n"
        images = [_overview_path(project, ident) for ident in batch]
        with tempfile.TemporaryDirectory(prefix="gb-view-") as work:
            labelled = storyboard_sheets.label_pictures(images, work)
            answer = ask(prompt, VIEW_SCHEMA, step="view", images=labelled, log=log)
        seen = {}
        for picture in answer["pictures"]:
            if 1 <= picture["picture"] <= len(batch):
                ident = batch[picture["picture"] - 1]
                shots = _seen_shots(picture, videos[ident]["cells"], asked, by_need)
                seen[ident] = {"source": picture["source"], "logo": picture["logo"], "shots": shots}

        def change(fresh):
            for ident, row in seen.items():
                video = fresh["videos"][ident]
                row["shots"] = _merge_shots(video.get("shots") or [], row["shots"])
                video.update(row, judged=[*(video.get("judged") or []), *waiting[ident]])

        with saving:
            update(project, CATALOGUE, {}, change)
        return len(seen)

    return sum(count or 0 for _batch, count in in_parallel(look, batches)), len(waiting)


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


def _said(number, place):
    who = ", ".join(note for note in (place["speaker"], place["occasion"]) if note)
    return f"{number}. {place['line']}" + (f" | {who}" if who else "")


def _speakers(places, videos, moments, log):
    """{video id: [speech numbers]}: the dossier's own source first, then the model's choice by title."""
    chosen = {}
    for number, place in enumerate(places):
        for ident in moments.get(place["beat"], {}):
            if ident in videos:
                chosen.setdefault(videos[ident]["same_as"] or ident, []).append(number)
    order = [i for i, v in videos.items() if not v["same_as"]]
    answer = ask(
        SPEAKER_PROMPT.replace("{limit}", str(SPEAKERS_PER_QUOTE))
        .replace("{lines}", "\n".join(_said(n, place) for n, place in enumerate(places, 1)))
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
            if 1 <= choice["line"] <= len(places) and 1 <= pick <= len(order):
                chosen.setdefault(order[pick - 1], []).append(choice["line"] - 1)
    return {
        ident: fresh
        for ident, numbers in chosen.items()
        if (fresh := [n for n in sorted(set(numbers)) if places[n]["need"] not in (videos[ident].get("heard") or [])])
    }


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


def heard(videos):
    """Needs for speech whose words were found in some video."""
    return {said["need"] for video in videos.values() for said in video.get("speech") or []}


def find_speech(project, places, moments, log):
    """Find the seconds where the wanted people say the words of the line, by meaning and in any language."""
    places, videos = [p for p in places if p["kind"] == "speech"], catalogue(project)["videos"]
    if not places or not videos:
        return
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
            prompt = SPEECH_PROMPT.replace("{lines}", "\n".join(_said(n + 1, places[n]) for n in numbers))
            answer = ask(prompt.replace("{subtitles}", "\n".join(part)), schema, step="speech", log=log)
            for moment in answer["moments"]:
                span = find_statement(cues, moment["start_s"], moment["end_s"])
                if moment["line"] - 1 in numbers and span and moment["match"] != "related":
                    row = {"need": places[moment["line"] - 1]["need"], "from": span[0], "to": span[1]}
                    found.append({**row, "says": span[2], "match": moment["match"]})
        return found

    listened = in_parallel(listen, _speakers(places, videos, moments, log).items())

    def change(data):
        for (ident, numbers), found in listened:
            if found is not None:
                video = data["videos"][ident]
                video["speech"] = [*(video.get("speech") or []), *found]
                video["heard"] = [*(video.get("heard") or []), *(places[n]["need"] for n in numbers)]

    update(project, CATALOGUE, catalogue(project), change)


def judged_exact(videos, places):
    """Needs that some viewed video answers with the very picture."""
    seen = {
        need
        for video in videos.values()
        for shot in video.get("shots") or []
        for need, fits in (shot.get("fits") or {}).items()
        if fits == "exact"
    }
    return (seen | heard(videos)) & {p["need"] for p in places}


def gather_command(args):
    """Search, view and listen for every wanted picture of the asked lines."""
    project, beats = args.project, asked_beats(args)
    places = wanted_footage(project, beats)
    log = folder(project) / USAGE
    before = usage_lines(log)
    sources, moments = find_sources(args, beats, places, log)
    _data, added, failed = add_videos(project, sources)
    viewed, waiting = view(project, places, log)
    find_speech(project, places, moments, log)
    videos = catalogue(project)["videos"]
    repeats = sum(1 for v in videos.values() if v["same_as"])
    free = sum(1 for v in videos.values() if v["free"] and not v["same_as"])
    hours = sum(videos[i]["length_s"] or 0 for i in added) / 3600
    found, spoken = judged_exact(videos, places), [p for p in places if p["kind"] == "speech"]
    line = (
        f"{len(videos)} video(s) in the catalogue, {len(added)} new ({hours:.1f} h): {repeats} repeat(s) set aside, "
        f"{free} under a free licence, {viewed} of {waiting} viewed now; {len(found)} of {len(places)} wanted "
        f"picture(s) seen, {sum(p['need'] in found for p in spoken)} of {len(spoken)} of them speech."
    )
    return {
        "summary": {"line": line, "next": "Choose among them with chapter-plan."},
        "catalogue": str(folder(project) / CATALOGUE),
        "not_viewable": failed,
        "speech_not_heard": [
            {"place": p["id"], **{name: p[name] for name in ("speaker", "occasion", "queries")}}
            for p in spoken
            if p["need"] not in found
        ],
        "models": usage_since(log, before),
        "shots": sum(len(v.get("shots") or []) for v in videos.values()),
    }
