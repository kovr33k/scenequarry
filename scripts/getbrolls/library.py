"""Global library of learnings: an editorial pointer, never a license or an approval.

What lives here crosses projects because it is working memory — which search
hit, which source failed, which clip already served and why. Usage rights and
human approval do **not** cross: they stay per project, per review and per
range, and every answer from here repeats that in `rights_not_transferable`.
"""

import contextlib
import hashlib
import json
import logging
import os
import time
import unicodedata
import uuid

from . import logs
from .models import now
from .rules import home_dir

_log = logs.get(__name__.rsplit(".", 1)[-1])

SCHEMA_VERSION = 1
EMPTY = {
    "schema_version": SCHEMA_VERSION,
    "assets": [],
    "queries": [],
    "providers": {},
    "preferences": [],
}
OFF_NOTE = (
    "Library turned off by GB_LIBRARY=off: nothing was read from or written to "
    "~/.getbrolls/library. Delete the variable to use it again."
)


def enabled():
    return (os.environ.get("GB_LIBRARY") or "").strip().lower() != "off"


def library_dir():
    return home_dir() / "library"


def index_path():
    return library_dir() / "index.json"


def answer(**extra):
    """Every library answer says, plainly, that rights do not travel with it."""
    return {"rights_not_transferable": True, "enabled": enabled(), **extra}


def _off(**extra):
    return {**answer(**extra), "note": OFF_NOTE}


def load_index():
    path = index_path()
    if not enabled() or not path.exists():
        return json.loads(json.dumps(EMPTY))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise ValueError(
            f"{path} has invalid JSON. Preserve the file and fix it, or "
            "delete it to start a new library; no project depends on it."
        ) from None
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"{path} is not a version {SCHEMA_VERSION} library. Preserve the "
            "file and fix it, or delete it to start a new library."
        )
    for key, value in EMPTY.items():
        data.setdefault(key, json.loads(json.dumps(value)))
    return data


def _write_private(path, text):
    """Atomic write with 0600: the library is personal and is never half written.

    The temporary file carries the pid and a random suffix: two simultaneous writes never
    compete for the same file nor delete each other's `.tmp`.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(  # noqa: PTH123 - wraps an os.open() fd (explicit flags/mode), no Path equivalent
            os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600),
            "w",
            encoding="utf-8",
        ) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        temp.chmod(0o600)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def save_index(data):
    _write_private(index_path(), json.dumps(data, ensure_ascii=False, indent=2))


# Directory lock: a file created with O_EXCL, which works the same on Windows.
LOCK_TIMEOUT_S = 10.0
STALE_LOCK_S = 60.0
MAX_QUERIES = 500


@contextlib.contextmanager
def _locked():
    """Serializes read → change → write; without it two writes lose an entry."""
    path = library_dir() / "index.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    deadline = started + LOCK_TIMEOUT_S
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            break
        except FileExistsError:
            try:
                stale = time.time() - path.stat().st_mtime > STALE_LOCK_S
            except OSError:
                stale = False
            if stale:
                # Left over from a process that died midway: nobody renews it.
                with contextlib.suppress(OSError):
                    path.unlink()
                continue
            if time.monotonic() > deadline:
                logs.event(
                    _log,
                    logging.WARNING,
                    "library_lock",
                    waited_ms=round((time.monotonic() - started) * 1000),
                    timeout=True,
                )
                raise ValueError(
                    f"{path} has been locked too long by another scenequarry. "
                    "Wait for the other run to finish or delete that file."
                ) from None
            time.sleep(0.02)
    logs.event(
        _log,
        logging.DEBUG,
        "library_lock",
        waited_ms=round((time.monotonic() - started) * 1000),
        timeout=False,
    )
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            path.unlink()


def _update(mutate):
    """Applies a change to the whole index under the lock, and returns what it returns."""
    with _locked():
        data = load_index()
        result = mutate(data)
        save_index(data)
    return result


def _write_note(text):
    """A long note becomes a file; the index keeps only the relative path."""
    digest = hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:16]
    relative = f"notes/{digest}.md"
    _write_private(library_dir() / relative, text.strip() + "\n")
    return relative


def _normalise(text):
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return "".join(c if c.isalnum() else " " for c in text)


def _tokens(text):
    return {t for t in _normalise(text).split() if t}


def learn_query(query, provider, outcome, note=None, auto=False):
    """Records whether a search hit or not at a source."""
    query = (query or "").strip()
    if not query:
        raise ValueError("Give the real search in --query.")
    if outcome not in ("hit", "miss"):
        raise ValueError("--outcome accepts hit or miss.")
    provider = (provider or "").strip()
    if not provider:
        raise ValueError("Give the source in --provider.")
    if not enabled():
        result = _off(entry=None)
        logs.event(_log, logging.INFO, "library", action="learn", entries=0, disabled=True)
        return result
    note_path = _write_note(note) if (note or "").strip() else None

    def mutate(data):
        at = now()
        same = next(
            (
                q
                for q in data["queries"]
                if (q["query"], q["provider"], q["outcome"], bool(q.get("auto")))
                == (query, provider, outcome, bool(auto))
            ),
            None,
        )
        if same is not None:
            # The same repeated search is a counter, not a new row: otherwise the
            # library grows without end and every `search` rewrites the whole index.
            same["count"] = same.get("count", 1) + 1
            same["at"] = at
            same["note"] = note_path or same.get("note")
            entry = same
        else:
            entry = {
                "query": query,
                "provider": provider,
                "outcome": outcome,
                "count": 1,
                "at": at,
                "note": note_path,
            }
            if auto:
                # Marked because nobody typed it: it came from a real provider failure.
                entry["auto"] = True
            data["queries"].append(entry)
        if len(data["queries"]) > MAX_QUERIES:
            # Ceiling: what nobody typed goes first, from the oldest to the newest.
            order = sorted(
                range(len(data["queries"])),
                key=lambda i: (
                    not data["queries"][i].get("auto"),
                    data["queries"][i].get("at") or "",
                ),
            )
            drop = set(order[: len(data["queries"]) - MAX_QUERIES])
            data["queries"] = [q for i, q in enumerate(data["queries"]) if i not in drop]
        counts = data["providers"].setdefault(provider, {"outcomes": {"hit": 0, "miss": 0}, "last_at": None})
        counts["outcomes"][outcome] = counts["outcomes"].get(outcome, 0) + 1
        counts["last_at"] = at
        return entry

    result = answer(entry=_update(mutate))
    logs.event(_log, logging.INFO, "library", action="learn", entries=1, disabled=False)
    return result


def learn_preference(text, by=None):
    """Keeps an editorial preference said by a person."""
    text = (text or "").strip()
    if len(text) < 5:  # noqa: PLR2004 - matches the "at least 5 characters" message below
        raise ValueError("Write the preference as it was said, with at least 5 characters.")
    if not enabled():
        result = _off(entry=None)
        logs.event(_log, logging.INFO, "library", action="learn", entries=0, disabled=True)
        return result
    entry = {"text": text, "by": (by or "").strip() or None, "at": now()}

    def mutate(data):
        data["preferences"].append(entry)
        return entry

    result = answer(entry=_update(mutate))
    logs.event(_log, logging.INFO, "library", action="learn", entries=1, disabled=False)
    return result


def asset_id(source_url, clip_signature):
    return hashlib.sha256(json.dumps([source_url, clip_signature], sort_keys=True).encode()).hexdigest()[:16]


def learn_from_candidate(project, ident, shot=None):
    """Copies the editorial pointer of a candidate already memorized in the project.

    The source is `references.json` (the human decision already recorded by `remember`)
    plus the ledger's candidate. No `rights.evidence`, no `approval`:
    what goes to the library allows collecting nothing anywhere.
    """
    from .ledger import Ledger
    from .review import project_id

    ledger = Ledger(project)
    c = ledger.get(ident)
    path = ledger.root / "references.json"
    items = json.loads(path.read_text(encoding="utf-8")).get("items", []) if path.exists() else []
    references = [r for r in items if r.get("id") == ident]
    if not references:
        raise ValueError(
            "This candidate has no decision recorded in the project memory yet. "
            "Run `remember --candidate " + ident + " --decision approved|rejected "
            '--reason "..." --by NAME --project ...` before keeping it in the library.'
        )
    reference = references[-1]
    if not enabled():
        result = _off(entry=None)
        logs.event(_log, logging.INFO, "library", action="learn", entries=0, disabled=True)
        return result
    from .models import signature

    entry = {
        "asset_id": asset_id(c.get("source_url"), signature(c)),
        "source_url": c.get("source_url"),
        "provider": c.get("provider"),
        "title": c.get("title"),
        "creator": c.get("creator", {}).get("name"),
        "license_name": c.get("rights", {}).get("license_name"),
        "license_url": c.get("rights", {}).get("license_url"),
        # Only the name of the base declared in the project: it is a hint of where to look for the
        # usage condition, never its proof.
        "rights_basis": c.get("rights", {}).get("basis"),
        "clip": {
            "start_s": c["segment"]["start_s"],
            "end_s": c["segment"]["end_s"],
            "signature": signature(c),
        },
        "tags": sorted(_tokens(c.get("title")) | _tokens(c.get("narration")))[:12],
        "decision": reference["decision"],
        "reason": reference["reason"],
        "by": reference["by"],
        "at": now(),
        "used_by": [],
    }
    use = {"project_id": project_id(ledger), "shot": shot or c.get("shot"), "at": now()}

    def mutate(data):
        for existing in data["assets"]:
            if existing["asset_id"] == entry["asset_id"]:
                existing["used_by"].append(use)
                existing["decision"] = entry["decision"]
                existing["reason"] = entry["reason"]
                existing["by"] = entry["by"]
                existing["at"] = entry["at"]
                return existing
        entry["used_by"].append(use)
        data["assets"].append(entry)
        return entry

    result = answer(entry=_update(mutate))
    logs.event(_log, logging.INFO, "library", action="learn", entries=1, disabled=False)
    return result


def _score(term_tokens, text):
    found = term_tokens & _tokens(text)
    return len(found) / len(term_tokens) if term_tokens else 0.0


def search(term, limit=5):
    """Looks for assets, searches and preferences that already talked about this subject."""
    term = (term or "").strip()
    if not term:
        raise ValueError("Give what to look for in --search.")
    if not enabled():
        result = _off(assets=[], queries=[], providers={}, preferences=[])
        logs.event(_log, logging.INFO, "library", action="search", entries=0, disabled=True)
        return result
    wanted = _tokens(term)
    data = load_index()
    assets = sorted(
        (
            (
                a,
                _score(
                    wanted,
                    " ".join(
                        filter(None, [a.get("title"), a.get("reason"), a.get("source_url"), *(a.get("tags") or [])])
                    ),
                ),
            )
            for a in data["assets"]
        ),
        key=lambda pair: -pair[1],
    )
    queries = sorted(
        ((q, _score(wanted, q.get("query"))) for q in data["queries"]),
        key=lambda pair: -pair[1],
    )
    preferences = sorted(
        ((p, _score(wanted, p.get("text"))) for p in data["preferences"]),
        key=lambda pair: -pair[1],
    )

    def keep(pairs):
        return [dict(item, score=round(score, 3)) for item, score in pairs if score][:limit]

    found_assets, found_queries = keep(assets), keep(queries)
    found_preferences = keep(preferences)
    named = {item.get("provider") for item in found_assets + found_queries}
    result = answer(
        term=term,
        assets=found_assets,
        queries=found_queries,
        preferences=found_preferences,
        providers={name: counts for name, counts in data["providers"].items() if name in named},
    )
    logs.event(
        _log,
        logging.INFO,
        "library",
        action="search",
        entries=len(found_assets) + len(found_queries) + len(found_preferences),
        disabled=False,
    )
    return result


def hints(query, limit=5):
    """Short hints to attach to `search`; silent when there is no library.

    No `reason` and no `by`: those texts were written in another project, sometimes
    about another client. Whoever wants to read them asks on purpose, in `library --search`.
    """
    if not enabled():
        logs.event(_log, logging.INFO, "library", action="hints", entries=0, disabled=True)
        return []
    try:
        found = search(query, limit=limit)
    except (ValueError, OSError) as error:
        # Non-fatal (hints are advisory), but a corrupted index must not look
        # identical to "nothing found" — surface it on the same warnings channel
        # every other command uses, naming the file so the person can act on it.
        from .runtime import record_warning

        record_warning(
            "LIBRARY_INDEX_UNREADABLE",
            f"Library of learnings ({index_path()}) could not be read; hints ignored in this search: {error}",
        )
        return []
    out = [
        {
            "kind": "asset",
            "source_url": a.get("source_url"),
            "provider": a.get("provider"),
            "title": a.get("title"),
            "decision": a.get("decision"),
            "rights_not_transferable": True,
        }
        for a in found["assets"]
    ]
    out.extend(
        {
            "kind": "query",
            "query": q.get("query"),
            "provider": q.get("provider"),
            "outcome": q.get("outcome"),
            "rights_not_transferable": True,
        }
        for q in found["queries"]
    )
    result = out[:limit]
    logs.event(_log, logging.INFO, "library", action="hints", entries=len(result), disabled=False)
    return result
