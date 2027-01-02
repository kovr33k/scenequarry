"""The picture plan of a chapter: which found shot answers each wanted picture, and what is missing.

A planning model compares the viewed footage with the pictures wanted before the search. It points
at shots by their number, so it cannot invent a video or a time, and it says whether a shot is the
wanted picture or only its stand-in. Code checks the answer. Every place without its picture is
searched again in other words; what is still missing then goes down one step at a time: the named
stand-in, a graphic, an open gap. Quoted words never become a graphic: without their recording they
are shown on the original page. Nothing slides down silently, the plan keeps the grade.
"""

import json
from pathlib import Path

from .chapter_catalog import add_videos, catalogue, find_speech, need_line, search, view, wanted_footage
from .chapter_script import USAGE, folder, read
from .chapter_wanted import (
    QUERIES,
    QUOTED_KINDS,
    SPEAKERS_IN_A_ROW,
    asked_beats,
    quoted,
    save_places,
    told,
    wanted,
    words_in_marks,
)
from .codex_agent import TEXT, array, ask, enum, obj, usage_lines, usage_since
from .runtime import record_warning

PLAN = "plan.json"
ALTERNATIVES = 2
SEARCH_ROUNDS = QUERIES
SAID_WORDS = 4  # words in quotation marks that count as something a person said
FROM_WANTED = ("id", "beat", "chapter", "line", "start_s", "seconds", "purpose", "shows", "not_this", "card", "need")

CHOICE_PROMPT = """Choose the footage of a documentary chapter. WANTED lists every place in order: its narration, what the picture must do there, the picture that was wanted before anything was searched, what would be wrong although it looks alike, and the stand-in that is accepted when the picture itself cannot be found. FOOTAGE holds everything that was found and viewed: for each video its title, channel, who published it, day of upload, length and picture height, then its shots. A shot has a number, its source time and what the frame shows; [text] means a caption covers part of it. "exact for" and "stand-in for" are a first opinion from single frames: check it against the description and the title. A recording is often uploaded long after the event. A shot marked "says" is the exact moment where the person says the words of the named place.

For every place that wants footage return:
- place: its id.
- grade: "exact" when the shot really is the wanted picture. "stand_in" when it shows the named stand-in and is still true for this line. "none" when neither is there. The right person or subject in another situation is not the wanted picture.
- shot: the number of the chosen shot, empty for "none".
- alternatives: up to {alternatives} numbers of other shots of the same grade, from other videos where possible.
- missing: for "stand_in" and "none", up to 12 words in the language of the narration: what the viewer does not get to see.
- queries: for "stand_in" and "none", {rounds} new YouTube queries for the wanted picture, unlike the tried ones: other words, another language, the name of the event or the place, the broadcaster or institution that filmed it. Three to six words, the way a channel would title the video: who, what, the place or the year. YouTube returns nothing for a long query, so leave out exact days, explanations and words such as footage or official. Otherwise empty.

Rules:
- For speech only a shot that says the words of that very place is exact.
- A document is shown on its own page. Its footage only stands behind that page: the author in those days, calm and without text. Grade it none, without queries, when there is no such shot.
- Never present footage of one event as another, or one person, place or machine as another.
- Never the same shot twice. Neighbours must read as one film: vary subject and scale, at most {speakers} speaking people in a row.
- Between equally right shots prefer one without text, of 720 lines or more, from an official publisher, under a free licence.
"""
CHOICE_SCHEMA = obj(
    places=array(
        obj(
            place=TEXT,
            grade=enum("exact", "stand_in", "none"),
            shot=TEXT,
            alternatives=array(TEXT),
            missing=TEXT,
            queries=array(TEXT),
        )
    )
)


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def _shot_ref(ident, shot):
    return {"video": ident, "t": shot["t"], "kind": shot["kind"], "fits": shot.get("fits") or {}}


def _said_ref(ident, said):
    return {"video": ident, "t": said["from"], "to": said["to"], "kind": "person_speaking", "need": said["need"]}


def footage_table(videos, places, used=()):
    """({shot number: {video, t, to, kind}}, text for the planner) over viewed videos, without shots already used."""
    refs, lines, by_need = {}, [], {p["need"]: p["id"] for p in places}
    order = [i for i, v in videos.items() if not v["same_as"] and (v.get("shots") or v.get("speech"))]
    for number, ident in enumerate(order, 1):
        video, rows = videos[ident], []
        for k, shot in enumerate(video.get("shots") or [], 1):
            if shot["sharp"] and (ident, shot["t"]) not in used:
                refs[f"{number}.{k}"] = _shot_ref(ident, shot)
                text = " [text]" if shot["text_over"] else ""
                for need, fits in (shot.get("fits") or {}).items():
                    if need in by_need:
                        text += f" [{'exact' if fits == 'exact' else 'stand-in'} for {by_need[need]}]"
                rows.append(f"  {number}.{k} {clock(shot['t'])} {shot['kind']}: {shot['shows']}{text}")
        for k, said in enumerate(video.get("speech") or [], 1):
            if (ident, said["from"]) not in used and said["need"] in by_need:
                refs[f"{number}.s{k}"] = _said_ref(ident, said)
                span = f"{clock(said['from'])}-{clock(said['to'])}"
                rows.append(
                    f"  {number}.s{k} {span} says for {by_need[said['need']]} ({said['match']}): {said['says'][:160]}"
                )
        if rows:
            licence = "free licence" if video["free"] else "no free licence"
            facts = [video["title"], f"{video['channel']} ({video.get('source') or 'unknown'})", video["date"]]
            facts += [clock(video["length_s"] or 0), f"{video['height']}p", licence]
            lines += [f"{number}. " + " | ".join(facts), *rows]
    return refs, "\n".join(lines)


def options(videos, place, grade, used):
    """Shots that the viewing or listening model already found for a place, best first, one per video."""
    found = []
    for ident, video in videos.items():
        if video["same_as"]:
            continue
        rank = (not video["free"], not video["verified"], -min(video["height"], 1080))
        found += [
            ((said["match"] != "same_quote", False, *rank), _said_ref(ident, said))
            for said in video.get("speech") or []
            if said["need"] == place["need"] and grade == "exact"
        ]
        found += [
            ((True, shot["text_over"], *rank), _shot_ref(ident, shot))
            for shot in video.get("shots") or []
            if shot["sharp"] and (shot.get("fits") or {}).get(place["need"]) == grade
        ]
    best = {}
    for _rank, ref in sorted(found, key=lambda row: row[0]):
        if (ref["video"], ref["t"]) not in used:
            best.setdefault(ref["video"], ref)
    return list(best.values())


def _mark_quotation(place, exact):
    """Mark quoted words that the wish left unmarked; a term of a few words counts only when somebody is heard saying it."""
    if quoted(place) or told(place):
        return
    if said := words_in_marks(place.get("line") or "", SAID_WORDS if exact else SAID_WORDS + 1):
        place["card"] = {"kind": "quote", "big": said, "label": "", "source": ""}


def _settle(place, wish, grade, shots, missing=""):
    """Write one outcome into a place of the plan; without shots it takes the next step down."""
    if wish["kind"] == "speech":
        _mark_quotation(place, grade == "exact" and bool(shots))
    kind, heard = "footage", wish["kind"] == "speech" and grade == "exact" and shots
    if quoted(place) and not heard:
        # The page itself is the picture; what was found is only the footage behind it.
        kind, grade = "document", "stand_in" if wish["kind"] == "speech" else "exact"
    elif not shots:
        graphic = wish["kind"] == "graphics" or wish["stand_in_kind"] == "graphics"
        grade = ("exact" if wish["kind"] == "graphics" else "stand_in") if graphic else "none"
        kind = "graphics" if graphic else "gap"
    shots = [{key: shot[key] for key in ("video", "t", "to", "kind") if key in shot} for shot in shots]
    place.update(kind=kind, grade=grade, shots=shots[: ALTERNATIVES + 1], missing="" if grade == "exact" else missing)
    place["why"] = wish["stand_in"] if grade == "stand_in" and wish["stand_in"] else wish["shows"]
    return place


def next_step_down(place, wishes):
    """A place whose every fragment failed: its graphic stand-in, else an open gap."""
    wish = wishes.get(place["need"]) or {"kind": "", "stand_in_kind": "none", "stand_in": "", "shows": place["why"]}
    return _settle(place, wish, "none", [], place.get("missing") or "")


def _wrong_choice(row, wish, refs, taken):
    """What is wrong with one choice, in words the planner can act on."""
    problems, ref = [], refs.get(row["shot"])
    if row["grade"] == "none":
        return [] if wish["kind"] == "document" or any(q.strip() for q in row["queries"]) else ["needs new queries"]
    if ref is None:
        return [f"shot number {row['shot']!r} is not in FOOTAGE"]
    if row["shot"] in taken:
        problems.append(f"shot {row['shot']} is already used in this chapter")
    if row["grade"] == "exact" and wish["kind"] == "speech" and ref.get("need") != wish["need"]:
        problems.append(f"shot {row['shot']} is not marked as saying the words of this place, so it is not exact")
    if row["grade"] == "stand_in" and wish["stand_in_kind"] != "footage" and wish["need"] not in ref.get("fits", {}):
        problems.append("this place has no footage stand-in; grade it none")
    return problems


def read_choice(wishes, answer, refs, videos, used):
    """(places of the plan in script order, {place id: [mistakes]}) from the planner's answer."""
    told = {row.get("place"): row for row in answer.get("places") or []}
    places, mistakes, taken, speaking = [], {}, set(), 0
    for wish in wishes:
        place = {**{key: wish[key] for key in FROM_WANTED}, "queries": [], "wants": wish["kind"]}
        places.append(place)
        if wish["kind"] == "graphics":
            speaking = 0
            _settle(place, wish, "exact", [])
            continue
        row = told.get(wish["id"])
        if row is None:
            mistakes[wish["id"]] = ["this place has no answer"]
            _settle(place, wish, "none", [])
            continue
        wrong = _wrong_choice(row, wish, refs, taken)
        ref = refs.get(row["shot"]) if row["grade"] != "none" and not wrong else None
        speaking = speaking + 1 if ref and ref["kind"] == "person_speaking" else 0
        if speaking > SPEAKERS_IN_A_ROW and wish["kind"] != "speech":
            wrong.append(f"this is speaking person number {speaking} in a row")
        shots = {}
        if ref:
            taken.add(row["shot"])
            others = [refs[a] for a in row["alternatives"] if a in refs]
            for option in (ref, *others, *options(videos, wish, row["grade"], used)):
                shots.setdefault(option["video"], option)
        _settle(place, wish, row["grade"], list(shots.values()), row["missing"].strip())
        if place["grade"] != "exact":
            place["queries"] = [q.strip() for q in row["queries"] if q.strip()][:SEARCH_ROUNDS]
        if wrong:
            mistakes[wish["id"]] = wrong
    return places, mistakes


def _wishes_text(wishes):
    rows = []
    for wish in wishes:
        head = f"[{wish['id']}] ({wish['seconds']} s) {wish['line']}\n  does: {wish['purpose']}\n  "
        if wish["kind"] == "graphics":
            rows.append(head + "a graphic, needs no footage")
        else:
            wants = f"{wish['kind']}: {wish['shows']}" if wish["kind"] in QUOTED_KINDS else wish["kind"]
            tried = "; ".join(q for q in (*wish["queries"], wish["stand_in_query"]) if q)
            rows.append(f"{head}wants {wants} | {need_line(wish)}\n  tried: {tried}")
    return "\n".join(rows)


def ask_for_choice(wishes, videos, used, args, log):
    """The planner's choice for one chapter, checked by code and corrected once."""
    refs, footage = footage_table(videos, wishes, used)
    prompt = CHOICE_PROMPT
    for name, value in (
        ("alternatives", ALTERNATIVES),
        ("rounds", SEARCH_ROUNDS),
        ("speakers", SPEAKERS_IN_A_ROW),
    ):
        prompt = prompt.replace("{" + name + "}", str(value))
    prompt += f"\nWANTED\n{_wishes_text(wishes)}\n\nFOOTAGE\n{footage}\n"
    options_ = {"model": args.model, "effort": args.effort, "timeout": 1800, "log": log}
    answer = ask(prompt, CHOICE_SCHEMA, step="plan", **options_)
    places, mistakes = read_choice(wishes, answer, refs, videos, used)
    if mistakes:
        again = "\n".join(f"[{place}] " + "; ".join(problems) for place, problems in mistakes.items())
        prompt += (
            f"\nYOUR CHOICE\n{json.dumps(answer, ensure_ascii=False)}\n\nCode found these mistakes:\n{again}\n"
            "Return only the places named here, corrected and complete. Do not change the other places.\n"
        )
        fixed = {row["place"]: row for row in ask(prompt, CHOICE_SCHEMA, step="plan-fix", **options_)["places"]}
        answer = {"places": [r for r in answer["places"] if r["place"] not in fixed] + list(fixed.values())}
        places, mistakes = read_choice(wishes, answer, refs, videos, used)
    return places, mistakes


def _missing(place, wish):
    return wish["kind"] != "graphics" and place["grade"] != "exact"


def search_again(project, places, wishes, used, log):
    """Search in other words for every picture still missing, then settle for the best honest stand-in.

    Returns how many places got the wanted picture this way.
    """
    improved, by_need, videos = 0, {wish["need"]: wish for wish in wishes}, catalogue(project)["videos"]
    # The planner saw everything marked so far and turned it down for these places.
    turned_down = {
        (shot["video"], shot["t"])
        for place in places
        if _missing(place, by_need[place["need"]])
        for grade in ("exact", "stand_in")
        for shot in options(videos, by_need[place["need"]], grade, used)
    }
    for turn in range(SEARCH_ROUNDS):
        waiting = [p for p in places if _missing(p, by_need[p["need"]])]
        jobs = [(p["queries"][turn], by_need[p["need"]], False) for p in waiting if len(p["queries"]) > turn]
        if not turn:
            asked = [p for p in waiting if not p["shots"] and by_need[p["need"]]["stand_in_query"]]
            jobs += [(by_need[p["need"]]["stand_in_query"], by_need[p["need"]], False) for p in asked]
        sources = search(project, jobs, log) if jobs else {}
        if not sources:
            continue
        add_videos(project, sources)
        asked = [by_need[p["need"]] for p in waiting]
        view(project, asked, log)
        find_speech(project, asked, {}, log)
        videos = catalogue(project)["videos"]
        for place in waiting:
            shots = options(videos, by_need[place["need"]], "exact", used | turned_down)
            if shots:
                _settle(place, by_need[place["need"]], "exact", shots)
                used.add((shots[0]["video"], shots[0]["t"]))
                improved += 1
    videos = catalogue(project)["videos"]
    for place in places:
        wish = by_need[place["need"]]
        if not place["shots"] and wish["kind"] != "graphics":
            shots = options(videos, wish, "stand_in", used | turned_down)
            _settle(place, wish, "stand_in", shots, place["missing"])
            used.update((shot["video"], shot["t"]) for shot in shots[:1])
    return improved


def plan(project):
    data = read(project, PLAN, {"format": 1, "places": []})
    for place in [*data["places"], *(data.get("earlier") or [])]:
        # A plan made before quotations were shown at their source.
        if place.get("kind") == "graphics" and quoted(place):
            place["kind"] = "document"
        if place.get("wants") == "speech" and place.get("grade") == "exact" and place.get("shots"):
            _mark_quotation(place, True)
    return data


def screen_times(places):
    """[(start in the beat, seconds)] of places on screen: a quotation begins before its words, in the time of the last picture."""
    out = []
    for n, place in enumerate(places):
        after = places[n + 1] if n + 1 < len(places) and places[n + 1]["beat"] == place["beat"] else {}
        lead, given = place.get("graphic_lead_s") or 0.0, after.get("graphic_lead_s") or 0.0
        out.append((round(place["start_s"] - lead, 3), round(place["seconds"] + lead - given, 3)))
    return out


def _used_shots(places):
    return {(p["shots"][0]["video"], p["shots"][0]["t"]) for p in places if p["shots"]}


def _carried(old, wish):
    """An earlier choice under a wish that is still the same, at its place in the script of today."""
    return {**old, **{key: wish[key] for key in ("id", "beat", "chapter", "line", "start_s", "seconds", "card")}}


def plan_command(args):
    """Choose from the catalogue for every wish that has no choice yet, then search again for what is missing."""
    project, beats = args.project, asked_beats(args)
    asked = {beat["id"] for beat in beats}
    wanted_footage(project, beats)
    wishes = [w for w in wanted(project) if w["beat"] in asked]
    if not catalogue(project)["videos"]:
        raise ValueError("The catalogue is empty: run chapter-gather first.")
    saved = plan(project)
    old = {p.get("need"): p for p in [*(saved.get("earlier") or []), *saved["places"]]}
    kept = [] if args.replace else [_carried(old[w["need"]], w) for w in wishes if w["need"] in old]
    if kept and args.file:
        raise ValueError("These lines already have a plan. Add --replace to plan them again.")
    chosen_before = {p["need"] for p in kept}
    log = folder(project) / USAGE
    before = usage_lines(log)
    elsewhere = {w["need"] for w in wanted(project) if w["beat"] not in asked}
    used = _used_shots([*(p for need, p in old.items() if need in elsewhere), *kept])
    places, mistakes, improved = list(kept), {}, 0
    wishes = [wish for wish in wishes if wish["need"] not in chosen_before]
    for chapter in dict.fromkeys(wish["chapter"] for wish in wishes):
        lines, videos = [wish for wish in wishes if wish["chapter"] == chapter], catalogue(project)["videos"]
        if args.file:
            answer = json.loads(Path(args.file).expanduser().read_text(encoding="utf-8"))
            chosen, wrong = read_choice(lines, answer, footage_table(videos, lines, used)[0], videos, used)
        else:
            chosen, wrong = ask_for_choice(lines, videos, used, args, log)
        used |= _used_shots(chosen)
        improved += search_again(project, chosen, lines, used, log)
        places += chosen
        mistakes.update(wrong)
    for place, problems in mistakes.items():
        record_warning("PLAN_CHECK", f"{place}: " + "; ".join(problems))
    save_places(project, PLAN, beats, places)
    documents = [p for p in places if p["kind"] == "document"]
    footage = [p for p in places if p["wants"] != "graphics" and p["kind"] != "document"]
    count = {
        grade: sum(p["grade"] == grade and p["kind"] == "footage" for p in footage) for grade in ("exact", "stand_in")
    }
    gaps = [p for p in places if p["kind"] == "gap"]
    line = (
        f"{len(places)} place(s) for {len(beats)} beat(s), {len(footage)} of them want footage: {count['exact']} have "
        f"the wanted picture ({improved} after another search), {count['stand_in']} a stand-in, "
        f"{sum(p['kind'] == 'graphics' for p in footage)} a graphic instead, {len(gaps)} nothing."
        + (f" {len(documents)} quotation(s) go on their original page." if documents else "")
        + (f" {len(kept)} place(s) keep their earlier choice." if kept else "")
    )
    return {
        "summary": {"line": line, "next": "Get and check the real fragments with chapter-fragments."},
        "plan": str(folder(project) / PLAN),
        "not_as_wanted": [
            {"place": p["id"], "has": p["kind"], "wanted": p["shows"], "missing": p["missing"]}
            for p in [*footage, *documents]
            if p["grade"] != "exact"
        ],
        "models": usage_since(log, before),
    }
