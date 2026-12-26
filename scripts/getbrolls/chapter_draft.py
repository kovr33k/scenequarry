"""A small draft of a chapter: the voice with the pictures chosen so far, checked before the real edit.

Code finds what needs no eyes: places without a picture, the same footage twice, shots that are
too long or shorter than their line. Then a model watches the draft with its sound and names the
places where picture and words do not belong together. The draft is a throwaway file for the
person; it approves nothing.
"""

import json
import re
import subprocess
import tempfile
from itertools import pairwise
from pathlib import Path

from . import storyboard_sheets
from .chapter_fragments import belongs
from .chapter_plan import plan, screen_times
from .chapter_script import USAGE, folder
from .chapter_wanted import LONGEST_PLACE_S, SPEAKERS_IN_A_ROW, quoted
from .codex_agent import INTEGER, TEXT, array, ask, enum, in_parallel, obj, record, usage_lines, usage_since
from .graphics_agent import look
from .ledger import Ledger, atomic_write
from .media import run
from .models import now
from .runtime import record_warning
from .visuals_export import _clip_source

SIZE, FPS = (640, 360), 25
ENCODERS = 4
# One colour description for all pieces: where it changes, players and filters start the film anew.
COLOUR = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
SHORT_S = 0.5
NOT_AT_SOURCE = "quotation not shown at its source yet: run chapter-quotes"
# Given nine minutes at once, a model does not finish within its ten. The same five minutes cost it
# a third less of its limit in stretches of 75 seconds than of 150, for as many remarks.
WATCH_PART_S, WATCHERS = 75, 3
FRAMES_PER_SHEET = 24
SHEET_COLUMNS = 6


def _chosen(ledger, place):
    """The option the person picked for a place, else the best checked one."""
    options = [c for c in ledger.data["items"] if belongs(c, place) and c["state"] != "rejected"]
    options.sort(
        key=lambda c: (
            not (c.get("review") or {}).get("primary"),
            c["approval"]["status"] != "approved",
            c.get("place_rank") or 0,
        )
    )
    return options[0] if options else None


def _scene(ledger, place):
    """The finished scene of a place, or None. `sound` tells that it brings the voice of a recording or effects."""
    data = ledger.data.get("graphics") or {}
    occurrence = (data.get("occurrences") or {}).get(place.get("graphic")) or {}
    version = (data.get("versions") or {}).get(occurrence.get("current_version")) or {}
    artifact = version.get("artifact") if version.get("status") == "complete" else None
    if not artifact or not (ledger.root / artifact["path"]).is_file():
        return None
    start = place.get("graphic_from_s") or 0.0
    found = {"file": ledger.root / artifact["path"], "from_s": start, "length_s": artifact["duration_s"] - start}
    return {**found, "candidate": None, "sound": bool((version.get("props") or {}).get("sound_cues"))}


def picture(ledger, place):
    """{file, from_s, length_s, candidate, sound} of what is on screen in a place, or None."""
    if place["kind"] == "graphics" or quoted(place):
        scene = _scene(ledger, place)
        if scene or place["kind"] == "graphics":
            return scene
    c = _chosen(ledger, place)
    source = _clip_source(ledger.root, c) if c else None
    if not source:
        return None
    path, start, length_ms, _ready = source
    return {"file": path, "from_s": start, "length_s": length_ms / 1000, "candidate": c, "sound": False}


def _of_one_place(place, shown):
    """Problems of one place on its own, in words for the person."""
    if not shown:
        missing = {"graphics": "graphic not made yet", "gap": "no footage found", "document": NOT_AT_SOURCE}
        return [missing.get(place["kind"], "no checked fragment")]
    found = ["stand-in, not the wanted picture"] if place["grade"] == "stand_in" else []
    found += [NOT_AT_SOURCE] if quoted(place) and shown["candidate"] else []
    if shown["length_s"] < place["seconds"] - SHORT_S:
        found.append(f"picture is {place['seconds'] - shown['length_s']:.1f} s shorter than its line")
    if shown["candidate"]:
        seen, shot = shown["candidate"].get("check") or {}, (place["shots"] or [{}])[0]
        if place["seconds"] > LONGEST_PLACE_S and "to" not in shot:
            found.append(f"one shot stays on screen for {place['seconds']:.1f} s")
        if seen.get("fits") == "weak":
            found.append("footage is only related to its line")
        if seen.get("filmed") is False:
            found.append("computer animation instead of real footage")
    return found


def check(places, pictures):
    """[(place id, problem)] that code can see without looking at the pictures."""
    found, used, speaking = [], [], 0
    for place, shown in zip(places, pictures, strict=True):
        found += [(place["id"], problem) for problem in _of_one_place(place, shown)]
        c = shown and shown["candidate"]
        speaks = shown and place["kind"] == "footage" and (place["shots"] or [{}])[0].get("kind") == "person_speaking"
        speaking = speaking + 1 if speaks else 0
        if speaking > SPEAKERS_IN_A_ROW:
            found.append((place["id"], f"speaking person number {speaking} in a row"))
        if c:
            start, end = c["segment"]["start_s"], c["segment"]["end_s"]
            for other, source, a, b in used:
                if source == c["source_id"] and start < b and a < end:
                    found.append((place["id"], f"same footage as {other}"))
            used.append((place["id"], c["source_id"], start, end))
    return found


def _lengths(places, beats):
    """Seconds each place stays on screen; the last one of a beat also covers the pause before the next beat."""
    out = []
    for n, (place, (_start, seconds)) in enumerate(zip(places, screen_times(places), strict=True)):
        beat = beats[place["beat"]]
        last = n + 1 == len(places) or places[n + 1]["beat"] != place["beat"]
        out.append(round(seconds + (beat["pause_s"] if last else 0.0), 3))
    return out


def _voice(project):
    """{beat id: {take, pause_s}}; beats without a usable recording are silent in the draft."""
    from .voice_timing import _read_voice, beat_timings

    try:
        path, rows = beat_timings(project)
        pauses = {row.get("id"): row.get("pause_after_s") or 0.0 for row in _read_voice(path)["beats"]}
    except (ValueError, OSError):
        return {}
    episode = path.parent.parent.resolve()
    voiced = {}
    for row in rows:
        take = (episode / row["take"]).resolve() if row["status"] == "voiced" and row.get("take") else None
        if take and take.is_file() and episode in take.parents:
            voiced[row["id"]] = {"take": take, "pause_s": pauses.get(row["id"], 0.0)}
    return voiced


def _encode_picture(target, shown, seconds):
    """One place as a silent clip of exactly its length; a short source holds its last frame."""
    width, height = SIZE
    fit = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease:out_range=tv:out_color_matrix=bt709,"
        f"pad={width}:{height}:-1:-1,setsar=1,fps={FPS},{COLOUR}"
    )
    if shown:
        source = ["-ss", str(round(shown["from_s"], 3)), "-i", str(shown["file"])]
        look = f"{fit},tpad=stop_mode=clone:stop_duration={seconds}"
    else:
        source, look = ["-f", "lavfi", "-i", f"color=0x40202a:s={width}x{height}:r={FPS}"], COLOUR
    how = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p"]
    frames = str(max(1, round(seconds * FPS)))
    run(["ffmpeg", "-v", "error", "-y", *source, "-vf", look, "-frames:v", frames, *how, str(target)], op="draft")


def _encode_voice(target, take, seconds, scenes):
    """The voice of one beat, with the sound of its scenes under it. `scenes` is [(file, second in the beat, length)]."""
    source = ["-i", str(take)] if take else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono"]
    graph = ["[0:a]aresample=48000,aformat=channel_layouts=mono[v0]"]
    for n, (path, at, length) in enumerate(scenes, 1):
        source += ["-t", str(length), "-i", str(path)]
        graph.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=mono,adelay={round(at * 1000)}[v{n}]")
    inputs = "".join(f"[v{n}]" for n in range(len(scenes) + 1))
    graph.append(f"{inputs}amix=inputs={len(scenes) + 1}:normalize=0,apad[out]")
    how = ["-filter_complex", ";".join(graph), "-map", "[out]", "-t", str(seconds), "-c:a", "pcm_s16le"]
    run(["ffmpeg", "-v", "error", "-y", *source, *how, str(target)], op="draft")


def _join(work, name, files):
    listing = work / f"{name}.txt"
    listing.write_text("".join(f"file '{path.name}'\n" for path in files), encoding="utf-8")
    return ["-f", "concat", "-safe", "0", "-i", str(listing)]


def build(target, places, pictures, beats):
    """Write the draft; picture and voice of every beat have the same length, so nothing drifts."""
    seconds = _lengths(places, beats)
    # Whole frames, counted from the start, keep a long chapter in step with its voice.
    edges, position = [0], 0.0
    for length in seconds:
        position += length
        edges.append(round(position * FPS))
    exact = [(b - a) / FPS for a, b in pairwise(edges)]
    with tempfile.TemporaryDirectory(prefix="gb-draft-") as folder_:
        work = Path(folder_)
        clips = [(work / f"{n:04}.mp4", shown, exact[n]) for n, shown in enumerate(pictures)]
        voices = []
        for beat in dict.fromkeys(place["beat"] for place in places):
            length, scenes = 0.0, []
            for s, place, shown in zip(exact, places, pictures, strict=True):
                if place["beat"] == beat:
                    if shown and shown.get("sound"):
                        scenes.append((shown["file"], length, s))
                    length += s
            voices.append((work / f"voice-{len(voices):04}.wav", beats[beat].get("take"), round(length, 3), scenes))
        done = in_parallel(lambda job: _encode_picture(*job) or True, clips, ENCODERS)
        done += in_parallel(lambda job: _encode_voice(*job) or True, voices, ENCODERS)
        if not all(result for _job, result in done):
            raise ValueError("The draft could not be built: some pieces failed, see the warnings.")
        inputs = [*_join(work, "video", [c[0] for c in clips]), *_join(work, "voice", [v[0] for v in voices])]
        how = ["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart"]
        part = target.with_suffix(".part.mp4")
        run(["ffmpeg", "-v", "error", "-y", *inputs, *how, str(part)], op="draft")
        part.replace(target)
    return exact


PROBLEMS = {
    "wrong_subject": "the picture shows something other than what the words are about, or could make viewers believe a false thing",
    "clash": "it fits the subject but works against the words",
    "monotony": "several pictures in a row look the same",
    "quality": "it is unreadable, blurred, covered by another programme's text, or a computer animation posing as footage",
    "cut": "a flash of another shot, a black moment or a cut in the middle of a movement",
}
TASK = """You review the draft of a documentary chapter before editing. Judge the film the way a demanding viewer would. Report only real problems, at most {limit}, the worst first. For each one give the number of the place, one kind of problem and why: up to 20 words, naming what is seen and what is said.
Kinds: {kinds}.
Places marked [empty] have no picture yet; do not report them. Say nothing about what is fine.
"""
WATCH_PROMPT = """{task}
Watch draft.mp4 in this directory with your file viewing tool, with its sound. lines.txt lists the places of the film: number, seconds from and to, and the words spoken there. Do not run commands and do not change files.
Answer with JSON only: {"watched": true or false, "problems": [{"place": number, "problem": kind, "why": text}]}. Set watched to false when you could not see the pictures."""
FRAMES_PROMPT = """{task}
The attached pictures show the film as one frame per place, in order, each with the number of its place in the corner; numbering starts again at 1 on every picture. Give the picture and the number.

LINES
"""
FRAMES_SCHEMA = obj(
    problems=array(obj(picture=INTEGER, place=INTEGER, problem=enum(*PROBLEMS), why=TEXT)),
)


def _prompt(text, film):
    kinds = "; ".join(f'"{name}" when {what}' for name, what in PROBLEMS.items())
    task = TASK.replace("{limit}", str(max(5, len(film) // 4))).replace("{kinds}", kinds)
    return text.replace("{task}", task)


def watch(draft, film, model, log):
    """[(place id, problem, why)] from a model that watches this stretch of the draft, with its sound.

    `film` is [(place, its picture or None, start, length)] in order, without holes.
    """
    row = {"at": now(), "step": "watch", "model": model, "effort": "high", "images": 0, "ok": False}
    try:
        with tempfile.TemporaryDirectory(prefix="gb-watch-") as folder_:
            work = Path(folder_)
            first = film[0][2]
            stretch = ["-ss", str(round(first, 3)), "-i", str(draft), "-t", str(round(_end(film) - first, 3))]
            how = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-c:a", "aac", "-b:a", "96k"]
            run(["ffmpeg", "-v", "error", "-y", *stretch, *how, str(work / "draft.mp4")], op="draft")
            lines = [
                f"{n}. {start - first:.1f}-{start - first + length:.1f}{'' if shown else ' [empty]'}: {place['line']}"
                for n, (place, shown, start, length) in enumerate(film, 1)
            ]
            (work / "lines.txt").write_text("\n".join(lines), encoding="utf-8")
            text, usage = look(work, _prompt(WATCH_PROMPT, film), model)
        row.update(input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))
        row["cached_input_tokens"] = usage.get("cache_read_tokens")
        answer = json.loads(text[text.index("{") : text.rindex("}") + 1])
        if answer.get("watched") is not True:
            raise ValueError(f"{model} could not watch the draft.")
        row["ok"] = True
        # A place without a picture is already listed by code.
        filled = {str(n): place["id"] for n, (place, shown, _start, _length) in enumerate(film, 1) if shown}
        return [
            (filled[str(p["place"])], p["problem"], str(p.get("why") or ""))
            for p in answer.get("problems") or []
            if p.get("problem") in PROBLEMS and str(p.get("place")) in filled
        ]
    finally:
        record(log, row)


def watch_frames(draft, film, log):
    """The same from one frame per place, for a computer without a model that can watch video."""
    with tempfile.TemporaryDirectory(prefix="gb-watch-") as folder_:
        sheets, lines = [], []
        for first in range(0, len(film), FRAMES_PER_SHEET):
            part = film[first : first + FRAMES_PER_SHEET]
            middles = [int((start + length / 2) * FPS) for _place, _shown, start, length in part]
            wanted = "+".join(f"eq(n\\,{frame})" for frame in middles)
            sheet = Path(folder_) / f"{len(sheets):02}.jpg"
            frames = f"select='{wanted}',scale=320:-2,setsar=1,format=yuv420p"
            storyboard_sheets.tile([draft], [frames], sheet, len(part), columns=SHEET_COLUMNS)
            sheets.append(sheet)
            for number, (place, shown, _start, _length) in enumerate(part, 1):
                lines.append(f"picture {len(sheets)}, {number}{'' if shown else ' [empty]'}: {place['line']}")
        prompt = _prompt(FRAMES_PROMPT, film) + "\n".join(lines)
        answer = ask(prompt, FRAMES_SCHEMA, step="watch", images=sheets, log=log)
    out = []
    for row in answer["problems"]:
        n = (row["picture"] - 1) * FRAMES_PER_SHEET + row["place"] - 1
        if row["place"] >= 1 and 0 <= n < len(film) and film[n][1]:
            out.append((film[n][0]["id"], row["problem"], row["why"]))
    return out


def _end(film):
    _place, _shown, start, length = film[-1]
    return start + length


def _parts(film):
    """The film in stretches short enough to be watched at once; those without any picture are left out."""
    parts = []
    for row in film:
        if not parts or _end([row]) - parts[-1][0][2] > WATCH_PART_S:
            parts.append([])
        parts[-1].append(row)
    return [part for part in parts if any(shown for _place, shown, _start, _length in part)]


def _seen(draft, film, model, log):
    """The watching model's problems, or those found on still frames where it could not watch."""

    def one(part):
        try:
            return watch(draft, part, model, log)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            record_warning("DRAFT_NOT_WATCHED", f"{exc} The still frames were checked instead.")
            return watch_frames(draft, part, log)

    return [problem for _part, found in in_parallel(one, _parts(film), WATCHERS) for problem in found or []]


def draft_command(args):
    """Build one draft per asked chapter and list what is wrong with it."""
    project = args.project
    asked = [p for p in plan(project)["places"] if not args.chapter or p["chapter"] in args.chapter]
    if not asked:
        raise ValueError("There is no picture plan for this: run chapter-plan first.")
    ledger, voice = Ledger(project, recover=False), _voice(project)
    log = folder(project) / USAGE
    before = usage_lines(log)
    out, chapters = folder(project) / "drafts", []
    out.mkdir(parents=True, exist_ok=True)
    for number, chapter in enumerate(dict.fromkeys(place["chapter"] for place in asked), 1):
        places = [place for place in asked if place["chapter"] == chapter]
        beats = {p["beat"]: {"pause_s": 0.4, **voice.get(p["beat"], {})} for p in places}
        pictures = [picture(ledger, place) for place in places]
        name = re.sub(r"[^\w-]+", "-", chapter or f"script-{number}")
        target = out / f"{name}.mp4"
        exact = build(target, places, pictures, beats)
        film = list(zip(places, pictures, _positions(exact), exact, strict=True))
        found = [{"place": p, "found_by": "code", "problem": text} for p, text in check(places, pictures)]
        if not args.no_watch:
            seen = _seen(target, film, args.model, log)
            found += [{"place": p, "found_by": "model", "problem": f"{kind}: {why}"} for p, kind, why in seen]
        starts = {place["id"]: round(start, 1) for place, _shown, start, _length in film}
        rows = sorted(({**row, "at_s": starts[row["place"]]} for row in found), key=lambda row: row["at_s"])
        chapters.append(
            {
                "chapter": chapter,
                "draft": str(target),
                "seconds": round(sum(exact), 1),
                "places": len(places),
                "with_picture": sum(1 for shown in pictures if shown),
                "voiced_beats": sum(1 for beat in beats.values() if "take" in beat),
                "problems": rows,
            }
        )
    atomic_write(out / "report.json", json.dumps(chapters, ensure_ascii=False, indent=1) + "\n")
    total, ready = sum(c["places"] for c in chapters), sum(c["with_picture"] for c in chapters)
    problems = sum(len(c["problems"]) for c in chapters)
    return {
        "summary": {
            "line": f"{len(chapters)} draft(s): {ready} of {total} places have a picture, {problems} problem(s) listed.",
            "next": "Watch the draft, change the choices in the Storyboard, then build it again.",
        },
        "chapters": chapters,
        "models": usage_since(log, before),
    }


def _positions(exact):
    out, position = [], 0.0
    for length in exact:
        out.append(position)
        position += length
    return out
