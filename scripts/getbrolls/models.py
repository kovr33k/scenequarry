import hashlib
import json
import math
from datetime import UTC, datetime


def now():
    return datetime.now(UTC).isoformat()


def candidate(provider, source_id, title, source_url=None):
    return {
        "schema_version": 1,
        "id": f"{provider}:{source_id}",
        "provider": provider,
        "source_id": str(source_id),
        "source_url": source_url,
        "title": title,
        "creator": {"name": None, "url": None},
        "query": None,
        "collected_at": now(),
        "match": {"kind": "literal", "reason": None},
        "media": {"duration_s": None, "width": None, "height": None, "fps": None},
        "preview": {
            "poster_path": None,
            "contact_sheet_path": None,
            "embed_url": None,
            "seek_mode": "unknown",
        },
        "segment": {"start_s": None, "end_s": None, "revision": 0},
        "rights": {
            "status": "unknown",
            "license_name": None,
            "license_url": None,
            "evidence": [],
            "attribution": None,
        },
        "acquisition": {"status": "unavailable", "method": None, "evidence": []},
        "approval": {"status": "pending", "by": None, "at": None, "revision": None},
        "output": {"path": None, "sha256": None, "verified": False},
        "state": "candidate",
        "errors": [],
    }


def signature(c):
    return hashlib.sha256(
        json.dumps(
            [
                c["id"],
                c["provider"],
                c["source_id"],
                c["source_url"],
                c.get("local_sha256"),
                c.get("local_start_s", 0),
                c["segment"],
                c.get("narration"),
                c.get("match", {}).get("reason"),
                c.get("asset_type", "video"),
                c.get("format", {}).get("target", "native"),
                c.get("preview_scope", "broll"),
                c.get("context_image_sha256"),
                c.get("full_preview_sha256"),
                c.get("title"),
                c.get("creator", {}).get("name"),
                c.get("captured_at"),
                *([c["locator"]] if c.get("locator") else []),
                *([c["source_reference"]] if c.get("source_reference") else []),
                *(
                    [
                        {
                            "record_id": c["catalog"].get("record_id"),
                            "asset_id": c["catalog"].get("asset_id"),
                            "selected_file": c["catalog"].get("selected_file"),
                            "rights": c["catalog"].get("rights"),
                            "selected_rights": c["catalog"].get("selected_rights"),
                            "access_restricted": c["catalog"].get("access_restricted"),
                            "institution_record": c["catalog"].get("institution_record"),
                            **(
                                {
                                    key: c["catalog"].get(key)
                                    for key in (
                                        "coordinates",
                                        "sequence_id",
                                        "description",
                                        "forwarded",
                                        "original_source_url",
                                        "published_at",
                                    )
                                    if key != "published_at" or c["catalog"].get(key) is not None
                                }
                                if c.get("provider") in ("mapillary", "telegram")
                                else {}
                            ),
                            **(
                                {
                                    key: c["catalog"].get(key)
                                    for key in (
                                        "parent_id",
                                        "provider_source_start",
                                        "provider_shot_duration",
                                        "download_enabled",
                                        "is_downloadable",
                                        "copyrights",
                                        "scope",
                                        "cc_by",
                                    )
                                }
                                if c.get("provider") == "ec_audiovisual"
                                else {}
                            ),
                        }
                    ]
                    if c.get("catalog")
                    else []
                ),
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()


def id_stem(candidate_id):
    return hashlib.sha256(candidate_id.encode()).hexdigest()[:16]


def empty_output():
    """Shape shared by every path that stops a manifest item pointing at a clip:
    `invalidate_approval` here, and the rejection paths in commands.py/review.py."""
    return {"path": None, "sha256": None, "verified": False}


def invalidate_approval(c, bump_revision=False):
    """Common invalidation core: approval goes back to pending, review leaves,
    output is cleared and the state becomes awaiting_approval. `bump_revision=True`
    increments `segment.revision` in place, without touching start_s/end_s nor
    `preview` — that is what `sync_formats` (rules.py) needs. `set_segment`
    (below) rebuilds `preview` and rewrites the whole `segment` on its
    own, so it calls this with `bump_revision=False`.
    """
    c["approval"] = {"status": "pending", "by": None, "at": None, "revision": None}
    c.pop("review", None)
    c["output"] = empty_output()
    c["state"] = "awaiting_approval"
    if bump_revision:
        c["segment"]["revision"] += 1
    return c


def set_segment(c, start, end):
    if not all(math.isfinite(x) for x in (start, end)) or start < 0 or end <= start:
        raise ValueError("Invalid range: use finite seconds, 0 <= start < end.")
    duration = c["media"].get("duration_s")
    if duration and end > duration + 0.1:
        raise ValueError("Range exceeds the video's duration.")
    if (start, end) != (c["segment"]["start_s"], c["segment"]["end_s"]):
        c["preview"] = {k: v for k, v in c["preview"].items() if k in ("poster_url", "embed_url", "seek_mode")}
        invalidate_approval(c, bump_revision=False)
        c["segment"] = {
            "start_s": start,
            "end_s": end,
            "revision": c["segment"]["revision"] + 1,
        }
    return c


def approve(c, by, channel="storyboard", statement=None):
    """Records the human decision already received, saying how it arrived."""
    if c["segment"]["start_s"] is None and c.get("media", {}).get("kind") != "image":
        raise ValueError("Show and select a range before approving.")
    if not by.strip():
        raise ValueError("Say who approved.")
    if channel not in ("chat", "storyboard"):
        raise ValueError("Invalid approval channel: use chat or storyboard.")
    if statement is not None and not isinstance(statement, str):
        raise ValueError("Invalid approval sentence.")
    if channel == "chat" and not (statement or "").strip():
        raise ValueError("Approval through the chat requires --statement with the exact sentence the person said.")
    c["approval"] = {
        "status": "approved",
        "by": by,
        "at": now(),
        "revision": c["segment"]["revision"],
        "channel": channel,
        "statement": statement or None,
        "signature": signature(c),
    }
    c["state"] = "approved"
    # A fresh approval supersedes any earlier rejection; keeping the old `rejection`
    # dict around would make the item look rejected and approved at once.
    c.pop("rejection", None)
    return c


def require_fetch(c):
    if c["approval"]["status"] != "approved" or c["approval"].get("signature") != signature(c):
        raise ValueError("Human approval missing or invalid for this source and range.")
    if c["rights"]["status"] != "permitted" or not c["rights"]["evidence"]:
        raise ValueError("Record the authorization/usage conditions with permit --evidence before obtaining media.")
    if c["acquisition"]["status"] != "available":
        raise ValueError("This source is reference only; provide an authorized local original.")
