"""Storyboard review exchange. Human decisions never grant media usage rights."""

import copy
import hashlib
import json
import logging
import re
from pathlib import Path

from . import logs
from .models import approve, empty_output, now, signature

_log = logs.get(__name__.rsplit(".", 1)[-1])

ASSETS = Path(__file__).resolve().parents[2] / "assets"

# Schema version of the decisions JSON the Storyboard exports and `import_review` accepts.
REVIEW_TEMPLATE_VERSION = 2


# Decision fields that define the epoch: keys added later (channel, sentence)
# cannot invalidate an already exported board.
EPOCH_FIELDS = ("status", "by", "at", "revision")


def review_epoch(candidate):
    """Bind an exported decision to the approval/review it was based on."""
    approval = candidate["approval"]
    return hashlib.sha256(
        json.dumps(
            [
                {key: approval.get(key) for key in EPOCH_FIELDS},
                candidate.get("review"),
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()


def legacy_review_epoch(candidate):
    """Epoch as 2.3.x computed it: the whole `approval` dictionary.

    A board exported before 2.4 carries that value; accepting it on import avoids
    discarding human decisions already made only because the formula changed.
    """
    return hashlib.sha256(
        json.dumps([candidate["approval"], candidate.get("review")], sort_keys=True).encode()
    ).hexdigest()


def _one_primary_per_beat(changes, items, skip):
    """Two primary clips for one beat is ambiguous: keep both decisions, drop both marks."""
    updated = {c["id"]: c for c in changes}
    marked = {}
    for c in (updated.get(row["id"], row) for row in items):
        if (c.get("review") or {}).get("primary"):
            marked.setdefault(c.get("shot"), []).append(c)
    for shot, clips in marked.items():
        if len(clips) < 2:  # noqa: PLR2004 - one primary per beat is the rule itself
            continue
        for c in clips:
            if c["id"] in updated:
                c["review"].pop("primary", None)
        skip(
            shot,
            "primary_conflict",
            f"Beat {shot} had more than one primary clip; the decisions were kept and the primary "
            "mark was dropped. Mark one clip as primary and save again.",
        )


def project_id(ledger):
    # Stable when project folder is copied to another reviewer/computer.
    if "project_id" not in ledger.data:
        import uuid

        ledger.data["project_id"] = str(uuid.uuid4())
        ledger.save("project_identity")
    return ledger.data["project_id"]


def enhance(page, ledger, records):
    from .ai import review_records as ai_review_records
    from .graphics import alignment_review_records, graphics_review_records
    from .narration import narration_review_records

    ident = project_id(ledger)
    payload = (
        json.dumps(
            {
                "type": "getbrolls-review",
                "templateVersion": REVIEW_TEMPLATE_VERSION,
                "project": ident,
                "items": records,
                "graphics": graphics_review_records(ledger, ident),
                "alignment": alignment_review_records(ledger, ident),
                "narration": narration_review_records(ledger),
                "ai": ai_review_records(ledger, ident),
            },
            ensure_ascii=False,
        )
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    css = (ASSETS / "review.css").read_text(encoding="utf-8")
    js = (ASSETS / "review.js").read_text(encoding="utf-8")
    return page.replace("</style>", css + "</style>").replace(
        "</body>",
        "<script>window.GETBROLLS_REVIEW=" + payload + ";</script><script>" + js + "</script></body>",
    )


# Name `serve.py::save_review` writes: a clock stamp, and a numeric `-N`
# when two decisions fall in the same second. No suffix == the first of that
# second (equivalent to `-0`), not the most recent.
_REVIEW_FILENAME = re.compile(r"(?P<stamp>\d{8}-\d{6})(?:-(?P<suffix>\d+))?\.json")


def _review_sort_key(path):
    match = _REVIEW_FILENAME.fullmatch(path.name)
    if not match:
        return (path.stat().st_mtime, path.name, -1)
    return (path.stat().st_mtime, match.group("stamp"), int(match.group("suffix") or 0))


def latest_review_file(root):
    """The most recent decision saved by the page itself in `brolls/reviews/`.

    The local server writes one file each time the person clicks “Save
    decisions”; the newest is what they just decided. On file systems
    with a coarse mtime, two decisions in the same second tie on time — the
    tie-break uses the name's numeric `-N` suffix, not the raw alphabetical order
    (where `-1.json` would come before `.json`, choosing the wrong decision).
    """
    folder = Path(root) / "reviews"
    if not folder.is_dir():
        return None
    files = [p for p in folder.glob("*.json") if p.is_file()]
    if not files:
        return None
    return max(files, key=_review_sort_key)


def _import_review_result(review_state):
    """Collapse the five review states into the three audit-trail outcomes."""
    if review_state in ("approved", "rejected"):
        return review_state
    return "pending"


def import_review(ledger, file, by, rules=None):  # noqa: C901, PLR0912, PLR0915 - existing size; validates the saved decision file then applies it item by item
    if not by.strip():
        raise ValueError('Say who reviewed: add --by "your name" to the command.')
    file_source = "explicit" if file is not None else "latest"
    if file is None:
        found = latest_review_file(ledger.root)
        if found is None:
            raise ValueError(
                "Found no saved decision in "
                + str(Path(ledger.root) / "reviews")
                + ". Open the Storyboard (`serve --background`), click “Save "
                "decisions” and run this command again — or point to the file with --file."
            )
        file = found
    path = Path(file)
    if path.stat().st_size > 2000000:  # noqa: PLR2004 - 2 MB, matches the message below
        raise ValueError(
            "This choices file is larger than 2 MB — it does not look like what the page "
            "saved. Check that you pointed to the right scenequarry-review.json."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    # `type(...) is not int` keeps `True` (`== 1`) and a float like `2.0` (`== 2`)
    # from passing as the real int, mirroring `ledger.validate_manifest`'s strictness.
    if (
        not isinstance(data, dict)
        or data.get("type") != "getbrolls-review"
        or type(data.get("templateVersion")) is not int
        or data.get("templateVersion") != REVIEW_TEMPLATE_VERSION
        or data.get("project") != project_id(ledger)
    ):
        raise ValueError(
            "This choices file belongs to another collection. Open this folder's page "
            "with `review`, decide there and save again."
        )
    items = data.get("items")
    if "items" not in data or not isinstance(items, list):
        raise ValueError("The choices file is empty. Go back to the page, decide the clips and click “Save decisions”.")
    if "graphics" in data and not isinstance(data.get("graphics"), list):
        raise ValueError("The choices file is empty. Go back to the page, decide the clips and click “Save decisions”.")
    if "alignment" in data and not isinstance(data.get("alignment"), list):
        raise ValueError("The choices file is empty. Go back to the page, decide the clips and click “Save decisions”.")
    if "ai" in data and not isinstance(data.get("ai"), list):
        raise ValueError("The choices file is empty. Go back to the page, decide the clips and click “Save decisions”.")
    graphics_rows = data.get("graphics", [])
    alignment_rows = data.get("alignment", [])
    ai_rows = data.get("ai", [])
    if not items and not graphics_rows and not alignment_rows and not ai_rows:
        raise ValueError("The choices file is empty. Go back to the page, decide the clips and click “Save decisions”.")
    logs.event(
        _log,
        logging.INFO,
        "review_file_selected",
        name=path.name,
        candidates=len(items),
        graphics=len(graphics_rows),
        alignment=len(alignment_rows),
        ai=len(ai_rows),
    )
    changes = []
    skipped = []
    seen = set()
    item_log = []
    ident = project_id(ledger)

    def skip(item_id, reason, detail):
        skipped.append({"id": item_id, "reason": reason, "detail": detail})

    working_index = {c["id"]: c for c in ledger.data["items"]}

    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError(
                "There is a clip without identification in the decisions file. Go back to the "
                "page, save again and pass me the new file."
            )
        if item["id"] in seen:
            raise ValueError(
                "Clip " + item["id"] + " appears twice in the decisions file. "
                "Go back to the page and save again, without merging files."
            )
        seen.add(item["id"])
        if "signature" not in item or "reviewEpoch" not in item:
            # The signature itself is missing: the file did not come from this collection's board.
            raise ValueError(
                "Clip " + item["id"] + " came without a signature in the decisions "
                "file: either something changed after you decided, or the file "
                "did not come from this page. Run `review` again and save the decisions of the "
                "new page."
            )
        current = working_index.get(item["id"])
        if current is None:
            raise ValueError("Candidate not found in this project.")
        c = copy.deepcopy(current)
        if item.get("signature") != signature(c):
            skip(
                c["id"],
                "signature_mismatch",
                "Clip " + c["id"] + " changed after you decided (range or "
                "source). Run `review` again and decide this one again.",
            )
            continue
        if item.get("reviewEpoch") not in (review_epoch(c), legacy_review_epoch(c)):
            skip(
                c["id"],
                "stale_epoch",
                "The decision on clip " + c["id"] + " is from an earlier version of the "
                "collection: something changed after you decided. Nothing was lost — "
                "run `review` again and confirm this clip.",
            )
            continue
        state = item.get("state")
        comment = item.get("comment", "")
        suggestion = item.get("suggestion", "")
        if state not in ("pending", "approved", "changes", "alternative", "rejected"):
            skip(
                c["id"],
                "invalid_item",
                "Unknown decision on clip " + c["id"] + ". Use the Storyboard "
                "page to decide; do not edit the decisions file by hand.",
            )
            continue
        if (
            not isinstance(comment, str)
            or not isinstance(suggestion, str)
            or len(comment) > 10000  # noqa: PLR2004 - character cap of the comment field
            or len(suggestion) > 2000  # noqa: PLR2004 - character cap of the suggestion field
        ):
            skip(
                c["id"],
                "invalid_item",
                "The comment or the link on clip " + c["id"] + " is too large "
                "(limit of 10 thousand and 2 thousand characters). Shorten it and save again.",
            )
            continue
        if state in ("changes", "alternative") and not comment.strip():
            skip(
                c["id"],
                "invalid_item",
                "Say what to change on clip " + c["id"] + ". Open the page, "
                "write one line in the adjustment request and save again.",
            )
            continue
        if suggestion:
            from .http import public_url

            if not public_url(suggestion):
                skip(
                    c["id"],
                    "invalid_item",
                    "The link you pasted on clip " + c["id"] + " has to be a "
                    "public https address, without a password or access code. "
                    "Fix or delete the link and save again.",
                )
                continue
        c["review"] = {
            "state": state,
            "comment": comment,
            "suggestion": suggestion,
            "by": by,
            "at": now(),
            "signature": signature(c),
        }
        # "Primary for this beat" only means something on an approved clip.
        if item.get("primary") is True and state == "approved":
            c["review"]["primary"] = True
        if state == "approved":
            from .rules import allowed

            if rules is not None and not allowed(c, rules):
                skip(
                    c["id"],
                    "invalid_item",
                    "Asset blocked by the user's current rules: " + c["id"] + ".",
                )
                continue
            approve(c, by, "storyboard")
        elif state == "rejected":
            # Same transition as the CLI `reject` command, recorded with the reviewer.
            c["approval"] = {"status": "rejected", "by": by, "at": now(), "revision": None}
            c["state"] = "rejected"
            # Same reset as `commands.mark_rejected`: an already-fetched candidate must
            # stop counting as delivered/verified once rejected here too.
            c["output"] = empty_output()
            from .fragment_search import invalidate_visual_confirmation

            invalidate_visual_confirmation(c)
        else:
            c["approval"] = {
                "status": "pending",
                "by": None,
                "at": None,
                "revision": None,
            }
            c["state"] = "awaiting_approval"
        item_log.append((c["id"], state))
        changes.append(c)
    _one_primary_per_beat(changes, ledger.data["items"], skip)
    from .graphics import apply_alignment_review_import, apply_graphics_review_import

    graphics_working, graphics_applied, graphics_skipped, graphics_unchanged = apply_graphics_review_import(
        ledger.data.get("graphics"),
        graphics_rows,
        project_id=ident,
        root=ledger.root,
        by=by,
    )
    skipped.extend(graphics_skipped)
    alignment_source = graphics_working if graphics_working is not None else ledger.data.get("graphics")
    alignment_working, alignment_applied, alignment_skipped, alignment_unchanged = apply_alignment_review_import(
        alignment_source,
        alignment_rows,
        project_id=ident,
        root=ledger.root,
        by=by,
        data=ledger.data,
    )
    skipped.extend(alignment_skipped)
    if alignment_working is not None:
        graphics_working = alignment_working
    from .ai import apply_review_import as apply_ai_review_import

    had_ai = "ai" in ledger.data
    previous_ai = copy.deepcopy(ledger.data.get("ai"))
    ai_applied, ai_skipped, ai_unchanged = apply_ai_review_import(ledger, ai_rows, by=by)
    skipped.extend(ai_skipped)
    if (
        not changes
        and not graphics_applied
        and not graphics_unchanged
        and not alignment_applied
        and not alignment_unchanged
        and not ai_applied
        and not ai_unchanged
    ):
        # Nothing applied: the command fails and says, item by item, what stopped each one.
        raise ValueError("No decision could be imported. " + " ".join(entry["detail"] for entry in skipped))
    # Only what passed every validation reaches the disk, in a single record.
    previous_items = ledger.data["items"]
    had_graphics = "graphics" in ledger.data
    previous_graphics = ledger.data.get("graphics")
    updates = {c["id"]: c for c in changes}
    ledger.data["items"] = [updates.get(c["id"], c) for c in previous_items]
    if graphics_working is not None:
        ledger.data["graphics"] = graphics_working
    try:
        ledger.save_many("import-review", changes)
    except (ValueError, OSError):
        if not ledger.pending.exists():
            ledger.data["items"] = previous_items
            if had_graphics:
                ledger.data["graphics"] = previous_graphics
            else:
                ledger.data.pop("graphics", None)
            if had_ai:
                ledger.data["ai"] = previous_ai
            else:
                ledger.data.pop("ai", None)
        raise
    try:
        for cid, review_state in item_log:
            logs.event(
                _log,
                logging.INFO,
                "import_review_item",
                candidate=cid,
                result=_import_review_result(review_state),
                skip_code=None,
            )
        for entry in skipped:
            logs.event(
                _log,
                logging.WARNING,
                "import_review_item",
                candidate=entry["id"],
                result="skipped",
                skip_code=entry["reason"],
            )
        logs.event(
            _log,
            logging.INFO,
            "import_review",
            file_source=file_source,
            applied=len(changes) + len(graphics_applied) + len(alignment_applied),
            skipped=len(skipped),
            graphics_applied=len(graphics_applied),
            alignment_applied=len(alignment_applied),
            rejected_file=any(review_state == "rejected" for _, review_state in item_log),
        )
    except Exception:  # noqa: BLE001, S110 - logging must never break a command
        pass
    return {
        "imported": len(changes) + len(graphics_applied) + len(alignment_applied) + len(ai_applied),
        "skipped": skipped,
        "unchanged": graphics_unchanged + alignment_unchanged + ai_unchanged,
        "graphics_imported": len(graphics_applied),
        "alignment_imported": len(alignment_applied),
        "ai_imported": len(ai_applied),
        "by": by,
        "file": str(path),
        "review": str(ledger.root / "review.html"),
    }
