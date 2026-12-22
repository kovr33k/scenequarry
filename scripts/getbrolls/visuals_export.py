"""visuals.json for the episode assembler: which picture goes under which spoken words.

The assembler puts voice, footage and graphics on one timeline. It knows the voice; this
module tells it the pictures. A clip was chosen for a narration line, so it starts on the
first word of that line in the voiced beat, and clips chosen for the same line share its
time. The export reads the project and never changes a decision: only an approved and
verified file is marked approved, everything else is there for a draft timeline.
"""

import json
import math
import re
from pathlib import Path

from .ledger import atomic_write
from .voice_timing import _read_voice, beat_timings

FORMAT = 1
MIN_SHOW_MS = 1500
# A line that starts this close to the beat start takes the picture from the very beginning.
SNAP_MS = 500
STILLS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}


def _tokens(text):
    return [t for t in (re.sub(r"[^\w%]", "", word.casefold()) for word in str(text or "").split()) if t]


def phrase_start_ms(line, words):
    """Milliseconds from the beat start to the first word of `line`, or None when the beat does not say it."""
    wanted = _tokens(line)
    spoken = [(token, word["start_s"]) for word in words for token in _tokens(word["text"])]
    for index in range(len(spoken) - len(wanted) + 1 if wanted else 0):
        if [token for token, _ in spoken[index : index + len(wanted)]] == wanted:
            start = round(spoken[index][1] * 1000)
            return 0 if start < SNAP_MS else start
    return None


def lay_out(clips, window_ms):
    """Place clips as (clip, start_ms, end_ms); return the ones left without room too.

    Each clip has `line_ms` (None when its line is not in the beat) and `length_ms`. Clips
    of one line split the time until the next line; a short source passes its rest on.
    """
    groups = []
    for clip in sorted(clips, key=lambda c: c["line_ms"] or 0):
        start = clip["line_ms"] or 0
        if groups and start - groups[-1][0] < MIN_SHOW_MS:
            groups[-1][1].append(clip)
        else:
            groups.append((start if groups else 0, [clip]))
    placed, left_out = [], []
    for index, (start, members) in enumerate(groups):
        end = groups[index + 1][0] if index + 1 < len(groups) else window_ms
        room = max(1, (end - start) // MIN_SHOW_MS)
        left_out += members[room:]
        kept = members[:room]
        cursor = start
        for position, clip in enumerate(kept):
            stop = min(cursor + (end - cursor) // (len(kept) - position), cursor + clip["length_ms"])
            placed.append((clip, cursor, stop))
            cursor = stop
    return placed, left_out


def _clip_source(root, c):
    """(path, source_in_s, length_ms, ready) of the best local file for one candidate, or None."""
    output, segment = c.get("output") or {}, c.get("segment") or {}
    approved = (c.get("approval") or {}).get("status") == "approved"
    start, end = segment.get("start_s"), segment.get("end_s")
    if approved and output.get("verified") and output.get("path"):
        path, source_in = root / output["path"], 0.0
    elif c.get("local_path"):
        path, approved = Path(c["local_path"]), False
        source_in = max(0.0, (start or 0.0) - (c.get("local_start_s") or 0.0))
    else:
        return None
    if not path.is_file():
        return None
    if path.suffix.lower() in STILLS:
        return path, 0.0, math.inf, approved
    if start is None or end is None or end <= start:
        return None
    return path, source_in, math.floor((end - start) * 1000), approved


def _footage(ledger, voiced):
    """Clip rows per beat. A beat with approved clips shows only those."""
    rows, missing = {}, []
    for c in ledger.data["items"]:
        beat, status = c.get("shot"), (c.get("approval") or {}).get("status")
        prepared = status == "approved" or c.get("state") == "awaiting_approval"
        if beat not in voiced or status == "rejected" or not prepared:
            continue
        source = _clip_source(ledger.root, c)
        if source is None:
            missing.append(c["id"])
            continue
        path, source_in, length, ready = source
        rows.setdefault(beat, []).append(
            {
                "id": c["id"],
                "path": path,
                "source_in_s": source_in,
                "length_ms": length,
                "ready": ready,
                "decided": status == "approved",
                "primary": bool((c.get("review") or {}).get("primary")),
                "line_ms": phrase_start_ms(c.get("narration"), voiced[beat]["words"]),
            }
        )
    for beat, clips in rows.items():
        decided = [clip for clip in clips if clip["decided"]]
        rows[beat] = sorted(decided or clips, key=lambda clip: not clip["primary"])
    return rows, missing


def _graphic_beat(occ, voiced):
    """The beat that says the graphic's narration; else the beat its id starts with."""
    for beat, row in voiced.items():
        start = phrase_start_ms(occ.get("narration"), row["words"])
        if start is not None:
            return beat, start
    ident = str(occ.get("occurrence_id") or "")
    return next(((beat, 0) for beat in voiced if ident.startswith(beat)), None)


def _graphics(ledger, voiced):
    from .graphics import version_readiness

    graphics = ledger.data.get("graphics") or {}
    rows, missing = {}, []
    for occ in (graphics.get("occurrences") or {}).values():
        version = (graphics.get("versions") or {}).get(occ.get("current_version")) or {}
        artifact = version.get("artifact") if version.get("status") == "complete" else None
        found = _graphic_beat(occ, voiced) if artifact else None
        if not artifact or not found or not (ledger.root / artifact["path"]).is_file():
            missing.append(occ["occurrence_id"])
            continue
        ready = version_readiness(
            ledger.root, version, occ, ledger.data.get("project_id"), ledger.data["items"], data=ledger.data
        )
        beat, start = found
        rows.setdefault(beat, []).append(
            {
                "id": "graphic:" + occ["occurrence_id"],
                "path": ledger.root / artifact["path"],
                "source_in_s": 0.0,
                "length_ms": math.floor(artifact["duration_s"] * 1000),
                "ready": bool(ready.get("deliverable")),
                "line_ms": start,
            }
        )
    return rows, missing


def _entry(placement, beat, kind, folder):
    clip, start, stop = placement
    path = clip["path"].resolve()
    return {
        "id": clip["id"],
        "beat": beat,
        "kind": kind,
        "file": path.relative_to(folder).as_posix() if path.is_relative_to(folder) else str(path),
        "start_s": start / 1000,
        "duration_s": (stop - start) / 1000,
        "source_in_s": round(clip["source_in_s"], 3),
        "approved": clip["ready"],
    }


def _voiced_beats(project, voice):
    """Current voiced beats with word times and a window that includes the pause after the beat."""
    path, beats = beat_timings(project, voice)
    pauses = {row.get("id"): row.get("pause_after_s") or 0 for row in _read_voice(path)["beats"]}
    voiced = {}
    for beat in beats:
        if beat["status"] == "voiced":
            words = [{**word, "start_s": word["start_s"] - beat["start_s"]} for word in beat["words"]]
            window = math.floor((beat["duration_s"] + pauses[beat["id"]]) * 1000)
            voiced[beat["id"]] = {"words": words, "window_ms": window}
    return path, voiced, [beat["id"] for beat in beats if beat["status"] == "stale"]


def export_command(ledger, args):
    voice, voiced, stale = _voiced_beats(ledger.root.parent, args.voice)
    out = Path(args.out).expanduser().resolve() if args.out else voice.parent.parent / "visuals.json"
    visuals, crowded, missing = [], [], []
    for kind, (rows, absent) in (("broll", _footage(ledger, voiced)), ("graphic", _graphics(ledger, voiced))):
        missing += absent
        for beat, clips in rows.items():
            placed, left_out = lay_out(clips, voiced[beat]["window_ms"])
            crowded += [clip["id"] for clip in left_out]
            visuals += [_entry(placement, beat, kind, out.parent) for placement in placed]
    order = {beat: index for index, beat in enumerate(voiced)}
    visuals.sort(key=lambda v: (order[v["beat"]], v["kind"], v["start_s"]))
    atomic_write(out, json.dumps({"format": FORMAT, "visuals": visuals}, ensure_ascii=False, indent=2) + "\n")
    approved = sum(v["approved"] for v in visuals)
    covered = {v["beat"] for v in visuals}
    line = (
        f"{len(visuals)} picture(s) for {len(covered)} of {len(voiced)} voiced beat(s): "
        f"{approved} approved, {len(visuals) - approved} draft."
    )
    return {
        "summary": {
            "line": line,
            "next": "Run the assembler on the episode folder; add --draft there to place unapproved pictures too.",
        },
        "file": str(out),
        "approved": approved,
        "draft": len(visuals) - approved,
        "beats_without_pictures": [beat for beat in voiced if beat not in covered],
        "stale_beats": stale,
        "no_local_file": missing,
        "no_room": crowded,
    }
