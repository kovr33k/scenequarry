"""The recording behind a spoken quotation: cut with its own voice, in step with the translator.

The film hears the person first and the translation over it. The two end together: a recording
that is longer than its translation runs a little faster, and its long pauses much faster, with
the pitch unchanged. The voice of the recording becomes a sound of the scene, loud while nobody
translates and quiet under the translator; the voice-over itself is never touched.
"""

import re
from itertools import pairwise
from pathlib import Path

from .media import probe, run

FASTEST = 1.2
FRAME_S = 0.02
PAUSE_S, SHORT_PAUSE_S, FASTEST_PAUSE = 0.45, 0.3, 3.0
SILENCE = "silencedetect=noise=-32dB:d=0.35"
AHEAD_S = 1.0
OWN_FADE_S = 0.12
TAIL_S = 1.2
QUIET, UNDER, BETWEEN = 0.05, 0.17, 0.55
# Loudness in LUFS: of a finished voice-over, and how much quieter than the translator the person is.
FINISHED, BESIDE = -16.0, 2.0
VOICE_RATE = 48000
SILENT = -60.0
# Two frames that differ more than this belong to two shots; what ends sooner is a flash and no shot.
CUT, SHORTEST_SHOT_S = 0.25, 0.2


def has_sound(path):
    printed = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(path),
        ],
        op="quote-probe",
    )
    return bool(printed.strip())


def sound_seconds(path):
    shown = ["-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
    return float(run(["ffprobe", "-v", "error", *shown], op="quote-probe").strip())


def loudness_of(path, start, end):
    """LUFS of the voice between two seconds of a file; a finished voice-over when it is too short to measure."""
    where = ["-ss", str(start), "-t", str(round(end - start, 3)), "-i", str(path)]
    measure = "ebur128=metadata=1,ametadata=print:key=lavfi.r128.I:file=-"
    printed = run(["ffmpeg", "-v", "error", *where, "-vn", "-af", measure, "-f", "null", "-"], op="quote-loudness")
    values = [float(v) for v in re.findall(r"r128\.I=(-?[\d.]+)", printed)]
    return round(values[-1], 1) if values and values[-1] > SILENT else FINISHED


def pauses(path, start, end):
    """[(from, to)] of the silences longer than PAUSE_S between two seconds of a file."""
    where = ["-ss", str(start), "-t", str(round(end - start, 3)), "-i", str(path)]
    printed = run(
        ["ffmpeg", "-v", "error", *where, "-af", SILENCE + ",ametadata=print:file=-", "-f", "null", "-"],
        op="quote-pauses",
    )
    begins = [float(v) for v in re.findall(r"silence_start=([\d.]+)", printed)]
    ends = [float(v) for v in re.findall(r"silence_end=([\d.]+)", printed)]
    return [(start + a, start + b) for a, b in zip(begins, ends, strict=False) if b - a > PAUSE_S and start + b < end]


def tempo(first, last, quiet, room):
    """[(from, to, speed)] that brings the speech between two seconds into `room` seconds, as far as it stays natural."""
    if last - first <= room:
        return [(first, last, 1.0)]
    pieces, at = [], first
    for a, b in quiet:
        if a > at:
            pieces.append((at, a, None))
        pieces.append((max(a, at), b, min(FASTEST_PAUSE, max(1.0, (b - a) / SHORT_PAUSE_S))))
        at = b
    pieces.append((at, last, None))
    spoken = sum(b - a for a, b, speed in pieces if speed is None)
    rest = room - sum((b - a) / speed for a, b, speed in pieces if speed)
    speed = min(FASTEST, max(1.0, spoken / rest)) if rest > 0 else FASTEST
    return [(a, b, round(own or speed, 3)) for a, b, own in pieces if b - a > FRAME_S]


def _curve(points):
    """ffmpeg volume expression through [(second, volume)], straight between the points."""
    text = str(points[-1][1])
    for (t0, v0), (t1, v1) in reversed(list(pairwise(points))):
        text = f"if(lt(t,{t1:.2f}),{v0}+(t-{t0:.2f})*{(v1 - v0) / max(t1 - t0, 0.01):.4f},{text})"
    return text


def loudness(times, seconds):
    """[(second, volume)] of the recording: full before the translator, quiet under them, audible again after."""
    first, ends, heard = times["first"], times["last"], times["heard"]
    if first - heard < AHEAD_S / 2:
        points = [(0, QUIET), (max(0.05, first - 0.1), QUIET), (first + 0.2, UNDER)]
    else:
        points = [(0, QUIET), (max(0.01, heard - 0.2), QUIET), (heard, 1), (first - 0.2, 1), (first + 0.1, UNDER)]
    points.append((ends - 0.05, UNDER))
    return [*points, (ends + 0.25, BETWEEN)] if seconds - ends > PAUSE_S else points


def _own_voice(until, pieces, late):
    """The filter that ends the sound where an interpreter begins, at second `until` of the file; empty without one."""
    if not until:
        return ""
    heard = sum((min(b, until) - a) / speed for a, b, speed in pieces if a < until)
    return f"afade=t=out:st={max(0, late + heard - OWN_FADE_S):.2f}:d={OWN_FADE_S},"


def _order(source, times, seconds):
    """([(from, to, speed)], second of the scene at which the first begins): the recording as its scene plays it."""
    path = source["path"]
    length, room = probe(path)["duration_s"], times["last"] + TAIL_S - times["heard"]
    lead = min(source["first_s"], times["heard"])
    quiet = pauses(path, source["first_s"], source["last_s"])
    pieces = [(source["first_s"] - lead, source["first_s"], 1.0)] if lead > FRAME_S else []
    pieces += tempo(source["first_s"], source["last_s"], quiet, room)
    spare = min(length - 0.05, source["last_s"] + seconds) - source["last_s"]
    if spare > FRAME_S:
        pieces.append((source["last_s"], source["last_s"] + spare, 1.0))
    return pieces, times["heard"] - lead


def played_second(at, pieces, late):
    """Which second of the recording is seen at a second of its scene."""
    left = max(0.0, at - late)
    for a, b, speed in pieces:
        if left * speed <= b - a:
            return a + left * speed
        left -= (b - a) / speed
    return pieces[-1][1]


def shots(path, start, end):
    """[(from, to)] of the shots between two seconds of a file."""
    where = ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(path)]
    look = f"scale=320:-2,select='gt(scene,{CUT})',metadata=print:file=-"
    printed = run(["ffmpeg", "-v", "error", *where, "-an", "-vf", look, "-f", "null", "-"], op="quote-shots")
    edges = [start]
    for moment in re.findall(r"pts_time:([\d.]+)", printed):
        at = start + float(moment)
        if at - edges[-1] >= SHORTEST_SHOT_S and end - at >= SHORTEST_SHOT_S:
            edges.append(at)
    return list(pairwise([*edges, end]))


def shots_of_scene(source, times, seconds, video):
    """[(second of the scene, second of the recording in it)] for every shot of the picture cut by `cut_recording`."""
    pieces, late = _order(source, times, seconds)
    return [(a, played_second((a + b) / 2, pieces, late)) for a, b in shots(video, 0.0, seconds)]


def cut_recording(source, times, seconds, files):
    """Write the picture and the voice of a quotation for a scene of `seconds`.

    `source` is {path, first_s, last_s}, where the person starts and stops in the file, and own_to_s where another voice
    begins, such as an interpreter: from there the recording is silent. `times` holds the scene seconds of the
    first and last translated word and of the person's first word, and the translator's loudness. The picture holds its
    first or last frame where the file ends too early; without a file for it only the voice is written.
    """
    path, video, voice = source["path"], *files
    pieces, late = _order(source, times, seconds)
    picture, sound = [], []
    for n, (a, b, speed) in enumerate(pieces):
        lasts = (b - a) / speed
        picture.append(
            f"[0:v]trim={a:.3f}:{b:.3f},setpts=(PTS-STARTPTS)/{speed},fps=60,tpad=stop_mode=clone:stop_duration=0.1,"
            f"trim=0:{lasts:.4f},setpts=PTS-STARTPTS[p{n}]"
        )
        sound.append(
            f"[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,atempo={speed},apad=pad_dur=0.1,atrim=0:{lasts:.4f},"
            f"afade=t=in:d=0.008,afade=t=out:st={max(0, lasts - 0.008):.4f}:d=0.008[p{n}]"
        )
    joined = "".join(f"[p{n}]" for n in range(len(pieces))) + f"concat=n={len(pieces)}"
    picture.append(
        f"{joined}:v=1:a=0,tpad=start_mode=clone:start_duration={late:.3f}:stop_mode=clone:stop_duration={seconds},"
        f"trim=0:{seconds + 0.2:.3f},scale='min(1920,iw)':-2,setsar=1[out]"
    )
    sound.append(
        f"{joined}:v=0:a=1,loudnorm=I={times['level'] - BESIDE}:TP=-2:LRA=11,aresample={VOICE_RATE},"
        # loudnorm gives out its first three seconds as one frame, and it and adelay leave uneven times behind; the
        # length is cut by those times and the volume is set once a frame.
        f"adelay={int(late * 1000)}:all=1,asetnsamples=n={VOICE_RATE // 100},asetpts=N/SR/TB,"
        f"apad=whole_dur={seconds:.3f},atrim=0:{seconds:.3f},volume='{_curve(loudness(times, seconds))}':eval=frame,"
        f"{_own_voice(source.get('own_to_s'), pieces, late)}afade=t=out:st={max(0, seconds - 0.4):.2f}:d=0.4[out]"
    )
    # Two runs: in one, the picture and the sound of a cut recording can wait for each other for ever.
    source_file = ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-filter_complex"]
    film = ["-map", "[out]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p"]
    if video:
        run([*source_file, ";".join(picture), *film, str(video)], op="quote-picture")
    run([*source_file, ";".join(sound), "-map", "[out]", "-ac", "1", "-c:a", "pcm_s16le", str(voice)], op="quote-voice")


def cut_backdrop(path, start, length, seconds, target):
    """The footage behind a page: slowed down when it is short, silent, never repeated."""
    slow = min(1.6, max(1.0, seconds / max(length, 0.1)))
    look = f"setpts={slow:.3f}*(PTS-STARTPTS),tpad=stop_mode=clone:stop_duration={seconds},scale='min(1280,iw)':-2,setsar=1"
    how = ["-an", "-t", str(round(seconds + 0.2, 2)), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    where = ["-ss", str(round(start, 3)), "-t", str(round(length, 3)), "-i", str(path)]
    run(
        ["ffmpeg", "-v", "error", "-y", *where, "-vf", look, *how, "-pix_fmt", "yuv420p", str(target)],
        op="quote-backdrop",
    )


def three_frames(path, start, end, target):
    """Three frames between two seconds side by side, as the scene shows them, with a line at every tenth."""
    lasts = max(0.3, end - start)
    grid = "drawgrid=w=iw/10:h=ih/10:t=1:c=white@0.6"
    wide = "crop='min(iw,ih*16/9)':'min(ih,iw*9/16)',scale=640:360,setsar=1"
    picture = f"fps={3 / lasts:.4f}:start_time=0,{wide},{grid},tile=3x1"
    where = ["-ss", f"{start:.3f}", "-t", f"{lasts:.3f}", "-i", str(path)]
    run(["ffmpeg", "-v", "error", "-y", *where, "-vf", picture, "-frames:v", "1", str(target)], op="quote-frames")


def crop_picture(path, clip, scale, target):
    """One clip out of a page picture that was made elsewhere, such as a page of a PDF file."""
    box = ":".join(str(round(clip[key] * scale)) for key in ("w", "h", "x", "y"))
    run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", f"crop={box}", str(Path(target))], op="quote-page")
