"""Human next step: a ladder rung becomes a ready command, without guesswork.

`status`, `brief` and `deliver` read the same ladder, so the person hears the
same sentence in any command. Nothing here writes: the function receives the state already read and
returns text and command. When only the human has the value (name of the approver, sentence
said, real evidence), the command carries the slot in CAPITALS for them to fill in.
"""

import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scripts" / "gb.py"

# Rungs with their own command, from the top of the ladder to the bottom.
STEPS = (
    "init-brief",
    "brief-invalid",
    "format",
    "search",
    "inspect",
    "preview",
    "approve",
    "serve-board",
    "import-review",
    "permit",
    "fetch",
    "verify",
    "deliver",
)

# One command per rung; `{project}` and `{candidate}` come in already quoted.
TEMPLATES = {
    "init-brief": "init-brief --project {project}",
    "brief-invalid": "brief --validate --project {project}",
    "format": "review --project {project}",
    "search": "search --project {project} --query SEARCH_TERMS --intent literal",
    "inspect": ("inspect --project {project} --candidate {candidate} --query NARRATION_OR_TARGET"),
    "preview": ("preview --project {project} --candidate {candidate} --start 0 --end 5"),
    # Explicit IDs, never `--all`: "I approved all" means "the ones you
    # showed me", and only whoever showed them knows which they were. Repeat `--candidate` per item.
    "approve": (
        "approve --project {project} --candidate {candidate} --by NAME --channel chat "
        '--statement "EXACT SENTENCE THEY SAID"'
    ),
    # Board route: it brings up the server by itself and returns the URL; the import afterwards
    # needs no file path, because the page writes inside the project.
    "serve-board": "serve --project {project} --background",
    "import-review": "import-review --project {project} --by NAME",
    "permit": "permit --project {project} --candidate {candidate} --evidence REAL_EVIDENCE",
    "fetch": "fetch --project {project} --candidate {candidate}",
    "verify": "verify --project {project}",
    "deliver": "deliver --project {project}",
}


def command_for(step, project, candidate=None):
    """Absolute command for this rung: the skill's CLI and the same `--project` the caller uses.

    The path goes as it came (already absolute in `status`), without `resolve()`: that way
    `do.command` and `payload["project"]` agree even with a symbolic link in between.
    """
    template = TEMPLATES.get(step)
    if template is None:
        return None
    return f'python3 "{CLI}" ' + template.format(
        project=shlex.quote(str(project)),
        candidate=shlex.quote(candidate) if candidate else "ID",
    )


def _counts(state):
    keys = (
        "candidates",
        "previews",
        "pending",
        "rejected",
        "approved",
        "permitted",
        "delivered",
        "verified",
    )
    return {key: (state.get("counts") or {}).get(key, 0) for key in keys}


def flow_complete(state, counts):
    """Has every approved item become a checked file and is it already in `entrega/`?

    That is the state the person calls "done". A candidate without a preview that nobody
    decided does not count: it is the agent's draft, not the human's pending work. An item
    **with a preview** and no decision does count, and blocks: the person saw that frame and still
    said nothing about it. Calling that "flow complete" would erase the mandatory
    stop of human review, which is this skill's central guard.
    """
    approved = counts["approved"]
    if not approved or counts["pending"]:
        return False
    return (
        counts["permitted"] >= approved
        and counts["delivered"] >= approved
        and counts["verified"] >= counts["delivered"]
        and not state.get("undelivered")
    )


def leftovers(state, counts):
    """Candidates without a preview and without a decision: they become an aside, never the next step.

    Whoever has a preview and is still undecided stays **out** of this count: that is a
    pending human decision, and becomes its own rung — never an "ignore if you like".
    """
    value = state.get("undecided")
    if value is None:
        value = counts["candidates"] - counts["approved"] - counts["rejected"] - counts["pending"]
    return max(0, int(value))


def _graphics_delivery_action(state):
    if state.get("graphics_undelivered"):
        return _action(
            "deliver",
            "Approved graphics are ready to organize in entrega/ with timing and editable sources.",
            "There are approved graphics to organize in `entrega/` with `deliver`: Full HD clip, "
            "timing and editable sources. An estimated approval stays a draft.",
            state,
        )
    if state.get("graphics_pending"):
        return _action(
            "graphics-review",
            "Graphics still need explicit timing, settled questions/material use, or human approval.",
            "There are graphics that still need action (explicit timing, questions, material use "
            "or human approval) before delivery. Do not treat the flow as complete.",
            state,
            command=None,
            blocking_human=True,
        )
    if state.get("ai_undelivered"):
        return _action(
            "deliver",
            "Approved AI coverage is ready for the shared handoff.",
            "There is approved AI coverage to organize in `entrega/` with `deliver`: video, separate voice-over and timing.",
            state,
        )
    if state.get("ai_pending"):
        return _action(
            "ai-review",
            "AI media, profile, timing, editorial approval or material use needs action.",
            "Check the AI coverage in the Storyboard: media, profile, timing, approval and usage conditions.",
            state,
            blocking_human=True,
        )
    if state.get("ai_present") and not (state.get("counts") or {}).get("candidates"):
        return _action(
            "done",
            "Current AI coverage is organized in entrega/; Resolve acceptance remains separate.",
            "The current AI coverage is organized in `entrega/`. Acceptance in Resolve stays separate.",
            state,
        )
    return None


def leftover_aside(count):
    """Sentence of the aside: whoever is left over does not become a task, only a footnote."""
    if not count:
        return ""
    noun = "candidate" if count == 1 else "candidates"
    verb = "is" if count == 1 else "are"
    return (
        f" {count} {noun} {verb} left without a decision; if you will not use them, reject them with "
        "`reject` — or ignore them, they block nothing."
    )


def _pending_preview(state, counts):
    """How many items still in play have no frame; a rejected one does not count."""
    value = state.get("pending_preview")
    if value is None:
        return counts["candidates"] - counts["previews"]
    return int(value)


def step_candidate(state, step):
    """Item this rung may name — never one from another stage, never a rejected one.

    Whoever reads the state hands over `candidates` with one id per rung. Without that map (old
    state), it falls back to the single `candidate` from before.
    """
    chosen = (state.get("candidates") or {}).get(step)
    return chosen or state.get("candidate")


def _action(step, why, for_human, state, url=None, blocking_human=False, command=None):  # noqa: PLR0913, PLR0917 - existing size; one field per key of the returned guidance-step dict
    return {
        "step": step,
        "why": why,
        "command": command if command is not None else command_for(step, state["project"], step_candidate(state, step)),
        "url": url,
        "for_human": for_human,
        "blocking_human": blocking_human,
    }


def _library_hint():
    """Library reminder only when it really exists; it never changes the command."""
    from . import library

    try:
        if library.enabled() and library.index_path().exists():
            return " I will check the library (`library --search`) for what already worked in other videos."
    except OSError:
        pass
    return ""


def _missing_beat_phrase(beat):
    """What to say about a beat without a candidate — without promising what the guard forbids.

    A literal beat has a named target: searching is the right step. An illustrative beat has no
    literal source at all, and offering "I will search for material" there pushes toward
    filler — the whole skill exists not to do that. In that case the real step
    is human: the fact is missing (entity, date, link) or the person's own material.
    """
    name = beat["id"]
    unavailable = list(beat.get("unavailable") or [])
    if unavailable:
        # Nothing here is a doubt about the clip: an API key is missing on this machine. Asking
        # for "the company, the date" would send the person to answer a question that is not theirs.
        from .brief import unavailable_phrase

        return f'Beat "{name}" is stopped by configuration, not by missing information. ' + unavailable_phrase(
            unavailable
        )
    if (beat.get("intent") or "literal") == "literal":
        return f'Beat "{name}" still has no material: I will search for it now and show you the options.'
    return (
        f'Beat "{name}" names nothing I can look for in a real source, and I '
        "will not take an approximate image to plug a hole. Tell me what is missing — the "
        "company, the date, the link, the person — or send me your own material for "
        "that clip. If none of that exists, this beat stays recorded as having no source."
    )


# How many stalled beats go into the list before it turns into "(+N)". The rest of the text
# takes three lines, so this ceiling keeps the whole message within eight lines.
MAX_BLOCKED_LISTED = 5


def _blocked_closing(many):
    fact = "those facts" if many else "what that fact is"
    files = "your own files for those clips" if many else "your own file for that clip"
    them = "them" if many else "it"
    return (
        f"Tell me {fact} — the name, the date, the company, the page link — or send me "
        f"{files}. Until that comes I search for nothing for {them}, because any "
        "image I chose would be my approximation, not what you meant."
    )


def blocked_beats_question(beats):
    """All stalled beats in a single question, never a promise to search.

    `blocked_reason` exists precisely because a fact is missing that the skill cannot
    invent. Answering "I will search" there is the filler this skill does not do.
    And quoting only the first stalled one makes the person answer a question, come back, and
    discover the next: the whole list comes at once, for them to resolve at once.
    """
    listed = list(beats)[:MAX_BLOCKED_LISTED]
    rest = len(beats) - len(listed)
    lines = [f'- "{beat["id"]}": {beat["reason"]}'.rstrip() for beat in listed]
    if rest:
        lines.append(f"- (+{rest} other stalled beat(s) in BRIEF.md)")
    head = (
        f'Beat "{listed[0]["id"]}" is stopped waiting for you:'
        if len(beats) == 1
        else f"{len(beats)} beats of the brief are stopped waiting for you:"
    )
    if len(beats) == 1:
        # A single one does not become a list: the running sentence reads better and says the same.
        return f"{head} {listed[0]['reason']} {_blocked_closing(False)}"
    return "\n".join([head, *lines, _blocked_closing(True)])


def blocked_beats_reason(beats):
    """`why` of the rung: how many stalled and which they are, without repeating the reasons."""
    names = ", ".join(f'"{beat["id"]}"' for beat in list(beats)[:MAX_BLOCKED_LISTED])
    rest = len(beats) - min(len(beats), MAX_BLOCKED_LISTED)
    if len(beats) == 1:
        return f"Beat {names} is stalled waiting for a fact only you have: {beats[0]['reason']}"
    return (
        f"{len(beats)} beats of the brief are stalled waiting for a fact only you have: "
        + names
        + (f" and {rest} more." if rest else ".")
    )


def board_url(state):
    """Real address of the Storyboard, and only when this session's server is up.

    `serve --background` falls back to a free port when the default one is taken, so a
    fixed address would lie. Without a server up there is no port to promise: whoever
    prints the right address is `serve` itself. Whoever reads the state fills in
    `board_url`; nothing is queried or written here.
    """
    url = state.get("board_url")
    return url if isinstance(url, str) and url else None


def _board_phrase(url):
    """How to talk about the board: with the live address, or promising what `serve` prints."""
    if url:
        return f"the Storyboard is already up at {url}"
    return (
        "I will bring up the Storyboard with `serve --background` and send you the address that "
        "this command prints (the port changes when the default one is taken)"
    )


def _approve_action(state, pending=0):
    """Human decision rung: board when the page exists, chat always."""
    board = bool(state.get("review_page"))
    url = board_url(state) if board else None
    return _action(
        "approve",
        (
            f"There are {pending} item(s) with a preview waiting for a person's decision."
            if pending
            else "No item approved: a person's explicit decision is missing."
        ),
        (
            f"Now it is up to you: {_board_phrase(url)}. Decide there and click “Save "
            "decisions” — they stay inside the project, just come back here and say "
            "“saved” and I run `import-review --by YOUR NAME`. If you prefer to settle it "
            "in the chat, tell me who approves and the exact sentence. Without that I collect nothing."
            if board
            else "Now it is up to you: open the Storyboard and save the decisions, or "
            "tell me here in the chat who approves and the exact sentence of the approval. Without that "
            "I collect nothing."
        ),
        state,
        url=url,
        blocking_human=True,
        # The command has to do what the rung says. Handing over `serve` under the
        # `approve` rung made the agent bring up a server thinking it was approving; the board
        # route stays in the sentence and in `url`, which is where it actually happens.
        command=None,
    )


def _done_action(state, counts):
    """End of flow: what is left without a decision comes as an aside, never as a task."""
    graphics_step = _graphics_delivery_action(state)
    if graphics_step:
        return graphics_step
    aside = leftover_aside(leftovers(state, counts))
    return _action(
        "done",
        "Every approved item is collected, permitted and verified." + aside,
        "Flow complete: all approved clips are collected, permitted, "
        "checked and organized in `entrega/`." + aside,
        state,
        command=None,
    )


def next_action(state):  # noqa: C901, PLR0911, PLR0912 - existing size; one branch/return per project state deciding the single next step
    """The only step that makes sense now, with the sentence to pass on without paraphrasing.

    `state` = {project, counts, format_pending, brief, review_page, board_url,
    rights_mode, candidate, duration_unknown, inspect_candidate}. `board_url` is only
    filled in when the Storyboard server is up. `brief` is None when the file does not even exist, `{"error": "..."}` when
    it exists but fails validation, and {beats, covered, missing[{id, search}],
    conflicts[]} when it is valid.
    """
    counts = _counts(state)
    brief = state.get("brief")
    conflicts = list((brief or {}).get("conflicts") or [])
    if brief is None and state.get("ai_present") and not counts["candidates"]:
        generated = _graphics_delivery_action(state)
        if generated:
            return generated
    if brief is None:
        return _action(
            "init-brief",
            "The project has no BRIEF.md yet, so nothing defines what to search for.",
            "Before searching for anything, we need the video's plan: run "
            "`/scenequarry-brief` for me to ask you the questions, or `init-brief` to "
            "create the template and fill it in by hand.",
            state,
        )
    if brief.get("error"):
        # The file exists and is wrong: fixing it is different from starting from scratch.
        return _action(
            "brief-invalid",
            f"BRIEF.md exists but failed validation: {brief['error']}",
            "The project's BRIEF.md has a problem I need you to resolve before "
            "I search: I will run the validation and tell you exactly which line to "
            "fix.",
            state,
        )
    # `review` only makes sense when something decided exists to review again; in an
    # empty project the format conflict becomes a warning attached to the search rung.
    if state.get("format_pending") or (conflicts and counts["approved"]):
        detail = f" Also: {conflicts[0]}" if conflicts else ""
        return _action(
            "format",
            "The editorial rules (or the brief) changed the target format of the items already decided.",
            "The target format changed, so the old approvals no longer hold for the "
            "new cut: generate the preview and the Storyboard again and tell me the decision before "
            "collecting." + detail,
            state,
            blocking_human=True,
        )
    missing = list(brief.get("missing") or [])
    # A pending human decision beats every agent work rung — including
    # "beat without a candidate". With a preview on the table waiting for someone to decide, sending
    # the agent to search more material pushes the person toward a bigger pile instead of the mandatory
    # stop of review, which is this skill's central guard. Only the format conflict
    # goes first, because it invalidates the very decision that would be made.
    if counts["pending"] > 0:
        return _approve_action(state, counts["pending"])
    blocked = list(brief.get("blocked") or [])
    if blocked:
        return _action(
            "brief-blocked",
            blocked_beats_reason(blocked),
            blocked_beats_question(blocked),
            state,
            blocking_human=True,
            command=None,
        )
    if missing:
        first = missing[0]
        return _action(
            "brief-search",
            f'Beat "{first["id"]}" of the brief still has no registered candidate.',
            _missing_beat_phrase(first),
            state,
            command=first.get("search") or command_for("search", state["project"]),
        )
    if not counts["candidates"]:
        graphics_step = _graphics_delivery_action(state)
        if graphics_step:
            return graphics_step
        warning = f" Before that, resolve: {conflicts[0]}" if conflicts else ""
        return _action(
            "search",
            "No candidate registered in the project yet."
            + (f" Pending conflict: {conflicts[0]}" if conflicts else ""),
            "There is no candidate in the project yet: I will search the sources and "
            "show you what came up." + _library_hint() + warning,
            state,
        )
    if flow_complete(state, counts):
        # The human state comes before the agent's draft: with the delivery ready and
        # checked, sending to inspect a discarded candidate would tell the person their
        # video was not finished when it was.
        return _done_action(state, counts)
    if _pending_preview(state, counts) > 0:
        if state.get("duration_unknown"):
            # Without knowing the duration, any range is a guess — and downloading the wrong clip
            # costs a request to the source. `inspect` answers that for free, before the preview.
            return _action(
                "inspect",
                "There is a candidate with no known duration: analyzing the source (chapters, "
                "captions, description times) says where to look before requesting media.",
                "Before generating a preview, I will analyze the source to learn the duration and at "
                "which minute what you asked for is — so the clip does not come from a guess.",
                state,
                command=command_for(
                    "inspect",
                    state["project"],
                    state.get("inspect_candidate") or step_candidate(state, "inspect"),
                ),
            )
        return _action(
            "preview",
            "There are candidates with no preview generated; without a preview nobody decides. The command's "
            "range only holds after `inspect`: the real one comes from what the source says "
            "(chapters/captions) and from what is seen in the contact sheet, never from a guess.",
            "I will generate the preview of the candidates that still have no frame, for you to see "
            "before deciding. Run `inspect` first if you do not yet know where the "
            "clip is: the `--start`/`--end` here is only a starting point, confirmed in the "
            "source's contact sheet before approving.",
            state,
        )
    if not counts["approved"]:
        return _approve_action(state)
    if counts["permitted"] < counts["approved"]:
        per_item = state.get("rights_mode", "per_item_evidence") == "per_item_evidence"
        return _action(
            "permit",
            "Approved items still without the real usage conditions recorded.",
            (
                "The right to use each approved clip still needs to be recorded: tell "
                "me the source's real condition (license, authorization, contact) and I "
                "record it."
                if per_item
                else "I will record the usage conditions of the approved items with the declaration already in RULES.md."
            ),
            state,
            blocking_human=per_item,
        )
    if counts["delivered"] < counts["permitted"]:
        return _action(
            "fetch",
            "Approved and permitted items still without the final cut in clips/.",
            "Everything is decided and permitted: I will collect the final cuts now.",
            state,
        )
    if counts["verified"] < counts["delivered"]:
        return _action(
            "verify",
            "Collected files still without an integrity check.",
            "I collected the cuts; I will check that all the files open and are intact.",
            state,
        )
    if state.get("undelivered"):
        # `brolls/` stores by hash; whoever opens the folder needs human names.
        return _action(
            "deliver",
            "There is a checked file that does not yet appear in entrega/, the folder the person opens.",
            "I will organize the checked clips in `entrega/`, one folder per beat, with "
            "the contact sheet and the origin of each one beside it — that is the folder you "
            "drag into the editor.",
            state,
        )
    return _done_action(state, counts)
