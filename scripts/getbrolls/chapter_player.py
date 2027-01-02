"""Chapter player for the Storyboard: the voice and the planned pictures, played in order.

Each place of the picture plan shows its line, up to three checked fragments and the choice
between them. A choice is an ordinary approval plus the primary mark, saved like the others.
"""

import json

from .chapter_fragments import belongs
from .chapter_plan import plan, screen_times

SHELL = """<section class="chapter-player" data-chapter-player aria-label="Chapter player" tabindex="-1">
<h2>Chapter player</h2>
<div class="player-bar"><select data-player-chapter aria-label="Chapter"></select>
<button type="button" data-player-back>Previous</button><button type="button" data-player-play>Play</button>
<button type="button" data-player-forward>Next</button><button type="button" data-player-open>Next without a choice</button>
<span class="player-clock" data-player-clock></span></div>
<div class="player-body"><div><div class="player-stage" data-player-stage><video muted playsinline preload="auto"></video><video muted playsinline preload="auto" hidden></video>
<div class="player-card" data-player-card><strong></strong><span></span></div></div>
<div class="player-strip" data-player-strip></div>
<p class="player-line" data-player-line></p><p class="player-grade" data-player-grade></p><p class="player-why" data-player-why></p></div>
<div class="player-options" data-player-options></div></div><p class="sub" data-player-summary></p><audio data-player-voice preload="auto"></audio>
<script type="application/json" id="chapter-player-data">{data}</script></section>"""


def _option(c, index, place, videos):
    from .rendering import safe_preview_url

    video = videos.get(c.get("source_id")) or {}
    output, check = c.get("output") or {}, c.get("check") or {}
    segment = c["segment"]
    seconds = segment["end_s"] - segment["start_s"]
    return {
        "index": index,
        "title": c.get("title") or c["id"],
        "src": safe_preview_url(output.get("path") if output.get("verified") else (c.get("draft") or {}).get("path")),
        "poster": safe_preview_url(c["preview"].get("poster_path")),
        "seconds": seconds,
        "short": seconds < place["seconds"] - 0.5,
        "note": check.get("note") or "",
        "fits": check.get("fits"),
        "text_over": bool(check.get("text_over")),
        "filmed": check.get("filmed", True),
        "source": video.get("source"),
        "free": bool(video.get("free")),
        "height": video.get("height"),
    }


def _graphic(ledger, place):
    """(address of the finished scene or None, whether it has its own sound)."""
    from .rendering import safe_preview_url

    graphics = ledger.data.get("graphics") or {}
    occurrence = (graphics.get("occurrences") or {}).get(place.get("graphic")) or {}
    version = (graphics.get("versions") or {}).get(occurrence.get("current_version")) or {}
    if version.get("status") != "complete":
        return None, False
    return safe_preview_url((version.get("artifact") or {}).get("path")), bool(version["props"].get("sound_cues"))


def chapter_player(ledger, voice, index_of):
    """HTML of the player, or an empty string when no chapter has a picture plan."""
    from .chapter_catalog import catalogue

    project = ledger.root.parent
    places = plan(project)["places"]
    if not places:
        return ""
    videos, by_place = catalogue(project)["videos"], {}
    for c in ledger.data["items"]:
        if c.get("place") and c["state"] != "rejected" and c["id"] in index_of:
            by_place.setdefault(c["place"], []).append(c)
    rows = []
    for place, (start, seconds) in zip(places, screen_times(places), strict=True):
        graphic, sound = _graphic(ledger, place)
        options = [c for c in by_place.get(place["id"], []) if belongs(c, place)]
        options.sort(key=lambda c: c.get("place_rank") or 0)
        rows.append(
            {
                **{key: place[key] for key in ("id", "beat", "chapter", "kind", "line", "why")},
                **{key: place[key] for key in ("grade", "shows", "purpose", "missing")},
                "start": start,
                "seconds": seconds,
                "audio": (voice.get(place["beat"]) or {}).get("audio"),
                "options": [_option(c, index_of[c["id"]], place, videos) for c in options],
                "graphic": graphic,
                "graphic_sound": sound,
                "graphic_from": place.get("graphic_from_s") or 0,
            }
        )
    data = json.dumps(rows, ensure_ascii=False)
    return SHELL.replace("{data}", data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
