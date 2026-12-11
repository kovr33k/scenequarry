"""Local, read-only HTTP server to open the Storyboard (brolls/review.html) in the browser.

Serves only `<project>/brolls/`, bound to 127.0.0.1 (never 0.0.0.0): nothing here is
exposed outside this machine. No cache — the Storyboard and its previews can change on
any local revision. It neither creates the project tree nor takes the exclusive lock
(read-only command, like `status`); if `brolls/review.html` does not exist, it fails
early with a clear message instead of serving an empty directory. A GET with a single
`Range: bytes` on a file already admitted in `previews/` or `clips/` answers 206 for the
browser's seek; the private VO original stays outside the allowlist.
"""

from __future__ import annotations

import contextlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal, TypeAlias, cast
from urllib.parse import parse_qs, unquote, urlsplit

DEFAULT_PORT = 8767

# Session token header: without it (or with the wrong token) the POST is refused.
TOKEN_HEADER = "X-GetBrolls-Token"  # noqa: S105 - header name, not a secret value
SAVE_PATH = "/__save"
AI_PATH = "/__ai"
AI_STATE_PATH = "/__ai/state"
AI_REFERENCE_PATH = "/__ai/reference"
AI_REFERENCE_HEADER = "X-GetBrolls-Ai-Reference"
# Server identity: whoever asks finds out whether the file's PID is still ours.
PING_PATH = "/__ping"
# Same ceiling as `import-review`: a legitimate board does not exceed it.
MAX_SAVE_BYTES = 2000000
MAX_REFERENCE_HEADER = 16000
PID_FILE = ".serve.pid"
LOG_FILE = ".serve.log"
# The previous run's log is kept in `.serve.log.1`, cut to the last 1 MB:
# losing the reason for the previous crash is worse than one more file, and letting the log
# grow without a ceiling fills the user's project folder.
LOG_ROTATE_FILE = ".serve.log.1"
LOG_KEEP_BYTES = 1024 * 1024
# Ceiling of the identity ping in `status`, which is a cheap read: when the PID died
# we do not even ask, and when it is alive the local server answers in milliseconds —
# one retry covers the squeeze of a process that just started. In the worst case
# `status` answers "not running", and nobody loses anything from that.
PING_TIMEOUT_S = 0.25
PING_RETRIES = 1
# Whoever will *act* on the process (stop it, or decide another must start) pays
# more to be sure: a live but busy server — cold machine, a large GIF
# being served — takes longer than 0.25 s to answer, and classifying it as dead
# would delete the PID file without ever sending SIGTERM, leaving the process orphaned.
PING_TIMEOUT_ACT_S = 1.0
# Wait for the background server: generous on purpose, because a cold CI
# machine takes seconds to start the interpreter and a dead child fails at once.
BACKGROUND_TIMEOUT = 60.0
REVIEWS_DIR = "reviews"
# What `review.html` actually references (see `rendering.safe_preview_url` and
# `storyboard.render_page`): posters, contact sheets, GIFs and the final clip. Everything
# else in `brolls/` — manifest.json, .serve.pid, .serve.log, diagnostics.jsonl,
# reviews/*.json, directory listing, hidden files — answers 404.
ALLOWED_GET_FOLDERS = ("previews", "clips")
# NUL and the other control characters never belong in a served file name. They are
# refused by name, not by waiting for `Path.resolve()` or `open()` to raise: whether
# those raise for an embedded NUL depends on the platform and the Python version.
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
# RFC 9110 §14.1.2: one int-range or suffix-range. Longer digit runs and multipart
# lists are treated as unusable Range (ordinary 200), never converted or 500.
_RANGE_HEADER_MAX = 80
_SINGLE_BYTE_RANGE = re.compile(r"\Abytes=(?:(\d{1,16})-(\d{1,16})?|-(\d{1,16}))\Z", re.IGNORECASE)
# Fixed-length tagged tuples so parser/satisfier indexing never mixes the tag into a bound.
_ParsedByteRange: TypeAlias = tuple[Literal["int", "suffix"], int, int | None]
_SatisfiedByteRange: TypeAlias = tuple[int, int]


class _BoundedReader:
    """Readable wrapper that stops at a selected inclusive end, then closes the file."""

    def __init__(self, stream, remaining):
        self._stream = stream
        self._remaining = remaining

    def read(self, size=-1):
        leftover = self._remaining
        if leftover <= 0:
            return b""
        size = leftover if size is None or size < 0 else min(size, leftover)
        data = self._stream.read(size)
        self._remaining = leftover - len(data)
        return data

    def close(self):
        self._stream.close()


def _parse_single_byte_range(header: object) -> _ParsedByteRange | None:
    """Return `('int', start, end|None)` or `('suffix', n, None)` for one usable range.

    `None` means the header is absent, multipart, unknown-unit, or malformed and
    must be ignored (full 200) rather than answered as 416 or 500.
    """
    if not isinstance(header, str):
        return None
    text = header.strip()
    if not text or len(text) > _RANGE_HEADER_MAX or "," in text:
        return None
    match = _SINGLE_BYTE_RANGE.fullmatch(text)
    if not match:
        return None
    start_s, end_s, suffix_s = match.groups()
    if suffix_s is not None:
        return ("suffix", int(suffix_s), None)
    start = int(start_s)
    end = int(end_s) if end_s is not None else None
    if end is not None and end < start:
        return None
    return ("int", start, end)


def _satisfy_byte_range(parsed: _ParsedByteRange, size: int) -> _SatisfiedByteRange | None:
    """Inclusive start/end for a parsed single range, or `None` if unsatisfiable.

    Byte positions are zero-based and inclusive (RFC 9110 §14.1.2). A zero-byte
    representation cannot yield a 206.
    """
    if size <= 0:
        return None
    kind, first, last = parsed
    if kind == "suffix":
        if first == 0:
            return None
        return max(0, size - first), size - 1
    if first >= size:
        return None
    if last is None or last >= size:
        last = size - 1
    return first, last


class _ExclusiveServer(ThreadingHTTPServer):
    """No SO_REUSEADDR: on Windows it would leave two servers on the same port, and the
    fallback to a free port would never happen."""

    allow_reuse_address = False

    # Drawn in `start()`; declared here because the handler reads them too.
    # `None` on purpose: a `""` would make `compare_digest("", "")` count as the correct
    # token, and a server not yet initialized would accept writes without a secret.
    save_token: str | None = None
    session_id: str = ""


def _resolve_allowed_target(base, parts, relative):
    """Resolve the top-level allowed folder and the request's target file for
    `_served_file_allowed`. Returns `(folder, resolved)`, or `None` when the folder
    is a symlink, resolution fails, or the resolved folder is not a direct child of
    the served directory (see `_served_file_allowed` for why each check exists).
    """
    unresolved_folder = base / parts[0]
    # `previews`/`clips` resolved THROUGH its own symlink would serve the whole link
    # target tree; only a real folder directly under the served directory is trusted
    # as an allowlisted top-level folder.
    if unresolved_folder.is_symlink():
        return None
    try:
        served_root = base.resolve(strict=False)
        folder = unresolved_folder.resolve(strict=False)
        resolved = (base / relative).resolve(strict=False)
    except (OSError, ValueError):
        # `ValueError` covers an embedded NUL byte (e.g. a percent-encoded `%00` in
        # the request path), which `Path.resolve()` raises instead of `OSError`.
        return None
    if folder.parent != served_root:
        return None
    return folder, resolved


class _NoCacheHandler(SimpleHTTPRequestHandler):
    """SimpleHTTPRequestHandler serving a fixed directory, with no cache and no console log.

    It adds a single write endpoint, `POST /__save`, restricted to the session token
    injected in the served HTML: that is how the page writes the decisions inside the
    project instead of sending the person to hunt for the file in the Downloads folder.
    """

    def _refuse(self, code, message):
        body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _head_error(self, code, message):
        """Same JSON body as `_refuse`, but returned as a file for whoever called
        `send_head`: GET copies the bytes, HEAD only receives the headers."""
        import io

        body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)

    def _served_file_allowed(self, path_only):
        """Only files under `previews/` or `clips/` (`/` and `/review.html` are handled apart).

        The decision is made on the path the stdlib will actually open, never on the
        raw URL: `translate_path` percent-decodes and normalizes AFTER any check on the
        request text, so `/previews/%2e%2e/manifest.json` would pass a prefix test on
        the URL and still land on `manifest.json`. The real target must also stay inside
        the allowed folder once symlinks are resolved.
        """
        base = Path(self.directory)
        try:
            relative = Path(self.translate_path(path_only)).relative_to(base)
        except ValueError:
            return False
        parts = relative.parts
        # A folder name alone (`/previews`) is not a file: something must follow it.
        if not parts[1:] or parts[0] not in ALLOWED_GET_FOLDERS:
            return False
        if any(part.startswith(".") or _CONTROL_CHARACTERS.search(part) for part in parts):
            return False
        target = _resolve_allowed_target(base, parts, relative)
        if target is None:
            return False
        if parts[1].startswith("ai-"):
            from .ai_recovery import admitted_media

            if not admitted_media(base.parent, relative.as_posix()):
                return False
        folder, resolved = target
        return folder in resolved.parents

    def list_directory(self, path):
        # No served path is a listing: even inside previews/clips, only
        # individual files are reachable. `path` comes from the stdlib signature.
        del path
        return self._head_error(404, "Not found.")

    def _local_request(self):
        """Only accepts requests addressed to this machine, on this port.

        A domain name that resolves to 127.0.0.1 (DNS rebinding) arrives with
        another `Host`; and an `Origin` from another page does not match the local `Host`.
        """
        port = cast("_ExclusiveServer", self.server).server_address[1]
        host = (self.headers.get("Host") or "").strip()
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"):
            return False
        origin = self.headers.get("Origin")
        return not (origin and origin != f"http://{host}")

    def do_POST(self):
        if not self._local_request():
            self._refuse(403, "Request from another origin; this server only serves this machine.")
            return
        from .graphics_references import UPLOAD_PATH

        route = self.path.split("?")[0]
        if route not in (SAVE_PATH, UPLOAD_PATH, AI_PATH, AI_REFERENCE_PATH):
            self._refuse(404, "Unknown address.")
            return
        token = self.headers.get(TOKEN_HEADER) or ""
        expected = cast("_ExclusiveServer", self.server).save_token
        # Text `compare_digest` blows up on non-ASCII characters: an arbitrary
        # header cannot become a 500, it is just one more wrong token.
        if not expected or not token.isascii() or not hmac.compare_digest(token, expected):
            self._refuse(403, "Session token missing or invalid.")
            return
        if route == UPLOAD_PATH:
            self._upload_reference()
            return
        if route == AI_REFERENCE_PATH:
            self._upload_ai_reference()
            return
        if route == AI_PATH:
            self._ai_mutate()
            return
        self._save_decisions()

    def _save_decisions(self):  # noqa: C901, PLR0911 - bounded HTTP body/JSON validation has explicit refusal responses before publication.
        self.connection.settimeout(15)
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) > 1:
            self.close_connection = True
            self._refuse(400, "Send a bounded Content-Length decision body, without Transfer-Encoding.")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._refuse(400, "Invalid body size.")
            return
        if length <= 0 or length > MAX_SAVE_BYTES:
            # Drain the excess (with a ceiling) before answering: without it the client
            # would get a broken pipe instead of the 413 that explains the problem.
            left = min(length, MAX_SAVE_BYTES * 4)
            self.close_connection = True
            try:
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        break
                    left -= len(chunk)
            except OSError:
                pass  # A stalled oversized body remains a bounded refusal.
            self._refuse(413, "Body too large for a decisions file.")
            return
        try:
            raw = self.rfile.read(length)
        except OSError:
            self.close_connection = True
            self._refuse(408, "Decision transfer interrupted; preserve the draft and retry.")
            return
        if len(raw) != length:
            self.close_connection = True
            self._refuse(400, "Incomplete decision transfer; no submission was published. Retry the same draft.")
            return
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._refuse(400, "The body must be JSON.")
            return
        if not isinstance(data, dict):
            self._refuse(400, "The body must be a JSON object.")
            return
        from .graphics_references import save_review as save_reference_review

        try:
            path = save_reference_review(Path(self.directory), data, save_review)
        except (ValueError, OSError) as exc:
            self._refuse(400, str(exc))
            return
        body = json.dumps({"path": str(path), "name": path.name}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self, limit):  # noqa: C901, PLR0911 - Each framing, size, transfer and JSON refusal stops before AI mutation.
        self.connection.settimeout(15)
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) > 1:
            self.close_connection = True
            self._refuse(400, "Send a bounded Content-Length AI body, without Transfer-Encoding.")
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._refuse(400, "Invalid body size.")
            return None
        if length <= 0 or length > limit:
            left = min(length, limit * 4)
            self.close_connection = True
            try:
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        break
                    left -= len(chunk)
            except OSError:
                pass  # An interrupted oversized body remains a bounded refusal.
            self._refuse(413, "Body too large for a decisions file.")
            return None
        try:
            raw = self.rfile.read(length)
        except OSError:
            self.close_connection = True
            self._refuse(408, "AI transfer interrupted; preserve the draft and retry.")
            return None
        if len(raw) != length:
            self.close_connection = True
            self._refuse(400, "Incomplete AI transfer; no action was applied. Retry the same draft.")
            return None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._refuse(400, "The body must be JSON.")
            return None
        if not isinstance(data, dict):
            self._refuse(400, "The body must be a JSON object.")
            return None
        return data

    def _write_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _ai_mutate(self):
        data = self._json_body(MAX_SAVE_BYTES)
        if data is None:
            return
        from .ai import (
            handle_apply,
            handle_generate,
            handle_reference_remove,
            handle_resume,
            handle_review,
            handle_select,
            handle_timing,
            handle_timing_resolve,
            handle_video,
        )
        from .ai_delivery import handle_use
        from .ai_openrouter import handle_confirm, handle_prepare
        from .ai_recovery import handle_correct
        from .ai_sequences import handle_launch as handle_launch_sequence
        from .ai_sequences import handle_prepare as handle_prepare_sequence
        from .ai_sequences import handle_resume as handle_resume_sequence
        from .ai_state import sanitize_public_text

        project = Path(self.directory).parent
        action = data.get("action")
        handlers = {
            "generate": handle_generate,
            "select": handle_select,
            "review": handle_review,
            "timing": handle_timing,
            "resolve": handle_timing_resolve,
            "video": handle_video,
            "apply": handle_apply,
            "reference-remove": handle_reference_remove,
            "resume": handle_resume,
            "prepare-paid": handle_prepare,
            "confirm-paid": handle_confirm,
            "prepare-sequence": handle_prepare_sequence,
            "launch-sequence": handle_launch_sequence,
            "resume-sequence": handle_resume_sequence,
            "correct": handle_correct,
            "material-use": handle_use,
        }
        try:
            handler = handlers.get(action) if isinstance(action, str) else None
            if handler is None:
                raise ValueError(
                    "Choose select, generate, review, timing, resolve, video, apply, reference-remove or resume "
                    "for this AI request."
                )
            result = handler(project, data)
        except (ValueError, OSError, KeyError) as exc:
            self._refuse(400, sanitize_public_text(str(exc)))
            return
        self._write_json(result)

    def _ai_state_head(self):
        import io

        token = self.headers.get(TOKEN_HEADER) or ""
        expected = cast("_ExclusiveServer", self.server).save_token
        if not expected or not token.isascii() or not hmac.compare_digest(token, expected):
            return self._head_error(403, "Session token missing or invalid.")
        from .ai import handle_state
        from .ai_state import sanitize_public_text

        try:
            payload = handle_state(Path(self.directory).parent)
        except (ValueError, OSError) as exc:
            return self._head_error(400, sanitize_public_text(str(exc)))
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)

    def _upload_reference(self):
        from .graphics_references import MAX_IMAGE_BYTES, MAX_VIDEO_BYTES, NAME_HEADER, upload

        self.connection.settimeout(15)
        try:
            if len(self.headers.get_all("Content-Length", [])) > 1:
                raise ValueError("Supply exactly one Content-Length for the reference transfer.")
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.headers.get(NAME_HEADER, "")
            if len(raw) > MAX_REFERENCE_HEADER:
                raise ValueError("Reference metadata is too large.")
            metadata = json.loads(unquote(raw, errors="strict")) if raw else {}
            if not isinstance(metadata, dict):
                raise ValueError("Reference metadata must identify the displayed scene.")
            limit = MAX_VIDEO_BYTES if metadata.get("kind") == "video" else MAX_IMAGE_BYTES
            if not 0 < length <= limit or self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                self._refuse(413, "Supply PNG/JPEG up to 16 MiB or MP4/H.264 up to 64 MiB.")
                return
            ref = upload(Path(self.directory), self.rfile, length, metadata)
        except (ValueError, OSError) as exc:
            self.close_connection = True
            self._refuse(400, str(exc))
            return
        body = json.dumps({"reference": ref}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _upload_ai_reference(self):
        """Authenticated raw PNG, JPEG, or MP4. Metadata is a header. The body is the file."""
        from .ai import handle_reference_upload
        from .ai_references import IMAGE_DECLARED, MAX_VIDEO_BYTES
        from .ai_state import sanitize_public_text
        from .graphics_references import MAX_IMAGE_BYTES

        self.connection.settimeout(15)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.close_connection = True
            self._refuse(400, "Invalid body size.")
            return
        if self.headers.get("Transfer-Encoding") or length <= 0 or length > MAX_VIDEO_BYTES:
            self.close_connection = True
            self._refuse(413, "Supply one PNG, JPEG, or MP4 within the upload limit. The file was not read.")
            return
        try:
            metadata = self._ai_reference_metadata()
            declared = metadata.get("declared_type")
            if declared not in {"image/png", "image/jpeg", "video/mp4"}:
                raise ValueError("Supply an actual PNG, JPEG, or MP4. The file was not read.")
            if declared in IMAGE_DECLARED and length > MAX_IMAGE_BYTES:
                self.close_connection = True
                self._refuse(413, "Supply one PNG or JPEG within the image limit. The file was not read.")
                return
            # The reference decoder checks for surplus bytes on file-like inputs.
            # An HTTP body ends at Content-Length, not at socket EOF: cap its view
            # so that check never waits for a byte belonging to another request.
            public = handle_reference_upload(
                Path(self.directory).parent, _BoundedReader(self.rfile, length), length, metadata
            )
        except (ValueError, OSError, KeyError, json.JSONDecodeError, UnicodeError) as exc:
            self.close_connection = True
            self._refuse(400, sanitize_public_text(str(exc)))
            return
        self._write_json({"reference": public})

    def _ai_reference_metadata(self):
        raw = self.headers.get(AI_REFERENCE_HEADER, "")
        if len(raw) > MAX_REFERENCE_HEADER:
            raise ValueError("Reference metadata is too large.")
        metadata = json.loads(unquote(raw, errors="strict"))
        if not isinstance(metadata, dict):
            raise ValueError("Reference metadata must identify the beat and the received file.")
        return metadata

    def _ai_reference_authorized(self):
        token = self.headers.get(TOKEN_HEADER) or ""
        expected = cast("_ExclusiveServer", self.server).save_token
        return bool(expected) and token.isascii() and hmac.compare_digest(token, expected)

    def _ai_reference_head(self):
        import io

        if not self._ai_reference_authorized():
            return self._head_error(403, "Session token missing or invalid.")
        from .ai import reference_preview_bytes
        from .ai_state import sanitize_public_text

        split = urlsplit(self.path)
        ident = unquote(split.path.removeprefix(AI_REFERENCE_PATH + "/"))
        if not ident or "/" in ident or "\\" in ident or ".." in ident:
            return self._head_error(404, "Unknown reference.")
        query = parse_qs(split.query, keep_blank_values=False)
        part = (query.get("part") or [None])[0]
        index = None
        raw_index = query.get("index") or []
        if raw_index and (len(raw_index) != 1 or not str(raw_index[0]).isdigit()):
            return self._head_error(400, "Name the reference frame.")
        try:
            if raw_index:
                index = int(raw_index[0])
            data, content_type = reference_preview_bytes(Path(self.directory).parent, ident, part, index)
        except (ValueError, OSError) as exc:
            return self._head_error(404, sanitize_public_text(str(exc)))
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return io.BytesIO(data)

    def send_head(self):  # noqa: C901, PLR0911 - Private refusals, ping, review, saved references and ordinary preview files stay distinct.
        import io

        self._accept_byte_ranges = False
        if not self._local_request():
            body = json.dumps(
                {"error": "Request from another origin; this server only serves this machine."},
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(403)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return io.BytesIO(body)
        if self.path.split("?")[0] == AI_STATE_PATH:
            return self._ai_state_head()
        if self.path.split("?")[0].startswith(AI_REFERENCE_PATH + "/"):
            return self._ai_reference_head()
        if self.path.split("?")[0] == PING_PATH:
            # Server identity: this is how `status`/`stop` know the recorded PID
            # still belongs to this server, and not to a process that reused the number.
            body = json.dumps(
                {
                    "session": cast("_ExclusiveServer", self.server).session_id,
                    "port": cast("_ExclusiveServer", self.server).server_address[1],
                },
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return io.BytesIO(body)
        if self.path.startswith("/__graphics-reference/"):
            from .graphics_references import served_image

            try:
                path = served_image(
                    Path(self.directory), self.path.split("?")[0].removeprefix("/__graphics-reference/")
                )
            except (ValueError, OSError):
                return self._head_error(404, "Unknown saved media reference.")
            if self._apply_byte_range(path):
                return self._send_byte_range_response(path, alias=True)
            return self._send_reference_file(path)
        # The token lives only in memory and pages served by this local session;
        # opening review.html directly from disk keeps the ordinary JSON download.
        if self.path.split("?")[0] in ("/review.html", "/"):
            page = Path(self.directory) / "review.html"
            if page.is_file():
                body = _inject_token(
                    page.read_text(encoding="utf-8"), cast("_ExclusiveServer", self.server).save_token or ""
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return io.BytesIO(body)
        path_only = self.path.split("?")[0]
        if not self._served_file_allowed(path_only):
            return self._head_error(404, "Not found.")
        try:
            return self._send_admitted_file()
        except ValueError:
            # The stdlib opens the file before sending any header, so a name it cannot
            # open (embedded NUL on platforms where the check above did not see it)
            # still gets a clean 404 instead of a dropped connection.
            return self._head_error(404, "Not found.")

    def _if_range_allows_partial(self, mtime):
        """RFC 9110 §13.1.5: a false or unestablished If-Range ignores Range (full 200).

        This server does not generate ETags, so an entity-tag validator cannot match.
        A Last-Modified echo that equals `date_time_string` may still apply Range.
        """
        raw = self.headers.get("If-Range")
        if raw is None:
            return True
        validator = raw.strip()
        if not validator:
            return False
        if validator.startswith('"') or validator[:2].upper() == "W/":
            return False
        return validator == self.date_time_string(mtime)

    def _apply_byte_range(self, path):
        """True when GET carries one usable byte range on an existing regular file."""
        if self.command != "GET":
            return False
        if _parse_single_byte_range(self.headers.get("Range")) is None:
            return False
        target = Path(path)
        try:
            if not target.is_file():
                return False
            mtime = target.stat().st_mtime
        except OSError:
            return False
        return self._if_range_allows_partial(mtime)

    def _send_unsatisfiable_range(self, size):
        self.send_response(416)
        self.send_header("Content-Range", f"bytes */{size}")
        self.send_header("Content-Length", "0")
        self._accept_byte_ranges = True
        self.end_headers()

    def _send_full_admitted_file(self):
        self._accept_byte_ranges = True
        return super().send_head()

    def _send_reference_file(self, path):
        """Full response for an already admitted private media alias."""
        try:
            stream = Path(path).open("rb")  # noqa: SIM115 - the HTTP handler owns and closes the returned stream.
            info = os.fstat(stream.fileno())
        except OSError:
            return self._head_error(404, "Unknown saved media reference.")
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(str(path)))
        self.send_header("Content-Length", str(info.st_size))
        self.send_header("Last-Modified", self.date_time_string(info.st_mtime))
        self._accept_byte_ranges = True
        self.end_headers()
        return stream

    def _send_byte_range_response(self, path, *, alias=False):
        def full():
            return self._send_reference_file(path) if alias else self._send_full_admitted_file()

        parsed = _parse_single_byte_range(self.headers.get("Range"))
        if parsed is None:
            return full()
        target = Path(path)
        try:
            size = target.stat().st_size
        except OSError:
            return full()
        selected = _satisfy_byte_range(parsed, size)
        if selected is None:
            return self._send_unsatisfiable_range(size)
        stream = None
        try:
            stream = target.open("rb")
            info = os.fstat(stream.fileno())
            selected = _satisfy_byte_range(parsed, info.st_size)
            if selected is None:
                stream.close()
                return self._send_unsatisfiable_range(info.st_size)
            start, end = selected
            stream.seek(start)
        except (OSError, ValueError) as exc:
            if stream is not None:
                stream.close()
            return self._head_error(404, "Not found.") if isinstance(exc, ValueError) else full()
        length = end - start + 1
        try:
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Length", str(length))
            self.send_header("Content-Range", f"bytes {start}-{end}/{info.st_size}")
            self.send_header("Last-Modified", self.date_time_string(info.st_mtime))
            self._accept_byte_ranges = True
            self.end_headers()
        except BaseException:
            stream.close()
            raise
        return _BoundedReader(stream, length)

    def _send_admitted_file(self):
        """Serve one allowlisted file. Range is applied only after admission."""
        path = self.translate_path(self.path)
        if self._apply_byte_range(path):
            return self._send_byte_range_response(path)
        if Path(path).is_file():
            return self._send_full_admitted_file()
        return super().send_head()

    def end_headers(self):
        # On every response (page, preview, error JSON or __save JSON): the Storyboard
        # can never be framed by another page, nor have its Content-Type
        # reinterpreted, nor leak where the click that brought someone here came from.
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if getattr(self, "_accept_byte_ranges", False):
            self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def log_message(self, format, *args):  # noqa: A002 - signature required by the stdlib
        # Silent: the process communicates state only through the JSON line printed in run().
        pass


def _inject_token(page, token):
    """Hands the address and the token to review.js, before it runs."""
    script = (
        '<script>window.GETBROLLS_SAVE={"url":'
        + json.dumps(SAVE_PATH)
        + ',"header":'
        + json.dumps(TOKEN_HEADER)
        + ',"token":'
        + json.dumps(token)
        + ',"referenceUrl":"/__graphics-reference","referenceMaxBytes":16777216,"referenceVideoMaxBytes":67108864,"referenceMaxFiles":8,"referenceTotalMaxBytes":134217728'
        + ',"aiUrl":'
        + json.dumps(AI_PATH)
        + ',"aiReferenceUrl":'
        + json.dumps(AI_REFERENCE_PATH)
        + "};</script>"
    )
    if "</head>" in page:
        return page.replace("</head>", script + "</head>", 1)
    if "<body" in page:
        return page.replace("<body", script + "<body", 1)
    return script + page


def _write_private_text(path, text):
    """Creates or replaces `path` with `text`, always 0600 (owner reads/writes, nobody else).

    Covers both cases: a new file is born with the mode already restricted (the `mode` of
    `os.open` only applies on creation), and a file left over from a previous run —
    maybe with a looser umask — is tightened again by the explicit `chmod`.
    `.serve.pid`/`.serve.log` keep the server's session id; neither of them
    needs to be readable by another account on the machine.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    handle = os.open(path, flags, 0o600)
    try:
        Path(path).chmod(0o600)
    except BaseException:
        os.close(handle)
        raise
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(text)


def save_review(directory, data, *, identity=None):
    """Publish complete decision bytes under a clock name or validated content identity."""
    from .graphics import _confine_planned

    reviews = _confine_planned(Path(directory), Path(directory) / REVIEWS_DIR)
    if reviews.is_symlink():
        raise ValueError(
            f"{reviews} is a symbolic link; the decisions folder must be a real folder inside the project."
        )
    reviews.mkdir(parents=True, exist_ok=True)
    if identity is not None and (not isinstance(identity, str) or not re.fullmatch(r"[0-9a-f]{64}", identity)):
        raise ValueError("Invalid immutable reference submission identity.")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    body = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    if len(body) > MAX_SAVE_BYTES:
        raise ValueError("The serialized decision file exceeds 2 MB; preserve the draft and reduce the submission.")
    staged = None
    try:
        with tempfile.NamedTemporaryFile(dir=reviews, prefix=".save-", suffix=".tmp", delete=False) as stream:
            staged = Path(stream.name)
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        return _publish_review(reviews, staged, stamp, identity)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def _publish_review(reviews, staged, stamp, identity):
    # A same-directory hard link publishes complete flushed bytes without
    # replacing an occupied name or following a planted target link.
    extra = 0
    while True:
        path = reviews / (
            f"references-{identity}.json" if identity else f"{stamp}.json" if not extra else f"{stamp}-{extra}.json"
        )
        if path.is_symlink():
            raise ValueError(
                f"{path} is a symbolic link; delete that link before saving the "
                "decisions — the file has to stay inside the project."
            )
        try:
            os.link(staged, path)
        except FileExistsError:
            if path.is_symlink():
                raise ValueError(
                    f"{path} is a symbolic link; delete that link before saving the "
                    "decisions — the file has to stay inside the project."
                ) from None
            if identity:
                raise ValueError(
                    "Reference submission identity already exists. Preserve it and reconcile before retrying."
                ) from None
            extra += 1
            if extra > 50:  # noqa: PLR2004 - cap on alternative-name attempts before giving up
                raise
            continue
        except OSError as exc:
            raise ValueError(
                f"Could not write the decisions to {path}: {exc.strerror}. "
                "Check that there is no symbolic link in place of the file."
            ) from exc
        return path


def start(project, port: int = DEFAULT_PORT):
    """Starts the server on 127.0.0.1, trying `port` and falling back to a free port if it is taken.

    Returns (server, port). The caller decides when to call `serve_forever()`/close.
    """
    directory = Path(project).expanduser().resolve() / "brolls"
    review = directory / "review.html"
    if not review.is_file():
        raise ValueError(f"Storyboard not found at {review}. Generate it first with the `review` command.")
    handler = partial(_NoCacheHandler, directory=str(directory))
    try:
        server = _ExclusiveServer(("127.0.0.1", port), handler)
    except OSError:
        # Requested port taken: fall back to a free ephemeral port.
        server = _ExclusiveServer(("127.0.0.1", 0), handler)
    # One token per session: it vanishes when the server goes down, and only the served page knows it.
    server.save_token = secrets.token_urlsafe(32)
    # Drawn identity: it is what separates "our server" from a reused PID.
    server.session_id = secrets.token_urlsafe(16)
    return server, server.server_address[1]


def run(project, port: int = DEFAULT_PORT) -> int:
    """Starts the server, prints the URL as JSON and serves until Ctrl+C (clean exit, exit 0)."""
    server, bound_port = start(project, port)
    directory = Path(project).expanduser().resolve() / "brolls"
    payload = {
        "urls": [
            f"http://localhost:{bound_port}/review.html",
            f"http://127.0.0.1:{bound_port}/review.html",
        ],
        "port": bound_port,
        "session": server.session_id,
        "directory": str(directory),
    }
    print(json.dumps(payload, ensure_ascii=False))
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _brolls(project):
    return Path(project).expanduser().resolve() / "brolls"


def _urls(port):
    return [
        f"http://localhost:{port}/review.html",
        f"http://127.0.0.1:{port}/review.html",
    ]


def _alive(pid):  # noqa: PLR0911 - existing size; one early return per platform/liveness check outcome
    """Does the PID file's process still exist? Read-only, and the same on Windows.

    `os.kill(pid, 0)` on Windows would kill the process (the stdlib maps any signal
    to TerminateProcess), so there the question goes through the system API.
    """
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            # Exit code can change before termination releases the process's files.
            return kernel32.WaitForSingleObject(handle, 0) == 258  # noqa: PLR2004 - WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # A PID owned by someone else is never our server; the ping is what confirms.
        return False
    except OSError:
        return False
    return True


def _reap(pid):
    """Reaps the already finished child: a zombie still answers `kill(pid, 0)`."""
    if os.name == "nt":
        return
    with contextlib.suppress(ChildProcessError, OSError):
        os.waitpid(pid, os.WNOHANG)


def read_pid(project):
    """Content of the PID file, or None when there is none (or it is unreadable)."""
    path = _brolls(project) / PID_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _valid_ping_target(url):
    """Is the ping target really `http://` to 127.0.0.1/localhost?

    `_ping` builds the URL from a fixed template with a local integer port — never from
    external input —, but the scheme/host check stays explicit anyway,
    so as not to depend on the caller having built the URL carefully.
    """
    import urllib.parse

    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")


def _ping(port, session, timeout=1.0):
    """Is the server on this port the one from our session? Only a read, nothing is written.

    Without this, a PID reused by the system would show up as "running" — and a
    `--stop` would kill an innocent process.
    """
    if not port or not session or not isinstance(session, str):
        return False
    import urllib.error
    import urllib.request

    url = f"http://127.0.0.1:{port}{PING_PATH}"
    if not _valid_ping_target(url):
        return False
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # `_valid_ping_target` above pins scheme+host
            answer = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return False
    if not isinstance(answer, dict):
        return False
    candidate = answer.get("session")
    # Constant-time `compare_digest`, like the token: the session id is not a
    # secret (the ping response is public), but the check follows the same
    # comparison pattern as the rest of the file instead of a stray `==`.
    return isinstance(candidate, str) and hmac.compare_digest(candidate, session)


def _rotate_log(log):
    """Keeps the previous run's log in `.serve.log.1`, with at most `LOG_KEEP_BYTES`.

    Runs in `start_background`, before zeroing the new log. Only the last 1 MB is
    kept: the end of the file is where the error is, and the start of an hours-long
    server log helps nobody. A disk failure here never stops the server from starting.
    """
    try:
        if not log.is_file() or log.stat().st_size == 0:
            return
        with log.open("rb") as stream:
            if log.stat().st_size > LOG_KEEP_BYTES:
                stream.seek(-LOG_KEEP_BYTES, os.SEEK_END)
            kept = stream.read()
        rotated = log.with_name(LOG_ROTATE_FILE)
        # Same discipline as `_write_private_text`: private from the first byte, and
        # `O_NOFOLLOW` refuses a symlink planted at the rotated name instead of
        # writing through it.
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
        handle = os.open(rotated, flags, 0o600)
        with os.fdopen(handle, "wb") as stream:
            stream.write(kept)
    except OSError:
        return


# Exported secrets are not inherited by the detached server. An explicitly chosen
# --env-file is reloaded by the child itself, without copying the keys.
_SECRET_ENV_SUFFIXES = ("_API_KEY", "_TOKEN", "_SECRET")


def _child_environment(source_env, scripts):
    """Environment of the background server: a copy of `source_env` without any variable
    that looks like a secret (`*_API_KEY`, `*_TOKEN`, `*_SECRET` — covers PEXELS_API_KEY,
    PIXABAY_API_KEY, YOUTUBE_API_KEY and any other of the same shape).

    Authorized write routes may use providers. The child reloads the chosen
    configuration file; the keys are not copied into the arguments nor here.
    """
    environment = {key: value for key, value in source_env.items() if not key.endswith(_SECRET_ENV_SUFFIXES)}
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = str(scripts) + (os.pathsep + existing if existing else "")
    environment["PYTHONIOENCODING"] = "utf-8"
    return environment


def _ours(data, timeout=PING_TIMEOUT_S):
    """Is the recorded PID still our server? Existing is not enough: it has to answer.

    The order matters for cost: `_reap` takes down the zombie of our own already finished
    child (which would still pass `kill(pid, 0)`), `_alive` answers at once, and only
    a live PID pays for the ping. With the PID dead, `state()` opens no socket at all.

    `timeout` is per attempt. Whoever only reads uses the short ceiling; whoever will act on the
    process passes `PING_TIMEOUT_ACT_S`, because here a false "not ours" costs an
    orphaned process, not an outdated status line.
    """
    if not data:
        return False
    pid = data.get("pid")
    if isinstance(pid, int) and pid > 0:
        _reap(pid)
    if not _alive(pid):
        return False
    for attempt in range(PING_RETRIES + 1):
        if _ping(data.get("port"), data.get("session"), timeout=timeout):
            return True
        if attempt < PING_RETRIES and not _alive(pid):
            return False
    return False


def state(project, timeout=PING_TIMEOUT_S):
    """`serve.running` for `status`: reads the PID file and confirms the identity with the ping."""
    data = read_pid(project) or {}
    pid = data.get("pid")
    running = _ours(data, timeout=timeout)
    return {
        "running": running,
        "pid": pid if running else None,
        "port": data.get("port") if running else None,
        "urls": data.get("urls") or [] if running else [],
        "pid_file": str(_brolls(project) / PID_FILE) if data else None,
    }


def _payload_in(output: str) -> bool:
    """Has the JSON line with the port already appeared in the background server's log?"""
    for line in output.splitlines():
        try:
            candidate = json.loads(line)
        except ValueError:
            continue
        if isinstance(candidate, dict) and candidate.get("port"):
            return True
    return False


def _tail(output: str, lines: int = 20) -> str:
    """The end of the log together with the error: without it, the child's failure stays invisible."""
    text = "\n".join(output.splitlines()[-lines:]).strip()
    return f"\n\nLast log lines:\n{text}" if text else ""


def start_background(project, port: int = DEFAULT_PORT, *, env_file: str | Path | None = None):  # noqa: C901 - existing size; spawns, waits for and validates the detached server across platforms
    """Starts the server in a detached process and returns the URLs once it already answers.

    A subprocess (never `fork`) keeps the same behaviour on Windows: the child
    writes `run()`'s JSON line to the log and the parent reads the port actually used from there.
    """
    directory = _brolls(project)
    review = directory / "review.html"
    if not review.is_file():
        raise ValueError(f"Storyboard not found at {review}. Generate it first with the `review` command.")
    # Before starting another server, the question must be answered with slack: a
    # live and busy server classified as dead would become a second instance.
    current = state(project, timeout=PING_TIMEOUT_ACT_S)
    if current["running"]:
        return {"background": True, "already_running": True, **current}
    log = directory / LOG_FILE
    _rotate_log(log)
    _write_private_text(log, "")
    scripts = Path(__file__).resolve().parents[1]
    command = [
        sys.executable,
        str(scripts.parent / "scripts" / "gb.py"),
        "serve",
        "--project",
        str(Path(project).expanduser().resolve()),
        "--port",
        str(port),
    ]
    if env_file is not None:
        command[2:2] = ["--env-file", str(Path(env_file).expanduser().resolve())]
    # The child needs to find `getbrolls` and speak UTF-8 even in a legacy console:
    # none of that can depend on the working directory or the machine's locale.
    environment = _child_environment(os.environ, scripts)
    extra = {}
    if os.name == "nt":
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: o servidor sobrevive ao console.
        extra["creationflags"] = 0x00000008 | 0x00000200
    else:
        extra["start_new_session"] = True
    with log.open("ab") as stream:
        process = subprocess.Popen(
            command,
            stdout=stream,
            stderr=stream,
            stdin=subprocess.DEVNULL,
            cwd=str(directory),
            env=environment,
            **extra,
        )
    payload = None
    # A cold CI machine spends seconds just starting the interpreter; the wait is
    # long because whoever dies is detected at once, not by running out the clock.
    deadline = time.monotonic() + BACKGROUND_TIMEOUT
    while time.monotonic() < deadline:
        output = log.read_text(encoding="utf-8", errors="replace")
        if process.poll() is not None and not _payload_in(output):
            raise ValueError(
                "The Storyboard server did not start. Run `serve` without `--background` "
                f"to see the error; the output is in {log}.{_tail(output)}"
            )
        for line in output.splitlines():
            try:
                candidate = json.loads(line)
            except ValueError:
                continue
            if isinstance(candidate, dict) and candidate.get("port"):
                payload = candidate
                break
        if payload:
            break
        time.sleep(0.05)
    if not payload:
        process.terminate()
        raise ValueError(
            "The Storyboard server did not answer in time. Run `serve` without "
            f"`--background` to see what happened (output in {log})."
            f"{_tail(log.read_text(encoding='utf-8', errors='replace'))}"
        )
    record = {
        "pid": process.pid,
        "port": payload["port"],
        # Process identity: a PID alone can be reused by the operating system.
        "session": payload.get("session"),
        "executable": sys.executable,
        "urls": payload.get("urls") or _urls(payload["port"]),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    _write_private_text(directory / PID_FILE, json.dumps(record, ensure_ascii=False))
    return {"background": True, "already_running": False, "log": str(log), **record}


def stop(project):
    """Stops the background server through the PID file; a dead PID only cleans the file."""
    directory = _brolls(project)
    path = directory / PID_FILE
    data = read_pid(project)
    if not data:
        return {"stopped": False, "reason": "not_running", "pid": None}
    pid = data.get("pid")
    if not _ours(data, timeout=PING_TIMEOUT_ACT_S):
        # The process may have died or the number may have been reused by another
        # program: we only clean the file. We never kill a PID that did not identify itself.
        path.unlink(missing_ok=True)
        return {"stopped": False, "reason": "stale_pid", "pid": pid}
    # `_ours` only answers yes for a live PID that identified itself: here it is an int.
    assert isinstance(pid, int)  # noqa: S101 - type narrowing only; `_ours` already guarantees this at runtime
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
    else:
        import signal

        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGTERM)
        _reap(pid)
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        _reap(pid)
        time.sleep(0.05)
    if _alive(pid) and os.name != "nt":
        import signal

        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
        _reap(pid)
        deadline = time.monotonic() + 2
        while _alive(pid) and time.monotonic() < deadline:
            _reap(pid)
            time.sleep(0.05)
    path.unlink(missing_ok=True)
    return {"stopped": not _alive(pid), "reason": None, "pid": pid}
