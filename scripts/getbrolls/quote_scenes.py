"""The scenes that show a quotation at its source, and the files they are made of.

A written one is the captured page, a spoken one the recording with the person's own voice as a sound
of the scene. Beside either of them opens one sheet with the date, the person and the translation.
Every second comes from the voice of the film, so the words turn dark exactly when they are read.
"""

import hashlib
import json
import math
import re
import shutil
from argparse import Namespace
from pathlib import Path

from . import graphics, page_capture, quote_media
from .chapter_graphics import CARDS, OWN_CODE, _assign
from .ledger import digest
from .models import id_stem
from .visuals_export import _clip_source, _tokens

CARD = CARDS / "quote.jsx"
WORD_S = 0.5
EARLY_S = 0.12
LEAD_IN_S, LEAD_OUT_S = 3.0, 1.5
# The sheet opens this long before the first word, but not in the very first frames of the scene, and the original never
# stands alone for longer than this: the date belongs on the screen.
OPENS_S, SOONEST_S, ALONE_S = 1.0, 0.12, 3.0
# Where the middle and the height of a face are taken to be when nobody is seen: no enlargement, no shift.
NO_FACE = [0.5, 0.36, 0.36]
# The footage behind a page, and the person in it: seen beside the page, left or right, while that stands alone.
BEHIND = {"zoom": 1.15, "x": -7, "y": -7}
BESIDE_PAGE = {"x": 0.107, "y": 0.435, "tall": 0.6, "nearest": 1.9}
# The height of a lower third, for captions that could not be measured.
USUAL_CAPTIONS = 0.2
# Optional sounds of a page, each with its volume beside a finished voice-over: files with these names in a folder of the project's style pack.
SOUNDS = {"quote-open": 0.2, "quote-move": 0.1}


def phrase_at(phrase, words):
    """(first, last) index of the words that say a phrase, or None."""
    flat, wanted = [(token, n) for n, word in enumerate(words) for token in _tokens(word)], _tokens(phrase)
    for i in range(len(flat) - len(wanted) + 1 if wanted else 0):
        if [token for token, _n in flat[i : i + len(wanted)]] == wanted:
            return flat[i][1], flat[i + len(wanted) - 1][1]
    return None


def key_marks(keys, words):
    """{word index: (key number, main)} of the stressed words among the read ones."""
    out = {}
    for number, key in enumerate(keys, 1):
        first, last = phrase_at(key["words"], words) or (0, -1)
        for n in range(first, last + 1):
            out.setdefault(n, (number, key["main"]))
    # Main phrases that follow each other are one thought: one plate without a seam.
    for n in sorted(out):
        if n - 1 in out and out[n][1] and out[n - 1][1]:
            out[n] = out[n - 1]
    return out


def read_words(times, keys):
    """The words of the sheet in seconds of the scene; a word is painted until the next one starts."""
    rows, out = times["words"], []
    marks = key_marks(keys, [text for text, _a, _b in rows])
    for n, (text, a, b) in enumerate(rows):
        until = min(rows[n + 1][1] if n + 1 < len(rows) else b, a + WORD_S)
        # A comma of the sentence around it does not belong to the quotation.
        word = {"t": text if n + 1 < len(rows) else re.sub(r"[,;:]+$", "", text)}
        word["a"], word["b"] = (round(max(0.0, at - times["start"] - EARLY_S), 3) for at in (a, until))
        if n in marks:
            word["key"], word["main"] = marks[n]
        out.append(word)
    return out


def _spread(record, times, link):
    """What both kinds of scenes share: the sheet with its words and captions, and when it opens."""
    words = read_words(times, record["labels"]["keys"])
    return {
        "seconds": round(times["end"] - times["start"], 3),
        "opens": round(max(SOONEST_S, min(ALONE_S, words[0]["a"] - OPENS_S)), 3),
        "words": words,
        "labels": _labels(record, link),
    }


def measured(record, key, c):
    """What a model or a person said about the picture of a clip, or None when nobody has looked at it."""
    known = record.get(key) or {}
    return known if known and known.get("clip") in (None, c["id"]) else None


def _labels(record, link):
    labels = record["labels"]
    return {
        "date": [line.strip() for line in labels["date"] if line.strip()][:2],
        "name": labels["name"].strip(),
        "role": labels["role"].strip(),
        "place": labels["where"].strip(),
        "link": page_capture.shown_link(link) if link else "",
        "translated": (record.get("page") or {}).get("translated") or "",
    }


def _allowed(c):
    """A captured page is a short quotation; footage may be used once a person approved and permitted it."""
    return c is None or (c["approval"]["status"] == "approved" and (c.get("rights") or {}).get("status") == "permitted")


def _rights(scene, ref, c, what):
    return {
        "ref": ref,
        "sha256": digest(scene.ledger.root / ref),
        "rendered_use": "permitted" if _allowed(c) else "unknown",
        "raw_redistribution": "restricted",
        "conditions": scene.conditions,
        "evidence": [what],
    }


class Scene:
    """The files of one scene. Its folder is named after all that decides it, so the same scene is made once.

    `place` gives its id, `times` its seconds and the loudness of the narrator. `media` are (file, clip, what it is) and
    `sounds` (name, second, volume), where the voice of a recording has no volume of its own.
    """

    card, kept = CARD, "quotes"
    conditions = "Shown as a short quotation with its author, date and address on screen."

    def __init__(self, ledger, place, times, decided):
        self.ledger, self.place, self.times = ledger, place, times
        self.seconds = round(times["end"] - times["start"], 3)
        self.data, self.media = {}, []
        self.sounds: list[tuple[str, float, float | None]] = []
        self.voice_of: dict | None = None
        known = json.dumps([times, digest(self.card), *decided], sort_keys=True, default=str)
        self.name = f"{place['id']}-{hashlib.sha256(known.encode()).hexdigest()[:10]}"
        self.folder = ledger.root / "graphics-data" / self.kept / self.name
        self.folder.mkdir(parents=True, exist_ok=True)

    def ref(self, name):
        return f"graphics-data/{self.kept}/{self.name}/{name}"

    def add(self, name, candidate, what):
        """Take a file of the folder into the scene; returns the address under which the scene opens it."""
        self.media.append((self.ref(name), candidate, what))
        return "refs/" + self.ref(name)


def _capture(record, clips, files):
    """Save the asked clips of the page, from the web or from the picture that was prepared for it."""
    page = record["page"]
    if all(file.is_file() for file in files):
        return
    if page.get("saved"):
        for clip, file in zip(clips, files, strict=True):
            quote_media.crop_picture(Path(page["saved"]) / "page.png", clip, page_capture.SCALE, file)
    else:
        page_capture.open_page(page["url"], clips, files)


def _shapes(whole, clips):
    """The pieces of paper of a page: the bubble and the photo of a post, else one sheet for each clip."""
    if not whole["shapes"]:
        return [{**_box(clip), "r": 6, "image": n} for n, clip in enumerate(clips)]
    foot = clips[0]["y"] + clips[0]["h"]
    return [
        {**{key: shape[key] for key in ("x", "y", "w", "r")}, "h": min(shape["h"], foot - shape["y"]), "image": 0}
        for shape in whole["shapes"]
    ]


def _box(clip):
    return {"x": clip["x"], "y": clip["at"], "w": clip["w"], "h": clip["h"]}


def _view_behind(record, c):
    """How the footage behind a page is enlarged and moved, so that its person is seen beside the page."""
    view, face = dict(BEHIND), (measured(record, "face", c) or {}).get("at")
    if face:
        zoom = min(BESIDE_PAGE["nearest"], max(BEHIND["zoom"], BESIDE_PAGE["tall"] / face[2]))
        view["zoom"] = round(zoom, 3)
        beside = BESIDE_PAGE["x"] if face[0] <= 0.5 else 1 - BESIDE_PAGE["x"]  # noqa: PLR2004 - the middle
        for key, middle, to in (("x", face[0], beside), ("y", face[1], BESIDE_PAGE["y"])):
            view[key] = round(min(0.0, max(100 - 100 * zoom, 100 * (to - middle * zoom))), 2)
    return {**view, **(record.get("view") or {})}


def stressed_phrases(record):
    return [key["words"] for key in record["labels"]["keys"] if key["main"]]


def _stressed(record, words, quoted, shift):
    """[{a, b, rows}]: each main thought in the original, painted while its translation is read."""
    out, original = [], record["page"].get("stressed") or {}
    for phrase in stressed_phrases(record):
        read = phrase_at(phrase, [word["t"] for word in words])
        there = phrase_at(original.get(phrase) or "", [word[0] for word in quoted["words"]])
        if read and there:
            rows = _boxes(quoted["words"][there[0] : there[1] + 1], quoted["line"], shift)
            out.append({"a": words[read[0]]["a"], "b": words[read[1]]["b"], "rows": rows})
    return out


def _boxes(words, line, shift):
    return [
        {key: round(value + (shift if key == "y" else 0), 2) for key, value in row.items()}
        for row in page_capture.rows(words, line)
    ]


def document_scene(ledger, job, record, found):
    """The original page with the sheet beside it.

    `job` is (place, its beat, its times); `found` is (captured page, the passage on it, backdrop clip).
    """
    (place, _beat, times), (whole, quoted, behind) = job, found
    clips = page_capture.sheets(whole, quoted, record["page"].get("starts") or "")
    cut = _clip_source(ledger.root, behind) if behind else None
    view = _view_behind(record, behind) if cut else None
    clip_of = [behind["id"], behind["segment"], str(cut[0])] if behind and cut else None
    own = own_recording(record)
    scene = Scene(ledger, place, times, [record["labels"], record["page"], clips, view, clip_of, own])
    sheet = next(clip for clip in reversed(clips) if clip["y"] <= quoted["top"])
    shift = sheet["at"] - sheet["y"]
    files = [scene.folder / f"page-{n}.png" for n in range(len(clips))]
    _capture(record, clips, files)
    what = f"{record['page']['url']} captured {record['page']['captured']}"
    images = [{"src": scene.add(file.name, None, what), **_box(clip)} for clip, file in zip(clips, files, strict=True)]
    if behind and cut and view:
        path, start, length, _ready = cut
        target = scene.folder / "backdrop.mp4"
        if not target.is_file():
            quote_media.cut_backdrop(path, start, min(length / 1000, scene.seconds), scene.seconds, target)
        view["src"] = scene.add(target.name, behind, f"Backdrop from {behind['id']}")
    scene.data = _spread(record, times, record["page"]["url"])
    scene.data["page"] = {
        "images": images,
        "shapes": _shapes(whole, clips),
        "rows": _boxes(quoted["words"], quoted["line"], shift),
        "size": quoted["size"],
        "column": [round(edge, 2) for edge in quoted["column"]],
        "paper": quoted["paper"],
        "fades_from": round(quoted["begins"] + shift, 2) if whole["shapes"] else sheet["at"],
        "stressed": _stressed(record, scene.data["words"], quoted, shift),
    }
    scene.data["backdrop"] = view
    scene.sounds = [(name, at, SOUNDS[name]) for name, at in zip(SOUNDS, (0.0, scene.data["opens"]), strict=True)]
    if own:
        scene.sounds.append((_voice(ledger, scene, _bring_recording(ledger, own["own"]), None), 0.0, None))
        scene.voice_of = own
    return scene


def own_recording(record):
    """A recording given by hand, in the shape of a candidate, or None. Only the person can permit its use."""
    own = record.get("recording")
    if not own:
        return None
    allowed = bool(own.get("permitted"))
    return {
        "id": own.get("url") or Path(own["file"]).name,
        "source_url": own.get("url"),
        "approval": {"status": "approved" if allowed else "pending"},
        "rights": {"status": "permitted" if allowed else "unknown"},
        "check": {"text_over": bool(own.get("covered"))},
        "own": own,
    }


def own_backdrop(own):
    """Footage given by hand for the place behind a page, in the shape of a candidate with its file."""
    span = {"start_s": float(own["from_s"]), "end_s": float(own["to_s"])}
    return {
        **(own_recording({"recording": own}) or {}),
        "local_path": str(Path(own["file"]).expanduser()),
        "segment": span,
    }


def _bring_recording(ledger, own):
    """Keep a copy in the project, because the given file may move."""
    source = Path(own["file"]).expanduser()
    path = ledger.root / "graphics-data" / "quotes" / "recordings" / f"own-{digest(source)[:12]}{source.suffix}"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)
    span = {"path": path, "first_s": float(own["from_s"]), "last_s": float(own["to_s"])}
    if own.get("own_voice_to_s"):
        span["own_to_s"] = float(own["own_voice_to_s"])
    return {**span, "instead": own["instead"]} if own.get("instead") else span


def _when(times):
    """The seconds of a scene by which its recording is cut, and the loudness of the translator."""
    first, last = times["words"][0][1] - times["start"], times["words"][-1][2] - times["start"]
    # The person is heard as soon as the narrator is silent.
    heard = min(first, max(0.0, first - quote_media.AHEAD_S, times["silence"] - times["start"] + 0.1))
    return {"first": first, "last": last, "heard": heard, "level": times["level"]}


def _voice(ledger, scene, recording, video):
    """Cut the recording for the time of its scene; returns the name of the person's voice among the sounds."""
    voice = ledger.root / "sounds" / f"quote-{scene.name}.wav"
    if not voice.is_file() or (video and not video.is_file()):
        voice.parent.mkdir(parents=True, exist_ok=True)
        quote_media.cut_recording(recording, _when(scene.times), scene.seconds, (video, voice))
    return voice.stem


def recording_of(project, ledger, place, c):
    """{path, first_s, last_s}: a file in which the quoted words are heard; a small one is fetched when none is here."""
    from . import social
    from .chapter_catalog import catalogue
    from .chapter_fragments import fetch_small

    if c.get("own"):
        return _bring_recording(ledger, c["own"])
    shot = next((s for s in place["shots"] if s["video"] == c["source_id"] and "to" in s), None)
    said = c.get("speech") or (shot and {"from_s": shot["t"], "to_s": shot["to"]})
    if not said:
        raise ValueError(f"{place['id']}: the chosen clip is not marked with the seconds of the quotation.")
    output = c.get("output") or {}
    if output.get("verified") and output.get("path") and quote_media.has_sound(ledger.root / output["path"]):
        path, origin = ledger.root / output["path"], c["segment"]["start_s"]
    else:
        origin, end = max(0.0, said["from_s"] - LEAD_IN_S), said["to_s"] + LEAD_OUT_S
        folder = ledger.root / "graphics-data" / "quotes" / "recordings"
        path = folder / f"{id_stem(c['source_id'])}-{origin:.1f}-{end:.1f}.mp4"
        if not path.is_file():
            folder.mkdir(parents=True, exist_ok=True)
            url = catalogue(project)["videos"][c["source_id"]]["url"]
            raw, _warnings = social.run(["--dump-single-json", "--skip-download", "--", url], timeout=90, op="metadata")
            part = path.with_suffix(".part.mp4")
            fetch_small(json.loads(raw), part, origin, end, sound=True)
            part.replace(path)
    return {"path": path, "first_s": max(0.0, said["from_s"] - origin), "last_s": said["to_s"] - origin}


def captions_height(record, c):
    """How much of the picture's height captions of others take at its foot; None when nobody has measured it."""
    return (measured(record, "captions", c) or {}).get("height")


def _faces(face, recording, scene, video):
    """[{from, at}]: where the face stands from a second of the scene on, one entry for every shot that is seen."""
    known = face.get("shots") or [{"from_s": 0.0, "at": face.get("at")}]
    if window := recording.get("window"):
        left, top, wide = window
        inside = [
            row["at"] and [(row["at"][0] - left) / wide, (row["at"][1] - top) / wide, row["at"][2] / wide]
            for row in known
        ]
        known = [{**row, "at": at and [round(share, 3) for share in at]} for row, at in zip(known, inside, strict=True)]
    if len(known) == 1:
        return [{"from": 0, "at": known[0]["at"] or NO_FACE}]
    out = []
    for start, second in quote_media.shots_of_scene(recording, _when(scene.times), scene.seconds, video):
        shot = next((row for row in reversed(known) if row["from_s"] <= second), known[0])
        out.append({"from": round(start, 3), "at": shot["at"] or NO_FACE})
    return out


def speech_scene(project, ledger, job, record, c):
    """The recording with the sheet beside it, and the person's voice as a sound of the scene."""
    place, _beat, times = job
    recording, covered = recording_of(project, ledger, place, c), captions_height(record, c)
    if covered is None:
        covered = USUAL_CAPTIONS if (c.get("check") or {}).get("text_over") else 0
    captions, face = measured(record, "captions", c) or {}, measured(record, "face", c) or {}
    above = captions.get("above") or 0
    if captions.get("window"):
        recording = {**recording, "window": captions["window"]}
    pages = record["labels"].get("pages") or []
    data = _spread(record, times, (c.get("own") or {}).get("url") or (pages or [c.get("source_url")])[0])
    decided = [record["labels"], data["labels"]["link"], recording, c["approval"]["status"], covered, above, face]
    scene = Scene(ledger, place, times, decided)
    video = scene.folder / "recording.mp4"
    scene.sounds = [(_voice(ledger, scene, recording, video), 0.0, None)]
    picture = {"src": scene.add(video.name, c, f"Recording {c['id']}"), "covered": covered, "above": above}
    scene.data = {**data, "video": {**picture, "faces": _faces(face, recording, scene, video)}}
    scene.voice_of = c
    return scene


def bring_sounds(root, names=tuple(SOUNDS)):
    """Copy the named sounds of the project's style pack into its `sounds` folder, unless they are there."""
    pointer, sounds = root / ".graphics-style-path", root / "sounds"
    if not pointer.is_file():
        return
    pack = Path(pointer.read_text(encoding="utf-8").strip())
    for name in names:
        own = next(iter(sorted(pack.glob(f"*/{name}.*"))), None)
        if own and not any(sounds.glob(name + ".*")):
            sounds.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(own, sounds / own.name)


def _effects(scene, fps, frames):
    """The sounds of a scene: the voice of the recording, and its effects when the project has their files."""
    out, beside = [], 10 ** ((scene.times["level"] - quote_media.FINISHED) / 20)
    for number, (name, at, volume) in enumerate(scene.sounds):
        path = next(iter(sorted((scene.ledger.root / "sounds").glob(name + ".*"))), None)
        if path is None:
            continue
        start, own = round(at * fps), volume is not None
        again = any(before == name for before, *_rest in scene.sounds[:number])
        seconds = min(quote_media.sound_seconds(path), (frames - start) / fps, 30.0)
        out.append(
            {
                "id": f"{name[:76]}-{number}" if again else name[:80],
                "ref": "sounds/" + path.name,
                "source_url": None,
                "terms_url": None,
                "license": "Placed in the project by its author" if own else "Voice of the quoted recording",
                "conditions": "Used as a sound of the scene.",
                "rendered_use": "permitted" if own or _allowed(scene.voice_of) else "unknown",
                "raw_redistribution": "restricted",
                "start_frame": start,
                "source_start_s": 0,
                "duration_s": math.floor(seconds * fps) / fps,
                "gain": round(volume * beside, 3) if own else 1.0,
            }
        )
    return out


def _sounds_kept(root, occ):
    """Whether the sound files are still those of the bound scene; a removed one was cut anew."""
    effects = (occ.get("audio") or {}).get("effects") or []
    return all((root / e["ref"]).is_file() and digest(root / e["ref"]) == e["sha256"] for e in effects)


def attach(ledger, scene, payload):
    """Give a registered scene its card, its content, its files with their rights and its sounds.

    False when it has all of them already."""
    from .graphics_audio import normalize_audio
    from .graphics_author import _bind

    data, ident, source = ledger.data["graphics"], scene.place["id"], scene.folder / "AuthorScene.jsx"
    occ = data["occurrences"][ident]
    if (occ.get("scene_content") or {}).get("source_ref") == scene.ref(source.name) and _sounds_kept(ledger.root, occ):
        return False
    for key in ("facts", "props_before_facts", "background", "audio"):
        occ.pop(key, None)
    shutil.copyfile(scene.card, source)
    (scene.folder / "content.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    occ["asset_refs"], occ["material_use"] = [], []
    occ.setdefault("work", {}).setdefault("checkpoints", [])
    occ["work"].setdefault("repairs", [])
    bound = _bind(ledger.root, scene.folder, occ, OWN_CODE, {})
    for ref, candidate, what in scene.media:
        bound["asset_refs"].append(ref)
        bound["material_use"].append(_rights(scene, ref, candidate, what))
    effects = _effects(scene, data["profile"]["fps"], bound["timing"]["duration_in_frames"])
    if effects:
        bound["audio"] = normalize_audio(ledger.root, {"effects": effects}, data["profile"], bound["timing"])
    data["occurrences"][ident] = bound
    ledger.save("chapter-scene")
    return True


def _is_registered(root, scene, occ, start, style):
    same_files = (occ.get("scene_content") or {}).get("source_ref") == scene.ref("AuthorScene.jsx")
    same_time = (occ["timing"]["start_s"], occ["timing"]["end_s"]) == (start, round(start + scene.seconds, 3))
    return same_files and same_time and occ.get("style_revision") == style and _sounds_kept(root, occ)


def register(ledger, scene, told):
    """Register a scene that is no graphic of the plan, and attach its files.

    `told` is what its record says: chapter, context, purpose, narration, title, caption, and `start_s` on the clock of
    the film. A scene that is registered already with these files at this second is left as it is, with its rights."""
    ident, start = scene.place["id"], round(told["start_s"], 3)
    data = ledger.data.get("graphics") or {}
    before = data.get("occurrences", {}).get(ident)
    if before and _is_registered(ledger.root, scene, before, start, data.get("current_style_revision")):
        return False
    graphics.assign_command(
        ledger,
        Namespace(
            scene=ident,
            occurrence=ident,
            template="custom",
            replace_template=False,
            chapter=told["chapter"],
            chapter_context=told["context"],
            purpose=told["purpose"],
            narration=told["narration"],
            timing="explicit",
            duration=None,
            start=start,
            end=round(start + scene.seconds, 3),
        ),
    )
    ledger.data["graphics"]["occurrences"][ident].pop("scene_content", None)
    shown = {"id": "title", "fact_id": "title", "label": told["title"][:99]}
    shown["at_s"] = round(start + scene.seconds / 2, 2)
    payload = {"title": told["title"][:139], "caption": told["caption"][:139], "data": scene.data, "beats": [shown]}
    return attach(ledger, scene, payload)


def bind(ledger, scene, beat, setup):
    """Register a quotation scene and its files; False when nothing about it changed."""
    place, times, card = scene.place, scene.times, scene.place["card"]
    moved = {**place, "start_s": times["start"], "seconds": scene.seconds, "why": place["why"] or card["label"]}
    ident, changed = _assign(ledger, [moved], beat, setup["context"][beat["chapter"]], setup["language"])
    occ = ledger.data["graphics"]["occurrences"][ident]
    if changed:
        occ.pop("scene_content", None)
    said = (occ["timing"]["start_s"] or 0) + times["words"][0][1] - times["start"]
    payload = {
        "title": card["big"][:139],
        "caption": (card["source"] or card["label"] or place["why"])[:139],
        "data": scene.data,
        "beats": [{"id": "said", "fact_id": "said", "label": card["big"][:99], "at_s": round(said, 2)}],
    }
    return attach(ledger, scene, payload)
