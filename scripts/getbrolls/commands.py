"""Existing workflow command handlers; CLI parsing and reporting live separately."""

import contextlib
import json
import logging
import os
import re
import shutil
import sys
import time
from pathlib import Path

from . import __version__, logs
from .config import CAP_EPSILON
from .guidance import blocked_beats_question, next_action
from .ledger import Ledger, digest
from .media import cut, probe, run
from .models import approve, candidate, empty_output, id_stem, now, require_fetch, set_segment, signature
from .presets import PERMIT_PRESETS
from .queue import execute as queue_execute
from .queue import hint as queue_hint
from .queue import summary_line as queue_summary_line
from .rendering import render
from .runtime import record_warning

_log = logs.get("commands")

# Real root of the skill/plugin: the suggested command cannot depend on the current folder.
SKILL_ROOT = Path(__file__).resolve().parents[2]
INSTALLER = f'bash "{SKILL_ROOT / "scripts" / "install.sh"}" (or "{SKILL_ROOT / "scripts" / "install.ps1"}" on Windows)'
SYSTEM_TOOLS = "install it with the system package manager; see docs/GUIDE.md#installation"

# Required executable → (command that fixes it, real impact of its absence).
REQUIRED_EXECUTABLES = {
    "ffmpeg": (SYSTEM_TOOLS, "Preview, cutting and verification are unavailable"),
    "ffprobe": (SYSTEM_TOOLS, "Preview, cutting and verification are unavailable"),
    "curl": (SYSTEM_TOOLS, "Downloading Instagram CDN pairs is unavailable"),
    "node": (SYSTEM_TOOLS, "Playwright CLI and the yt-dlp EJS runtime are unavailable"),
    "npx": (SYSTEM_TOOLS, "Installing and running the Playwright CLI is unavailable"),
    "yt-dlp": (INSTALLER, "YouTube and TikTok are unavailable without it"),
    "playwright-cli": (
        INSTALLER,
        "Playwright CLI missing; browser capture depends on the agent's tools and authorized session",
    ),
}

# Expected to be missing in some environments: it does not block the main flow.
OPTIONAL_EXECUTABLES = {
    "deno": "Alternative to Node for the EJS runtime only",
    "bash": "Only the optional YouTube helpers; the CLI does not depend on it",
}

OPTIONAL_KEYS = {
    "PEXELS_API_KEY": "Pexels search disabled; set the key in the environment or in .env",
    "PIXABAY_API_KEY": "Pixabay search disabled; set the key in the environment or in .env",
    "INWORLD_API_KEY": (
        "Narration analysis disabled; set the already formatted Inworld STT Basic value to use narration-analyze"
    ),
}


# Every executable the doctor probes: required plus optional, without duplicates.
PROBED_EXECUTABLES = tuple(sorted(set(REQUIRED_EXECUTABLES) | set(OPTIONAL_EXECUTABLES)))


def doctor_overrides():
    """Valid pins and invalid pins: one broken pin does not bring down the diagnosis."""
    from getbrolls.config import PATH_KEYS, pin_override

    active = {}
    problems = []
    for key in PATH_KEYS:
        try:
            value = pin_override(key)
        except ValueError as exc:
            problems.append({"item": key, "fix": INSTALLER, "note": str(exc)})
            continue
        if value:
            active[key] = str(value)
    return active, problems


def doctor_resolved(overrides):
    """Absolute executable actually used per tool, or None when absent."""
    from getbrolls.config import TOOL_PATH_KEYS

    resolved = {}
    for name in PROBED_EXECUTABLES:
        found = overrides.get(TOOL_PATH_KEYS.get(name) or "") or shutil.which(name)
        if not found and name == "yt-dlp":
            from .social import local_ytdlp

            try:
                found = local_ytdlp()
            except ValueError:
                found = None
        if not found and name == "playwright-cli":
            found = _local_playwright()
        resolved[name] = str(Path(found).resolve()) if found else None
    return resolved


def doctor_summary(executables, pins=()):
    """Human verdict of the doctor: what works, what is missing and what is optional."""
    ok = sorted(name for name, present in executables.items() if present)
    missing = [
        {"item": name, "fix": REQUIRED_EXECUTABLES[name][0], "note": REQUIRED_EXECUTABLES[name][1]}
        for name in sorted(REQUIRED_EXECUTABLES)
        if not executables.get(name)
    ]
    missing += list(pins)
    optional = [
        {"item": name, "note": note} for name, note in sorted(OPTIONAL_EXECUTABLES.items()) if not executables.get(name)
    ]
    optional += [{"item": key, "note": note} for key, note in sorted(OPTIONAL_KEYS.items()) if not os.environ.get(key)]
    return {"ok": ok, "missing": missing, "optional": optional}


def doctor_contact_sheet(ffmpeg_present):
    """Whether the contact sheet can be numbered by ffmpeg (drawtext + TrueType font)."""
    from .media import drawtext_available, find_font

    status = {"drawtext": False, "font": None, "labels": False}
    optional = []
    if not ffmpeg_present:
        return {"status": status, "optional": optional}
    status["drawtext"] = drawtext_available()
    try:
        status["font"] = find_font()
    except ValueError as exc:
        optional.append({"item": "GB_FONT_FILE", "note": str(exc)})
    status["labels"] = bool(status["drawtext"] and status["font"])
    if not status["drawtext"]:
        optional.append(
            {
                "item": "drawtext",
                "note": (
                    "FFmpeg without the drawtext filter (libfreetype): the contact sheet has no number "
                    "or timecode in its cells; the Storyboard prints the time captions. "
                    "Reinstall FFmpeg with freetype (Homebrew: brew reinstall ffmpeg; "
                    "Windows: build gyan.dev/BtbN; Ubuntu: apt install ffmpeg)."
                ),
            }
        )
    elif not status["font"]:
        optional.append(
            {
                "item": "font",
                "note": (
                    "No TrueType font found to label the contact sheet; install "
                    "DejaVu/Liberation/Arial or set GB_FONT_FILE."
                ),
            }
        )
    return {"status": status, "optional": optional}


# Flow stages, in the order collection → review → delivery, with singular and plural.
STATUS_STAGES = (
    ("candidates", "candidate found", "candidates found"),
    ("previews", "preview generated", "previews generated"),
    ("pending", "pending decision", "pending decisions"),
    ("approved", "approved decision", "approved decisions"),
    ("rejected", "rejected decision", "rejected decisions"),
    ("permitted", "item with permit recorded", "items with permit recorded"),
    ("delivered", "item delivered", "items delivered"),
    ("verified", "item verified", "items verified"),
)

PREVIEW_ARTIFACTS = ("gif_path", "contact_sheet_path", "poster_path")

# Word ceiling a search takes to the source. Above it the query is a sentence, and
# video APIs match by word: the whole sentence comes back empty without saying why.
SEARCH_QUERY_TOKENS = 6

# How many titles the spoken search summary shows before saying "+N in the list".
SEARCH_SUMMARY_PREVIEW_TITLES = 3

# `--shot` in `search` and in `resolve` mean the same: the beat becomes the id suffix.
SHOT_RE = r"[A-Za-z0-9_-]{1,80}"

# Storyboard published with no preview at all: the page comes up, but there is nothing to decide.
EMPTY_STORYBOARD = (
    "Empty Storyboard: no previews. The page comes up, but there is nothing to decide — "
    "generate the previews with `preview` before sending the address to anyone."
)

# Commands that only consult the project: `inspect` writes at most `media.duration_s`
# and `references` writes nothing — neither changes format or approval.
READ_ONLY_CONSULTS = ("references", "inspect")
# One-word names that identify nobody. "teste" is left out on purpose:
# the evals sign as "Ana Teste", which is first name + surname and passes the two-word
# rule. The list only bites when the word comes alone.
GENERIC_NAMES = (
    "usuário",
    "usuario",
    "eu",
    "user",
    "cliente",
    "me",
    "admin",
    "você",
    "voce",
    "pessoa",
    "responsável",
    "responsavel",
)


def _check_declared_by(name):
    """Whoever signs the declaration must be identifiable: first name and surname.

    Two refusals, with different messages because the fix is different: a
    generic word ("eu", "cliente") asks for the person's name; a single word, even
    if it is a real name, asks for the surname. "teste" still counts — the
    evals sign "Ana Teste", which already meets the two-word rule.
    """
    if not name:
        raise ValueError("Give in --declared-by the real name of whoever takes responsibility.")
    parts = [part for part in name.split() if part.strip(".")]
    if len(parts) == 1 and parts[0].lower() in GENERIC_NAMES:
        raise ValueError(
            f"--declared-by refuses {parts[0]!r}: that identifies nobody. "
            "Write the first name and surname of whoever takes responsibility."
        )
    if len(parts) < 2:  # noqa: PLR2004 - first name + surname, the minimum the message below asks for
        raise ValueError(
            "--declared-by needs at least two words (first name and surname, or "
            f"first name and initial). {name!r} has only one: whoever signs must be "
            "identifiable later."
        )


def _count(value, singular, plural):
    return f"{value} {singular if value == 1 else plural}"


def _identifier(result):
    return result.get("id") or "candidato"


def _rejection_note(result):
    """Ending of the `reject` line: the stated reason, and "review invalidated" only when there was one.

    A freshly searched item never went through any review. Saying its review
    was invalidated invented a step that never existed and alarmed whoever only discarded
    a bad candidate.
    """
    reason = (result.get("rejection") or {}).get("reason") or result.get("reason")
    tail = f": {reason}" if reason else ""
    # `review` disappears from the candidate on rejection, so whoever knows whether there was one is the
    # result itself: `invalidated` comes from batches, `review` from the single-item route.
    had_review = bool(result.get("invalidated_review") or (result.get("rejection") or {}).get("invalidated_review"))
    return (tail + "; review invalidated." if had_review else tail + ".") if (tail or had_review) else "."


def _note(result):
    """Provider note, when there is one, appended to the end of the human line."""
    note = result.get("note")
    return f" {note}" if note else ""


def _status_line(result):
    counts = result.get("counts") or {}
    stages = ", ".join(_count(counts.get(key, 0), singular, plural) for key, singular, plural in STATUS_STAGES)
    return f"Project summary: {stages}."


def _screen_text_note(screen):
    """Say which language the template text was rendered in, when it is not plain English."""
    if not isinstance(screen, dict):
        return ""
    if screen.get("language") not in (None, "en"):
        return " On-screen template text: " + str(screen["language"]) + "."
    if screen.get("requested"):
        return (
            " On-screen template text stays English: BRIEF.md language "
            + str(screen["requested"])
            + " has no template text yet."
        )
    return ""


# One line per flow command: verb + object + result, always in English.
FLOW_SUMMARIES = {
    "search": lambda r: (
        f"Searched candidates: "
        f"{_count(len(r.get('items') or []), 'registered', 'registered')}, "
        f"{_count(r.get('excluded_by_rules') or 0, 'excluded by the rules', 'excluded by the rules')}, "
        f"{_count(len(r.get('errors') or []), 'source with an error', 'sources with an error')}."
        f"{_note(r)}"
        f"{'; ' + str(len(r.get('errors') or [])) + ' source(s) failed' if r.get('errors') else ''}"
    ),
    "resolve": lambda r: f"Registered candidate {_identifier(r)}: state {r.get('state')}.",
    "preview": lambda r: (
        (
            f"Generated a static reference only for {_identifier(r)}: "
            if (r.get("preview") or {}).get("poster_path")
            else f"Recorded a reference for {_identifier(r)} without an image file; "
            "the Storyboard shows the source's embed: "
        )
        + f"state {r.get('state')}, approval {(r.get('approval') or {}).get('status')}."
        if r.get("state") == "reference_only"
        else f"Generated the preview for {_identifier(r)}: "
        f"state {r.get('state')}, approval {(r.get('approval') or {}).get('status')}."
    ),
    "approve": lambda r: (
        f"Recorded the human approval by {r.get('by')} via {r.get('channel')} for "
        f"{_count(len(r['approved']), 'item', 'items')}; "
        f"{_count(len(r.get('skipped') or []), 'item skipped', 'items skipped')}."
        if isinstance(r.get("approved"), list)
        else f"Recorded the human approval of {_identifier(r)}: "
        f"state {r.get('state')}, by {(r.get('approval') or {}).get('by')}."
    ),
    "reject": lambda r: (
        f"Rejected {_count(len(r['rejected']), 'item', 'items')}: " + ", ".join(r["rejected"]) + _rejection_note(r)
        if isinstance(r.get("rejected"), list)
        else f"Rejected {_identifier(r)}: state {r.get('state')}" + _rejection_note(r)
    ),
    "review": lambda r: f"Generated the Storyboard at {r.get('review')}.",
    "import-review": lambda r: f"Imported {_count(r.get('imported') or 0, 'decision', 'decisions')} by {r.get('by')}.",
    "permit": lambda r: (
        f"Recorded the usage conditions of {_identifier(r)}: rights {(r.get('rights') or {}).get('status')}."
    ),
    "fetch": lambda r: f"Collected the final cut of {_identifier(r)} at {(r.get('output') or {}).get('path')}.",
    "verify": lambda r: (
        f"Verified "
        f"{_count(r.get('count') or 0, 'collected file', 'collected files')}: "
        f"{'intact and decodable' if (r.get('count') or 0) == 1 else 'intact and decodable'}."
    ),
    "status": _status_line,
    "queue": queue_summary_line,
    "graphics-style": lambda r: (
        f"Recorded documentary style revision {r.get('current_style_revision')} as a proposed draft, not approved."
    ),
    "graphics-assign": lambda r: (
        "Registered graphics occurrence "
        + str((r.get("occurrence") or {}).get("occurrence_id"))
        + " ("
        + str((r.get("occurrence") or {}).get("scene_id"))
        + "); a completed render is not human approval."
    ),
    "graphics-render": lambda r: (
        "Rendered graphics version "
        + str((r.get("version") or {}).get("id"))
        + " for review at "
        + str(r.get("review"))
        + ". Not approved."
        + _screen_text_note(r.get("screen_text"))
    ),
    "graphics-approve": lambda r: (
        "Recorded human approval of graphics "
        + str(r.get("occurrence"))
        + " "
        + str(r.get("version"))
        + ". Render is not delivery."
    ),
    "graphics-select": lambda r: (
        "Selected graphics "
        + str(r.get("occurrence"))
        + " version "
        + str(r.get("version"))
        + " without rewriting frozen files."
    ),
    "graphics-request-complete": lambda r: (
        "Recorded processing of graphics request "
        + str((r.get("request") or {}).get("id"))
        + " with version "
        + str(r.get("version"))
        + "."
    ),
    "graphics-reference-apply": lambda _r: "Saved inspected media reference context; no render was started.",
    "graphics-reference-inspect": lambda _r: "Saved temporal inspection evidence; no render was started.",
    "graphics-facts": lambda r: (
        "Saved displayed-fact evidence for graphics "
        + str((r.get("occurrence") or {}).get("occurrence_id") or r.get("occurrence"))
        + ". Original narration is unchanged."
    ),
    "graphics-fact-resolve": lambda r: (
        "Recorded editorial fact decision "
        + str(r.get("decision"))
        + " for conflict "
        + str(r.get("conflict"))
        + " on "
        + str(r.get("occurrence"))
        + ". Original narration is unchanged."
    ),
    "graphics-audio": lambda r: (
        "Saved sound cues for graphics "
        + str((r.get("occurrence") or {}).get("occurrence_id") or r.get("occurrence"))
        + ". Voice-over stays out of the delivered clip."
    ),
    "graphics-sound-import": lambda r: (
        "Registered project sound "
        + str(r.get("asset") or (r.get("sound") or {}).get("id"))
        + " ("
        + str(r.get("sfx") or (r.get("sound") or {}).get("sfx"))
        + ") without treating viewing as a download."
    ),
    "narration-analyze": lambda r: (
        "Prepared one deliberate narration retry; inspect its scope and confirm separately. No provider request sent."
        if r.get("state") == "awaiting_retry_confirmation"
        else "Reused intact narration analysis " + str(r.get("analysis_id")) + " without a provider call."
        if r.get("reused")
        else "Narration analysis "
        + str(r.get("analysis_id"))
        + " is "
        + str(r.get("state"))
        + " (submit "
        + str(r.get("submit_outcome"))
        + ")."
    ),
    "narration-resume": lambda r: (
        "Reused intact narration analysis " + str(r.get("analysis_id")) + " without a provider call."
        if r.get("reused")
        else "Narration analysis " + str(r.get("analysis_id")) + " is " + str(r.get("state")) + "."
    ),
    "graphics-background": lambda r: (
        "Saved background for graphics "
        + str((r.get("occurrence") or {}).get("occurrence_id") or r.get("occurrence"))
        + ". Preview access is not final use."
    ),
    "narration-match": lambda r: (
        "Matched graphics passages to narration analysis "
        + str(r.get("analysis_id"))
        + " without retranscribing. Unresolved matches are not scene timing."
    ),
    "graphics-timing-resolve": lambda r: (
        "Recorded explicit timing correction for graphics "
        + str(r.get("occurrence"))
        + ". Earlier versions were not rewritten."
    ),
}


def with_summary(command, result):
    """Adds the human line to the command's JSON without touching the existing keys."""
    formatter = FLOW_SUMMARIES.get(command)
    if formatter is None or not isinstance(result, dict) or "summary" in result:
        return result
    line = formatter(result)
    # `summary` is always an object with `line`. Some commands returned the bare sentence
    # as a string, and whoever read the JSON had to know by heart which command speaks which
    # way — the same read (`summary.line`) has to work for all of them.
    return {**result, "summary": line if isinstance(line, dict) else {"line": line}}


# Flow ladder: the first true condition names the real next step.
STATUS_LADDER = (
    (
        lambda c: not c["candidates"],
        "No candidates yet: register sources with search or resolve.",
    ),
    (
        lambda c: c["pending_preview"] > 0,
        "Generate previews with preview for the candidates that still have no frame.",
    ),
    (
        lambda c: not c["approved"],
        (
            "Ask for the human decision: through the Storyboard (review + import-review) or by what was said "
            "in the chat (approve --candidate ID --by NAME --channel chat --statement "
            '"sentence"), with the IDs you showed.'
        ),
    ),
    (
        lambda c: c["permitted"] < c["approved"],
        "Record the real usage conditions with permit on the approved items.",
    ),
    (
        lambda c: c["delivered"] < c["permitted"],
        "Collect the approved and permitted cuts with fetch.",
    ),
    (
        lambda c: c["verified"] < c["delivered"],
        "Check the collected files with verify.",
    ),
    (
        lambda c: c["undelivered"] > 0,
        "Organize the checked clips into entrega/ with deliver.",
    ),
)


def _status_graphics_next(counts):
    if counts.get("graphics_undelivered"):
        return "There are approved graphics to organize into entrega/ with deliver: Full HD clip, timing and editable sources."
    if counts.get("graphics_pending"):
        return (
            "There are graphics that still need action (explicit timing, questions, material "
            "use or human approval) before delivery."
        )
    if counts.get("ai_undelivered"):
        return "There is approved AI coverage to organize into entrega/ with deliver: video, separate voice-over and timing."
    if counts.get("ai_pending"):
        return "The AI coverage still needs action: check media, profile, timing, approval and usage conditions in the Storyboard."
    if counts.get("ai_present") and not counts.get("candidates"):
        return "The current AI coverage is organized in entrega/. Acceptance in Resolve stays separate."
    return None


def status_next(counts, format_pending=0, pending_preview=None, undelivered=0):
    """Real next step of the flow, derived from the per-stage counts.

    `pending_preview` and `undelivered` complete the same ladder that `guidance.STEPS`
    walks: without them, `summary.next` and `summary.do` would name different stages.
    Graphics remaining work rides on the same `counts` mapping; candidate-only callers
    omit those keys and keep the existing ladder.
    """
    counts = {
        **counts,
        "pending_preview": (counts["candidates"] - counts["previews"]) if pending_preview is None else pending_preview,
        "undelivered": undelivered,
    }
    if format_pending:
        return (
            "The editorial rules changed: the next command will invalidate "
            + _count(format_pending, "approval", "approvals")
            + "; generate preview and review again before collecting."
        )
    from .guidance import flow_complete, leftover_aside, leftovers

    state = {"undelivered": counts["undelivered"]}
    counts = {"pending": 0, "rejected": 0, **counts}
    complete = "Flow complete: the approved items are collected, verified and organized in entrega/."
    # Same order as `guidance.next_action`: a pending human decision beats everything,
    # including the end-of-flow verdict. Only after it does the ready delivery become
    # "Flow complete", and then the leftover without preview is an aside, not the next step.
    if counts.get("pending"):
        return (
            "Ask for the human decision: there is a preview waiting for someone to decide, through the Storyboard "
            "(review + import-review) or by what was said in the chat (approve --candidate ID --by "
            'NAME --channel chat --statement "sentence").'
        )
    graphics_phrase = _status_graphics_next(counts)
    if graphics_phrase:
        return graphics_phrase
    if flow_complete(state, counts):
        return complete + leftover_aside(leftovers(state, counts))
    for matches, step in STATUS_LADDER:
        if matches(counts):
            return step
    return complete


def _has_preview(c):
    return any((c.get("preview") or {}).get(key) for key in PREVIEW_ARTIFACTS)


def _has_ai_choices(data):
    ai = data.get("ai")
    return (
        isinstance(ai, dict)
        and bool(ai.get("plan"))
        and any(isinstance(beat, dict) and beat.get("active") for beat in (ai.get("beats") or {}).values())
    )


def rules_from_flags(template, mode, responsible, declaration, video_format=None):
    """Rewrites only the template's ```json block, preserving all the file's prose."""
    blocks = re.findall(r"```json\s*\n(.*?)\n```", template, re.DOTALL)
    if len(blocks) != 1:
        raise ValueError("The RULES.md template needs exactly one JSON block.")
    data = json.loads(blocks[0])
    if video_format is not None:
        # The only field `--format` touches: the rest of the rules stays the way the
        # person left it. This was the gap that made the brief×rules conflict stall.
        data["video_format"] = video_format
    rights = data["copyright"]
    rights["mode"] = mode or ("user_declaration" if (responsible or declaration) else rights["mode"])
    if responsible is not None:
        rights["responsible_person"] = responsible.strip() or None
    if declaration is not None:
        rights["declaration"] = declaration.strip() or None
    if rights["mode"] == "user_declaration" and not (
        (rights["responsible_person"] or "").strip() and (rights["declaration"] or "").strip()
    ):
        raise ValueError("user_declaration mode requires --responsible NAME and --declaration TEXT.")
    return (
        template.replace(blocks[0], json.dumps(data, ensure_ascii=False, indent=2), 1),
        rights,
    )


def brief_report(args):
    """Video beats with defaults applied, ready command and what was already registered.

    Read-only, like `status`: it neither creates the project tree nor writes to the ledger.
    """
    from getbrolls.brief import (
        beat_commands,
        beat_progress,
        brief_path,
        load_brief,
        missing_provider_keys,
        provider_unavailable,
        provider_warnings,
        validate_brief,
    )
    from getbrolls.rules import load_rules

    rules, rules_error = None, None
    try:
        rules = load_rules(args.project)
    except (ValueError, OSError) as exc:
        rules_error = str(exc)
    data, conflicts = validate_brief(load_brief(args.project), rules)
    problems = list(conflicts)
    if rules_error:
        problems.append(f"RULES.md could not be read, so the format was not checked: {rules_error}")
    path = str(brief_path(args.project))
    # Stalled beats count on both routes: `--validate` called "ready to search" a
    # brief with all six beats waiting for a fact from the person.
    stalled = blocked_entries(data["beats"])
    problems += [f'Beat "{entry["id"]}" is stalled waiting for you: {entry["reason"]}' for entry in stalled]
    if getattr(args, "validate", False):
        beat_count = _count(len(data["beats"]), "beat", "beats")
        return {
            "summary": {
                # "valid" only when nothing is left for the person to resolve: a format
                # conflict or an unreadable RULES.md is not a brief ready to search.
                "line": (
                    f'Brief "{data["video"]["title"]}" read, with {beat_count}, but '
                    + _count(len(problems), "point", "points")
                    + " to resolve before searching."
                    if problems
                    else f'Brief "{data["video"]["title"]}" valid: {beat_count}.'
                ),
                "problems": problems,
                "next": (
                    # The same sentence `status.summary.do` would give: a stalled beat is a
                    # question for the person, and neither command can say
                    # "ready to search" until they answer.
                    blocked_beats_question(stalled)
                    if stalled
                    else "Resolva os pontos acima e repita `brief --validate --project ...`."
                    if problems
                    else "Ready to search: `brief --project ...` shows the ready command for each beat."
                ),
            },
            "brief": path,
            "valid": True,
            "beats": len(data["beats"]),
            "conflicts": conflicts,
            # Environment, not content: the brief stays valid without the provider key.
            "warnings": provider_warnings(data["beats"]),
        }
    beats = data["beats"]
    if getattr(args, "beat", None):
        chosen = [b for b in beats if b["id"] == args.beat]
        if not chosen:
            raise ValueError(
                f'BRIEF.md has no beat "{args.beat}". The available ids are: '
                + ", ".join(b["id"] for b in beats)
                + "."
            )
        beats = chosen
    root = Path(args.project).expanduser().resolve() / "brolls"
    items = Ledger(args.project, recover=False).data["items"] if root.is_dir() else []
    progress = beat_progress(beats, items)
    listed = [
        {
            "id": b["id"],
            "resolved": b["resolved"],
            "commands": beat_commands(args.project, b["resolved"]),
            "candidates": progress[b["id"]],
        }
        for b in beats
    ]
    # A stalled beat waits for a fact from the person: it is not "no candidate yet". The list
    # already went into `problems` above, together with the one from the `--validate` route.
    blocked = [entry for entry in stalled if entry["id"] in {b["id"] for b in listed}]
    stuck = {entry["id"] for entry in blocked}
    missing = [entry for entry in listed if entry["id"] not in stuck and not entry["candidates"]]
    covered = len(listed) - len(missing) - len(blocked)
    problems += [f'Beat "{entry["id"]}" has no registered candidate yet.' for entry in missing]
    return {
        "summary": {
            "line": f'Brief de "{data["video"]["title"]}": '
            + _count(len(listed), "beat", "beats")
            + f", {covered} with a candidate and {len(missing)} without"
            + (f", {len(blocked)} stalled waiting for you." if blocked else "."),
            "problems": problems,
            # Same ladder as `status`: the person hears the same sentence in both commands.
            "next": next_action(
                {
                    "project": args.project,
                    "counts": {
                        "candidates": len(items),
                        "previews": sum(1 for c in items if _has_preview(c)),
                        # Without these two the ladder never saw the human decision from here, and
                        # `brief` sent the person to search the empty beat while `status` asked for
                        # approval of the same project: two commands, two next steps.
                        "pending": sum(1 for c in items if STAGE_TESTS["pending"](c)),
                        "rejected": sum(1 for c in items if STAGE_TESTS["rejected"](c)),
                        "approved": sum(1 for c in items if STAGE_TESTS["approved"](c)),
                        "permitted": sum(1 for c in items if STAGE_TESTS["permitted"](c)),
                        "delivered": sum(1 for c in items if STAGE_TESTS["delivered"](c)),
                        "verified": sum(1 for c in items if STAGE_TESTS["verified"](c)),
                    },
                    "brief": {
                        "beats": len(listed),
                        "covered": covered,
                        "missing": [
                            {
                                "id": entry["id"],
                                "search": entry["commands"].get("search"),
                                "intent": entry["resolved"].get("intent"),
                                "target": entry["resolved"].get("target"),
                                "unavailable": (
                                    missing_provider_keys(entry["resolved"])
                                    if provider_unavailable(entry["resolved"])
                                    else []
                                ),
                            }
                            for entry in missing
                        ],
                        "blocked": blocked,
                        "conflicts": conflicts,
                    },
                    "review_page": (root / "review.html").is_file(),
                    "board_url": _live_board_url(args.project),
                    "rights_mode": _rights_mode(rules),
                    "candidate": _pending_candidate(items),
                    "candidates": _step_candidates(items),
                    "duration_unknown": len(_uninspected(items)),
                    "inspect_candidate": next((c["id"] for c in _uninspected(items)), None),
                }
            )["for_human"],
        },
        "brief": path,
        "video": data["video"],
        "rights": data["rights"],
        "defaults": data["defaults"],
        "beats": listed,
        "coverage": {
            "beats": len(listed),
            "covered": covered,
            "missing": len(missing),
            "blocked": len(blocked),
        },
        "conflicts": conflicts,
    }


def library_command(args):
    """`learn` and `library`: editorial memory across projects, with no rights attached."""
    from getbrolls import library

    if args.command == "library":
        if not 1 <= args.limit <= 20:  # noqa: PLR2004 - matches the "--limit entre 1 e 20" message below
            raise ValueError("Use --limit between 1 and 20.")
        return library.search(args.search, limit=args.limit)
    given = [
        flag
        for flag, value in (
            ("--query", args.query),
            ("--preference", args.preference),
            ("--from-candidate", args.from_candidate),
        )
        if value
    ]
    if len(given) != 1:
        raise ValueError(
            "Say what to learn, one thing at a time: --query (with --provider and "
            '--outcome), --preference "sentence" or --from-candidate ID.'
        )
    if args.query:
        return library.learn_query(args.query, args.provider, args.outcome, note=args.note)
    if args.preference:
        return library.learn_preference(args.preference, by=args.by)
    return library.learn_from_candidate(args.project, args.from_candidate, shot=args.shot)


def mark_rejected(c, reason=None):
    """Discards the candidate and keeps the why, when the person said why.

    The reason lives in `rejection`, not in `approval`: `approval` is the record of the
    human decision and its format is read by the review. Without a reason, nothing is written —
    inventing a text here would put words in the mouth of whoever discarded it.
    """
    c["approval"]["status"] = "rejected"
    c["state"] = "rejected"
    # There is only a review to invalidate when the item already had one; on a freshly searched
    # candidate there was no step at all, and announcing it was undone alarms for nothing.
    had_review = c.pop("review", None) is not None
    # A candidate already collected cannot keep counting as delivered/verified
    # after rejection: it resets `output` in the same format as `invalidate_approval`,
    # without touching the clip in brolls/ or `segment.revision`.
    c["output"] = empty_output()
    c["rejection"] = {
        "reason": (reason or "").strip() or None,
        "at": now(),
        "invalidated_review": had_review,
    }
    from .fragment_search import invalidate_visual_confirmation

    invalidate_visual_confirmation(c)
    return c


def reject_all(ledger, only, reason=None):
    """Rejects several items at once, as `approve` does with the shown IDs.

    Validates before writing: an unknown ID brings down the whole batch, and only after
    that do the changes go in a single transaction. There is no `--all` here: rejecting
    in bulk what nobody looked at would delete good candidates without anyone seeing.
    """
    known = {c["id"]: c for c in ledger.data["items"]}
    missing = [i for i in only if i not in known]
    if missing:
        raise ValueError("Candidate not registered in the project: " + ", ".join(missing) + ".")
    # The person's order, without repeating the same item twice in the transaction.
    chosen, seen = [], set()
    for ident in only:
        if ident in seen:
            continue
        seen.add(ident)
        chosen.append(known[ident])
    for c in chosen:
        mark_rejected(c, reason)
    ledger.save_many("reject", chosen)
    render(ledger)
    try:
        for c in chosen:
            rejection = c.get("rejection") or {}
            logs.event(
                _log,
                logging.INFO,
                "reject",
                candidate=c["id"],
                had_review=bool(rejection.get("invalidated_review")),
                reason_present=bool(rejection.get("reason")),
                output_cleared=True,
            )
    except Exception:  # noqa: BLE001, S110 - logging must never break a command
        pass
    return {
        "rejected": [c["id"] for c in chosen],
        "reason": (reason or "").strip() or None,
        "invalidated_review": any(c["rejection"]["invalidated_review"] for c in chosen),
    }


def approve_all(ledger, args, rules, only=None):  # noqa: C901, PLR0912 - existing size; one branch per rejection reason across the batch
    """Applies the same human decision to several items at once.

    `only` is the list of IDs the agent said it showed the person: it approves
    exactly those. Without `only` (`--all`), the target is every item with a preview and without
    a valid approval — and an unknown id is an error, never silence.
    """
    from .rules import allowed

    approved, skipped = [], []
    wanted = list(only) if only else None
    if wanted is not None:
        known = {c["id"] for c in ledger.data["items"]}
        missing = [i for i in wanted if i not in known]
        if missing:
            raise ValueError("Candidate not registered in the project: " + ", ".join(missing) + ".")
    for c in ledger.data["items"]:
        if wanted is not None and c["id"] not in wanted:
            continue
        if not _has_preview(c):
            reason = "no preview generated; run preview first"
        elif not allowed(c, rules):
            reason = "blocked by the user's current rules"
        elif _stage_status(c, "approval") == "rejected":
            reason = "rejected by human decision"
        elif _stage_status(c, "approval") == "approved" and c["approval"].get("signature") == signature(c):
            reason = "already has a valid approval for this range"
        elif c["segment"]["start_s"] is None and c.get("media", {}).get("kind") != "image":
            reason = "no range chosen; run preview --start/--end"
        else:
            approve(c, args.by, args.channel, args.statement)
            approved.append(c)
            continue
        skipped.append({"id": c["id"], "reason": reason})
    if approved:
        ledger.save_many("approve-chat" if args.channel == "chat" else "approve", approved)
        render(ledger)
    try:
        for c in approved:
            logs.event(
                _log,
                logging.INFO,
                "approve",
                candidate=c["id"],
                channel=args.channel,
                revision=c["segment"]["revision"],
                by_present=bool((args.by or "").strip()),
                statement_present=bool((args.statement or "").strip()),
            )
        logs.event(_log, logging.INFO, "approve_all", approved=len(approved), skipped=len(skipped))
    except Exception:  # noqa: BLE001, S110 - logging must never break a command
        pass
    if wanted is None and approved:
        # `--all` targets the disk, not the conversation: the preview of a discarded candidate
        # is still there and joins the batch. Saying out loud what was approved is what
        # allows undoing it right away, while the person is still in front of it.
        record_warning(
            "APPROVE_ALL_WIDE",
            f"`--all` approved {len(approved)} item(s) on behalf of {args.by}: "
            + ", ".join(c["id"] for c in approved)
            + ". It takes every candidate with a preview on disk, including what you "
            "discarded without rejecting. If the person did not see exactly these, reject "
            "what is left with `reject` — and next time approve by the IDs you "
            "showed: `approve --candidate ID1 --candidate ID2`.",
        )
    return {
        "approved": [c["id"] for c in approved],
        # The audit trail needs to say *what* was approved, not only how many:
        # the contact sheet is the image the person saw and the range is what they
        # accepted. Without it, `--all` becomes a number with no way to check later.
        "approved_items": [_approved_row(c) for c in approved],
        "skipped": skipped,
        "by": args.by,
        "channel": args.channel,
        "statement": args.statement,
    }


def _search_annotation(name, intent):
    """Stock hits stay illustrative. Other catalogs keep the intent the person asked for."""
    if name in ("pexels", "pixabay"):
        return {
            "stock": True,
            "match": {
                "kind": "illustrative",
                "reason": "Stock catalog result. Visual match is unconfirmed and this is not reuse permission.",
            },
        }
    return {
        "match": {
            "kind": intent,
            "reason": "Search candidate: the visual match must be reviewed.",
        }
    }


def _search_row(c):
    """The copy that goes out in the JSON: the candidate plus what the source already knows and the manifest does not keep.

    Shallow copy on purpose. `channel`/`uploader` and `duration_s` are read
    shortcuts for whoever consumes the search; pasting them into the stored candidate would change the
    manifest schema needlessly.
    """
    row = dict(c)
    channel = ((c.get("creator") or {}).get("name") or "").strip()
    if channel:
        row["channel"] = channel
        row["uploader"] = channel
    duration = (c.get("media") or {}).get("duration_s")
    if duration is not None:
        row["duration_s"] = duration
    return row


def search_summary_line(rows, excluded, errors, dry_run, query_used=None, retry=None):  # noqa: PLR0913, PLR0917 - existing size; one field per fact the spoken summary line reports
    """How many came and which are the first three — the summary that fits in one utterance.

    Zero candidates never goes out silent: the line says which query the source received and, if
    there was an automatic shortening, that it happened.
    """
    if not rows:
        line = "No candidates came from this search."
        if query_used:
            line += f' The source searched for "{query_used}".'
        if retry:
            line += " " + retry["note"]
        else:
            line += " Try shorter terms (entity + action), or register the URL directly with `resolve --url`."
    else:
        titles = [str(r.get("title") or r.get("id")) for r in rows[:SEARCH_SUMMARY_PREVIEW_TITLES]]
        line = f"{_count(len(rows), 'candidate', 'candidates')}: " + ", ".join(titles) + "."
        if len(rows) > SEARCH_SUMMARY_PREVIEW_TITLES:
            line += f" (+{len(rows) - SEARCH_SUMMARY_PREVIEW_TITLES} in the list)"
    if excluded:
        line += f" {_count(excluded, 'excluded by the rules', 'excluded by the rules')}."
    if errors:
        line += f" {_count(len(errors), 'source failed', 'sources failed')}."
    if dry_run:
        line += " Diagnostic: nothing was registered in the project."
    if rows and retry:
        line += " " + retry["note"]
    return line


def _approved_row(c):
    """The minimal record to check an approval: id, what was seen, and the range."""
    return {
        "id": c["id"],
        "title": c.get("title"),
        "contact_sheet": (c.get("preview") or {}).get("contact_sheet_path"),
        "segment": {
            "start_s": c["segment"]["start_s"],
            "end_s": c["segment"]["end_s"],
            "revision": c["segment"]["revision"],
        },
    }


def _stage_status(c, field):
    return (c.get(field) or {}).get("status")


# One predicate per stage: the same read serves count, list and item.
STAGE_TESTS = {
    "candidates": lambda _c: True,
    "previews": _has_preview,
    # A pending decision is a decision that *can* be made: without a preview nobody decides, and
    # counting the freshly searched candidate as pending inflated the number and sent the
    # person to decide something they still have no way to see.
    "pending": lambda c: _has_preview(c) and _stage_status(c, "approval") not in ("approved", "rejected"),
    "approved": lambda c: _stage_status(c, "approval") == "approved",
    "rejected": lambda c: _stage_status(c, "approval") == "rejected",
    "permitted": lambda c: _stage_status(c, "rights") == "permitted",
    "delivered": lambda c: bool((c.get("output") or {}).get("path")),
    "verified": lambda c: bool((c.get("output") or {}).get("verified")),
}


def status_journal(root):
    """Read of the append-only journal: how many events and which was the last."""
    path = root / "events.jsonl"
    if not path.is_file():
        return {"events": 0, "last": None}
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    try:
        last = json.loads(lines[-1]) if lines else None
    except json.JSONDecodeError:
        # Reporting the state cannot fail because of a corrupted log.
        return {
            "events": len(lines),
            "last": None,
            "error": "events.jsonl has invalid JSON in the last record. Preserve the history and restore the log.",
        }
    return {"events": len(lines), "last": last}


def status_references(root):
    """How many memorized references the project has, without bringing down the report."""
    path = root / "references.json"
    if not path.is_file():
        return 0, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        data = None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return 0, ("references.json is invalid or incompatible. Preserve the file and restore a valid copy.")
    return len(items), None


def _format_pending(c, rules):
    """True when the current rules would change the target format already written in the item."""
    if rules is None:
        return None
    from getbrolls.rules import format_report

    return c.get("format", {}).get("target", "native") != format_report(c, rules)["target"]


def blocked_entries(beats):
    """Stalled beats, in brief order: `{id, reason, target}` for the ladder to read.

    A single read for both `brief` routes and for `status`: the divergence
    between them was what made one command ask for the fact and the other send to search.
    """
    return [
        {
            "id": beat["id"],
            "reason": beat["resolved"]["blocked_reason"],
            "target": beat["resolved"].get("target"),
        }
        for beat in beats
        if beat["resolved"].get("blocked_reason")
    ]


def brief_state(project, rules, items):
    """Beat coverage for the guidance ladder, without writing anything to the project.

    Returns `None` when there is no readable BRIEF.md: that is the top rung of the ladder.
    """
    from getbrolls.brief import (
        beat_commands,
        beat_progress,
        brief_path,
        load_brief,
        missing_provider_keys,
        provider_unavailable,
        validate_brief,
    )

    try:
        data, conflicts = validate_brief(load_brief(project), rules)
    except (ValueError, OSError) as exc:
        # Nothing in the brief breaks `status`. A missing file is "write the brief"; a file
        # present and wrong is "fix the brief" — different rungs and commands.
        try:
            exists = brief_path(project).exists()
        except (ValueError, OSError):
            exists = False
        return {"error": str(exc)} if exists else None
    beats = data["beats"]
    progress = beat_progress(beats, items)
    # A stalled beat leaves both counts: it is not covered and it is not "I will still
    # search" either — it is an open question for the person, and becomes its own rung on the ladder.
    blocked = blocked_entries(beats)
    stuck = {entry["id"] for entry in blocked}
    missing = [
        {
            "id": b["id"],
            "search": beat_commands(project, b["resolved"]).get("search"),
            # The sentence for the person changes when the beat has no literal target: promising
            # a search there contradicts the guard "literal first, no filler".
            "intent": b["resolved"].get("intent"),
            "target": b["resolved"].get("target"),
            # Every allowed source depends on a key missing here: the rung becomes
            # a configuration request, not a question about the clip's content.
            "unavailable": (missing_provider_keys(b["resolved"]) if provider_unavailable(b["resolved"]) else []),
        }
        for b in beats
        if b["id"] not in stuck and not progress[b["id"]]
    ]
    return {
        "beats": len(beats),
        "covered": len(beats) - len(missing) - len(blocked),
        "missing": missing,
        "blocked": blocked,
        "conflicts": conflicts,
    }


def _rights_mode(rules):
    return ((rules or {}).get("copyright") or {}).get("mode", "per_item_evidence")


# Rung → (item already at this stage?, item needs to be at this earlier one?).
_PENDING_STAGES = (
    (lambda c: not STAGE_TESTS["previews"](c), lambda _c: True),
    (lambda c: not STAGE_TESTS["permitted"](c), STAGE_TESTS["approved"]),
    (lambda c: not STAGE_TESTS["delivered"](c), STAGE_TESTS["permitted"]),
)


def _pending_candidate(items):
    """First item the next command would touch: the command goes out with a real id, not `ID`."""
    for pending, ready in _PENDING_STAGES:
        for c in items:
            if ready(c) and pending(c):
                return c["id"]
    return None


def _step_candidates(items):
    """One id per rung, always from an item that really is at that stage.

    A single "next candidate" for the whole ladder named the first item in the
    manifest order, and in a project with a rejected one in front the `permit` rung
    came out with that rejected id: the command came ready and the CLI refused it in front
    of the person. Each rung filters by its own stage, and whoever was rejected
    joins none of them.
    """
    alive = [c for c in items if _stage_status(c, "approval") != "rejected"]

    def first(pool, test):
        return next((c["id"] for c in pool if test(c)), None)

    return {
        "inspect": first(_uninspected(items), lambda _c: True),
        "preview": first(_needs_preview(items), lambda _c: True),
        "approve": first(alive, STAGE_TESTS["pending"]),
        "permit": first(alive, lambda c: STAGE_TESTS["approved"](c) and not STAGE_TESTS["permitted"](c)),
        "fetch": first(alive, lambda c: STAGE_TESTS["permitted"](c) and not STAGE_TESTS["delivered"](c)),
        "verify": first(alive, lambda c: STAGE_TESTS["delivered"](c) and not STAGE_TESTS["verified"](c)),
    }


def _uninspected(items):
    """Candidates with no known duration and still without a preview, with a public URL to analyze.

    That is what separates the `inspect` rung from the `preview` rung: without a duration, any
    `--start/--end` is a guess, and the guess costs a request to the source. A rejected item
    is left out: nobody spends a source request on a clip already discarded.
    """
    return [
        c
        for c in items
        if not (c.get("media") or {}).get("duration_s")
        and c.get("source_url")
        and not _has_preview(c)
        and _stage_status(c, "approval") != "rejected"
    ]


def serve_state(project):
    """`serve.running` of the report: never creates or cleans anything in the project."""
    from getbrolls.serve import state

    try:
        return state(project)
    except OSError as exc:
        return {"running": False, "error": str(exc)}


def deliver_report(ledger, rules, dry_run=False):
    """Rebuilds `entrega/` and answers with the human summary first, like the other commands."""
    from getbrolls.delivery import build_delivery

    # The sentence is only computed after materialization (`build_delivery` calls this
    # callable at the end), otherwise the index would say to run the command that just ran.
    report = build_delivery(
        ledger.root.parent,
        dry_run=dry_run,
        ledger=ledger,
        for_human=lambda: _delivery_next(ledger, rules),
    )
    # `build_delivery` raises before returning when any file is in conflict, so
    # reaching here means zero conflicts this run.
    logs.event(
        _log,
        logging.INFO,
        "deliver",
        delivered=len(report["items"]),
        skipped=len(report["skipped"]),
        conflicts=0,
        dry_run=bool(dry_run),
    )
    verb = "Would organize" if dry_run else "Organized"
    beats = len({item["beat"] for item in report["items"]})
    line = (
        f"{verb} {_count(len(report['items']), 'clip', 'clips')} in "
        + _count(beats, "folder", "folders")
        + f" inside {report['delivery']}."
    )
    graphics_items = report.get("graphics") or []
    graphics_skipped = report.get("graphics_skipped") or []
    if graphics_items:
        line += (
            " "
            + _count(len(graphics_items), "approved graphic", "approved graphics")
            + " with timing and editable sources."
        )
    if graphics_skipped:
        line += (
            " Graphics not delivered: "
            + ", ".join(
                f"{item.get('occurrence_id')}/{item.get('version')} ({item.get('reason')})" for item in graphics_skipped
            )
            + "."
        )
    if report["removed"]:
        line += " " + _count(len(report["removed"]), "orphan link removed", "orphan links removed") + "."
    if report.get("ai"):
        line += f" AI: {len(report['ai'])} with video, separate voice-over, timing and provenance."
    if report.get("ai_skipped"):
        line += (
            " AI not delivered: "
            + ", ".join(f"{row['beat']} ({', '.join(row['reasons'])})" for row in report["ai_skipped"])
            + "."
        )
    if report["kept"]:
        line += " Left untouched what you created there: " + ", ".join(report["kept"]) + "."
    # Same ladder as `status` and `brief`: the person hears the same sentence in any command.
    return {"summary": {"line": line, "next": _flow_next(ledger, rules)}, **report}


def _graphics_flow_counts(ledger):
    from .ai_delivery import progress as ai_progress
    from .graphics import graphics_delivery_progress

    progress = graphics_delivery_progress(ledger.data, ledger.root)
    ai = ai_progress(ledger)
    return {
        "graphics_undelivered": progress.get("undelivered") or 0,
        "graphics_pending": progress.get("pending_action") or 0,
        "ai_present": ai["present"],
        "ai_undelivered": ai["undelivered"],
        "ai_pending": ai["pending_action"],
    }


def _graphics_next_phrase(ledger):
    from .graphics import graphics_delivery_progress

    progress = graphics_delivery_progress(ledger.data, ledger.root)
    if not progress.get("present"):
        return None
    if progress.get("undelivered"):
        return "Approved graphics still need `deliver` for the Full HD clip, timing metadata and editable sources."
    if progress.get("pending_action"):
        reasons = ", ".join(progress.get("reasons") or ["review"])
        return (
            "Graphics still need action before delivery ("
            + reasons
            + "); estimated approval remains a draft and unresolved timing, questions or material use block the scene."
        )
    return None


def _delivery_next(ledger, rules):
    """The "Next step" of `entrega/README.md`, which is not the same as the conversation's.

    With a ready delivery and a preview without a decision, the normal ladder would say to bring up the
    Storyboard — but whoever reads this README is in the files folder, not in the
    conversation, and the server may not even be up. Here the text says what is ready
    and what is pending, without promising anything this file cannot deliver.
    """
    items = ledger.data["items"]
    delivered = sum(1 for c in items if (c.get("delivery") or {}).get("path"))
    pending = sum(1 for c in items if STAGE_TESTS["pending"](c))
    graphics_next = _graphics_next_phrase(ledger)
    if delivered and pending:
        phrase = (
            f"Delivery ready ({_count(delivered, 'clip', 'clips')}). "
            f"{_count(pending, 'preview', 'previews')} without a decision in the project — "
            "decide or reject."
        )
        if graphics_next:
            return phrase + " " + graphics_next
        return phrase
    phrase = _flow_next(ledger, rules)
    if graphics_next:
        if phrase and "Flow complete" in phrase:
            return graphics_next
        return (phrase + " " + graphics_next) if phrase else graphics_next
    return phrase


def _needs_preview(items):
    """Items still in play and without any frame: a rejected item does not stall the flow."""
    return [c for c in items if not _has_preview(c) and _stage_status(c, "approval") != "rejected"]


def _undelivered(items):
    """Files already checked that have not yet appeared in `entrega/`."""
    return [c for c in items if STAGE_TESTS["verified"](c) and not (c.get("delivery") or {}).get("path")]


_UNSET = object()


def _live_board_url(project):
    """Storyboard URL when this session's server answers; otherwise None.

    Read-only: `serve.read_pid` reads the file and `serve.state` confirms the
    identity with a ping. Without `.serve.pid` there is no query at all — and without a
    server up we do not invent a port, because `serve --background` uses any free
    port when the default one is taken.
    """
    from . import serve

    try:
        if not serve.read_pid(project):
            return None
        info = serve.state(project)
    except (OSError, ValueError):
        return None
    if not info.get("running"):
        return None
    urls = [u for u in (info.get("urls") or []) if isinstance(u, str) and u.endswith("review.html")]
    for url in urls:
        if "127.0.0.1" in url:
            return url
    if urls:
        return urls[0]
    port = info.get("port")
    return f"http://127.0.0.1:{port}/review.html" if port else None


def _flow_state(ledger, rules, counts=None, format_pending=0, brief=_UNSET):
    """State the `guidance` ladder reads: the same read in status, brief and deliver."""
    items = ledger.data["items"]
    review_page = (ledger.root / "review.html").is_file()
    return {
        "project": str(ledger.root.parent),
        "counts": counts or {key: sum(1 for c in items if STAGE_TESTS[key](c)) for key in STAGE_TESTS},
        "format_pending": format_pending,
        "brief": brief_state(ledger.root.parent, rules, items) if brief is _UNSET else brief,
        "review_page": review_page,
        # We only ask the server when there is a page for it to serve.
        "board_url": _live_board_url(ledger.root.parent) if review_page else None,
        "rights_mode": _rights_mode(rules),
        "candidate": _pending_candidate(items),
        # One id per rung: the ready command never names an item from another stage.
        "candidates": _step_candidates(items),
        "duration_unknown": len(_uninspected(items)),
        "inspect_candidate": next((c["id"] for c in _uninspected(items)), None),
        "undelivered": len(_undelivered(items)),
        "pending_preview": len(_needs_preview(items)),
        **_graphics_flow_counts(ledger),
    }


def _flow_next(ledger, rules):
    """The single sentence to pass on to the person, without paraphrasing."""
    try:
        return next_action(_flow_state(ledger, rules))["for_human"]
    except (ValueError, OSError, KeyError):
        return None


def status_report(ledger, rules=None, rules_error=None, queue=None):
    """Where the project stands, per stage. Read-only: writes nothing."""
    from .ai import public_status as ai_status
    from .fragment_search import progress
    from .graphics import graphics_status
    from .narration import narration_status

    items = ledger.data["items"]
    listing = {key: [c["id"] for c in items if STAGE_TESTS[key](c)] for key, _, _ in STATUS_STAGES}
    counts = {key: len(listing[key]) for key, _, _ in STATUS_STAGES}
    pending_format = {c["id"]: _format_pending(c, rules) for c in items}
    format_pending = sum(1 for value in pending_format.values() if value)
    remembered, references_error = status_references(ledger.root)
    review_page = ledger.root / "review.html"
    brief = brief_state(ledger.root.parent, rules, items)
    line = _status_line({"counts": counts})
    ai = ai_status(ledger.data, ledger.root)
    ai_delivery = ai.get("delivery") or {}
    if ai_delivery.get("present"):
        line += (
            f" AI: {ai_delivery['delivered']} delivered, {ai_delivery['undelivered']} ready for deliver, "
            f"{ai_delivery['pending_action']} with pending action."
        )
    if ledger.recovered:
        line += " There is a pending interrupted write; the next writing command will complete it."
    if queue and queue.get("error"):
        # queue.hint returned {"error": ...} (invalid queue.json/OSError): it does not vanish from the summary.
        line += f" Queue unavailable: {queue['error']}"
    elif queue and queue.get("line"):
        # One line of the social queue, read without writing: counts and next allowed time.
        line += " " + queue["line"]
    # Verdict first, as in doctor: the full JSON follows right below.
    summary = {
        "line": line,
        "stages": [{"stage": plural, "count": counts[key], "items": listing[key]} for key, _, plural in STATUS_STAGES],
        "next": status_next(
            {**counts, **_graphics_flow_counts(ledger)},
            format_pending,
            pending_preview=len(_needs_preview(items)),
            undelivered=len(_undelivered(items)),
        ),
        # Additive: `line/stages/next` stay the same; `do` brings the same step as a
        # ready command and `brief` says how many beats still have no material.
        "do": next_action(
            _flow_state(
                ledger,
                rules,
                counts=counts,
                format_pending=format_pending,
                brief=brief,
            )
        ),
        # Same warning as `review`: the page exists but has nothing to review.
        "warnings": (
            [EMPTY_STORYBOARD]
            if review_page.is_file() and not counts["previews"] and not _has_ai_choices(ledger.data)
            else []
        ),
        # `None` while there is no valid brief to count (absent or invalid).
        "brief": (
            None
            if brief is None or brief.get("error")
            else {
                "beats": brief["beats"],
                "covered": brief["covered"],
                "missing": len(brief["missing"]),
                # Beats waiting for a fact from the person: neither covered nor to search.
                "blocked": len(brief.get("blocked") or []),
            }
        ),
    }
    app_log = ledger.root / "getbrolls.log"
    return {
        "summary": summary,
        "project": str(ledger.root),
        "counts": counts,
        "stages": listing,
        # Additive, next to "review_page": where getbrolls.log is, if it exists.
        "log": str(app_log) if app_log.is_file() else None,
        "items": [
            {
                "id": c["id"],
                "title": c.get("title"),
                "provider": c.get("provider"),
                "source_url": c.get("source_url"),
                "state": c.get("state"),
                "segment": c.get("segment"),
                "approval": (c.get("approval") or {}).get("status"),
                # Why this one left: whoever reads the list need not open the manifest.
                "rejection_reason": (c.get("rejection") or {}).get("reason"),
                "rights": (c.get("rights") or {}).get("status"),
                "preview": _has_preview(c),
                "format_pending": pending_format[c["id"]],
                "output": (c.get("output") or {}).get("path"),
            }
            for c in items
        ],
        "format_pending": format_pending,
        # Read-only: reads the PID file and asks the system whether the process is alive.
        "serve": serve_state(ledger.root.parent),
        "rules_error": rules_error,
        "references": remembered,
        "references_error": references_error,
        "search_progress": progress(ledger.data, recovery_pending=ledger.pending.exists(), project=ledger.root.parent),
        "queue": queue,
        "graphics": graphics_status(ledger.data, ledger.root),
        "narration": narration_status(ledger.data, ledger.root),
        "ai": ai,
        "review_page": str(review_page) if review_page.is_file() else None,
        "journal": {
            **status_journal(ledger.root),
            "recovered_write": "pending" if ledger.recovered else False,
        },
    }


def _local_playwright(root=None):
    """Playwright CLI installed in `.tools`, or None when there is none."""
    root = Path(root) if root is not None else SKILL_ROOT
    root = root / ".tools/node_modules/.bin"
    for name in ("playwright-cli.cmd", "playwright-cli"):
        if (root / name).is_file():
            return root / name
    return None


# --- Audit-trail logging helpers -------------------------------------------
# Pure, defensive readers used only to build fields for `logs.event()` calls.
# Each one swallows its own failure and returns a safe default instead of
# raising, so a logging call site can never change command behavior.


def _safe_size(path):
    """File size in bytes, or None when the file is missing/unreadable."""
    try:
        return Path(path).stat().st_size
    except OSError:
        return None


def _sha256_prefix(value):
    """First 12 chars of a sha256 hex digest, or None."""
    return value[:12] if isinstance(value, str) and value else None


def _rules_project_present(args):
    """Whether the target project already has a RULES.md, for the `config` event."""
    project = getattr(args, "project", None)
    if not project:
        return False
    try:
        return (Path(project).expanduser() / "RULES.md").is_file()
    except OSError:
        return False


def _brief_present(args):
    """Whether the target project already has a BRIEF.md, for the `config` event."""
    project = getattr(args, "project", None)
    if not project:
        return False
    try:
        from getbrolls.brief import brief_path

        return brief_path(project).is_file()
    except (ValueError, OSError):
        return False


def _provider_keys_set():
    """Comma list of which provider API keys are SET in the environment, never their values."""
    names = (
        ("pexels", "PEXELS_API_KEY"),
        ("pixabay", "PIXABAY_API_KEY"),
        ("youtube", "YOUTUBE_API_KEY"),
        ("inworld", "INWORLD_API_KEY"),
    )
    return ",".join(name for name, key in names if os.environ.get(key))


def _inspect_windows_source(windows):
    """Which kind of source data produced the candidate windows, for the `inspect` event."""
    sources = {(w or {}).get("source") for w in windows}
    if "subtitle" in sources:
        return "subtitles"
    if "chapter" in sources:
        return "chapters"
    if "description_timestamp" in sources:
        return "description"
    return "none"


def execute(args):  # noqa: C901, PLR0911, PLR0912, PLR0915 - existing size; shrink when the dispatcher is split
    from getbrolls.config import load_env, settings

    if args.env_file and not Path(args.env_file).is_file():
        raise ValueError("--env-file does not exist. Check the path.")
    load_env(args.env_file or Path(__file__).resolve().parents[2] / ".env")
    config = settings()
    with contextlib.suppress(Exception):
        logs.event(
            _log,
            logging.DEBUG,
            "config",
            env_file_present=bool(getattr(args, "env_file", None)),
            rules_project=_rules_project_present(args),
            brief_present=_brief_present(args),
            provider_keys=_provider_keys_set(),
        )
    from getbrolls import providers

    if args.command == "telegram-login":
        from .account_catalogs import telegram_login

        return telegram_login()

    if args.command == "graphics-doctor":
        from .graphics import doctor_command

        return doctor_command(args)

    if args.command in ("providers", "doctor"):
        result = providers.capabilities()
        if args.command == "doctor":
            from getbrolls.config import TOOL_PATH_KEYS

            from .social import doctor as social_doctor

            # An invalid pin becomes a `missing` item, not the death of the diagnosis.
            overrides, pin_problems = doctor_overrides()
            resolved = doctor_resolved(overrides)
            try:
                social = social_doctor()
            except ValueError as exc:
                social = {"engine": "yt-dlp", "installed": False, "error": str(exc)}
            executables = {
                name: bool(overrides.get(TOOL_PATH_KEYS.get(name) or "") or shutil.which(name))
                for name in PROBED_EXECUTABLES
            }
            executables["yt-dlp"] = social["installed"]
            executables["playwright-cli"] = bool(_local_playwright() or shutil.which("playwright-cli"))
            summary = doctor_summary(executables, pin_problems)
            sheet = doctor_contact_sheet(executables.get("ffmpeg"))
            summary["optional"] += sheet["optional"]
            if social.get("outdated"):
                summary["optional"].append(
                    {
                        "item": "yt-dlp-version",
                        "note": f"yt-dlp {social['version']} is older than the tested {social['pinned']}; "
                        "YouTube downloads can stall or fail on an old release.",
                        "fix": "python -m pip install -r requirements.txt",
                    }
                )
            result = {
                # Verdict first: the JSON follows complete right below it.
                "summary": summary,
                "contact_sheet": sheet["status"],
                "get_brolls": __version__,
                "preview": config,
                "python": sys.version.split()[0],
                "tool_paths": overrides,
                "executables": executables,
                "resolved": resolved,
                "providers": result,
                "social": social,
            }
            if args.live:
                from getbrolls.health import live_checks

                result["live"] = live_checks()
            from .graphics import attach_doctor

            attach_doctor(result)
        return result
    cmd = args.command
    if cmd == "serve":
        from getbrolls import serve as serve_module

        port = getattr(args, "port", None) or serve_module.DEFAULT_PORT
        if getattr(args, "stop", False):
            return serve_module.stop(args.project)
        if getattr(args, "background", False):
            return serve_module.start_background(args.project, port, env_file=getattr(args, "env_file", None))
        return serve_module.run(args.project, port)
    from getbrolls.rules import allowed, domain_matches, format_report, load_rules

    if cmd == "status":
        # Read-only: nothing is created, neither the project tree nor pending records.
        project = Path(args.project).expanduser().resolve()
        if not (project / "brolls").is_dir():
            raise ValueError(f"Project not found at {project}; no file was created.")
        rules = None
        rules_error = None
        try:
            rules = load_rules(args.project)
        except (ValueError, OSError) as exc:
            rules_error = str(exc)
        return status_report(Ledger(project, recover=False), rules, rules_error, queue_hint(project))
    if cmd == "queue":
        rules = None
        try:
            rules = load_rules(args.project)
        except (ValueError, OSError) as exc:
            record_warning("RULES_UNAVAILABLE", f"RULES.md ignored for pacing: {exc}")
        return queue_execute(args, rules)
    if cmd == "init-rules":
        dest = Path(args.project) / "RULES.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        video_format = getattr(args, "video_format", None)
        has_flags = bool(args.mode or args.responsible or args.declaration or video_format)
        if dest.exists() and not args.force:
            raise ValueError(
                "RULES.md already exists; edit it without overwriting your rules. "
                "Use --force with --mode/--responsible/--declaration/--format to rewrite only the JSON block."
            )
        if args.force and not has_flags:
            raise ValueError(
                "--force only rewrites the JSON block: give --mode, --responsible, --declaration or --format."
            )
        template = SKILL_ROOT / "docs" / "RULES.md"
        if has_flags:
            # Rewriting preserves what the user already chose: the base is their file.
            source = dest if dest.exists() else template
            text, rights = rules_from_flags(
                source.read_text(encoding="utf-8"),
                args.mode,
                args.responsible,
                args.declaration,
                video_format=video_format,
            )
            dest.write_text(text, encoding="utf-8")
            result = {"rules": str(dest), "copyright": rights}
            if video_format:
                result["video_format"] = video_format
            return result
        shutil.copyfile(template, dest)
        return {"rules": str(dest)}
    if cmd == "init-brief":
        from getbrolls.brief import brief_path

        # The file that counts is the same one `brief` will read, GB_BRIEF_FILE included:
        # creating a BRIEF.md nobody reads would be worse than refusing.
        dest = brief_path(args.project)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            raise ValueError(
                f"{dest} already exists; edit this video's plan without overwriting what "
                "you already answered. Run `brief --validate --project ...` to check it."
            )
        shutil.copyfile(SKILL_ROOT / "docs" / "BRIEF.md", dest)
        return {"brief": str(dest)}
    if cmd == "brief":
        # Read-only, like status: guides the collection without creating anything in the project.
        return brief_report(args)
    if cmd == "import-beats":
        from getbrolls.beats_import import import_beats

        return import_beats(
            args.project,
            args.beats,
            first=args.first,
            last=args.last,
            minutes=args.minutes,
            wpm=args.wpm,
            dry_run=args.dry_run,
        )
    if cmd == "dossier-videos":
        from getbrolls.dossier_videos import dossier_videos

        return dossier_videos(args)
    if cmd == "voice-timing":
        from getbrolls.voice_timing import voice_timing

        return voice_timing(args)
    if cmd in ("learn", "library"):
        # The library is personal and lives outside the project: it does not depend on its
        # rules nor go through the format gate.
        return library_command(args)
    rules = load_rules(args.project)
    if cmd == "rules":
        return rules
    plan_dry_run = getattr(args, "dry_run", False) and (
        cmd in ("search-plan", "search-browser", "search-import") or getattr(args, "planned", False)
    )
    ledger = Ledger(args.project, recover=not plan_dry_run)
    if cmd in (
        "graphics-style",
        "graphics-assign",
        "graphics-render",
        "graphics-continue",
        "graphics-checkpoint",
        "graphics-timeline",
        "graphics-content",
        "graphics-handoff",
        "graphics-approve",
        "graphics-select",
        "graphics-request-complete",
        "graphics-reference-apply",
        "graphics-reference-inspect",
        "graphics-reference-scope",
        "graphics-facts",
        "graphics-fact-resolve",
        "graphics-audio",
        "graphics-sound-import",
        "narration-analyze",
        "narration-resume",
        "graphics-background",
        "narration-match",
        "graphics-timing-resolve",
        "ai-plan",
        "ai-select",
        "ai-generate-still",
        "ai-generate-comparison",
        "ai-approve",
        "ai-timing",
        "ai-timing-resolve",
        "ai-generate-video",
        "ai-resume",
        "ai-material-use",
    ):
        if cmd.startswith("ai-"):
            from . import ai as ai_commands
            from .ai_delivery import use_command

            return {
                "ai-plan": ai_commands.plan_command,
                "ai-select": ai_commands.select_command,
                "ai-generate-still": ai_commands.generate_still_command,
                "ai-generate-comparison": ai_commands.generate_comparison_command,
                "ai-approve": ai_commands.approve_command,
                "ai-timing": ai_commands.timing_command,
                "ai-timing-resolve": ai_commands.timing_resolve_command,
                "ai-generate-video": ai_commands.generate_video_command,
                "ai-resume": ai_commands.resume_command,
                "ai-material-use": use_command,
            }[cmd](ledger, args)

        from .graphics import (
            approve_command,
            assign_command,
            audio_command,
            background_command,
            fact_resolve_command,
            facts_command,
            match_command,
            render_command,
            request_complete_command,
            select_command,
            sound_import_command,
            style_command,
            timeline_command,
            timing_resolve_command,
        )
        from .graphics_continuation import checkpoint_command, continue_command, handoff_command
        from .graphics_reference_context import scope_command as reference_scope_command
        from .graphics_references import apply_command as reference_apply_command
        from .graphics_references import inspect_command as reference_inspect_command
        from .graphics_scenes import content_command
        from .narration import analyze_command, resume_command

        return {
            "graphics-style": style_command,
            "graphics-assign": assign_command,
            "graphics-render": render_command,
            "graphics-continue": continue_command,
            "graphics-checkpoint": checkpoint_command,
            "graphics-timeline": timeline_command,
            "graphics-content": content_command,
            "graphics-handoff": handoff_command,
            "graphics-approve": approve_command,
            "graphics-select": select_command,
            "graphics-request-complete": request_complete_command,
            "graphics-reference-apply": reference_apply_command,
            "graphics-reference-inspect": reference_inspect_command,
            "graphics-reference-scope": reference_scope_command,
            "graphics-facts": facts_command,
            "graphics-fact-resolve": fact_resolve_command,
            "graphics-audio": audio_command,
            "graphics-sound-import": sound_import_command,
            "narration-analyze": analyze_command,
            "narration-resume": resume_command,
            "graphics-background": background_command,
            "narration-match": match_command,
            "graphics-timing-resolve": timing_resolve_command,
        }[cmd](ledger, args)
    if cmd in ("search-browser", "search-import"):
        from .browser_results import import_command, reserve_command

        return {"search-browser": reserve_command, "search-import": import_command}[cmd](ledger, args, rules)
    if cmd in ("search-plan", "search-assess", "search-confirm"):
        from .fragment_search import assess_command, confirm_command, plan_command

        return {
            "search-plan": plan_command,
            "search-assess": assess_command,
            "search-confirm": confirm_command,
        }[cmd](ledger, args, rules)
    from getbrolls.rules import sync_formats

    # Queries (`references`, `inspect`) decide nothing about format: like
    # `status`, they can never be stopped by the `--confirm-format-change` gate.
    # `deliver --dry-run` is a rehearsal: it cannot rewrite the manifest, not even indirectly.
    if (
        cmd not in READ_ONLY_CONSULTS
        and not plan_dry_run
        and not (cmd == "deliver" and getattr(args, "dry_run", False))
    ):
        sync_formats(ledger, rules, confirm=getattr(args, "confirm_format_change", False))
    if cmd == "search" and getattr(args, "planned", False):
        from .fragment_search import search_command

        media = getattr(args, "media", "any") or "any"
        catalog = args.provider
        if catalog == "auto":
            saved_plan = (ledger.data.get("search_plans") or {}).get(args.shot)
            if isinstance(saved_plan, dict) and saved_plan.get("catalog"):
                catalog = saved_plan["catalog"]
        # YouTube and the stock banks have no photo search. Refuse before a query is spent.
        if catalog not in (*providers.MEDIA_AWARE, "auto"):
            if "video" not in rules["asset_types"]:
                return {
                    "items": [],
                    "errors": [],
                    "note": "This catalog searches video. Image-only projects need an image catalog or a browser/local import route.",
                }
            if media == "image":
                return {
                    "items": [],
                    "errors": [],
                    "note": (
                        "Photo search is not implemented for this catalog. "
                        "Commons, NASA, and Archive.org accept --media image."
                    ),
                }
        return search_command(ledger, args, rules)
    if cmd == "deliver":
        return deliver_report(ledger, rules, getattr(args, "dry_run", False))
    if cmd == "browser-plan":
        from getbrolls.browser import plan

        return plan(ledger, args.url, rules)
    if cmd == "references":
        path = ledger.root / "references.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"items": []}

    if cmd == "inspect":
        return inspect_source(ledger, args, config)

    if cmd == "search":
        from getbrolls import library

        args.provider = {"pixel": "pexels", "getbrolls": "auto"}.get(args.provider, args.provider)
        if getattr(args, "resume_history", False) and (args.provider != "telegram" or args.dry_run):
            raise ValueError(
                "--resume-history requires an explicit Telegram source and cannot be combined with --dry-run."
            )
        media = getattr(args, "media", "any") or "any"
        video_disabled = "video" not in rules["asset_types"]
        video_note = "The current APIs search videos. For image/news use local import or browser-plan."
        photo_note = (
            "Photo search is not implemented for this catalog. Commons, NASA, and Archive.org accept --media image."
        )
        if args.provider not in (*providers.MEDIA_AWARE, "auto"):
            if video_disabled:
                return {"items": [], "errors": [], "note": video_note}
            if media == "image":
                return {"items": [], "errors": [], "note": photo_note}
        if not 1 <= args.limit <= 50:  # noqa: PLR2004 - matches the "--limit entre 1 e 50" message below
            raise ValueError("Use --limit between 1 and 50.")
        shot = (getattr(args, "shot", None) or "").strip() or None
        # Same rule as `resolve --shot`: the beat becomes the id suffix, and that is what
        # links the candidate to BRIEF.md without re-registering by URL later.
        if shot and not re.fullmatch(SHOT_RE, shot):
            raise ValueError("--shot: use 1–80 letters, digits, hyphen or underscore.")
        dry_run = bool(getattr(args, "dry_run", False))
        names = rules["preferred_providers"][args.intent] if args.provider == "auto" else [args.provider]
        if not names:
            raise ValueError(
                "No source configured: use resolve --file, Commons/NASA or configure a stock library key."
            )
        if args.provider == "auto" and (media == "image" or video_disabled):
            names = [name for name in names if name in providers.MEDIA_AWARE]
            if not names:
                return {"items": [], "errors": [], "note": photo_note if media == "image" else video_note}

        known = []

        def sweep(query, retry=False):
            """One sweep over the chosen providers, with this exact query."""
            items, errors, excluded = [], [], 0
            for name in names:
                if len(items) >= args.limit:
                    break
                before = len(items)
                try:
                    candidates = providers.search(
                        name,
                        query,
                        args.limit - len(items),
                        media=getattr(args, "media", "any"),
                        **({"catalog_filters": args.catalog_filter} if getattr(args, "catalog_filter", None) else {}),
                        **(
                            {
                                "ledger": None if dry_run else ledger,
                                "resume_history": getattr(args, "resume_history", False),
                                "search_context": {"shot": shot},
                            }
                            if name in ("telegram", "x")
                            else {}
                        ),
                        **({"language": args.language} if name in ("un_webtv", "x") else {}),
                    )
                except ValueError as e:
                    errors.append({"provider": name, "error": str(e)})
                    record_warning("PROVIDER_FAILED", f"{name}: {e}")
                    # A failed source is cheap and honest learning; it is marked
                    # as `auto` because nobody typed this record. With `--dry-run`,
                    # no: the diagnostic search writes nowhere, and a
                    # test failure cannot become the user's editorial memory.
                    if not dry_run:
                        try:
                            library.learn_query(query, name, "miss", note=str(e), auto=True)
                        except (ValueError, OSError) as failure:
                            record_warning("LIBRARY_WRITE_FAILED", str(failure))
                    continue
                # ledger.add/save stay outside the provider try: a disk/write error here is not the
                # provider's fault and must not be attributed to it as a search failure.
                for c in candidates:
                    if not allowed(c, rules):
                        excluded += 1
                        continue
                    c["format"] = format_report(c, rules)
                    c.update(_search_annotation(name, args.intent))
                    if shot:
                        c["id"] += ":shot:" + shot
                        c["shot"] = shot
                    if dry_run:
                        # A diagnostic search does not enter the manifest: the `status`
                        # count is the video's, not what the agent tried out.
                        items.append(c)
                        continue
                    items.append(_register_hit(ledger, c, known))
                logs.event(
                    _log,
                    logging.INFO,
                    "search",
                    provider=name,
                    media=getattr(args, "media", "any"),
                    intent=args.intent,
                    shot=shot,
                    query_words=len(query.split()),
                    results=len(items) - before,
                    retry=retry,
                )
            return items, errors, excluded

        query_used = args.query
        items, errors, excluded = sweep(query_used)
        # A whole sentence becomes the query and comes back empty: the APIs match by word, and a
        # twelve-word sentence matches no title. Instead of returning
        # `items: []` silently, it shortens once and says what it did.
        retry = None
        tokens = args.query.split()
        if not items and not errors and len(tokens) > SEARCH_QUERY_TOKENS:
            # The same cut `brief --beat` uses to build the beat query: it drops the
            # words that narrow nothing and keeps the first ones left.
            from getbrolls.brief import search_query

            short = search_query({"target": args.query, "queries": []}, SEARCH_QUERY_TOKENS)
            items, errors, excluded = sweep(short, retry=True)
            retry = {
                "from": args.query,
                "to": short,
                "note": (
                    f'The search for "{args.query}" returned nothing, so I retried once '
                    f'with the first {SEARCH_QUERY_TOKENS} words ("{short}"): '
                    "stock libraries and YouTube match by word, not by whole sentence."
                ),
            }
            query_used = short
        if not items and errors:
            raise ValueError("; ".join(f"{e['provider']}: {e['error']}" for e in errors))
        items.sort(key=lambda c: not domain_matches(c.get("source_url"), rules["preferred_domains"]))
        shown = [_search_row(c) for c in items]
        result = {
            # Verdict first: whoever reads the JSON wants to know what showed up before
            # opening the whole list.
            "summary": {"line": search_summary_line(shown, excluded, errors, dry_run, query_used, retry)},
            "items": shown,
            "errors": errors,
            "excluded_by_rules": excluded,
            "editorial_rules": rules["editorial_rules"],
            "dry_run": dry_run,
            "query": args.query,
            # What the source actually received: without this the shortening would be invisible.
            "query_used": query_used,
        }
        if retry:
            result["retry"] = retry
        if known:
            result["already_registered"] = known
        if dry_run:
            result["note"] = (
                "Diagnostic search: nothing was registered in the project. Repeat without "
                "`--dry-run` to keep the candidates you want."
            )
        # Library hints are editorial memory, not permission: each one
        # repeats `rights_not_transferable` and none touches the candidate.
        found = library.hints(args.query)
        if found:
            result["library_hints"] = found
        return result
    if cmd == "resolve":
        for flag, value in (("--file", args.file), ("--url", args.url)):
            if value is not None and not value.strip():
                raise ValueError(f"{flag} cannot be empty: give the real path or URL.")
        if args.file:
            path = Path(args.file).expanduser().resolve()
            if not path.is_file():
                raise ValueError("Arquivo local inexistente.")
            sha = digest(path)
            c = candidate("local", sha[:16], path.name)
            c["local_path"] = str(path)
            c["local_sha256"] = sha
            c["media"] = probe(path)
            c["acquisition"] = {
                "status": "available",
                "method": "local",
                "evidence": [],
            }
            c["preview"]["seek_mode"] = "local"
        elif getattr(args, "un_asset_id", None):
            from .browser_results import un_asset

            c = un_asset(args.un_asset_id)
        elif getattr(args, "locator_metadata", None):
            from .browser_results import locator

            if args.catalog_file or args.archive_file:
                raise ValueError("Observed locator metadata cannot select a native file; link a local --original-for.")
            c = locator(args.url)
        else:
            c = (
                providers.resolve(
                    args.url,
                    archive_file=getattr(args, "archive_file", None),
                    catalog_file=getattr(args, "catalog_file", None),
                )
                if getattr(args, "archive_file", None) or getattr(args, "catalog_file", None)
                else providers.resolve(args.url)
            )
            fill_remote_metadata(c)
        if getattr(args, "locator_metadata", None):
            from .browser_results import observed_locator

            c = observed_locator(c, args.locator_metadata)
        if getattr(args, "original_conditions", None) and not getattr(args, "original_for", None):
            raise ValueError("--original-conditions requires --original-for.")
        if getattr(args, "original_for", None):
            from .browser_results import link_original

            link_original(ledger, args, c, rules)
        # Same record `search` makes: the intent is the person's, and without it the
        # URL candidate always came in as "literal", even when it was not.
        c["match"]["kind"] = getattr(args, "intent", None) or c["match"].get("kind") or "literal"
        for argument, field in (
            (args.context_image, "context_image"),
            (args.full_preview_file, "full_preview"),
        ):
            if argument:
                if not args.file:
                    raise ValueError("Context/composition require a local B-roll in --file.")
                auxiliary = Path(argument).expanduser().resolve()
                if not auxiliary.is_file():
                    raise ValueError("Context/composition file not found.")
                if field == "context_image" and auxiliary.suffix.lower() not in (
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".webp",
                ):
                    raise ValueError("--context-image must be a PNG/JPG/WebP screenshot.")
                c[field + "_path"] = str(auxiliary)
                c[field + "_sha256"] = digest(auxiliary)
                c[field + "_media"] = probe(auxiliary)
        if args.file:
            inferred = (
                "image"
                if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
                else "video"
            )
            c["asset_type"] = args.asset_type or inferred
            if (c["asset_type"] == "video") != (inferred == "video"):
                raise ValueError("asset-type does not match the file format.")
            c["media"]["kind"] = "video" if c["asset_type"] == "video" else "image"
            if c["media"]["kind"] == "image":
                # ffprobe reports a one-frame demuxer clock for still files.
                # It is neither a capture duration nor a frame rate.
                c["media"].update(duration_s=None, fps=None)
            if args.title:
                c["title"] = args.title
            if args.captured_at:
                from datetime import datetime

                datetime.fromisoformat(args.captured_at)
                c["captured_at"] = args.captured_at
        elif args.asset_type or args.title or args.captured_at:
            raise ValueError("Metadados locais exigem --file.")
        if args.source_url or args.creator:
            if not args.file:
                raise ValueError("--source-url/--creator are exclusive to --file.")
            if args.source_url:
                from getbrolls.http import public_url, url_refusal

                url = public_url(args.source_url)
                if not url:
                    raise ValueError("--source-url: " + url_refusal(args.source_url))
                c["source_url"] = url
            if args.creator:
                c["creator"]["name"] = args.creator
        if args.shot:
            if not re.fullmatch(SHOT_RE, args.shot):
                raise ValueError("--shot: use 1–80 letters, digits, hyphen or underscore.")
            c["id"] += ":shot:" + args.shot
            c["shot"] = args.shot
            from .fragment_search import attach_fragment_context

            attach_fragment_context(ledger, args, rules, c)
        if c.get("asset_type") in ("news_screenshot", "web_screenshot") and not c.get("source_url"):
            raise ValueError("A screenshot requires --source-url to keep its origin.")
        if not allowed(c, rules):
            raise ValueError("Source or asset type blocked by the user's rules.")
        c["format"] = format_report(c, rules)
        if getattr(args, "catalog_file", None):
            from .catalogs import NAMES, select_file

            if c["provider"] in NAMES:
                current = next((row for row in ledger.data["items"] if row["id"] == c["id"]), None)
                if current is not None:
                    selected = select_file(current, c)
                    current.clear()
                    current.update(selected)
                    c = current
        c = ledger.add(c)
        ledger.save(cmd, c)
        logs.event(
            _log,
            logging.INFO,
            "resolve",
            provider=c["provider"],
            candidate=c["id"],
            kind="file" if args.file else "url",
        )
        # Same flat shortcuts the search returns (`channel`, `uploader`,
        # `duration_s`): whoever lists the C2 reads both commands the same way. They exist only
        # in the response — in the manifest they stay in `creator.name` and `media.duration_s`.
        return _search_row(c)
    if cmd == "import-review":
        from getbrolls.review import import_review

        result = import_review(ledger, args.file, args.by, rules)
        render(ledger)
        return result
    if cmd == "review":
        page = render(ledger, ready_only=args.ready_only)
        if not any(_has_preview(c) for c in ledger.data["items"]) and not _has_ai_choices(ledger.data):
            # Publishing a page with nothing to decide sends the person to open a URL
            # for nothing. The warning appears here and in `status`, with the same code.
            record_warning("EMPTY_STORYBOARD", EMPTY_STORYBOARD)
        return {"review": page}
    if cmd == "verify":
        checked = []
        # Every collected clip is checked even after one fails: stopping at the first
        # would leave a second altered clip marked as verified, and `deliver` would
        # ship it. The first failure is raised once the whole list has been flagged.
        first_failure = None
        for c in ledger.data["items"]:
            if c["output"]["path"]:
                path = ledger.root / c["output"]["path"]
                existed = path.exists()
                try:
                    info = probe(path)
                    if digest(path) != c["output"]["sha256"]:
                        raise ValueError("File changed after collection: " + c["id"])
                    run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"])
                except ValueError as exc:
                    # A clip that no longer matches the record, or that does not decode,
                    # cannot stay marked as verified: whoever delivers later
                    # would trust an old hash. `sha256` stays as it is — it is the proof of
                    # what was collected — only `verified` drops (and the state goes back to
                    # `approved`), and a new successful `verify` marks it again.
                    if c["output"]["verified"]:
                        c["output"]["verified"] = False
                        if c["state"] == "verified":
                            c["state"] = "approved"
                        ledger.save("verify", c)
                    try:
                        if not existed:
                            result = "missing"
                        elif "File changed after collection" in str(exc):
                            result = "mismatch"
                        else:
                            result = "undecodable"
                        logs.event(_log, logging.WARNING, "verify", candidate=c["id"], result=result)
                    except Exception:  # noqa: BLE001, S110 - logging must never break a command
                        pass
                    if first_failure is None:
                        first_failure = exc
                    continue
                # Probe, hash and decoding matched: if an earlier check had
                # dropped the flag (file swapped and then restored), it goes back to True.
                if not c["output"]["verified"]:
                    c["output"]["verified"] = True
                    if c["state"] == "approved":
                        c["state"] = "verified"
                    ledger.save("verify", c)
                logs.event(_log, logging.INFO, "verify", candidate=c["id"], result="ok")
                checked.append(
                    {
                        "id": c["id"],
                        "media": info,
                        "hd": min(info["width"], info["height"]) >= 1080,  # noqa: PLR2004 - short side of 1080p, the usual floor for "HD"
                    }
                )
        if first_failure is not None:
            raise first_failure
        # `entrega/` is a derived layer: rebuilding it can never fail the check of the
        # canonical files. If the system does not allow linking/copying, it becomes a warning.
        from getbrolls import delivery as delivery_module

        try:
            delivery_module.build_delivery(args.project, ledger=ledger, for_human=lambda: _flow_next(ledger, rules))
        except (ValueError, OSError) as exc:
            record_warning(
                "DELIVERY_LINK_FAILED",
                f"The files are intact, but I could not rebuild entrega/: {exc}",
            )
        return {"verified": checked, "count": len(checked)}
    if cmd == "preview" and args.scan:
        if args.start is not None or args.end is not None:
            raise ValueError(
                "--scan sweeps the whole video: do not combine it with --start/--end. "
                "Choose the range afterwards, looking at the sweep."
            )
        if args.reference_only:
            raise ValueError("--scan needs the working media; do not use it with --reference-only.")

    if cmd == "approve":
        chosen = list(args.candidate or [])
        if args.channel == "chat" and not (args.statement or "").strip():
            raise ValueError("Approval through the chat requires --statement with the exact sentence the person said.")
        if args.all and chosen:
            raise ValueError("Use --all alone or --candidate ID (repeating the flag), never both together.")
        if args.all and (args.start is not None or args.end is not None):
            raise ValueError("--all approves the ranges already chosen; do not use --start/--end.")
        if not args.all and not chosen:
            raise ValueError(
                "Give --candidate ID (repeat the flag for several), or use --all for every candidate with a preview."
            )
        if len(chosen) > 1 and (args.start is not None or args.end is not None):
            raise ValueError("--start/--end apply to a single candidate; approve one at a time to change the range.")
        if args.all:
            return approve_all(ledger, args, rules)
        if len(chosen) > 1:
            return approve_all(ledger, args, rules, only=chosen)
        args.candidate = chosen[0]
    if cmd == "reject":
        # `--candidate` is repeatable: `argparse` hands over a list even with a single ID.
        chosen = list(args.candidate or [])
        if len(chosen) > 1:
            return reject_all(ledger, chosen, getattr(args, "reason", None))
        args.candidate = chosen[0]
    c = ledger.get(args.candidate)
    if not allowed(c, rules) and cmd in ("preview", "approve", "permit", "access", "fetch"):
        raise ValueError("Asset blocked by the user's current rules.")
    if cmd == "preview" and getattr(args, "option", None):
        if args.scan:
            raise ValueError("--option selects one interval of this recording. Use --start and --end, not --scan.")
        from .fragment_search import select_preview_option

        c = select_preview_option(ledger, c, args.option)
    if cmd == "remember":
        from getbrolls.memory import remember

        return remember(ledger, c, args.decision, args.reason, args.by)
    if cmd == "preview" and args.scan:
        return scan_candidate(ledger, c, config)
    if cmd in ("preview", "approve"):
        if cmd == "preview" and not args.reference_only:
            from .broadcasts import preview_window, refresh_working_item

            refresh_working_item(ledger, c)
            args.start, args.end = preview_window(c, args.start, args.end)
        # `--reference-only` asks for no media at all: it is the static poster of a video that
        # the source does not allow downloading. Requiring a range here would force inventing one.
        reference_without_range = cmd == "preview" and args.reference_only and args.start is None and args.end is None
        # `approve --candidate ID` alone confirms the range the person just
        # saw in the preview: requiring `--start/--end` again would force retyping what is already
        # recorded, and a typo would erase the preview they approved.
        approving_current = cmd == "approve" and args.start is None and args.end is None
        if approving_current:
            pass
        elif c.get("media", {}).get("kind") != "image" and not reference_without_range:
            if args.start is None or args.end is None:
                raise ValueError(
                    "Video requires --start and --end. If the source does not release the clip, use "
                    "`--reference-only` alone and I generate only the static poster."
                )
            set_segment(c, args.start, args.end)
        elif args.start is not None or args.end is not None:
            raise ValueError("A static image needs no source range.")
    # Defaults for the audit-trail fields the elif branches below fill in;
    # only used after the shared save at the end of this function, for logging.
    permit_route = None
    permit_preset_name = None
    preview_mode = None
    approval_invalidated = False
    if cmd == "approve":
        approve(c, args.by, args.channel, args.statement)
    elif cmd == "access":
        from .broadcasts import record_access

        record_access(ledger, c, args.by, args.evidence)
    elif cmd == "permit":
        preset = getattr(args, "preset", None)
        if preset and (args.declaration or args.declared_by or args.declaration_text):
            raise ValueError(
                "--preset records the source's generic conditions; do not combine it with "
                "a responsibility declaration. Choose one of the two."
            )
        if preset:
            # The preset never becomes a license: it says what the source usually requires and says to
            # check the item's page. Whoever signs stays responsible, and `fetch`
            # still requires the human approval.
            evidence = PERMIT_PRESETS[preset]["text"]
            if args.evidence is not None:
                if not args.evidence.strip():
                    raise ValueError("Evidence cannot be empty.")
                evidence += " | Verified by the requester: " + args.evidence.strip()
            c["rights"]["basis"] = "per_item_evidence"
            permit_route, permit_preset_name = "preset", preset
        elif args.declared_by or args.declaration_text:
            name = (args.declared_by or "").strip()
            text = (args.declaration_text or "").strip()
            _check_declared_by(name)
            if len(text) < 20:  # noqa: PLR2004 - matches the "20 characters or more" message below
                raise ValueError("--declaration-text needs the person's literal sentence, with 20 characters or more.")
            evidence = "User declaration by " + name + ": " + text
            c["rights"]["basis"] = "user_declaration"
            c["rights"]["responsible_person"] = name
            c["rights"]["declaration_channel"] = "chat"
            permit_route = "declaration"
        elif args.declaration:
            rights = rules["copyright"]
            if rights["mode"] != "user_declaration":
                raise ValueError("The user must set up their declaration in RULES.md first.")
            evidence = "User declaration by " + rights["responsible_person"] + ": " + rights["declaration"]
            c["rights"]["basis"] = "user_declaration"
            c["rights"]["responsible_person"] = rights["responsible_person"]
            permit_route = "declaration"
        else:
            if args.evidence is None:
                raise ValueError(
                    "State the usage conditions: --evidence TEXT, or "
                    '--declared-by NAME --declaration-text "the person\'s sentence".'
                )
            if not args.evidence.strip():
                raise ValueError("Evidence cannot be empty.")
            evidence = args.evidence
            c["rights"]["basis"] = "per_item_evidence"
            permit_route = "evidence"
        c["rights"]["status"] = "permitted"
        c["rights"]["evidence"].append(evidence)
    elif cmd == "reject":
        mark_rejected(c, getattr(args, "reason", None))
    elif cmd == "preview":
        context_before = signature(c)
        _acquire_preview_source(ledger, c, args, config)
        if c.get("local_path") and not args.reference_only:
            from .previewing import prepare_preview

            prepare_preview(ledger, c, args.start, args.end, config)
            if c["approval"]["status"] == "approved" and c["approval"].get("signature") == signature(c):
                c["state"] = "verified" if c["output"].get("verified") else "approved"
            else:
                c["state"] = "rejected" if c["approval"]["status"] == "rejected" else "awaiting_approval"
            preview_mode = "image" if c.get("media", {}).get("kind") == "image" else "cut"
        else:
            c["preview"]["warning"] = "Static reference only; the animated clip requires an authorized local original."
            c["state"] = "reference_only"
            # Without an image file nobody decides anything, and `status` does not even count the item
            # as having a preview. The source's public thumbnail is enough for that.
            poster = reference_poster(ledger, c)
            if args.reference_only and not poster and not c["preview"].get("embed_url"):
                # Raised before the save: the candidate keeps its earlier state.
                raise ValueError(
                    "No static reference could be made: the source offers no public thumbnail or embed. "
                    "Nothing was changed."
                )
            preview_mode = "reference_only"
        if c["preview"].get("warning"):
            record_warning("PREVIEW_LIMITATION", c["preview"]["warning"])
        if args.narration is not None:
            c["narration"] = args.narration
        if args.reason is not None:
            c["match"]["reason"] = args.reason
        if context_before != signature(c):
            c["approval"] = {
                "status": "pending",
                "by": None,
                "at": None,
                "revision": None,
            }
            c.pop("review", None)
            c["state"] = "awaiting_approval" if c.get("local_path") else "reference_only"
            approval_invalidated = True
    elif cmd == "fetch":
        _fetch_started_at = time.monotonic()
        from .broadcasts import refresh_working_item, require_access

        refresh_working_item(ledger, c)
        require_access(ledger, c)
        require_fetch(c)
        src = c.get("local_path")
        temp = None
        if src:
            if digest(src) != c["local_sha256"]:
                raise ValueError("Local original changed: import it again and approve the new version.")
        else:
            # Re-resolve from the provider to refresh temporary variant URLs.
            fresh = providers.refresh(c)
            if c["provider"] in ("loc", "dvids", "europeana", "nara"):
                c.update(fresh)
                ledger.save("fetch-refresh", c)
                require_fetch(c)
            if c["provider"] == "ec_audiovisual":
                c.update(fresh)
                ledger.save("fetch-refresh", c)
                require_access(ledger, c)
                require_fetch(c)
            url = fresh.get("media_url") if fresh.get("acquisition", {}).get("method") == "https" else None
            if not url:
                raise ValueError(
                    "This source did not make a file available through an allowed transport; "
                    f"run first: preview --candidate {c['id']} --start ... --end ..."
                )
            from getbrolls.http import download

            temp = ledger.root / "previews" / ("download-" + id_stem(c["id"]) + ".part")
            download(url, temp)
            src = temp
        if c.get("media", {}).get("kind") == "image":
            rel = "clips/" + id_stem(c["id"]) + f"-r{c['segment']['revision']}" + Path(src).suffix.lower()
            dest = ledger.root / rel
            if dest.exists():
                raise ValueError(_already_collected(rel))
            from .media import copy_image

            copy_image(src, dest)
            c["output"] = {"path": rel, "sha256": digest(dest), "verified": True}
            c["state"] = "verified"
            ledger.save(cmd, c)
            render(ledger)
            logs.event(
                _log,
                logging.INFO,
                "fetch",
                candidate=c["id"],
                kind="remote" if temp else "local",
                bytes=_safe_size(dest),
                sha256_prefix=_sha256_prefix(c["output"]["sha256"]),
                ms=round((time.monotonic() - _fetch_started_at) * 1000),
            )
            return c
        rel = "clips/" + id_stem(c["id"]) + f"-r{c['segment']['revision']}.mp4"
        # The delivered file is born read-only (delivery._freeze freezes the shared
        # inode): without this check ffmpeg would fail on permissions, without saying
        # why. Refusing here, before spending the source, explains what to do.
        if (ledger.root / rel).exists():
            if temp:
                temp.unlink(missing_ok=True)
            raise ValueError(_already_collected(rel))
        try:
            offset = c.get("local_start_s", 0)
            start = c["segment"]["start_s"] - offset
            end = c["segment"]["end_s"] - offset
            from .social import SEGMENT_END_SLACK_S

            # A section that ends at the video's last second comes back slightly shorter.
            slack = SEGMENT_END_SLACK_S if (c.get("acquisition") or {}).get("method") == "yt-dlp" else 0.1
            if start < 0 or (c.get("local_duration_s") is not None and end > c["local_duration_s"] + slack):
                raise ValueError("Generate a new preview for this range before collection.")
            cut(src, ledger.root / rel, start, end)
        finally:
            if temp:
                temp.unlink(missing_ok=True)
        c["output"] = {
            "path": rel,
            "sha256": digest(ledger.root / rel),
            "verified": True,
        }
        c["state"] = "verified"
        c["output_media"] = probe(ledger.root / rel)
    # The journal tells the decision said in the chat apart from the one signed through the Storyboard.
    ledger.save("approve-chat" if cmd == "approve" and args.channel == "chat" else cmd, c)
    render(ledger)
    try:
        if cmd == "approve":
            logs.event(
                _log,
                logging.INFO,
                "approve",
                candidate=c["id"],
                channel=args.channel,
                revision=c["segment"]["revision"],
                by_present=bool((args.by or "").strip()),
                statement_present=bool((args.statement or "").strip()),
            )
        elif cmd == "permit":
            logs.event(_log, logging.INFO, "permit", candidate=c["id"], route=permit_route, preset=permit_preset_name)
        elif cmd == "reject":
            rejection = c.get("rejection") or {}
            logs.event(
                _log,
                logging.INFO,
                "reject",
                candidate=c["id"],
                had_review=bool(rejection.get("invalidated_review")),
                reason_present=bool(rejection.get("reason")),
                output_cleared=True,
            )
        elif cmd == "preview":
            if approval_invalidated:
                logs.event(
                    _log,
                    logging.INFO,
                    "approval_invalidated",
                    candidate=c["id"],
                    reason="segment_changed",
                    revision=c["segment"]["revision"],
                )
            logs.event(
                _log,
                logging.INFO,
                "preview",
                candidate=c["id"],
                start_s=c["segment"]["start_s"],
                end_s=c["segment"]["end_s"],
                revision=c["segment"]["revision"],
                mode=preview_mode,
            )
        elif cmd == "fetch":
            logs.event(
                _log,
                logging.INFO,
                "fetch",
                candidate=c["id"],
                kind="remote" if temp else "local",
                bytes=_safe_size(ledger.root / c["output"]["path"]) if c["output"].get("path") else None,
                sha256_prefix=_sha256_prefix(c["output"].get("sha256")),
                ms=round((time.monotonic() - _fetch_started_at) * 1000),
            )
    except Exception:  # noqa: BLE001, S110 - logging must never break a command
        pass
    if cmd == "preview":
        # Absolute paths for the agent to open the exact files the Storyboard shows.
        # They live only in this response, never in the manifest.
        return {**c, "files": preview_files(ledger, c)}
    return c


def _record_still_size(candidate, path):
    """Measured still size. A one-frame probe is not duration or frame rate."""
    measured = probe(path)
    candidate["media"]["width"] = measured.get("width")
    candidate["media"]["height"] = measured.get("height")


def _acquire_preview_source(ledger, c, args, config):
    """Download the working file for a preview. A still has no interval to cap."""
    if args.reference_only or c["provider"] == "local":
        return
    from .broadcasts import refresh_working_item, require_access

    refresh_working_item(ledger, c)
    require_access(ledger, c)
    from . import catalogs

    if c["provider"] in catalogs.NAMES:
        c.update(catalogs.refresh(c))
        if not c.get("media_url") or c["acquisition"]["status"] != "available":
            raise ValueError(c["acquisition"].get("restriction") or "Catalog original is unavailable.")
    if (c.get("media") or {}).get("kind") == "image":
        path = c.get("local_path")
        if path and Path(path).is_file() and c.get("local_sha256") and digest(path) == c["local_sha256"]:
            _record_still_size(c, path)
            return
        from .acquisition import cache_direct_media

        cached = cache_direct_media(ledger, c)
        c["local_path"] = str(Path(cached).resolve())
        c["local_sha256"] = digest(c["local_path"])
        _record_still_size(c, c["local_path"])
        return
    # Video without --start/--end already stopped earlier, in the `preview`/`approve` guard.
    asked = args.end - args.start  # pyright: ignore[reportOptionalOperand]
    if asked > float(config["max_seconds"]) + CAP_EPSILON:
        raise ValueError(
            f"A {asked:g} s clip exceeds the preview ceiling: GB_PREVIEW_MAX_SECONDS "
            f"is {config['max_seconds']} s. Shorten the range, or raise the "
            "variable if you really need a longer preview."
        )
    from .acquisition import prepare_source

    prepare_source(ledger, c, args.start, args.end)


def reference_poster(ledger, c):
    """Materializes the reference's static poster: the source's thumbnail, or the 1st local frame.

    It does not download the video and does not choose a range: it only ensures there is an
    image file for the person to look at (and for `status` to count as a preview). Failing here is
    acceptable — it becomes a warning, not an error, because the reference stays valid without an image.
    """
    from .media import image_preview

    if c["preview"].get("poster_path"):
        return c["preview"]["poster_path"]
    stem = id_stem(c["id"]) + "-ref"
    previews = ledger.root / "previews"
    previews.mkdir(parents=True, exist_ok=True)
    source = c.get("local_path")
    temp = None
    try:
        if not source:
            url = (c.get("preview") or {}).get("poster_url")
            if not url:
                record_warning(
                    "REFERENCE_POSTER_MISSING",
                    "The source offered no public thumbnail; the reference stays without an image.",
                )
                return None
            from .http import download

            temp = previews / (stem + ".part")
            temp.unlink(missing_ok=True)
            download(url, temp, max_bytes=32 * 1024 * 1024)
            source = temp
        result = image_preview(source, previews, stem)
    except (OSError, ValueError, RuntimeError) as error:
        record_warning(
            "REFERENCE_POSTER_MISSING",
            f"Could not build the static poster for this reference ({error}).",
        )
        return None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    c["preview"]["poster_path"] = result["poster_path"]
    return result["poster_path"]


def _already_collected(rel):
    """Same refusal for image and video: a cut of this revision already exists, and I do not overwrite it."""
    return (
        f"The final file already exists and was not overwritten: `{rel}`. This revision of the "
        "clip is already collected — run `verify` to check it, or generate a new "
        "preview (new `--start`/`--end`) if you want another cut."
    )


# Pages where yt-dlp reads title, channel and duration without downloading media. Instagram is
# left out: its route is the browser, and a loose request there only spends blocking.
METADATA_PROVIDERS = ("youtube", "tiktok")


def fill_remote_metadata(c):
    """Fills title, authorship and duration at `resolve` time, with a single request.

    Without this the candidate came in with `title: "TikTok · 7312…"`, `creator: null` and
    `duration_s: null`, and the C2 — "title, channel, duration" — had nothing to list.
    Nothing here is mandatory: the page may refuse, and the URL stays registered.
    """
    if c.get("provider") not in METADATA_PROVIDERS or not c.get("source_url"):
        return c
    from .social import metadata

    try:
        found = metadata(c["source_url"])
    except (ValueError, OSError):
        return c
    if found.get("title"):
        c["title"] = found["title"]
    # The public handle is what the person recognizes; the display name comes with it.
    name = found.get("creator") or found.get("handle")
    if name:
        c["creator"]["name"] = name
    if found.get("handle"):
        c["creator"]["handle"] = found["handle"]
    if found.get("creator_url"):
        c["creator"]["url"] = found["creator_url"]
    if found.get("duration_s"):
        c["media"]["duration_s"] = found["duration_s"]
    if found.get("limitations"):
        c["limitations"] = list(found["limitations"])
    return c


def preview_files(ledger, c):
    """Absolute paths of the preview artifacts that the Storyboard embeds for this item."""
    files = {}
    for key, name in (
        ("contact_sheet_path", "contact_sheet"),
        ("poster_path", "poster"),
        ("gif_path", "gif"),
    ):
        rel = c["preview"].get(key)
        files[name] = str((ledger.root / rel).resolve()) if rel else None
    files["review"] = str((ledger.root / "review.html").resolve())
    return files


# A source above this is already a whole event video/livestream: the clip exists, but
# finding where it is costs a lot, and it is worth warning before requesting media.
LONG_SOURCE_S = 1800

# Floating-point slack when comparing media times (start/end/duration) in seconds.
TIME_TOLERANCE_S = 0.1
# A loose "360" in the video's title or tags; `360p` and `1360` do not count.
_THREE_SIXTY = re.compile(r"(?<![0-9a-zA-Z])360(?![0-9a-zA-Z])", re.IGNORECASE)


def clamp_windows(windows, cap):
    """Shortens the suggested window to the preview ceiling: suggesting what `preview` refuses is worse than suggesting less.

    It only moves the end, in place: the window still starts where the source said the
    subject starts, and the `candidate_windows` key contract stays the same.
    """
    if not cap or cap <= 0:
        return windows
    for window in windows:
        if window["end_s"] - window["start_s"] > cap + CAP_EPSILON:
            window["end_s"] = round(window["start_s"] + cap, 3)
    return windows


LANGUAGE_NAMES = {"pt": "PT", "en": "EN", "es": "ES", "fr": "FR", "de": "DE", "it": "IT", "ja": "JA"}


def language_warning(probe, query):
    """Language warning: the person's sentence and the source's captions do not talk to each other."""
    from .inspecting import language_mismatch

    found = language_mismatch(probe, query)
    if not found:
        return None
    spoken, asked = found
    return (
        f"captions in {LANGUAGE_NAMES.get(spoken, spoken.upper())}, your --query is in "
        f"{LANGUAGE_NAMES.get(asked, asked.upper())}: translate the line into the source's language"
    )


def inspect_warnings(probe, query=None):
    """Warnings about the source itself — what usually turns into rework after the preview."""
    found = list(probe.get("subtitle_warnings") or [])
    language = language_warning(probe, query)
    if language:
        found.append(language)
    duration = probe.get("duration_s")
    if duration and float(duration) > LONG_SOURCE_S:
        found.append(f"long source: {round(float(duration) / 60)} min")
    haystack = " ".join([str(probe.get("title") or ""), *(probe.get("tags") or [])])
    if _THREE_SIXTY.search(haystack):
        found.append("360° video")
    downloaded = probe.get("downloaded_bytes")
    if downloaded:
        # This source has no metadata page: the analysis only exists because the file
        # came whole. Stating the price avoids repeating the bill without noticing.
        found.append(
            f"this source has no public metadata, so analyzing it required downloading the "
            f"whole file ({downloaded / (1024 * 1024):.1f} MB) to the private cache"
        )
    return found


def inspect_source(ledger, args, config=None):  # noqa: C901, PLR0912, PLR0915 - source URL, language, original-access and timed-caption checks
    """What the source already tells about itself, before choosing a range.

    On the normal route (a page yt-dlp reads) no media is requested: only metadata and
    captions. On a direct file source (NASA, Commons, stock libraries) there is no metadata
    to request: the duration only comes from the file, so `inspect` **downloads the whole
    file** once to the private cache — and says so, with the size, in the summary and
    in `warnings[]`.

    Read-only about decision and range on any route: with `--candidate`, the
    media field measured in the project is `media.duration_s` — no new approval,
    segment, preview or file in `clips/`. In the new catalogs, the detail also
    pins the original file; a changed context invalidates an already outdated approval.
    """
    from .acquisition import direct_media
    from .inspecting import candidate_windows, normalize_language

    language = getattr(args, "language", None)
    if language is not None:
        language = normalize_language(language)

    if args.max_windows is not None and not 1 <= args.max_windows <= 20:  # noqa: PLR2004 - matches the "--max-windows entre 1 e 20" message below
        raise ValueError("Use --max-windows between 1 and 20.")
    c = None
    if args.candidate:
        c = ledger.get(args.candidate)
        url = c.get("source_url")
        if not url and not direct_media(c) and not (c.get("provider") == "local" and c.get("local_path")):
            raise ValueError(
                "This candidate has no public URL to analyze; use `inspect --url` "
                "or import the local original with `resolve --file`."
            )
        source = c
    else:
        url = args.url
        if not (url or "").strip():
            raise ValueError("--url cannot be empty: give the source's public URL.")
        # `probe_remote` would resolve the same URL right below: resolving here costs no
        # extra request and reveals the direct file source before calling yt-dlp.
        from getbrolls import providers

        source = providers.resolve(url)
    if source.get("provider") == "archive" and source.get("acquisition", {}).get("status") == "unavailable":
        raise ValueError("Selected Archive.org file requires separate access; public inspection is unavailable.")
    from . import account_catalogs, broadcasts, catalogs

    broadcasts.prepare_inspection(ledger, source)

    if source.get("provider") in catalogs.NAMES:
        source = catalogs.refresh(source)
        if not direct_media(source):
            raise ValueError(source["acquisition"].get("restriction") or "Catalog original is unavailable.")
    if direct_media(source) or (source.get("provider") == "local" and source.get("local_path")):
        # NASA, Commons and the stock libraries publish the file; `source_url` is the
        # item's page, and yt-dlp answers "Unsupported URL" for it. The duration comes from
        # ffprobe of the file itself, and captions do not exist on this route.
        probe = probe_direct(ledger, source, url)
        if source.get("provider") in ("archive", *catalogs.NAMES):
            probe["subtitles"] = catalogs.inspect_captions(source)
            probe["subtitle_langs"] = ["und"] if probe["subtitles"] else []
            probe["subtitle_langs_total"] = len(probe["subtitle_langs"])
            probe["description"] = source.get("catalog", {}).get("description") or ""
            if source.get("catalog"):
                probe["source_transcripts"] = catalogs.inspect_transcripts(source)
    else:
        probe = broadcasts.inspect_remote(
            source, url, ledger.root.parent / ".getbrolls-sources", **({"language": language} if language else {})
        )
    probe["query_language"] = language
    cap = float((config or {}).get("max_seconds") or 0)
    still = (source.get("media") or {}).get("kind") == "image"
    windows = [] if still else clamp_windows(candidate_windows(probe, args.query, args.max_windows or 3), cap)
    if c is not None and (probe["duration_s"] or c["provider"] in (*catalogs.NAMES, *account_catalogs.NAMES)):
        if c["provider"] in catalogs.NAMES:
            # Pin the detail-selected file before a later preview can reuse this cache.
            # A changed source context invalidates approval through catalog refresh.
            c.update(source)
        # A measured duration lets `set_segment` refuse intervals beyond the source.
        c["media"]["duration_s"] = probe["duration_s"]
        if c["provider"] in ("archive", *catalogs.NAMES, *account_catalogs.NAMES):
            c["media"].update(width=probe.get("width"), height=probe.get("height"))
        ledger.save("inspect", c)
    logs.event(
        _log,
        logging.INFO,
        "inspect",
        candidate=c["id"] if c is not None else None,
        windows=len(windows),
        source=_inspect_windows_source(windows),
    )
    return {
        # Verdict first, as in the other commands: how many windows and which is the best.
        "summary": {
            "line": f"Inspected the selected still image: {probe.get('width')} x {probe.get('height')}. No duration, frame rate, speech or temporal windows are inferred.",
            "next": "Generate preview and actually view the image before recording its place/visual match; rights and human approval remain separate.",
        }
        if still
        else inspect_summary(windows, probe, cap, args.query),
        "warnings": (
            ["Inspection downloaded the complete selected image to the private working cache."]
            if probe.get("downloaded_bytes")
            else []
        )
        if still
        else inspect_warnings(probe, args.query),
        "candidate": c["id"] if c is not None else None,
        "url": url,
        "title": probe.get("title"),
        "duration_s": probe["duration_s"],
        "chapters": probe["chapters"],
        "subtitle_langs": probe["subtitle_langs"],
        "subtitle_langs_total": probe.get("subtitle_langs_total", len(probe["subtitle_langs"])),
        "query_language": language,
        "original_lang": probe.get("original_lang"),
        "obtained_subtitle_langs": [
            code for code, entry in (probe.get("subtitles") or {}).items() if entry.get("cues")
        ],
        "subtitle_tracks": list(probe.get("subtitle_tracks") or []),
        "limitations": list(probe.get("limitations") or []),
        "candidate_windows": windows,
        **({"representation_status": probe["representation_status"]} if "representation_status" in probe else {}),
        **({"source_transcripts": probe["source_transcripts"]} if "source_transcripts" in probe else {}),
    }


def probe_direct(ledger, source, url=None):
    """The same contract as `social.probe_remote`, read from the source's direct file.

    No chapters and no captions: an mp4 served by URL brings neither. What
    it brings is the real duration, which is what separates the window from the guess.
    """
    from .acquisition import cache_direct_media

    local = source.get("provider") == "local"
    path = source.get("local_path") if local else cache_direct_media(ledger, source)
    if local and digest(path) != source.get("local_sha256"):
        raise ValueError("Local original changed; resolve the current file before inspecting it.")
    info = probe(path)
    duration = None if (source.get("media") or {}).get("kind") == "image" else info.get("duration_s")
    try:
        downloaded = Path(path).stat().st_size
    except OSError:
        downloaded = 0
    return {
        # Analyzing this source cost the whole file; whoever reads the summary needs to know.
        "downloaded_bytes": 0 if local else downloaded,
        "url": url or source.get("source_url") or source.get("media_url"),
        "title": source.get("title"),
        "duration_s": float(duration) if duration else None,
        "width": info.get("width"),
        "height": info.get("height"),
        "chapters": [],
        "subtitle_langs": [],
        "subtitle_langs_total": 0,
        "description": "",
        "tags": [],
        "subtitles": {},
        "limitations": [],
    }


def _clock(seconds):
    total = round(float(seconds or 0))
    return f"{total // 60}:{total % 60:02d}"


def _has_cues(probe):
    """Did any captions actually arrive, with lines inside? Announcing a language is not having captions."""
    return any((entry or {}).get("cues") for entry in (probe.get("subtitles") or {}).values())


def inspect_summary(windows, probe, cap=0.0, query=None):
    """`{line, next}` in English: how many windows came out, which is the best and what to do with it."""
    # Without this, "no window matched" looks like an answer about the source's content
    # when what happened was the sentence and the captions being in different languages.
    mismatch = language_warning(probe, query)
    if not windows:
        return {
            "line": "The source gave no chapters, captions or time markers: I have nowhere to start."
            + (f" Warning: {mismatch}." if mismatch else ""),
            "next": "Run `preview --scan` to see the grid of the whole video and choose the clip by looking.",
        }
    best = windows[0]
    found = best["score"] > 0
    # A clock window without a single line read: these are evenly spaced points, and
    # calling them a "starting point" would make it look like someone read the video.
    blind = not found and not _has_cues(probe) and best.get("source") == "even_spacing"
    where = f"{_clock(best['start_s'])}–{_clock(best['end_s'])}"
    if found:
        middle = f"The closest to what you asked for is at {where}"
    elif blind:
        middle = (
            f"No captions obtained for this source: I read no lines, and {where} is only "
            "an evenly spaced point on the clock, not a found clip"
        )
    else:
        middle = f"None matched the sentence, so the first is only a starting point: {where}"
    line = (
        f"Analyzed the source and set aside {_count(len(windows), 'window', 'windows')}. "
        + middle
        + (f" ({best['source']})." if best.get("source") else ".")
    )
    if probe.get("duration_s"):
        line += f" The video is {_clock(probe['duration_s'])} long."
    if cap:
        # The window already comes cut at the ceiling; stating the ceiling avoids asking for a range that
        # `preview` would refuse right after.
        line += f" The preview accepts at most {cap:g} s at a time (GB_PREVIEW_MAX_SECONDS)."
    for warning in inspect_warnings(probe, query):
        line += f" Warning — {warning}."
    return {
        "line": line,
        "next": (
            f"Confirm by looking: `preview --start {best['start_s']} --end {best['end_s']}`"
            if found
            else "Confirm before downloading: `preview --scan` shows the grid of the whole "
            f"video, or generate the preview of {where} and look at the contact sheet."
        ),
    }


def _scan_note(start, end, duration, ceiling, has_segment=False):
    """Sentence in English saying which part of the source went into the grid, and why.

    `start`/`end` are source time, the same numbers as the labels: saying "the
    first N s" when the working media starts at minute 2 would send the person
    looking in the wrong place.
    """
    span = end - start
    ignored = (
        " The sweep ignores the range already chosen on this candidate: it is "
        "exploratory, it neither defines nor invalidates a segment."
        if has_segment
        else ""
    )
    if end >= duration - TIME_TOLERANCE_S and start <= TIME_TOLERANCE_S:
        return f"Downloaded and swept the whole video ({span:.0f} s) to build the grid." + ignored
    if span >= float(ceiling) - 0.1 and duration > float(ceiling):
        return (
            f"Swept from {_clock(start)} to {_clock(end)} ({span:.0f} s) of a "
            f"{duration:.0f} s video: the GB_SCAN_MAX_SECONDS ceiling is {int(ceiling)} s. To "
            "see the rest, raise the ceiling or sweep the candidate again after choosing "
            "a clip." + ignored
        )
    return (
        f"Swept from {_clock(start)} to {_clock(end)} ({span:.0f} s) of a "
        f"{duration:.0f} s video: the working media I have here does not cover the rest. The "
        "grid labels are source time, not the downloaded file's." + ignored
    )


def _register_hit(ledger, c, known):
    """Save a new search hit; a known id keeps the record registered earlier and is listed in `known`."""
    added, registered = ledger.add_hit(c)
    if not registered:
        ledger.save("search", added)
    elif added["id"] not in known:
        known.append(added["id"])
    return added


def _select_catalog_file(c):
    """Search rows of keyed catalogs carry no file; select it the way `inspect` does."""
    from . import catalogs
    from .acquisition import direct_media

    if c["provider"] not in catalogs.NAMES or c.get("media_url"):
        return
    fresh = catalogs.refresh(c)
    if not direct_media(fresh):
        raise ValueError(fresh["acquisition"].get("restriction") or "Catalog original is unavailable.")
    c.update(fresh)


def scan_candidate(ledger, c, config):  # noqa: C901 - existing size; contact-sheet setup with one branch per cache/state check
    """Low-resolution contact sheet of the whole video; does not choose any range."""
    from .media import scan_sheet

    if c.get("media", {}).get("kind") == "image":
        raise ValueError("A static image has nothing to sweep; generate the normal preview.")
    # A scan does not need a manual `inspect` first.
    _select_catalog_file(c)
    duration = c["media"].get("duration_s")
    if not duration and c["provider"] != "local":
        from .acquisition import direct_media

        if direct_media(c):
            # Direct file source: yt-dlp does not read its page, but ffprobe reads
            # the file — and it is the same file the sweep will use right after.
            probe_data = probe_direct(ledger, c)
        else:
            from .social import probe_remote

            # A scan needs only duration; avoid obtaining unrelated subtitle text.
            probe_data = probe_remote(c["source_url"], langs=(), cache=ledger.root.parent / ".getbrolls-sources")
        duration = probe_data["duration_s"]
        if duration:
            c["media"]["duration_s"] = duration
    if not duration:
        raise ValueError("Unknown duration: run `inspect --candidate " + c["id"] + "` before sweeping.")
    duration = float(duration)
    # The ceiling applies to the real duration: asking 900 s of a 126 s video makes the source
    # return less than requested, and the grid would be labeled with times that do not exist.
    span = min(duration, float(config["scan_max_seconds"]))
    if c["provider"] != "local":
        from .acquisition import prepare_source

        # `tolerant`: sweeping the whole video cannot fail because the source delivered
        # a few seconds less than it announced.
        prepare_source(ledger, c, 0, span, tolerant=True)
    source = c.get("local_path")
    if not source:
        raise ValueError("The sweep needs the working media; this source only allows a static reference.")
    offset = c.get("local_start_s", 0)
    stem = id_stem(c["id"])
    # Working-file time for ffmpeg; source time in the labels.
    local_start = max(0, -offset)
    # The grid is measured by what exists in the working file, not by what was requested:
    # otherwise the last frames come empty and the labels point at nothing.
    available = c.get("local_duration_s")
    if available is None:
        from .media import probe as probe_media

        available = probe_media(source).get("duration_s")
    if available:
        span = min(span, max(0.0, float(available) - local_start))
    if span <= 0:
        raise ValueError("The working media has no frames to sweep; generate a preview of the clip you care about.")
    result = scan_sheet(
        source,
        ledger.root / "previews",
        stem,
        local_start,
        span,
        source_offset=offset,
    )
    # `scan` stays out of `preview`/`segment`: sweeping neither decides nor invalidates anything.
    # The labels come out in source time, and that same clip is what the note describes.
    covered_start = float(offset) + local_start
    covered_end = covered_start + span
    capped = span < duration - 0.1
    c["scan"] = {
        **result,
        "capped": capped,
        "duration_s": duration,
        # Source clip the grid covers, on the same clock as `frame_times_s`.
        "start_s": round(covered_start, 3),
        "end_s": round(covered_end, 3),
        # What actually went into the grid, in seconds of downloaded media.
        "downloaded_seconds": round(span, 3),
        "note": _scan_note(
            covered_start,
            covered_end,
            duration,
            config["scan_max_seconds"],
            has_segment=c["segment"]["start_s"] is not None,
        ),
    }
    ledger.save("preview", c)
    render(ledger)
    logs.event(
        _log,
        logging.INFO,
        "preview",
        candidate=c["id"],
        start_s=c["scan"]["start_s"],
        end_s=c["scan"]["end_s"],
        revision=c["segment"]["revision"],
        mode="scan",
    )
    return {
        **c,
        # Same contract as the other `preview` routes: absolute path of everything that
        # exists to look at, not only of the freshly generated sweep.
        "files": {**preview_files(ledger, c), "scan": str((ledger.root / result["scan_path"]).resolve())},
    }
