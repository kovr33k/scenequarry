"""Local manifest with recoverable writes and derived candidate snapshots."""

import hashlib
import json
import os
import tempfile
import time
import uuid
from pathlib import Path

from .models import id_stem, now

REPLACE_WAITS_S = (0.05, 0.2, 0.5, 1.0, 2.0)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def atomic_write(path, text, *, newline=None):
    path = Path(path)
    descriptor, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline=newline) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        _replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _replace(temp, path):
    """Windows refuses to replace a file while another process reads it, so a short wait is worth it."""
    for wait in REPLACE_WAITS_S:
        try:
            temp.replace(path)
            return
        except PermissionError:
            time.sleep(wait)
    temp.replace(path)


def validate_manifest(data):  # noqa: C901, PLR0912 - existing size; validator with one check per manifest field
    try:
        if (
            not isinstance(data, dict)
            or type(data.get("schema_version")) is not int
            or data["schema_version"] != 1
            or not isinstance(data.get("items"), list)
        ):
            raise ValueError
        seen = set()
        for c in data["items"]:
            if not isinstance(c, dict) or not isinstance(c.get("id"), str) or not c["id"] or c["id"] in seen:
                raise ValueError
            seen.add(c["id"])
            for field in ("provider", "source_id", "title", "state"):
                if not isinstance(c.get(field), str):
                    raise ValueError
            # Older manifests on disk predate this field: only refuse a value that is
            # present and unrecognized, never its absence. Same strictness as the
            # top-level check above: `True == 1` and `1.0 == 1` must not pass as the
            # int `1`.
            if "schema_version" in c and (type(c["schema_version"]) is not int or c["schema_version"] != 1):
                raise ValueError
            for field in (
                "media",
                "preview",
                "segment",
                "rights",
                "acquisition",
                "approval",
                "output",
                "creator",
                "match",
            ):
                if not isinstance(c.get(field), dict):
                    raise ValueError
            for field in ("start_s", "end_s", "revision"):
                if field not in c["segment"]:
                    raise ValueError
            if type(c["segment"]["revision"]) is not int or c["segment"]["revision"] < 0:
                raise ValueError
            if not isinstance(c["rights"].get("evidence"), list) or any(
                not isinstance(v, str) for v in c["rights"]["evidence"]
            ):
                raise ValueError
            for field in ("path", "sha256", "verified"):
                if field not in c["output"]:
                    raise ValueError
            for value in [c["output"]["path"]] + [
                c["preview"].get(k)
                for k in (
                    "poster_path",
                    "gif_path",
                    "contact_sheet_path",
                    "context_path",
                )
            ]:
                if value is not None and (
                    not isinstance(value, str)
                    or not value.startswith(("previews/", "clips/"))
                    or ".." in Path(value).parts
                    or "\\" in value
                ):
                    raise ValueError
    except (ValueError, TypeError, KeyError):
        raise ValueError(
            "Invalid or incompatible manifest.json. Preserve the file and restore a valid copy; no data was reset."
        ) from None
    from .fragment_search import validate_plans
    from .graphics import validate_graphics
    from .narration import validate_narration

    validate_plans(data)
    validate_graphics(data)
    validate_narration(data)
    if "ai" in data and not isinstance(data["ai"], dict):
        raise ValueError("The legacy ai field in manifest.json must be an object.")
    return data


class Ledger:
    def __init__(self, project, recover=True):
        """recover=False opens the manifest without creating folders or finishing pending writes."""
        self.root = Path(project).resolve() / "brolls"
        if recover:
            for directory in ("candidates", "previews", "clips"):
                (self.root / directory).mkdir(parents=True, exist_ok=True)
        self.path = self.root / "manifest.json"
        self.pending = self.root / ".pending-transaction.json"
        self.recovered = self.pending.exists()
        if self.recovered and recover:
            self._finish_transaction()
            from .runtime import record_commit, record_warning

            record_commit()

            record_warning(
                "RECOVERED_WRITE",
                "Interrupted write recovered; manifest, candidates and events synchronized.",
            )
        try:
            self.data = (
                validate_manifest(json.loads(self.path.read_text(encoding="utf-8")))
                if self.path.exists()
                else {"schema_version": 1, "items": []}
            )
        except json.JSONDecodeError:
            raise ValueError(
                "manifest.json contains invalid JSON. Preserve the file and restore a valid copy."
            ) from None

    def get(self, ident):
        for c in self.data["items"]:
            if c["id"] == ident:
                return c
        raise ValueError("Candidate not found in this project." + self._other_beat_hint(ident))

    def _other_beat_hint(self, ident):
        """The same video registered for another beat: say how to reuse it for this one."""
        base, _, shot = str(ident).partition(":shot:")
        if not shot:
            return ""
        for c in self.data["items"]:
            if c["id"].partition(":shot:")[0] == base and c.get("source_url"):
                return (
                    f" This video is registered as {c['id']}; to use it for beat {shot}, register it for that beat "
                    f"with `resolve --url {c['source_url']} --shot {shot}`."
                )
        return ""

    def add(self, c):
        if any(x["id"] == c["id"] for x in self.data["items"]):
            old = self.get(c["id"])
            # An import rerun must not silently discard new provenance.
            for field in (
                "source_url",
                "title",
                "asset_type",
                "captured_at",
                "creator",
                "context_image_sha256",
                "full_preview_sha256",
                "locator",
                "source_reference",
                "source_metadata",
            ):
                if c.get(field) != old.get(field):
                    raise ValueError(
                        "This insert already exists with different metadata. Use another --shot to register the new origin/context."
                    )
            return old
        self.data["items"].append(c)
        return c

    def add_hit(self, c):
        """A search hit: a known id keeps the registered record (resolve or an earlier pass
        may carry richer provenance and review state) instead of aborting the whole search.
        Returns (record, already_registered)."""
        for existing in self.data["items"]:
            if existing["id"] == c["id"]:
                return existing, True
        self.data["items"].append(c)
        return c, False

    def save(self, operation, c=None):
        self.save_many(operation, [c] if c else [])

    def save_many(self, operation, candidates):
        validate_manifest(self.data)
        ident = str(uuid.uuid4())
        events = [
            {
                "transaction": ident + ":" + str(i),
                "at": now(),
                "operation": operation,
                "id": c["id"] if c else None,
                "revision": c["segment"]["revision"] if c else None,
                "state": c["state"] if c else None,
            }
            for i, c in enumerate(candidates or [None])
        ]
        atomic_write(
            self.pending,
            json.dumps({"data": self.data, "events": events}, ensure_ascii=False, indent=2),
        )
        from .runtime import record_commit

        record_commit()  # Journal is durable, even if completing snapshots fails.
        self._finish_transaction()

    def _finish_transaction(self):
        try:
            transaction = json.loads(self.pending.read_text(encoding="utf-8"))
            data = validate_manifest(transaction["data"])
            events = transaction["events"]
            if not isinstance(events, list) or any(
                not isinstance(e, dict) or not isinstance(e.get("transaction"), str) for e in events
            ):
                raise ValueError
        except (KeyError, ValueError, TypeError):
            raise ValueError(
                "Invalid recovery journal. Preserve .pending-transaction.json and restore the project before continuing."
            ) from None
        event_path = self.root / "events.jsonl"
        prior = event_path.read_text(encoding="utf-8") if event_path.exists() else ""
        try:
            known = {json.loads(line).get("transaction") for line in prior.splitlines() if line.strip()}
        except (ValueError, AttributeError):
            raise ValueError(
                "Invalid events.jsonl. History preserved; restore the log to finish the recovery."
            ) from None
        # Validate all retained history before changing the manifest or snapshots.
        atomic_write(self.path, json.dumps(data, ensure_ascii=False, indent=2))
        for c in data["items"]:
            path = self.root / "candidates" / (id_stem(c["id"]) + ".json")
            atomic_write(path, json.dumps(c, ensure_ascii=False, indent=2))
        extra = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events if e["transaction"] not in known)
        if extra:
            atomic_write(
                event_path,
                prior + ("\n" if prior and not prior.endswith("\n") else "") + extra,
            )
        self.pending.unlink()
