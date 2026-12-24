"""The picture plan of a chapter: footage, a graphic or a named gap for every stretch of narration.

A planning model reads the narration and the catalogue of footage that was already viewed. It
points at shots by their number, so it cannot invent a video or a time. Code checks the answer
and returns it once with the mistakes. Then only the gaps are searched, viewed and filled.
"""

import json
from pathlib import Path

from .chapter_catalog import (
    PICTURES_PER_LOOK,
    USAGE,
    add_videos,
    catalogue,
    chapter_beats,
    dossier_conclusions,
    folder,
    overview_path,
    publishers,
    read,
    title_line,
    update,
    youtube_hits,
)
from .codex_agent import FLAG, INTEGER, TEXT, array, ask, enum, in_parallel, obj, usage_lines, usage_since
from .runtime import record_warning
from .visuals_export import MIN_SHOW_MS, _tokens

PLAN = "plan.json"
SHORTEST_PLACE_S = MIN_SHOW_MS / 1000
LONGEST_PLACE_S = 9.0
SPEAKERS_IN_A_ROW = 2
ALTERNATIVES = 2
GAP_ROUNDS = 2
GAP_RESULTS = 4
SOURCE_CHARS = 400

PLAN_PROMPT = """Plan the picture track of one chapter of a documentary. NARRATION holds the lines in order, with the length of each in seconds and the sources behind it. FOOTAGE holds everything that was found and viewed: for each video its title, channel, who published it, date, length and picture height, then its shots. A shot has a number, its source time and what the frame shows; [text] means a caption covers part of it. A shot marked "says" is the exact moment where a person says the words quoted in the named line.

For every line return its shots in order:
- kind: "footage", "graphics" or "gap".
- words: the first three or four words of the narration on which this shot starts, copied exactly. The first shot of a line starts on its first word.
- shot: the number of the chosen shot, for footage only; otherwise an empty string.
- alternatives: up to {alternatives} numbers of other shots that would also fit, from other videos where possible.
- why: up to 15 words, in the language of the narration. For footage and gaps, what the viewer must see. For graphics, the fact it must make clear.
- queries: for a gap only, up to {rounds} YouTube queries in the language in which that footage was most likely uploaded.
- card: for graphics only. "number" when one single number on screen carries the shot, "quote" when it is a person's quoted words, otherwise "none".
- big: for a card, the number with its unit or the quoted words, copied exactly from the narration of this shot; otherwise an empty string.
- label and source: for a card, in the language of the narration. label: up to 7 words saying what the number counts, with its unit or currency when big leaves it out, or who said the words and when. source: a short credit taken from the sources of that line, or an empty string.

Rules:
- Usually one shot per 3 to 7 seconds; never shorter than {shortest} s or longer than {longest} s, except a "says" shot that runs with its quote. Together the shots must read as one film: vary subject and scale, at most {speakers} speaking people in a row, never the same shot twice.
- "footage" only when the shot shows the very person, place, object or event the words name. Never present footage of one event as another. When the line quotes a person, prefer their "says" shot.
- "graphics" when the point is a number, a comparison, a map, a chronology, a mechanism or a quoted text. Do not design the graphic. When real footage shows the thing just as well, choose the footage.
- "gap" when real footage would serve the words but nothing in FOOTAGE shows it.
- Prefer shots without text, 720 pixels or more, official publishers and free licences.
"""
PLAN_SCHEMA = obj(
    beats=array(
        obj(
            beat=TEXT,
            shots=array(
                obj(
                    kind=enum("footage", "graphics", "gap"),
                    words=TEXT,
                    shot=TEXT,
                    alternatives=array(TEXT),
                    why=TEXT,
                    queries=array(TEXT),
                    card=enum("none", "number", "quote"),
                    big=TEXT,
                    label=TEXT,
                    source=TEXT,
                )
            ),
        )
    )
)


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def footage_table(videos, used=()):
    """({shot number: {video, t, to, kind}}, text for the planner) over viewed videos, without shots already used."""
    refs, lines = {}, []
    order = [i for i, v in videos.items() if not v["same_as"] and (v.get("shots") or v.get("speech"))]
    for number, ident in enumerate(order, 1):
        video, rows = videos[ident], []
        for k, shot in enumerate(video.get("shots") or [], 1):
            if shot["sharp"] and (ident, shot["t"]) not in used:
                refs[f"{number}.{k}"] = {"video": ident, "t": shot["t"], "kind": shot["kind"]}
                text = " [text]" if shot["text_over"] else ""
                rows.append(f"  {number}.{k} {clock(shot['t'])} {shot['kind']}: {shot['shows']}{text}")
        for k, said in enumerate(video.get("speech") or [], 1):
            if (ident, said["from"]) not in used:
                refs[f"{number}.s{k}"] = {
                    "video": ident,
                    "t": said["from"],
                    "to": said["to"],
                    "kind": "person_speaking",
                }
                span = f"{clock(said['from'])}-{clock(said['to'])}"
                rows.append(f"  {number}.s{k} {span} says for [{said['beat']}] ({said['match']}): {said['says'][:160]}")
        if rows:
            licence = "free licence" if video["free"] else "no free licence"
            facts = [video["title"], f"{video['channel']} ({video.get('source') or 'unknown'})", video["date"]]
            facts += [clock(video["length_s"] or 0), f"{video['height']}p", licence]
            lines += [f"{number}. " + " | ".join(facts), *rows]
    return refs, "\n".join(lines)


def _spoken(beat):
    """[(token, second from the beat start)]: real word times when the beat is voiced, else evenly spread."""
    if beat["words"]:
        return [(token, w["start_s"] - beat["start_s"]) for w in beat["words"] for token in _tokens(w["text"])]
    tokens = _tokens(beat["text"])
    return [(token, beat["seconds"] * n / len(tokens)) for n, token in enumerate(tokens)]


def _starts(beat, shots):
    """[(word index, second)] where each shot starts, None for words the beat does not say after the previous shot."""
    spoken, out, after = _spoken(beat), [], 0
    for number, shot in enumerate(shots):
        wanted = _tokens(shot["words"])
        found = 0 if number == 0 else None
        for i in range(after, len(spoken) - len(wanted) + 1) if number and wanted else ():
            if [token for token, _ in spoken[i : i + len(wanted)]] == wanted:
                found = i
                break
        out.append(None if found is None else (found, spoken[found][1] if spoken and found else 0.0))
        after = after if found is None else found + 1
    return out


def _line(beat, start, stop):
    """The narration of one place: the beat's own words from one word index up to another."""
    words, count = [], 0
    for word in beat["text"].split():
        if start <= count < stop:
            words.append(word)
        count += len(_tokens(word))
    return " ".join(words)


def _card(shot, line):
    """The ready-made card for a graphic, only when its number or quote really is in the narration."""
    big = shot.get("big", "").strip(" .,;:")
    said = _tokens(big) and " ".join(_tokens(big)) in " ".join(_tokens(line))
    if shot["kind"] != "graphics" or shot.get("card") not in ("number", "quote") or not said:
        return None
    if shot["card"] == "number" and not any(char.isdigit() for char in big):
        return None
    return {"kind": shot["card"], "big": big, "label": shot["label"].strip(), "source": shot["source"].strip()}


def _wrong_shot(shot, seconds, refs, taken):
    """What is wrong with one planned shot, in words the planner can act on."""
    problems = []
    ref = refs.get(shot["shot"])
    if shot["kind"] == "footage":
        if ref is None:
            problems.append(f"shot number {shot['shot']!r} is not in FOOTAGE")
        elif shot["shot"] in taken:
            problems.append(f"shot {shot['shot']} is already used in this chapter")
    if shot["kind"] == "gap" and not any(q.strip() for q in shot["queries"]):
        problems.append("a gap needs at least one query")
    speaks = shot["kind"] == "footage" and ref is not None and "to" in ref
    if seconds > LONGEST_PLACE_S and not speaks:
        problems.append(f"the shot on {shot['words']!r} would last {seconds:.1f} s; split it")
    if seconds < SHORTEST_PLACE_S:
        problems.append(f"the shot on {shot['words']!r} would last {seconds:.1f} s; merge it with its neighbour")
    return problems


def read_answer(beats, answer, refs):
    """(places in script order, {beat id: [mistakes]}) from the planner's answer."""
    planned = {row.get("beat"): row.get("shots") or [] for row in answer.get("beats") or []}
    places, mistakes, taken, speaking = [], {}, set(), 0
    for beat in beats:
        shots, wrong = planned.get(beat["id"]) or [], []
        if not shots:
            wrong.append("this line has no shots")
        starts = _starts(beat, shots)
        wrong += [
            f"the words {s['words']!r} do not start a later part of this line"
            for s, start in zip(shots, starts, strict=True)
            if start is None
        ]
        kept = [(shot, start) for shot, start in zip(shots, starts, strict=True) if start is not None]
        for number, (shot, (index, second)) in enumerate(kept):
            stop, end = kept[number + 1][1] if number + 1 < len(kept) else (len(_spoken(beat)), beat["seconds"])
            wrong += _wrong_shot(shot, end - second, refs, taken)
            ref = refs.get(shot["shot"]) if shot["kind"] == "footage" else None
            taken.add(shot["shot"] if ref else None)
            speaking = speaking + 1 if ref and ref["kind"] == "person_speaking" else 0
            if speaking > SPEAKERS_IN_A_ROW:
                wrong.append(f"the shot on {shot['words']!r} is speaking person number {speaking} in a row")
            others = [refs[a] for a in dict.fromkeys(shot["alternatives"]) if a in refs and a != shot["shot"]]
            places.append(
                {
                    "id": f"{beat['id']}-{number + 1}",
                    "beat": beat["id"],
                    "chapter": beat["chapter"],
                    "kind": "gap" if shot["kind"] == "footage" and not ref else shot["kind"],
                    "line": _line(beat, index, stop),
                    "start_s": round(second, 2),
                    "seconds": round(end - second, 2),
                    "why": shot["why"],
                    "shots": [ref, *others[:ALTERNATIVES]] if ref else [],
                    "queries": [q.strip() for q in shot["queries"] if q.strip()][:GAP_ROUNDS] or [shot["why"]],
                    "card": _card(shot, _line(beat, index, stop)),
                }
            )
        if wrong:
            mistakes[beat["id"]] = wrong
    return places, mistakes


def _narration(beats, conclusions):
    rows = []
    for beat in beats:
        rows.append(f"[{beat['id']}] ({beat['seconds']} s) {beat['text']}")
        notes = [publishers(conclusions[c][1]) for c in beat["conclusions"] if c in conclusions]
        if any(notes):
            rows.append("  sources: " + "; ".join(note for note in notes if note)[:SOURCE_CHARS])
    return "\n".join(rows)


def ask_for_plan(beats, videos, used, args, log):
    """The planner's answer for one chapter, checked by code and corrected once."""
    refs, footage = footage_table(videos, used)
    conclusions = dossier_conclusions(args.project)
    prompt = PLAN_PROMPT
    for name, value in (
        ("alternatives", ALTERNATIVES),
        ("rounds", GAP_ROUNDS),
        ("shortest", SHORTEST_PLACE_S),
        ("longest", LONGEST_PLACE_S),
        ("speakers", SPEAKERS_IN_A_ROW),
    ):
        prompt = prompt.replace("{" + name + "}", str(value))
    prompt += f"\nNARRATION\n{_narration(beats, conclusions)}\n\nFOOTAGE\n{footage}\n"
    options = {"model": args.model, "effort": args.effort, "timeout": 1800, "log": log}
    answer = ask(prompt, PLAN_SCHEMA, step="plan", **options)
    places, mistakes = read_answer(beats, answer, refs)
    if mistakes:
        again = "\n".join(f"[{beat}] " + "; ".join(problems) for beat, problems in mistakes.items())
        prompt += (
            f"\nYOUR PLAN\n{json.dumps(answer, ensure_ascii=False)}\n\nCode found these mistakes:\n{again}\n"
            "Return only the lines named here, corrected and complete. Do not change the other lines.\n"
        )
        fixed = {row["beat"]: row for row in ask(prompt, PLAN_SCHEMA, step="plan-fix", **options)["beats"]}
        answer = {"beats": [fixed.get(row["beat"], row) for row in answer["beats"]]}
        answer["beats"] += [row for beat, row in fixed.items() if beat not in {r["beat"] for r in answer["beats"]}]
        places, mistakes = read_answer(beats, answer, refs)
    return places, mistakes


GAP_PROMPT = """You look for footage that is missing in a documentary. Each attached picture is an overview of ONE whole video: evenly spaced frames in order, each with its number in the corner. Pictures are numbered 1..{count} in order.
For every picture decide whether some frame shows what its NEED names: the very person, place, object or event, not something merely similar and not a presenter talking about it.
- fits: "yes", "weak" (related, not quite it) or "no".
- cell: the number in the corner of the best frame, 0 when there is none.
- shows: up to 18 English words, only what that frame shows.
- text_over: true when a caption, banner or title covers part of that frame. Ignore channel logos.

"""
GAP_SCHEMA = obj(
    pictures=array(obj(picture=INTEGER, fits=enum("yes", "weak", "no"), cell=INTEGER, shows=TEXT, text_over=FLAG))
)


def _search_gaps(project, gaps, turn):
    """{place id: [video ids]} for this turn's query of every open gap; the videos are added to the catalogue."""
    jobs = [(place["id"], place["queries"][turn]) for place in gaps if len(place["queries"]) > turn]
    hits = in_parallel(lambda job: youtube_hits(job[1], GAP_RESULTS), jobs, 6)
    sources, found = {}, {}
    for (place, _query), rows in hits:
        found[place] = [row[0] for row in rows or []]
        for ident in found[place]:
            sources.setdefault(ident, []).append("gap:" + place)
    videos = add_videos(project, sources)[0]["videos"] if sources else {}
    return {
        place: list(dict.fromkeys(videos[i]["same_as"] or i for i in idents if i in videos))
        for place, idents in found.items()
    }


def fill_gaps(project, places, used, log):
    """Turn gaps into footage where a search finds the very thing; returns how many were filled."""
    filled = 0
    for turn in range(GAP_ROUNDS):
        gaps = {p["id"]: p for p in places if p["kind"] == "gap"}
        pairs = [(place, ident) for place, ids in _search_gaps(project, gaps.values(), turn).items() for ident in ids]
        videos = catalogue(project)["videos"]
        batches = [pairs[i : i + PICTURES_PER_LOOK] for i in range(0, len(pairs), PICTURES_PER_LOOK)]

        def look(batch, gaps=gaps, videos=videos):
            prompt = GAP_PROMPT.replace("{count}", str(len(batch))) + "\n".join(
                title_line(n, videos[ident]) + f" | NEED: {gaps[place]['why']}"
                for n, (place, ident) in enumerate(batch, 1)
            )
            images = [overview_path(project, ident) for _place, ident in batch]
            return ask(prompt, GAP_SCHEMA, step="gaps", images=images, log=log)

        fits = {}
        for batch, answer in in_parallel(look, batches):
            for row in (answer or {}).get("pictures") or []:
                if 1 <= row["picture"] <= len(batch) and row["fits"] == "yes":
                    place, ident = batch[row["picture"] - 1]
                    cells = videos[ident]["cells"]
                    if 1 <= row["cell"] <= len(cells) and (ident, cells[row["cell"] - 1]) not in used:
                        shot = {"video": ident, "t": cells[row["cell"] - 1], "kind": "event", "shows": row["shows"]}
                        fits.setdefault(place, []).append((row["text_over"], shot))
        for place, options in fits.items():

            def quality(option, videos=videos):
                text_over, shot = option
                video = videos[shot["video"]]
                return (text_over, not video["free"], not video["verified"], -min(video["height"], 1080))

            shots = [shot for _text, shot in sorted(options, key=quality)]
            fresh = [s for s in shots if (s["video"], s["t"]) not in used]
            if fresh:
                gaps[place].update(kind="footage", shots=fresh[: ALTERNATIVES + 1])
                used.add((fresh[0]["video"], fresh[0]["t"]))
                filled += 1
    return filled


def plan(project):
    return read(project, PLAN, {"format": 1, "places": []})


def _used_shots(places):
    return {(p["shots"][0]["video"], p["shots"][0]["t"]) for p in places if p["shots"]}


def plan_command(args):
    """Plan every asked chapter from the catalogue, then search only for what the plan lacks."""
    project = args.project
    beats = chapter_beats(project, args.chapter)
    unknown = [b for b in args.beat or [] if b not in {beat["id"] for beat in beats}]
    if unknown:
        raise ValueError(f"No such beat in the asked chapters: {', '.join(unknown)}.")
    beats = [beat for beat in beats if not args.beat or beat["id"] in args.beat]
    videos = catalogue(project)["videos"]
    if not videos:
        raise ValueError("The catalogue is empty: run chapter-gather first.")
    asked = {beat["id"] for beat in beats}
    old = plan(project)["places"]
    if any(p["beat"] in asked for p in old) and not args.replace:
        raise ValueError("These lines already have a plan. Add --replace to plan them again.")
    log = folder(project) / USAGE
    before = usage_lines(log)
    used = _used_shots(p for p in old if p["beat"] not in asked)
    places, mistakes, filled = [], {}, 0
    for chapter in dict.fromkeys(beat["chapter"] for beat in beats):
        lines = [beat for beat in beats if beat["chapter"] == chapter]
        if args.file:
            answer = json.loads(Path(args.file).expanduser().read_text(encoding="utf-8"))
            planned, wrong = read_answer(lines, answer, footage_table(videos)[0])
        else:
            planned, wrong = ask_for_plan(lines, videos, used, args, log)
        used |= _used_shots(planned)
        filled += fill_gaps(project, planned, used, log)
        places += planned
        mistakes.update(wrong)
    for beat, problems in mistakes.items():
        record_warning("PLAN_CHECK", f"{beat}: " + "; ".join(problems))
    order = {beat["id"]: n for n, beat in enumerate(chapter_beats(project))}

    def change(data):
        rest = [p for p in data["places"] if p["beat"] not in asked]
        data["places"] = sorted(rest + places, key=lambda p: (order.get(p["beat"], len(order)), p["start_s"]))

    update(project, PLAN, {"format": 1, "places": []}, change)
    kinds = {kind: sum(p["kind"] == kind for p in places) for kind in ("footage", "graphics", "gap")}
    line = (
        f"{len(places)} place(s) for {len(beats)} beat(s): {kinds['footage']} footage ({filled} found for gaps), "
        f"{kinds['graphics']} graphics, {kinds['gap']} still without a picture."
    )
    return {
        "summary": {"line": line, "next": "Get and check the real fragments with chapter-fragments."},
        "plan": str(folder(project) / PLAN),
        "open_gaps": [
            {"place": p["id"], "needs": p["why"], "queries": p["queries"]} for p in places if p["kind"] == "gap"
        ],
        "models": usage_since(log, before),
    }
