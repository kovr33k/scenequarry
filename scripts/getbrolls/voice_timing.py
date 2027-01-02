"""Narration timing from Voiceover's voice/voice.json, read-only.

Voiceover owns the word timings of an episode (pipeline ADR-0003). Each voiced beat
has a start on the narration clock (the episode's voice layout), a take duration and
word times measured from the beat start. A beat counts only when the take was made
from the beat text BRIEF.md holds now (same text_sha256); an older take is stale and
gives no timing.
"""

import json
from pathlib import Path

from .brief import load_brief

VOICE_FORMAT = 1
DUBBED = "voice-dubbed"  # the same voice with the quotations read by a translator


def voice_path(project, explicit=None):
    """--voice, else the voice of the episode next to the beat file BRIEF.md was imported from.

    That is <episode>/voice/voice.json, or <episode>/voice-dubbed/voice.json when a translator reads the quotations.
    """
    if explicit:
        return Path(explicit).expanduser().resolve()
    brief = _brief(project)
    beats_file = (brief.get("source") or {}).get("beats_file") if brief else None
    if not beats_file:
        raise ValueError(
            "No voice.json given: pass --voice <episode>/voice/voice.json, or import beats first with "
            "import-beats so the episode folder is known."
        )
    episode = Path(beats_file).expanduser().resolve().parent
    plain, dubbed = ((episode / name / "voice.json").resolve() for name in ("voice", DUBBED))
    if not dubbed.is_file():
        return plain
    if plain.is_file() and _read_voice(dubbed).get("made_from_layout_sha256") != _read_voice(plain).get(
        "assembly_layout_sha256"
    ):
        raise ValueError(f"{dubbed} was made from an earlier voice. Make it again, or move it away to use {plain}.")
    return dubbed


def _brief(project):
    try:
        return load_brief(project)
    except ValueError:
        return None


def _read_voice(path):
    if not path.is_file():
        raise ValueError(f"No voice.json at {path}. Voice the beats with Voiceover first, or pass --voice.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"voice.json at {path} could not be read as JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("format") != VOICE_FORMAT or not isinstance(data.get("beats"), list):
        raise ValueError(f"voice.json at {path} is not Voiceover format {VOICE_FORMAT}.")
    return data


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _timed_beat(row):
    start, duration = row.get("start_s"), row.get("duration_s")
    if not _number(start) or not _number(duration):
        raise ValueError(f"voice.json beat {row.get('id')} has no valid start_s/duration_s.")
    words = [
        {
            "text": word.get("text"),
            "start_s": round(start + word["start_s"], 3),
            "end_s": round(start + word["end_s"], 3),
        }
        for word in row.get("words") or []
        if isinstance(word, dict) and _number(word.get("start_s")) and _number(word.get("end_s"))
    ]
    flags = row.get("flags") if isinstance(row.get("flags"), dict) else {}
    return {
        "start_s": round(start, 3),
        "end_s": round(start + duration, 3),
        "duration_s": round(duration, 3),
        "take": row.get("take"),
        "flagged": bool(flags.get("flagged")),
        "flag_reasons": list(flags.get("reasons") or []),
        "words": words,
    }


def beat_timings(project, voice=None, only=None):
    """Every BRIEF beat (or `only`) with its voice window, or why it has none."""
    path = voice_path(project, voice)
    data = _read_voice(path)
    rows = {row.get("id"): row for row in data["beats"] if isinstance(row, dict)}
    brief = _brief(project) or {}
    brief_beats = [b for b in brief.get("beats") or [] if isinstance(b, dict) and b.get("id")]
    ids = [b["id"] for b in brief_beats] or list(rows)
    digests = {b["id"]: b.get("source_sha256") for b in brief_beats}
    if only:
        unknown = [beat for beat in only if beat not in ids and beat not in rows]
        if unknown:
            raise ValueError(f"Beat id(s) neither in BRIEF.md nor in voice.json: {', '.join(unknown)}.")
        ids = list(only)
    out = []
    for beat_id in ids:
        row = rows.get(beat_id)
        empty = {"id": beat_id, "start_s": None, "end_s": None, "words": []}
        if row is None:
            out.append({**empty, "status": "not_voiced"})
        elif digests.get(beat_id) and row.get("text_sha256") != digests[beat_id]:
            out.append({**empty, "status": "stale", "take": row.get("take")})
        else:
            out.append({"id": beat_id, "status": "voiced", **_timed_beat(row)})
    return path, out


def beat_window(project, beat_id, voice=None):
    """(start_s, end_s) of one voiced beat on the narration clock; refuses stale or missing beats."""
    _path, beats = beat_timings(project, voice, only=[beat_id])
    beat = beats[0]
    if beat["status"] != "voiced":
        raise ValueError(
            f"Beat {beat_id} has no usable voice timing ({beat['status'].replace('_', ' ')}): "
            "voice it with Voiceover from the current text, or give --start/--end."
        )
    return beat["start_s"], beat["end_s"]


def voice_timing(args):
    only = list(getattr(args, "beat", None) or []) or None
    path, beats = beat_timings(args.project, getattr(args, "voice", None), only)
    voiced = [b for b in beats if b["status"] == "voiced"]
    stale = [b["id"] for b in beats if b["status"] == "stale"]
    missing = [b["id"] for b in beats if b["status"] == "not_voiced"]
    flagged = [b["id"] for b in voiced if b.get("flagged")]
    end = max((b["end_s"] for b in voiced), default=0.0)
    parts = [f"{len(voiced)} of {len(beats)} beat(s) voiced, narration up to {end:.1f} s."]
    if stale:
        parts.append("Voiced from older text (stale, no timing): " + ", ".join(stale) + ".")
    if missing:
        parts.append("Not voiced yet: " + ", ".join(missing) + ".")
    if flagged:
        parts.append("Flagged by Voiceover's check, listen before relying on word times: " + ", ".join(flagged) + ".")
    return {
        "summary": {
            "line": " ".join(parts),
            "next": "Use `graphics-assign --timing explicit --voice-beat <id>` for a graphic spanning a beat, "
            "or the word times here for timeline milestones (at_s) and tighter --start/--end.",
        },
        "voice": str(path),
        "beats": beats,
    }
