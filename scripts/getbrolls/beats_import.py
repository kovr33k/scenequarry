"""Import an approved scenario beat file (beats.json) into the project's BRIEF.md.

The beat file is read only. Each imported beat keeps its id, exact text as narration,
chapter, the conclusion ids its claims cite and the source text hash. Fields the managing
agent authored in BRIEF.md (target, route, queries, notes, sources) survive a re-import.
A changed source hash marks the beat for visual re-check; a beat that disappeared from the
beat file is blocked instead of deleted, so its candidates and decisions stay on record.
"""

import datetime as dt
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from .brief import BEAT_ID_RE, brief_path, normalize_legacy_routes

PENDING_TARGET = "Pending: choose the visual route and describe what must appear on screen."
DEFAULT_WPM = 148.0
DEFAULT_PAUSE_S = 0.4
DEFAULT_SOURCES = ["youtube", "commons", "archive", "dvids", "loc", "un_webtv"]
REMOVED_REASON = "This beat is no longer in the approved beat file; keep its record, do not collect for it."
# Keys the import owns; every other key in an existing BRIEF beat belongs to the agent.
OWNED_KEYS = ("id", "narration", "chapter", "conclusions", "source_sha256")


def normalized_text(text):
    """Beat-format normalization: NFC, trimmed, any whitespace run collapsed to one space."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def text_sha256(text):
    return hashlib.sha256(normalized_text(text).encode("utf-8")).hexdigest()


def load_beat_file(path):
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Beat file not found: {path}.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Beat file {path} is not valid JSON: {exc}.") from None
    if not isinstance(data, dict) or data.get("format") != 1:
        raise ValueError(f'Beat file {path} must be an object with "format": 1.')
    beats = data.get("beats")
    if not isinstance(beats, list) or not beats:
        raise ValueError(f'Beat file {path} has no "beats" list.')
    for position, beat in enumerate(beats):
        if not isinstance(beat, dict) or not isinstance(beat.get("text"), str) or not beat["text"].strip():
            raise ValueError(f"Beat file {path}: beats[{position}] needs a non-empty text.")
        if not isinstance(beat.get("id"), str) or not BEAT_ID_RE.fullmatch(beat["id"]):
            raise ValueError(f"Beat file {path}: beats[{position}] has an invalid id {beat.get('id')!r}.")
    return path, data


def estimated_seconds(text, wpm=DEFAULT_WPM):
    return len(normalized_text(text).split()) * 60.0 / wpm


def select_beats(beats, *, first=None, last=None, minutes=None, wpm=DEFAULT_WPM, pause_s=DEFAULT_PAUSE_S):  # noqa: PLR0913 - one keyword per CLI selection flag.
    """Contiguous slice of the beat list; `minutes` keeps beats whose estimated end fits."""
    ids = [beat["id"] for beat in beats]
    for name, value in (("--from", first), ("--to", last)):
        if value is not None and value not in ids:
            raise ValueError(f"{name} {value!r} is not a beat id in the beat file.")
    start = ids.index(first) if first else 0
    stop = ids.index(last) + 1 if last else len(beats)
    if stop <= start:
        raise ValueError("--to must not come before --from in the beat file.")
    chosen = beats[start:stop]
    estimate = []
    clock = 0.0
    for beat in chosen:
        begin = clock
        clock += estimated_seconds(beat["text"], wpm)
        estimate.append({"id": beat["id"], "start_s": round(begin, 1), "end_s": round(clock, 1)})
        clock += pause_s
    if minutes is not None:
        limit = minutes * 60.0
        kept = [row for row in estimate if row["end_s"] <= limit + 0.05]
        if not kept:
            raise ValueError(f"No beat fits in {minutes} minute(s) at {wpm} words per minute.")
        chosen, estimate = chosen[: len(kept)], kept
    return chosen, estimate


def _conclusions(beat):
    found = []
    for claim in beat.get("claims") or []:
        for conclusion in (claim or {}).get("conclusions") or []:
            if isinstance(conclusion, str) and conclusion not in found:
                found.append(conclusion)
    return found


def _new_brief(data, beat_path):
    episode = data.get("episode") or {}
    title = episode.get("title") or episode.get("slug") or beat_path.parent.name
    return {
        "version": 1,
        "video": {
            "title": title,
            "objective": f"Illustrate the approved scenario of {title}: footage or motion graphics per beat.",
            "audience": None,
            "delivery": {"format": "horizontal", "duration_s": None, "platform": "YouTube"},
        },
        "rights": {"posture": "per_item_evidence", "stock_allowed": False, "notes": None},
        "defaults": {
            "allowed_sources": list(DEFAULT_SOURCES),
            "intent": "literal",
            "duration_hint_s": 4,
            "stock": False,
        },
        "beats": [],
    }


def _read_existing(path):
    raw = path.read_text(encoding="utf-8")
    blocks = list(re.finditer(r"```json\s*\n(.*?)\n```", raw, re.DOTALL))
    if len(blocks) != 1:
        raise ValueError(f"{path} must contain exactly one ```json block before a beat import can update it.")
    try:
        value = json.loads(blocks[0].group(1))
    except json.JSONDecodeError:
        raise ValueError(f"The JSON block of {path} is malformed; fix it before importing beats.") from None
    if not isinstance(value, dict):
        raise ValueError(f"The JSON block of {path} must be an object.")
    return raw, blocks[0], value


def _document(brief, title):
    today = dt.datetime.now(dt.UTC).date().isoformat()
    return (
        "---\n"
        "type: brief\n"
        "status: current\n"
        f"created: {today}\n"
        f"updated: {today}\n"
        "tags: [scenequarry, brief, beats]\n"
        "---\n\n"
        f"# {title}\n\n"
        "Imported from an approved beat file with `import-beats`; the beat file itself is never changed. "
        "Re-run `import-beats` after the scenario changes: authored fields stay, changed beats are flagged. "
        "Decide `route` per beat (footage, graphics, footage+graphics) following "
        "references/visual-routes.md, and replace each pending `target`.\n\n"
        "```json\n" + json.dumps(brief, ensure_ascii=False, indent=2) + "\n```\n"
    )


def _merge_beat(beat, old, outcome):
    """One imported beat: import-owned fields refreshed, agent-authored fields kept."""
    digest = text_sha256(beat["text"])
    entry = dict(old) if old else {"target": PENDING_TARGET, "route": "pending", "queries": [], "notes": None}
    if old and old.get("source_sha256") and old.get("source_sha256") != digest:
        entry["text_changed_from"] = old["source_sha256"]
        outcome["changed"].append(beat["id"])
    else:
        outcome["unchanged" if old else "added"].append(beat["id"])
    if entry.get("blocked_reason") == REMOVED_REASON:
        entry["blocked_reason"] = None
    entry.update(
        {
            "id": beat["id"],
            "narration": beat["text"],
            "chapter": beat.get("chapter"),
            "conclusions": _conclusions(beat),
            "source_sha256": digest,
        }
    )
    return {key: entry[key] for key in OWNED_KEYS} | {k: v for k, v in entry.items() if k not in OWNED_KEYS}


def _outside(existing, chosen_ids, file_ids, outcome):
    """BRIEF beats outside this import: kept as they are; gone from the beat file means blocked."""
    kept = []
    for identifier, old in existing.items():
        if identifier in chosen_ids:
            continue
        entry = dict(old)
        if old.get("source_sha256") and identifier not in file_ids:
            entry["blocked_reason"] = REMOVED_REASON
            outcome["removed"].append(identifier)
        kept.append(entry)
    return kept


def import_beats(  # noqa: PLR0913 - explicit selection controls mirror the CLI flags one to one.
    project,
    beat_file,
    *,
    first=None,
    last=None,
    minutes=None,
    wpm=DEFAULT_WPM,
    dry_run=False,
):
    beat_path, data = load_beat_file(beat_file)
    chosen, estimate = select_beats(data["beats"], first=first, last=last, minutes=minutes, wpm=wpm)
    dest = brief_path(project)
    raw = block = None
    if dest.exists():
        raw, block, brief = _read_existing(dest)
    else:
        brief = _new_brief(data, beat_path)
    existing = {b.get("id"): b for b in brief.get("beats") or [] if isinstance(b, dict)}
    outcome = {"added": [], "changed": [], "unchanged": [], "removed": []}
    imported = [_merge_beat(beat, existing.get(beat["id"]), outcome) for beat in chosen]
    kept_outside = _outside(existing, {beat["id"] for beat in chosen}, {beat["id"] for beat in data["beats"]}, outcome)
    order = {beat["id"]: position for position, beat in enumerate(data["beats"])}
    beats = sorted(imported + kept_outside, key=lambda b: order.get(b.get("id"), len(order)))
    brief["beats"] = beats
    episode = data.get("episode") or {}
    brief["source"] = {
        "beats_file": str(beat_path),
        "episode": episode.get("slug"),
        "language": episode.get("language"),
        "approved_at": episode.get("approved_at"),
        "imported_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "range": {"from": chosen[0]["id"], "to": chosen[-1]["id"], "beats": len(chosen)},
        "estimate": {"words_per_minute": wpm, "pause_s": DEFAULT_PAUSE_S, "end_s": estimate[-1]["end_s"]},
    }
    if not dry_run:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if raw is not None and block is not None:
            text = raw[: block.start(1)] + json.dumps(brief, ensure_ascii=False, indent=2) + raw[block.end(1) :]
        else:
            text = _document(brief, brief["video"]["title"])
        dest.write_text(text, encoding="utf-8")
    # Keep authored routes on disk, including on an explicit re-import.
    normalize_legacy_routes(beats)
    pending = [b["id"] for b in imported if (b.get("route") or "pending") == "pending"]
    return {
        "summary": {
            "line": (
                f"{len(chosen)} beat(s) from {chosen[0]['id']} to {chosen[-1]['id']} "
                f"(about {estimate[-1]['end_s']:.0f} s at {wpm:g} wpm) "
                + ("checked without writing." if dry_run else f"written to {dest}.")
            ),
            "next": (
                "Run dossier-videos for dossier clips, then set route, route_reason and target for each pending beat."
                if pending
                else "All imported beats have a route; continue with `brief --project ...`."
            ),
        },
        "brief": str(dest),
        "dry_run": dry_run,
        **outcome,
        "route_pending": pending,
        "estimate": estimate,
    }
