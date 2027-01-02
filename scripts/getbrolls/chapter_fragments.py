"""The real fragments behind a chapter's plan: fetched small, cut at real cuts, checked by eye.

An overview shows one frame every few seconds, so a planned shot is only a promise. This step
fetches the seconds around it in a small size, finds the cuts, shows the stretch to the viewing
model and keeps what fits. The result is a normal candidate with a preview, waiting for the
person. Full quality is downloaded by `fetch`, after approval and permission.
"""

import json
import math
import re
import tempfile
from itertools import pairwise
from pathlib import Path
from urllib.parse import urljoin

from . import social, storyboard_sheets
from .chapter_catalog import FETCH_WORKERS, PICTURES_PER_LOOK, catalogue
from .chapter_plan import PLAN, next_step_down, plan
from .chapter_script import USAGE, folder
from .chapter_wanted import wanted
from .codex_agent import FLAG, INTEGER, TEXT, array, ask, enum, in_parallel, obj, usage_lines, usage_since
from .http import ProviderError, SourceRefusedError, download
from .ledger import Ledger, digest
from .media import probe, review_preview, run
from .models import id_stem, set_segment
from .runtime import command_lock_wait, project_lock, record_warning

SMALL_SIDE = 480
CELLS = 12
LEAD_S, WINDOW_S, SPARE_S = 4.0, 13.0, 1.0
# A speaker is seen and heard for a moment before the translation of their words begins.
BEFORE_SPEECH_S = 1.2
LONGEST_FRAGMENT_S = 30.0
SHORTEST_STRETCH_S = 1.5
CUT_THRESHOLD = 10
CUT_MARGIN_S = 0.1
SAMPLES_PER_S = 4
MAX_PIECE_BYTES = 64 * 1024 * 1024


def window(shot, seconds, length_s):
    """(start, end) in the source that is worth fetching for one planned shot."""
    if "to" in shot:
        start, end = shot["t"] - BEFORE_SPEECH_S - 0.3, max(shot["to"], shot["t"] + seconds) + 0.5
    else:
        start = shot["t"] - LEAD_S
        end = start + max(WINDOW_S, seconds + 2 * LEAD_S)
    start = max(0.0, start)
    return round(start, 2), round(min(end, start + LONGEST_FRAGMENT_S, length_s or math.inf), 2)


def _pieces(playlist, start, end):
    """([urls], second of the first piece, init url or None) of the HLS pieces that cover [start, end]."""
    position, wanted, first = 0.0, [], None
    for duration, name in re.findall(r"#EXTINF:([\d.]+)[^\n]*\n(?:#[^\n]*\n)*([^#\s][^\n]*)", playlist):
        if position + float(duration) > start and position < end:
            first = position if first is None else first
            wanted.append(name.strip())
        position += float(duration)
    init = re.search(r'#EXT-X-MAP:URI="([^"]+)"', playlist)
    return wanted, first or 0.0, init.group(1) if init else None


def small_stream(info):
    """URL of the best small H.264 HLS playlist in yt-dlp metadata, or None."""
    small = [
        f
        for f in info.get("formats") or []
        if str(f.get("protocol") or "").startswith("m3u8")
        and "avc" in str(f.get("vcodec") or "")
        and min(f.get("height") or math.inf, f.get("width") or math.inf) <= SMALL_SIDE
    ]
    return max(small, key=lambda f: f.get("height") or 0)["url"] if small else None


def fetch_small(info, target, start, end, sound=False):
    """Save [start, end] of the video in a small size; only the needed seconds are transferred. The playlist has no sound."""
    stream = None if sound else small_stream(info)
    with tempfile.TemporaryDirectory(prefix="gb-piece-") as work:
        folder_ = Path(work)
        source, offset = folder_ / "source.bin", 0.0
        try:
            if not stream:
                raise ProviderError("no small stream")
            playlist = download(stream, folder_ / "list.m3u8", max_bytes=MAX_PIECE_BYTES)
            names, offset, init = _pieces(playlist.read_text(encoding="utf-8"), start, end)
            if not names:
                raise ProviderError("the playlist does not cover these seconds")
            with source.open("wb") as out:
                for number, name in enumerate([init, *names] if init else names):
                    piece = folder_ / f"{number:03}.bin"
                    out.write(download(urljoin(stream, name), piece, max_bytes=MAX_PIECE_BYTES).read_bytes())
        except ProviderError as exc:
            if not sound:
                record_warning("SMALL_COPY_FALLBACK", f"{info.get('id')}: {exc}")
            source, offset = folder_ / "source.mp4", start
            source.unlink(missing_ok=True)
            social.download_segment(info["webpage_url"], source, start, end, tolerant=True)
        fit = f"scale='if(gt(iw,ih),-2,min(iw,{SMALL_SIDE}))':'if(gt(iw,ih),min(ih,{SMALL_SIDE}),-2)',setsar=1"
        cut_out(source, target, (start - offset, end - start), fit, sound)


def cut_out(source, target, part, picture="null", sound=False):
    """Re-encode one stretch exactly; `part` is its (start, length)."""
    start, length = part
    where = ["-ss", str(max(0.0, round(start, 3))), "-i", str(source), "-t", str(round(length, 3))]
    how = ["-vf", picture, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p"]
    how += ["-c:a", "aac", "-b:a", "160k"] if sound else ["-an"]
    run(["ffmpeg", "-v", "error", "-y", *where, *how, "-movflags", "+faststart", str(target)], op="fragment")


def find_cuts(path):
    """Seconds of the hard cuts inside a file."""
    report = ["-vf", f"scdet=t={CUT_THRESHOLD},metadata=print:key=lavfi.scd.time:file=-", "-an", "-f", "null", "-"]
    printed = run(["ffmpeg", "-v", "error", "-i", str(path), *report], op="cuts")
    return [float(value) for value in re.findall(r"lavfi\.scd\.time=([\d.]+)", printed)]


def empty_seconds(path):
    """Seconds, four a second, where the picture is one flat tone: black before a launch, a white flash."""
    hashes = storyboard_sheets.frame_hashes(path, f"fps={SAMPLES_PER_S}")
    return [n / SAMPLES_PER_S for n, value in enumerate(hashes) if value is None]


def stretch(cuts, start, end):
    """The longest piece of [start, end] without a cut inside, or None when every piece is too short."""
    edges = [start, *[c for c in cuts if start < c < end], end]
    pieces = []
    for number, (a, b) in enumerate(pairwise(edges)):
        a_safe = a + (CUT_MARGIN_S if number else 0)
        b_safe = b - (CUT_MARGIN_S if number < len(edges) - 2 else 0)
        pieces.append((b_safe - a_safe, -a_safe, b_safe))
    length, minus_start, stop = max(pieces)
    return (round(-minus_start, 2), round(stop, 2)) if length >= SHORTEST_STRETCH_S else None


CHECK_PROMPT = """Each attached picture shows ONE short fragment of a video as {cells} frames in order, each with its number in the corner. The band above each picture carries its number, 1..{count}: read it there and give it as "picture". Check whether the fragment really shows what its NEED names, for the narration line given.
- fits: "yes", "weak" (related, not quite it) or "no". Judge only what is visible, together with the video title. What is named after NOT is "no".
- first, last: numbers of the first and last frame of the best continuous stretch that shows it, without a change to another shot; 0 and 0 when nothing fits.
- text_over: true when a caption, banner or title covers part of the picture in that stretch. Ignore channel logos.
- filmed: false when it is drawn, computer generated or made by an image or video AI instead of filmed by a camera. A dramatic picture that is too perfect, lit like a film poster or completely still is a sign of AI.
- sharp: false when it is blurred or mostly a transition.
- note: up to 12 English words on what is seen.

"""
CHECK_SCHEMA = obj(
    pictures=array(
        obj(
            picture=INTEGER,
            fits=enum("yes", "weak", "no"),
            first=INTEGER,
            last=INTEGER,
            text_over=FLAG,
            filmed=FLAG,
            sharp=FLAG,
            note=TEXT,
        )
    )
)


def _collect(work, videos, jobs):
    """(fragments, places that must wait): every planned stretch with its cuts and a numbered sheet.

    A place waits when the source refused this computer before its videos were tried.
    """
    by_video, tried = {}, set()
    for number, (place, rank, shot) in enumerate(jobs):
        by_video.setdefault(shot["video"], []).append((number, place, rank, shot))

    def fetch(group):
        ident, rows = group
        tried.add(ident)
        raw, _warnings = social.run(
            ["--dump-single-json", "--skip-download", "--", videos[ident]["url"]], timeout=90, op="metadata"
        )
        info, out = json.loads(raw), []
        for number, place, rank, shot in rows:
            start, end = window(shot, place["seconds"], videos[ident]["length_s"])
            path = work / f"{number:03}.mp4"
            fetch_small(info, path, start, end)
            length = probe(path)["duration_s"]
            sheet = work / f"{number:03}.jpg"
            frames = f"fps={CELLS / length}:start_time=0,scale=320:-2,setsar=1,format=yuv420p"
            storyboard_sheets.tile([path], [frames], sheet, CELLS, columns=4)
            fragment = {"place": place, "rank": rank, "shot": shot, "path": path, "sheet": sheet}
            looks = {"cuts": find_cuts(path), "empty": empty_seconds(path)}
            out.append({**fragment, "start_s": start, "length_s": length, **looks})
        return out

    def fetch_or_wait(group):
        try:
            return fetch(group)
        except SourceRefusedError:
            tried.discard(group[0])
            raise

    done = in_parallel(fetch_or_wait, by_video.items(), FETCH_WORKERS)
    waiting = {place["id"] for (ident, rows), _out in done if ident not in tried for _n, place, _rank, _shot in rows}
    return [row for _group, rows in done for row in rows or []], waiting


def _seen(place):
    """What the footage of a place has to show; behind a quoted page that is its author, not the text."""
    if place["kind"] != "document":
        return place["why"]
    return f"the author of these words, or the moment they belong to: {place['card']['label'] or place['why']}"


def _check(fragments, videos, log):
    """Add the viewing model's verdict and the exact stretch to every fragment."""

    def look(batch):
        prompt = CHECK_PROMPT.replace("{cells}", str(CELLS)).replace("{count}", str(len(batch)))
        prompt += "\n".join(
            f"Picture {n}: NEED: {_seen(f['place'])} | NOT: {f['place']['not_this'] or '-'} | LINE: {f['place']['line'][:200]} | "
            f"title: {videos[f['shot']['video']]['title']}"
            for n, f in enumerate(batch, 1)
        )
        with tempfile.TemporaryDirectory(prefix="gb-check-") as work:
            pictures = storyboard_sheets.label_pictures([f["sheet"] for f in batch], work)
            return ask(prompt, CHECK_SCHEMA, step="check", images=pictures, log=log)

    batches = [fragments[i : i + PICTURES_PER_LOOK] for i in range(0, len(fragments), PICTURES_PER_LOOK)]
    for batch, answer in in_parallel(look, batches):
        for row in (answer or {}).get("pictures") or []:
            if 1 <= row["picture"] <= len(batch):
                fragment = batch[row["picture"] - 1]
                fragment["check"] = {k: row[k] for k in ("fits", "text_over", "filmed", "sharp", "note")}
                fragment["stretch"] = _exact(fragment, row["first"], row["last"])


def _exact(fragment, first, last):
    """Seconds inside the fragment that go on screen; a quoted statement keeps its spoken bounds."""
    need, length = fragment["place"]["seconds"] + SPARE_S, fragment["length_s"]
    if "to" in fragment["shot"]:
        start = max(0.0, fragment["shot"]["t"] - fragment["start_s"])
        before = max(0.0, start - BEFORE_SPEECH_S, *(c + CUT_MARGIN_S for c in fragment["cuts"] if c < start))
        stop = min(length, max(start + need, fragment["shot"]["to"] - fragment["start_s"]))
        return round(min(before, start), 2), round(stop, 2)
    if not 1 <= first <= last <= CELLS:
        return None
    found = stretch(fragment["cuts"], (first - 1) * length / CELLS, last * length / CELLS)
    while found and any(abs(found[0] - second) < 1 / SAMPLES_PER_S for second in fragment["empty"]):
        later = round(found[0] + 1 / SAMPLES_PER_S, 2)
        found = (later, found[1]) if found[1] - later >= SHORTEST_STRETCH_S else None
    return found and (found[0], round(min(found[1], found[0] + max(need, SHORTEST_STRETCH_S)), 2))


def _usable(fragment):
    check = fragment.get("check")
    if not check or check["fits"] == "no" or not check["sharp"] or not fragment["stretch"]:
        return False
    # An animation may explain how a thing works; an event, a place or a person has to be real footage.
    return check["filmed"] or (fragment["place"]["wants"] == "object" and not check["text_over"])


def _quality(fragment):
    check, (start, end) = fragment["check"], fragment["stretch"]
    short = end - start < fragment["place"]["seconds"] - 0.5
    # The moment the quoted words are spoken comes first, even under the banner of its channel.
    silent = "to" not in fragment["shot"]
    return (silent, check["fits"] != "yes", not check["filmed"], check["text_over"], short, fragment["rank"])


def _register(ledger, setup, fragment, rank):
    """Turn one checked fragment into a candidate with a preview; a decision already made is never touched."""
    from .providers import resolve
    from .rules import allowed, format_report

    rules, config = setup["rules"], setup["config"]
    place, (start, end), video = fragment["place"], fragment["stretch"], setup["videos"][fragment["shot"]["video"]]
    c = resolve(video["url"])
    c["title"], c["creator"]["name"] = video["title"], video["channel"] or None
    c["media"].update(duration_s=video["length_s"], height=video["height"] or None)
    if video["free"]:
        c["rights"]["license_name"] = "Creative Commons Attribution (declared on YouTube)"
    c["id"] += f":shot:{place['beat']}:place:{place['id'].rpartition('-')[2]}"
    c["shot"] = place["beat"]
    if not allowed(c, rules):
        return None
    known = next((row for row in ledger.data["items"] if row["id"] == c["id"]), None)
    if known and (known["approval"]["status"] != "pending" or known["state"] == "rejected"):
        return known
    if known:
        ledger.data["items"].remove(known)
        c["segment"]["revision"] = known["segment"]["revision"]
    c["format"] = format_report(c, rules)
    set_segment(c, round(fragment["start_s"] + start, 2), round(fragment["start_s"] + end, 2))
    c.update(place=place["id"], place_rank=rank, narration=place["line"], check=fragment["check"])
    if "to" in fragment["shot"]:
        c["speech"] = {"from_s": fragment["shot"]["t"], "to_s": fragment["shot"]["to"]}
    c["match"]["reason"] = place["why"]
    previews = ledger.root / "previews"
    stem = f"{id_stem(c['id'])}-r{c['segment']['revision']}"
    draft = previews / f"{stem}-draft.mp4"
    cut_out(fragment["path"], draft, (start, end - start))
    c["draft"] = {"path": f"previews/{draft.name}", "sha256": digest(draft), "duration_s": probe(draft)["duration_s"]}
    label = {"title": c["title"], "id": c["id"], "offset": c["segment"]["start_s"], "duration": video["length_s"]}
    longest = max(config["max_seconds"], math.ceil(c["draft"]["duration_s"]))  # the file may end a frame later
    c["preview"].update(
        review_preview(draft, previews, stem, 0, c["draft"]["duration_s"], {**config, "max_seconds": longest}, label)
    )
    c["state"] = "awaiting_approval"
    ledger.data["items"].append(c)
    return c


def belongs(c, place):
    """Whether a candidate was made for this very place: the same words, not only the same number."""
    return c.get("place") == place["id"] and c.get("narration") == place["line"]


def _to_cut(place):
    """The planned shots that are really cut, best first: one per video."""
    shots = {}
    for shot in place["shots"]:
        shots.setdefault(shot["video"], shot)
    return list(shots.values())


def _planned(c, place):
    """Whether an option was cut around a shot that the plan names now, and not by an earlier plan."""
    for shot in _to_cut(place):
        start, end = window(shot, place["seconds"], None)
        if shot["video"] == c["source_id"] and start <= (c["segment"].get("start_s") or 0) <= end:
            return True
    return False


def _finished(items, place):
    return any(belongs(c, place) and (c["approval"]["status"] == "approved" or _planned(c, place)) for c in items)


def fragments_command(args):
    """Fetch, check and register up to three fragments for every footage place without options from its plan."""
    from .config import settings
    from .rendering import render
    from .rules import load_rules

    project, rules = args.project, load_rules(args.project)
    items = Ledger(project, recover=False).data["items"]
    places = [p for p in plan(project)["places"] if not args.chapter or p["chapter"] in args.chapter]
    if not places:
        raise ValueError("There is no picture plan for this: run chapter-plan first.")
    open_places = [p for p in places if p["kind"] in ("footage", "document") and p["shots"] and not _finished(items, p)]
    videos, log = catalogue(project)["videos"], folder(project) / USAGE
    setup = {"rules": rules, "config": settings(), "videos": videos}
    before = usage_lines(log)
    jobs = [(place, rank, shot) for place in open_places for rank, shot in enumerate(_to_cut(place))]
    with tempfile.TemporaryDirectory(prefix="gb-chapter-") as work:
        fragments, waiting = _collect(Path(work), videos, jobs)
        _check(fragments, videos, log)
        with project_lock(project, timeout=command_lock_wait()):
            ledger = Ledger(project)
            added, empty, later = [], [], 0
            for place in open_places:
                usable = sorted((f for f in fragments if f["place"] is place and _usable(f)), key=_quality)
                if not usable and place["id"] in waiting:
                    later += 1
                    continue
                kept = [c for rank, f in enumerate(usable) if (c := _register(ledger, setup, f, rank))]
                added += kept
                # Options of an earlier plan that nobody decided on make room for the new ones.
                ledger.data["items"] = [
                    c
                    for c in ledger.data["items"]
                    if not belongs(c, place)
                    or c in kept
                    or c["approval"]["status"] != "pending"
                    or c["state"] == "rejected"
                ]
                if not kept:
                    empty.append(place["id"])
            ledger.save_many("chapter-fragments", added)
            _reopen(project, set(empty))
            page = render(ledger)
    line = (
        f"{len(open_places)} place(s): {len(open_places) - len(empty) - later} have a checked fragment, "
        f"{len(added)} option(s) in total, {len(empty)} lost their footage."
    )
    if later:
        line += f" {later} wait: the source refused this computer. Run the same command again in a few hours."
    return {
        "summary": {
            "line": line,
            "next": "Open the Storyboard with serve: the chapter player shows every place in order.",
        },
        "review": page,
        "lost_their_footage": empty,
        "models": usage_since(log, before),
    }


def _reopen(project, empty):
    """Places whose every fragment failed the check take the next step down. The caller holds the project lock."""
    from .ledger import atomic_write

    data, wishes = plan(project), {wish["need"]: wish for wish in wanted(project)}
    for place in data["places"]:
        if place["id"] in empty:
            next_step_down(place, wishes)
    atomic_write(folder(project) / PLAN, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
