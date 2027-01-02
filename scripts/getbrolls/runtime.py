"""Operational diagnostics. Never log command arguments or tokens; tracebacks are stored redacted."""

import contextlib
import contextvars
import json
import logging
import os
import re
import sys
import time
import traceback
from pathlib import Path

from .config import RETIRED_KEYS
from .models import now

ACTIVE: contextvars.ContextVar[dict | None] = contextvars.ContextVar("getbrolls_operation", default=None)


def _acquire_lock(stream, platform=None, windows=None):
    """Acquire a non-blocking, one-byte lock on Windows or a flock elsewhere."""
    platform = platform or os.name
    if platform == "nt":
        if windows is None:
            import msvcrt as windows

        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write("\0")
            stream.flush()
        stream.seek(0)
        try:
            windows.locking(stream.fileno(), windows.LK_NBLCK, 1)  # pyright: ignore[reportAttributeAccessIssue]
        except OSError as exc:
            raise BlockingIOError from exc
        return
    import fcntl

    # Windows typeshed omits these POSIX-only attributes; this branch runs elsewhere.
    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)  # pyright: ignore[reportAttributeAccessIssue]


def _release_lock(stream, platform=None, windows=None):
    platform = platform or os.name
    if platform == "nt":
        if windows is None:
            import msvcrt as windows

        stream.seek(0)
        windows.locking(stream.fileno(), windows.LK_UNLCK, 1)  # pyright: ignore[reportAttributeAccessIssue]
        return
    import fcntl

    fcntl.flock(stream, fcntl.LOCK_UN)  # pyright: ignore[reportAttributeAccessIssue]


def _ensure_private_file(path):
    """Create `path` (empty) if missing, then force 0600 regardless of umask.

    `touch()`'s own `mode=` is still masked by umask, so an explicit `chmod` is the
    only way to guarantee 0600 both on first creation and on a file left over from
    before this fix (a plain `diagnostics.jsonl` created 0644 by an older run).
    """
    path.touch(exist_ok=True)
    path.chmod(0o600)


def record_warning(code, message):
    current = ACTIVE.get()
    if current is not None:
        current["warnings"].append({"code": code, "message": message})
    try:
        from . import logs  # local: avoids a runtime<->logs import cycle

        # Only the code: warning messages are prose written for the person and may
        # quote what they typed (an approver's name, a reason). The full message is
        # already in the command's JSON output; the log only needs to correlate.
        logs.event(logs.get("runtime"), logging.WARNING, "warning", code=code)
    except Exception:  # noqa: BLE001, S110 - logging must never break a command
        pass


def record_commit():
    current = ACTIVE.get()
    if current is not None:
        current["state_committed"] = True


SENSITIVE_HEADERS = ("Authorization", "Cookie", "Set-Cookie", "X-Api-Key")
# Accepts both `Name: value` and a quoted/JSON-rendered form (`"Name": "value"`,
# `{'Name': 'value'}`): an optional quote on each side of the separator, and `=` as
# well as `:`. The value stops at a quote or newline so the surrounding braces/quotes
# of a dict repr survive. No nested quantifiers — linear on adversarial input.
_HEADER_PATTERN = re.compile(
    r"(?i)\b(" + "|".join(re.escape(h) for h in SENSITIVE_HEADERS) + r")\s*[\"']?\s*[:=]\s*[\"']?[^\r\n\"']+"
)
# A bearer token with no header name in front of it (e.g. copied into an error
# message or a shell command). 8+ chars of the base64url/JWT-safe alphabet.
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
_BASIC_PATTERN = re.compile(r"(?i)\bBasic\s+[A-Za-z0-9._~+/=-]{8,}")
# Any identifier ENDING in one of these keywords (so `access_token`, `api_key`,
# `apikey`, `client_secret`, `X-Amz-Signature` and `X-Amz-Credential` all match, not
# just the bare word), plus a short list of known credential-shaped query names that
# don't end in a keyword (`Key-Pair-Id`), followed by `=` and a value. A full URL is
# already wiped out whole by the `https?://` pass below, before this pattern would
# see it. No nested quantifiers — linear on adversarial input.
_QUERY_SECRET_PATTERN = re.compile(
    r"(?i)(?<![A-Za-z0-9])"
    # The name prefix is BOUNDED: an unbounded `[...]*` here rescans the rest of the
    # text from every position of a long run of `-`/`_`/`.`, which is quadratic.
    # The secret word must be a whole segment of the name (`api_key`, `X-Amz-Signature`),
    # or one of the glued spellings: `monkey=` and `turkey=` are not secrets.
    r"((?:[A-Za-z0-9_.-]{0,40}[_.-])?"
    r"(?:api_?key|wskey|access_?token|key|token|secret|signature|sig|policy|credential|password)|Key-Pair-Id)"
    r"\s*=\s*[\"']?[^&\s\"'<>]+"
)


def scrub_home(text):
    """Replace the user's home directory prefix with `~`. Never raises.

    Only for text nobody acts on: the diagnostics file and the `repr`/`traceback`
    fields, which people paste into bug reports. It is deliberately NOT part of
    `redact()`: error messages name paths the person (or the agent driving the CLI)
    must open or pass back as an argument, and `~` inside quotes is not expanded by a
    shell nor understood by a file reader. Both the raw and the JSON-escaped form of
    the prefix are replaced, so it also works on an already serialized line on Windows.
    """
    value = str(text)
    try:
        home = str(Path.home())
    except RuntimeError:
        # No HOME/USERPROFILE to resolve: nothing to scrub.
        return value
    if home in ("", "/", "\\"):
        return value
    escaped = json.dumps(home)[1:-1]
    for prefix in {home, escaped}:
        value = value.replace(prefix, "~")
    return value


def redact(text, limit: int | None = 1200):
    """Strip provider keys, secret-shaped headers/query values and URLs.

    Idempotent (running it twice yields the same string) and never raises — every
    step is a plain string replace/regex substitution over `str(text)`. Safe for
    user-facing messages: paths are left intact (see `scrub_home` for why).
    """
    value = str(text)
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "YOUTUBE_API_KEY",
        "DVIDS_API_KEY",
        "DVIDS_CLIENT_SECRET",
        "EUROPEANA_API_KEY",
        "NARA_API_KEY",
        "MAPILLARY_TOKEN",
        "TELEGRAM_API_ID",
        "TELEGRAM_API_HASH",
        "TELEGRAM_SESSION",
        "INWORLD_API_KEY",
        *(key for key in RETIRED_KEYS if key.endswith("_API_KEY")),
    ):
        secret = os.getenv(key)
        if secret:
            value = value.replace(secret, "[REDACTED]")
    value = _HEADER_PATTERN.sub(lambda m: f"{m.group(1)}: [REDACTED]", value)
    value = re.sub(r'https?://[^\s"<>]+', "[URL omitida]", value)
    value = _QUERY_SECRET_PATTERN.sub(lambda m: f"{m.group(1)}=[REDACTED]", value)
    value = _BEARER_PATTERN.sub("Bearer [REDACTED]", value)
    value = _BASIC_PATTERN.sub("Basic [REDACTED]", value)
    return value[:limit] if limit is not None else value


STDERR_TAIL_MAX_CHARS = 600


def stderr_tail(stderr, limit=6):
    """Last `limit` non-empty stderr/detail lines, redacted, joined and capped.

    Shared truncation helper for CLI stderr/detail text (subprocess stderr, HTTP error
    bodies), so callers cannot drift apart on secrets, URLs or how much is surfaced.
    """
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    joined = " | ".join(redact(line) for line in lines[-limit:])
    return joined[:STDERR_TAIL_MAX_CHARS]


class LockTimeoutError(ValueError):
    """The project lock stayed busy past the wait: an environment condition, not invalid input."""

    error_code = "IO_ERROR"


@contextlib.contextmanager
def project_lock(project, *, timeout: float = 0, announce: bool = False):
    if not project:
        yield
        return
    root = Path(project).resolve() / "brolls"
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".command.lock").open("a+", encoding="utf-8") as lock:
        deadline = time.monotonic() + timeout
        announced = False
        while True:
            try:
                _acquire_lock(lock)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if announce and not announced and remaining > 0:
                    # A silent wait of minutes looks like a hang to the person or agent watching.
                    announced = True
                    print(
                        f"Waiting for another command that holds the project lock (up to {timeout:.0f} s)…",
                        file=sys.stderr,
                        flush=True,
                    )
                if remaining <= 0:
                    raise LockTimeoutError(
                        "Another command is using this project. Wait for it to finish before repeating."
                    ) from None
                time.sleep(min(0.05, remaining))
        try:
            yield
        finally:
            _release_lock(lock)


LOCK_WAIT_ENV = "GB_LOCK_WAIT_S"
DEFAULT_LOCK_WAIT_S = 600.0


def command_lock_wait():
    """Seconds a CLI command waits for another command on the same project (parallel agents)."""
    raw = os.environ.get(LOCK_WAIT_ENV)
    try:
        value = float(raw) if raw not in (None, "") else DEFAULT_LOCK_WAIT_S
    except ValueError:
        value = DEFAULT_LOCK_WAIT_S
    return min(max(value, 0.0), 3600.0)


# Commands that only read the project: no exclusive lock and no tree creation.
# `brief` is here because it only reads BRIEF.md, RULES.md and the existing manifest.
# `doctor` accepts `--project` for uniformity with the rest of the CLI, but it diagnoses the
# installation: it cannot create `brolls/` in a folder that may not even be a project.
READ_ONLY_COMMANDS = ("status", "serve", "brief", "doctor", "graphics-doctor", "dossier-videos", "voice-timing")
# Read-only (command, action) pairs, beyond the whole commands above: `queue --action status`
# only consults queue.json (same contract as `status`), it must never take the exclusive lock.
READ_ONLY_ACTIONS = {("queue", "status")}
# Long commands that search, download and ask models for minutes. They take the lock themselves,
# only for the moment they save, so the Storyboard and other commands keep working meanwhile.
SELF_LOCKING_COMMANDS = (
    "chapter-wanted",
    "chapter-gather",
    "chapter-plan",
    "chapter-fragments",
    "chapter-quotes",
    "chapter-graphics",
    "chapter-draft",
    "chapter-openings",
    "chapter-captions",
)


def audited(args, execute):  # noqa: C901, PLR0912, PLR0915 - existing size; wraps every command with locking, logging and the audit trail
    started = time.monotonic()
    event = {
        "at": now(),
        "operation": args.command,
        "status": "running",
        "state_committed": False,
        "warnings": [],
    }
    token = ACTIVE.set(event)
    project = getattr(args, "project", None)
    read_only = args.command in READ_ONLY_COMMANDS or (args.command, getattr(args, "action", None)) in READ_ONLY_ACTIONS
    log = Path(project).resolve() / "brolls/diagnostics.jsonl" if project else None
    app_log_path = Path(project).resolve() / "brolls" / "getbrolls.log" if project else None
    result = None
    failure = None
    try:
        unlocked = read_only or args.command in SELF_LOCKING_COMMANDS
        with project_lock(None if unlocked else project, timeout=command_lock_wait(), announce=True):
            result = execute(args)
            event["status"] = "success"
            if event["warnings"] and isinstance(result, dict):
                result = {**result, "warnings": [*result.get("warnings", []), *event["warnings"]]}
            return result
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        OverflowError,
    ) as exc:
        from .http import ProviderError  # local: avoids a runtime<->http import cycle

        event["status"] = "error"
        event["recovery_pending"] = bool(log and (log.parent / ".pending-transaction.json").exists())
        # Diagnostics survive regardless of classification, redacted like everything else here.
        event["type"] = type(exc).__name__
        event["repr"] = scrub_home(redact(repr(exc)))
        event["traceback"] = scrub_home(redact(traceback.format_exc()))
        if isinstance(exc, (KeyError, TypeError, AttributeError)):
            # These are bug signatures, not user-fixable input problems; the traceback is what
            # a maintainer needs, not a RULES.md pointer.
            event["error_code"] = "INTERNAL_ERROR"
            event["message"] = (
                f"Unexpected internal error (bug) [type: {exc.__class__!r}]. Report it including diagnostics.jsonl"
                + (f" ({log})." if log else ".")
            )
        elif isinstance(exc, ProviderError):
            event["error_code"] = getattr(exc, "error_code", "INVALID_DATA")
            # Provider errors are transport/access facts; the editorial rules template does not fix them.
            event["message"] = redact(exc)
            current = ACTIVE.get()
            if current is not None:
                current["warnings"].append({"code": "PROVIDER_ERROR", "message": redact(exc)})
                event["warnings"] = current["warnings"]
        else:
            event["error_code"] = getattr(exc, "error_code", None) or (
                "IO_ERROR" if isinstance(exc, OSError) else "INVALID_DATA"
            )
            event["message"] = redact(exc)
        failure = OperationError(
            {
                **event,
                "hint": "If recovery_pending=true, the next command resumes the write. If state_committed=true and nothing is pending, run review to regenerate the page. Otherwise, fix the error and repeat.",
                "log": str(log) if log else None,
                "app_log": str(app_log_path) if app_log_path and app_log_path.is_file() else None,
            }
        )
        if args.command == "telegram-login" and isinstance(exc, ProviderError):
            # Keep redacted diagnostics in the private log; expected login failures need no traceback on screen.
            failure.payload.pop("repr", None)
            failure.payload.pop("traceback", None)
            failure.payload["hint"] = (
                "Correct the input or configuration and retry telegram-login in a local terminal. See docs/GUIDE.md#providers--mapillary-telegram-and-x-access."
            )
        raise failure from None
    except KeyboardInterrupt:
        event["status"] = "interrupted"
        event["error_code"] = "INTERRUPTED"
        failure = OperationError(
            {
                **event,
                "message": (
                    "Telegram login interrupted. Run telegram-login again locally when ready."
                    if args.command == "telegram-login"
                    else "Operation interrupted. The next command will recover a pending write, if there is one."
                ),
                "log": str(log) if log else None,
                "app_log": str(app_log_path) if app_log_path and app_log_path.is_file() else None,
            }
        )
        raise failure from None
    finally:
        event["duration_ms"] = round((time.monotonic() - started) * 1000)
        # A read-only command never creates the project tree just to log.
        if log and (not read_only or log.parent.is_dir()):
            try:
                log.parent.mkdir(parents=True, exist_ok=True)
                _ensure_private_file(log)
                with log.open("a", encoding="utf-8") as stream:
                    stream.write(scrub_home(json.dumps(event, ensure_ascii=False)) + "\n")
            except OSError:
                warning = {
                    "code": "LOG_UNAVAILABLE",
                    "message": "Could not write diagnostics.jsonl. Check space and permissions.",
                }
                if failure is not None:
                    failure.payload.setdefault("warnings", []).append(warning)
                elif isinstance(result, dict):
                    result.setdefault("warnings", []).append(warning)
                else:
                    # `result` isn't a dict (e.g. None, or a non-mapping success value), so
                    # the warning has nowhere to live in the response; it must not vanish.
                    print(json.dumps(warning, ensure_ascii=False), file=sys.stderr)
        ACTIVE.reset(token)


def write_diagnostics_log(project, event):
    """Append one diagnostics event to <project>/brolls/diagnostics.jsonl; best-effort.

    Used by audited()'s own finally block and by cli.py's fallback handler for errors that
    happen outside audited() (e.g. before argument parsing finishes), so both paths share
    one envelope shape and one place that can fail to write without crashing the caller.
    """
    if not project:
        return None
    log = Path(project).resolve() / "brolls/diagnostics.jsonl"
    event = {"at": now(), **event}
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        _ensure_private_file(log)
        with log.open("a", encoding="utf-8") as stream:
            stream.write(scrub_home(json.dumps(event, ensure_ascii=False)) + "\n")
        return log
    except OSError:
        return None


class OperationError(Exception):
    def __init__(self, payload):
        self.payload = payload
        super().__init__(payload.get("message", "Operation failed."))
