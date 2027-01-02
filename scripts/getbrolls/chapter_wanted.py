"""What every stretch of narration needs on screen, decided before any footage is searched.

A planner that already sees the found videos bends its wish to them: a person anywhere stands in
for that person saying the quoted words. So the wish comes first. For every place it names why the
line is there, the picture that serves it best, the look-alike that would be wrong, an honest
stand-in and the queries. Searching, viewing, choosing and checking all measure against it.

A script changes while its pictures are being found. A wish whose line still says the same keeps its
key, and with it everything that was found for it; only what says something new is decided again.
"""

import hashlib
import json
import re
from pathlib import Path

from .chapter_script import USAGE, chapter_beats, dossier_conclusions, folder, publishers, read, update
from .codex_agent import INTEGER, TEXT, array, ask, enum, in_parallel, obj, usage_lines, usage_since
from .runtime import record_warning
from .visuals_export import MIN_SHOW_MS, _tokens

WANTED = "wanted.json"
SHORTEST_PLACE_S = MIN_SHOW_MS / 1000
LONGEST_PLACE_S = 9.0
SPEAKERS_IN_A_ROW = 2
QUERIES = 2
SOURCE_CHARS = 700
LINES_PER_CALL = 20

WANTED_PROMPT = """You are the picture editor of a documentary. NARRATION holds one chapter: every line with its length in seconds, the research conclusions behind it and their sources. No footage has been searched yet. Decide what the viewer should see at every moment, as if any picture that exists could be had. Then name how to find it.

Think about a line before you name a picture. What is it there to do: prove a claim, let a person be heard, show that something happened, give a scale, make a contrast or an irony felt, carry the viewer to the next thought? Then: what does a viewer have to see to believe or feel exactly that? Do not illustrate the nouns of the line.
- Words that somebody said, quoted or retold: the recording in which that person says them. The same person elsewhere proves nothing.
- Something that happened: that very event, at its place and time, not a similar one.
- A consequence, a contrast, an irony: the concrete fact behind it that a camera could have filmed.
- A general thought: the case that makes it concrete, taken from the narration or its sources. Not a symbol such as a flag, a handshake or a chessboard.
- A number, a comparison, a chronology, a mechanism, where something lies: graphics.
- Written words that the narration quotes, such as a post, an article, a law, a treaty or a letter: document. The viewer sees the original page itself, and it turns into the language of the narration while the voice reads it.
- Written words that are only mentioned: the moment around the text, when there was one: the signing, the vote, the announcement, the people it hit.
- Said once, or said again and again? A quotation belongs to one occasion, also when only a few words of it stand inside the narrator's own sentence. A narrator who reminds the viewer of what somebody kept repeating, without an occasion ("he used to say"), is only telling it: want neither a recording of those words nor a page, but ordinary footage of what the line is about, such as that person in those days.
- A quotation, spoken or written, is never a graphic. Its place starts on the words that introduce it, when they stand in the same line.
Footage is searched on YouTube, so want something that a camera has filmed and that somebody would upload.
When a camera could have filmed what the line is about, want the film rather than a graphic. Neighbouring places must read as one film: vary subject and scale, never want the same picture twice, at most {speakers} speaking people in a row.

For every line you are asked for return its places in order. Write purpose, shows, not_this and stand_in in the language of the narration.
- words: the first three or four words of the narration on which this picture starts, copied exactly. The first place of a line starts on its first word.
- purpose: up to 12 words, what the picture must do for the viewer here.
- kind: "speech" for a person heard saying it, "document" for a quoted text, "event", "person", "place", "object" or "graphics".
- shows: up to 25 words, the picture itself: who or what, where, when. For graphics only the fact it must make clear, never its design. For a document, which text by whom, where and when it was published.
- not_this: up to 15 words, what a search will also bring and would be wrong or empty here, though it looks alike.
- names: people, places and events that must be recognisable, by the name used for them internationally.
- speaker, occasion: for speech and documents, who says or wrote it, and where or to whom and when. Otherwise empty.
- queries: {queries} YouTube queries for this very picture, the more promising first, worded differently and in the languages in which it was most likely uploaded. Three to six words, the way a channel would title the video: who, what, the place or the year. YouTube returns nothing for a long query, so leave out exact days, explanations and words such as footage or official. For speech name the speaker, the occasion and one or two key words of the statement, one query in the speaker's own language. For a document look for its author in those days: the film shows them behind the page. None for graphics.
- stand_in: up to 20 words, the next best picture that is still true and still serves the purpose, and clearly easier to find: another camera, another moment of the same event, the place on those days. Or what a graphic must make clear instead. For quoted speech whose recording may not exist, the original text of it. Empty when only the picture itself would do.
- stand_in_kind: "footage", "graphics", "document" or "none". Quoted words never take "graphics".
- stand_in_query: one YouTube query of the same kind for a footage stand-in, otherwise empty.
- card: "quote" for every place that carries quoted words, whatever its kind. "told" for quoted words that somebody kept repeating and the narrator only tells. "number" for graphics and graphic stand-ins when one single number on screen carries the place. Otherwise "none".
- big: for a card, the number with its unit or the quoted words from the first to the last, copied exactly from the narration of this place. When the marks open in the middle of the person's sentence and its beginning stands before them as theirs, begin there. Otherwise empty.
- label and source: for a card, in the language of the narration. label: up to 7 words saying what the number counts, with its unit or currency when big leaves it out, or who said the words and when. source: a short credit taken from the sources of that line, or empty.
- keep: 0, unless EARLIER PICTURES are listed below and one of them still serves.

Usually one place lasts 3 to 7 seconds; never less than {shortest} s or more than {longest} s, except speech and documents, which run as long as their quote. Do not split one quote.
"""
EARLIER_PROMPT = """
EARLIER PICTURES were decided for an earlier version of this script, each after the words it was for, and footage has been found for them. When a stretch of the new narration makes the same point and such a picture still serves it, give the number of that picture in keep, together with words and purpose; the other fields may stay empty. When the point, the person, the event or a number on screen is a different one, decide anew with keep 0, even if the words look alike. Use each earlier picture at most once.
"""
KINDS = ("speech", "document", "event", "person", "place", "object", "graphics")
# Quoted words last as long as they are read.
QUOTED_KINDS = ("speech", "document")
PLACE_FIELDS = {
    "words": TEXT,
    "purpose": TEXT,
    "kind": enum(*KINDS),
    "shows": TEXT,
    "not_this": TEXT,
    "names": array(TEXT),
    "speaker": TEXT,
    "occasion": TEXT,
    "queries": array(TEXT),
    "stand_in": TEXT,
    "stand_in_kind": enum("footage", "graphics", "document", "none"),
    "stand_in_query": TEXT,
    "card": enum("none", "number", "quote", "told"),
    "big": TEXT,
    "label": TEXT,
    "source": TEXT,
    "keep": INTEGER,
}
WANTED_SCHEMA = obj(beats=array(obj(beat=TEXT, places=array(obj(**PLACE_FIELDS)))))


def _spoken(beat):
    """[(token, second from the beat start)]: real word times when the beat is voiced, else evenly spread."""
    if beat["words"]:
        return [(token, w["start_s"] - beat["start_s"]) for w in beat["words"] for token in _tokens(w["text"])]
    tokens = _tokens(beat["text"])
    return [(token, beat["seconds"] * n / len(tokens)) for n, token in enumerate(tokens)]


def _starts(beat, rows):
    """[(word index, second)] where each place starts, None for words the beat does not say after the previous one."""
    spoken, out, after = _spoken(beat), [], 0
    for number, row in enumerate(rows):
        wanted = _tokens(row["words"])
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


def _card(row, line):
    """The ready-made card for a graphic, only when its number or quote really is in the narration."""
    big = row["big"].strip(" .,;:")
    said = _tokens(big) and " ".join(_tokens(big)) in " ".join(_tokens(line))
    if row["card"] not in ("number", "quote", "told") or not said:
        return None
    if row["card"] == "number" and not any(char.isdigit() for char in big):
        return None
    return {"kind": row["card"], "big": big, "label": row["label"].strip(), "source": row["source"].strip()}


def words_in_marks(line, at_least):
    """The longest words in quotation marks within a line, when they are a statement and not just a term."""
    found = [a or b or c for a, b, c in re.findall(r'«([^»]+)»|“([^”]+)”|"([^"]+)"', line)]
    longest = max(found, key=len, default="")
    return longest if len(longest.split()) >= at_least else ""


def quoted(place):
    """Whether a place carries somebody's quoted words, which are shown at their source."""
    return (place.get("card") or {}).get("kind") == "quote"


def told(place):
    """Whether the narrator only recalls here what somebody kept repeating, over ordinary footage."""
    return (place.get("card") or {}).get("kind") == "told"


def _wrong(row, seconds):
    """What is wrong with one wish, in words its author can act on."""
    problems, name = [], f"the place on {row['words']!r}"
    if seconds > LONGEST_PLACE_S and row["kind"] not in QUOTED_KINDS:
        problems.append(f"{name} would last {seconds:.1f} s; split it")
    if seconds < SHORTEST_PLACE_S:
        problems.append(f"{name} would last {seconds:.1f} s; merge it with its neighbour")
    if row["kind"] not in ("graphics", "document") and not any(q.strip() for q in row["queries"]):
        problems.append(f"{name} needs at least one query")
    if row["kind"] == "speech" and not row["speaker"].strip():
        problems.append(f"{name} needs its speaker")
    if row["stand_in_kind"] == "footage" and not row["stand_in_query"].strip():
        problems.append(f"{name} needs a query for its footage stand-in")
    if row["card"] == "quote" and row["kind"] == "graphics":
        problems.append(f"{name} makes a graphic of quoted words; want speech or a document")
    if row["card"] == "told" and row["kind"] in QUOTED_KINDS:
        problems.append(f"{name} shows words at their source that the narrator only tells; want ordinary footage")
    elif row["kind"] == "document" and row["card"] != "quote":
        problems.append(f"{name} wants a document but names no quoted words in big")
    return problems


def _numbers(text):
    return set(re.findall(r"\d+", text))


def _wrong_keep(row, line, taken):
    """What is wrong with an earlier picture that is used again."""
    if row["need"] in taken:
        return [f"the place on {row['words']!r} keeps an earlier picture that another place already has"]
    if row["kind"] == "graphics" and _numbers(row["was"]) != _numbers(line):
        return [f"the place on {row['words']!r} keeps an earlier graphic, but the numbers in its line are different"]
    return []


def _need(ident, row):
    """Key of a wish. It changes with the wish, so a video judged for an older one is judged again."""
    said = "|".join((row["shows"], row["not_this"], row["stand_in"]))
    return f"{ident}:{hashlib.sha256(said.encode()).hexdigest()[:8]}"


def read_wanted(beats, answer):
    """(places in script order, {beat id: [mistakes]}) from the picture editor's answer."""
    told = {row.get("beat"): row.get("places") or [] for row in answer.get("beats") or []}
    places, mistakes, speaking, taken = [], {}, 0, set()
    for beat in beats:
        rows = told.get(beat["id"]) or []
        starts = _starts(beat, rows)
        wrong = [] if rows else ["this line has no places"]
        wrong += [
            f"the words {row['words']!r} do not start a later part of this line"
            for row, start in zip(rows, starts, strict=True)
            if start is None
        ]
        kept = [(row, start) for row, start in zip(rows, starts, strict=True) if start is not None]
        for number, (row, (index, second)) in enumerate(kept):
            stop, end = kept[number + 1][1] if number + 1 < len(kept) else (len(_spoken(beat)), beat["seconds"])
            wrong += _wrong(row, end - second)
            speaking = speaking + 1 if row["kind"] == "speech" else 0
            if speaking > SPEAKERS_IN_A_ROW:
                wrong.append(f"the place on {row['words']!r} is speaking person number {speaking} in a row")
            ident, line = f"{beat['id']}-{number + 1}", _line(beat, index, stop)
            queries = [q.strip() for q in row["queries"] if q.strip()][:QUERIES]
            wrong += _wrong_keep(row, line, taken) if row.get("need") else []
            if line.count("«") > line.count("»") or line.count("“") > line.count("”"):
                wrong.append(
                    f"the place on {row['words']!r} ends inside a quotation; keep the whole quotation in one place"
                )
            need = row.get("need") or _need(ident, row)
            while need in taken:
                need += "+"
            taken.add(need)
            places.append(
                {
                    **{key: row[key].strip() for key in ("purpose", "shows", "not_this", "speaker", "occasion")},
                    **{key: row[key].strip() for key in ("stand_in", "stand_in_query")},
                    "id": ident,
                    "beat": beat["id"],
                    "chapter": beat["chapter"],
                    "line": line,
                    "start_s": round(second, 2),
                    "seconds": round(end - second, 2),
                    "kind": row["kind"],
                    "names": [name.strip() for name in row["names"] if name.strip()],
                    "queries": [] if row["kind"] == "graphics" else queries,
                    "stand_in_kind": row["stand_in_kind"] if row["stand_in"].strip() else "none",
                    "card": _card(row, line),
                    "need": need,
                }
            )
        if wrong:
            mistakes[beat["id"]] = wrong
    return places, mistakes


def _narration(beats, conclusions):
    rows = []
    for beat in beats:
        rows.append(f"[{beat['id']}] ({beat['seconds']} s) {beat['text']}")
        behind = [conclusions[c] for c in beat["conclusions"] if c in conclusions]
        notes = [f"{title} ({publishers(body)})" if publishers(body) else title for title, body in behind]
        if notes:
            rows.append("  sources: " + "; ".join(notes)[:SOURCE_CHARS])
    return "\n".join(rows)


def _as_row(place, words):
    """An earlier wish as an answer for other words: the same picture under the key its footage was found for."""
    card = place["card"] or {"kind": "none", "big": "", "label": "", "source": ""}
    row = {key: place[key] for key in PLACE_FIELDS if key in place}
    row |= {"card": card["kind"], **{key: card[key] for key in ("big", "label", "source")}}
    if quoted(place) and place["kind"] == "graphics":
        row["kind"] = "document"  # A wish made before quotations were shown at their source.
    return {**row, "words": words, "need": place["need"], "was": place["line"]}


def earlier_wishes(project, beats):
    """[[places of one line]] that these lines may take over: their own, and those of lines gone or rewritten."""
    data, asked = read(project, WANTED, {"places": []}), {beat["id"] for beat in beats}
    busy = {b["id"]: " ".join(b["text"].split()) for b in chapter_beats(project) if b["id"] not in asked}
    groups = {}
    for name in ("places", "earlier"):
        for place in data.get(name) or []:
            groups.setdefault((name, place["beat"]), []).append(place)
    return [
        places
        for (name, beat), places in groups.items()
        if name == "earlier" or " ".join(p["line"] for p in places) != busy.get(beat)
    ]


def unchanged_lines(beats, earlier):
    """{beat id: answer rows} of the lines that an earlier script had word for word, wherever they stood."""
    by_text = {" ".join(p["line"] for p in places): places for places in reversed(earlier)}
    out = {}
    for beat in beats:
        places = by_text.pop(" ".join(beat["text"].split()), None)
        if places:
            out[beat["id"]] = [_as_row(place, place["line"]) for place in places]
    return out


def _with_kept(rows, earlier):
    """The answer with every earlier picture it keeps filled in."""

    def fill(row):
        number = row.get("keep") or 0
        if not 1 <= number <= len(earlier):
            return row
        old = earlier[number - 1]
        return {**_as_row(old, row["words"]), "purpose": row["purpose"].strip() or old["purpose"]}

    return [{**beat, "places": [fill(row) for row in beat.get("places") or []]} for beat in rows]


def ask_for_wanted(narration, beats, earlier, args, log):
    """The wishes for some lines of a chapter, written with the whole chapter in view and corrected once."""
    prompt = WANTED_PROMPT
    for name, value in (
        ("speakers", SPEAKERS_IN_A_ROW),
        ("queries", QUERIES),
        ("shortest", SHORTEST_PLACE_S),
        ("longest", LONGEST_PLACE_S),
    ):
        prompt = prompt.replace("{" + name + "}", str(value))
    prompt += f"\nNARRATION\n{narration}\n\n"
    if earlier:
        listed = "\n".join(f"{n}. «{p['line']}» -> {p['kind']}: {p['shows']}" for n, p in enumerate(earlier, 1))
        prompt += f"{EARLIER_PROMPT}{listed}\n\n"
    asked = "Return these lines: " + ", ".join(beat["id"] for beat in beats) + ".\n"
    options = {"model": args.model, "effort": args.effort, "timeout": 1800, "log": log}
    answer = ask(prompt + asked, WANTED_SCHEMA, step="wanted", **options)
    mistakes = read_wanted(beats, {"beats": _with_kept(answer["beats"], earlier)})[1]
    if mistakes:
        wrong = "\n".join(f"[{beat}] " + "; ".join(problems) for beat, problems in mistakes.items())
        again = (
            f"YOUR ANSWER\n{json.dumps(answer, ensure_ascii=False)}\n\nCode found these mistakes:\n{wrong}\n"
            "Return only the lines named here, corrected and complete. Do not change the other lines.\n"
        )
        fixed = {row["beat"]: row for row in ask(prompt + again, WANTED_SCHEMA, step="wanted-fix", **options)["beats"]}
        answer = {"beats": [row for row in answer["beats"] if row["beat"] not in fixed] + list(fixed.values())}
    return _with_kept(answer["beats"], earlier)


def wanted(project):
    return read(project, WANTED, {"format": 1, "places": []})["places"]


def asked_beats(args):
    """The beats that --chapter and --beat name, in script order."""
    beats = chapter_beats(args.project, args.chapter)
    unknown = [b for b in args.beat or [] if b not in {beat["id"] for beat in beats}]
    if unknown:
        raise ValueError(f"No such beat in the asked chapters: {', '.join(unknown)}.")
    return [beat for beat in beats if not args.beat or beat["id"] in args.beat]


def save_places(project, name, beats, places):
    """Put the places of some beats into a chapter file, in script order, and leave the others alone.

    Places that no line of the script uses any more are kept under `earlier`: a line may come back.
    """
    asked = {beat["id"] for beat in beats}
    order = {beat["id"]: n for n, beat in enumerate(chapter_beats(project))}

    def change(data):
        before = {p.get("need"): p for p in [*(data.get("earlier") or []), *data["places"]]}
        rest = [p for p in data["places"] if p["beat"] in order and p["beat"] not in asked]
        data["places"] = sorted(rest + places, key=lambda p: (order[p["beat"]], p["start_s"]))
        used = {p.get("need") for p in data["places"]}
        data["earlier"] = [p for need, p in before.items() if need and need not in used]

    update(project, name, {"format": 1, "places": []}, change)


def _decide(args, beats, earlier, log):
    """Answer rows of the planning model for these lines, asked in parts at the same time."""
    conclusions, jobs = dossier_conclusions(args.project), []
    for name in dict.fromkeys(beat["chapter"] for beat in beats):
        chapter = chapter_beats(args.project, [name]) if name else beats
        lines, narration = [beat for beat in beats if beat["chapter"] == name], _narration(chapter, conclusions)
        size = -(-len(lines) // -(-len(lines) // LINES_PER_CALL))
        jobs += [(narration, lines[i : i + size]) for i in range(0, len(lines), size)]
    answers = in_parallel(lambda job: ask_for_wanted(job[0], job[1], earlier, args, log), jobs)
    return [row for _job, answer in answers for row in answer or []]


def wanted_command(args):
    """Decide what the viewer should see on every asked line that is new or says something else than before."""
    project, beats = args.project, asked_beats(args)
    asked = {beat["id"] for beat in beats}
    if args.file and any(p["beat"] in asked for p in wanted(project)) and not args.replace:
        raise ValueError("These lines already have their wanted pictures. Add --replace to decide them again.")
    log = folder(project) / USAGE
    before = usage_lines(log)
    earlier = [] if args.replace else earlier_wishes(project, beats)
    same = unchanged_lines(beats, earlier)
    if args.file:
        rows = json.loads(Path(args.file).expanduser().read_text(encoding="utf-8"))["beats"]
    else:
        taken = {row["need"] for lines in same.values() for row in lines}
        free = [p for places in earlier for p in places if p["need"] not in taken]
        rows = _decide(args, [beat for beat in beats if beat["id"] not in same], free, log)
    rows += [{"beat": ident, "places": places} for ident, places in same.items()]
    places, mistakes = read_wanted(beats, {"beats": rows})
    for beat, problems in mistakes.items():
        record_warning("WANTED_CHECK", f"{beat}: " + "; ".join(problems))
    if not places:
        raise ValueError("No line got a wanted picture; nothing was saved.")
    known = {p["need"] for lines in earlier for p in lines}
    save_places(project, WANTED, beats, places)
    kinds = {kind: sum(p["kind"] == kind for p in places) for kind in KINDS}
    line = f"{len(places)} place(s) for {len(beats)} beat(s): " + ", ".join(f"{n} {k}" for k, n in kinds.items() if n)
    if known:
        kept = sum(p["need"] in known for p in places)
        line += f"; {kept} kept from the earlier script, {len(places) - kept} new"
    return {
        "summary": {"line": line + ".", "next": "Find the footage for them with chapter-gather."},
        "wanted": str(folder(project) / WANTED),
        "new": [p["id"] for p in places if p["need"] not in known],
        "models": usage_since(log, before),
    }
