"""The opening of every chapter but the first, between the two pictures that the assembler shows around it.

Usually the last picture of the old chapter turns out to be a frame of a film, which runs on to the name of the new
chapter and to its first picture. Where a person described the journey, a map flies to another country instead. The
narration leaves no time for either, so `visuals.json` asks the assembler for a longer silence there. Pictures, names
and the voice are those of the project; no model is asked.
"""

import json
from argparse import Namespace
from itertools import pairwise
from pathlib import Path

from . import graphics, quote_media
from .chapter_graphics import CARDS
from .chapter_quotes import _render
from .chapter_script import chapter_beats, chapter_titles, folder, read, update
from .ledger import Ledger, atomic_write
from .quote_scenes import Scene, attach, bring_sounds, phrase_at
from .runtime import command_lock_wait, project_lock
from .visuals_export import _clip_source, opening_id
from .voice_timing import _read_voice, voice_path

OPENINGS = "openings.json"
CARD = CARDS / "opening.jsx"
# How long the voice is silent for an opening.
SILENCE_S = 3.3
# The voice drawn beside the film: its last seconds before the silence and the first moment after it.
BEFORE_S, AFTER_S = 4.9, 0.7
# Just inside a picture, because one picture ends where the next begins.
INSIDE_S = 0.02
SOUND = "opening-film"
LABELS = {
    "de": "Kapitel",
    "en": "Chapter",
    "es": "Capítulo",
    "fr": "Chapitre",
    "it": "Capitolo",
    "pt": "Capítulo",
    "ru": "Глава",
}
PURPOSE = "The opening of a chapter: it leads from the last picture of the chapter before to the first one of this."


def _settings(args):
    """{chapter id: what a person decided about its opening}, with the corrections of this call saved."""
    if not args.file:
        return read(args.project, OPENINGS, {"openings": {}})["openings"]
    rows = json.loads(Path(args.file).expanduser().read_text(encoding="utf-8"))["openings"]
    given = {row["chapter"]: {key: value for key, value in row.items() if key != "chapter"} for row in rows}
    saved = {"format": 1, "openings": {}}
    return update(args.project, OPENINGS, saved, lambda data: data["openings"].update(given))["openings"]


def borders(project, voice, asked=None):
    """[{chapter, number, title, old, new}] for the asked chapters, or all but the first; `old` and `new` are beats of
    the voice."""
    titles = chapter_titles(project)
    voiced = {row["id"]: row for row in _read_voice(voice)["beats"]}
    beats, out = chapter_beats(project), []
    chapters = list(dict.fromkeys(beat["chapter"] for beat in beats))
    for before, after in pairwise(beats):
        ident = after["chapter"]
        if before["chapter"] != ident and (not asked or ident in asked):
            pair = [voiced.get(beat["id"]) if beat["start_s"] is not None else None for beat in (before, after)]
            number = chapters.index(ident) + 1
            out.append({"chapter": ident, "number": number, "title": titles[ident], "old": pair[0], "new": pair[1]})
    if unknown := [row["chapter"] for row in out if not (row["old"] and row["new"])]:
        raise ValueError(f"The voice does not match the script at the beginning of: {', '.join(unknown)}.")
    return out


# ---------- Times ----------


def _second(value, words, end):
    """A second of a scene: a number, a negative one counted from its end, or [words of the narration, shift]."""
    if not isinstance(value, list):
        return value if value >= 0 else round(end + value, 3)
    said, shift = value
    found = phrase_at(said, [text for text, _at in words])
    if found is None:
        raise ValueError(f"The voice does not say {said!r} there.")
    return round(words[found[0]][1] + shift, 3)


def _timed(value, words, end):
    """A description with every `…_s` in seconds of the scene."""
    if isinstance(value, dict):
        return {k: _second(v, words, end) if k.endswith("_s") else _timed(v, words, end) for k, v in value.items()}
    return [_timed(row, words, end) for row in value] if isinstance(value, list) else value


def _words(beat, origin):
    return [(word["text"], word["start_s"] - origin) for word in beat["words"]]


def span(border, setting, rows, fps):
    """(second of the old beat at which the opening begins, its length) in whole frames; it ends with the silence."""
    beat = border["old"]
    lasts = beat["duration_s"]
    # A scene that runs on into the pause after the voice is seen to its end.
    ends = max([lasts, *(row["to"] - beat["start_s"] for row in rows if row["beat"] == beat["id"] and _above(row))])
    begins = _second(setting["starts_s"], _words(beat, 0.0), lasts) if "starts_s" in setting else ends
    silence = setting.get("silence_s", SILENCE_S + ends - lasts)
    return begins, round((lasts + silence - begins) * fps) / fps


# ---------- Pictures ----------


def _above(row):
    return row["kind"] == "graphic"


def placed(visuals, base, starts):
    """The rows of visuals.json with their seconds in the whole film and their files."""
    out = []
    for row in visuals:
        begins = starts[row["beat"]] + row["start_s"]
        out.append({**row, "from": begins, "to": begins + row["duration_s"], "path": base / row["file"]})
    return out


def _seen(rows, when):
    """(row, second of its file) of the picture on the screen at a second of the film."""
    here = [row for row in rows if row["from"] <= when < row["to"]]
    if not here:
        raise ValueError(f"nothing is on the screen at {when:.1f} s of the narration")
    row = max(here, key=_above)
    return row, max(0.0, row["source_in_s"] + when - row["from"])


def _named(ledger, chosen, border):
    """The row of a clip that a person wants to see first in the new chapter, until a word of its first line."""
    c = next((c for c in ledger.data["items"] if c["id"] == chosen["clip"]), None)
    source = c and _clip_source(ledger.root, c)
    if not source:
        raise ValueError(f"the project has no file of {chosen['clip']}")
    path, source_in, length, ready = source
    beat = border["new"]
    until = _second(chosen["until_s"], _words(beat, 0.0), beat["duration_s"])
    if until * 1000 > length:
        raise ValueError(f"{chosen['clip']} is shorter than {until:.1f} s")
    return {
        "id": chosen["clip"] + ":opening",
        "beat": beat["id"],
        "kind": "broll",
        "file": str(path),
        "start_s": 0.0,
        "duration_s": until,
        "source_in_s": round(source_in, 3),
        "approved": ready,
    }


def _without(rows, beat, first, last):
    """The rows with a stretch of one beat left free: what stands there is cut or goes."""
    out = []
    for row in rows:
        begins, ends = row["start_s"], row["start_s"] + row["duration_s"]
        if row["beat"] != beat or ends <= first or begins >= last:
            out.append(row)
            continue
        if begins < first:
            out.append({**row, "duration_s": round(first - begins, 3)})
        if ends > last:
            later = {"start_s": last, "duration_s": round(ends - last, 3)}
            out.append({**row, **later, "source_in_s": round(row["source_in_s"] + last - begins, 3)})
    return out


# ---------- Scenes ----------


class Opening(Scene):
    """The files of one opening."""

    card, kept = CARD, "openings"
    conditions = "Shown for a moment as the picture before or after a chapter."


def _sounds(setting, border, seconds, begins):
    rows = setting.get("sounds", [[SOUND, 0.0, 1.0]])
    words = _words(border["old"], begins)
    return [(name, _second(at, words, seconds), volume) for name, at, volume in rows]


def prepare(ledger, border, setting, found):
    """The scene of one opening. `found` is (its begin in the old beat, its length, last picture, next picture)."""
    begins, seconds, last, first = found
    old, new, words = border["old"], border["new"], _words(border["old"], found[0])
    pictures = [(last, False), (first, True)]
    decided = [[str(row["path"]), round(at, 3), row["path"].stat().st_mtime_ns] for (row, at), _still in pictures]
    spoken = [old["words"][0]["start_s"], old["words"][-1]["end_s"]]
    takes = [Path(beat["take"]) for beat in (old, new)]
    times = {"start": 0.0, "end": seconds, "level": quote_media.loudness_of(takes[0], *spoken)}
    sounds = _sounds(setting, border, seconds, begins)
    scene = Opening(ledger, {"id": opening_id(border["chapter"])}, times, [border, setting, decided, sounds])
    data = {**{key: border[key] for key in ("number", "label", "title")}, "seconds": seconds}
    for name, ((row, at), still) in zip(("last", "next"), pictures, strict=True):
        file = scene.folder / f"{name}.mp4"
        if not file.is_file():
            quote_media.cut_picture(row["path"], at, seconds, file, still=still)
        ready = None if row["approved"] else {"approval": {"status": "pending"}}
        look = {key: value for key, value in setting.get(name, {}).items() if key in ("zoom", "focus")}
        data[name] = {"src": scene.add(file.name, ready, f"{row['id']} as visuals.json shows it"), **look}
    if "map" in setting:
        data["map"] = _timed(setting["map"], words, seconds)
    else:
        start = new["words"][0]["start_s"]
        data["before"] = quote_media.loud_moments(takes[0], spoken[1] - BEFORE_S, spoken[1])
        data["after"] = quote_media.loud_moments(takes[1], start, start + AFTER_S)
    scene.data, scene.sounds = data, sounds
    return scene


def _bind(ledger, scene, border, begins):
    """Register an opening as a scene of its chapter, on the clock of the narration."""
    ident, title, start = scene.place["id"], border["title"], round(border["old"]["start_s"] + begins, 3)
    graphics.assign_command(
        ledger,
        Namespace(
            scene=ident,
            occurrence=ident,
            template="custom",
            replace_template=False,
            chapter=border["chapter"],
            chapter_context=title,
            purpose=PURPOSE,
            narration=title,
            timing="explicit",
            duration=None,
            start=start,
            end=round(start + scene.seconds, 3),
        ),
    )
    shown = {"id": "title", "fact_id": "title", "label": title[:99], "at_s": round(start + scene.seconds / 2, 2)}
    name = f"{border['label']} {border['number']}".strip()
    attach(ledger, scene, {"title": title[:139], "caption": name[:139], "data": scene.data, "beats": [shown]})


def _row(ledger, ident, place, base):
    """The row of a finished opening in visuals.json."""
    data = ledger.data["graphics"]
    occ = data["occurrences"][ident]
    version = data["versions"][occ["current_version"]]
    project = ledger.data.get("project_id"), ledger.data["items"]
    ready = graphics.version_readiness(ledger.root, version, occ, *project, data=ledger.data)
    path = (ledger.root / version["artifact"]["path"]).resolve()
    return {
        "id": "graphic:" + ident,
        "beat": place[0],
        "kind": "graphic",
        "file": path.relative_to(base).as_posix() if path.is_relative_to(base) else str(path),
        "start_s": round(place[1], 3),
        "duration_s": round(place[2], 3),
        "source_in_s": 0.0,
        "approved": bool(ready.get("deliverable")),
    }


# ---------- The command ----------


def _language(project):
    from .brief import load_brief

    return ((load_brief(project).get("source") or {}).get("language") or "")[:2].lower()


def openings_command(args):
    """Make the openings between the chapters and put them, with their silence, into visuals.json."""
    from .rendering import render

    project, voice = args.project, voice_path(args.project, args.voice)
    path = Path(args.visuals).expanduser().resolve() if args.visuals else voice.parent.parent / "visuals.json"
    exported = json.loads(path.read_text(encoding="utf-8"))
    visuals, pauses = exported["visuals"], dict(exported.get("pauses", {}))
    if any(row["id"].startswith("graphic:opening-") for row in visuals):
        raise ValueError(f"{path} has its openings already, and pictures gave way to them: run visuals-export first.")
    settings, rows, scenes, waiting = _settings(args), borders(project, voice, args.chapter), [], {}
    starts = {row["id"]: row["start_s"] for row in _read_voice(voice)["beats"]}
    label = LABELS.get(_language(project), "").upper()
    ledger = Ledger(project, recover=False)
    fps = (ledger.data.get("graphics") or {"profile": graphics.default_profile()})["profile"]["fps"]
    for border in rows:
        setting = settings.get(border["chapter"], {})
        for side in ("old", "new"):
            border[side] = {**border[side], "take": str(voice.parent.parent / border[side]["take"])}
        border["label"] = label
        try:
            if "clip" in setting.get("next", {}):
                first = _named(ledger, setting["next"], border)
                visuals = [*_without(visuals, first["beat"], 0.0, first["duration_s"]), first]
            shown = placed(visuals, path.parent, starts)
            begins, seconds = span(border, setting, shown, fps)
            old, new = border["old"], border["new"]
            last = _seen(shown, old["start_s"] + begins - INSIDE_S)
            found = begins, seconds, last, _seen(shown, new["start_s"] + INSIDE_S)
            scenes.append((prepare(ledger, border, setting, found), border, begins))
        except ValueError as exc:
            waiting[border["chapter"]] = str(exc)
            continue
        visuals = _without(visuals, old["id"], begins, begins + seconds)
        pauses[old["id"]] = round(begins + seconds - old["duration_s"], 3)
    with project_lock(project, timeout=command_lock_wait()):
        ledger = Ledger(project)
        for scene, border, begins in scenes:
            bring_sounds(ledger.root, [name for name, _at, _volume in scene.sounds])
            scene.ledger = ledger
            _bind(ledger, scene, border, begins)
    drawn, failed = _render(project, [scene.place["id"] for scene, _border, _begins in scenes])
    ledger = Ledger(project, recover=False)
    for scene, border, begins in scenes:
        ident, beat = scene.place["id"], border["old"]["id"]
        if ident in failed:
            pauses.pop(beat)
        else:
            visuals.append(_row(ledger, ident, (beat, begins, scene.seconds), path.parent))
    order = {beat: number for number, beat in enumerate(starts)}
    visuals.sort(key=lambda row: (order[row["beat"]], row["kind"], row["start_s"]))
    data = {**exported, "visuals": visuals, "pauses": pauses}
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    with project_lock(project, timeout=command_lock_wait()):
        page = render(Ledger(project))
    line = (
        f"{len(scenes) - len(failed)} of {len(rows)} opening(s) in place ({len(drawn)} rendered now), "
        f"{sum(pauses.values()):.1f} s of silence for them, {len(waiting)} waiting, {len(failed)} failed."
    )
    return {
        "summary": {"line": line, "next": "Run the assembler on the episode folder."},
        "file": str(path),
        "review": page,
        "openings": str(folder(project) / OPENINGS),
        "waiting": waiting,
        "failed": failed,
    }
