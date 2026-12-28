"""The two scenes that show a quotation at its source, and the files they are made of.

A written one is the captured page, which turns into the language of the film. A spoken one is the
recording with the person's own voice as a sound of the scene. Every second comes from the voice of
the film, so the words on screen are marked exactly when they are read.
"""

import hashlib
import json
import math
import shutil
from pathlib import Path

from . import page_capture, quote_media
from .chapter_graphics import CARDS, OWN_CODE, _assign
from .ledger import digest
from .models import id_stem
from .quote_texts import marked_words
from .visuals_export import _clip_source, _tokens

WORD_S = 0.5
BEGIN_S = 0.45
EARLY_S = 0.12
KEY_CHARS = 26
KEY_HOLD_S = 1.7
LEAD_IN_S, LEAD_OUT_S = 3.0, 1.5
BOLD = 600
# The translation of small print is set larger than the original: at least this many pixels of a 1080 picture.
READABLE, CARD_WIDTH, LARGEST = 28, 1065, 1.6
# The height of a lower third, for captions that could not be measured.
USUAL_CAPTIONS = 0.2
# Optional sounds of a page, each with its volume beside a finished voice-over: files with these names in a folder of the project's style pack.
SOUNDS = {"quote-open": 0.2, "quote-move": 0.1}


def key_marks(keys, words):
    """{word index: (key number, main)} of the stressed words among the read ones."""
    flat, out = [(token, n) for n, (text, _a, _b) in enumerate(words) for token in _tokens(text)], {}
    for number, key in enumerate(keys, 1):
        wanted = _tokens(key["words"])
        for i in range(len(flat) - len(wanted) + 1):
            if [token for token, _n in flat[i : i + len(wanted)]] == wanted:
                for _token, n in flat[i : i + len(wanted)]:
                    out.setdefault(n, (number, key["main"]))
                break
    # Main phrases that follow each other are one thought: one plate without a seam.
    for n in sorted(out):
        if n - 1 in out and out[n][1] and out[n - 1][1]:
            out[n] = out[n - 1]
    return out


def _read_words(times):
    """[(word, a, b)] in seconds of the scene; a word is painted until the next one starts."""
    rows = times["words"]
    ends = [min(rows[n + 1][1] if n + 1 < len(rows) else b, a + WORD_S) for n, (_t, a, b) in enumerate(rows)]
    return [
        (text, max(0.0, a - times["start"] - EARLY_S), end - times["start"] - EARLY_S)
        for (text, a, _b), end in zip(rows, ends, strict=True)
    ]


def _larger(area, width):
    """How much larger than the original the translation is set, so that it can be read on the screen."""
    letters = sorted(para["size"] for para in area["paras"] for _word in para["words"])
    return min(LARGEST, max(1.0, READABLE / (letters[len(letters) // 2] * CARD_WIDTH / width)))


def translated_paragraphs(area, texts, times, keys, shift):
    """Paragraphs of the scene: the type of the original with the words of the translation, the read ones timed."""
    read, marks = _read_words(times), key_marks(keys, times["words"])
    spoken = [n for n, (text, _a, _b) in enumerate(times["words"]) for _token in _tokens(text)]
    out, at, previous = [], 0, None
    for para, text in zip(area["paras"], texts, strict=True):
        words = []
        for word, inside in marked_words(text):
            row = {"t": word}
            if inside and at < len(spoken):
                n = spoken[at]
                at += len(_tokens(word))
                _t, a, b = read[n]
                row |= {"a": round(a, 3), "b": round(b, 3)}
                if n in marks:
                    row |= {"key": marks[n][0], "main": marks[n][1]}
            words.append(row)
        out.append(
            {
                **{key: round(para[key], 2) for key in ("x", "w")},
                **{key: round(para[key] * area["larger"], 2) for key in ("size", "line")},
                "y": round(para["y"] + shift, 2),
                "gap": round(max(0.0, para["y"] - previous["y"] - previous["h"]), 2) if previous else 0,
                "weight": BOLD if para["weight"] >= BOLD else 400,
                "color": para["color"],
                "paper": para["paper"],
                "words": words,
            }
        )
        previous = para
    return out


def key_lines(times, keys):
    """What a speech scene stresses: groups of short lines that appear as their words are read."""
    read, marks, groups = _read_words(times), key_marks(keys, times["words"]), []
    for n in sorted(n for n, (_number, main) in marks.items() if main):
        text, at, _end = read[n]
        word = text.strip("«»“”\"'.,;:")
        if not groups or marks[n][0] != groups[-1]["key"] or n - groups[-1]["last"] > 1:
            groups.append({"key": marks[n][0], "lines": []})
        lines = groups[-1]["lines"]
        if not lines or len(lines[-1]["text"]) + 1 + len(word) > KEY_CHARS:
            lines.append({"text": word, "at": round(at, 2), "main": True})
        else:
            lines[-1]["text"] += " " + word
        groups[-1]["last"] = n
    seconds, out = times["end"] - times["start"], []
    for n, group in enumerate(groups):
        begins, ends = group["lines"][0]["at"], read[group["last"]][2]
        until = min(ends + KEY_HOLD_S, groups[n + 1]["lines"][0]["at"] - 0.3) if n + 1 < len(groups) else seconds + 1
        out.append({"from": begins, "to": round(until, 2), "lines": group["lines"]})
    return out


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


def _rights(ledger, ref, c, what):
    return {
        "ref": ref,
        "sha256": digest(ledger.root / ref),
        "rendered_use": "permitted" if _allowed(c) else "unknown",
        "raw_redistribution": "restricted",
        "conditions": "Shown as a short quotation with its author, date and address on screen.",
        "evidence": [what],
    }


class Scene:
    """The files of one quotation scene. Its folder is named after all that decides it, so the same scene is made once."""

    def __init__(self, ledger, place, times, card, decided):
        self.ledger, self.place, self.times, self.card = ledger, place, times, card
        self.seconds = round(times["end"] - times["start"], 3)
        self.data, self.media, self.sounds = {}, [], []
        self.voice_of: dict | None = None
        known = json.dumps([times, card, digest(CARDS / f"{card}.jsx"), *decided], sort_keys=True, default=str)
        self.name = f"{place['id']}-{hashlib.sha256(known.encode()).hexdigest()[:10]}"
        self.folder = ledger.root / "graphics-data" / "quotes" / self.name
        self.folder.mkdir(parents=True, exist_ok=True)

    def ref(self, name):
        return f"graphics-data/quotes/{self.name}/{name}"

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


def document_scene(ledger, job, record, found):
    """The original page that turns into the language of the film.

    `job` is (place, its beat, its times); `found` is (captured page, visible area, first quoted word, backdrop clip).
    """
    (place, _beat, times), (whole, area, word, behind) = job, found
    clips, view = page_capture.sheets(whole, area), {"zoom": 1.15, "x": -7, "y": -7, **(record.get("view") or {})}
    cut = _clip_source(ledger.root, behind) if behind else None
    clip_of = [behind["id"], behind["segment"], str(cut[0])] if behind and cut else None
    own = own_recording(record)
    decided = [record["labels"], record["page"], clips, view, clip_of, own]
    scene = Scene(ledger, place, times, "document", decided)
    sheet = next(clip for clip in reversed(clips) if clip["y"] <= word[2])
    shift = sheet["at"] - sheet["y"]
    files = [scene.folder / f"page-{n}.png" for n in range(len(clips))]
    _capture(record, clips, files)
    what = f"{record['page']['url']} captured {record['page']['captured']}"
    images = [{"src": scene.add(file.name, None, what), **_box(clip)} for clip, file in zip(clips, files, strict=True)]
    if behind and cut:
        path, start, length, _ready = cut
        target = scene.folder / "backdrop.mp4"
        if not target.is_file():
            quote_media.cut_backdrop(path, start, min(length / 1000, scene.seconds), scene.seconds, target)
        view["src"] = scene.add(target.name, behind, f"Backdrop from {behind['id']}")
    area["larger"] = _larger(area, _shapes(whole, clips)[-1]["w"])
    begin = max(0.05, round(times["words"][0][1] - times["start"] - EARLY_S - BEGIN_S, 3))
    top, bottom, quote = (round(y + shift, 2) for y in (area["top"], area["bottom"], word[2]))
    scene.data = {
        "images": images,
        "shapes": _shapes(whole, clips),
        "area": {"top": top, "bottom": bottom, "quote": quote, "from_start": area["from_start"]},
        "paras": translated_paragraphs(area, record["page"]["texts"], times, record["labels"]["keys"], shift),
        "labels": _labels(record, record["page"]["url"]),
        "begin": begin,
        "backdrop": view if clip_of else None,
    }
    scene.sounds = [("quote-open", 0.0), ("quote-move", max(0.0, begin - 1.2))]
    if own:
        scene.sounds.append((_voice(ledger, scene, _bring_recording(ledger, own["own"]), None), 0.0))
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


def _bring_recording(ledger, own):
    """Keep a copy in the project, because the given file may move."""
    source = Path(own["file"]).expanduser()
    path = ledger.root / "graphics-data" / "quotes" / "recordings" / f"own-{digest(source)[:12]}{source.suffix}"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)
    span = {"path": path, "first_s": float(own["from_s"]), "last_s": float(own["to_s"])}
    return {**span, "own_to_s": float(own["own_voice_to_s"])} if own.get("own_voice_to_s") else span


def _voice(ledger, scene, recording, video):
    """Cut the recording for the time of its scene; returns the name of the person's voice among the sounds."""
    times = scene.times
    first, last = times["words"][0][1] - times["start"], times["words"][-1][2] - times["start"]
    # The person is heard as soon as the narrator is silent.
    heard = min(first, max(0.0, first - quote_media.AHEAD_S, times["silence"] - times["start"] + 0.1))
    voice = ledger.root / "sounds" / f"quote-{scene.name}.wav"
    if not voice.is_file() or (video and not video.is_file()):
        voice.parent.mkdir(parents=True, exist_ok=True)
        when = {"first": first, "last": last, "heard": heard, "level": times["level"]}
        quote_media.cut_recording(recording, when, scene.seconds, (video, voice))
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
    known = record.get("captions") or {}
    if "height" in known and known.get("clip") in (None, c["id"]):
        return known["height"]
    return None


def speech_scene(project, ledger, job, record, c):
    """The recording with its captions, and the person's voice as a sound of the scene."""
    place, _beat, times = job
    recording, covered = recording_of(project, ledger, place, c), captions_height(record, c)
    if covered is None:
        covered = USUAL_CAPTIONS if (c.get("check") or {}).get("text_over") else 0
    pages = record["labels"].get("pages") or []
    labels = _labels(record, (c.get("own") or {}).get("url") or (pages or [c.get("source_url")])[0])
    decided = [record["labels"], labels["link"], recording, c["approval"]["status"], covered]
    scene = Scene(ledger, place, times, "speech", decided)
    video = scene.folder / "recording.mp4"
    scene.sounds = [(_voice(ledger, scene, recording, video), 0.0)]
    scene.data = {
        "video": scene.add(video.name, c, f"Recording {c['id']}"),
        "seconds": scene.seconds,
        "labels": labels,
        "covered": covered,
        "keys": key_lines(times, record["labels"]["keys"]),
    }
    scene.voice_of = c
    return scene


def bring_sounds(root):
    """Copy the page sounds of the project's style pack into its `sounds` folder, unless they are there."""
    pointer, sounds = root / ".graphics-style-path", root / "sounds"
    if not pointer.is_file():
        return
    pack = Path(pointer.read_text(encoding="utf-8").strip())
    for name in SOUNDS:
        own = next(iter(sorted(pack.glob(f"*/{name}.*"))), None)
        if own and not any(sounds.glob(name + ".*")):
            sounds.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(own, sounds / own.name)


def _effects(scene, fps, frames):
    """The sounds of a scene: the voice of the recording, and the two page sounds when the project has them."""
    out, beside = [], 10 ** ((scene.times["level"] - quote_media.FINISHED) / 20)
    for name, at in scene.sounds:
        path = next(iter(sorted((scene.ledger.root / "sounds").glob(name + ".*"))), None)
        if path is None:
            continue
        start, own = round(at * fps), name in SOUNDS
        seconds = min(quote_media.sound_seconds(path), (frames - start) / fps, 30.0)
        out.append(
            {
                "id": name[:80],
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
                "gain": round(SOUNDS[name] * beside, 3) if own else 1.0,
            }
        )
    return out


def _sounds_kept(root, occ):
    """Whether the sound files are still those of the bound scene; a removed one was cut anew."""
    effects = (occ.get("audio") or {}).get("effects") or []
    return all((root / e["ref"]).is_file() and digest(root / e["ref"]) == e["sha256"] for e in effects)


def bind(ledger, scene, beat, setup):
    """Register a scene and its files; False when nothing about it changed."""
    from .graphics_audio import normalize_audio
    from .graphics_author import _bind

    place, times, card = scene.place, scene.times, scene.place["card"]
    moved = {**place, "start_s": times["start"], "seconds": scene.seconds, "why": place["why"] or card["label"]}
    ident, changed = _assign(ledger, [moved], beat, setup["context"][beat["chapter"]], setup["language"])
    data = ledger.data["graphics"]
    occ, source = data["occurrences"][ident], scene.folder / "AuthorScene.jsx"
    same = not changed and (occ.get("scene_content") or {}).get("source_ref") == scene.ref(source.name)
    if same and _sounds_kept(ledger.root, occ):
        return False
    for key in ("facts", "props_before_facts", "background", "audio"):
        occ.pop(key, None)
    said = (occ["timing"]["start_s"] or 0) + times["words"][0][1] - times["start"]
    payload = {
        "title": card["big"][:139],
        "caption": (card["source"] or card["label"] or place["why"])[:139],
        "data": scene.data,
        "beats": [{"id": "said", "fact_id": "said", "label": card["big"][:99], "at_s": round(said, 2)}],
    }
    shutil.copyfile(CARDS / f"{scene.card}.jsx", source)
    (scene.folder / "content.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    occ["asset_refs"], occ["material_use"] = [], []
    occ.setdefault("work", {}).setdefault("checkpoints", [])
    occ["work"].setdefault("repairs", [])
    bound = _bind(ledger.root, scene.folder, occ, OWN_CODE, {})
    for ref, candidate, what in scene.media:
        bound["asset_refs"].append(ref)
        bound["material_use"].append(_rights(ledger, ref, candidate, what))
    effects = _effects(scene, data["profile"]["fps"], bound["timing"]["duration_in_frames"])
    if effects:
        bound["audio"] = normalize_audio(ledger.root, {"effects": effects}, data["profile"], bound["timing"])
    data["occurrences"][ident] = bound
    ledger.save("chapter-quote")
    return True
