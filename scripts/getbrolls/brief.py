"""The user's editorial brief: Markdown with a single JSON block, validated by hand.

Same contract as `rules.py`: no YAML, no code execution, errors
in plain language saying what to do. The brief describes the video and the beats; each beat becomes a
ready command (`search`/`resolve`/`preview`) and links to the candidate through `--shot`.
"""

import json
import os
import re
import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scripts" / "gb.py"

# The beat id is also a `--shot` value, so it uses a narrower alphabet than that.
BEAT_ID_RE = re.compile(r"[a-z0-9-]{1,40}")
FORMATS = ("native", "reels", "horizontal")
INTENTS = ("literal", "illustrative")
# Visual route of a beat (references/visual-routes.md): one base layer, optionally with
# authored graphics over it. "pending" means the managing agent has not decided yet.
ROUTES = ("pending", "footage", "graphics", "footage+graphics")
POSTURES = ("per_item_evidence", "user_declaration")
SOURCES = (
    "archive",
    "youtube",
    "instagram",
    "tiktok",
    "pexels",
    "pixabay",
    "commons",
    "nasa",
    "loc",
    "dvids",
    "europeana",
    "nara",
    "mapillary",
    "telegram",
    "x",
    "gdelt_tv",
    "ec_audiovisual",
    "un_webtv",
    "un_avlibrary",
    "destockd",
    "local",
)
STOCK_SOURCES = ("pexels", "pixabay")
SEARCHABLE = (
    "youtube",
    "pexels",
    "pixabay",
    "commons",
    "nasa",
    "archive",
    "loc",
    "dvids",
    "europeana",
    "nara",
    "mapillary",
    "telegram",
    "gdelt_tv",
    "ec_audiovisual",
    "un_webtv",
)
MIN_HINT_S = 0.5
MAX_HINT_S = 120

# Word ceiling of the suggested query, the same as `search`: a video source matches by
# word, and the `target` is written for people to read, not for the API to search.
QUERY_MAX_TOKENS = 6
# Sources that publish photos, in the order they are worth trying for an image beat.
STILL_SOURCES = (
    "commons",
    "nasa",
    "archive",
    "loc",
    "dvids",
    "europeana",
    "nara",
    "ec_audiovisual",
    "mapillary",
    "telegram",
)
# The `target` talks about a still frame, not a video: the search has to ask for an image.
STILL_WORDS = ("foto", "fotografia", "imagem", "print", "still", "captura de tela", "screenshot", "retrato")
# Words that narrow no search at all; going out with them only spends space under the ceiling.
QUERY_STOPWORDS = frozenset(
    [
        "a",
        "o",
        "as",
        "os",
        "um",
        "uma",
        "uns",
        "umas",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "ao",
        "aos",
        "à",
        "às",
        "pelo",
        "pela",
        "pelos",
        "pelas",
        "com",
        "sem",
        "por",
        "para",
        "que",
        "e",
        "ou",
        "mas",
        "se",
        "como",
        "onde",
        "quando",
        "sobre",
        "entre",
        "até",
        "durante",
        "um",
        "dos",
        "the",
        "of",
        "and",
        "or",
        "in",
        "on",
        "at",
        "for",
        "with",
        "a",
        "an",
        "to",
        "from",
    ]
)


def read_json_block(path, missing, syntax, not_object=None):
    """Reads `path` and returns the single ```json block in it, already decoded.

    `missing` and `syntax` are the messages (already written) for the
    cases of zero/more than one block and of malformed JSON, respectively. If
    `not_object` is given, the result also has to be an object
    (dict), otherwise that message is raised.
    """
    raw = Path(path).read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*\n(.*?)\n```", raw, re.DOTALL)
    if len(blocks) != 1:
        raise ValueError(missing)
    try:
        value = json.loads(blocks[0])
    except json.JSONDecodeError:
        raise ValueError(syntax) from None
    if not_object is not None and not isinstance(value, dict):
        raise ValueError(not_object)
    return value


def brief_path(project):
    """The file that counts for this project: GB_BRIEF_FILE wins over the folder's BRIEF.md."""
    override = os.environ.get("GB_BRIEF_FILE")
    path = Path(override) if override else Path(project) / "BRIEF.md"
    # Absolute path: the answer is read from a folder other than the project's.
    return path.expanduser().resolve()


def load_brief(project):
    """Reads the project's BRIEF.md and returns the JSON with legacy routes mapped, without validating the content."""
    path = brief_path(project)
    if not path.exists():
        if os.environ.get("GB_BRIEF_FILE"):
            raise ValueError(
                "GB_BRIEF_FILE points to a file that does not exist: fix the path "
                "or delete that variable to use the BRIEF.md of the work folder."
            )
        raise ValueError(
            "This project has no BRIEF.md yet. Run `/scenequarry-brief` to do the "
            "interview, or `init-brief --project ...` to create the template and fill it in."
        )
    data = read_json_block(
        path,
        missing=(
            "BRIEF.md needs exactly one ```json block — delete the extra blocks "
            "or run `init-brief` in a clean folder to start from a template."
        ),
        syntax=(
            "The BRIEF.md json block has a typo (a stray comma or "
            "quote). Fix that line and run `brief --validate` again."
        ),
    )

    if isinstance(data.get("beats"), list):
        normalize_legacy_routes(data["beats"])
    return data


def normalize_legacy_routes(beats):
    import warnings

    from .runtime import ACTIVE, record_warning

    legacy = {"ai": "pending", "ai+graphics": "graphics"}
    converted = []
    for beat in beats:
        route = beat.get("route") if isinstance(beat, dict) else None
        if isinstance(route, str) and route in legacy:
            beat["route"] = legacy[route]
            converted.append(f"{beat.get('id')} ({route} to {legacy[route]})")
    if converted:
        message = "Retired BRIEF.md routes interpreted in memory only for beats: " + ", ".join(converted)
        current = ACTIVE.get()
        if current is None:
            warnings.warn(message, stacklevel=2)
        elif not any(w["code"] == "LEGACY_ROUTES" for w in current["warnings"]):
            record_warning("LEGACY_ROUTES", message)


def _text(value, field, required=True):
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(
            f'In BRIEF.md, "{field}" has to be a text in quotes' + ("." if not required else " and cannot be empty.")
        )
    return value


def _number(value, field, low, high, required=True):
    if value is None and not required:
        return None
    if type(value) not in (int, float) or isinstance(value, bool) or not low <= value <= high:
        raise ValueError(
            f'In BRIEF.md, "{field}" has to be a number between {low} and {high}' + ("." if required else " (or null).")
        )
    return value


def _flag(value, field):
    if not isinstance(value, bool):
        raise ValueError(f'In BRIEF.md, "{field}" has to be true or false.')
    return value


def _choice(value, field, options):
    if value not in options:
        raise ValueError(f'In BRIEF.md, "{field}" has to be ' + " or ".join(f'"{o}"' for o in options) + ".")
    return value


def _sources(value, field):
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(v, str) or v not in SOURCES for v in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError(
            f'In BRIEF.md, "{field}" only accepts, without repeats, a list of these sources: '
            + ", ".join(SOURCES)
            + "."
        )
    return list(value)


def _queries(value, field):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
        raise ValueError(f'In BRIEF.md, "{field}" has to be a list of search phrases in quotes.')
    return list(value)


def _dictionary(data, field):
    value = data.get(field)
    if not isinstance(value, dict):
        raise ValueError(
            f'In BRIEF.md, "{field}" has to be a block in braces with the keys described in docs/BRIEF.md.'
        )
    return value


def resolve_beat(defaults, beat, position):
    """Beat with the gaps filled by the brief's defaults; no extra fields."""
    where = f"beats[{position}]"
    identifier = _text(beat.get("id"), f"{where}.id") or ""
    if not BEAT_ID_RE.fullmatch(identifier):
        raise ValueError(
            f'In BRIEF.md, the beat id "{identifier}" does not work: use 1 to 40 '
            "characters with lowercase letters, digits and hyphens (it also becomes the "
            "--shot value)."
        )
    sources = (
        _sources(beat["allowed_sources"], f"{where}.allowed_sources")
        if beat.get("allowed_sources") is not None
        else list(defaults["allowed_sources"])
    )
    stock = _flag(beat["stock"], f"{where}.stock") if beat.get("stock") is not None else defaults["stock"]
    banks = [s for s in sources if s in STOCK_SOURCES]
    if stock and not banks:
        raise ValueError(
            f'Beat "{identifier}" has "stock": true, but no stock library source '
            "in allowed_sources. Add pexels or pixabay, or set stock to false."
        )
    if not stock and banks:
        raise ValueError(
            f'Beat "{identifier}" allows ' + " and ".join(banks) + ' with "stock": false. '
            "Set stock to true if stock material may come in, or remove those "
            "sources from allowed_sources."
        )
    return {
        "id": identifier,
        "narration": _text(beat.get("narration"), f"{where}.narration", required=False),
        "target": _text(beat.get("target"), f"{where}.target"),
        "intent": _choice(beat.get("intent", defaults["intent"]), f"{where}.intent", INTENTS),
        "allowed_sources": sources,
        "stock": stock,
        "duration_hint_s": _number(
            beat.get("duration_hint_s", defaults["duration_hint_s"]),
            f"{where}.duration_hint_s",
            MIN_HINT_S,
            MAX_HINT_S,
            required=False,
        ),
        "queries": _queries(beat.get("queries"), f"{where}.queries"),
        "notes": _text(beat.get("notes"), f"{where}.notes", required=False),
        # Stalled beat: a fact only the person has is missing (the company, the date, the link,
        # their material). It is not "no candidate yet" — it is an open question, and that is
        # why it leaves the coverage count instead of becoming one more search.
        "blocked_reason": _text(beat.get("blocked_reason"), f"{where}.blocked_reason", required=False),
        "route": _choice(beat.get("route") or "pending", f"{where}.route", ROUTES),
        "route_reason": _text(beat.get("route_reason"), f"{where}.route_reason", required=False),
        "chapter": _text(beat.get("chapter"), f"{where}.chapter", required=False),
        "conclusions": [c for c in beat.get("conclusions") or [] if isinstance(c, str)],
        "source_sha256": _text(beat.get("source_sha256"), f"{where}.source_sha256", required=False),
        "text_changed_from": _text(beat.get("text_changed_from"), f"{where}.text_changed_from", required=False),
    }


def validate_brief(data, rules=None):
    """Returns (normalized brief, conflicts). Error = unusable brief; conflict = warning."""
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError('In BRIEF.md, "version" has to be the number 1. Fix that line.')
    video = _dictionary(data, "video")
    delivery = _dictionary(video, "delivery")
    rights = _dictionary(data, "rights")
    defaults = _dictionary(data, "defaults")
    video = {
        "title": _text(video.get("title"), "video.title"),
        "objective": _text(video.get("objective"), "video.objective"),
        "audience": _text(video.get("audience"), "video.audience", required=False),
        "delivery": {
            "format": _choice(delivery.get("format"), "video.delivery.format", FORMATS),
            "duration_s": _number(delivery.get("duration_s"), "video.delivery.duration_s", 1, 36000, required=False),
            "platform": _text(delivery.get("platform"), "video.delivery.platform", required=False),
        },
    }
    rights = {
        "posture": _choice(rights.get("posture"), "rights.posture", POSTURES),
        "stock_allowed": _flag(rights.get("stock_allowed"), "rights.stock_allowed"),
        "notes": _text(rights.get("notes"), "rights.notes", required=False),
    }
    defaults = {
        "allowed_sources": _sources(defaults.get("allowed_sources"), "defaults.allowed_sources"),
        "intent": _choice(defaults.get("intent"), "defaults.intent", INTENTS),
        "duration_hint_s": _number(defaults.get("duration_hint_s"), "defaults.duration_hint_s", MIN_HINT_S, MAX_HINT_S),
        "stock": _flag(defaults.get("stock"), "defaults.stock"),
    }
    raw_beats = data.get("beats")
    if not isinstance(raw_beats, list) or not raw_beats or any(not isinstance(b, dict) for b in raw_beats):
        raise ValueError(
            'In BRIEF.md, "beats" has to be a list with at least one beat; each beat needs "id" and "target".'
        )
    beats, seen = [], set()
    for position, raw in enumerate(raw_beats):
        resolved = resolve_beat(defaults, raw, position)
        if resolved["id"] in seen:
            raise ValueError(
                f'The beat id "{resolved["id"]}" is repeated in BRIEF.md. Each beat '
                "needs a unique id, because it becomes the candidate's --shot."
            )
        seen.add(resolved["id"])
        beats.append({"id": resolved["id"], "resolved": resolved})
    conflicts = []
    if not rights["stock_allowed"] and any(b["resolved"]["stock"] for b in beats):
        conflicts.append(
            'The brief says "rights.stock_allowed": false, but there is a beat with "stock": true. '
            "Confirm with the person before searching stock libraries."
        )
    if isinstance(rules, dict):
        target = rules.get("video_format")
        if target in FORMATS and target != video["delivery"]["format"]:
            # The message has to fit in one action: without the literal command, agents read
            # this as "the brief is invalid" and stopped the whole flow on a warning.
            conflicts.append(
                f'The brief delivers in "{video["delivery"]["format"]}" and RULES.md is in '
                f'"{target}". It is not a brief error; it is a RULES.md default nobody '
                "aligned yet. Resolve it with one of these two, and go on: "
                f"`init-rules --format {video['delivery']['format']} --force --project <project>` "
                "aligns the rule to the brief (the case when the person named the platform), "
                f'or change "video.delivery.format" to "{target}" in BRIEF.md.'
            )
    # An unreadable or missing RULES.md is not a filled-in declaration: the stance that transfers
    # responsibility to a person never passes for lack of a file to check.
    copyright_block = (rules or {}).get("copyright") or {}
    if rights["posture"] == "user_declaration" and any(
        not (copyright_block.get(key) or "").strip() for key in ("responsible_person", "declaration")
    ):
        raise ValueError(
            'The brief assumes "user_declaration", but RULES.md has no readable name and '
            'declaration. Run `init-rules --mode user_declaration --responsible "NAME" '
            '--declaration "sentence" --force` before going on.'
        )
    return (
        {"version": 1, "video": video, "rights": rights, "defaults": defaults, "beats": beats},
        conflicts,
    )


def search_query(beat, limit=QUERY_MAX_TOKENS):
    """Terms that go to the source: entity + action, never the whole `target` sentence.

    `target` describes what needs to appear on screen ("screenshot of the competitor's
    pricing page with the value highlighted"); sending that to the API returns zero items,
    because video search matches by word. The beat's first `queries[]`, when it
    exists, is the person's choice and goes through whole.
    """
    if beat.get("queries"):
        return beat["queries"][0]
    words = re.findall(r"[^\W_]+(?:[-'][^\W_]+)*", beat["target"], re.UNICODE)
    kept = [w for w in words if w.lower() not in QUERY_STOPWORDS] or words
    return " ".join(kept[:limit]) or beat["target"]


def wants_a_still(beat):
    """Does the beat ask for a still frame? `target`/`notes` say so, and the asset_type confirms."""
    if str(beat.get("asset_type") or "").startswith("image"):
        return True
    haystack = " ".join(str(beat.get(key) or "") for key in ("target", "notes")).lower()
    return any(word in haystack for word in STILL_WORDS)


def missing_provider_keys(beat):
    """Sources of this beat this machine has no key to query.

    An image library only answers with an API key. Without it the problem is not the beat
    being badly described — it is the environment, and the right question is about the key, not about the
    company or the date.
    """
    from .providers import KEYS

    return [
        {"provider": name, "env_key": KEYS[name]}
        for name in beat["allowed_sources"]
        if name in KEYS and not os.environ.get(KEYS[name])
    ]


def stock_only(beat):
    """A beat that can only be served by a stock library (pexels/pixabay), and by nothing else."""
    return bool(beat["allowed_sources"]) and set(beat["allowed_sources"]) <= set(STOCK_SOURCES)


def provider_unavailable(beat):
    """A key is missing for every allowed source of this beat: it is environment, not content."""
    blocked = {entry["provider"] for entry in missing_provider_keys(beat)}
    return bool(beat["allowed_sources"]) and set(beat["allowed_sources"]) <= blocked


def unavailable_phrase(entries):
    """A single sentence: which provider is missing, which variable and where it lives."""
    names = " and ".join(dict.fromkeys(entry["provider"] for entry in entries))
    keys = " and ".join(dict.fromkeys(entry["env_key"] for entry in entries))
    return (
        f"The only source allowed for this clip is {names}, and it is not "
        f"available in this environment: the API key is missing. Put {keys} in the skill's "
        "`.env` file (or in the environment) and I search right away. While the key does not "
        "exist, no search here is possible — it is not missing information on your side."
    )


def provider_warnings(beats):
    """Environment warnings of the brief: a provider key missing here, beat by beat.

    It does not invalidate the brief — the file is right; what is not ready is the machine.
    """
    return [
        f'Provider {entry["provider"]} required by beat "{beat["id"]}" is not '
        f"configured in this environment: put {entry['env_key']} in the skill's `.env`."
        for beat in beats
        for entry in missing_provider_keys(beat["resolved"])
    ]


def _cli_prefix():
    return f'python3 "{CLI}"'


def beat_commands(project, beat):
    """search/resolve/inspect/preview ready for this beat, with --shot, --intent and --narration.

    A beat without an API-searchable source (only instagram/tiktok/local) gets no `search`:
    in its place goes a `note` explaining that the path is `resolve --url/--file`.
    """
    project = shlex.quote(str(Path(project).expanduser().resolve()))
    prefix = f"{_cli_prefix()} "
    still = wants_a_still(beat)
    # A photo beat on YouTube returns video, always: the image source comes first,
    # and the search goes out with `--media image` so the archive does not answer only with video.
    provider = next((s for s in beat["allowed_sources"] if still and s in STILL_SOURCES), None) or next(
        (s for s in beat["allowed_sources"] if s in SEARCHABLE), None
    )
    query = search_query(beat)
    origin = "--file FILE" if beat["allowed_sources"] == ["local"] else "--url PUBLIC_URL"
    narration = f" --narration {shlex.quote(beat['narration'])}" if beat.get("narration") else ""
    commands = {}
    if provider:
        media = " --media image" if still and provider in STILL_SOURCES else ""
        commands["search"] = (
            prefix
            + f"search --project {project} --provider {provider} "
            + f"--query {shlex.quote(query)}{media} --intent {beat['intent']} --shot {beat['id']}"
        )
    # A stock library has no page to paste: suggesting `resolve --url` on a beat that
    # only accepts pexels/pixabay sends the person to look for a link that does not exist.
    if not stock_only(beat):
        commands["resolve"] = prefix + f"resolve --project {project} {origin} --shot {beat['id']}"
    # No --start/--end: the real range comes from what the person saw at the source, not from a
    # brief guess; `duration_hint_s` stays in `resolved` as a suggestion.
    # Analyzing comes before previewing: the source tells the duration and where the subject is.
    commands["inspect"] = (
        prefix
        + f"inspect --project {project} --candidate ID --query "
        + shlex.quote(beat.get("narration") or beat["target"])
    )
    commands["preview"] = prefix + f"preview --project {project} --candidate ID" + narration
    if not provider:
        # Instagram, TikTok and own material have no API search: they come in by URL/file.
        commands["note"] = (
            "X Search uses the retained OAuth: choose explicit from_date and to_date before running "
            "search --provider x with those --catalog-filter, as in docs/GUIDE.md. "
            "The brief does not invent dates. The original URL and the imported media stay in the resolve above."
            if "x" in beat["allowed_sources"]
            else "No source of this beat is searchable by API ("
            + ", ".join(beat["allowed_sources"])
            + "): find the URL in the browser and register it with the resolve above."
        )
    absent = missing_provider_keys(beat)
    if absent and provider_unavailable(beat):
        # An environment problem, not a brief one: it drops the `search` that would only error and
        # swaps the note for the one that says what actually unblocks the clip.
        commands.pop("search", None)
        commands["note"] = unavailable_phrase(absent)
    return commands


def beat_progress(beats, items):
    """Live candidates per beat: the link is `c["shot"] == beat.id`.

    A rejected one does not count as the beat's material. Counting it gave "5 beats covered, 0 without
    material" in a project where all candidates of that clip had been
    discarded — and the beat went on with nothing to show to whoever decides.
    """
    return {
        beat["id"]: [
            c["id"]
            for c in items
            if c.get("shot") == beat["id"] and (c.get("approval") or {}).get("status") != "rejected"
        ]
        for beat in beats
    }
