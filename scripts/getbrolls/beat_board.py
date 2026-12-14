"""Storyboard laid out by script beats.

Each BRIEF beat, in script order, shows its voice window and text, a voice player,
up to three clips the agent proposed, the beat's graphics and AI still, and folds
everything else (more candidates, the agent's search log). Clicking a clip card opens
the shared clip viewer; decisions still go through the review panel.
"""

import hashlib
import html
import shutil

PICKS_SHOWN = 3
VOICE_DIR = "previews/voice"


def _esc(value):
    return html.escape(str(value or ""), quote=True)


def _clock(seconds):
    whole = int(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def beat_for_window(windows, start_s, ids):
    """The beat whose voice window holds `start_s` (graphics and AI start inside their beat)."""
    for beat_id in ids:
        window = windows.get(beat_id)
        if window and window[0] - 0.5 <= start_s < window[1]:
            return beat_id
    return None


def _brief_beats(project):
    from .brief import load_brief

    try:
        brief = load_brief(project)
    except (ValueError, OSError):
        return []
    beats = brief.get("beats") if isinstance(brief, dict) else None
    return [b for b in beats or [] if isinstance(b, dict) and isinstance(b.get("id"), str)]


def _voice(project, root):
    """Beat id → voice row, with the take copied under previews/voice/ so the local server can play it."""
    from .voice_timing import beat_timings

    try:
        path, rows = beat_timings(project)
    except (ValueError, OSError):
        return {}
    episode = path.parent.parent
    out = {}
    for row in rows:
        out[row["id"]] = row
        take = row.get("take")
        if row["status"] == "voiced" and isinstance(take, str):
            source = (episode / take).resolve()
            if source.is_file() and episode.resolve() in source.parents and source.suffix.lower() == ".wav":
                digest = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
                rel = f"{VOICE_DIR}/{row['id']}-{digest}.wav"
                target = root / rel
                if not target.is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                out[row["id"]] = {**row, "audio": rel}
    return out


def _suitable_order(ledger):
    """Candidate ids the agent confirmed as suitable, in its order, per beat."""
    from .fragment_search import progress

    try:
        rows = progress(ledger.data, project=ledger.root.parent)
    except (ValueError, OSError, KeyError):
        return {}, {}
    order, logs = {}, {}
    for row in rows:
        ids = [
            identity.get("candidate")
            for option in row.get("suitable_options") or []
            for identity in option.get("identities") or []
        ]
        order[row["fragment"]] = [cid for cid in ids if isinstance(cid, str)]
        logs[row["fragment"]] = row
    return order, logs


def _card(index, c, primary):
    from .rendering import safe_preview_url, segment_label, source_domain

    poster = safe_preview_url(c["preview"].get("poster_path"))
    gif = safe_preview_url(c["preview"].get("gif_path"))
    title = _esc(c["title"])
    if poster:
        animated = f' data-still="{_esc(poster)}" data-animated-thumb="{_esc(gif)}"' if gif else ""
        thumb = f'<img loading="lazy" src="{_esc(poster)}"{animated} alt="{title}">'
    else:
        link = c.get("source_url")
        domain = (source_domain(link) if link else "") or c.get("provider") or "source"
        thumb = f'<span class="no-preview">No preview · {_esc(domain)}</span>'
    tag = '<span class="primary-tag">Primary</span>' if primary else ""
    return (
        f'<button class="shot beat-pick" data-index="{index}" aria-current="false">'
        f'<div class="thumbs">{thumb}{tag}</div><h4>{title}</h4>'
        f'<div class="time">{_esc(segment_label(c))}</div></button>'
    )


def _row(index, c):
    from .rendering import source_domain

    link = c.get("source_url")
    domain = _esc((source_domain(link) if link else "") or c.get("provider"))
    opener = f'<button type="button" class="more-row" data-index="{index}">Open</button>' if index is not None else ""
    source = f'<a href="{_esc(link)}" target="_blank" rel="noopener noreferrer">{domain}</a>' if link else domain
    return f"<li><span>{_esc(c['title'])}</span> {source} {opener}</li>"


def _graphics(ledger, windows, ids):
    graphics = ledger.data.get("graphics")
    if not isinstance(graphics, dict):
        return {}
    versions = graphics.get("versions")
    if not isinstance(versions, dict):
        versions = {}
    out = {}
    for occ in (graphics.get("occurrences") or {}).values():
        if not isinstance(occ, dict):
            continue
        occ_id = occ.get("occurrence_id")
        timing = occ.get("timing") or {}
        beat = None
        if timing.get("basis") == "explicit" and isinstance(timing.get("start_s"), (int, float)):
            beat = beat_for_window(windows, timing["start_s"], ids)
        beat = beat or next((b for b in ids if isinstance(occ_id, str) and occ_id.startswith(b)), None)
        if not beat:
            continue
        version = versions.get(occ.get("current_version")) or {}
        artifact = version.get("artifact") if version.get("status") == "complete" else None
        out.setdefault(beat, []).append((occ_id, (artifact or {}).get("path"), occ))
    return out


def _ai(ledger):
    ai = ledger.data.get("ai")
    versions = ai.get("versions") if isinstance(ai, dict) else None
    out = {}
    for version in (versions or {}).values():
        if isinstance(version, dict) and version.get("kind") == "image" and isinstance(version.get("path"), str):
            out[version.get("beat")] = version
    return out


def _graphics_block(entries):
    from .rendering import safe_preview_url

    parts = []
    for occ_id, path, occ in entries:
        preview = safe_preview_url(path)
        media = (
            f'<video muted playsinline loop preload="metadata" data-hover-play src="{_esc(preview)}#t=2"></video>'
            if preview
            else '<p class="no-preview">Preview pending</p>'
        )
        title = (
            (occ.get("scene_content") or {}).get("title")
            or (occ.get("timeline") or {}).get("title")
            or (occ.get("props") or {}).get("label")
            or occ_id
        )
        parts.append(
            f'<figure class="beat-graphic">{media}<figcaption><span title="{_esc(title)}">{_esc(title)}</span>'
            f'<button type="button" data-graphics-open="{_esc(occ_id)}">Review</button></figcaption></figure>'
        )
    return "".join(parts)


def _ai_block(version):
    from .rendering import safe_preview_url

    path = safe_preview_url(version.get("path"))
    if not path:
        return ""
    return (
        f'<figure class="beat-ai"><img loading="lazy" src="{_esc(path)}" alt="AI still">'
        '<figcaption><span>AI still</span><button type="button" data-ai-open>Review</button></figcaption></figure>'
    )


def beat_board(ledger, index_of):
    """(board_html, unassigned_html) or None when the project has no BRIEF beats.

    `index_of` maps candidate id → the shot template index the clip viewer opens.
    """
    project = ledger.root.parent
    beats = _brief_beats(project)
    if not beats:
        return None
    from .rendering import _fragment_article

    ids = tuple(b["id"] for b in beats)
    voice = _voice(project, ledger.root)
    windows = {k: (v["start_s"], v["end_s"]) for k, v in voice.items() if v.get("status") == "voiced"}
    suitable, search_logs = _suitable_order(ledger)
    graphics = _graphics(ledger, windows, ids)
    ai = _ai(ledger)
    by_beat = {}
    for c in ledger.data["items"]:
        by_beat.setdefault(c.get("shot"), []).append(c)

    parts = ['<section class="beat-board" aria-label="Storyboard by beat"><h2>Beats</h2>']
    for number, beat in enumerate(beats, start=1):
        beat_id = beat["id"]
        clips = by_beat.get(beat_id, [])
        rank = {cid: n for n, cid in enumerate(suitable.get(beat_id, []))}
        proposed = sorted(
            (c for c in clips if c.get("state") != "candidate" and c["id"] in index_of),
            key=lambda c: (rank.get(c["id"], len(rank)), c.get("state") == "rejected"),
        )
        # A raw hit of a video already proposed for this beat is the same video again.
        proposed_sources = {(c.get("provider"), c.get("source_id")) for c in proposed}
        rest = proposed[PICKS_SHOWN:] + [
            c for c in clips if c not in proposed and (c.get("provider"), c.get("source_id")) not in proposed_sources
        ]
        row = voice.get(beat_id) or {}
        if row.get("status") == "voiced":
            when = f'<span class="beat-time">{_clock(row["start_s"])}–{_clock(row["end_s"])}</span>'
            audio = f'<audio controls preload="none" src="{_esc(row["audio"])}"></audio>' if row.get("audio") else ""
        else:
            when = '<span class="beat-time pending">Not voiced yet</span>' if voice else ""
            audio = ""
        flag = (
            '<p class="beat-flag">Voiceover flagged this take: '
            + _esc("; ".join(row.get("flag_reasons") or []) or "listen before relying on it")
            + "</p>"
            if row.get("flagged")
            else ""
        )
        route = _esc(beat.get("route") or "pending")
        parts.append(
            f'<article class="beat-row" data-beat="{_esc(beat_id)}" id="beat-{_esc(beat_id)}">'
            f'<header class="beat-head"><span class="beat-number">{number:02d}</span>{when}'
            f'<span class="beat-route">{route}</span><code class="beat-id">{_esc(beat_id)}</code></header>'
            f'<div class="beat-body"><div class="beat-text"><p>{_esc(beat.get("narration"))}</p>{audio}{flag}</div>'
            '<div class="beat-visuals">'
        )
        cards = "".join(
            _card(index_of[c["id"]], c, bool((c.get("review") or {}).get("primary"))) for c in proposed[:PICKS_SHOWN]
        )
        tiles = cards + _graphics_block(graphics.get(beat_id, [])) + (_ai_block(ai[beat_id]) if beat_id in ai else "")
        parts.append(
            f'<div class="beat-picks">{tiles}</div>'
            if tiles
            else '<p class="beat-empty">Nothing proposed for this beat yet.</p>'
        )
        parts.append("</div></div>")
        if rest:
            items = "".join(_row(index_of.get(c["id"]), c) for c in rest)
            parts.append(
                f'<details class="beat-more"><summary>Show {len(rest)} more</summary><ul>{items}</ul></details>'
            )
        if beat_id in search_logs:
            parts.append(
                '<details class="beat-log"><summary>Details: agent search log</summary>'
                "<p>Visual confirmation is not human approval and does not grant usage rights.</p>"
                + "".join(_fragment_article(search_logs[beat_id]))
                + "</details>"
            )
        parts.append("</article>")
    parts.append("</section><!-- /beat-board -->")

    loose = [c for c in ledger.data["items"] if c.get("shot") not in ids]
    unassigned = ""
    if loose:
        items = "".join(_row(index_of.get(c["id"]), c) for c in loose)
        unassigned = (
            f'<details class="beat-unassigned"><summary>Not tied to a beat ({len(loose)})</summary>'
            f"<ul>{items}</ul></details>"
        )
    return "".join(parts), unassigned
