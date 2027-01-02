"""The chapter as every chapter command reads it: its lines, their spoken time, their sources, its files."""

import json
import re
from pathlib import Path

from .beats_import import REMOVED_REASON, estimated_seconds
from .brief import load_brief
from .ledger import atomic_write
from .runtime import command_lock_wait, project_lock

SECTION = "chapter"
USAGE = "usage.jsonl"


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


def chapter_beats(project, chapters=None):
    """BRIEF beats of the asked chapters in script order, with their spoken length and words.

    Beats that an import marked as gone from the script stay in BRIEF.md, but no chapter has them any more.
    """
    from .voice_timing import beat_timings

    beats = [b for b in load_brief(project).get("beats") or [] if isinstance(b, dict) and b.get("id")]
    beats = [b for b in beats if b.get("blocked_reason") != REMOVED_REASON]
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


def chapter_titles(project):
    """{chapter id: its name} from the approved beats file; BRIEF.md keeps only the ids."""
    path = (load_brief(project).get("source") or {}).get("beats_file")
    try:
        chapters = json.loads(Path(path or "").read_text(encoding="utf-8"))["chapters"]
        return {row["id"]: row["title"] for row in chapters}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"The names of the chapters cannot be read from the beats file {path}: {exc!r}.") from None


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
