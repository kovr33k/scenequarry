"""A synthetic two-chapter project for the chapter commands: beats, dossier, voice and viewed footage."""

import json
from pathlib import Path

import _isolation  # noqa: F401
from _cli import run_cli

from getbrolls.beats_import import text_sha256
from getbrolls.chapter_script import folder

ONE, TWO, THREE = "AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC"
INTRO = "El director habla en Viena. La planta enriquece uranio al 60 % desde hace un año."
SPEECH = "Dijo: «No quiero ninguna bomba, pero haremos lo mismo»."
BEATS = [
    {
        "id": "intro",
        "chapter": "ch-1",
        "text": INTRO,
        "claims": [{"quote": "enriquece uranio al 60 %", "degree": "confirmed", "conclusions": ["conclusion:1"]}],
    },
    {
        "id": "speech",
        "chapter": "ch-1",
        "text": SPEECH,
        "claims": [{"quote": SPEECH, "degree": "confirmed", "conclusions": ["conclusion:2"]}],
    },
    {"id": "later", "chapter": "ch-2", "text": "Otro capítulo empieza aquí."},
]
DOSSIER = f"""# Dossier

### [[conclusion:1]] The plant enriches to 60 percent

The agency reports 60 percent (Agency report, 12.05.2026). [[material:report.pdf]]

### [[conclusion:2]] The leader said it on camera

He says it in https://www.youtube.com/watch?v={TWO}&t=30s (Channel, 18.03.2018). [[material:youtube-{TWO}-transcript.txt]]
"""


def words(text, step=0.4):
    return [
        {"text": w, "start_s": round(n * step, 3), "end_s": round(n * step + 0.3, 3)}
        for n, w in enumerate(text.split())
    ]


def write_voice(episode, beats=("intro", "speech")):
    """voice.json for some beats, one after another; every word lasts 0.4 s."""
    rows, clock = [], 10.0
    for beat in BEATS:
        if beat["id"] in beats:
            spoken = words(beat["text"])
            length = round(len(spoken) * 0.4, 3)
            rows.append(
                {"id": beat["id"], "text_sha256": text_sha256(beat["text"]), "take": f"voice/{beat['id']}.wav"}
                | {"start_s": clock, "duration_s": length, "pause_after_s": 0.5, "words": spoken}
            )
            clock = round(clock + length + 0.5, 3)
    path = episode / "voice" / "voice.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"format": 1, "episode": "episode", "beats": rows}), encoding="utf-8")


def make_project(root):
    episode = Path(root).resolve() / "episode"
    (episode / "dossier").mkdir(parents=True)
    (episode / "dossier" / "v1.md").write_text(DOSSIER, encoding="utf-8")
    beats = {"format": 1, "episode": {"slug": "episode", "language": "es-ES"}, "beats": BEATS}
    (episode / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    project = episode / "pictures"
    project.mkdir()
    run_cli("import-beats", "--beats", episode / "beats.json", project=project)
    write_voice(episode)
    return project


def video(ident, title="A video", **changes):
    row = {
        "id": ident,
        "url": f"https://www.youtube.com/watch?v={ident}",
        "title": title,
        "channel": "Channel",
        "verified": False,
        "date": "20260101",
        "length_s": 120,
        "height": 1080,
        "free": False,
        "limits": [],
        "cells": [5.0, 15.0, 25.0],
        "found_by": ["search:x"],
        "same_as": None,
        "source": "official",
        "logo": "",
        "shots": [
            {"t": 5.0, "shows": "A person at a desk", "kind": "person_speaking", "text_over": False, "sharp": True},
            {"t": 15.0, "shows": "A plant from the air", "kind": "place", "text_over": True, "sharp": True},
            {"t": 25.0, "shows": "A blurred frame", "kind": "other", "text_over": False, "sharp": False},
        ],
    }
    return {**row, **changes}


def save(project, name, data):
    path = folder(project) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def save_catalogue(project, *videos):
    save(project, "catalogue.json", {"format": 1, "videos": {v["id"]: v for v in videos}})


def wish(ident, kind="place", line="La planta", **changes):
    """One wanted picture, as chapter-wanted saves it."""
    row = {
        "id": ident,
        "beat": ident.rpartition("-")[0],
        "chapter": "ch-1",
        "line": line,
        "start_s": 0.0,
        "seconds": 3.0,
        "kind": kind,
        "purpose": "Mostrar que existe",
        "shows": "La planta desde el aire",
        "not_this": "otra planta",
        "names": ["Natanz"],
        "speaker": "The Leader" if kind == "speech" else "",
        "occasion": "a 2018 interview" if kind == "speech" else "",
        "queries": [] if kind == "graphics" else [f"{ident} first", f"{ident} second"],
        "stand_in": "",
        "stand_in_kind": "none",
        "stand_in_query": "",
        "card": None,
        "need": f"{ident}:00000000",
    }
    return {**row, **changes}


def save_wanted(project, *places):
    save(project, "wanted.json", {"format": 1, "places": list(places)})


def place(ident, kind="footage", line="La planta", **changes):
    beat, _, _number = ident.rpartition("-")
    row = {
        "id": ident,
        "beat": beat,
        "chapter": "ch-1",
        "kind": kind,
        "wants": "graphics" if kind == "graphics" else "event",
        "line": line,
        "start_s": 0.0,
        "seconds": 2.0,
        "why": "La planta desde el aire",
        "shots": [{"video": ONE, "t": 15.0, "kind": "place"}] if kind == "footage" else [],
        "queries": ["plant aerial"],
        "card": None,
        "grade": "exact",
        "purpose": "Mostrar que existe",
        "shows": "La planta desde el aire",
        "not_this": "otra planta",
        "missing": "",
        "need": f"{ident}:00000000",
    }
    return {**row, **changes}


def save_plan(project, *places):
    save(project, "plan.json", {"format": 1, "places": list(places)})
