"""Quoted words of a planned chapter, shown at their source and never as a graphic.

Said on camera: the recording itself, with the person's own voice under the translator. Written: the
original page as it is. Beside either of them opens a sheet with the date, the person and the words
that the voice reads. Models find the page, the quotation on it and its main thought, and say where
the face is; code captures the page, checks the answers and takes every second from the voice. What
was found stays in `chapter/quotes.json`, where a person or an agent can correct it.
"""

import json
import re
import tempfile
from argparse import Namespace
from pathlib import Path

from . import graphics, quote_media
from .chapter_catalog import catalogue
from .chapter_draft import _chosen, _voice
from .chapter_graphics import _scene_lock, _waiting
from .chapter_plan import PLAN, plan
from .chapter_script import USAGE, chapter_beats, dossier_conclusions, folder, read, update
from .chapter_wanted import QUOTED_KINDS, SHORTEST_PLACE_S, WANTED, quoted
from .codex_agent import in_parallel, usage_lines, usage_since
from .http import SourceRefusedError
from .ledger import Ledger, atomic_write
from .models import now
from .quote_scenes import (
    bind,
    bring_sounds,
    captions_height,
    document_scene,
    measured,
    own_backdrop,
    own_recording,
    phrase_at,
    recording_of,
    speech_scene,
    stressed_phrases,
)
from .quote_texts import (
    ask_labels,
    ask_look,
    ask_stressed,
    ask_words,
    find_page,
    materials,
    sources,
    wrong_labels,
)
from .runtime import command_lock_wait, project_lock, record_warning
from .storyboard_sheets import label_pictures
from .visuals_export import _clip_source, _tokens

QUOTES = "quotes.json"
# The viewer sees the page in its own language, or hears the person, before the translation begins.
LEAD_S = {"document": 2.6, "speech": quote_media.AHEAD_S}
LONGEST_PAUSE_S = 2.0
QUOTES_PER_CALL = 8
RECORDINGS_PER_LOOK = 6
# How much of the footage behind a page is looked at for the face.
LOOK_S = 12.0
WITH_PEOPLE = ("speech", "person", "event")

# ---------- What is quoted, and when ----------


def spoken_at_source(place):
    """Whether the plan or its corrections hold the very recording in which these words are said."""
    if place.get("recording"):
        return place["recording"] == "picture"
    shot = (place.get("shots") or [{}])[0]
    return place["wants"] == "speech" and place["kind"] == "footage" and place["grade"] == "exact" and "to" in shot


def _words(beat):
    """[(word, start, end)] of a beat in seconds from its start, evenly spread when it has no voice yet."""
    if beat["words"]:
        origin = beat["start_s"]
        return [(w["text"], w["start_s"] - origin, w["end_s"] - origin) for w in beat["words"]]
    words = beat["text"].split()
    step = beat["seconds"] / max(1, len(words))
    return [(word, n * step, (n + 1) * step) for n, word in enumerate(words)]


def in_marks(texts):
    """The words in one pair of quotation marks: the narrator may say a part of them in a sentence of his own."""
    if "«" in texts[0] and "»" in texts[-1]:
        return texts
    texts = [re.sub("[«»]", "", text) for text in texts]
    texts[0] = "«" + texts[0]
    texts[-1] = re.sub(r"[.,;:]*$", lambda stop: "»" + stop[0], texts[-1], count=1)
    return texts


def timing(beat, places, place, pause=0.0):
    """Seconds of a quotation from the beat start: its scene, the pause before it and every word that is read."""
    words, wanted = _words(beat), _tokens(place["card"]["big"])
    flat = [(token, n) for n, (text, _a, _b) in enumerate(words) for token in _tokens(text)]
    begin = max(0.0, place["start_s"] - 0.3)
    found = [
        i
        for i in range(len(flat) - len(wanted) + 1)
        if words[flat[i][1]][1] >= begin and [token for token, _n in flat[i : i + len(wanted)]] == wanted
    ]
    if not wanted or not found:
        raise ValueError(f"{place['id']}: the voice does not say its quotation {place['card']['big'][:60]!r}.")
    first, last = flat[found[0]][1], flat[found[0] + len(wanted) - 1][1]
    mine = [p for p in places if p["beat"] == beat["id"]]
    number = next(n for n, p in enumerate(mine) if p["id"] == place["id"])
    before = mine[number - 1] if number else None
    after = mine[number + 1] if number + 1 < len(mine) else None
    if after is None:
        end = beat["seconds"] + min(pause, LONGEST_PAUSE_S)
    else:
        end = timing(beat, places, after)["start"] if quoted(after) else after["start_s"]
    silence = words[first - 1][2] if first else 0.0
    # The time comes from the picture before, which keeps its shortest length; a silence may be taken whole.
    floor = 0.0
    if before:
        floor = min(silence, place["start_s"] if quoted(before) else before["start_s"] + SHORTEST_PLACE_S)
    lead, read = LEAD_S["speech" if spoken_at_source(place) else "document"], words[first : last + 1]
    shown = in_marks([text for text, _a, _b in read])
    start = max(0.0, min(place["start_s"], max(words[first][1] - lead, floor)))
    return {
        "start": round(start, 3),
        "end": round(max(end, words[last][2]), 3),
        "silence": round(silence, 3),
        "words": [(text, round(a, 3), round(b, 3)) for text, (_said, a, b) in zip(shown, read, strict=True)],
    }


def _candidate(ledger, place):
    """The clip for a place: the person's choice, else the best checked option."""
    c = _chosen(ledger, place)
    return c if c and _clip_source(ledger.root, c) else None


def backdrop(ledger, places, place, record):
    """The clip behind a page: the one its record names or brings, else the nearest of its author, else of the same lines.

    Beside the page a person is enlarged, and captions of others go out of the picture, so such a clip is taken where
    the same lines have nothing clean. An institution, or an author whom nobody filmed, stands before what its lines
    show."""
    named = record.get("backdrop")
    if isinstance(named, dict):
        return own_backdrop(named)
    if named is not None:
        return next((c for c in ledger.data["items"] if c["id"] == named and _clip_source(ledger.root, c)), None)
    name = record["labels"]["name"].split()
    person = name and name[-1][:1].isupper() and not {"de", "del"} & set(name)
    author = set(_tokens(name[-1])) if person else set()

    def shows_author(other):
        line = other["line"] if other["wants"] == "speech" else ""
        seen = set(_tokens(" ".join([other["why"], other["shows"], line])))
        return other["wants"] in WITH_PEOPLE and author <= seen

    def nearest(fits, captions=False):
        found = []
        for other in places:
            shown = other["kind"] == "footage" and other["shots"] and fits(other)
            c = _candidate(ledger, other) if shown else None
            over = bool(c and (c.get("check") or {}).get("text_over"))
            if c and (captions or not over):
                far = [other["beat"] != place["beat"], other["chapter"] != place["chapter"], over]
                found.append(([*far, other["id"] != place["id"], other["wants"] not in WITH_PEOPLE], len(found), c))
        return min(found, key=lambda row: row[:2])[2] if found else None

    found = nearest(shows_author, captions=True) if author else None
    return found or nearest(lambda other: other["beat"] == place["beat"])


# ---------- The command ----------


def _merge(record, given):
    """Put a correction over what is known; captions and page are merged field by field."""
    for key, value in given.items():
        if key in ("labels", "page") and isinstance(value, dict):
            record[key] = {**(record.get(key) or {}), **value}
        elif key not in ("place", "told", "words"):
            record[key] = value


def _given(args):
    """{place id: record} from --file and --page."""
    rows = {}
    if args.file:
        data = json.loads(Path(args.file).expanduser().read_text(encoding="utf-8"))
        rows = {row["place"]: row for row in data["quotes"]}
    for pair in args.page or []:
        ident, _sign, url = pair.partition("=")
        rows.setdefault(ident, {})["page"] = {"url": url}
    return rows


def _recast(args):
    """Apply the corrections that say what is quoted: other words of the line, or that the narrator only tells them.

    They change the wish as well, so that a later plan knows them. Returns the places that are only told."""
    given = {ident: row for ident, row in _given(args).items() if row.get("told") or row.get("words")}
    seen = set()

    def change(data):
        for place in data["places"]:
            row = given.get(place["id"])
            if not row:
                continue
            seen.add(place["id"])
            if row.get("told"):
                _tell(place)
            elif " ".join(_tokens(row["words"])) not in " ".join(_tokens(place["line"])):
                raise ValueError(f"The line of {place['id']} does not hold these words: {row['words']}")
            else:
                place["card"] = {
                    "label": "",
                    "source": "",
                    **(place["card"] or {}),
                    "kind": "quote",
                    "big": row["words"],
                }

    for name in (WANTED, PLAN) if given else ():
        update(args.project, name, {"places": []}, change)
    if missing := set(given) - seen:
        raise ValueError(f"The plan has no such place: {', '.join(sorted(missing))}.")
    return {ident for ident, row in given.items() if row.get("told")}


def _tell(place):
    """Leave a wish or its choice with the footage alone."""
    place["card"] = {"big": "", "label": "", "source": "", **(place["card"] or {}), "kind": "told"}
    for key in ("kind", "wants"):
        if place.get(key) in QUOTED_KINDS:
            place[key] = "person"
    if "shots" in place:
        place["kind"] = "footage" if place["shots"] else "gap"
        for key in ("graphic", "graphic_from_s", "graphic_lead_s", "recording"):
            place.pop(key, None)


def _asked(args, places):
    """The quotations that this call is about."""
    return [
        place
        for place in places
        if quoted(place)
        and (not args.chapter or place["chapter"] in args.chapter)
        and (not args.beat or place["beat"] in args.beat)
    ]


def _check_words(args, places, options):
    """Send a quotation to its original page when the recording that was found holds other words.

    The search calls a moment the same quotation or only the same claim; the second is right often enough to be used
    and wrong often enough to be checked."""
    known, videos, open_ = read(args.project, QUOTES, {"quotes": {}})["quotes"], catalogue(args.project)["videos"], []
    given = _given(args)
    for place in _asked(args, places):
        settled = "said" in given.get(place["id"], {}) or ("said" in known.get(place["need"], {}) and not args.replace)
        if settled or place.get("recording") or not spoken_at_source(place):
            continue
        speech = (videos.get(place["shots"][0]["video"]) or {}).get("speech") or []
        moments = [row for row in speech if row["need"] == place["need"]]
        if moments and all(row.get("match") != "same_quote" for row in moments):
            open_.append((place, " [...] ".join(row.get("says") or "" for row in moments)))
    parts = [open_[i : i + QUOTES_PER_CALL] for i in range(0, len(open_), QUOTES_PER_CALL)]
    said = {}
    for _part, answer in in_parallel(lambda part: ask_words(part, options), parts):
        said.update(answer or {})
    for place, _heard in open_:
        if said.get(place["id"]) is False:
            place["recording"] = "page"
    found = {place["need"]: said[place["id"]] for place, _heard in open_ if place["id"] in said}

    def keep(data):
        for need, value in found.items():
            data["quotes"].setdefault(need, {})["said"] = value

    if found:
        update(args.project, QUOTES, {"format": 1, "quotes": {}}, keep)


def _own_recordings(args, places):
    """Mark the quotations whose recording was given by hand, shown or only heard behind the page, or holds other words."""
    known, given = read(args.project, QUOTES, {"quotes": {}})["quotes"], _given(args)
    for place in places:
        record = {**(known.get(place["need"]) or {}), **given.get(place["id"], {})} if quoted(place) else {}
        place.pop("recording", None)
        if record.get("recording"):
            place["recording"] = "voice" if record["recording"].get("voice_only") else "picture"
        elif record.get("said") is False:
            place["recording"] = "page"


def _records(args, jobs):
    """{key of the wish: what is known about its quotation}, with the corrections of this call."""
    known, out = read(args.project, QUOTES, {"quotes": {}})["quotes"], {}
    given = {ident: row for ident, row in _given(args).items() if not row.get("told")}
    unknown = set(given) - {place["id"] for place, _beat, _times in jobs}
    if unknown:
        raise ValueError(f"No quotation in the asked part of the plan has this place: {', '.join(sorted(unknown))}.")
    for place, _beat, _times in jobs:
        record = dict(known.get(place["need"]) or {})
        if args.replace:
            record = {key: record[key] for key in ("said",) if key in record}
        quote = place["card"]["big"]
        if record.get("quote", quote) != quote:
            record["labels"] = {key: v for key, v in (record.get("labels") or {}).items() if key != "keys"}
        record.update(place=place["id"], quote=quote)
        _merge(record, given.get(place["id"], {}))
        out[place["need"]] = record
    return out


def _heard_in(place, videos):
    """The recording of a spoken quotation as the captions have to describe it, or "" for a written one."""
    if not spoken_at_source(place):
        return ""
    video = videos.get((place.get("shots") or [{}])[0].get("video")) or {}
    known = [video.get("title"), video.get("channel"), "uploaded " + video["date"] if video.get("date") else ""]
    return " | ".join(part for part in known if part) or "a recording given by hand"


def _complete_labels(args, jobs, records, options):
    """Ask for the captions that no record has yet, a few quotations at a time."""
    open_ = [job for job in jobs if "keys" not in (records[job[0]["need"]].get("labels") or {})]
    if not open_:
        return
    conclusions, index = dossier_conclusions(args.project), materials(args.project, args.materials)
    videos = catalogue(args.project)["videos"]
    rows = [(place, beat, _heard_in(place, videos), sources(beat, conclusions, index)) for place, beat, _times in open_]
    parts = [rows[i : i + QUOTES_PER_CALL] for i in range(0, len(rows), QUOTES_PER_CALL)]
    for part, answer in in_parallel(lambda part: ask_labels(part, options), parts):
        for place, *_rest in part:
            if place["id"] in (answer or {}):
                record = records[place["need"]]
                record["labels"] = {**answer[place["id"]], **(record.get("labels") or {})}
                record["labels"].pop("place", None)


def _pictures(ledger, jobs, records, setup):
    """[(job, clip)] of the recordings and the footage behind the pages that nobody has looked at yet."""
    out = []
    for job in jobs:
        place = job[0]
        record, spoken = records[place["need"]], spoken_at_source(place)
        if spoken:
            c = own_recording(record) or _candidate(ledger, place)
        elif "name" in (record.get("labels") or {}):
            c = backdrop(ledger, setup["places"], place, record)
        else:
            c = None
        known = c and measured(record, "face", c) and not (spoken and captions_height(record, c) is None)
        if c and not known:
            out.append((job, c))
    return out


def _shots(ledger, job, c, setup):
    """(file, [(from, to)]): every shot of a clip that its scene can show, in seconds of the file."""
    place, _beat, times = job
    if spoken_at_source(place):
        source = recording_of(setup["project"], ledger, place, c)
        start, after = max(0.0, source["first_s"] - quote_media.AHEAD_S), times["end"] - times["words"][-1][2]
        return source["path"], quote_media.shots(source["path"], start, source["last_s"] + after)
    cut = _clip_source(ledger.root, c)
    return (cut[0], [(cut[1], cut[1] + min(cut[2] / 1000, LOOK_S))]) if cut else (None, [])


def _look(ledger, jobs, records, setup):
    """Have a model say once where the face is in every shot and how high captions of other channels reach."""
    with tempfile.TemporaryDirectory(prefix="gb-look-") as folder_:

        def frames(row):
            (place, *_rest), c = row
            path, spans = _shots(ledger, row[0], c, setup)
            sheets = [Path(folder_) / f"{place['id']}-{number}.jpg" for number in range(len(spans))]
            for (first, last), sheet in zip(spans, sheets, strict=True):
                quote_media.three_frames(path, first, last, sheet)
            return [(first, sheet) for (first, _last), sheet in zip(spans, sheets, strict=True)]

        def look(part):
            work = Path(folder_) / part[0].stem
            work.mkdir()
            return ask_look(label_pictures(part, work), [who[sheet] for sheet in part], setup["options"])

        rows = [(row, found) for row, found in in_parallel(frames, _pictures(ledger, jobs, records, setup)) if found]
        sheets, who = [sheet for _row, found in rows for _first, sheet in found], {}
        for number, (((place, *_rest), _c), found) in enumerate(rows, 1):
            labels = records[place["need"]].get("labels") or {}
            quoted_ = " ".join(filter(None, [labels.get("name"), labels.get("role")])) or "unknown"
            who.update({sheet: f"recording {number}, quoted: {quoted_}" for _first, sheet in found})
        parts = [sheets[i : i + RECORDINGS_PER_LOOK] for i in range(0, len(sheets), RECORDINGS_PER_LOOK)]
        seen = {}
        for part, looks in in_parallel(look, parts):
            seen.update(zip(part, looks or [], strict=False))
        for ((place, *_rest), c), found in rows:
            looks = [{"from_s": round(first, 3), **seen[sheet]} for first, sheet in found if sheet in seen]
            if len(looks) == len(found):
                _keep_look(records[place["need"]], c, looks, spoken_at_source(place))


def _keep_look(record, c, looks, spoken):
    """Note what was seen in the shots of a clip, beside what is known or was given by hand."""
    if spoken and captions_height(record, c) is None:
        record["captions"] = {"clip": c["id"], "height": max(look["height"] for look in looks)}
    if not measured(record, "face", c):
        faces = [{"from_s": look["from_s"], "at": look["face"]} for look in looks]
        record["face"] = {"clip": c["id"], **({"shots": faces} if len(faces) > 1 else {"at": faces[0]["at"]})}


def _document(ledger, job, record, setup):
    """The scene of a written quotation; what was found on the way stays in its record."""
    place, quote = job[0], job[0]["card"]["big"]
    page, whole, quoted_ = find_page(record, quote, setup["options"])
    record["page"], phrases = page, stressed_phrases(record)
    page["captured"] = page.get("captured") or now()
    if set(phrases) - set(page.get("stressed") or {}):
        original = [word[0] for word in quoted_["words"]]
        page["stressed"] = ask_stressed(" ".join(original), quote, phrases, setup["options"])
        for phrase, said in page["stressed"].items():
            if not phrase_at(said, original):
                record_warning("QUOTE_NOT_MARKED", f"{place['id']}: {phrase!r} was not found in the original.")
    behind = backdrop(ledger, setup["places"], place, record)
    return document_scene(ledger, job, record, (whole, quoted_, behind))


def _prepare(ledger, job, record, setup):
    """Everything of one scene that needs no lock: the page or the recording, the translation, the files."""
    place = job[0]
    if "keys" not in (record.get("labels") or {}):
        raise ValueError("no captions yet")
    if wrong := wrong_labels(record["labels"], place["card"]["big"]):
        raise ValueError("; ".join(wrong))
    if not spoken_at_source(place):
        return _document(ledger, job, record, setup)
    c = own_recording(record) or _candidate(ledger, place)
    if c is None:
        raise ValueError("no checked fragment yet, run chapter-fragments")
    return speech_scene(setup["project"], ledger, job, record, c)


def _jobs(args, places):
    """[(place, beat, times)] of the asked quotations."""
    beats, voices, out = {beat["id"]: beat for beat in chapter_beats(args.project)}, _voice(args.project), []
    for place in _asked(args, places):
        try:
            beat = beats[place["beat"]]
            voice = voices.get(beat["id"]) or {}
            times = timing(beat, places, place, voice.get("pause_s", 0.0))
            spoken = times["words"][0][1], times["words"][-1][2]
            # Voices are recorded quieter than a finished film: the person and the sounds follow the translator.
            times["level"] = quote_media.loudness_of(voice["take"], *spoken) if voice else quote_media.FINISHED
            out.append((place, beat, times))
        except (KeyError, ValueError) as exc:
            record_warning("QUOTE_NOT_SAID", f"{place['id']}: {exc}")
    return out


def _bind_all(project, scenes, setup):
    """Put the prepared scenes into the project and their time into the plan; returns their places."""
    with project_lock(project, timeout=command_lock_wait()):
        ledger, saved = Ledger(project), plan(project)
        bring_sounds(ledger.root)
        rows = {place["id"]: place for place in saved["places"]}
        for (place, beat, times), scene in scenes:
            scene.ledger = ledger
            bind(ledger, scene, beat, setup)
            for other in saved["places"]:
                # An older plan could draw several places as one graphic under this name.
                if other["id"] != place["id"] and other.get("graphic") == place["id"]:
                    other.pop("graphic")
            lead = max(0.0, round(place["start_s"] - times["start"], 3))
            row = rows[place["id"]]
            row.update(graphic=place["id"], graphic_from_s=0.0, graphic_lead_s=lead)
            row.pop("recording", None)
            if place.get("recording"):
                row["recording"] = place["recording"]
            if place.get("recording") == "picture":
                row.update(grade="exact", missing="")
        atomic_write(ledger.root / "chapter" / PLAN, json.dumps(saved, ensure_ascii=False, indent=1) + "\n")
    return [place["id"] for (place, _beat, _times), _scene in scenes]


def _render(project, ready):
    """Render the scenes that have no picture of their present content; returns (rendered, failed)."""
    drawn, failed = [], []
    for ident in _waiting(project, ready) if ready else ():
        try:
            with _scene_lock(project):
                graphics.render_command(Ledger(project), Namespace(occurrence=ident, repair=False))
            drawn.append(ident)
        except (ValueError, RuntimeError, OSError) as exc:
            record_warning("SCENE_FAILED", f"{ident}: {exc}")
            failed.append(ident)
    return drawn, failed


def _setup(args, places, log):
    from .brief import load_brief

    context = {}
    for beat in chapter_beats(args.project):
        context[beat["chapter"]] = (context.get(beat["chapter"], "") + " " + beat["text"]).strip()
    language = (load_brief(args.project).get("source") or {}).get("language") or "the language of the narration"
    options = {"model": args.model, "effort": args.effort, "log": log}
    return {"project": args.project, "places": places, "context": context, "language": language, "options": options}


def quotes_command(args):
    """Show the quotations of the asked chapters at their source, and render what is ready."""
    from .rendering import render

    recast = _recast(args)
    project, places = args.project, plan(args.project)["places"]
    log = folder(project) / USAGE
    before, setup, waiting = usage_lines(log), _setup(args, places, log), {}
    _own_recordings(args, places)
    _check_words(args, places, setup["options"])
    jobs = _jobs(args, places)
    if not jobs and not recast:
        raise ValueError("The plan has no quotation for this: run chapter-wanted and chapter-plan first.")
    records, ledger = _records(args, jobs), Ledger(project, recover=False)

    def keep(*needs):
        # At once, so that an interrupted run asks no model twice.
        found = {need: records[need] for need in needs}
        update(project, QUOTES, {"format": 1, "quotes": {}}, lambda data: data["quotes"].update(found))

    _complete_labels(args, jobs, records, setup["options"])
    _look(ledger, jobs, records, setup)
    keep(*records)

    def prepare(job):
        need = job[0]["need"]
        try:
            return _prepare(ledger, job, records[need], setup)
        except SourceRefusedError as exc:
            waiting[job[0]["id"]] = f"{exc} Run the same command again in a few hours."
            raise
        except ValueError as exc:
            waiting[job[0]["id"]] = str(exc)
            return None
        finally:
            keep(need)

    prepared = in_parallel(prepare, jobs, args.workers)
    for job, scene in prepared:
        if scene is None:
            waiting.setdefault(job[0]["id"], "its files could not be prepared, see the warnings")
    ready = _bind_all(project, [row for row in prepared if row[1]], setup)
    drawn, failed = _render(project, ready)
    with project_lock(project, timeout=command_lock_wait()):
        page = render(Ledger(project))
    spoken = sum(spoken_at_source(place) for place, _beat, _times in jobs)
    line = (
        f"{len(jobs)} quotation(s): {spoken} said on camera, {len(jobs) - spoken} written; {len(ready) - len(failed)} "
        f"shown at their source ({len(drawn)} rendered now), {len(waiting)} waiting, {len(failed)} failed."
    )
    return {
        "summary": {
            "line": line,
            "next": "Give a missing original with --page PLACE=URL; correct anything else with --file.",
        },
        "review": page,
        "quotes": str(folder(project) / QUOTES),
        "waiting": waiting,
        "failed": failed,
        "models": usage_since(log, before),
    }
