"""Graphics of a planned chapter: scenes with their exact time and facts, simple ones from a template.

Neighbouring graphics of one beat become one scene. Figures, quotes and sources travel from the
script's claims and the dossier by code, so no model retypes them. A scene that only needs one
number is filled from a template, unless the style pack wants every number designed; the rest waits for
`--author`, where a model writes it, or for `graphics-author`. Quoted words are not graphics, see
`chapter-quotes`. Approval stays with the person.
"""

import json
import re
import shutil
import time
import uuid
from argparse import Namespace
from contextlib import contextmanager, nullcontext
from pathlib import Path

from . import graphics, scene_footage
from .chapter_plan import PLAN, plan
from .chapter_script import chapter_beats, dossier_conclusions, publishers
from .codex_agent import in_parallel
from .ledger import Ledger, atomic_write
from .runtime import command_lock_wait, project_lock, record_warning

CARDS = Path(graphics.PACKAGE_ROOT) / "cards"
LONGEST_SCENE_S = 14.0
ANCHOR_WORDS = 6
FACT_CHARS = 1800
CONTEXT_CHARS = 6000
TURN_S = 0.2  # Longer than the step with which project_lock waits.
OWN_CODE = {
    "ref": "graphics-data/AuthorScene.jsx",
    "rendered_use": "permitted",
    "raw_redistribution": "permitted",
    "conditions": "Scene code made for this project.",
    "evidence": ["Written in this project"],
}
PURPOSE = (
    "On-screen graphic for this stretch of the narration of a documentary. Make it clear and memorable for the "
    "viewer; the visual idea, layout and motion are yours. Only use the facts attached here and the narration. "
    "On-screen text in the language of the narration ({language}), including the credits of the sources. "
    "What the viewer must understand: {why}"
)


def _number(place):
    """The ready-made card of a place, or None. Quoted words are never a card."""
    card = place.get("card") or {}
    return card if card.get("kind") == "number" else None


def scenes(places, cards=True):
    """Groups of places that make one scene: neighbours of one beat, together at most LONGEST_SCENE_S.

    Neighbours that are all ready-made `cards` stay apart, because then none of them needs an author.
    """
    groups, previous = [], None
    for place in places:
        if place["kind"] == "graphics":
            joins = (
                previous is not None
                and previous["kind"] == "graphics"
                and previous["beat"] == place["beat"]
                and sum(p["seconds"] for p in groups[-1]) + place["seconds"] <= LONGEST_SCENE_S
            )
            if joins:
                groups[-1].append(place)
            else:
                groups.append([place])
        previous = place
    return [part for g in groups for part in ([[p] for p in g] if cards and all(_number(p) for p in g) else [g])]


def _said(beat, group):
    """[(word, second from the scene start)] of the voiced words under a scene, or [] when the beat has no voice."""
    start = group[0]["start_s"]
    end = group[-1]["start_s"] + group[-1]["seconds"]
    words = [(w["text"], w["start_s"] - beat["start_s"]) for w in beat["words"]] if beat["words"] else []
    return [(text, max(0.0, at - start)) for text, at in words if start - 0.02 <= at < end - 0.02]


def anchors(said):
    """Short pieces of the narration with their second: they end at punctuation or after a few words."""
    out, piece = [], []
    for text, at in said:
        piece.append((text, at))
        if len(piece) >= ANCHOR_WORDS or text[-1:] in ",.;:?!":
            out.append((piece[0][1], " ".join(word for word, _at in piece)))
            piece = []
    if piece:
        out.append((piece[0][1], " ".join(word for word, _at in piece)))
    return out


def _script_claims(project):
    """{beat id: [claims]} from the approved beats file; the brief keeps only the links."""
    from .brief import load_brief

    source = (load_brief(project).get("source") or {}).get("beats_file")
    try:
        beats = json.loads(Path(source or "").read_text(encoding="utf-8"))["beats"]
    except (OSError, ValueError, KeyError):
        return {}
    return {beat["id"]: beat.get("claims") or [] for beat in beats}


def _plain(text):
    return re.sub(r"\s+", " ", re.sub(r"\[\[[^\]]*\]\]", "", text)).strip()


def facts(claims, conclusions, line):
    """A facts record with the claims behind these words, their wording in the dossier and its publishers."""
    from .visuals_export import _tokens

    spoken, values, sources = set(_tokens(line)), [], {}
    for number, claim in enumerate(claims, 1):
        words = _tokens(claim.get("quote"))
        if not words or len(spoken & set(words)) < len(set(words)) / 2:
            continue
        ids = []
        for ident in claim.get("conclusions") or []:
            if ident in conclusions:
                title, body = conclusions[ident]
                key = "source-" + re.sub(r"\W+", "-", ident)
                ids.append(key)
                sources[key] = {
                    "id": key,
                    "title": publishers(body)[:300] or title[:300],
                    "conditions": "Name the source in the on-screen credit.",
                    "rendered_use": "permitted",
                    "raw_redistribution": "permitted",
                    "kind": "data",
                }
                values.append(
                    {
                        "id": f"claim-{number}-{len(ids)}",
                        "value": claim["quote"],
                        "definition": _plain(f"{claim.get('degree') or ''}: {title}. {body}")[:FACT_CHARS],
                        "source_ids": [key],
                    }
                )
    return {
        "schema_version": 1,
        "required": False,
        "values": values,
        "sources": list(sources.values()),
        "conflicts": [],
    }


def _assign(ledger, group, beat, context, language):
    """Register one scene; returns its occurrence id and whether anything changed."""
    ident, line = group[0]["id"], " ".join(place["line"] for place in group)
    seconds = round(sum(place["seconds"] for place in group), 2)
    known = ((ledger.data.get("graphics") or {}).get("occurrences") or {}).get(ident)
    voiced, at = beat["start_s"] is not None, group[0]["start_s"]
    start = round((beat["start_s"] or 0) + at, 2)
    if (
        known
        and known["timing"]["basis"] == ("explicit" if voiced else "estimated")
        and known["narration"] == line
        and abs(known["timing"]["duration_s"] - seconds) < 0.05  # noqa: PLR2004 - rounding of the same stretch
        and (not voiced or abs(known["timing"]["start_s"] - start) < 0.05)  # noqa: PLR2004 - same rounding
    ):
        return ident, False
    pieces = anchors(_said(beat, group))
    # Seconds of anchors are on the same narration clock as the scene itself.
    marks = [f"{start + second:.2f}: {text}" for second, text in pieces] if voiced else [p["line"] for p in group]
    why = " ".join(place["why"].rstrip(".") + "." for place in group)
    numbers = [f"{card['big']} ({card['label']}; {card['source']})" for p in group if (card := _number(p))]
    if numbers:
        why += " The number to remember: " + "; ".join(numbers) + "."
    graphics.assign_command(
        ledger,
        Namespace(
            scene=ident,
            occurrence=ident,
            template="custom",
            replace_template=False,
            chapter=group[0]["chapter"] or "script",
            chapter_context=context[:CONTEXT_CHARS],
            purpose=PURPOSE.replace("{language}", language).replace("{why}", why),
            narration=line,
            timing="explicit" if voiced else "estimated",
            duration=None if voiced else seconds,
            start=start if voiced else None,
            end=round(start + seconds, 2) if voiced else None,
            anchor=marks,
        ),
    )
    return ident, True


def _fill_card(ledger, ident, place, beat):
    """Bind a template scene for one number."""
    from .graphics_author import _bind

    data = ledger.data["graphics"]
    occ, card = data["occurrences"][ident], place["card"]
    said = _said(beat, [place]) or [
        (word, place["seconds"] * n / len(place["line"].split())) for n, word in enumerate(place["line"].split())
    ]
    spoken = _find(card["big"], said)
    origin = occ["timing"]["start_s"] or 0
    at = origin + min(spoken[0][1], place["seconds"] - 0.1)
    payload = {
        "title": (card["label"] or place["why"])[:140],
        "caption": (card["source"] or card["label"] or place["why"])[:140],
        "data": {"label": card["label"], "source": card["source"][:140], "big": card["big"]},
        "beats": [{"id": "said", "fact_id": "said", "label": card["big"][:100], "at_s": round(at, 2)}],
    }
    folder = ledger.root / "graphics-data" / "cards" / f"{ident}-{uuid.uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    shutil.copyfile(CARDS / "number.jsx", folder / "AuthorScene.jsx")
    (folder / "content.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    occ.setdefault("work", {}).setdefault("checkpoints", [])
    occ["work"].setdefault("repairs", [])
    data["occurrences"][ident] = _bind(ledger.root, folder, occ, OWN_CODE, {})
    ledger.save("graphics-card")


def _find(big, said):
    """The spoken words that carry the number; the whole line when they are written differently."""
    from .visuals_export import _tokens

    wanted = _tokens(big)
    flat = [(token, n) for n, (text, _at) in enumerate(said) for token in _tokens(text)]
    for i in range(len(flat) - len(wanted) + 1):
        if [token for token, _n in flat[i : i + len(wanted)]] == wanted:
            return said[flat[i][1] : flat[i + len(wanted) - 1][1] + 1]
    return said


@contextmanager
def _scene_lock(project):
    """The project lock for one scene, then a pause: without it a long run never lets another command in."""
    try:
        with project_lock(project, timeout=command_lock_wait()):
            yield
    finally:
        time.sleep(TURN_S)


def _author(project, ident, model, repair):
    """One model writes the scene with the project free; it is locked while code checks, binds and renders.

    A repair continues the conversation of a saved scene and stays under the lock.
    """
    from .graphics_author import author_command, written_ahead

    clips = scene_footage.offered(Ledger(project, recover=False), plan(project)["places"], ident)
    args = Namespace(
        occurrence=ident,
        request=None,
        model=model,
        agent_command=None,
        timeout=540,
        repair=repair,
        material_use=json.dumps(OWN_CODE),
        clips=clips,
    )
    with nullcontext() if repair else written_ahead(project, args), _scene_lock(project):
        ledger = Ledger(project)
        author_command(ledger, args)
        graphics.render_command(ledger, Namespace(occurrence=ident, repair=repair))


def _failed_render(project, ident):
    data = Ledger(project, recover=False).data["graphics"]
    versions = [v for v in data["versions"].values() if v["occurrence_id"] == ident]
    return bool(versions) and versions[-1]["status"] == "failed"


def make_scene(project, ident, models):
    """Try each model in turn; a scene that failed to render is repaired once by the model that wrote it."""
    for model in models:
        for _turn in range(2):
            repair = _failed_render(project, ident)
            try:
                _author(project, ident, model, repair)
                return model
            except (ValueError, RuntimeError, OSError) as exc:
                record_warning("SCENE_FAILED", f"{ident} by {model}: {exc}")
                if not _failed_render(project, ident):
                    break
    return None


def look(ledger):
    """The manifest of the style in use. A project with footage has to name its editing frame rate before any scene."""
    revisions = (ledger.data.get("graphics") or {}).get("style_revisions")
    if ledger.data["items"] and not revisions:
        raise ValueError(
            "This project has no look and editing frame rate for graphics yet. Set them once: "
            "graphics-style --confirm-fps FPS, with --pack FOLDER for your own style."
        )
    return (revisions or [{}])[-1].get("manifest") or {}


def _prepare(project, args):
    """Assign every scene of the asked chapters and fill the simple ones.

    Returns their ids by kind: ready-made cards, scenes that need an author, and written scenes whose clips have been
    fetched since."""
    from .brief import load_brief

    beats = {beat["id"]: beat for beat in chapter_beats(project)}
    language = (load_brief(project).get("source") or {}).get("language") or "its own language"
    conclusions, claims = dossier_conclusions(project), _script_claims(project)
    context = {}
    for beat in beats.values():
        context[beat["chapter"]] = (context.get(beat["chapter"], "") + " " + beat["text"]).strip()
    cards, custom = [], []
    with project_lock(project, timeout=command_lock_wait()):
        ledger, data = Ledger(project), plan(project)
        ready_made = look(ledger).get("numbers") != "scene"
        wanted = [p for p in data["places"] if not args.chapter or p["chapter"] in args.chapter]
        for group in scenes(wanted, ready_made):
            beat = beats.get(group[0]["beat"])
            if beat is None:
                record_warning("BEAT_MISSING", f"{group[0]['id']}: its beat is no longer in BRIEF.md.")
                continue
            ident, changed = _assign(ledger, group, beat, context[beat["chapter"]], language)
            card = _number(group[0]) if ready_made and len(group) == 1 else None
            # What a stopped run left out is added now, so look at the scene and not only at the change.
            occ = ledger.data["graphics"]["occurrences"][ident]
            if changed or "facts" not in occ:
                record = facts(claims.get(beat["id"]) or [], conclusions, " ".join(p["line"] for p in group))
                if record["values"]:
                    path = ledger.root / "graphics-data" / "facts" / f"{ident}.json"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
                    graphics.facts_command(ledger, Namespace(occurrence=ident, file=str(path)))
            if card and (changed or "scene_content" not in occ):
                _fill_card(ledger, ident, group[0], beat)
            offset = 0.0
            for place in group:
                place.update(graphic=ident, graphic_from_s=round(offset, 2))
                offset += place["seconds"]
            (cards if card else custom).append(ident)
        renewed = [ident for ident in custom if scene_footage.renewed(ledger, ident)]
        atomic_write(ledger.root / "chapter" / PLAN, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    return cards, custom, renewed


def _waiting(project, idents):
    """Scenes without a finished picture of their present assignment."""
    data = Ledger(project, recover=False).data["graphics"]
    out = []
    for ident in idents:
        occ = data["occurrences"][ident]
        version = data["versions"].get(occ.get("current_version")) or {}
        if version.get("status") != "complete" or graphics._assignment_changed(version.get("assignment"), occ):
            out.append(ident)
    return out


def graphics_command(args):
    """Assign the planned graphics, render the simple ones and author as many of the others as asked."""
    from .rendering import render

    project = args.project
    cards, custom, renewed = _prepare(project, args)
    if not cards and not custom:
        raise ValueError("The plan has no graphics for this: run chapter-plan first.")
    drawn, authored, failed = [], {}, []
    for ident in _waiting(project, [*cards, *renewed]):
        try:
            with _scene_lock(project):
                graphics.render_command(Ledger(project), Namespace(occurrence=ident, repair=False))
            drawn.append(ident)
        except (ValueError, RuntimeError, OSError) as exc:
            record_warning("SCENE_FAILED", f"{ident}: {exc}")
            failed.append(ident)
    unwritten = [ident for ident in custom if ident not in renewed]
    models, chosen = [args.model, args.fallback], _waiting(project, unwritten)[: args.author]
    for ident, model in in_parallel(lambda ident: make_scene(project, ident, models), chosen, args.workers):
        if model:
            authored[ident] = model
        else:
            failed.append(ident)
    waiting = [ident for ident in _waiting(project, custom) if ident not in failed]
    with project_lock(project, timeout=command_lock_wait()):
        page = render(Ledger(project))
    line = (
        f"{len(cards) + len(custom)} scene(s): {len(cards)} from templates, {len(custom)} need an author "
        f"({len(authored)} made now, {len(waiting)} waiting); {len(drawn)} rendered without one, {len(failed)} failed."
    )
    return {
        "summary": {"line": line, "next": "Run again with --author N to have a model write N of the waiting scenes."},
        "review": page,
        "authored": authored,
        "waiting": waiting,
        "failed": failed,
    }
